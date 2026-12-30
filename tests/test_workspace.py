"""Remote input, private login activation and incremental rendering regressions."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QBuffer, QCoreApplication, QEvent, QIODevice, QObject, QProcess, Qt, QTimer
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtMultimedia import QVideoFrame
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _show_window, _window, main
from matty.config import Config, validate
from matty.formatting import decorate
from matty.share import Share

if __package__:
    from . import test_session as fixture
else:
    import test_session as fixture


class Workspace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp))

    def test_autostart_requires_private_consent_and_previous_login(self):
        cfg = Config()
        site = "https://example.invalid"
        cfg.load(validate({"servers": [{"name": "Team", "url": site}]}))
        cfg.settings.update(remember=True, autoConnect=True, startMinimized=False)
        cfg.save()
        cfg.last_login(site)
        self.enterContext(patch.object(sys, "argv", ["matty-plasma", "--autostart"]))
        gui = self.enterContext(patch("matty.__main__._application"))
        window = self.enterContext(patch("matty.__main__._window", return_value=0))
        self.assertEqual(main(), 0)
        gui.assert_not_called()
        cfg.settings["startMinimized"] = True
        cfg.save()
        cfg.clear_login()
        self.assertEqual(main(), 0)
        gui.assert_not_called()
        cfg.last_login(site)
        self.assertEqual(main(), 0)
        self.assertTrue(window.call_args.kwargs["minimized"])
        self.assertEqual(window.call_args.args[1].resume_sites, [site])
        export = Path.home() / "defaults.json"
        export.write_bytes(cfg.public())
        self.assertNotIn("startMinimized", json.loads(export.read_bytes())["settings"])
        self.assertFalse(Config(export, True).settings["startMinimized"])
        with self.assertRaises(ValueError):
            validate({"settings": {"startMinimized": True}})
        for key in ["remember", "autoConnect"]:
            cfg.settings.update(remember=True, autoConnect=True)
            cfg.settings[key] = False
            cfg.save()
            self.assertFalse(Config().settings["startMinimized"])
            self.assertEqual(main(), 0)
        gui.assert_called_once()

    def test_the_avif_switch_is_personal(self):
        cfg = Config()
        cfg.save()
        self.assertNotIn("avifPhotos", cfg.path.read_text())
        cfg.settings["avifPhotos"] = True
        cfg.save()
        self.assertTrue(Config().settings["avifPhotos"])
        export = Path.home() / "defaults.json"
        export.write_bytes(cfg.public())
        self.assertNotIn("avifPhotos", export.read_text())
        self.assertFalse(Config(export, True).settings["avifPhotos"])
        with self.assertRaises(ValueError):
            validate({"settings": {"avifPhotos": True}})

    def test_activation_does_not_consume_a_share(self):
        share = Share()
        show = Mock()
        self.assertTrue(share.activate())
        share.bind(Mock(), show)
        show.assert_called_once()
        share.offer(text="Draft for review")
        share.activate()
        self.assertEqual(share.text, "Draft for review")
        self.assertFalse(share.files)

    def test_wayland_activation_is_single_use_and_preserves_playback(self):
        win = Mock()
        props = {"startMinimized": True, "windowAudioActive": True}
        win.property.side_effect = props.get
        win.isVisible.return_value = True
        win.isActive.return_value = False
        seen = []
        win.requestActivate.side_effect = lambda: seen.append(os.environ.get("XDG_ACTIVATION_TOKEN"))
        _show_window(win, True, True, "kwin-single-use")
        self.assertNotIn("XDG_ACTIVATION_TOKEN", os.environ)
        win.setProperty.assert_called_once_with("startMinimized", False)
        _show_window(win, True, True)
        win.hide.assert_not_called()
        win.raise_.assert_not_called()
        self.assertEqual(seen, ["kwin-single-use", None])
        # Only an independent Twitch window is playing. Re-showing the
        # main surface does not disturb the player.
        props["windowAudioActive"] = False
        props["audioActive"] = True
        _show_window(win, True, True)
        win.hide.assert_called_once()
        self.assertEqual(win.showFullScreen.call_count, 3)
        win.isActive.return_value = True
        _show_window(win, True, True)
        win.hide.assert_called_once()

    def test_initial_surface_is_never_hidden_before_first_exposure(self):
        win = Mock()
        win.property.return_value = False
        win.isVisible.return_value = True
        win.isActive.return_value = False
        win.isExposed.return_value = False
        _show_window(win, True, True)
        win.hide.assert_not_called()
        win.requestActivate.assert_called_once()

    def test_desktop_reactivation_keeps_native_raise(self):
        win = Mock()
        win.property.return_value = False
        win.isVisible.return_value = False
        _show_window(win, False, False)
        win.showNormal.assert_called_once()
        win.raise_.assert_called_once()
        win.requestActivate.assert_called_once()
        win.hide.assert_not_called()

    def test_bigscreen_tasks_close_retires_a_playing_window_before_worker_shutdown(self):
        active_at_shutdown = []

        def probe(win, client):
            self.tv(win, client)
            win.showFullScreen()
            client.setting("stayOpen", True)
            player = client.playback
            serial = player._open("Live", handle="channel")
            player.audio = volume = Mock()
            image = QImage(160, 90, QImage.Format_ARGB32)
            image.fill(Qt.red)
            player.sink.setVideoFrame(QVideoFrame(image))
            QTest.qWait(60)
            self.assertTrue(self.qml("playback.expanded"))
            context = QQmlEngine.contextForObject(win)
            quit_requested = QSignalSpy(context.engine().quit)
            share = context.contextProperty("share")
            win.showMinimized()
            QTest.qWait(40)
            self.assertTrue(player.active)
            self.assertFalse(player.muted or win.property("quitting"))
            self.assertEqual(quit_requested.count(), 0)
            win.showFullScreen()
            QTest.qWait(40)
            self.assertEqual(player.serial, serial)
            self.assertTrue(player.sink.videoFrame().isValid())
            # Simulate both a tray-capable shell and a queued activation.
            win.setProperty("canHide", True)
            self.assertTrue(share.activate())
            self.assertTrue(win.close())
            self.assertTrue(win.property("quitting"))
            self.assertEqual(quit_requested.count(), 1)
            volume.set_property.assert_called_once_with("mute", True)
            self.assertFalse(share.activate())
            _show_window(win, True, True, "kwin-stale")
            QTest.qWait(50)
            self.assertFalse(win.isVisible())
            self.assertIsNone(win.property("activityOrigin"))
            shutdown = client._upload_previews.shutdown

            def wait_for_workers():
                active_at_shutdown.append((player.active, player.sink is not None))
                shutdown()

            self.enterContext(patch.object(client._upload_previews, "shutdown", wait_for_workers))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
        self.assertEqual(active_at_shutdown, [(False, False)])

    def test_desktop_tray_hide_can_reactivate_without_interrupting_live_audio(self):
        def probe(win, client):
            client.demo()
            win.showNormal()
            QTest.qWait(80)
            player = client.playback
            serial = player._open("Live", handle="channel")
            player.audio = volume = Mock()
            QTest.qWait(40)
            share = QQmlEngine.contextForObject(win).contextProperty("share")
            win.setProperty("canHide", True)
            self.assertFalse(win.close())
            self.assertFalse(win.isVisible() or win.property("quitting"))
            self.assertTrue(share.activate())
            QTest.qWait(80)
            self.assertTrue(win.isVisible() and player.active)
            self.assertEqual(player.serial, serial)
            volume.set_property.assert_not_called()

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)

    def tv(self, win, client):
        self.win = win
        win.showNormal()
        win.resize(1280, 720)
        win.requestActivate()
        client.demo()
        QTest.qWait(260)
        self.focus("homeResume")

    def qml(self, code):
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), self.win, code)
        result = expr.evaluate()[0]
        self.assertFalse(expr.hasError(), expr.error().toString())
        return result

    def focus(self, name):
        self.assertEqual(self.qml("ui.activeFocusItem?.objectName"), name)
        self.assertTrue(self.qml("ui.activeFocusItem.visible && ui.activeFocusItem.enabled"))

    def press(self, *keys):
        for key in keys:
            if key == "OK":
                QCoreApplication.postEvent(
                    self.win, QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0)
                )
            else:
                QTest.keyClick(self.win, getattr(Qt, "Key_" + key))
            QTest.qWait(80 if key != "OK" else 330)

    def test_remote_ok_after_wallet_restore(self):
        server = fixture.Mattermost()
        self.addCleanup(server.close)
        for uid in ("otto", "iris"):
            server.overrides["GET", f"/users/{uid}/image"] = (404, {})
        server.overrides["POST", "/channels/members/me/view"] = (200, {})
        wallet = self.enterContext(patch("matty.client.Wallet"))
        wallet.return_value.get.return_value = dict(uid="iris", token=server.token, key="b" * 64)
        cfg = Config()
        cfg.servers = [dict(name="Team", url=server.url)]
        cfg.default = server.url
        cfg.settings.update(
            remember=True, autoConnect=True, notifications=False, cache=False, keepOutbox=False
        )
        cfg.save()
        cfg.last_login(server.url)

        def probe(win, client):
            self.win = win
            win.requestActivate()
            # Exercise the KDE popup exit race even with an animation-free CI style.
            self.qml("""restore.exit = Qt.createQmlObject(
                'import QtQuick; Transition { PauseAnimation { duration: 400 } }', restore)""")
            client.api.offline = False  # Only the loopback fixture is configured.
            opened = QSignalSpy(client.openChat)
            # Hold the team lookup after authentication. Neither Setup nor a
            # half-populated chat may be visible on either side of sign-in.
            self.assertTrue(self.qml("ui.launching && splash.visible && !setup.visible"))
            receive_teams = client._got_teams
            pending = []
            with patch.object(client, "_got_teams", side_effect=lambda *args: pending.append(args)):
                QTimer.singleShot(0, client.restore)
                for _ in range(100):
                    QTest.qWait(20)
                    if pending:
                        break
                self.assertTrue(pending, client.error)
                self.assertTrue(client.signedIn)
                self.assertTrue(
                    self.qml(
                        "ui.launching && splash.visible && !setup.visible && !restore.visible "
                        "&& !chat.visible && !sidebar.visible && !home.visible"
                    )
                )
                self.press("OK")
                self.assertTrue(self.qml("ui.launching && !chat.visible"))
                receive_teams(*pending[0])
            self.assertTrue(opened.wait(4000), client.error)
            self.assertFalse(self.qml("ui.launching"))
            self.assertFalse(self.qml("restore.visible"))
            QTest.qWait(450)
            self.focus("homeResume")
            self.press("OK")
            self.assertTrue(self.qml("chat.onTimeline && !home.visible && !ui.popupFocused"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
        self.assertFalse(server.errors, server.errors)

    def test_startup_skip_and_fallback_show_setup_without_a_dead_overlay(self):
        cfg = Config()
        site = "https://example.invalid"
        cfg.load(validate({"servers": [{"name": "Team", "url": site}]}))
        cfg.settings.update(remember=True, autoConnect=True)
        cfg.save()
        cfg.last_login(site)

        def probe(win, client):
            self.win = win
            win.showNormal()
            win.requestActivate()
            QTest.qWait(200)
            self.assertTrue(self.qml("splash.visible && !setup.visible"))
            self.press("Back")
            QTest.qWait(340)
            self.assertTrue(self.qml("setup.visible && !splash.visible && !ui.launching"))
            self.assertTrue(self.qml("ui.activeFocusItem.visible"))
            win.setProperty("launching", True)
            client._got_teams([], "")
            self.assertFalse(win.property("launching"))

        self.assertEqual(_window(self.app, cfg, "Bigscreen", probe=probe), 0)

    def test_qubes_remote_attachment_choice(self):
        server = fixture.Mattermost()
        self.addCleanup(server.close)
        for uid in ("otto", "iris"):
            server.overrides["GET", f"/users/{uid}/image"] = (404, {})
        server.overrides["POST", "/channels/members/me/view"] = (200, {})
        pdf = b"%PDF-1.7\nSynthetic fixture\n%%EOF"
        server.overrides["GET", "/files/file2"] = (200, pdf)
        files = [
            dict(id="file1", name="notes.txt", mime_type="text/plain"),
            dict(id="file2", name="report.pdf", mime_type="application/pdf", size=len(pdf)),
        ]
        server.messages["hello"] = dict(
            fixture.HELLO, message="", file_ids=["file1", "file2"], metadata={"files": files}
        )
        cfg = Config()
        cfg.settings.update(
            disposableLinks=True, qubesDocuments="documents", remember=False, notifications=False
        )
        send = self.enterContext(patch("matty.qubes.send_file", return_value=True))

        def probe(win, client):
            self.win = win
            win.requestActivate()
            client.api.offline = False  # Only the loopback fixture is configured.
            opened = QSignalSpy(client.openChat)
            QTimer.singleShot(0, lambda: client.login(server.url, "token", "", server.token, ""))
            self.assertTrue(opened.wait(4000), client.error)
            QTest.qWait(350)
            self.focus("homeResume")
            self.press("OK")
            menu = win.findChild(QObject, "qubeFiles")
            confirm = win.findChild(QObject, "confirmQubeFile")

            def choose_pdf():
                self.assertTrue(self.qml("chat.onTimeline"))
                for edge in (QEvent.KeyPress, QEvent.KeyRelease):
                    self.app.sendEvent(
                        win, QKeyEvent(edge, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0)
                    )
                QTest.qWait(550)  # Wait out double-tap detection and the menu transition.
                self.assertTrue(menu.property("visible"))
                self.assertEqual(menu.property("count"), 2)
                self.assertEqual(self.qml("ui.activeFocusItem.text"), "notes.txt")
                self.press("Down")
                self.assertEqual(self.qml("ui.activeFocusItem.text"), "report.pdf")
                self.press("OK")
                self.assertFalse(menu.property("visible"))
                self.assertTrue(confirm.property("visible"))
                self.assertIn("documents", confirm.property("title"))
                self.assertIn("report.pdf", confirm.property("message"))
                self.focus("cancelconfirmQubeFileButton")

            choose_pdf()
            self.press("Back")
            self.assertFalse(confirm.property("visible"))
            self.assertIsNone(client.qubes.pending)
            choose_pdf()
            self.assertFalse(any(path.startswith("/files/") for _, path, *_ in server.calls))
            send.assert_not_called()
            self.press("Right", "OK")
            send.assert_called_once_with("documents", "pdf", pdf, client.qubes._result)
            self.assertTrue(self.qml("chat.onTimeline && !ui.popupFocused"))

        self.assertEqual(_window(self.app, cfg, "Bigscreen", probe=probe), 0)
        self.assertFalse(server.errors, server.errors)

    def test_dictation_preview_draft_and_conversation_change(self):
        # A tiny pipe peer and in-memory input exercise Qt capture and process
        # handling without ever opening the real microphone or loading a model.
        root = Path(os.environ["HOME"])
        (root / "model.int8.onnx").touch()
        worker = root / "fake.py"
        worker.write_text(
            "import sys\n"
            "assert sys.stdin.buffer.readline().startswith(b'[\"')\n"
            'print(\'{"partial":"tomorrow"}\', flush=True)\n'
            "assert sys.stdin.buffer.read() == b'pcm!'\n"
            'print(\'{"final":"Tomorrow morning."}\')\n'
        )
        self.enterContext(patch("matty.dictation.find_spec"))
        self.enterContext(patch("matty.dictation.MODEL", root))
        self.enterContext(patch("matty.dictation._WORKER", worker))
        microphone = self.enterContext(patch("matty.dictation.microphone"))

        def fake_mic(parent):
            buf = QBuffer(parent)
            buf.setData(b"pcm!")
            buf.open(QIODevice.ReadOnly)
            mic = Mock()
            mic.start.return_value = buf
            return mic

        microphone.side_effect = fake_mic

        def probe(win, client):
            self.tv(win, client)
            speech = QQmlEngine.contextForObject(win).contextProperty("dictation")
            commits = QSignalSpy(speech.committed)
            posted = QSignalSpy(client.posted)
            self.press("F9")
            microphone.assert_not_called()
            self.press("OK")
            editor = win.findChild(QObject, "composer")
            editor.setProperty("text", "see you!")
            editor.setProperty("cursorPosition", 7)
            QTest.keyPress(win, Qt.Key_MediaRecord)
            self.assertTrue(speech.listening)
            for _ in range(40):
                if speech.preview:
                    break
                QTest.qWait(50)
            self.assertEqual(speech.preview, "tomorrow")
            self.assertEqual(editor.property("text"), "see you!")
            self.qml("chat.submit()")
            QTest.keyRelease(win, Qt.Key_MediaRecord)
            self.assertFalse(speech.listening)
            self.assertTrue(commits.count() or commits.wait(3000))
            self.assertEqual(client.currentDraft(), "see you tomorrow morning!")
            self.assertEqual(editor.property("cursorPosition"), 24)
            self.focus("composer")
            # Pressed again at once: the first text arrives during the second recording.
            for turn in range(2):
                QTest.keyPress(win, Qt.Key_F9)
                self.assertTrue(speech.listening)
                if not turn:
                    QTest.keyRelease(win, Qt.Key_F9)
                    speech._tail.stop()
                    speech._finish()
            self.assertTrue(commits.wait(3000))
            self.assertEqual(client.currentDraft(), "see you tomorrow morning tomorrow morning!")
            self.assertTrue(speech.listening)
            editor.setProperty("text", "see you tomorrow morning!")
            self.assertFalse(speech.busy)
            QTest.keyRelease(win, Qt.Key_F9)
            QTest.keyPress(win, Qt.Key_F9)
            self.assertTrue(speech.listening)
            client.selectChannel("lounge" if client.channelId != "lounge" else "announcements")
            QTest.qWait(120)
            self.assertFalse(speech.busy)
            QTest.keyRelease(win, Qt.Key_F9)
            QTest.qWait(120)
            self.assertEqual(commits.count(), 2)
            self.assertEqual(posted.count(), 0)
            self.assertFalse(client.currentDraft())

            # A muted bridge that is awaiting unmute confirmation must
            # cancel a hold and prevent the next press from opening input.
            client._settings["allowWebRTC"] = True
            client.voice._number = 1
            client.voice.changed.emit()
            self.assertTrue(self.qml("ui.inCall && ui.call.muted"))
            QTest.keyPress(win, Qt.Key_F9)
            self.assertTrue(speech.listening)
            client.voice._requested_state = (True, False)
            client.voice.changed.emit()
            self.assertFalse(speech.busy)
            QTest.keyRelease(win, Qt.Key_F9)
            microphone.reset_mock()
            self.press("F9")
            microphone.assert_not_called()
            client.voice._requested_state = None
            client.voice._number = -1
            client.voice.changed.emit()
            self.assertEqual(commits.count(), 2)
            # A quit can follow device loss before the worker sends finished.
            speech.start()
            child = speech._takes[-1].job
            self.assertTrue(child.waitForStarted(2000))
            speech.cancel()
            speech.close()
            self.assertEqual(child.state(), QProcess.NotRunning)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_desktop_dictation_missing_assets_or_microphone_preserves_draft(self):
        def probe(win, client):
            self.win = win
            win.showNormal()
            win.requestActivate()
            client.demo()
            QTest.qWait(260)
            self.qml("chat.remoteWrite()")
            self.focus("composer")
            editor = win.findChild(QObject, "composer")
            editor.setProperty("text", "unsent")
            speech = QQmlEngine.contextForObject(win).contextProperty("dictation")
            notices = QSignalSpy(speech.notice)
            with patch("matty.dictation.microphone", return_value=None) as mic:
                with patch("matty.dictation.MODEL", Path("/nonexistent")):
                    self.press("F9")
                mic.assert_not_called()
                self.assertEqual(notices.count(), 1)
                self.assertIn("Offline dictation", notices.at(0)[0])
                with patch("matty.dictation.Path") as path, patch("matty.dictation.find_spec") as spec:
                    path.return_value.is_file.return_value = True
                    spec.return_value = None
                    self.press("F9")
                    mic.assert_not_called()
                    self.assertEqual(notices.count(), 2)
                    spec.return_value = Mock()
                    self.press("F9")
                mic.assert_called_once_with(speech)
                self.assertEqual(notices.count(), 3)
                self.assertIn("Microphone", notices.at(2)[0])
            self.assertFalse(speech.busy or speech.listening)
            self.assertEqual(client.currentDraft(), "unsent")

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)

    def test_inbox_and_explicit_search(self):
        def probe(win, client):
            self.tv(win, client)
            self.press("Down", "Right", "OK")
            self.assertTrue(self.qml("finder.inbox && !finder.filtering && !keyboard.visible"))
            self.assertTrue(self.qml("activeFocusItem.objectName.startsWith('finderResult-')"))
            self.assertTrue(self.qml("finder.width===ui.width && finder.height===ui.height"))
            self.press("Left", "OK")
            self.focus("finderQuery")
            self.assertFalse(self.qml("keyboard.visible"))
            self.press("Close")
            self.assertTrue(self.qml("finder.inbox && !finder.filtering && finder.visible"))
            self.press("Right", "OK")
            self.focus("pickRecipientsButton")
            self.assertFalse(self.qml("keyboard.visible"))
            self.press("Back")
            self.assertTrue(self.qml("finder.inbox && finder.visible"))
            self.press("OK")
            self.assertTrue(self.qml("chat.onTimeline && chat.visible && !finder.visible"))
            self.assertEqual(client.channel["type"], "D")
            self.assertFalse(self.qml("keyboard.visible"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_sidebar_columns_restore_highlight_without_activating(self):
        def probe(win, client):
            self.tv(win, client)
            self.press("Down", "OK", "Down")
            self.focus("channel-announcements")
            self.press("Left")
            self.focus("sidebarSearch")
            for name in ("sidebarThreads", "sidebarSaved", "sidebarMumble"):
                self.press("Down")
                self.focus(name)
            self.press("Left")
            self.focus("team-north")
            self.press("Up")
            self.focus("directMessages")
            self.assertTrue(self.qml("activeFocusItem.contentItem.drawing.length>0"))
            self.press("Right")
            self.focus("sidebarMumble")
            client.navigation.emit()  # Rebuild delegates while the middle column has focus.
            QTest.qWait(120)
            self.press("Right")
            self.focus("channel-announcements")
            self.app.sendEvent(win, QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.NoModifier, "", True))
            self.focus("channel-announcements")
            self.assertEqual(client.channelId, "lounge")
            self.assertFalse(self.qml("ui.popupFocused || finder.visible"))
            client.setting("controller", "Keyboard")
            self.press("Left", "Left", "Right")
            self.focus("sidebarMumble")
            self.press("Right", "Return")
            self.assertEqual(client.channelId, "announcements")
            self.assertTrue(self.qml("chat.onTimeline"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_earlier_button_releases_focus_on_down_back_ok_and_prepend(self):
        def probe(win, client):
            self.tv(win, client)
            client.raw = {
                f"p{i}": dict(
                    id=f"p{i}",
                    channel_id="lounge",
                    user_id="finn" if i % 2 else "mara",
                    create_at=1700000000000 + 60000 * i,
                    message=f"Post {i}",
                )
                for i in range(10)
            }
            client._render()
            self.press("Return")
            QTest.qWait(250)
            timeline = win.findChild(QObject, "timeline")

            def expect_post(index, key):
                self.assertTrue(self.qml("chat.onTimeline"))
                self.assertEqual(timeline.property("currentIndex"), index)
                self.assertEqual(timeline.property("okTarget"), key)

            # Show the real history header while keeping the demo transport
            # offline. Only the test controls when an earlier page arrives.
            with patch.object(client, "_demo", False), patch.object(client, "load") as load:
                client.changed.emit()
                self.press(*(["Up"] * 9))
                expect_post(0, "p0")
                self.press("Up")
                self.focus("earlierMessages")
                self.assertFalse(self.qml("chat.onTimeline"))
                self.press("Down")
                expect_post(0, "p0")
                self.press("Down")
                expect_post(1, "p1")
                self.press("Up", "Up", "Back")
                expect_post(0, "p0")
                load.assert_not_called()
                self.press("Up", "OK")
                load.assert_called_once_with("p0")
                expect_post(0, "p0")
                self.press("Up")
                self.focus("earlierMessages")
                client.raw["prior"] = dict(client.raw["p0"], id="prior", create_at=1699999940000)
                client._render()
                QTest.qWait(180)
                expect_post(1, "p0")
                self.press("Up", "Up", "Up")
                self.focus("jumpToPresent")
                self.press("Down")
                expect_post(0, "prior")
                self.press("Up")
                self.focus("earlierMessages")
                client._reached_start = True
                client.changed.emit()
                QTest.qWait(120)
                self.assertFalse(win.findChild(QObject, "earlierMessages").isVisible())
                self.press("Down")
                expect_post(1, "p0")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_settings_z_order_reload_and_back(self):
        def probe(win, client):
            self.tv(win, client)
            self.press("Up", "Right", "Right", "OK")
            self.focus("choice_mode")
            self.press("Left", *(["Down"] * 5), "OK")
            self.focus("option_showThreadReplies")
            self.assertTrue(client.settings["showThreadReplies"])
            self.press("OK")
            self.focus("option_showThreadReplies")
            self.assertFalse(client.settings["showThreadReplies"])
            self.assertTrue(self.qml("home.visible && preferences.opened && ui.popupFocused"))
            self.press(*(["Down"] * 8))
            self.focus("chooseQuickReactions")
            self.press("OK")
            self.focus("reactionSlot0")
            self.assertTrue(self.qml("reactionDefaults.z > preferences.z && preferences.visible"))
            self.press("Back")
            self.focus("chooseQuickReactions")
            self.press("Close")
            self.focus("homeSettings")
            self.press("Down", "OK", "Left", "Left", "Left", "Down", "Down", "Down", "OK")
            self.assertTrue(self.qml("preferences.visible"))
            client.setting("showThreadReplies", True)
            QTest.qWait(170)
            self.press("Back")
            self.focus("workspaceSettings")
            self.press("Right")
            self.focus("sidebarSearch")
            self.press("Right")
            self.focus("channel-lounge")
            self.press("OK")
            self.assertTrue(self.qml("chat.onTimeline && !ui.popupFocused"))
            client.linkRequest.emit("https://example.invalid/path")
            QTest.qWait(350)
            self.focus("cancelconfirmLinkButton")
            with patch.object(client, "launch") as launch:
                self.press("OK")
                launch.assert_not_called()
                client.linkRequest.emit("https://example.invalid/path")
                QTest.qWait(350)
                self.press("Right", "OK")
                launch.assert_called_once_with("https://example.invalid/path", "Browser")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_incoming_work_matches_a_full_render(self):
        def probe(win, client):
            self.tv(win, client)
            client.selectChannel("lounge")

            def compare():
                actual = client.posts
                client._render()
                self.assertEqual(client.posts, actual)

            stamp = max(row["create_at"] for row in client.posts)
            parent = dict(
                id="root22", create_at=stamp + 1, message="First", user_id="finn", channel_id="lounge"
            )
            with patch("matty.client.decorate", wraps=decorate) as render:
                client.updatePost(parent)
                self.assertEqual(render.call_count, 1)
            compare()
            client.updatePost(
                dict(parent, id="reply22", user_id="mara", root_id="root22", create_at=stamp + 2)
            )
            compare()
            client.updatePost(dict(parent, message="Changed"))
            compare()
            client.react("reply22", "heart")
            compare()
            client.updatePost(dict(parent, delete_at=stamp + 3))
            compare()
            self.assertNotIn("reply22", client.raw)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
