"""Private player route, authenticated ticket, process and lifecycle checks."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtWidgets import QApplication

from matty.plugin import BASE, Plugin
from matty.sso_process import PlayerProcess
from matty.twitch import PLAYER, Twitch, player_line, player_url, site_host

SITE = "https://chat.example.com/team"
LOGIN = "dave_tv"
PATH = PLAYER + "dave_tv.1790942520000.b8991994b80358ca22b652c037bb50cb"
ANSWER = {"parent": "chat.example.com", "url": PATH}
OUTSIDE = "https://www.twitch.tv/dave_tv"


class Client(QObject):
    accountEnded = Signal(str)
    panelChanged = Signal()
    prefs = Signal()
    playbackChanged = Signal()
    pluginVideoRequested = Signal()
    feedback = Signal(str)

    def __init__(self):
        super().__init__()
        self.signedIn = self.bigscreen = True
        self.template = self.isDemo = False
        self.settings = dict(embedTwitch=True, disposableLinks=False)
        self.openLink = Mock()
        self.openLinkIn = Mock()
        self._schedule_trim = Mock()
        api = SimpleNamespace(
            base=SITE, token="secret", my_id="user", offline=False, demo=False, epoch=1, request=Mock()
        )
        self.plugin = p = Plugin(api)
        p._access = dict(version="4.7.0", contract=4, access="linked", configured=True)
        p._snapshot = dict(twitchEmbed=True, streams=[dict(source="twitch", twitchLogin=LOGIN)])
        self._active = SimpleNamespace(api=api, site=SITE, plugin=p, serial="alpha", closed=False)
        self.playback = Mock(active=False)


class TwitchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.c = Client()
        self.p = self.c.plugin
        self.t = Twitch(self.c)
        self.process = self.enterContext(patch("matty.sso_process.PlayerProcess"))
        self.addCleanup(self.p.reset)
        self.addCleanup(self.t.stop)

    def watch(self):
        self.t.watch(LOGIN)
        method, path, cb, body = self.p.api.request.call_args.args
        self.assertEqual((method, path, body), ("POST", BASE + "/twitch/watch", {"login": LOGIN}))
        self.assertTrue(self.t.waiting)
        return cb

    def test_strict_parent_route_and_ticket(self):
        self.assertEqual(player_url(SITE, LOGIN, ANSWER), SITE + PATH)
        self.assertEqual(site_host("https://127.0.0.1:49100"), "127.0.0.1")
        for bad in (
            "http://localhost",
            "https://192.0.2.1",
            "https://127.1",
            "https://a.com:999",
            "https://user@a.com",
            "https://a.com/../x",
        ):
            self.assertFalse(site_host(bad))
        for bad in (
            "//other" + PATH,
            PATH + "&r=bad",
            PATH + "\n",
            PATH + "#frag",
            PATH.replace("dave_tv", "other"),
            None,
        ):
            self.assertFalse(player_url(SITE, LOGIN, dict(ANSWER, url=bad)))
        self.assertFalse(player_url(SITE, LOGIN, dict(ANSWER, parent="other")))
        with self.assertRaises(ValueError):
            player_line(SITE + PATH + "\n", False)
        self.assertEqual(
            player_line(SITE + PATH, False, "a1-b2"), b"PlayerOver a1-b2 " + (SITE + PATH).encode() + b"\n"
        )
        for tv, below in ((True, "a1"), (False, "a b"), (False, "a\n"), (False, "x" * 65)):
            with self.assertRaises(ValueError):
                player_line(SITE + PATH, tv, below)

    def test_no_requests_on_offline_unlisted_or_template(self):
        self.t.watch("another")
        self.t.watch(LOGIN + "/../test")
        self.p.api.offline = True
        self.t.watch(LOGIN)
        self.p.api.offline = False
        self.c.template = True
        self.t.watch(LOGIN)
        self.c.openLink.assert_not_called()
        self.p.api.request.assert_not_called()

    def test_privacy_version_and_access_fall_back_without_ticket(self):
        for config, key, value in (
            (self.c.settings, "embedTwitch", False),
            (self.c.settings, "disposableLinks", True),
            (self.p._access, "version", "4.5.99"),
            (self.p._access, "access", "locked"),
            (self.p._snapshot, "twitchEmbed", False),
        ):
            with patch.dict(config, {key: value}):
                self.c.openLink.reset_mock()
                self.t.watch(LOGIN)
                self.c.openLink.assert_called_once_with(OUTSIDE)
        self.p.api.request.assert_not_called()

    def test_rejected_embed_only_offers_public_channel(self):
        self.watch()(dict(ANSWER, parent="other"), "", 200, {})
        self.c.openLink.assert_called_once_with(OUTSIDE)
        self.c.openLink.reset_mock()
        self.watch()({"code": "watch_only"}, "refused", 403, {})
        self.c.openLink.assert_called_once_with(OUTSIDE)
        self.c.openLink.reset_mock()
        self.watch()({}, "busy", 429, {})
        self.c.openLink.assert_not_called()
        self.process.assert_not_called()

    def test_switch_while_waiting_drops_late_ticket(self):
        cb = self.watch()
        self.c._active = None
        self.c.panelChanged.emit()
        cb(ANSWER, "", 200, {})
        self.assertFalse(self.t.active)
        self.process.assert_not_called()

    def test_disconnect_cancels_pending_ticket_including_external_fallback(self):
        self.assertFalse(self.t.protectOutput())
        for reply, status in ((ANSWER, 200), ({"code": "watch_only"}, 403)):
            cb = self.watch()
            self.assertTrue(self.t.protectOutput())
            cb(reply, "", status, {})
            self.assertFalse(self.t.active)
        self.process.assert_not_called()
        self.c.openLink.assert_not_called()

    def test_disconnect_mutes_browser_even_when_other_server_is_active(self):
        self.watch()(ANSWER, "", 200, {})
        self.c._active = None
        self.c.panelChanged.emit()
        self.assertTrue(self.t.protectOutput())
        self.process.return_value.protectOutput.assert_called_once_with()
        self.process.return_value.close.assert_not_called()
        self.assertTrue(self.t.owns(self.p))

    def test_tv_protection_is_mute_only_and_unmute_is_manual(self):
        from matty.twitch_view import TwitchWindow

        page = Mock()
        tell = Mock()
        window = SimpleNamespace(tv=True, buttons=[Mock()], bar=Mock(), page=lambda: page, tell=tell)
        window._set_muted = lambda value: TwitchWindow._set_muted(window, value)
        for _ in range(2):
            TwitchWindow.protectOutput(window)
        self.assertEqual([x.args for x in page.setAudioMuted.call_args_list], [(True,), (True,)])
        window.buttons[0].setText.assert_called_with("Unmute")
        window.bar.show.assert_called()
        page.isAudioMuted.return_value = True
        TwitchWindow.mute(window)
        page.setAudioMuted.assert_called_with(False)
        window.buttons[0].setText.assert_called_with("Mute")
        self.assertEqual([x.args for x in tell.call_args_list], [("M",), ("M",), ("U",)])

    def until(self, condition):
        end = time.monotonic() + 4
        while not condition() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(condition())

    def test_private_pipe_commands_wait_for_the_initial_ticket(self):
        d = self.enterContext(tempfile.TemporaryDirectory())
        program = Path(d) / "browser"
        self.enterContext(patch("matty.sso_process.HELPER", str(program)))
        sound = "unix:/run/user/7/matty-plasma-sound/12-34"
        self.enterContext(patch.dict(os.environ, PULSE_SERVER=sound))
        line = player_line(SITE + PATH, True)
        program.write_text(
            "#!/usr/bin/python3 -IB\nimport sys,os\n"
            f"assert os.environ['PULSE_SERVER']=={sound!r}\n"
            f"assert sys.stdin.buffer.raw.readline(4160)=={line!r}\n"
            "assert os.read(0, 1)==b'M'\n"
            "os.write(1, b'M')\n"
            "assert b''.join(os.read(0, 1) for _ in range(3))==b'USM'\n"
            "os.write(1, b'UA')\n"
            "assert os.read(0, 1)==b'S'\n"
        )
        program.chmod(0o700)
        result, told = [], []
        flow = PlayerProcess(line, lambda outside, error: result.append((outside, error)), told.append)
        flow.show()
        flow.protectOutput()
        self.until(lambda: told)
        self.assertEqual(told, ["M"])
        flow.unmute()
        flow.present()
        flow.protectOutput()
        self.until(lambda: len(told) == 3)
        self.assertEqual(told, ["M", "U", "A"])
        self.assertFalse(result)
        flow.present()
        self.until(lambda: result)
        self.assertEqual(result, [(False, "")])

    def test_private_pipe_expects_an_answer_to_each_mute(self):
        d = self.enterContext(tempfile.TemporaryDirectory())
        program = Path(d) / "browser"
        program.write_text(
            "#!/usr/bin/python3 -IB\nimport os,sys\nsys.stdin.buffer.raw.readline()\n"
            "while x := os.read(0, 1): os.write(1, x)\n"
        )
        program.chmod(0o700)
        self.enterContext(patch("matty.sso_process.HELPER", str(program)))
        result, told = [], []
        flow = PlayerProcess(player_line(SITE + PATH, True), lambda *end: result.append(end), told.append)
        flow.show()
        self.until(lambda: not flow.line)
        for i in range(100):
            flow.unmute() if i % 2 else flow.protectOutput()
            self.until(lambda: len(told) > i)
        self.assertEqual("".join(told), "MU" * 50)
        self.assertFalse(result)
        flow.close()

    def test_a_closed_player_reports_nothing_more(self):
        d = self.enterContext(tempfile.TemporaryDirectory())
        program = Path(d) / "browser"
        program.write_text(
            "#!/usr/bin/python3 -IB\nimport os,sys\nsys.stdin.buffer.raw.readline()\n"
            "os.write(1, b'AMU')\nos.read(0, 1)\n"
        )
        program.chmod(0o700)
        self.enterContext(patch("matty.sso_process.HELPER", str(program)))
        result, told = [], []

        def stop(letter):
            told.append(letter)
            flow.close()

        flow = PlayerProcess(player_line(SITE + PATH, True), lambda *end: result.append(end), stop)
        flow.show()
        self.until(lambda: told)
        # As 0.40.0 starts it.
        flow = PlayerProcess(player_line(SITE + PATH, True), lambda *end: result.append(end))
        flow.show()
        self.until(lambda: not flow.line)
        for _ in range(40):
            self.app.processEvents()
            time.sleep(0.005)
        self.assertEqual((told, result), (["A"], []))
        flow.close()

    def test_private_pipe_ends_a_player_that_says_anything_else_or_too_much(self):
        d = self.enterContext(tempfile.TemporaryDirectory())
        program = Path(d) / "browser"
        self.enterContext(patch("matty.sso_process.HELPER", str(program)))
        for body in (
            "os.write(1, b'Mx')",
            "os.write(1, b'\\xff')",
            "os.write(1, b'M\\n')",
            "os.write(1, b'A' * 33)",
            "[(os.write(1, b'MU'), time.sleep(.001)) for _ in range(40)]",
        ):
            with self.subTest(body=body):
                program.write_text(
                    "#!/usr/bin/python3 -IB\nimport os,sys,time\nsys.stdin.buffer.raw.readline()\n"
                    + body
                    + "\nos.read(0, 1)\n"
                )
                program.chmod(0o700)
                result, told = [], []
                flow = PlayerProcess(
                    player_line(SITE + PATH, True), lambda *end: result.append(end), told.append
                )
                flow.show()
                self.until(lambda: result)
                self.assertEqual([(outside, bool(error)) for outside, error in result], [(False, True)])
                self.assertLessEqual(len(told), 40)
                self.assertIsNone(flow.told)

    def test_playback_stays_with_owner_and_ends_on_lost_access(self):
        self.watch()(ANSWER, "", 200, {})
        self.process.return_value.show.assert_called_once()
        self.assertEqual(self.process.call_args.args[0], b"PlayerTV " + (SITE + PATH).encode() + b"\n")
        self.c._active = None
        self.c.panelChanged.emit()
        self.c.accountEnded.emit("beta")
        self.assertTrue(self.t.owns(self.p))
        self.p._snapshot["twitchEmbed"] = False
        self.p.cardsChanged.emit()
        self.process.return_value.close.assert_called_once()
        self.assertFalse(self.t.active)

    def test_desktop_player_floats_over_matty_as_long_as_it_plays(self):
        self.c.window = Mock()
        line = (SITE + PATH).encode() + b"\n"
        with patch("matty.twitch.lower", return_value=Mock()) as tie:
            tie.return_value.name = "a1-b2"
            self.watch()(ANSWER, "", 200, {})
            tie.assert_not_called()  # A TV shows it full screen.
            self.t.stop()
            self.c.bigscreen = False
            self.watch()(ANSWER, "", 200, {})
            tie.assert_called_once_with(self.c.window)
            self.assertEqual(self.process.call_args.args[0], b"PlayerOver a1-b2 " + line)
            tie.return_value.close.assert_not_called()
            self.t.stop()
            tie.return_value.close.assert_called_once_with()
            tie.return_value = None
            self.watch()(ANSWER, "", 200, {})
            self.assertEqual(self.process.call_args.args[0], b"Player " + line)

    def test_return_from_player_restores_current_window_only(self):
        restored = []
        self.t.returnRequested.connect(lambda: restored.append(self.t.active))
        self.watch()(ANSWER, "", 200, {})
        self.process.call_args.args[1](False, "")
        self.assertEqual(restored, [False])
        self.watch()(ANSWER, "", 200, {})
        stale = self.process.call_args.args[1]
        self.t.stop()
        self.watch()(ANSWER, "", 200, {})
        stale(False, "")
        self.assertTrue(self.t.active)
        self.process.call_args.args[1](True, "")
        self.watch()(ANSWER, "", 200, {})
        self.c._active = None
        self.c.panelChanged.emit()
        self.assertTrue(self.t.active)
        self.process.call_args.args[1](False, "")
        self.assertFalse(self.t.active)
        self.assertEqual(restored, [False])

    def test_player_put_away_keeps_playing_and_comes_back(self):
        shown = []
        self.t.returnRequested.connect(lambda: shown.append(self.t.playing))
        self.watch()
        self.assertFalse(self.t.playing)
        # Choosing a stream that is still starting cancels it.
        self.t.watch(LOGIN)
        self.assertFalse(self.t.active)
        self.watch()(ANSWER, "", 200, {})
        browser, told = self.process.return_value, self.process.call_args.args[2]
        self.assertTrue(self.t.playing)
        told("A")
        told("A")
        self.assertEqual(shown, [True], "A page must not be able to raise Matty again and again")
        self.t.watch(LOGIN)
        browser.present.assert_called_once_with()
        browser.close.assert_not_called()
        self.assertEqual(self.p.api.request.call_count, 2)
        # Another server is in front. The controls still belong to the stream.
        self.c._active = None
        self.c.panelChanged.emit()
        told("A")
        self.assertEqual(shown, [True, True])
        self.t.present()
        self.assertEqual(browser.present.call_count, 2)

    def test_player_that_ends_out_of_sight_does_not_take_the_screen(self):
        shown = Mock()
        self.watch()(ANSWER, "", 200, {})
        finished, told = self.process.call_args.args[1:]
        told("A")
        self.t.returnRequested.connect(shown)
        finished(False, "")
        self.assertFalse(self.t.active or self.t.playing)
        shown.assert_not_called()

    def test_open_on_twitch_works_with_another_server_in_front(self):
        self.watch()(ANSWER, "", 200, {})
        finished = self.process.call_args.args[1]
        self.c._active = None
        finished(True, "")
        self.assertFalse(self.t.active)
        self.c.openLinkIn.assert_called_once_with(OUTSIDE, "Browser")

    def test_mute_state_comes_from_the_player(self):
        self.t.toggleMute()
        self.watch()(ANSWER, "", 200, {})
        browser, told = self.process.return_value, self.process.call_args.args[2]
        changed = Mock()
        self.t.changed.connect(changed)
        self.t.toggleMute()
        browser.protectOutput.assert_called_once_with()
        self.assertFalse(self.t.muted)
        told("M")
        told("M")
        self.assertTrue(self.t.muted)
        changed.assert_called_once_with()
        self.t.toggleMute()
        browser.unmute.assert_called_once_with()
        told("U")
        self.assertFalse(self.t.muted)
        told("M")
        self.t.stop()
        self.assertFalse(self.t.muted)

    def test_dictation_unmutes_only_what_it_muted(self):
        self.t.hush(True)
        self.t.hush(False)
        self.watch()(ANSWER, "", 200, {})
        browser, told = self.process.return_value, self.process.call_args.args[2]
        self.t.hush(True)
        browser.protectOutput.assert_called_once_with()
        told("M")
        # The button still shows their own choice.
        self.assertFalse(self.t.muted)
        self.t.hush(False)
        browser.unmute.assert_called_once_with()
        told("U")
        # Headphones unplugged, or muted by hand, while someone dictates.
        for other in (self.t.protectOutput, self.t.toggleMute):
            browser.unmute.reset_mock()
            self.t.hush(True)
            told("M")
            other()
            self.assertTrue(self.t.muted)
            self.t.hush(False)
            browser.unmute.assert_not_called()
            told("U")
        # Already muted before, and unmuted by hand meanwhile.
        told("M")
        self.t.hush(True)
        self.t.hush(False)
        browser.unmute.assert_not_called()
        self.t.hush(True)
        self.t.toggleMute()
        browser.unmute.assert_not_called()
        self.t.hush(False)
        browser.unmute.assert_called_once_with()

    def test_bar_shows_the_owner_stream_and_keeps_its_last_picture(self):
        row = self.p._snapshot["streams"][0]
        row.update(handle="tw1", title="Dave plays")
        pictures = self.enterContext(patch.object(Plugin, "preview", return_value="image://one"))
        self.assertEqual((self.t.title, self.t.picture), ("", ""))
        self.watch()
        self.assertEqual((self.t.title, self.t.picture), ("Dave plays", ""))
        pictures.assert_not_called()
        self.p.api.request.call_args.args[2](ANSWER, "", 200, {})
        self.assertEqual(self.t.picture, "image://one")
        pictures.assert_called_with("stream", "tw1")
        details = Mock()
        self.t.detailsChanged.connect(details)
        # The next still is on its way.
        pictures.return_value = ""
        row["title"] = ""
        self.p.imagesChanged.emit()
        details.assert_called_once_with()
        self.assertEqual((self.t.title, self.t.picture), (LOGIN, "image://one"))
        self.t.stop()
        self.assertEqual((self.t.title, self.t.picture), ("", ""))
        details.reset_mock()
        self.p.imagesChanged.emit()
        details.assert_not_called()

    def test_external_and_disposable_link_switch(self):
        self.watch()(ANSWER, "", 200, {})
        self.process.call_args.args[1](True, "")
        self.c.openLinkIn.assert_called_once_with(OUTSIDE, "Browser")
        self.c.openLink.assert_not_called()
        self.watch()(ANSWER, "", 200, {})
        self.c.settings["disposableLinks"] = True
        self.c.prefs.emit()
        self.assertFalse(self.t.active)

    def test_mutual_exclusion_with_clip_and_signout(self):
        self.c.playback.active = True
        self.watch()(ANSWER, "", 200, {})
        self.c.playback.stop.assert_called_once()
        self.c.playbackChanged.emit()
        self.assertFalse(self.t.active)
        self.c.playback.active = False
        self.watch()(ANSWER, "", 200, {})
        self.c.accountEnded.emit("alpha")
        self.assertFalse(self.t.active)

    def test_private_pipe_never_accepts_browser_data(self):
        d = self.enterContext(tempfile.TemporaryDirectory())
        program = Path(d) / "browser"
        self.enterContext(patch("matty.sso_process.HELPER", str(program)))
        self.enterContext(patch.dict(os.environ, MATTY_TEST_SECRET="private"))
        for action, want_outside, want_error in (
            ("sys.exit(0)", False, False),
            ("sys.exit(3)", True, False),
            ("print('illegal')", False, True),
        ):
            program.write_text(
                "#!/usr/bin/python3 -IB\nimport sys,os\nassert len(sys.argv)==1 and 'MATTY_TEST_SECRET' not in os.environ\nassert sys.stdin.buffer.readline().startswith(b'PlayerTV https://chat.example.com/')\n"
                + action
                + "\n"
            )
            program.chmod(0o700)
            result = []
            flow = PlayerProcess(
                player_line(SITE + PATH, True),
                lambda outside, error: result.append((outside, bool(error))),
                self.fail,
            )
            flow.show()
            end = time.monotonic() + 4
            while not result and time.monotonic() < end:
                self.app.processEvents()
                time.sleep(0.005)
            self.assertEqual(result, [(want_outside, want_error)])

    def test_only_exact_root_and_twitch_subresources(self):
        from matty.twitch_view import RESOURCE, allowed

        page = QUrl(SITE + PATH)
        self.assertTrue(allowed(page, page, RESOURCE.ResourceTypeMainFrame))
        self.assertFalse(allowed(QUrl(SITE), page, RESOURCE.ResourceTypeMainFrame))
        self.assertTrue(
            allowed(QUrl("https://player.twitch.tv/?channel=test"), page, RESOURCE.ResourceTypeSubFrame)
        )
        self.assertTrue(allowed(QUrl("https://video.ttvnw.net/test"), page, RESOURCE.ResourceTypeMedia))
        for bad in (
            "file:///etc/hosts",
            "https://twitch.tv.bad.invalid",
            "http://player.twitch.tv",
            "https://evil@player.twitch.tv",
            SITE,
        ):
            self.assertFalse(allowed(QUrl(bad), page, RESOURCE.ResourceTypeScript))
