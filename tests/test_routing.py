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

    def test_initial_murmur_root_snapshot_needs_mute_without_redundant_move(self):
        s = self.mumble
        s.rooms = {0: {"name": "Community"}}
        s.destination = self.route._room(0)
        s.entering = True
        s._receive(9, pb.UserState(session=4, name="sam").SerializeToString())
        with patch.object(s, "_send") as send:
            s._receive(5, pb.ServerSync(session=4).SerializeToString())
            self.assertEqual(send.call_count, 1)
            state = send.call_args.args[1]
            self.assertTrue(state.self_mute)
            self.assertFalse(state.HasField("channel_id"))
            self.assertFalse(s.busy)
            self.assertEqual(s.channel, 0)
            self.assertTrue(s.muted)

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


class SwitchingClient(ClientStub):
    panelChanged = Signal()
    accountEnded = Signal(str)

    def __init__(self):
        super().__init__()
        self.settings["allowWebRTC"] = True
        self.api.allow_webrtc = True
        self.alpha = self._active = SimpleNamespace(site=self.site, serial="alpha", voice=self.voice)
        api = SimpleNamespace(**vars(self.api))
        api.base = self.servers[0]["url"]
        # The same username, user ID, channel IDs, hostname and pin are
        # deliberately advertised by two entirely different server sessions.
        self.servers[0].update(mumble=self.servers[1]["mumble"], sha256=PIN)
        self.beta = SimpleNamespace(site=api.base, serial="beta", voice=Voice(api))
        self.beta.voice.sounds = False
        self.beta.voice.roster(ACCESS, ROOMS)
        self.idle = Voice(SimpleNamespace(base="", token="", my_id=""))
        self.idle.sounds = False
        self.requests = []
        for account in (self.alpha, self.beta):
            account.voice.api.request = lambda method, path, cb, body, account=account: (
                self.requests.append((account.serial, path, body, cb))
            )
        self.api = SimpleNamespace(**vars(self.api))

    def accountName(self, site):
        return "Alpha" if site == self.alpha.site else "Beta"

    def switch(self, account=None):
        self._active = None
        self.site = self.myId = self.api.base = self.api.my_id = self.api.token = ""
        self.signedIn = False
        self.sessionEnded.emit()
        self.voice = self.idle
        self.panelChanged.emit()
        self.userData.emit()
        if account:
            self.signedIn = True
            self._active, self.voice = account, account.voice
            self.site = self.api.base = account.site
            self.myId = self.api.my_id = account.voice.api.my_id
            self.api.token = account.voice.api.token
            self.panelChanged.emit()
            self.userData.emit()


class LiveRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = c = SwitchingClient()
        self.mumble = Mumble(c.api, c.voice, playback=False)
        self.route = c.routing = PanelVoice(c, self.mumble)
        self.addCleanup(c.beta.voice.reset)
        self.addCleanup(c.alpha.voice.reset)
        self.addCleanup(self.mumble.leave)

    def connect_direct(self, pending=False):
        from PySide6.QtNetwork import QSslSocket

        m = self.mumble

        def joined(server, user, password, pin, target):
            m.endpoint = ("voice.example.org", 6000, pin)
            m.socket = QSslSocket(m)
            m.username = user
            m.rooms = {r["id"]: dict(r) for r in ROOMS["voice"]["channels"]}
            if pending:
                m.destination = target
                m.entering = True
            else:
                m.session = 123
                m.current = target["number"]
                m.users = {123: {"channel_id": m.current}}
            m.changed.emit()

        with patch.object(m, "join", side_effect=joined):
            self.route.join(7)
        self.assertTrue(m.active)
        self.assertEqual(self.route.callName, "Alpha")
        return m.socket

    def connect_bridge(self):
        self.route.useBridge(True)
        v = self.client.voice
        with patch.object(v, "_start", side_effect=v.changed.emit):
            self.route.join(7)
        v._answer({"session": 123, "sdp": "test"}, "", 200)
        v._signal('{"self":{"channel":7,"selfMuted":true}}')
        self.assertTrue(v.connected)
        self.assertIs(self.route.call, v)
        self.assertEqual(self.route.callSite, self.client.alpha.site)
        return v

    def test_panel_call_remains_with_owner_through_setup_and_identical_server(self):
        c, m, r = self.client, self.mumble, self.route
        socket = self.connect_direct()
        m.hold_mode = True
        m.sequence = 348
        with patch.object(m, "_stop_mic") as stop, patch.object(m, "_quiet") as quiet:
            c.switch()
            self.assertTrue(r.mismatch)
            self.assertFalse(r.canJoin)
            self.assertIs(r.call, m)
            self.assertIs(m.socket, socket)
            c.switch(c.beta)
            self.assertEqual(r.callSite, c.alpha.site)
            self.assertTrue(r.mismatch)
            self.assertFalse(r.canJoin)
            self.assertIs(m.bridge, c.alpha.voice)
            with patch.object(m, "move_to") as move, patch.object(c.voice, "_start") as launch:
                r.join(11)
                c.voice.join(11)
                move.assert_not_called()
                launch.assert_not_called()
            c.beta.voice.roster(dict(ACCESS, access="locked"), {})
            c.accountEnded.emit(c.beta.serial)
            c.switch(c.alpha)
            self.assertFalse(r.mismatch)
            self.assertTrue(r.canJoin)
            self.assertIs(m.socket, socket)
            self.assertEqual((m.session, m.channel, m.sequence, m.holdMode), (123, 7, 348, True))
            stop.assert_not_called()
            quiet.assert_not_called()
        c.switch(c.beta)
        c.accountEnded.emit(c.alpha.serial)
        self.assertFalse(m.active or r.mismatch)
        self.assertEqual(r.callSite, "")

    def test_parked_direct_call_monitors_original_room_and_access(self):
        c = self.client
        self.connect_direct()
        c.switch(c.beta)
        c.alpha.voice.roster(
            ACCESS, {"voice": {"connected": True, "channels": [{"id": 7, "name": "Other"}]}}
        )
        self.assertFalse(self.mumble.active)
        self.assertTrue(self.route.canJoin)
        c.alpha.voice.roster(ACCESS, ROOMS)
        c.switch(c.alpha)
        self.connect_direct()
        c.switch(c.beta)
        c.alpha.voice.roster(dict(ACCESS, access="locked"), ROOMS)
        self.assertFalse(self.mumble.active)

    def test_parked_direct_call_honors_original_server_pin(self):
        c = self.client
        self.connect_direct()
        c.switch(c.beta)
        c.servers[0]["sha256"] = "bb" * 32
        c.prefs.emit()
        self.assertTrue(self.mumble.active)
        c.servers[1]["sha256"] = "cc" * 32
        c.prefs.emit()
        self.assertFalse(self.mumble.active)

    def test_manual_call_stays_independent_of_panel_but_honors_saved_pin(self):
        from PySide6.QtNetwork import QSslSocket

        m, c = self.mumble, self.client
        m.socket = QSslSocket(m)
        m.endpoint = ("voice.example.org", 6000, PIN)
        m.changed.emit()
        self.assertEqual(self.route.callName, "Alpha")
        c.switch(c.beta)
        c.alpha.voice.roster({}, {})
        self.assertTrue(m.active)
        self.assertTrue(self.route.mismatch)
        c.servers[1]["sha256"] = "dd" * 32
        c.prefs.emit()
        self.assertFalse(m.active)

    def test_late_credential_rejection_does_not_prompt_on_new_workspace(self):
        m, c = self.mumble, self.client
        prompts = []
        self.route.prompt.connect(lambda *args: prompts.append(args))
        self.connect_direct(pending=True)
        c.switch(c.beta)
        m._receive(4, pb.Reject(type=pb.Reject.WrongServerPW).SerializeToString())
        self.assertFalse(m.active)
        self.assertEqual(prompts, [])
        with patch.object(m, "join") as join:
            self.route.authenticate("wrong", "private")
            join.assert_not_called()
        c.me = {}
        self.route.join(7)
        self.assertEqual(prompts, [("Games", "")])

    def test_pending_move_completes_on_original_socket_while_parked(self):
        c, m = self.client, self.mumble
        sock = self.connect_direct(pending=True)
        c.switch(c.beta)
        with patch.object(m, "_send"):
            m._receive(5, pb.ServerSync(session=123).SerializeToString())
            m._receive(9, pb.UserState(session=123, channel_id=7).SerializeToString())
        self.assertIs(m.socket, sock)
        self.assertTrue(m.connected and not m.busy and m.muted)
        self.assertTrue(self.route.mismatch)
        self.assertEqual(self.route.callSite, c.alpha.site)

    def test_background_bridge_keeps_session_state_and_original_controls(self):
        c, r = self.client, self.route
        v = self.connect_bridge()
        v.toggleMute()
        _, _, _, ack = c.requests.pop()
        ack({"muted": False}, "", 200, {})
        v._signal('{"self":{"channel":7,"selfMuted":false}}')
        self.assertFalse(v.muted)
        serial = v._serial
        c.switch(c.beta)
        self.assertTrue(r.mismatch)
        self.assertIs(r.call, v)
        self.assertFalse(v.muted)
        self.assertEqual(v._serial, serial)
        self.assertFalse(c.requests)
        with patch.object(c.voice, "_start") as start:
            c.voice.join(7)
            r.join(7)
            start.assert_not_called()
        self.mumble.join("voice.example.org", "other", "password", PIN)
        self.assertTrue(v.active and not self.mumble.active)
        r.call.toggleMute()
        owner, path, body, ack = c.requests.pop()
        self.assertEqual((owner, path.split("/")[-1], body["muted"]), ("alpha", "state", True))
        ack(body, "", 200, {})
        c.switch(c.alpha)
        self.assertFalse(r.mismatch)
        self.assertTrue(v.connected and v.muted)
        c.switch(c.beta)
        c.accountEnded.emit(c.alpha.serial)
        self.assertFalse(v.active)
        self.assertEqual(c.requests[-1][0], "alpha")
        self.assertTrue(c.requests[-1][1].endswith("/leave"))
        self.assertTrue(r.canJoin)

    def test_parked_bridge_stops_on_hidden_room_or_webrtc_disable(self):
        c = self.client
        v = self.connect_bridge()
        c.switch(c.beta)
        v.roster(ACCESS, {"voice": {"connected": True, "channels": []}})
        self.assertFalse(v.active)
        v.roster(ACCESS, ROOMS)
        c.switch(c.alpha)
        self.connect_bridge()
        c.switch(c.beta)
        c.settings["allowWebRTC"] = False
        c.prefs.emit()
        self.assertFalse(v.active)
