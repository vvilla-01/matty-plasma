"""Vim keys belong only to the focused timeline in the Keyboard profile."""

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


class VimKeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home))

    def test_desktop_auto(self):
        self.exercise("Desktop")

    def test_bigscreen_keyboard(self):
        self.exercise("Bigscreen")

    def exercise(self, mode):
        def probe(win, client):
            def tap(key, modifier=Qt.NoModifier):
                QTest.keyClick(win, key, modifier)
                QTest.qWait(20)

            def repeat(key, text=""):
                self.app.sendEvent(win, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, text, True))

            def type_text(text):
                for char in text:
                    for edge in (QEvent.KeyPress, QEvent.KeyRelease):
                        self.app.sendEvent(win, QKeyEvent(edge, ord(char.upper()), Qt.NoModifier, char))
                QTest.qWait(20)

            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            QTest.qWait(420)
            if mode == "Bigscreen":
                tap(Qt.Key_Return)
                QTest.qWait(230)
            timeline = win.findChild(QObject, "timeline")
            composer = win.findChild(QObject, "composer")
            query = win.findChild(QObject, "finderQuery")
            timeline.forceActiveFocus(Qt.TabFocusReason)
            latest = timeline.property("count") - 1

            def index():
                return timeline.property("currentIndex")

            self.assertGreater(latest, 2)
            self.assertFalse(client.settings["vimKeys"])
            tap(Qt.Key_K)
            self.assertEqual(index(), latest)
            client.setting("vimKeys", True)
            if mode == "Bigscreen":
                self.assertEqual(win.property("controller"), "HP MCE")
                tap(Qt.Key_K)
                self.assertEqual(index(), latest)
                client.setting("controller", "Keyboard")
            self.assertEqual(win.property("controller"), "Keyboard")
            self.assertTrue(timeline.property("vimFocused"), win.activeFocusItem())
            for modifier in [Qt.ShiftModifier, Qt.AltModifier, Qt.ControlModifier, Qt.MetaModifier]:
                tap(Qt.Key_I, modifier)
                self.assertTrue(timeline.hasActiveFocus())
            tap(Qt.Key_K)
            self.assertEqual(index(), latest - 1)
            repeat(Qt.Key_K)
            self.assertEqual(index(), latest - 2)
            tap(Qt.Key_J)
            self.assertEqual(index(), latest - 1)
            tap(Qt.Key_G)
            repeat(Qt.Key_G)
            self.assertEqual(index(), latest - 1)
            tap(Qt.Key_K)
            tap(Qt.Key_G)
            self.assertEqual(index(), latest - 2)
            QTest.qWait(850)
            tap(Qt.Key_G)
            self.assertEqual(index(), latest - 2)
            tap(Qt.Key_G)
            QTest.qWait(160)
            self.assertEqual(index(), 0)
            repeat(Qt.Key_K)
            self.assertTrue(timeline.hasActiveFocus())
            tap(Qt.Key_G, Qt.ShiftModifier)
            QTest.qWait(220)
            self.assertEqual(index(), latest)
            self.assertTrue(client.atEnd)
            repeat(Qt.Key_J)
            self.assertTrue(timeline.hasActiveFocus())

            QTest.keyPress(win, Qt.Key_I)
            repeat(Qt.Key_I, "i")
            QTest.keyRelease(win, Qt.Key_I)
            self.assertTrue(composer.hasActiveFocus())
            self.assertFalse(composer.property("text"))
            type_text("hjklig/g")
            self.assertEqual(composer.property("text"), "hjklig/g")
            self.assertEqual(index(), latest)
            self.assertFalse(query.isVisible())
            QTest.keyPress(win, Qt.Key_Escape)
            repeat(Qt.Key_Escape)
            QTest.keyRelease(win, Qt.Key_Escape)
            self.assertTrue(timeline.hasActiveFocus(), win.activeFocusItem())
            tap(Qt.Key_L)
            self.assertTrue(composer.hasActiveFocus())
            self.assertEqual(composer.property("text"), "hjklig/g")
            tap(Qt.Key_Escape)

            tap(Qt.Key_G)
            header = win.findChild(QObject, "chat-pins")
            header.forceActiveFocus(Qt.TabFocusReason)
            tap(Qt.Key_K)
            self.assertTrue(header.hasActiveFocus())
            timeline.forceActiveFocus(Qt.TabFocusReason)
            tap(Qt.Key_G)
            self.assertEqual(index(), latest)
            QTest.keyPress(win, Qt.Key_I)
            header.forceActiveFocus(Qt.TabFocusReason)
            timeline.forceActiveFocus(Qt.TabFocusReason)
            QTest.keyRelease(win, Qt.Key_I)
            self.assertTrue(timeline.hasActiveFocus())
            tap(Qt.Key_Slash)
            QTest.qWait(260)
            self.assertTrue(query.isVisible())
            query.forceActiveFocus(Qt.TabFocusReason)
            type_text("k")
            self.assertEqual(query.property("text"), "k")
            self.assertEqual(index(), latest)
            tap(Qt.Key_Escape)
            QTest.qWait(250)
            timeline.forceActiveFocus(Qt.TabFocusReason)
            tap(Qt.Key_H)
            QTest.qWait(240)
            self.assertFalse(timeline.hasActiveFocus())
            self.assertIn("lounge", win.activeFocusItem().objectName())

        self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)
