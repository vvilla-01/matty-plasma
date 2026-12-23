"""The bar that leads back to a Twitch stream, with a remote and on the desktop. Nothing is played."""

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QEvent, QObject, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QWindow
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config

ROW = dict(handle="tw1", title="Dave plays", source="twitch", twitchLogin="dave_tv")


class TwitchPlayer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def run_in(self, mode, check):
        def probe(win, client):
            self.win, self.twitch = win, client.twitch
            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            QTest.qWait(260)
            client.plugin._snapshot["streams"] = [ROW, *client.plugin.streams]
            check()

        self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)

    def play(self):
        t = self.twitch
        t._owner = SimpleNamespace(site="https://chat.example.com", plugin=t.client.plugin, closed=False)
        t._login, t._browser = "dave_tv", Mock()
        for signal in (t.client.plugin.changed, t.client.plugin.cardsChanged):
            signal.connect(t._snapshot)
        t.client.plugin.imagesChanged.connect(t.detailsChanged)
        t.changed.emit()
        t.detailsChanged.emit()
        QTest.qWait(60)
        return t._browser

    def qml(self, code):
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), self.win, code)
        result = expr.evaluate()[0]
        self.assertFalse(expr.hasError(), expr.error().toString())
        return result

    def item(self, name):
        found = self.win.findChild(QObject, name)
        self.assertIsNotNone(found, name)
        return found

    def press(self, *keys):
        for key in keys:
            QTest.keyClick(self.win, getattr(Qt, "Key_" + key))
            QTest.qWait(80)

    def hold(self, key):
        """A held key repeats as a release and a press."""
        for held, kinds in (
            (False, (QEvent.ShortcutOverride, QEvent.KeyPress)),
            *[(True, (QEvent.KeyRelease, QEvent.ShortcutOverride, QEvent.KeyPress))] * 4,
            (False, (QEvent.KeyRelease,)),
        ):
            for kind in kinds:
                QApplication.sendEvent(self.win, QKeyEvent(kind, key, Qt.NoModifier, "", held))
                QTest.qWait(5)

    def focus(self):
        return self.qml("ui.activeFocusItem?.objectName")

    def test_remote_reaches_the_bar_returns_to_the_stream_and_leaves_it_playing(self):
        def check():
            bar = self.item("twitchPlayback")
            self.assertFalse(bar.isVisible() or self.qml("ui.hasActivity"))
            start = self.focus()
            browser = self.play()
            self.assertTrue(bar.isVisible() and self.qml("ui.hasPlayback"))
            self.assertEqual(self.focus(), start, "A new bar must not take the remote")
            self.assertEqual(self.item("twitchTitle").property("text"), "Dave plays")
            self.press("Up")
            for _ in range(6):
                if self.focus() == "twitchReturn":
                    break
                self.press("Up")
            self.assertEqual(self.focus(), "twitchReturn")
            self.press("Up")
            self.assertEqual(self.focus(), "twitchReturn", "Nothing is above it without a call")
            self.press("Select")
            browser.present.assert_called_once_with()
            self.press("Left")
            self.assertEqual(self.focus(), "twitchMute")
            self.press("Select")
            browser.protectOutput.assert_called_once_with()
            self.twitch._told("M")
            self.assertIn("Muted", self.item("twitchState").property("text"))
            self.press("Select")
            browser.unmute.assert_called_once_with()
            self.press("Back")
            self.assertFalse(self.qml("ui.focusInActivity"))
            self.assertTrue(bar.isVisible())
            browser.close.assert_not_called()
            self.qml("twitchPlayback.focusControls()")
            self.press("Right")
            self.assertEqual(self.focus(), "twitchStop")
            self.press("Select")
            browser.close.assert_called_once_with()
            self.assertFalse(bar.isVisible())
            self.assertTrue(self.qml("ui.activeFocusItem.visible && !ui.focusInActivity"))

        self.run_in("Bigscreen", check)

    def test_stream_ending_behind_its_own_window_leaves_no_focus_on_the_hidden_bar(self):
        def check():
            for _ in range(2):
                self.play()
                self.qml("ui.focusActivity()")
                self.assertEqual(self.focus(), "twitchReturn")
                player = QWindow()
                player.resize(400, 300)
                player.show()
                player.requestActivate()
                QTest.qWait(60)
                self.assertFalse(self.win.isActive())
                self.twitch.stop()
                QTest.qWait(40)
                player.destroy()
                self.win.requestActivate()
                QTest.qWait(80)
                self.assertTrue(self.win.isActive())
                self.assertFalse(self.qml("ui.focusInActivity"), self.focus())
                self.assertTrue(self.qml("ui.activeFocusItem.visible"))

        for mode in ("Bigscreen", "Desktop"):
            with self.subTest(mode=mode):
                self.run_in(mode, check)

    def test_matty_comes_forward_when_the_player_is_put_away(self):
        def check():
            self.play()
            self.win.hide()
            QTest.qWait(40)
            self.twitch._told("A")
            QTest.qWait(80)
            self.assertTrue(self.win.isVisible() and self.win.isActive())
            self.assertTrue(self.item("twitchPlayback").isVisible())

        for mode in ("Bigscreen", "Desktop"):
            with self.subTest(mode=mode):
                self.run_in(mode, check)

    def test_media_keys_and_a_click_reach_the_stream_from_the_workspace(self):
        def check():
            browser = self.play()
            for keys, call in (
                ("MediaPause", browser.protectOutput),
                ("MediaTogglePlayPause", browser.protectOutput),
            ):
                call.reset_mock()
                self.press(keys)
                call.assert_called_once_with()
            self.press("MediaPlay")
            browser.unmute.assert_not_called()
            self.twitch._told("M")
            self.press("MediaPlay")
            browser.unmute.assert_called_once_with()
            browser.unmute.reset_mock()
            self.hold(Qt.Key_MediaTogglePlayPause)
            self.assertEqual(browser.unmute.call_count, 1)
            browser.unmute.reset_mock()
            self.item("twitchMute").forceActiveFocus()
            self.hold(Qt.Key_Space)
            self.assertEqual(browser.unmute.call_count, 1)
            for name in ("twitchStill", "twitchTitle"):
                browser.present.reset_mock()
                still = self.item(name)
                middle = still.mapToScene(QPointF(20, still.height() / 2)).toPoint()
                QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, middle)
                QTest.qWait(40)
                browser.present.assert_called_once_with()
            QTest.keyClick(self.win, Qt.Key_J, Qt.ControlModifier)
            QTest.qWait(40)
            self.assertEqual(self.focus(), "twitchReturn")
            browser.present.reset_mock()
            browser.unmute.reset_mock()
            self.press("F", "M")
            browser.present.assert_called_once_with()
            browser.unmute.assert_called_once_with()
            shown = self.qml("ui.showNav")
            self.press("Escape")
            self.assertFalse(self.qml("ui.focusInActivity"))
            self.assertEqual(self.qml("ui.showNav"), shown, "Escape belongs to the bar here")
            self.press("MediaStop")
            browser.close.assert_called_once_with()

        self.run_in("Desktop", check)


if __name__ == "__main__":
    unittest.main()
