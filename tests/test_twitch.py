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
        window = SimpleNamespace(tv=True, buttons=[Mock()], bar=Mock(), page=lambda: page)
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

    def test_private_pipe_mute_waits_for_the_initial_ticket(self):
        d = self.enterContext(tempfile.TemporaryDirectory())
        program = Path(d) / "browser"
        self.enterContext(patch("matty.sso_process.HELPER", str(program)))
        sound = "unix:/run/user/7/matty-plasma-sound/12-34"
        self.enterContext(patch.dict(os.environ, PULSE_SERVER=sound))
        line = player_line(SITE + PATH, True)
        program.write_text(
            "#!/usr/bin/python3 -IB\nimport sys,os\n"
            f"assert os.environ['PULSE_SERVER']=={sound!r}\n"
            f"assert sys.stdin.buffer.raw.readline(4098)=={line!r}\n"
            "assert os.read(0, 1)==b'M'\n"
            "assert os.read(0, 1)==b'M'\n"
        )
        program.chmod(0o700)
        result = []
        flow = PlayerProcess(line, lambda outside, error: result.append((outside, error)))
        flow.show()
        flow.protectOutput()
        for _ in range(800):
            self.app.processEvents()
            if not flow.line:
                break
            time.sleep(0.005)
        flow.protectOutput()
        for _ in range(800):
            self.app.processEvents()
            if result:
                break
            time.sleep(0.005)
        self.assertEqual(result, [(False, "")])

    def test_playback_stays_with_owner_and_ends_on_lost_access(self):
        self.watch()(ANSWER, "", 200, {})
        self.process.return_value.show.assert_called_once()
        self.assertEqual(self.process.call_args.args[0], b"TwitchTV " + (SITE + PATH).encode() + b"\n")
        self.c._active = None
        self.c.panelChanged.emit()
        self.c.accountEnded.emit("beta")
        self.assertTrue(self.t.owns(self.p))
        self.p._snapshot["twitchEmbed"] = False
        self.p.cardsChanged.emit()
        self.process.return_value.close.assert_called_once()
        self.assertFalse(self.t.active)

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

    def test_external_and_disposable_link_switch(self):
        self.watch()(ANSWER, "", 200, {})
        self.process.call_args.args[1](True, "")
        self.c.openLink.assert_called_once_with(OUTSIDE)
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
                "#!/usr/bin/python3 -IB\nimport sys,os\nassert len(sys.argv)==1 and 'MATTY_TEST_SECRET' not in os.environ\nassert sys.stdin.buffer.readline().startswith(b'TwitchTV https://chat.example.com/')\n"
                + action
                + "\n"
            )
            program.chmod(0o700)
            result = []
            flow = PlayerProcess(
                player_line(SITE + PATH, True), lambda outside, error: result.append((outside, bool(error)))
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
