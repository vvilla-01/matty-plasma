import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import QObject, Signal

from matty.audio_routes import AudioRoutes, device_key, is_headset, pulse_routes


class Client(QObject):
    template = isDemo = False
    feedback = Signal(str)


def device(name, label):
    return SimpleNamespace(id=lambda: name.encode(), description=lambda: label, isNull=lambda: False)


class Routes(unittest.TestCase):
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
            active=True, selectedOutput="", _output=self.analog, protectOutput=Mock(return_value=True)
        )
        self.routing = SimpleNamespace(mumble=self.direct, call=self.direct)
        self.routes = AudioRoutes(self.client, self.routing)
        self.routes.devices = Mock()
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

    def test_unavailable_port(self):
        unavailable = dict(
            self.headphones, ports=[{"name": "analog-output-headphones", "availability": "not available"}]
        )
        self.assertFalse(pulse_routes([unavailable])["alsa-stereo"][0])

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
