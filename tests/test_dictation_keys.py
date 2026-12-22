"""Foreground Record/F9 key edges, with no microphone, window or dictation engine."""

import unittest
from unittest.mock import Mock, call

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent

from matty.keypad import Keypad


class DictationKeys(unittest.TestCase):
    def setUp(self):
        self.pad = Keypad()
        self.window = Mock()
        self.window.isActive.return_value = True
        self.window.dictationKey.return_value = True
        self.props = {"tv": True, "controller": "HP MCE"}
        self.window.property.side_effect = self.props.get

    def send(self, edge, key=Qt.Key_MediaRecord, *, scan=0, symbol=0, repeat=False, mods=Qt.NoModifier):
        event = QKeyEvent(edge, key, mods, scan, symbol, 0, "", repeat)
        return self.pad.dictation(self.window, event)

    def test_record_native_codes_and_repeating_release_pairs(self):
        for key, scan, symbol in (
            (Qt.Key_MediaRecord, 0, 0),
            (Qt.Key_unknown, 175, 0),
            (Qt.Key_unknown, 0, 0x1008FF1C),
            (Qt.Key_unknown, 0, 0x100810A7),
        ):
            with self.subTest(key=key, scan=scan, symbol=symbol):
                self.window.dictationKey.reset_mock()
                self.assertTrue(self.send(QEvent.KeyPress, key, scan=scan, symbol=symbol))
                self.assertTrue(self.send(QEvent.KeyPress))
                for edge in (QEvent.KeyRelease, QEvent.KeyPress):
                    self.assertTrue(self.send(edge, key, scan=scan, symbol=symbol, repeat=True))
                self.assertTrue(self.send(QEvent.KeyRelease, key, scan=scan, symbol=symbol))
                self.assertFalse(self.send(QEvent.KeyRelease))
                self.assertEqual(self.window.dictationKey.call_args_list, [call("press"), call("release")])

    def test_profiles_and_keyboard_fallback(self):
        for tv, profile, record in (
            (True, "TV remote", True),
            (True, "Keyboard", False),
            (False, "Keyboard", False),
            (False, "HP MCE", False),
        ):
            with self.subTest(tv=tv, profile=profile):
                self.props.update(tv=tv, controller=profile)
                for edge in (QEvent.KeyPress, QEvent.KeyRelease):
                    self.assertEqual(self.send(edge), record)
                self.assertTrue(self.send(QEvent.KeyPress, Qt.Key_F9))
                self.assertFalse(self.send(QEvent.KeyRelease))
                self.assertTrue(self.send(QEvent.KeyRelease, Qt.Key_F9, mods=Qt.ShiftModifier))

    def test_unrelated_and_rejected_keys(self):
        self.assertFalse(self.send(QEvent.KeyPress, Qt.Key_F8))
        self.assertFalse(self.send(QEvent.KeyPress, Qt.Key_unknown, scan=374, symbol=0x1008116E))
        self.assertFalse(self.send(QEvent.KeyPress, Qt.Key_Red))
        self.assertFalse(self.send(QEvent.KeyPress, Qt.Key_F9, mods=Qt.ControlModifier))
        self.assertFalse(self.send(QEvent.KeyPress, repeat=True))
        self.window.isActive.return_value = False
        self.assertFalse(self.send(QEvent.KeyPress))
        self.window.dictationKey.assert_not_called()
        self.window.isActive.return_value = True
        self.window.dictationKey.return_value = False
        event = QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, 175, 0, 0)
        self.assertFalse(self.pad.dictation(self.window, event))
        self.assertFalse(self.pad.filter(self.window, event))
        self.assertFalse(self.send(QEvent.KeyRelease))
        self.window.dictationKey.assert_called_once_with("press")

    def test_focus_loss_cancels_once_even_before_window_deactivation(self):
        for kind in (QEvent.FocusOut, QEvent.WindowDeactivate, QEvent.Hide, QEvent.Close):
            with self.subTest(kind=kind):
                self.window.dictationKey.reset_mock()
                self.assertTrue(self.send(QEvent.KeyPress))
                self.assertFalse(self.pad.dictation(self.window, QEvent(kind)))
                self.assertFalse(self.pad.dictation(self.window, QEvent(QEvent.WindowDeactivate)))
                self.assertFalse(self.send(QEvent.KeyPress, repeat=True))
                self.assertFalse(self.send(QEvent.KeyRelease))
                self.assertEqual(self.window.dictationKey.call_args_list, [call("press"), call("cancel")])
        self.assertTrue(self.send(QEvent.KeyPress))
        self.window.isActive.return_value = False
        self.assertTrue(self.send(QEvent.KeyRelease))
        self.window.dictationKey.assert_called_with("cancel")
