"""Direct Mumble playback follows the selected Qt output for this call only."""

import os
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from matty.mumble import Mumble, pb


class Output:
    def __init__(self, name="", stereo=False):
        self.name = name
        self.stereo = stereo

    def description(self):
        return self.name

    def isNull(self):
        return not self.name

    def id(self):
        return self.name.encode()

    def isFormatSupported(self, fmt):
        return fmt.channelCount() == (2 if self.stereo else 1)


class Monitor(QObject):
    audioOutputsChanged = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.outputs = [Output("Speakers"), Output("TV", stereo=True)]
        self.primary = self.outputs[0]

    def defaultAudioOutput(self):
        return self.primary

    def audioOutputs(self):
        return self.outputs


class DirectOutput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.sink = self.enterContext(
            patch(
                "matty.mumble.QAudioSink", side_effect=lambda *a: Mock(bytesFree=Mock(return_value=19200))
            )
        )
        self.enterContext(patch("matty.mumble.QMediaDevices", Monitor))
        self.bridge = Mock(active=False)
        self.call = Mumble(Mock(), self.bridge)
        self.addCleanup(self.call.leave)
        self.assertEqual(self.call.outputOptions, [])
        self.call.socket = Mock()
        self.call._receive(5, pb.ServerSync(session=1).SerializeToString())
        self.monitor = self.call._devices
        self.tv = self.call.outputOptions[2]["key"]
        self.assertEqual(self.call.outputName, "Speakers")

    def test_change_during_speech_preserves_decoder_session_and_microphone(self):
        c = self.call
        sock = c.socket
        c._listen(9, b"")
        speaker = c.speakers[9]
        codec, sink = speaker.codec, speaker.sink
        c.mic = mic = Mock()
        try:
            c.chooseOutput(self.tv)
            self.assertIs(c.mic, mic)
            self.assertIs(c.socket, sock)
            self.assertEqual(c.session, 1)
            self.assertIs(c.speakers[9].codec, codec)
            self.assertIsNot(speaker.sink, sink)
            sink.reset.assert_called_once()
            device, fmt = self.sink.call_args.args
            self.assertIs(device, self.monitor.outputs[1])
            self.assertEqual(fmt.channelCount(), 2)
            speaker.output = Mock()
            speaker.sink.bytesFree.return_value = 100
            with patch.object(codec, "convert", return_value=b"1234"):
                speaker.feed(b"x")
            speaker.output.write.assert_called_once_with(b"12123434")
        finally:
            c.mic = None
        c.leave()
        self.bridge.play_cue.assert_called_with("leave", device)
        self.assertEqual(c.selectedOutput, "")
        self.assertEqual(c.outputOptions, [])

    def test_default_and_device_removal(self):
        c, m = self.call, self.monitor
        c._listen(9, b"")
        m.primary = m.outputs[1]
        m.audioOutputsChanged.emit()
        self.assertEqual(c.outputName, "TV")
        c.chooseOutput(self.tv)
        sink = c.speakers[9].sink
        m.primary = m.outputs[0]
        m.audioOutputsChanged.emit()
        self.assertIs(c.speakers[9].sink, sink)
        self.assertEqual(c.selectedOutput, self.tv)
        m.outputs.pop()
        m.audioOutputsChanged.emit()
        self.assertEqual(c.selectedOutput, "")
        self.assertEqual(c.outputName, "Speakers")
        c.chooseOutput(self.tv)
        self.assertEqual(c.selectedOutput, "")
        m.outputs.clear()
        m.primary = Output()
        m.audioOutputsChanged.emit()
        self.assertIsNone(c.speakers[9].sink)
        self.assertEqual(c.outputName, "")
        m.outputs.append(Output("Receiver"))
        m.primary = m.outputs[0]
        m.audioOutputsChanged.emit()
        self.assertIsNotNone(c.speakers[9].sink)
        self.assertEqual(c.outputName, "Receiver")

    def test_deafened_device_changes_do_not_start_audio(self):
        self.call.toggleDeafen()
        self.call.chooseOutput(self.tv)
        self.assertTrue(self.call.deafened)
        self.assertEqual(self.call.outputName, "TV")
        self.sink.assert_not_called()
