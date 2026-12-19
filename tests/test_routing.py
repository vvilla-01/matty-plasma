"""Route selection, authorization and session isolation for Matty panel joins."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from matty.mumble import Mumble, pb
from matty.routing import PanelVoice
from matty.voice import Voice

ACCESS = {"access": "linked", "contract": 4, "voice": {"talk": "on"}}
ROOMS = {
    "voice": {
        "connected": True,
        "channels": [
            {"id": 0, "name": "Community"},
            {"id": 7, "name": "Games", "parent": 0},
            {"id": 11, "name": "Games", "parent": 7},
        ],
    }
}
PIN = "aa" * 32


class ClientStub(QObject):
    feedback = Signal(str)
    userData = Signal()
    prefs = Signal()
    sessionEnded = Signal()
    signedIn = True
    template = isDemo = False
    site = "https://chat.example.org"
    myId = "123456"
    me = {"username": "sam"}

    def __init__(self):
        super().__init__()
        self.settings = {"allowWebRTC": False}
        self.servers = [
            {"url": "https://other.invalid", "mumble": "wrong.invalid"},
            {"url": self.site, "mumble": "voice.example.org:6000", "sha256": PIN},
        ]
        self.api = SimpleNamespace(
            offline=False,
            demo=False,
            my_id=self.myId,
            token="secret",
            base=self.site,
            allow_webrtc=False,
            epoch=1,
        )
        self.voice = Voice(self.api)
        self.voice.sounds = False
        self.voice.roster(ACCESS, ROOMS)


class RoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = c = ClientStub()
        self.mumble = Mumble(c.api, c.voice, playback=False)
        self.route = PanelVoice(c, self.mumble)
        self.bridge = self.enterContext(patch.object(c.voice, "join"))
        self.direct = self.enterContext(patch.object(self.mumble, "join"))
        self.addCleanup(self.mumble.leave)
        self.addCleanup(c.voice.reset)

    def test_selected_site_without_webrtc_and_zero_root(self):
        self.route.join(0)
        self.direct.assert_called_once_with(
            "voice.example.org:6000", "sam", "", PIN, {"number": 0, "name": "Community", "parent": None}
        )
        self.assertNotIn(self.client.api.token, self.direct.call_args.args)
        self.bridge.assert_not_called()

    def test_bridge_only_when_no_host_or_explicitly_chosen(self):
        c = self.client
        c.api.allow_webrtc = c.settings["allowWebRTC"] = True
        self.route.join(7)
        self.bridge.assert_not_called()
        self.route.useBridge(True)
        self.route.join(7)
        self.bridge.assert_called_once_with(7)
        self.route.useBridge(False)
        c.servers = []
        c.prefs.emit()
        self.route.join(11)
        self.bridge.assert_called_with(11)
        self.assertEqual(self.bridge.call_count, 2)

    def test_refused_or_unknown_channels_and_template_are_inert(self):
        c = self.client
        self.route.join(99)
        for key in ("template", "isDemo"):
            setattr(c, key, True)
            self.route.join(7)
            setattr(c, key, False)
        c.voice.roster(dict(ACCESS, access="locked"), ROOMS)
        self.route.join(7)
        c.voice.roster(dict(ACCESS, voice={"talk": "off"}), ROOMS)
        self.route.join(7)
        c.voice.roster(dict(ACCESS, app={"check": "require", "state": "none"}), ROOMS)
        self.route.join(7)
        self.direct.assert_not_called()
        self.bridge.assert_not_called()

    def test_retry_cannot_send_password_to_another_host(self):
        self.mumble.credentialsNeeded.emit(7, "Games", "sam")
        self.client.servers[1]["mumble"] = "another.example.org"
        self.client.prefs.emit()
        self.route.authenticate("sam", "private")
        self.direct.assert_not_called()

    def test_room_removed_while_password_prompt_is_open(self):
        self.mumble.credentialsNeeded.emit(7, "Games", "sam")
        self.client.voice.roster(ACCESS, {"voice": {"connected": True, "channels": []}})
        self.route.authenticate("sam", "private")
        self.direct.assert_not_called()

    def test_credential_prompt_reuses_destination_and_never_uses_bridge(self):
        self.client.api.allow_webrtc = self.client.settings["allowWebRTC"] = True
        self.mumble.credentialsNeeded.emit(11, "Games", "sam")
        self.route.authenticate("Alias", "voice-only")
        self.direct.assert_called_once_with(
            "voice.example.org:6000",
            "Alias",
            "voice-only",
            PIN,
            {"number": 11, "name": "Games", "parent": 7},
        )
        self.mumble._error("Certificate mismatch.")
        self.bridge.assert_not_called()

    def test_pending_join_requires_correct_id_and_visible_parent(self):
        room = {"number": 7, "name": "Games", "parent": 0}
        self.mumble.rooms = {7: {"name": "Games", "parent": 3}}
        self.assertFalse(self.mumble.matches(room))
        self.assertTrue(self.mumble.matches(dict(room, parent=None)))
        self.mumble.destination = room
        self.mumble.entering = True
        self.mumble._receive(5, pb.ServerSync(session=4).SerializeToString())
        self.assertFalse(self.mumble.connected)
        self.assertIsNone(self.mumble.destination)
        self.assertIn("does not match", self.mumble.status)

    def test_direct_channel_cues_and_deafen(self):
        s = self.mumble
        s.changed.connect(s._room_sounds)
        with patch.object(self.client.voice, "play_cue") as cue:
            s.rooms = {0: {"name": "Community"}}
            s.users = {123: {"channel_id": 0}}
            s.session = 123
            s.current = 0
            s.changed.emit()
            s._receive(9, pb.UserState(session=99, name="Leo", channel_id=0).SerializeToString())
            s._receive(8, pb.UserRemove(session=99).SerializeToString())
            s.deaf = True
            s.changed.emit()
            s._receive(9, pb.UserState(session=99, name="Leo", channel_id=0).SerializeToString())
            s.deaf = False
            s.changed.emit()
            s.leave()
            self.assertEqual(
                [x.args[0] for x in cue.call_args_list], ["join", "other_join", "other_leave", "leave"]
            )

    def test_root_requires_server_confirmation(self):
        s = self.mumble
        s.rooms = {0: {"name": "Community"}}
        s.destination = self.route._room(0)
        s.entering = True
        with patch.object(s, "_send"):
            s._receive(5, pb.ServerSync(session=4).SerializeToString())
            self.assertTrue(s.busy)
            s._receive(9, pb.UserState(session=4, name="sam").SerializeToString())
            self.assertTrue(s.busy)
            s._receive(9, pb.UserState(session=4, channel_id=0).SerializeToString())
            self.assertFalse(s.busy)

    def test_moves_between_direct_and_panel_controls(self):
        from PySide6.QtNetwork import QSslSocket

        s = self.mumble
        s.socket = QSslSocket(s)
        s.endpoint = ("voice.example.org", 6000, PIN)
        s.session = 123
        s.rooms = {
            0: {"name": "Community"},
            7: {"name": "Games", "parent": 0},
            11: {"name": "Games", "parent": 7},
        }
        s.users = {123: {"channel_id": 0}}
        s.current = 0
        with patch.object(s, "_send"):
            self.route.join(7)
            self.assertTrue(s.busy)
            s._receive(9, pb.UserState(session=123, channel_id=7).SerializeToString())
            s.move(11)
            self.assertTrue(s.active)
            self.assertTrue(s.busy)
            s._receive(9, pb.UserState(session=123, channel_id=11).SerializeToString())
            self.assertEqual(s.channel, 11)
            self.route.join(0)
            self.client.voice.roster(ACCESS, {"voice": {"connected": True, "channels": []}})
            self.assertFalse(s.active)

    def test_mute_and_audio_suppression_until_move_confirmed(self):
        s = self.mumble
        s.session = 123
        s.rooms = {0: {"name": "Root"}, 1: {"name": "Game room", "parent": 0}}
        s.users = {123: {"channel_id": 0}, 33: {"channel_id": 0}}
        s.current = 0
        with patch.object(s, "_send"), patch.object(s, "_listen") as receive:
            s.move(1)
            packet = b"\x80\x21\x01\x01A"
            s._receive(1, packet)
            receive.assert_not_called()
            s._receive(9, pb.UserState(session=123, channel_id=1).SerializeToString())
            self.assertEqual(s.channel, 1)
            self.assertFalse(s.busy)
            self.assertTrue(s.muted)
