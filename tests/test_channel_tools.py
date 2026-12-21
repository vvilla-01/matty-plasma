"""Channel tools should focus the visible jump button without marking history read."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config


class ChannelTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home))

    def test_bigscreen_tools(self):
        self.exercise("Bigscreen")

    def test_desktop_tools(self):
        self.exercise("Desktop")

    def exercise(self, mode):
        def probe(win, client):
            def tap(key):
                QTest.keyClick(win, key)
                QTest.qWait(20)

            def mce(scan, symbol, repeat=False):
                for edge in (QEvent.KeyPress, QEvent.KeyRelease):
                    self.app.sendEvent(
                        win, QKeyEvent(edge, Qt.Key_unknown, Qt.NoModifier, scan, symbol, 0, "", repeat)
                    )
                QTest.qWait(20)

            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            client.raw = {
                f"p{i}": dict(
                    id=f"p{i}",
                    channel_id="lounge",
                    user_id="mara" if i % 2 else "finn",
                    create_at=1700000000000 + i * 60000,
                    message=f"Post {i}",
                )
                for i in range(32)
            }
            client._render()
            QTest.qWait(420)
            tv = mode == "Bigscreen"
            if tv:
                tap(Qt.Key_Return)
                QTest.qWait(220)
            timeline = win.findChild(QObject, "timeline")
            jump = win.findChild(QObject, "jumpToPresent")
            pins = win.findChild(QObject, "chat-pins")
            timeline.forceActiveFocus(Qt.TabFocusReason)
            self.assertFalse(jump.isVisible())
            tap(Qt.Key_F6)
            self.assertTrue(pins.hasActiveFocus())
            tap(Qt.Key_Down)
            self.assertTrue(timeline.hasActiveFocus())
            for _ in range(14):
                tap(Qt.Key_Up)
            QTest.qWait(230)
            self.assertTrue(jump.isVisible())
            self.assertEqual(jump.property("text"), "Jump to recent" if tv else "Jump to present")
            self.assertFalse(client.atEnd)
            index = timeline.property("currentIndex")
            y = timeline.property("contentY")

            def expect_jump_focus():
                self.assertTrue(jump.hasActiveFocus(), win.activeFocusItem())
                self.assertEqual(timeline.property("currentIndex"), index)
                self.assertAlmostEqual(timeline.property("contentY"), y, delta=1)
                self.assertFalse(client.atEnd)

            if tv:
                mce(397, 0)
                expect_jump_focus()
                mce(0, 0x10081185, True)
                expect_jump_focus()
                mce(0, 0x10081185)
                expect_jump_focus()
                tap(Qt.Key_Back)
                self.assertTrue(timeline.hasActiveFocus())
                QTest.keyPress(win, Qt.Key_Right)
                QTest.qWait(640)
                self.app.sendEvent(win, QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.NoModifier, "", True))
                QTest.keyRelease(win, Qt.Key_Right)
                expect_jump_focus()
                tap(Qt.Key_Down)
                tap(Qt.Key_Menu)
                expect_jump_focus()
            tap(Qt.Key_F6)
            tap(Qt.Key_F6)
            expect_jump_focus()
            tap(Qt.Key_Right)
            self.assertTrue(pins.hasActiveFocus())
            # The same action displays an unread count when a post arrives.
            client.updatePost(dict(client.raw["p31"], id="p32", message="Latest", create_at=1700001920000))
            QTest.qWait(160)
            self.assertEqual(jump.property("text"), "1 new message")
            tap(Qt.Key_F6)
            expect_jump_focus()
            tap(Qt.Key_Right)
            tap(Qt.Key_Left)
            expect_jump_focus()
            if tv:
                mce(360, 0x10081160)
            else:
                tap(Qt.Key_Return)
            QTest.qWait(230)
            self.assertTrue(timeline.hasActiveFocus())
            self.assertTrue(client.atEnd)
            self.assertFalse(jump.isVisible())
            self.assertEqual(timeline.property("currentIndex"), timeline.property("count") - 1)
            tap(Qt.Key_F6)
            self.assertTrue(pins.hasActiveFocus())

        self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)
