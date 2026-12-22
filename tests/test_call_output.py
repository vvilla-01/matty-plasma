"""Direct Mumble playback follows the selected Qt output for this call only."""

import os
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from matty.audio_routes import AudioRoutes, pulse_routes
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

    def test_preferred_microphone_is_used_and_missing_device_stays_muted(self):
        call = self.call
        call.input_device = Mock(return_value=None)
        with patch("matty.mumble.QAudioSource") as recorder, patch("matty.mumble.Opus"):
            call._toggle_capture()
            recorder.assert_not_called()
            self.assertTrue(call.muted)
            selected = Output("External mic")
            call.input_device.return_value = selected
            call._toggle_capture()
            self.assertIs(recorder.call_args.args[0], selected)
            self.assertFalse(call.muted)
            with patch.object(call, "speak"):
                self.assertTrue(call.muteMicrophone())
            recorder.return_value.stop.assert_called_once()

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

    def headset(self, *, selected):
        c, m = self.call, self.monitor
        headset = Output("USB Headphones")
        m.outputs.append(headset)
        if not selected:
            m.primary = headset
        m.audioOutputsChanged.emit()
        if selected:
            c.chooseOutput(headset.id().hex())
        self.assertEqual(c.outputName, headset.description())
        c._listen(9, b"")
        return headset

    def test_selected_headphones_unplug_before_system_watcher(self):
        c, m = self.call, self.monitor
        headset = self.headset(selected=True)
        old = c.speakers[9].sink
        c.socket.bytesToWrite.return_value = 0
        c.mic = mic = Mock()
        c.hold_mode = True
        self.assertFalse(c.protectOutput())  # unrelated default headset
        m.primary = m.outputs[1]
        m.audioOutputsChanged.emit()
        self.assertFalse(c.deafened)
        self.assertIs(c.mic, mic)
        m.outputs.remove(headset)
        m.audioOutputsChanged.emit()
        self.assertTrue(c.connected and c.deafened and c.muted)
        self.assertFalse(c.holdMode)
        self.assertFalse(c.speakers or c.talking)
        self.assertEqual(c.outputName, "TV")
        self.assertEqual(c.selectedOutput, "")
        mic.stop.assert_called_once()
        old.reset.assert_called_once()
        self.sink.assert_called_once()  # No replacement speaker.
        self.bridge.stop_cues.assert_called_once()
        self.assertFalse(c.protectOutput(headset.id().hex()))
        m.outputs.append(headset)
        m.audioOutputsChanged.emit()
        self.assertTrue(c.deafened and c.muted)
        c.toggleDeafen()
        self.assertTrue(c.muted)
        self.assertFalse(c.deafened)

    def test_default_headphones_to_speaker_without_device_disappearance(self):
        c, m = self.call, self.monitor
        headset = self.headset(selected=False)
        m.primary = m.outputs[0]
        m.audioOutputsChanged.emit()
        self.assertTrue(c.deafened)
        self.assertFalse(c.speakers)
        self.assertIn(headset, m.outputs)
        self.sink.assert_called_once()

    def test_selected_sink_port_change_only_protects_its_own_route(self):
        c = self.call
        self.headset(selected=True)
        self.assertFalse(c.protectOutput(self.tv))
        self.assertTrue(c.protectOutput(c.selectedOutput))
        self.assertFalse(c.protectOutput(c.selectedOutput))
        self.assertTrue(c.deafened)
        self.assertFalse(c.speakers)

    def test_selected_generic_device_disappears_with_cached_headphone_port(self):
        c, m = self.call, self.monitor
        c.chooseOutput(self.tv)
        c.privateOutput = lambda device: device.id().hex() == self.tv
        m.outputs.pop()
        m.audioOutputsChanged.emit()
        self.assertTrue(c.deafened)
        self.assertEqual(c.selectedOutput, "")

    def test_manual_output_change_preserves_call(self):
        c = self.call
        self.headset(selected=True)
        speaker = c.speakers[9]
        c.chooseOutput(self.tv)
        self.assertFalse(c.deafened)
        self.assertIs(c.speakers[9], speaker)
        self.assertEqual(c.outputName, "TV")

    def test_pulse_corrects_stale_qt_default_without_interrupting_explicit_hdmi(self):
        client = QObject()
        client.template = False
        client.playback = client.twitch = Mock(protectOutput=Mock(return_value=False))
        client.feedback = Mock()
        c, monitor = self.call, self.monitor
        routes = AudioRoutes(client, Mock(mumble=c, call=c))
        routes.devices = monitor
        phones = Output("Headphones")
        monitor.outputs.append(phones)
        monitor.primary = phones
        monitor.audioOutputsChanged.emit()
        sinks = pulse_routes([dict(name=d.name) for d in monitor.outputs])
        routes.ports("Headphones", sinks)
        c.chooseOutput(self.tv)
        c._listen(9, b"")
        c.mic = mic = Mock()
        sink = c.speakers[9].sink
        for name in ("Speakers", "Headphones", "Speakers"):
            routes.ports(name, sinks)
            monitor.audioOutputsChanged.emit()  # Qt still says Headphones.
            self.assertEqual(c.outputOptions[0]["name"], name)
            self.assertEqual(c.outputName, "TV")
            self.assertIs(c.speakers[9].sink, sink)
            self.assertIs(c.mic, mic)
            self.assertFalse(c.deafened)
        c.chooseOutput("")
        self.assertEqual(c.outputName, "Speakers")
        routes.ports("Headphones", sinks)
        self.assertEqual(c.outputName, "Headphones")
        c.socket.bytesToWrite.return_value = 0
        routes.ports("Speakers", sinks)
        self.assertTrue(c.deafened and c.muted)
        self.assertEqual(c.outputName, "Speakers")
        mic.stop.assert_called_once()
        monitor.audioOutputsChanged.emit()
        self.assertEqual(c.outputName, "Speakers")
        self.assertFalse(c.speakers)
