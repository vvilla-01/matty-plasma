"""No microphone, network or audio devices needed."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from PySide6.QtWidgets import QApplication

from matty import voice_peer
from matty.voice import Voice, channels_for
from matty.voice_peer import check_answer, voice_offer


def fixture(name):
    return json.loads((Path(__file__).parent / "fixtures" / "voice" / (name + ".json")).read_text())


class FakeAPI:
    base = "https://voice.invalid"
    token = "test"
    my_id = "dave"
    epoch = 0
    allow_webrtc = True
    demo = offline = False

    def __init__(self):
        self.calls = []

    def request(self, method, path, callback, body):
        self.calls.append((path.split("/")[-1], body, callback))


class VoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = FakeAPI()
        self.voice = v = Voice(self.api)
        v.sounds = False
        self.commands = []
        v._write = lambda **event: self.commands.append(event)
        v._start = lambda: None
        v.roster(fixture("access-voice-on"), fixture("voice-shown"))

    def tearDown(self):
        self.voice.reset()

    def join(self):
        self.voice.join(2)
        self.voice._answer(fixture("voice-join"), "", 200)
        self.voice._signal(json.dumps(fixture("voice-signal-self")))
        self.assertTrue(self.voice.connected)
        self.assertTrue(self.voice.muted)

    def test_root_and_hidden_parents(self):
        self.assertEqual([r["number"] for r in self.voice.channels], [2, 4, 1])
        self.assertEqual(self.voice.channels[1]["people"][0]["name"], "Bob")
        rows = channels_for({"connected": True, "channels": [{"id": 0}], "people": [{"name": "A"}]})
        self.assertEqual(rows[0]["people"][0]["name"], "A")
        self.assertEqual(channels_for({"connected": False, "channels": [{"id": 0}]}), [])

    def test_offline_demo_disabled_and_unlinked_never_join(self):
        for flag, value in [("offline", True), ("demo", True), ("allow_webrtc", False)]:
            setattr(self.api, flag, value)
            self.voice.join(2)
            self.assertFalse(self.voice.active)
            setattr(self.api, flag, not value)
        self.voice.roster({"access": "locked", "voice": {"talk": "on"}}, fixture("voice-shown"))
        self.voice.join(2)
        self.assertFalse(self.voice.active)
        self.assertEqual(self.api.calls, [])

    def test_capture_requires_both_user_and_server(self):
        self.join()
        v = self.voice
        v.toggleMute()
        op, body, done = self.api.calls[-1]
        self.assertEqual((op, body), ("state", {"muted": False, "deafened": False}))
        done(body, "", 200, {})
        self.assertTrue(v.muted)  # Mumble has not confirmed yet.
        v._signal('{"self":{"channel":2}}')
        self.assertFalse(v.muted)
        v._signal(json.dumps(fixture("voice-signal-talking")))
        self.assertIn(12, v.talking)
        v._signal('{"self":{"channel":2,"suppressed":true}}')
        self.assertTrue(v.restricted)
        self.assertTrue(v.muted)
        self.assertNotIn(12, v.talking)
        v._signal('{"self":{"channel":2}}')
        self.assertTrue(v.muted)
        self.assertFalse(self.commands[-1]["mic"])

    def test_microphone_is_local_and_resolved_on_each_activation(self):
        v = self.voice
        v.microphone_source = Mock(side_effect=["alsa_input.usb_test", ""])
        self.join()
        v.toggleMute()
        self.api.calls[-1][2]({"muted": False}, "", 200, {})
        v.microphone_source.assert_not_called()
        v._signal('{"self":{"channel":2,"source":"server_choice"}}')
        v._signal('{"self":{"channel":2}}')
        v.microphone_source.assert_called_once_with()
        self.assertEqual(self.commands[-1], {"mic": True, "deaf": False, "source": "alsa_input.usb_test"})
        v.toggleMute()
        self.assertEqual(self.commands[-1], {"mic": False, "deaf": False})
        self.api.calls[-1][2]({"muted": True}, "", 200, {})
        v.toggleMute()
        self.api.calls[-1][2]({"muted": False}, "", 200, {})
        self.assertEqual(v.microphone_source.call_count, 2)
        self.assertEqual(self.commands[-1], {"mic": True, "deaf": False})
        for _, body, _ in self.api.calls:
            self.assertNotIn("alsa_input.usb_test", json.dumps(body))

    def test_missing_microphone_returns_server_to_mute_without_opening_default(self):
        self.join()
        v = self.voice
        v.microphone_source = lambda: None
        v._signal('{"self":{"channel":2}}')
        v.toggleMute()
        self.api.calls[-1][2]({"muted": False}, "", 200, {})
        op, body, done = self.api.calls[-1]
        self.assertEqual((op, body), ("state", {"muted": True, "deafened": False}))
        done(body, "", 200, {})
        v._signal('{"self":{"channel":2}}')
        self.assertTrue(v.connected and v.muted)
        self.assertFalse(v.micPending)
        self.assertIn("microphone unavailable", v.status)
        self.assertFalse(any(c.get("mic") for c in self.commands))

    def test_peer_sets_and_clears_source_only_in_null_state(self):
        peer = voice_peer.Peer.__new__(voice_peer.Peer)
        peer.pipeline = Mock()
        peer.selector = Mock()
        peer.mic = Mock()
        peer.pending = b""
        peer.answered = True
        peer.recording = False
        commands = (
            b'{"mic":true,"source":"alsa_input.usb_test"}\n'
            b'{"mic":true,"source":"ignored"}\n'
            b'{"mic":false}\n'
            b'{"mic":true}\n'
        )
        with (
            patch.object(voice_peer, "Gst", create=True) as gst,
            patch.object(voice_peer.os, "read", return_value=commands),
        ):
            peer.mic.get_state.return_value = (None, gst.State.NULL, None)
            self.assertTrue(peer._command())
            self.assertEqual(
                peer.mic.method_calls,
                [
                    call.get_state(0),
                    call.set_property("device", "alsa_input.usb_test"),
                    call.set_state(gst.State.PLAYING),
                    call.set_state(gst.State.NULL),
                    call.get_state(0),
                    call.set_property("device", None),
                    call.set_state(gst.State.PLAYING),
                ],
            )
            peer._record(False)
            peer.mic.reset_mock()
            peer.mic.get_state.return_value = (None, gst.State.READY, None)
            with patch.object(voice_peer, "send") as send:
                peer._record(True, "alsa_input.usb_test")
                send.assert_called_once_with(micError=True)
            self.assertFalse(peer.recording)
            peer.mic.set_property.assert_not_called()

    def test_server_move_mutes_and_ignores_late_unmute(self):
        self.join()
        v = self.voice
        v._signal('{"self":{"channel":2}}')
        v.toggleMute()
        self.api.calls[-1][2]({"muted": False}, "", 200, {})
        self.assertFalse(v.muted)
        v._signal('{"self":{"channel":4}}')
        self.assertTrue(v.muted)
        self.assertFalse(self.commands[-1]["mic"])
        v.toggleMute()
        v._signal('{"self":{"channel":2}}')
        v._signal('{"self":{"channel":4}}')
        self.api.calls[-1][2]({"muted": False}, "", 200, {})
        self.assertTrue(v.muted)
        self.assertFalse(self.commands[-1]["mic"])

    def test_move_mutes_before_destination(self):
        self.join()
        v = self.voice
        v._signal('{"self":{"channel":2}}')
        v.toggleMute()
        self.api.calls[-1][2]({"muted": False}, "", 200, {})
        self.assertFalse(v.muted)
        v.move(4)
        self.assertTrue(v.muted)
        self.assertEqual(self.api.calls[-1][0], "state")
        self.api.calls[-1][2]({"muted": True}, "", 200, {})
        self.assertEqual(self.api.calls[-1][0], "move")
        self.api.calls[-1][2]({"channel": 4}, "", 200, {})
        self.assertEqual(v.label, "Duo")

    def test_replaced_and_late_reply(self):
        self.join()
        self.voice.toggleMute()
        callback = self.api.calls[-1][2]
        self.voice._signal('{"end":"replaced","reason":"Other device."}')
        callback({"muted": False}, "", 200, {})
        self.assertFalse(self.voice.active)
        self.assertTrue(self.voice.muted)
        self.assertEqual(self.voice.status, "Other device.")
        self.assertNotIn("leave", [r[0] for r in self.api.calls])

    def test_denial_disconnect_and_retry(self):
        self.join()
        self.voice._signal(json.dumps(fixture("voice-signal-end")))
        self.assertFalse(self.voice.active)
        self.join()
        self.voice._signal('{"end":"mumble"}')
        self.assertTrue(self.voice._recover.isActive())
        self.voice.leave()
        self.assertFalse(self.voice._recover.isActive())

    def test_ice_filters(self):
        audio = "m=audio 0 UDP/TLS/RTP/SAVPF 111\r\n"
        offer = (
            audio + "a=sendonly\r\na=rtpmap:111 opus/48000/2\r\n"
            "a=extmap:1 urn:ietf:params:rtp-hdrext:ssrc-audio-level\r\n"
            "a=candidate:1 1 UDP 1 127.0.0.1 9001 typ host\r\n"
            "a=candidate:2 1 TCP 1 127.0.0.1 9002 typ host\r\n"
            + (audio + "a=bundle-only\r\na=recvonly\r\n") * 4
            + "m=application 0 UDP/DTLS/SCTP webrtc-datachannel\r\n"
        )
        clean = voice_offer(offer)
        self.assertNotIn("audio 0", clean)
        self.assertNotIn("TCP", clean)
        self.assertNotIn("bundle-only", clean)
        check_answer(clean, allow_loopback=True)
        check_answer(clean.replace("127.0.0.1", "192.168.3.4"))
        with self.assertRaises(ValueError):
            check_answer(clean)
        for invalid in ("example.org", "169.254.169.254", "0.0.0.0", "224.1.1.1"):
            with self.assertRaises(ValueError):
                check_answer(clean.replace("127.0.0.1", invalid))
