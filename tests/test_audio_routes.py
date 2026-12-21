import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from matty.audio_routes import AudioRoutes, device_for_sink, device_key, is_headset, pulse_routes
from matty.voice import Voice
from matty.voice_peer import Peer


class Client(QObject):
    template = isDemo = False
    feedback = Signal(str)


def device(name, label):
    return SimpleNamespace(id=lambda: name.encode(), description=lambda: label, isNull=lambda: False)


class Routes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = Client()
        self.client.playback = Mock()
        self.client.playback.protectOutput.return_value = True
        self.client.twitch = Mock()
        self.client.twitch.protectOutput.return_value = False
        self.client.window = Mock()
        self.analog = device("alsa-stereo", "Built-in Audio")
        self.headset = device("usb.8", "USB Headset")
        self.tv = device("hdmi", "Television")
        self.direct = SimpleNamespace(
            active=True,
            selectedOutput="",
            _output=self.analog,
            refresh_outputs=Mock(),
            protectOutput=Mock(return_value=True),
        )
        self.routing = SimpleNamespace(mumble=self.direct, call=self.direct)
        self.routes = AudioRoutes(self.client, self.routing)
        self.routes.devices = Mock()
        self.routes.devices.audioOutputs.return_value = [self.analog, self.headset, self.tv]
        self.routes.default = self.headset
        self.routes.devices.defaultAudioOutput.return_value = self.tv
        self.headphones = dict(
            name="alsa-stereo", description="Built-in Audio", active_port="analog-output-headphones"
        )
        self.speakers = dict(
            self.headphones,
            active_port="analog-output-speaker",
            ports=[dict(name="analog-output-headphones")],
        )

    def test_device_names_and_bluetooth(self):
        self.assertTrue(is_headset(self.headset))
        self.assertTrue(is_headset(device("bluez_output.00.aa", "Wireless")))
        self.assertTrue(is_headset(device("abc", "AirPods Pro")))
        self.assertFalse(is_headset(self.tv))
        self.assertFalse(is_headset(self.analog))

    def test_qt_default_loss_affects_all_players_once_and_never_resumes(self):
        self.routes.outputs()
        self.routes.devices.defaultAudioOutput.return_value = self.headset
        self.routes.outputs()
        self.direct.protectOutput.assert_called_once_with()
        self.client.twitch.protectOutput.assert_called_once()
        self.client.playback.protectOutput.assert_called_once()
        self.client.window.protectAttachment.assert_called_once()

    def test_same_sink_jack_change(self):
        self.routes.ports("alsa-stereo", pulse_routes([self.headphones]))
        self.assertTrue(self.direct.privateOutput(self.analog))
        self.routes.ports("alsa-stereo", pulse_routes([self.speakers]))
        self.assertFalse(self.direct.privateOutput(self.analog))
        self.routes.ports("alsa-stereo", pulse_routes([self.speakers]))
        self.direct.protectOutput.assert_called_once()
        self.client.playback.protectOutput.assert_called_once()

    def test_partial_snapshot_and_delayed_qt_do_not_repeat_a_mute(self):
        sinks = pulse_routes([dict(name="usb.8", description="USB Headset"), dict(name="hdmi")])
        self.routes.ports("usb.8", sinks)
        self.routes.ports("", sinks)
        self.routes.outputs()
        self.assertEqual(self.routes.sink, "usb.8")
        self.direct.protectOutput.assert_not_called()
        self.routes.ports("hdmi", sinks)
        self.routes.devices.defaultAudioOutput.return_value = self.headset
        self.routes.outputs()
        self.routes.devices.defaultAudioOutput.return_value = self.tv
        self.routes.outputs()
        self.direct.protectOutput.assert_called_once()
        self.client.playback.protectOutput.assert_called_once()

    def test_live_bridge_tracks_call_owner_and_protects_only_its_route(self):
        bridge = Voice(Mock())
        bridge._number = 7
        bridge._connected = bridge._recording = True
        bridge._write = Mock()
        bridge._post = Mock()
        self.routing.call = bridge
        self.routes.sync_bridge()
        sinks = pulse_routes([dict(name="usb.8", description="USB Headset"), dict(name="hdmi")])
        self.routes.ports("usb.8", sinks)
        bridge._write.assert_called_once_with(output="usb.8")
        self.routes.chooseOutput("unknown")
        bridge._write.assert_called_once()
        self.routes.chooseOutput("hdmi")
        bridge._write.assert_called_with(output="hdmi")
        bridge._write.reset_mock()
        self.routes.ports("hdmi", sinks)
        self.routes.sync_bridge()
        self.routes.ports("usb.8", sinks)
        self.assertEqual(self.routes.outputName, "Television")
        self.assertIs(bridge._cue_device, self.tv)
        self.assertFalse(bridge.muted or bridge.deafened)
        # A Pulse stream may be moved by the session manager even when
        # its existing "device" property still holds the desired name.
        self.assertEqual(bridge._write.call_count, 2)
        bridge._write.assert_called_with(output="hdmi")
        bridge._write.reset_mock()
        bridge._worker = Mock()
        bridge._restore_output(Mock())
        bridge._restore_output(bridge._worker)
        bridge._write.assert_called_once_with(output="hdmi")
        self.routes.chooseOutput("usb.8")
        self.routes.ports("hdmi", sinks)
        self.assertFalse(bridge.muted or bridge.deafened)
        self.routes.ports("hdmi", pulse_routes([dict(name="hdmi")]))
        self.assertTrue(bridge.muted and bridge.deafened)
        self.assertEqual(self.routes.selectedOutput, "")
        self.routes.ports("usb.8", sinks)
        self.assertTrue(bridge.muted and bridge.deafened)
        bridge.reset()
        self.routes.sync_bridge()
        self.assertFalse(self.routes.outputOptions)
        self.assertEqual(bridge._sink_name, "")

    def test_unavailable_port(self):
        unavailable = dict(
            self.headphones, ports=[{"name": "analog-output-headphones", "availability": "not available"}]
        )
        self.assertFalse(pulse_routes([unavailable])["alsa-stereo"][0])

    def test_explicit_bridge_removal_before_pulse_with_unmapped_default(self):
        self.routes.default = self.tv
        bridge = Voice(Mock())
        bridge._number = 4
        bridge._connected = bridge._recording = True
        bridge._write = Mock()
        bridge._post = Mock()
        self.routing.call = bridge
        self.routes.sync_bridge()
        sinks = pulse_routes([dict(name="usb.8"), dict(name="virtual")])
        self.routes.ports("virtual", sinks)
        self.assertEqual(
            self.routes.outputOptions,
            [{"key": "", "name": "virtual"}, {"key": "usb.8", "name": "USB Headset"}],
        )
        self.routes.chooseOutput("usb.8")
        self.assertTrue(self.routes.private(self.headset))
        self.routes.devices.audioOutputs.return_value = [self.tv]
        self.routes.outputs()
        self.assertTrue(bridge.muted and bridge.deafened)
        self.routes.devices.audioOutputs.return_value = [self.headset, self.tv]
        self.routes.outputs()
        self.routes.ports("virtual", sinks)
        self.assertTrue(bridge.muted and bridge.deafened)
        self.client.playback.protectOutput.assert_not_called()

    def test_missing_port_uses_qt_hint_but_speaker_port_is_public(self):
        self.routes.ports("usb.8", pulse_routes([dict(name="usb.8")]))
        self.assertTrue(self.routes.private(self.headset))
        self.routes.ports("usb.8", pulse_routes([dict(name="usb.8", active_port="analog-output-speaker")]))
        self.assertFalse(self.routes.private(self.headset))
        self.direct.protectOutput.assert_called_once()

    def test_worker_rechecks_actual_sink_without_reviving_stale_choice(self):
        worker = object.__new__(Peer)
        worker.pipeline = Mock()
        receiver = worker.pipeline.get_by_name.return_value
        worker._output_name = "usb.8"
        receiver.get_property.return_value = "hdmi"
        self.assertFalse(worker._recheck_output("usb.8"))
        receiver.get_property.assert_called_once_with("current-device")
        receiver.set_property.assert_called_once_with("device", "usb.8")
        receiver.reset_mock()
        worker._output_name = "hdmi"
        worker._recheck_output("usb.8")
        worker._recheck_output("hdmi")
        receiver.set_property.assert_not_called()

    def test_nondefault_explicit_voice_loss_does_not_mute_tv(self):
        self.direct.selectedOutput = device_key(self.analog)
        self.routes.ports("hdmi", pulse_routes([self.headphones, dict(name="hdmi")]))
        self.routes.ports("hdmi", pulse_routes([dict(name="hdmi")]))
        self.direct.protectOutput.assert_called_once_with(device_key(self.analog))
        self.client.playback.protectOutput.assert_not_called()

    def test_unrelated_headset_and_speaker_changes(self):
        self.routes.ports("hdmi", pulse_routes([self.headphones, dict(name="hdmi")]))
        self.routes.ports("alsa-stereo", pulse_routes([self.speakers]))
        self.direct.protectOutput.assert_not_called()
        self.client.playback.protectOutput.assert_not_called()

    def test_parked_bridge_and_audio_server_disappears(self):
        self.routing.call = old = Mock()
        old.protectOutput.return_value = True
        self.routes.ports("alsa-stereo", pulse_routes([self.headphones]))
        self.routes.ports("", {})
        old.protectOutput.assert_called_once()
        self.direct.protectOutput.assert_not_called()
        self.client.playback.protectOutput.assert_called_once()

    def test_template_and_demo_skip_probe(self):
        self.client.template = True
        routes = AudioRoutes(self.client, self.routing)
        routes.watch(True)
        self.assertIsNone(routes.devices)
        self.client.template = False
        self.client.isDemo = True
        routes = AudioRoutes(self.client, self.routing)
        routes.watch(True)
        self.assertIsNone(routes.devices)

    def test_route_mapping_prefers_stable_ids_and_refuses_ambiguous_names(self):
        sinks = pulse_routes([dict(name=n, description="TV") for n in ("hdmi.1", "hdmi.2")])
        first, second = device("hdmi.1", "TV"), device("hdmi.2", "TV")
        self.assertIs(device_for_sink("hdmi.2", sinks, [first, second]), second)
        self.assertIsNone(device_for_sink("hdmi.2", sinks, [first]))
        self.assertIsNone(device_for_sink("hdmi.2", sinks, [device("unrelated", "TV")]))
        self.routes.ports("hdmi.2", sinks)
        self.assertIs(self.routes.resolve_default([first, second], first), second)
        self.assertIs(self.routes.resolve_default([first], first), first)
        self.assertIsNone(self.routes.resolve_default([first], second))
