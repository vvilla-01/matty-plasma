"""Confinement and remote input contracts for the isolated player."""

import os
import runpy
import stat
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QEvent, Qt, QUrl
from PySide6.QtGui import QKeyEvent

from matty.twitch_view import TwitchWindow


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
        TwitchWindow.present(win)
        self.assertEqual([win.hide.call_count, win.show.call_count], [2, 2])
        win.isActiveWindow.return_value = True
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
