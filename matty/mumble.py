"""Small direct Mumble client. Legacy-compatible Opus voice tunneled inside verified TLS."""

import hashlib
import struct
import time

from google.protobuf.message import DecodeError
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QAudioSource, QMediaDevices, QtAudio
from PySide6.QtNetwork import QAbstractSocket, QSsl, QSslError, QSslSocket

from . import Mumble_pb2 as pb
from .audio_routes import is_headset
from .config import address, fingerprint
from .offline import direct
from .opus import Opus, Voice, voices

# The first four delays in Android's VoiceProtocol. Do not retry indefinitely.
RETRY_SECONDS = (1, 2, 5, 10)
NAME = 512  # Characters in the name of a room or a person, at most.
SLICE = 0.02  # Seconds of reading at a time. The window then gets its turn.
LONG = 200  # Rooms and people in a roster that can take a while to draw.
TRANSIENT = {
    QAbstractSocket.SocketError.RemoteHostClosedError,
    QAbstractSocket.SocketError.ConnectionRefusedError,
    QAbstractSocket.SocketError.HostNotFoundError,
    QAbstractSocket.SocketError.NetworkError,
    QAbstractSocket.SocketError.SocketTimeoutError,
    QAbstractSocket.SocketError.TemporaryError,
}


def number(value):
    for n, marker, limit in (
        (1, 0, 128),
        (2, 0x8000, 16384),
        (3, 0xC00000, 2097152),
        (4, 0xE0000000, 268435456),
    ):
        if value < limit:
            return (marker | value).to_bytes(n, "big")
    return b"\xf0" + value.to_bytes(4, "big")


def parse_number(data, i):
    b = data[i]
    if b < 128:
        return b, i + 1
    for extra, mask, marker in ((1, 0xC0, 0x80), (2, 0xE0, 0xC0), (3, 0xF0, 0xE0), (4, 0xFF, 0xF0)):
        if b & mask == marker and len(data) > i + extra:
            return ((b & ~mask) << (8 * extra)) | int.from_bytes(
                data[i + 1 : i + extra + 1], "big"
            ), i + extra + 1
    raise ValueError("Invalid voice packet")


def audio_format():
    fmt = QAudioFormat()
    fmt.setSampleRate(48000)
    fmt.setChannelCount(1)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    return fmt


class Speaker:
    def __init__(self, device):
        self.codec = Voice()
        self.sink = self.output = None
        self.route(device)

    def route(self, device):
        # Keep the Opus decoder state. Only the PCM destination changes.
        self.stop()
        if not device:
            return
        fmt = audio_format()
        self.stereo = not device.isFormatSupported(fmt)
        if self.stereo:
            fmt.setChannelCount(2)
        self.sink = QAudioSink(device, fmt)
        self.sink.setBufferSize(19200 * fmt.channelCount())
        self.output = self.sink.start()

    def feed(self, packet):
        frame = self.codec.convert(packet)
        if not frame or not self.output:
            return
        if self.stereo:
            # Some HDMI outputs support only stereo. Repeat each mono sample.
            samples = memoryview(frame).cast("h")
            pair = memoryview(bytearray(2 * len(frame))).cast("h")
            pair[::2] = pair[1::2] = samples
            frame = bytes(pair)
        if self.sink.bytesFree() >= len(frame):
            self.output.write(frame)

    def stop(self):
        if self.sink:
            self.sink.reset()
            self.output = self.sink = None


class Mumble(QObject):
    changed = Signal()
    outputsChanged = Signal()
    rosterChanged = Signal()
    notice = Signal(str)
    audioReceived = Signal(int, bytes)
    credentialsNeeded = Signal(int, str, str)
    busy = Property(
        bool, lambda s: (s.active and not s.connected) or s.destination is not None, notify=changed
    )
    targetName = Property(str, lambda s: s.destination["name"] if s.destination else "", notify=changed)
    talking = Property("QVariantList", lambda s: list(s.speaking), notify=rosterChanged)
    active = Property(bool, lambda s: s.socket is not None or s._resuming, notify=changed)
    reconnecting = Property(bool, lambda s: s._resuming, notify=changed)
    connected = Property(bool, lambda s: s.session is not None, notify=changed)
    muted = Property(bool, lambda s: s.mic is None, notify=changed)
    deafened = Property(bool, lambda s: s.deaf, notify=changed)
    status = Property(str, lambda s: s.reason, notify=changed)
    label = Property(
        str,
        lambda s: s.targetName if s._resuming else s.rooms.get(s.current, {}).get("name", "Mumble"),
        notify=rosterChanged,
    )
    channels = Property("QVariantList", lambda s: s.roster(), notify=rosterChanged)
    channel = Property(int, lambda s: s.current, notify=rosterChanged)
    holdMode = Property(bool, lambda s: s.hold_mode, notify=changed)
    restricted = Property(bool, lambda s: s.held, notify=changed)
    outputOptions = Property("QVariantList", lambda s: s._options, notify=outputsChanged)
    selectedOutput = Property(str, lambda s: s._selection, notify=outputsChanged)
    outputName = Property(
        str, lambda s: s._output.description() if s._output else "", notify=outputsChanged
    )

    def __init__(self, api, bridge=None, playback=True):
        super().__init__()
        self.api = api
        self.bridge = None
        self.socket = self.mic = None
        self.playback = playback
        self.privateOutput = is_headset
        self.resolveDefault = None
        self.input_device = None
        self._devices = self._output = None
        self._selection = ""
        self._options = []
        self.speakers = {}
        self.timer = QTimer(self, interval=5000)
        self.timer.timeout.connect(self._tick)
        self._retry = QTimer(self, singleShot=True)
        self._retry.timeout.connect(self._resume)
        self._credential = bytearray()
        self.meter = QTimer(self, interval=240)
        self.meter.timeout.connect(self._decay)
        self.confirm = QTimer(self, singleShot=True, interval=1800)
        self.confirm.timeout.connect(self._check_state)
        self.arrival = QTimer(self, singleShot=True, interval=7000)
        self.arrival.timeout.connect(
            lambda: self._failed_move("Mumble did not confirm the requested channel.")
        )
        # Not 0, which would wait until the window has nothing else to do.
        self.rest = QTimer(self, singleShot=True, interval=1)
        self.rest.timeout.connect(self._read)
        self.shown = QTimer(self, singleShot=True)
        self.shown.timeout.connect(self._rested)
        self._audible_room = None
        self._listeners = set()
        self._was_deafened = False
        self.leave()
        self.bind_bridge(bridge)
        if playback:
            self.changed.connect(self._room_sounds)

    def bind_bridge(self, bridge):
        """Use the call owner's bridge for audio cues and mutual exclusion."""
        if self.bridge is bridge:
            return
        if self.bridge:
            self.bridge.changed.disconnect(self._bridge)
        self.bridge = bridge
        if bridge:
            bridge.changed.connect(self._bridge)

    def _room_sounds(self, *, sync_only=False):
        # Use the same Matty cues for both transports. Don't announce the
        # temporary room chosen by Murmur or replay events missed while deaf.
        if self.busy or not self.bridge:
            return
        room = self.current if self.connected and self.current >= 0 else None
        listeners = {
            key
            for key, user in self.users.items()
            if key != self.session and user.get("channel_id", 0) == room
        }
        if not sync_only and not self.deafened and not self._was_deafened:
            if room != self._audible_room:
                self.bridge.play_cue("join" if room is not None else "leave", self._output)
            elif room is not None and listeners != self._listeners:
                self.bridge.play_cue(
                    "other_join" if listeners - self._listeners else "other_leave", self._output
                )
        self._audible_room = room
        self._listeners = listeners
        self._was_deafened = self.deafened

    @Slot(str)
    def chooseOutput(self, key):
        if self._devices is not None and any(row["key"] == key for row in self._options):
            self._selection = key
            self.refresh_outputs(manual=True)

    def refresh_outputs(self, *, manual=False):
        if self._devices is None:
            return
        devices = {bytes(d.id()).hex(): d for d in self._devices.audioOutputs() if not d.isNull()}
        default = self._devices.defaultAudioOutput()
        if self.resolveDefault:
            default = self.resolveDefault(list(devices.values()), default)
        lost = self._selection and self._selection not in devices
        previous = self._output
        target = devices.get(self._selection, default)
        # Qt can report removal to this call before the session-wide watcher.
        # Shut down the old sinks before anything can follow a fallback route.
        silenced = False
        if (
            previous
            and self.privateOutput(previous)
            and (
                bytes(previous.id()).hex() not in devices
                or (not manual and (not target or target.isNull() or not self.privateOutput(target)))
            )
        ):
            silenced = self.protectOutput(self._selection)
        if lost:
            self._selection = ""
        options = [{"key": "", "name": default.description() if default else ""}]
        options.extend({"key": key, "name": d.description()} for key, d in devices.items())
        changed = options != self._options or manual or lost
        self._options = options
        self._output = None if not target or target.isNull() else target
        if (previous.id() if previous else None) != (target.id() if self._output else None):
            changed = True
            for speaker in self.speakers.values():
                speaker.route(self._output)
        if changed:
            self.outputsChanged.emit()
        if silenced:
            self.notice.emit("Headphones disconnected. Voice and microphone are off.")
        elif lost and not self.deaf:
            self.notice.emit("Audio output disconnected. Following the system default.")

    def _bridge(self):
        if self.active and self.bridge.active:
            self.leave()

    def _release_transport(self):
        # Detach the socket before abort(), which may emit disconnected inline.
        sock, self.socket = self.socket, None
        self.session = None
        self.timer.stop()
        self.arrival.stop()
        self._retry.stop()
        self.meter.stop()
        self.confirm.stop()
        self.rest.stop()
        self.shown.stop()
        self._unseen = False
        self._end = None
        self.sent_state = None
        self._stop_mic()
        self._quiet()
        if sock:
            sock.abort()
            sock.deleteLater()
        self.hold_mode = self.held = False
        self.rooms, self.users, self.speaking = {}, {}, {}
        self.current = -1
        self.sequence = 0
        self.buffer = bytearray()

    @Slot()
    def leave(self):
        self._release_transport()
        self._resuming = self.deaf = self.entering = False
        self._attempt = 0
        self._stable_since = None
        self._owner = self.destination = self.endpoint = None
        self.username = self.pin = self.reason = self.password = ""
        self._credential[:] = bytes(len(self._credential))
        self._credential.clear()
        self.changed.emit()
        self.rosterChanged.emit()
        if self._devices is not None:
            self._devices.audioOutputsChanged.disconnect(self.refresh_outputs)
            self._devices.deleteLater()
            self._devices = self._output = None
            voices.stop()
            self._selection = ""
            self._options = []
            self.outputsChanged.emit()

    def _error(self, msg):
        self.leave()
        self.reason = msg
        self.changed.emit()
        self.notice.emit(msg)

    @Slot(str, str, str, str)
    def join(self, server, username, password, pin, target=None):
        if self.active or self.api.offline or self.api.demo or not self.api.my_id:
            self.notice.emit("Direct Mumble needs an active app session.")
            return
        try:
            host, port = address(server.strip())
            self.pin = fingerprint(pin)
        except ValueError as exc:
            self._error(str(exc))
            return
        if not username.strip() or len(username) > 128 or not username.isprintable():
            self._error("Enter a Mumble username.")
            return
        if self.bridge and self.bridge.active:
            self.notice.emit("Leave the current voice call before joining another.")
            return
        self.endpoint = (host, port, self.pin)
        self._owner = self._account()
        if not self._owner:
            return self._error("Direct Mumble needs an active app session.")
        self.destination = target
        self.entering = target is not None
        self.reason = "Connecting to " + host + "…"
        self.username = username.strip()
        self.password = password
        self._dial()

    def _account(self):
        # The foreground REST transport can change during an active call.
        # The router keeps the account-specific bridge bound to the owner.
        api = self.bridge.api if self.bridge else self.api
        if self.api.offline or self.api.demo or api.offline or api.demo or not api.my_id:
            return None
        if self.bridge and not api.token:
            return None
        return id(api), getattr(api, "base", ""), api.my_id, getattr(api, "epoch", 0)

    def _dial(self):
        host, port, _ = self.endpoint
        self.socket = sock = direct(QSslSocket(self))
        sock.setProtocol(QSsl.SslProtocol.TlsV1_2OrLater)
        sock.setPeerVerifyMode(QSslSocket.PeerVerifyMode.VerifyPeer)
        sock.setReadBufferSize(9 * 1024 * 1024)
        sock.sslErrors.connect(lambda errors: self._tls_errors(errors) if self.socket is sock else None)
        sock.encrypted.connect(lambda: self._login() if self.socket is sock else None)
        sock.readyRead.connect(lambda: self._arrived() if self.socket is sock else None)
        sock.errorOccurred.connect(lambda error: self._socket_error(sock, error))
        sock.disconnected.connect(lambda: self._ended(sock, self._lost, "Mumble disconnected."))
        self.started = self.last = time.monotonic()
        self.timer.start()
        sock.connectToHostEncrypted(host, port)
        self.changed.emit()

    def _socket_error(self, sock, error):
        self._ended(sock, self._lost if error in TRANSIENT else self._error, sock.errorString())

    def _ended(self, sock, end, reason):
        """What arrived before the connection ended still counts, such as the removal from the server."""
        if self.socket is sock:
            if self.rest.isActive():
                self._end = self._end or (end, reason)
            else:
                end(reason)

    def network_changed(self, online, moved=False):
        if not self.active:
            return
        if self.connected and not self.entering and (moved or not online):
            self._lost("Network changed.", offline=not online)
        if self._resuming and self._retry.isActive():
            if online:
                self._retry.stop()
                self._resume()
            elif self._retry.interval() < 60000:
                self.reason = "Waiting for network · Reconnecting muted"
                self._retry.start(60000)
                self.changed.emit()

    def _lost(self, reason, *, offline=False):
        # A first join, a refused move or an unknown room must never authorize
        # a new login. Only an established call can enter the retry schedule.
        if not self._owner or self._account() != self._owner:
            return self._error(reason)
        if not self._resuming:
            if not self.connected or self.entering or self._stable_since is None:
                return self._error(reason)
            if not self.destination:
                room = self.rooms.get(self.current)
                if not room or not room.get("name"):
                    return self._error(reason)
                self.destination = dict(number=self.current, name=room["name"], parent=room.get("parent"))
            # A flapping connection must not get a fresh budget on every sync.
            if time.monotonic() - self._stable_since >= 30:
                self._attempt = 0
        if self._attempt >= len(RETRY_SECONDS):
            return self._error("Could not reconnect to Mumble. Join again when the connection is stable.")
        self._release_transport()
        self._resuming = self.entering = True
        delay = RETRY_SECONDS[self._attempt]
        self._attempt += 1
        self.reason = f"Reconnecting muted in {delay} s · {self._attempt}/{len(RETRY_SECONDS)}"
        if offline:
            self.reason = "Waiting for network · Reconnecting muted"
            delay = 60
        self._retry.start(delay * 1000)
        self.changed.emit()
        self.rosterChanged.emit()

    def _resume(self):
        if not self._resuming or self.socket is not None:
            return
        if self._account() != self._owner:
            return self._error("The voice account changed. Call ended.")
        self.reason = f"Reconnecting muted · {self._attempt}/{len(RETRY_SECONDS)}…"
        self._dial()

    def _peer(self):
        return hashlib.sha256(bytes(self.socket.peerCertificate().toDer())).hexdigest()

    def _tls_errors(self, errors):
        # A manually supplied fingerprint is an explicit trust anchor, never TOFU.
        allowed = QSslError.SslError
        if (
            self.pin
            and self._peer() == self.pin
            and all(
                e.error()
                in (
                    allowed.SelfSignedCertificate,
                    allowed.SelfSignedCertificateInChain,
                    allowed.HostNameMismatch,
                    allowed.UnableToGetLocalIssuerCertificate,
                    allowed.UnableToVerifyFirstCertificate,
                    allowed.CertificateUntrusted,
                )
                for e in errors
            )
        ):
            self.socket.ignoreSslErrors(errors)
        else:
            self._error(
                "Mumble certificate verification failed. Confirm the SHA-256 fingerprint with your administrator."
            )

    def _login(self):
        if self.pin and self._peer() != self.pin:
            self._error("Mumble certificate fingerprint does not match.")
            return
        if not self._owner or self._account() != self._owner:
            self._error("The voice account changed. Call ended.")
            return
        if not self._resuming:
            # This credential belongs only to the current call. It is never
            # placed in a server profile, wallet, template or retry timer.
            self._credential.extend(self.password.encode())
            self.password = ""
        self._send(0, pb.Version(version_v1=0x010400, release="Matty Plasma", os="Linux"))
        self._send(
            2, pb.Authenticate(username=self.username, password=self._credential.decode(), opus=True)
        )

    def _send(self, kind, data):
        if self.socket and self.socket.isEncrypted():
            payload = data if isinstance(data, bytes) else data.SerializeToString()
            self.socket.write(struct.pack(">HI", kind, len(payload)) + payload)

    def _tick(self):
        now = time.monotonic()
        if now - self.last > 20 or (not self.connected and now - self.started >= 25):
            self._lost("Mumble timed out.")
        elif self.connected:
            self._send(3, pb.Ping(timestamp=int(now * 1000000)))

    def _arrived(self):
        # Read later. The socket can report several times before the window gets its turn.
        if self.socket.isEncrypted() and not self.rest.isActive():
            self.rest.start()

    def _read(self):
        """Go on with what arrived, also when the connection has ended since."""
        sock = self.socket
        self.rest.stop()
        until = time.monotonic() + SLICE
        while sock and self.socket is sock:
            kind, size = struct.unpack_from(">HI", self.buffer) if len(self.buffer) >= 6 else (0, 0)
            if size > 8 * 1024 * 1024:
                self._error("Mumble packet exceeds size limit.")
                return
            if len(self.buffer) < 6 + size:
                # Not before this, or packets would pile up here instead of at the server.
                if more := bytes(sock.readAll()):
                    self.buffer.extend(more)
                    continue
                if self._end:
                    end, reason = self._end
                    end(reason)
                return
            if time.monotonic() >= until:
                self.rest.start()
                return
            payload = bytes(self.buffer[6 : 6 + size])
            del self.buffer[: 6 + size]
            self.last = time.monotonic()
            try:
                self._receive(kind, payload)
            except (DecodeError, ValueError, IndexError):
                if kind != 1:
                    self._error("Invalid Mumble packet.")
                    return

    def _receive(self, kind, payload):
        if kind == 1:
            if self.connected and not self.busy and not self.deaf and payload and payload[0] >> 5 == 4:
                speaker, i = parse_number(payload, 1)
                seq, i = parse_number(payload, i)
                size, i = parse_number(payload, i)
                size &= 0x1FFF
                if 0 < size <= 1275 and i + size <= len(payload) and speaker in self.users:
                    self._listen(speaker, payload[i : i + size])
            return
        types = {
            4: pb.Reject,
            5: pb.ServerSync,
            6: pb.ChannelRemove,
            7: pb.ChannelState,
            8: pb.UserRemove,
            9: pb.UserState,
            12: pb.PermissionDenied,
        }
        if kind not in types:
            return
        msg = types[kind].FromString(payload)
        if kind == 4:
            retry = (
                self.destination
                if self.entering
                and not self._resuming
                and msg.type
                in (
                    pb.Reject.WrongServerPW,
                    pb.Reject.WrongUserPW,
                    pb.Reject.UsernameInUse,
                    pb.Reject.InvalidUsername,
                )
                else None
            )
            name = self.username
            # Server-provided reasons may repeat credentials from the handshake.
            self._error(
                "Check your Mumble username and password." if retry else "Mumble refused the connection."
            )
            if retry:
                self.credentialsNeeded.emit(retry["number"], retry["name"], name)
            return
        if kind == 5:
            self.session = msg.session
            if self.playback and self._devices is None:
                # Device discovery is local and limited to the call lifetime.
                self._devices = QMediaDevices(self)
                self._devices.audioOutputsChanged.connect(self.refresh_outputs)
                self.refresh_outputs()
                voices.start()
            # Murmur 1.4 omits channel_id for root in the initial roster.
            # Only the named self record at ServerSync is a full snapshot.
            # Later UserState messages are deltas and cannot imply a move.
            me = self.users.get(self.session, {})
            if me.get("name"):
                me.setdefault("channel_id", 0)
            self.reason = ""
            if self.destination:
                if not self.matches(self.destination):
                    self._error(
                        "The channel does not match the configured Mumble server. Check the address and refresh the panel."
                    )
                    return
                # A login starts in the server's chosen room. Do not play any
                # audio there or enable capture until the selected room is confirmed.
                if me.get("channel_id") == self.destination["number"]:
                    # A redundant move can also cause Murmur to ignore the
                    # self-mute flags. Send only the initial mute state here.
                    self._state()
                else:
                    self._send_move(self.destination)
            else:
                self._state()
            self.meter.start()
        elif kind == 6:
            self.rooms.pop(msg.channel_id, None)
        elif kind == 7:
            if len(self.rooms) > 5000 or len(msg.name) > NAME:
                raise ValueError()
            self.rooms.setdefault(msg.channel_id, {}).update(
                {k.name: v for k, v in msg.ListFields() if k.name in ("name", "parent", "position")}
            )
        elif kind == 8:
            if msg.session == self.session:
                self._error("Removed from Mumble.")
                return
            self.users.pop(msg.session, None)
            if msg.session in self.speakers:
                self.speakers.pop(msg.session).stop()
        elif kind == 9:
            if len(self.users) > 20000 or len(msg.name) > NAME:
                raise ValueError()
            self.users.setdefault(msg.session, {}).update(
                {
                    k.name: v
                    for k, v in msg.ListFields()
                    if k.name
                    in ("name", "channel_id", "mute", "deaf", "suppress", "self_mute", "self_deaf")
                }
            )
        elif kind == 12:
            self._failed_move("Mumble permission denied.")
            return
        if self.connected:
            me = self.users.get(self.session, {})
            self.held = bool(me.get("mute") or me.get("suppress") or me.get("deaf"))
            channel = me.get("channel_id", 0)
            if self.held or channel != self.current:
                if self.mic:
                    self._stop_mic()
                    self._state()
                self._quiet()
            self.current = channel
            if self.destination:
                if not self.matches(self.destination):
                    self._failed_move("The requested Mumble channel changed or disappeared.")
                    return
                # An absent self record isn't confirmation of root (channel 0).
                if self.destination["number"] == me.get("channel_id"):
                    self.arrival.stop()
                    self.destination = None
                    self.entering = False
                    self.reason = ""
            if not self.destination and me.get("channel_id") == self.current:
                if self._resuming or self._stable_since is None:
                    self._stable_since = time.monotonic()
                if self._resuming:
                    self._resuming = False
                    if self.playback:
                        self._room_sounds(sync_only=True)
            self.changed.emit()
            self._show_roster()

    def _show_roster(self):
        """At once, but then not again for a moment. The changes of a burst are shown together."""
        self._unseen = self.shown.isActive()
        if not self._unseen:
            self._drawn = time.monotonic()
            self.rosterChanged.emit()
            self.shown.start(50)

    def _rested(self):
        """A long roster rests for four times as long as it kept the window busy."""
        drawn, self._drawn = self._drawn, None
        if drawn is not None and len(self.rooms) + len(self.users) > LONG:
            # Most rows are drawn after the signal, so this timer is late if they take long.
            took = time.monotonic() - drawn
            if took > 0.1:
                self.shown.start(int(took * 4000))
                return
        if self._unseen:
            self._show_roster()

    def matches(self, room):
        """Use IDs plus the visible name and parent. A hidden parent is not an error."""
        target = self.rooms.get(room["number"])
        return bool(
            target
            and target.get("name") == room["name"]
            and (room.get("parent") is None or room["parent"] == target.get("parent"))
        )

    def _failed_move(self, reason):
        if self.entering:
            self._error(reason)
            return
        self.arrival.stop()
        self.destination = None
        self.reason = reason
        self.changed.emit()
        self.notice.emit(reason)

    def _send_move(self, room):
        self._stop_mic()
        self._quiet()
        self.destination = room
        self.reason = "Joining " + room["name"] + "…"
        self.arrival.start()
        self._state(room["number"])

    def move_to(self, room):
        if not self.connected or self.busy:
            return
        if not self.matches(room):
            self.notice.emit("The channel does not match the connected Mumble server.")
            return
        if room["number"] != self.current:
            self._send_move(room)

    def roster(self):
        result = []
        members = {}
        for session, user in self.users.items():
            members.setdefault(user.get("channel_id", 0), []).append(
                {
                    "name": user.get("name", ""),
                    "me": session == self.session,
                    "muted": bool(user.get("mute") or user.get("self_mute") or user.get("suppress")),
                    "deaf": bool(user.get("deaf") or user.get("self_deaf")),
                    "speaking": session in self.speaking,
                }
            )

        def key(cid):
            return self.rooms[cid].get("position", 0), self.rooms[cid].get("name", "")

        children = {}
        for cid in sorted(self.rooms, key=key):
            children.setdefault(self.rooms[cid].get("parent", -1), []).append(cid)
        pending = [(c, 0) for c in reversed(children.get(-1, []))]
        seen = set()
        while pending:
            cid, depth = pending.pop()
            if cid in seen:
                continue
            seen.add(cid)
            result.append(
                dict(
                    number=cid,
                    depth=min(5, depth),
                    name=self.rooms[cid].get("name", ""),
                    people=members.get(cid, []),
                )
            )
            pending.extend((c, depth + 1) for c in reversed(children.get(cid, [])))
        return result

    def _listen(self, session, packet):
        self.audioReceived.emit(session, packet)
        if self.deaf or not self.connected:
            return
        if self.playback:
            if session not in self.speakers:
                if len(self.speakers) >= 16:
                    return
                self.speakers[session] = Speaker(self._output)
                if self._output and not self.speakers[session].output:
                    self.notice.emit("Could not start voice playback. Choose another audio output.")
            self.speakers[session].feed(packet)
        first = session not in self.speaking
        self.speaking[session] = time.monotonic()
        if first:
            self._show_roster()

    def _decay(self):
        old = [k for k, t in self.speaking.items() if time.monotonic() - t > 0.4]
        for k in old:
            del self.speaking[k]
            if k in self.speakers:
                self.speakers.pop(k).stop()
        if old:
            self._show_roster()

    def _quiet(self):
        for speaker in self.speakers.values():
            speaker.stop()
        self.speakers.clear()

    def _state(self, channel=None):
        # Push-to-talk gates the *capture device*. Announcing a mute/unmute on
        # every key transition would overwhelm Murmur's control-message budget.
        desired = (self.deaf or (self.muted and not self.hold_mode), self.deaf)
        if self.connected and (channel is not None or desired != self.sent_state):
            self.sent_state = desired
            state = pb.UserState(session=self.session, self_mute=desired[0], self_deaf=desired[1])
            if channel is not None:
                state.channel_id = channel
            self._send(9, state)
            self.confirm.start()
        self.changed.emit()

    def _check_state(self):
        if not self.connected or self.held:
            return
        me = self.users.get(self.session, {})
        actual = (bool(me.get("self_mute")), bool(me.get("self_deaf")))
        if self.sent_state != actual:
            # Stay muted locally even if the user's last state change was dropped.
            self._stop_mic()
            self.hold_mode = False
            self.sent_state = None
            self._state()
            self.confirm.stop()
            self.notice.emit("Mumble did not confirm the change. Microphone stopped.")

    @Slot(int)
    def move(self, channel):
        if channel in self.rooms:
            self.move_to({"name": self.rooms[channel].get("name", ""), "number": channel})

    def _stop_mic(self):
        if self.mic:
            mic, self.mic = self.mic, None
            if mic.state() != QtAudio.State.StoppedState:
                mic.stop()
            mic.deleteLater()
            self.input = None
            self.encoder = None
            self.speak(b"", True)

    def speak(self, packet, final=False):
        if (
            self.connected
            and not self.busy
            and (not (self.held or self.deaf) or final)
            and self.socket.bytesToWrite() < 32000
        ):
            self._send(
                1, b"\x80" + number(self.sequence) + number(len(packet) | (8192 if final else 0)) + packet
            )
            self.sequence = (self.sequence + 2) & 0xFFFFFFFF

    def _capture(self):
        while self.mic and not self.deaf and self.input.bytesAvailable() >= 1920:
            frame = bytes(self.input.read(1920))
            if len(frame) == 1920:
                self.speak(self.encoder.convert(frame))

    @Slot(bool)
    def setHoldMode(self, enabled):
        self._stop_mic()
        self.hold_mode = self.connected and enabled
        self._state()

    def hold(self, down):
        if self.hold_mode and self.connected:
            if down and self.muted:
                self._toggle_capture()
            elif not down and not self.muted:
                self._stop_mic()
                self._state()

    def muteMicrophone(self):
        """One-way mute, including a held or armed push-to-talk key."""
        if not self.active or (self.muted and not self.hold_mode):
            return False
        self.hold_mode = False
        self._stop_mic()
        self._state()
        return True

    def protectOutput(self, device_key=""):
        """Silence the affected call even during a join, move or reconnect."""
        if not self.active or self.deaf or device_key != self._selection:
            return False
        self.deaf = self._was_deafened = True
        self.hold_mode = False
        self._stop_mic()
        self._quiet()
        self.speaking.clear()
        if self.bridge:
            self.bridge.stop_cues()
        self._state()
        self.rosterChanged.emit()
        return True

    @Slot()
    def toggleMute(self):
        if not self.hold_mode:
            self._toggle_capture()

    def _toggle_capture(self):
        if self.mic:
            self._stop_mic()
        elif self.connected and not self.busy and not self.deaf and not self.held:
            device = self.input_device() if self.input_device else QMediaDevices.defaultAudioInput()
            if device is None or device.isNull() or not device.isFormatSupported(audio_format()):
                self.notice.emit("No microphone with 48 kHz mono capture. Check audio permissions.")
                return
            self.encoder = Opus(True)
            self.mic = QAudioSource(device, audio_format(), self)
            self.input = self.mic.start()
            if not self.input:
                self._stop_mic()
                self.notice.emit("Could not start the microphone.")
            else:
                self.input.readyRead.connect(self._capture)
        self._state()

    @Slot()
    def toggleDeafen(self):
        if not self.connected or self.busy:
            return
        self.deaf = not self.deaf
        if self.deaf:
            self._stop_mic()
            self._quiet()
            if self.bridge:
                self.bridge.stop_cues()
        self._state()
