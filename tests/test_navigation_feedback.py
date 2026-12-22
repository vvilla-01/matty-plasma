"""Exercise sound feedback and the two-step TV control model without playing host audio."""

import os
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.ui_sounds import UiSounds


class NavigationFeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home))

    def test_remote_feedback(self):
        sounds = []
        self.enterContext(patch.object(UiSounds, "play", lambda _, name: sounds.append(name)))

        def probe(win, client):
            def tap(key, expected, delay=130):
                sounds.clear()
                QTest.keyClick(win, key)
                QTest.qWait(delay)
                self.assertEqual(
                    sounds,
                    [expected] if expected else [],
                    (key, win.activeFocusItem().objectName(), sounds),
                )

            def value(key):
                return win.findChild(QObject, "value_" + key).property("text")

            win.showNormal()
            win.requestActivate()
            client.demo()
            QTest.qWait(550)
            self.assertEqual(sounds, [])
            self.assertEqual(win.activeFocusItem().objectName(), "homeResume")
            tap(Qt.Key_Select, "open", 400)
            tap(Qt.Key_Up, "move")
            tap(Qt.Key_Back, "back", 320)
            tap(Qt.Key_Up, "move")
            tap(Qt.Key_Right, "move")
            tap(Qt.Key_Right, "move")
            tap(Qt.Key_Select, "open", 340)
            self.assertEqual(win.activeFocusItem().objectName(), "choice_mode")
            for key in ["mode", "theme", "accent"]:
                self.assertEqual(value(key), client.settings[key])
            tap(Qt.Key_Right, None)
            tap(Qt.Key_Select, "open")
            tap(Qt.Key_Right, "move")
            self.assertEqual(value("mode"), "Desktop")
            self.assertEqual(client.settings["mode"], "Auto")
            tap(Qt.Key_Back, "back")
            self.assertEqual(value("mode"), "Auto")
            tap(Qt.Key_Down, "move")
            tap(Qt.Key_Return, "open")
            tap(Qt.Key_Left, "move")
            tap(Qt.Key_Return, "confirm")
            self.assertEqual(value("theme"), "OLED")
            self.assertEqual(client.settings["theme"], "OLED")
            tap(Qt.Key_Down, "move")
            tap(Qt.Key_Down, "move")
            tap(Qt.Key_Right, None)
            tap(Qt.Key_Select, "off")
            tap(Qt.Key_Select, "on")
            tap(Qt.Key_Left, "move")
            for _ in range(4):
                tap(Qt.Key_Down, "move")
            tap(Qt.Key_Right, "move")
            microphone = win.activeFocusItem()
            self.assertEqual(microphone.objectName(), "choice_microphone")
            selected = client.settings["microphone"]
            label = value("microphone")
            self.assertTrue(label)
            tap(Qt.Key_Select, "open")
            self.assertTrue(microphone.property("editing"))
            tap(Qt.Key_Right, "move")
            self.assertEqual(client.settings["microphone"], selected)
            tap(Qt.Key_Back, "back")
            self.assertFalse(microphone.property("editing"))
            self.assertEqual(value("microphone"), label)
            tap(Qt.Key_Down, "move")
            tap(Qt.Key_Down, "move")
            tap(Qt.Key_Down, "move")
            self.assertEqual(win.activeFocusItem().objectName(), "option_navigationSounds")
            tap(Qt.Key_Select, None)
            self.assertFalse(client.settings["navigationSounds"])
            tap(Qt.Key_Up, None)
            tap(Qt.Key_Down, None)
            tap(Qt.Key_Select, "on")
            tap(Qt.Key_Back, "back", 360)
            self.assertEqual(win.activeFocusItem().objectName(), "homeSettings")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
