"""Private, device-local input selection without touching a real microphone."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from matty.config import Config, validate
from matty.dictation import microphone
from matty.microphones import Microphones, input_key


class Client(QObject):
    prefs = Signal()
    panelChanged = Signal()
    feedback = Signal(str)
    template = False


def source(ident):
    d = Mock()
    d.id.return_value = ident
    d.description.return_value = "USB Mic"
    d.isNull.return_value = False
    return d


class InputSelection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = Client()
        self.client.voice = Mock()
        self.client.settings = {"microphone": ""}
        self.routing, self.speech = Mock(), Mock(capturing=False)
        self.routing.call.active = False
        self.devices = self.enterContext(patch("matty.microphones.QMediaDevices"))
        self.one, self.two = source(b"analog"), source(b"usb_mic.2")
        self.devices.defaultAudioInput.return_value = self.one
        self.devices.return_value.audioInputs.return_value = [self.one, self.two]
        self.mics = Microphones(self.client, self.routing, self.speech)

    def select(self, value):
        self.client.settings["microphone"] = value
        self.client.prefs.emit()

    def test_select_duplicate_labels_follow_ids_and_mute_on_loss(self):
        self.devices.assert_not_called()
        self.assertIs(self.mics.device(), self.one)
        self.assertEqual(self.mics.pulse_source(), "")
        choices = self.mics.options
        self.assertEqual(len(choices), 3)
        self.assertNotEqual(choices[1]["name"], choices[2]["name"])
        self.select(choices[2]["key"])
        self.assertIs(self.routing.mumble.input_device(), self.two)
        with patch("matty.dictation.QAudioSource") as recorder:
            microphone(self.speech)
            self.assertIs(recorder.call_args.args[0], self.two)
            # Qt would drop sound whenever the interface is busy for 250 ms.
            recorder.return_value.setBufferSize.assert_called_once_with(4 * 16_000 * 2)
        old = self.client.voice
        self.client.voice = Mock()
        self.client.panelChanged.emit()
        for bridge in (old, self.client.voice):
            self.assertEqual(bridge.microphone_source(), "usb_mic.2")
        self.routing.call.active = self.speech.capturing = True
        self.devices.return_value.audioInputs.return_value = [self.one]
        self.mics._changed()
        self.speech.cancel.assert_called_once()
        self.routing.call.muteMicrophone.assert_called_once()
        self.assertIsNone(self.mics.device())
        self.assertIsNone(self.mics.pulse_source())
        self.assertEqual(self.mics.options[-1]["key"], input_key(self.two))
        self.assertIn("unavailable", self.mics.options[-1]["name"])
        self.devices.defaultAudioInput.assert_called_once()
        self.devices.return_value.audioInputs.return_value = [self.two, self.one]
        self.mics._changed()
        self.assertIs(self.mics.device(), self.two)
        self.select("")
        self.assertEqual(self.routing.call.muteMicrophone.call_count, 2)
        self.assertIs(self.mics.device(), self.one)

    def test_template_does_not_probe_inputs(self):
        self.client.template = True
        self.assertIsNone(self.mics.device())
        self.assertIsNone(self.mics.pulse_source())
        self.assertEqual([row["key"] for row in self.mics.options], [""])
        self.devices.assert_not_called()
        self.devices.defaultAudioInput.assert_not_called()

    def test_personal_setting_survives_restart_but_is_never_exported(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=root, HOME=root))
        saved = Config()
        saved.settings["microphone"] = key = input_key(self.two)
        saved.save()
        self.assertEqual(Config().settings["microphone"], key)
        public = Path(root) / "defaults.json"
        public.write_bytes(saved.public())
        self.assertNotIn("microphone", json.loads(public.read_text())["settings"])
        with self.assertRaises(ValueError):
            validate({"settings": {"microphone": key}})
        for value in (True, "usb_mic.2", "x", "0" * 65):
            with self.assertRaises(ValueError):
                validate({"settings": {"microphone": value}}, private=True)
