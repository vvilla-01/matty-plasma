"""Silencing a call takes effect even while a join, move or unmute is pending."""

import os
import unittest
from unittest.mock import Mock, patch

from PySide6.QtWidgets import QApplication

from matty.mumble import Mumble, pb
from matty.voice import Voice


class SafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Mock(
            base="https://voice.invalid",
            token="test",
            my_id="user",
            epoch=2,
            allow_webrtc=True,
            offline=False,
            demo=False,
        )
        self.voice = v = Voice(self.api)
        self.addCleanup(v.reset)
        v._write = Mock()
        v._start = Mock()
        v.sounds = False
        v.roster(
            {"contract": 4, "access": "linked", "voice": {"talk": "on"}},
            {"voice": {"connected": True, "channels": [{"id": 2}, {"id": 4}]}},
        )

    def direct(self):
        c = Mumble(self.api, self.voice, playback=False)
        self.addCleanup(c.leave)
        c.socket = Mock()
        c.socket.bytesToWrite.return_value = 0
        c._owner = c._account()
        c._send = Mock()
        c.rooms = {2: {"name": "Room"}}
        c.users = {1: {"name": "Self", "channel_id": 2}}
        c._receive(5, pb.ServerSync(session=1).SerializeToString())
        return c

    def join(self):
        v = self.voice
        v.join(2)
        v._answer({"session": 1, "sdp": "test"}, "", 200)
        v._signal('{"self":{"channel":2}}')
        self.assertTrue(v.connected and v.muted)
        return v

    def reply(self, body=None, error=""):
        _, _, callback, payload = self.api.request.call_args.args
        callback(body if body is not None else payload, error, 503 if error else 200, {})

    def test_idle_actions_cannot_join_or_open_devices(self):
        for call in (self.voice, Mumble(self.api, playback=False)):
            self.assertFalse(call.muteMicrophone())
            self.assertFalse(call.protectOutput())
            self.assertFalse(call.active or call.deafened)
        self.api.request.assert_not_called()
        self.voice._write.assert_not_called()

    def test_direct_network_return_rejoins_once_muted_and_keeps_selected_room(self):
        c = self.direct()
        c.mic = mic = Mock()
        c._dial = Mock()
        c.network_changed(False)
        mic.stop.assert_called_once()
        self.assertTrue(c.reconnecting and c.muted and c._retry.isActive())
        self.assertEqual(c._retry.interval(), 60000)
        self.assertEqual(c.destination["number"], 2)
        c.network_changed(True)
        c.network_changed(True)
        c._dial.assert_called_once()
        self.assertFalse(c._retry.isActive())
        c.leave()
        c.network_changed(True, True)
        c._dial.assert_called_once()

    def test_direct_handoff_checks_owner_before_dialing(self):
        c = self.direct()
        c._dial = Mock()
        c.network_changed(False)
        self.api.epoch += 1
        c.network_changed(True)
        self.assertFalse(c.active)
        c._dial.assert_not_called()

    def test_bridge_handoff_silences_mic_and_honors_refusal_and_leave(self):
        v = self.join()
        v._start.reset_mock()
        v._recording = True
        v.network_changed(False)
        self.assertTrue(v.active and v.muted and not v.connected)
        v._start.assert_not_called()
        v.network_changed(True)
        v._start.assert_called_once()
        v._retry("Try later.", delay=22000)
        v.network_changed(True, True)
        v._start.assert_called_once()
        self.assertEqual(v._recover.interval(), 22000)
        v.leave()
        v.network_changed(True)
        v._start.assert_called_once()

    def test_established_bridge_moves_immediately_without_reopening_capture(self):
        v = self.join()
        v._start.reset_mock()
        v._recording = True
        v.network_changed(True, True)
        v._start.assert_called_once()
        self.assertTrue(v.muted and not v._recover.isActive())

    def test_direct_mic_mute_disarms_held_and_armed_push_to_talk(self):
        c = self.direct()
        c.hold_mode = True
        c.mic = mic = Mock()
        mic.stop.side_effect = c._capture
        self.assertTrue(c.muteMicrophone())
        self.assertFalse(c.muteMicrophone())
        mic.stop.assert_called_once()
        self.assertTrue(c.muted)
        self.assertFalse(c.deafened or c.holdMode)
        with patch.object(c, "_toggle_capture") as capture:
            c.hold(True)
            c.hold(False)
            capture.assert_not_called()
        c.setHoldMode(True)
        self.assertTrue(c.muteMicrophone())
        self.assertFalse(c.holdMode)
        self.assertTrue(c._send.call_args.args[1].self_mute)

    def test_direct_loss_between_attempts_stays_silent_on_reconnect(self):
        c = self.direct()
        c._lost("Interrupted")
        c._retry.stop()
        self.assertTrue(c.reconnecting)
        self.assertTrue(c.protectOutput())
        c.socket = Mock()
        c.rooms = {2: {"name": "Room"}}
        c.users = {1: {"name": "Self", "channel_id": 2}, 3: {"name": "Peer", "channel_id": 2}}
        c._receive(5, pb.ServerSync(session=1).SerializeToString())
        self.assertTrue(c.connected and c.muted and c.deafened)
        self.assertFalse(c.reconnecting)
        self.assertTrue(c._send.call_args.args[1].self_deaf)
        with patch.object(c, "_listen") as receive:
            c._receive(1, b"\x80\x03\x01\x01A")
            receive.assert_not_called()
            c.toggleDeafen()
            self.assertTrue(c.muted)
            c._receive(1, b"\x80\x03\x01\x01A")
            receive.assert_called_once_with(3, b"A")

    def test_bridge_mute_is_one_way_without_muting_the_listener(self):
        v = self.join()
        self.assertFalse(v.muteMicrophone())
        v.toggleMute()
        self.reply()
        self.assertFalse(v.muted)
        self.assertTrue(v.muteMicrophone())
        v._write.assert_called_with(mic=False, deaf=False)
        self.assertFalse(v.muteMicrophone())
        self.reply()
        self.assertTrue(v.muted and not v.deafened)
        self.assertFalse(v.muteMicrophone())
        self.assertEqual(self.api.request.call_count, 2)

    def test_bridge_mute_preempts_inflight_unmute(self):
        v = self.join()
        v.toggleMute()
        self.assertTrue(v.micPending)
        self.assertTrue(v.muteMicrophone())
        self.assertFalse(v.micPending)
        self.assertFalse(v.muteMicrophone())
        self.assertEqual(self.api.request.call_count, 1)
        self.reply()
        self.assertEqual(self.api.request.call_args.args[3], {"muted": True, "deafened": False})
        v._signal('{"self":{"channel":2,"selfMuted":false}}')
        self.reply()
        self.assertTrue(v.muted and not v.deafened)
        self.assertFalse(any(c.kwargs.get("mic") for c in v._write.call_args_list))

    def test_bridge_mute_cancels_pending_remote_unmute(self):
        v = self.join()
        v._signal('{"self":{"channel":2,"selfMuted":true}}')
        v.toggleMute()
        self.reply()
        self.assertTrue(v.muted and v._pending.isActive())
        self.assertTrue(v.micPending)
        self.assertTrue(v.muteMicrophone())
        self.assertFalse(v.micPending)
        self.assertFalse(v._pending.isActive())
        v._signal('{"self":{"channel":2,"selfMuted":false}}')
        self.assertTrue(v.muted)
        v._write.assert_called_with(mic=False, deaf=False)

    def test_bridge_stop_both_directions_before_reply(self):
        v = self.join()
        v.toggleMute()
        self.reply()
        v.effects["join"] = cue = Mock()
        self.assertTrue(v.protectOutput())
        v._write.assert_called_with(mic=False, deaf=True)
        cue.stop.assert_called_once()
        self.assertTrue(v.muted and v.deafened)
        self.assertFalse(v.protectOutput())
        self.reply(error="Offline")
        self.assertTrue(v.muted and v.deafened)
        v._signal('{"self":{"channel":2}}')
        self.assertTrue(v.muted and v.deafened)
        v.toggleDeafen()
        self.reply()
        self.assertTrue(v.muted and not v.deafened)

    def test_late_enable_audio_cannot_undo_headphone_loss(self):
        v = self.join()
        v.toggleDeafen()
        self.reply()
        v.toggleDeafen()
        self.assertTrue(v.protectOutput())
        self.reply()
        self.assertEqual(self.api.request.call_args.args[3], {"muted": True, "deafened": True})
        self.reply({"muted": False, "deafened": False})
        self.assertTrue(v.muted and v.deafened)
        v._write.assert_called_with(mic=False, deaf=True)

    def test_loss_during_join_and_reconnect(self):
        v = self.voice
        v.join(2)
        self.assertTrue(v.protectOutput())
        v._answer({"session": 1, "sdp": "test"}, "", 200)
        v._signal('{"self":{"channel":2}}')
        self.assertEqual(self.api.request.call_args.args[3], {"muted": True, "deafened": True})
        self.reply()
        v._retry("Lost connection")
        v._answer({"session": 2, "sdp": "test"}, "", 200)
        v._signal('{"self":{"channel":2}}')
        self.assertTrue(v.connected and v.muted and v.deafened)
        self.assertTrue(all(c.kwargs.get("deaf") for c in v._write.call_args_list if "mic" in c.kwargs))

    def test_loss_during_move_preserves_room_and_deafen(self):
        v = self.join()
        v.move(4)
        v.protectOutput()
        v._write.assert_called_with(mic=False, deaf=True)
        self.reply()
        self.assertEqual(v.channel, 4)
        self.assertEqual(self.api.request.call_args.args[3], {"muted": True, "deafened": True})
        self.reply()
        self.assertTrue(v.connected and v.muted and v.deafened)

    def test_new_call_does_not_inherit_pending_toggle(self):
        v = self.join()
        v.toggleMute()
        stale = self.api.request.call_args.args[2]
        v.protectOutput()
        v.leave()
        self.join()
        stale({"muted": False}, "", 200, {})
        self.assertTrue(v.connected and v.muted and not v.deafened)
        v._write.assert_called_with(mic=False, deaf=False)
