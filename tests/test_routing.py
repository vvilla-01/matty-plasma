"""Route selection, authorization and session isolation for Matty panel joins."""

import itertools
import os
import struct
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QAbstractSocket, QSslSocket
from PySide6.QtWidgets import QApplication

from matty.mumble import LONG, NAME, SLICE, Mumble, pb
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
        notices = []
        m.notice.connect(notices.append)
        m._receive(4, pb.Reject(type=pb.Reject.WrongServerPW, reason="credential echo").SerializeToString())
        self.assertNotIn("credential echo", str(notices) + m.reason)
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


class DirectReconnectTests(unittest.TestCase):
    """Keep the original login and admission checks while the socket is gone."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = c = SwitchingClient()
        self.call = m = Mumble(c.api, c.voice, playback=False)
        self.route = PanelVoice(c, m)
        self.addCleanup(c.beta.voice.reset)
        self.addCleanup(c.alpha.voice.reset)
        self.addCleanup(m.leave)
        self.dial = self.enterContext(patch.object(QSslSocket, "connectToHostEncrypted"))
        self.peer = self.enterContext(patch.object(m, "_peer", return_value=PIN))
        self.send = self.enterContext(patch.object(m, "_send"))
        self.prompts = []
        self.route.prompt.connect(lambda *args: self.prompts.append(args))

    def sync(self, channel=7, name="Games"):
        m = self.call
        m.rooms = {0: {"name": "Community"}, 7: {"name": name, "parent": 0}}
        m.users = {22: {"channel_id": channel, "name": "sam"}}
        m._receive(5, pb.ServerSync(session=22).SerializeToString())

    def start(self):
        m = self.call
        self.route._connect(self.route._room(7), "sam", "sample")
        m.socket.encrypted.emit()
        self.sync()
        self.assertTrue(m.connected and not m.busy)
        self.assertEqual(self.route.callName, "Alpha")
        return m

    def resume(self):
        m = self.call
        self.assertTrue(m._retry.isActive())
        m._retry.stop()
        m._resume()
        self.assertTrue(m.reconnecting and m.busy and m.socket)
        self.dial.assert_called_with("voice.example.org", 6000)

    def ended(self):
        m = self.call
        self.assertFalse(m.active or m.reconnecting or m._retry.isActive())
        self.assertFalse(m.password or m._credential or m.endpoint)
        count = self.dial.call_count
        m._resume()
        self.assertEqual(self.dial.call_count, count)

    def test_disconnect_silences_audio_preserves_origin_and_blocks_until_arrival(self):
        m = self.start()
        self.client.switch(self.client.beta)
        old, mic, speaker = m.socket, Mock(), Mock()
        m.hold_mode, m.mic, m.speakers[1] = True, mic, speaker
        m.speaking[1] = 123
        old.errorOccurred.emit(QAbstractSocket.SocketError.RemoteHostClosedError)
        mic.stop.assert_called_once()
        speaker.stop.assert_called_once()
        self.assertFalse(m.connected or m.holdMode or m.talking or m.channels)
        self.assertTrue(m.active and m.busy and m.muted and self.route.mismatch)
        self.assertFalse(self.route.canJoin)
        self.assertEqual((self.route.callName, m.label), ("Alpha", "Games"))
        self.resume()
        new = m.socket
        # A late callback on the old socket must never affect its replacement.
        old.disconnected.emit()
        old.errorOccurred.emit(QAbstractSocket.SocketError.SslHandshakeFailedError)
        self.assertIs(m.socket, new)
        new.encrypted.emit()
        login = self.send.call_args.args[1]
        self.assertEqual((login.username, login.password), ("sam", "sample"))
        self.sync(channel=0)
        self.assertTrue(m.busy and m.reconnecting)
        state = self.send.call_args.args[1]
        self.assertTrue(state.self_mute)
        self.assertEqual(state.channel_id, 7)
        with patch.object(m, "_listen") as receive:
            m._receive(1, b"\x80\x16\x01\x01A")
            receive.assert_not_called()
        m._receive(9, pb.UserState(session=22, channel_id=7).SerializeToString())
        self.assertTrue(m.connected and m.muted and not m.busy)
        self.assertFalse(m.reconnecting)
        self.assertEqual(self.route.callName, "Alpha")
        self.client.alpha.voice.roster(ACCESS, {"voice": {"connected": True, "channels": []}})
        self.ended()

    def test_what_arrives_is_read_after_the_socket_has_reported_it(self):
        m = self.start()
        m.buffer.extend(struct.pack(">HI", 8, 0))
        with patch.object(QSslSocket, "isEncrypted", return_value=True), patch.object(m, "_receive") as got:
            m.socket.readyRead.emit()
            m.socket.readyRead.emit()
            got.assert_not_called()
            while m.rest.isActive():
                self.app.processEvents()
            got.assert_called_once_with(8, b"")

    def test_leave_and_revocation_cancel_scheduled_attempts(self):
        m, c = self.start(), self.client
        m.socket.disconnected.emit()
        m.leave()
        self.ended()
        self.start().socket.disconnected.emit()
        c.switch(c.beta)
        c.alpha.voice.roster(ACCESS, {"voice": {"connected": True, "channels": []}})
        self.ended()

    def test_changed_pin_and_owner_logout_cancel_retry(self):
        m, c = self.start(), self.client
        m.socket.disconnected.emit()
        self.resume()
        c.servers[1]["sha256"] = "ee" * 32
        c.prefs.emit()
        self.ended()
        c.servers[1]["sha256"] = PIN
        c.prefs.emit()
        self.start().socket.disconnected.emit()
        c.switch(c.beta)
        c.accountEnded.emit(c.alpha.serial)
        self.ended()

    def test_offline_or_changed_login_cannot_reconnect(self):
        m, c = self.start(), self.client
        m.socket.disconnected.emit()
        c.alpha.voice.api.offline = True
        m._resume()
        self.ended()
        self.assertEqual(self.dial.call_count, 1)
        c.alpha.voice.api.offline = False
        self.start().socket.disconnected.emit()
        self.resume()
        c.alpha.voice.api.epoch += 1
        self.send.reset_mock()
        m.socket.encrypted.emit()
        self.send.assert_not_called()
        self.ended()

    def test_bounded_retries_even_with_flapping_connections(self):
        m = self.start()
        for i, delay in enumerate((1000, 2000, 5000, 10000)):
            m.socket.errorOccurred.emit(QAbstractSocket.SocketError.NetworkError)
            self.assertEqual(m._retry.interval(), delay)
            self.resume()
            if i % 2:
                m.socket.encrypted.emit()
                self.sync()
        m.socket.disconnected.emit()
        self.assertEqual(self.dial.call_count, 5)
        self.ended()

    def test_stable_recovery_resets_budget_and_preserves_deafen(self):
        m = self.start()
        m.toggleDeafen()
        m.last -= 21
        m._tick()
        self.resume()
        m.socket.encrypted.emit()
        self.sync()
        self.assertTrue(m.muted and m.deafened)
        self.assertTrue(self.send.call_args.args[1].self_deaf)
        m._stable_since -= 31
        m.socket.disconnected.emit()
        self.assertEqual(m._retry.interval(), 1000)

    def test_reconnect_verifies_peer_and_room_and_never_prompts(self):
        m = self.start()
        m.socket.disconnected.emit()
        self.resume()
        self.peer.return_value = "ff" * 32
        self.send.reset_mock()
        m.socket.encrypted.emit()
        self.send.assert_not_called()
        self.ended()
        self.peer.return_value = PIN
        self.start().socket.disconnected.emit()
        self.resume()
        m.socket.encrypted.emit()
        self.sync(name="Different room")
        self.ended()
        self.start().socket.disconnected.emit()
        self.resume()
        m.socket.encrypted.emit()
        m._receive(4, pb.Reject(type=pb.Reject.WrongServerPW).SerializeToString())
        self.assertFalse(self.prompts)
        self.ended()

    def test_failed_first_join_kick_and_tls_failure_are_terminal(self):
        self.route.join(7)
        self.call.socket.disconnected.emit()
        self.ended()
        self.start()._receive(8, pb.UserRemove(session=22, ban=True).SerializeToString())
        self.ended()
        self.start().socket.errorOccurred.emit(QAbstractSocket.SocketError.SslHandshakeFailedError)
        self.ended()


class Arrived:
    """An encrypted connection on which these packets wait."""

    def __init__(self, *messages):
        kinds = {pb.ServerSync: 5, pb.ChannelState: 7, pb.UserRemove: 8, pb.UserState: 9}
        packets = ((kinds[type(m)], m.SerializeToString()) for m in messages)
        self.waiting = b"".join(struct.pack(">HI", kind, len(data)) + data for kind, data in packets)

    def readAll(self):
        data, self.waiting = self.waiting, b""
        return data

    def isEncrypted(self):
        return True

    def bytesToWrite(self):
        return 0

    def write(self, data):
        pass

    def abort(self):
        pass

    deleteLater = abort


class DirectReadingTests(unittest.TestCase):
    """What a Mumble server sends is read for a moment at a time, and the roster is not shown for each message."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = ClientStub().api
        self.start()

    def start(self):
        self.call = m = Mumble(self.api, playback=False)
        self.addCleanup(m.leave)
        m._owner = m._account()
        self.receive(
            pb.ChannelState(channel_id=0, name="Community"),
            pb.UserState(session=1, name="sam", channel_id=0),
            pb.ServerSync(session=1),
        )
        self.assertTrue(m.connected)
        return m

    def receive(self, *messages):
        self.call.socket = Arrived(*messages)
        with patch("matty.mumble.time.monotonic", return_value=100.0):
            self.call._read()

    def rested(self, seconds):
        """The pause after a roster ends this long after it was shown."""
        self.call.shown.stop()
        with patch("matty.mumble.time.monotonic", return_value=100.0 + seconds):
            self.call.shown.timeout.emit()

    def test_names_have_a_longest_length(self):
        for message in (pb.ChannelState(channel_id=7), pb.UserState(session=7)):
            with self.subTest(type(message).__name__):
                m = self.start()
                message.name = "\u00e9" * NAME
                self.receive(message)
                self.assertEqual((m.rooms.get(7) or m.users.get(7))["name"], message.name)
                message.name += "a"
                self.receive(message)
                self.assertEqual((m.active, m.status), (False, "Invalid Mumble packet."))

    def test_roster_shows_a_burst_at_once(self):
        m = self.call
        m.shown.stop()  # Some time after joining.
        shown = []
        m.rosterChanged.connect(lambda: shown.append(sum(len(room["people"]) for room in m.channels)))
        self.receive(pb.UserState(session=2, name="Ben"))
        self.assertEqual(shown, [2])
        self.receive(*(pb.UserState(session=n, name="Ben") for n in range(3, 60)))
        m._listen(3, b"packet")
        self.assertEqual(shown, [2])
        self.assertTrue(m.shown.isActive())
        self.rested(0.05)
        self.assertEqual(shown, [2, 59])
        self.receive(pb.UserRemove(session=2))
        self.assertTrue(m.shown.isActive())
        m.leave()
        self.assertFalse(m.shown.isActive())
        self.assertEqual(shown[-1], 0)

    def test_a_long_roster_rests_longer_when_drawing_it_took_long(self):
        for people, took, pause in ((LONG, 1.125, 50), (LONG + 1, 0.0625, 50), (LONG + 1, 1.125, 4500)):
            with self.subTest(people=people, took=took):
                m = self.start()
                m.users.update({n: {"name": "Ben"} for n in range(2, people)})  # The room counts too.
                m.shown.stop()  # Some time after joining.
                shown = Mock()
                m.rosterChanged.connect(shown)
                self.receive(pb.UserState(session=2, self_mute=True))
                self.receive(pb.UserState(session=2, self_mute=False))
                shown.assert_called_once_with()
                self.rested(took)
                self.assertTrue(m.shown.isActive())
                self.assertEqual(m.shown.interval(), pause)
                if pause > 50:
                    shown.assert_called_once_with()
                    self.rested(took + 4.5)
                self.assertEqual((shown.call_count, m.shown.interval()), (2, 50))

    def test_reading_takes_turns_with_the_window(self):
        m = self.call
        m.socket = arrived = Arrived(*(pb.UserState(session=n, name="Ben") for n in range(2, 60)))
        with patch("matty.mumble.time.monotonic", side_effect=itertools.count(100, SLICE / 8)):
            m._read()
            self.assertTrue(m.rest.isActive())
            self.assertTrue(1 < len(m.users) < 20)
            arrived.waiting = b"\0"  # Read once everything before it is done.
            m._read()
            self.assertEqual(arrived.waiting, b"\0")
            while m.rest.isActive():
                self.app.processEvents()
        self.assertEqual((list(m.users), arrived.waiting), (list(range(1, 60)), b""))

    def test_what_arrived_before_the_end_counts(self):
        m = self.call
        m._stable_since = 0
        messages = [pb.UserState(session=n, name="Ben") for n in range(2, 60)]
        sock = m.socket = Arrived(*messages, pb.UserRemove(session=1))
        with patch("matty.mumble.time.monotonic", side_effect=itertools.count(100, SLICE / 8)):
            m._read()
            m._ended(sock, m._lost, "Mumble disconnected.")
            self.assertTrue(m.connected)
            while m.rest.isActive():
                self.app.processEvents()
        self.assertEqual((m.active, m.status), (False, "Removed from Mumble."))
        m = self.start()
        sock = m.socket = Arrived(*messages)
        with patch("matty.mumble.time.monotonic", side_effect=itertools.count(100, SLICE / 8)):
            m._read()
            m._ended(sock, m._lost, "Mumble disconnected.")
            while m.rest.isActive():
                self.app.processEvents()
        self.assertTrue(m.reconnecting and not m.connected)
