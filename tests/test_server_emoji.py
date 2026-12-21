"""Invoke the chat emoji button in the real offline application window."""

import os
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config


class ServerEmojiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def test_bigscreen_quick_insertion_and_full_picker(self):
        def probe(win, client):
            client.demo()
            client._got_emoji([dict(name="otter", id="first"), dict(name="acorn", id="second")], "")
            win.requestActivate()
            QTest.qWait(170)
            QTest.keyClick(win, Qt.Key_Select)
            QTest.qWait(180)
            editor = QQmlEngine.contextForObject(win).contextProperty("emojiEditor")
            button = win.findChild(QObject, "chat-emotes")
            self.assertTrue(button.property("visible"))
            button.forceActiveFocus(Qt.TabFocusReason)

            def press(key):
                if key == Qt.Key_Select:
                    QCoreApplication.postEvent(
                        win, QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0)
                    )
                elif key == Qt.Key_Close:
                    QCoreApplication.postEvent(win, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier))
                else:
                    QTest.keyClick(win, key)
                QTest.qWait(260)

            press(Qt.Key_Select)
            picker = win.findChild(QObject, "chatExpressions")
            self.assertTrue(picker.property("quick"))
            self.assertTrue(picker.findChild(QObject, "expressionGrid").property("activeFocus"))
            press(Qt.Key_Select)
            press(Qt.Key_Right)
            press(Qt.Key_Select)
            self.assertEqual(client.currentDraft(), ":otter::acorn:")
            self.assertEqual(editor.message(), client.currentDraft())
            self.assertEqual(client.recentEmoji()[:2], ["acorn", "otter"])
            press(Qt.Key_Close)
            self.assertFalse(picker.property("visible"))
            self.assertEqual(win.activeFocusItem(), button)
            press(Qt.Key_Select)
            press(Qt.Key_Up)
            self.assertEqual(win.activeFocusItem().objectName(), "allExpressions")
            press(Qt.Key_Select)
            self.assertTrue(picker.property("visible"))
            self.assertFalse(picker.property("quick"))
            press(Qt.Key_Close)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_desktop_filter_and_channel_change(self):
        def probe(win, client):
            client.demo()
            win.requestActivate()
            QTest.qWait(200)
            picker = win.findChild(QObject, "chatExpressions")
            QTest.keyClick(win, Qt.Key_E, Qt.ControlModifier)
            QTest.qWait(90)
            self.assertTrue(picker.property("visible"))
            self.assertFalse(picker.property("quick"))
            picker.close()
            QTest.qWait(70)
            client._got_emoji([dict(name=f"acorn{i}", id=f"id{i}") for i in range(25)], "")
            QTest.keyClick(win, Qt.Key_E, Qt.ControlModifier)
            QTest.qWait(100)
            self.assertTrue(picker.property("quick"))
            grid = picker.findChild(QObject, "expressionGrid")
            self.assertEqual(grid.property("count"), 25)
            for key in "ACORN22":
                QTest.keyClick(win, Qt.Key(ord(key)))
            QTest.qWait(65)
            self.assertEqual(grid.property("count"), 1)
            QTest.keyClick(win, Qt.Key_Return)
            QTest.qWait(75)
            self.assertEqual(client.currentDraft(), ":acorn22:")
            client.selectChannel("second")
            QTest.qWait(80)
            self.assertFalse(picker.property("visible"))
            self.assertEqual(client.currentDraft(), "")

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)
