"""The Bigscreen layout must work even when Plasma takes the Menu key."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, QObject, QPointF, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config, validate


class ControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                HOME=str(self.home),
                XDG_CONFIG_HOME=str(self.home),
                XDG_CACHE_HOME=str(self.home),
            )
        )

    def test_controller_config_round_trip(self):
        dest = self.home / "defaults.json"
        for profile in ("Auto", "Keyboard", "HP MCE", "TV remote"):
            cfg = Config()
            cfg.settings["controller"] = profile
            dest.write_bytes(cfg.public())
            self.assertEqual(Config(dest, True).settings["controller"], profile)
        with self.assertRaises(ValueError):
            validate({"settings": {"controller": "unsupported"}})

    def test_mce_and_dpad(self):
        def probe(win, client):
            def mce(scan, symbol=0, repeat=False):
                for edge in (QEvent.KeyPress, QEvent.KeyRelease):
                    self.app.sendEvent(
                        win, QKeyEvent(edge, Qt.Key_unknown, Qt.NoModifier, scan, symbol, 0, "", repeat)
                    )
                QTest.qWait(120)

            def focus():
                return win.activeFocusItem().objectName()

            def tap(k, mod=Qt.NoModifier):
                QTest.keyClick(win, k, mod)
                QTest.qWait(130)

            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            QTest.qWait(470)
            tap(Qt.Key_Return)
            QTest.qWait(200)
            timeline = win.findChild(QObject, "timeline")
            self.assertTrue(timeline.hasActiveFocus())
            self.assertEqual(win.property("controller"), "HP MCE")
            for scan, sym in [(397, 0), (0, 0x10081185)]:
                mce(scan, sym)
                self.assertEqual(focus(), "chat-pins")
                tap(Qt.Key_Right)
                self.assertEqual(focus(), "chat-find")
                tap(Qt.Key_Back)
                self.assertTrue(timeline.hasActiveFocus())
            tap(Qt.Key_Up)
            self.assertLess(timeline.property("currentIndex"), timeline.property("count") - 1)
            mce(394, 0x10081182)
            self.assertEqual(timeline.property("currentIndex"), timeline.property("count") - 1)
            mce(374, 0x1008116E)
            QTest.qWait(270)
            self.assertTrue(win.findChild(QObject, "finderQuery").isVisible())
            tap(Qt.Key_Back)
            QTest.qWait(200)
            self.assertTrue(timeline.hasActiveFocus(), focus())
            tap(Qt.Key_Comma, Qt.ControlModifier)
            QTest.qWait(160)
            self.assertEqual(focus(), "choice_mode")
            tap(Qt.Key_Up)
            self.assertEqual(focus(), "choice_mode")
            tap(Qt.Key_Left)
            self.assertEqual(focus(), "settingsPage0")
            tap(Qt.Key_Up)
            self.assertEqual(focus(), "prefsCloseButton")
            tap(Qt.Key_Down)
            self.assertEqual(focus(), "settingsPage0")
            for _ in range(6):
                tap(Qt.Key_Down)
            self.assertEqual(focus(), "settingsPage6")
            tap(Qt.Key_Right)
            self.assertEqual(focus(), "controllerChoice0")
            art = win.findChild(QObject, "controllerArt")
            self.assertTrue(art.isVisible())
            tap(Qt.Key_Right)
            self.assertEqual(focus(), "controllerChoice0")
            tap(Qt.Key_Up)
            self.assertEqual(focus(), "chooseQuickReactions")
            QTest.qWait(170)
            item = win.activeFocusItem()
            self.assertLessEqual(item.mapToScene(QPointF(0, item.height())).y(), win.height())
            tap(Qt.Key_Down)
            self.assertEqual(focus(), "controllerChoice0")
            tap(Qt.Key_Down)
            self.assertEqual(focus(), "choice_tvKeypad")
            tap(Qt.Key_Select)
            tap(Qt.Key_Right)
            self.assertEqual(client.settings["tvKeypad"], "Predictive")
            tap(Qt.Key_Back)
            self.assertEqual(focus(), "choice_tvKeypad")
            tap(Qt.Key_Up)
            tap(Qt.Key_Select)
            tap(Qt.Key_Right)
            tap(Qt.Key_Right)
            self.assertEqual(art.property("device"), "TV remote")
            self.assertEqual(win.property("controller"), "HP MCE")
            tap(Qt.Key_Return)
            self.assertEqual(win.property("controller"), "TV remote")
            self.assertFalse(win.property("remoteDigits"))
            tap(Qt.Key_Back)
            QTest.qWait(180)
            self.assertTrue(timeline.hasActiveFocus(), focus())
            mce(397)
            self.assertTrue(timeline.hasActiveFocus())
            QTest.keyPress(win, Qt.Key_Right)
            QTest.qWait(630)
            self.assertEqual(focus(), "chat-pins")
            self.app.sendEvent(win, QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.NoModifier, "", True))
            QTest.keyRelease(win, Qt.Key_Right)
            self.assertEqual(focus(), "chat-pins")
            tap(Qt.Key_Back)
            tap(Qt.Key_Right)
            self.assertEqual(focus(), "composer")
            tap(Qt.Key_Back)
            self.assertTrue(timeline.hasActiveFocus())
            tap(Qt.Key_Comma, Qt.ControlModifier)
            QTest.qWait(180)
            tap(Qt.Key_Left)
            for _ in range(6):
                tap(Qt.Key_Down)
            tap(Qt.Key_Right)
            self.assertEqual(focus(), "controllerChoice2")
            tap(Qt.Key_Return)
            tap(Qt.Key_Right)
            tap(Qt.Key_Return)
            self.assertEqual(win.property("controller"), "Keyboard")
            tap(Qt.Key_Down)
            self.assertEqual(focus(), "option_vimKeys")
            self.assertFalse(client.settings["vimKeys"])
            tap(Qt.Key_Select)
            self.assertTrue(client.settings["vimKeys"])
            tap(Qt.Key_Back)
            QTest.qWait(200)
            self.assertTrue(timeline.hasActiveFocus(), focus())
            tap(Qt.Key_F6)
            self.assertEqual(focus(), "chat-pins")
            tap(Qt.Key_Escape)
            tap(Qt.Key_Right)
            self.assertEqual(focus(), "composer")
            tap(Qt.Key_2)
            self.assertEqual(client.currentDraft(), "2")
            client.setting("controller", "HP MCE")
            self.assertTrue(win.property("remoteDigits"))
            self.assertEqual(client.settings["tvKeypad"], "Predictive")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
