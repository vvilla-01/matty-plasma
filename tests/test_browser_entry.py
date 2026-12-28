"""Confinement and remote input contracts for the isolated player."""

import os
import runpy
import select
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, Qt, QUrl
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.twitch import PLAYER, player_line
from matty.twitch_view import TwitchWindow

ROOT = Path(__file__).resolve().parents[1]
# Nothing answers there. The window and its controls work without a page.
URL = "https://127.0.0.1:49151" + PLAYER + "dave_tv.1790942520000.b8991994b80358ca22b652c037bb50cb"


class BrowserEntry(unittest.TestCase):
    def setUp(self):
        self.security = Mock()
        self.security.is_selinux_enabled.return_value = 1
        self.security.security_getenforce.return_value = 1
        self.security.getcon.return_value = (0, "test:test:matty_plasma_sso_t:s0")
        script = Path(__file__).resolve().parents[1] / "selinux/browser_entry.py"
        with patch.dict(sys.modules, selinux=self.security):
            self.launch = runpy.run_path(str(script))["main"]
        self.enterContext(patch.object(sys, "argv", [str(script)]))
        self.info = self.enterContext(patch("os.fstat", return_value=Mock(st_mode=stat.S_IFIFO)))
        self.execute = self.enterContext(patch("os.execve"))

    def test_worker_starts_in_same_process_with_fixed_command_and_display_only(self):
        with patch.dict(
            os.environ,
            clear=True,
            DISPLAY=":7",
            WAYLAND_DISPLAY="wayland-0",
            QT_QPA_PLATFORM="wayland",
            QT_PLUGIN_PATH="/tmp/plugins",
            QTWEBENGINE_DISABLE_SANDBOX="1",
            LD_PRELOAD="/tmp/override",
            HTTPS_PROXY="secret",
            HOME="/home/tester",
            DBUS_SESSION_BUS_ADDRESS="session",
            PULSE_SERVER="unix:/run/user/7/pulse/native",
        ):
            self.launch()
        self.execute.assert_called_once_with(
            "/usr/bin/python3",
            ["/usr/bin/python3", "-IB", "/usr/share/matty-plasma/tools/sso.py"],
            {
                "PATH": "/usr/bin:/bin",
                "DISPLAY": ":7",
                "WAYLAND_DISPLAY": "wayland-0",
                "QT_QPA_PLATFORM": "wayland",
            },
        )

    def test_sound_goes_through_the_filter_of_the_application(self):
        address = "unix:/run/user/7/matty-plasma-sound/12-34"
        with patch.dict(os.environ, clear=True, PULSE_SERVER=address):
            self.launch()
        self.assertEqual(self.execute.call_args.args[2], {"PATH": "/usr/bin:/bin", "PULSE_SERVER": address})

    def test_invalid_domain_mode_pipes_and_arguments_are_rejected(self):
        with patch.object(sys, "argv", ["sso", "extra"]):
            self.assertEqual(self.launch(), 1)
        self.security.security_getenforce.return_value = 0
        self.assertEqual(self.launch(), 1)
        self.security.security_getenforce.return_value = 1
        self.security.getcon.return_value = (0, "test:test:matty_plasma_t:s0")
        self.assertEqual(self.launch(), 1)
        self.security.getcon.return_value = (0, "test:test:matty_plasma_sso_t:s0")
        self.info.return_value.st_mode = stat.S_IFREG
        self.assertEqual(self.launch(), 1)
        self.execute.assert_not_called()


class RemoteWatch(unittest.TestCase):
    def test_down_only_focus_ok_repeat_cannot_confirm_up_and_back(self):
        win = Mock(tv=True, index=0, buttons=[Mock()])
        win.message.isVisible.return_value = win.bar.isVisible.return_value = False

        def key(code, repeat=False):
            event = QKeyEvent(QEvent.KeyPress, code, Qt.NoModifier, "", repeat)
            self.assertTrue(TwitchWindow.eventFilter(win, win, event))

        key(Qt.Key_Down)
        win._watch.assert_called_once_with("focus")
        key(Qt.Key_Select, True)
        win._watch.assert_called_once_with("focus")
        key(Qt.Key_Select)
        win._watch.assert_called_with("confirm")
        key(Qt.Key_Up)
        win._watch.assert_called_with("clear")
        win.bar.show.assert_called_once()
        for code in (Qt.Key_Back, Qt.Key_Close, Qt.Key_Escape):
            win.aside.reset_mock()
            key(code)
            win.aside.assert_called_once_with()
        win.close.assert_not_called()
        key(Qt.Key_MediaStop)
        win.close.assert_called_once_with()

    def test_back_puts_the_window_away_once_and_return_opens_it_in_front(self):
        win = Mock()
        TwitchWindow.aside(win)
        win.hide.assert_called_once_with()
        win.tell.assert_called_once_with("A")
        win.close.assert_not_called()
        win.isVisible.return_value = False
        TwitchWindow.aside(win)
        win.tell.assert_called_once()
        TwitchWindow.present(win)
        win.hide.assert_called_once()
        win.show.assert_called_once_with()
        # Open behind another window. Only a newly shown one comes to the front on Wayland.
        win.isVisible.return_value, win.isActiveWindow.return_value = True, False
        win.floats.return_value = False
        TwitchWindow.present(win)
        self.assertEqual([win.hide.call_count, win.show.call_count], [2, 2])
        # Above Matty it is in sight. Showing it again would move it back to the middle.
        win.floats.return_value = True
        TwitchWindow.present(win)
        self.assertEqual(win.hide.call_count, 2)
        win.floats.return_value, win.isActiveWindow.return_value = False, True
        TwitchWindow.present(win)
        self.assertEqual(win.hide.call_count, 2)

    def test_only_direct_twitch_frame_gets_focus_in_isolated_world(self):
        window = Mock(_selection=0)
        root = window.page.return_value.mainFrame.return_value
        other, target = Mock(), Mock()
        other.url.return_value = QUrl("https://player.twitch.tv.invalid/")
        target.url.return_value = QUrl("https://player.twitch.tv/?channel=test")
        root.children.return_value = [other, target]
        TwitchWindow._watch(window, "focus")
        root.runJavaScript.assert_not_called()
        other.runJavaScript.assert_not_called()
        target.runJavaScript.assert_called_once()
        script, world, _ = target.runJavaScript.call_args.args
        self.assertEqual(world, 1)
        self.assertTrue(script.endswith('("focus")'))


class PlayerWindow(unittest.TestCase):
    """The real window with Qt WebEngine, but without a page."""

    @classmethod
    def setUpClass(cls):
        if not os.geteuid():  # Chromium refuses its sandbox to root. No page is loaded here.
            os.environ["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
            cls.addClassCleanup(os.environ.pop, "QTWEBENGINE_DISABLE_SANDBOX", None)
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
        cls.app = QApplication.instance() or QApplication([])

    def open(self, tell, below=""):
        self.quit = self.enterContext(patch("matty.twitch_view.QCoreApplication.quit"))
        win = TwitchWindow(URL, False, tell, below)
        self.addCleanup(shiboken6.delete, win)
        win.show()
        win.activateWindow()
        self.assertTrue(QTest.qWaitForWindowActive(win, 3000))
        return win

    def test_back_escape_and_the_button_leave_it_running(self):
        told = []
        win = self.open(told.append)
        labels = [b.text() for b in win.buttons]
        self.assertEqual(labels, ["Mute", "Mini player", "Open on Twitch", "Close"])
        for leave in (
            lambda: QTest.mouseClick(win.buttons[1], Qt.LeftButton),
            lambda: QTest.keyClick(win, Qt.Key_Escape),
            lambda: QTest.keyClick(win.web, Qt.Key_Back),
        ):
            told.clear()
            leave()
            self.assertFalse(win.isVisible())
            self.assertEqual(told, ["A"])
            self.quit.assert_not_called()
            win.present()
            self.assertTrue(QTest.qWaitForWindowActive(win, 3000))
            self.assertEqual(told, ["A"])
        win.protectOutput()
        win.unmute()
        QTest.mouseClick(win.buttons[0], Qt.LeftButton)
        self.assertEqual(told, ["A", "M", "U", "M"])
        QTest.mouseClick(win.buttons[-1], Qt.LeftButton)
        self.assertFalse(win.isVisible())
        self.quit.assert_called()

    def test_every_new_window_is_tied_to_matty_again(self):
        ties = [Mock(), Mock(), Mock()]
        with patch("matty.twitch_view.upper", side_effect=ties) as upper:
            win = self.open(lambda letter: None, "a1-b2")
            self.assertLess(win.width(), 700)
            QTest.qWait(20)
            upper.assert_called_once_with(win.windowHandle(), "a1-b2")
            win.aside()
            ties[0].close.assert_called_once_with()
            win.present()
            QTest.qWait(20)
            self.assertIs(win.tie, ties[1])
            # Matty was hidden meanwhile, so nothing holds this window up any more.
            ties[1].holds.return_value = False
            with patch.object(win, "isActiveWindow", return_value=False):
                win.present()
            QTest.qWait(20)
            self.assertIs(win.tie, ties[2])
            win.finish()
            for tie in ties:
                tie.close.assert_called_once_with()

    def test_player_that_was_put_away_can_end(self):
        win = self.open(lambda letter: None)
        win.aside()
        self.quit.assert_not_called()
        win.finish()
        self.quit.assert_called_once_with()
        self.assertTrue(win.page().isAudioMuted())

    def test_back_ends_it_for_a_matty_that_cannot_bring_it_back(self):
        win = self.open(None)
        self.assertEqual([b.text() for b in win.buttons], ["Mute", "Open on Twitch", "Close"])
        win.protectOutput()
        QTest.keyClick(win, Qt.Key_Escape)
        self.assertFalse(win.isVisible())
        self.quit.assert_called()


@unittest.skipUnless(os.geteuid(), "Chromium refuses its sandbox to root")
class PlayerHelper(unittest.TestCase):
    """The packaged script on its own two pipes. Only the SELinux query is replaced."""

    START = """
import runpy, sys, types
sys.path.insert(0, sys.argv[1]); script = sys.argv[1] + "/selinux/sso.py"; sys.argv = [script]
import matty
sys.modules["selinux"] = types.SimpleNamespace(is_selinux_enabled=lambda: 0)
runpy.run_path(script, run_name="__main__")
"""

    def start(self, line):
        home = self.enterContext(tempfile.TemporaryDirectory())
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", XDG_RUNTIME_DIR=home, HOME=home)
        self.helper = self.enterContext(
            subprocess.Popen(
                [sys.executable, "-B", "-c", self.START, str(ROOT)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
                env=env,
            )
        )
        self.addCleanup(self.helper.kill)
        self.helper.stdin.write(line)

    def reply(self, wait):
        ready = select.select([self.helper.stdout], [], [], wait)[0]
        return os.read(self.helper.stdout.fileno(), 64) if ready else None

    def ask(self, letters):
        self.helper.stdin.write(letters)
        answer = b""
        while len(answer) < len(letters) and (part := self.reply(20)):
            answer += part
        return answer

    def test_letters_go_both_ways_and_the_end_of_the_pipe_ends_it(self):
        self.start(player_line(URL, False))
        self.assertEqual(self.ask(b"MU"), b"MU")
        self.helper.stdin.write(b"S")
        self.assertIsNone(self.reply(0.5))
        self.assertEqual(self.ask(b"M"), b"M")
        self.helper.stdin.close()
        self.assertEqual(self.helper.wait(10), 0)

    def test_name_of_matty_s_window_is_read_and_checked(self):
        self.start(player_line(URL, False, "a1-b2"))
        self.assertEqual(self.ask(b"MU"), b"MU")
        self.helper.stdin.close()
        self.assertEqual(self.helper.wait(10), 0)
        self.start(player_line(URL, False, "a1-b2").replace(b"a1-b2", b"a1_b2"))
        self.assertNotEqual(self.helper.wait(20), 0)

    def test_an_older_matty_hears_nothing(self):
        self.start(player_line(URL, True).replace(b"Player", b"Twitch", 1))
        self.helper.stdin.write(b"M")
        self.assertIsNone(self.reply(3))
        self.helper.stdin.write(b"x")
        self.assertEqual(self.helper.wait(20), 0)
        self.assertEqual(self.helper.stdout.read(), b"")


if __name__ == "__main__":
    unittest.main()
