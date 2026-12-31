"""Matty Plugin 4.3+ Mumble bridge, kept alive independently of the visible panel."""

import json
import os
import re
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Signal, Slot
from shiboken6 import isValid

from . import policy
from .decoder import helper
from .sdp import checked_offer
from .server_json import loads

ROOT = "/plugins/ceo.villa.matty/api/v1/voice/"
HERE = Path(__file__).parent
BYE_SINCE = (4, 8, 0)
# The helper prints one message in a line. An offer or a signal of 8192 characters is always shorter.
LINE = 128 * 1024
# Messages in a second, far above what any call needs. Each full KiB counts as another one.
RATE = 500
STOPPED = "The voice process stopped. Check GStreamer and your audio devices."
INVALID = "The voice process sent invalid data. Call ended."


def voice_command(tcp=False):
    """The voice helper and its environment, with the sound server as the only thing from this session."""
    command, values = helper("matty-plasma-voice", "voice_peer")
    values["USER"] = "matty"  # libpulse would otherwise look up the account.
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if runtime.startswith("/"):
        values["PULSE_SERVER"] = f"unix:{runtime}/pulse/native"
    for key in ("PULSE_SERVER", "PULSE_SOURCE", "PULSE_SINK"):
        if key in os.environ:
            values[key] = os.environ[key]
    environment = QProcessEnvironment()
    for key, value in values.items():
        environment.insert(key, value)
    return [*command, *(["--tcp"] if tcp else [])], environment


def as_map(value):
    return value if isinstance(value, dict) else {}


def takes_bye(access):
    """An older plugin allows no message from this end of the data channel."""
    version = access.get("version")
    match = re.match(
        r"([0-9]{1,9})\.([0-9]{1,9})\.([0-9]{1,9})(?![0-9.])", version if type(version) is str else ""
    )
    return bool(match) and tuple(map(int, match.groups())) >= BYE_SINCE


def objects(value):
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def channels_for(snapshot):
    """Preserve tree order, including channel 0, hidden parents and duplicate names."""
    if not snapshot.get("connected"):
        return []
    people = objects(snapshot.get("people"))
    if "channels" not in snapshot:
        return (
            [{"number": -1, "name": "In voice", "depth": 0, "people": people, "max": 0}] if people else []
        )
    result = []
    for row in objects(snapshot.get("channels")):
        n = row.get("id")
        if type(n) is not int or not 0 <= n < 2**31:
            continue
        result.append(
            {
                "number": n,
                "name": str(row.get("name", "")),
                "parent": row.get("parent"),
                "depth": min(max(row["depth"], 0), 6) if type(row.get("depth")) is int else 0,
                "people": [p for p in people if p.get("channel", 0) == n],
                "max": row.get("max", 0),
            }
        )
    return result


class Voice(QObject):
    changed = Signal()
    rosterChanged = Signal()
    refreshRequested = Signal()

    def __init__(self, api):
        super().__init__()
        self.api = api
        self.sounds = True
        self.effects = {}
        self.microphone_source = None
        self._sink_name = ""
        self._cue_device = None
        self._worker = None
        self._serial = 0
        self._session = None
        self._identity = None
        self._join_blocked = False
        self._tcp = self._takes_bye = False
        self._wait = QTimer(self, singleShot=True)
        self._wait.timeout.connect(lambda: self._retry("The voice server did not answer. Check its port."))
        self._recover = QTimer(self, singleShot=True)
        self._recover.timeout.connect(self._start)
        self._pending = QTimer(self, singleShot=True)
        self._pending.timeout.connect(self._still_held)
        self.reset()

    active = Property(bool, lambda self: self._number >= 0, notify=changed)
    connected = Property(bool, lambda self: self._connected, notify=changed)
    muted = Property(bool, lambda self: not self._recording, notify=changed)
    micPending = Property(
        bool,
        lambda self: self.muted and (self._want_mic or self._requested_state == (True, False)),
        notify=changed,
    )
    deafened = Property(bool, lambda self: self._deaf or self._remote_deaf, notify=changed)
    busy = Property(bool, lambda self: self._busy, notify=changed)
    restricted = Property(bool, lambda self: self._restricted, notify=changed)
    label = Property(str, lambda self: self._name(), notify=changed)
    status = Property(str, lambda self: self._status, notify=changed)
    reason = Property(str, lambda self: self._reason, notify=changed)
    panelAllowed = Property(bool, lambda self: self._allowed, notify=changed)
    canJoin = Property(
        bool, lambda self: self._allowed and self._online() and not self._join_blocked, notify=changed
    )
    channel = Property(int, lambda self: self._number, notify=changed)
    talking = Property("QVariantList", lambda self: self._talking, notify=changed)
    channels = Property("QVariantList", lambda self: self._channels, notify=rosterChanged)

    def set_join_blocked(self, blocked):
        """The router owns admission. This never changes an ongoing call."""
        if self._join_blocked != blocked:
            self._join_blocked = blocked
            self.changed.emit()

    def reset(self):
        if self._session is not None:
            self._send_leave()
        self._stop()
        self._sink_name, self._cue_device = "", None
        self._identity = None
        self._number = -1
        self._session = None
        self._attempt = 0
        self._deaf = self._allowed = False
        self._reason = self._status = ""
        self._channels = []
        self.rosterChanged.emit()
        self.changed.emit()

    def _online(self):
        return bool(
            self.api.base
            and self.api.token
            and self.api.my_id
            and self.api.allow_webrtc
            and not self.api.offline
            and not self.api.demo
        )

    def _account(self):
        return self.api.base, self.api.my_id, self.api.epoch

    def _name(self):
        return next(
            (row["name"] for row in self._channels if row["number"] == self._number),
            "Voice" if self._number < 0 else f"Channel {self._number}",
        )

    def _participants(self, channels):
        return {
            p.get("session")
            for row in channels
            if row["number"] == self._number
            for p in row["people"]
            if type(p.get("session")) is int and p["session"] != self._session
        }

    def set_output(self, name, device, *, reapply=False):
        """Only the local device monitor can choose the bridge's Pulse output."""
        self._cue_device = device
        if reapply or name != self._sink_name:
            self._sink_name = name
            self._write(output=name)

    def play_cue(self, name, device=None):
        if not self.sounds or self.deafened:
            return
        from PySide6.QtMultimedia import QSoundEffect

        if device is None and self.active and self._sink_name:
            device = self._cue_device
            if device is None:
                return
        if device is None:
            from PySide6.QtMultimedia import QMediaDevices

            device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            return
        if name not in self.effects:
            sound = self.effects[name] = QSoundEffect(device, self)
            sound.setVolume(0.35)
            sound.setSource(QUrl.fromLocalFile(str(HERE / "sounds" / f"voice_{name}.wav")))
        sound = self.effects[name]
        if sound.audioDevice().id() != device.id():
            sound.setAudioDevice(device)
        sound.play()

    def stop_cues(self):
        for sound in self.effects.values():
            sound.stop()

    def roster(self, access, snapshot):
        """Called only with the plugin's current access and streams documents."""
        access = as_map(access)
        talk = as_map(access.get("voice"))
        voice = as_map(as_map(snapshot).get("voice"))
        denial = policy.denial(access.get("app"))
        permitted = (
            access.get("access") in ("linked", "letIn")
            and type(access.get("contract")) is int
            and access["contract"] >= 4
            and not denial
        )
        self._tcp = talk.get("tcp") is True
        self._takes_bye = takes_bye(access)
        self._allowed = bool(voice.get("connected") and talk.get("talk") == "on" and permitted)
        if denial:
            self._reason = policy.message(denial)
        elif not voice:
            self._reason = "Voice channels are unavailable on this server."
        elif not voice.get("connected"):
            self._reason = "The voice server is disconnected."
        elif not self._allowed:
            self._reason = str(talk.get("reason") or "This account cannot join voice channels.")
        else:
            self._reason = ""
        rows = channels_for(voice)
        if rows != self._channels:
            if self.connected and voice.get("connected"):
                then, now = self._participants(self._channels), self._participants(rows)
                if then != now:
                    self.play_cue("other_join" if now - then else "other_leave")
            self._channels = rows
            self.rosterChanged.emit()
        revoked = (
            voice.get("connected")
            and isinstance(voice.get("channels"), list)
            and not any(row["number"] == self._number for row in rows)
        )
        if self.active and (
            revoked
            or not permitted
            or talk.get("talk") == "off"
            or not self._online()
            or self._identity != self._account()
        ):
            self.leave()
        self.changed.emit()

    def _stop(self, bye=False):
        self._serial += 1
        bye = bye and self._connected and self._takes_bye
        self._waiting_network = False
        for timer in (self._wait, self._recover, self._pending):
            timer.stop()
        self._busy = self._connected = self._recording = self._restricted = False
        self._source_name = ""
        self._remote_mute = self._remote_deaf = self._want_mic = False
        self._requested_state = None
        self._safety_pending = False
        self._capture_epoch = 0
        self._talking = []
        self._offered, self._spent, self._begun = False, 0, 0.0
        worker, self._worker = self._worker, None
        if worker and bye:
            self._dismiss(worker)
        elif worker:
            worker.kill()
            worker.waitForFinished(250)
            worker.deleteLater()

    def _dismiss(self, worker):
        """Let a worker say goodbye on its own connection. It is muted and nothing reads it."""
        worker.finished.connect(worker.deleteLater)
        worker.write(b'{"bye":true}\n')
        QTimer.singleShot(600, lambda: isValid(worker) and worker.kill())

    def _send_leave(self):
        if self._identity == self._account():
            self.api.request("POST", ROOT + "leave", lambda *_: None, {})

    @Slot()
    def leave(self):
        if self.connected:
            self.play_cue("leave")
        self._finish("", bye=True)

    def _finish(self, message, tell=True, bye=False):
        self._stop(bye)
        if tell and self._session is not None:
            self._send_leave()
        self._session = self._identity = None
        self._sink_name, self._cue_device = "", None
        self._number = -1
        self._deaf = False
        self._status = message
        self.changed.emit()

    def network_changed(self, online, moved=False):
        # Don't shorten a join refusal or take over a replaced session.
        if self.connected and (moved or not online):
            if self._identity != self._account():
                return self._finish("The voice account changed.", tell=False)
            self._retry(
                "Network changed." if online else "Waiting for network.", network=True, offline=not online
            )
        if not self._waiting_network or not self._recover.isActive():
            return
        if online:
            self._recover.stop()
            self._waiting_network = False
            self._start()
        elif self._recover.interval() < 60000:
            self._recover.start(60000)
            self._status = "Waiting for network. Reconnecting muted."
            self.changed.emit()

    def _retry(self, message, delay=0, *, network=False, offline=False):
        self._stop()
        if self._attempt >= 4 or delay > 120000 or not self._online():
            return self._finish(message)
        delay = max((1000, 2500, 6000, 15000)[self._attempt], delay)
        self._attempt += 1
        self._waiting_network = network
        if offline:
            delay = 60000
        self._status = f"{message} Reconnecting muted in {(delay + 999) // 1000} s…"
        self._recover.start(delay)
        self.changed.emit()

    @Slot(int)
    def join(self, number):
        if not self.canJoin or self.active or number < 0:
            return
        if number not in (row["number"] for row in self._channels):
            return
        self._identity = self._account()
        self._number = number
        self._attempt = 0
        self._start()

    def _start(self):
        if not self._online() or self._identity != self._account():
            return self._finish("Voice is unavailable.")
        self._stop()
        self._status = "Joining muted…"
        self._wait.start(25000)
        worker = self._worker = QProcess(self)
        flags = QProcess.UnixProcessFlag
        worker.setUnixProcessParameters(flags.CloseFileDescriptors | flags.DisableCoreDumps)
        command, environment = voice_command(self._tcp)
        worker.setProcessEnvironment(environment)
        worker.setWorkingDirectory("/")
        worker.setStandardErrorFile(QProcess.nullDevice())
        worker.started.connect(lambda: self._restore_output(worker))
        worker.readyReadStandardOutput.connect(lambda: self._read(worker))
        worker.errorOccurred.connect(lambda *_: self._worker_failed(worker))
        worker.finished.connect(lambda *_: self._worker_failed(worker))
        worker.start(command[0], command[1:])
        self.changed.emit()

    def _restore_output(self, worker):
        if self._worker is worker and self._sink_name:
            self._write(output=self._sink_name)

    def _worker_failed(self, worker):
        if self._worker is worker:
            self._read(worker)
        if self._worker is worker:
            self._finish(STOPPED)

    def _write(self, **packet):
        if self._worker:
            self._worker.write(json.dumps(packet).encode() + b"\n")

    def _read(self, worker):
        while self._worker is worker and worker.canReadLine():
            line = bytes(worker.readLine(LINE))
            now = time.monotonic()
            if now - self._begun >= 1:
                self._spent, self._begun = 0, now
            self._spent += 1 + len(line) // 1024
            if self._spent > RATE or not line.endswith(b"\n"):
                return self._finish(INVALID)
            try:
                event = as_map(json.loads(line))
            except (ValueError, RecursionError):
                continue
            if "offer" in event:
                self._send_offer(event["offer"])
            elif "signal" in event:
                self._signal(event["signal"])
            elif event.get("lost"):
                self._retry("Lost the voice connection.", network=True)
            elif event.get("micError"):
                self.muteMicrophone()
                self._status = "Check your microphone and its permissions, then unmute to try again."
                self.changed.emit()
            elif "error" in event:
                error = event["error"]
                self._finish(error[:512] if isinstance(error, str) else STOPPED)
        if self._worker is worker and worker.bytesAvailable() > LINE:
            self._finish(INVALID)

    def _send_offer(self, offer):
        """Each helper makes one offer. A reconnect starts another helper."""
        try:
            if self._offered:
                raise ValueError("Repeated offer")
            offer = checked_offer(offer)
        except ValueError:
            return self._finish(INVALID)
        self._offered = True
        self._post(
            "join",
            {"channel": self.channel, "muted": True, "deafened": self._deaf, "sdp": offer},
            self._answer,
        )

    def _post(self, operation, body, done):
        serial, account = self._serial, self._identity

        def result(data, error, status, headers):
            if serial != self._serial or account != self._account():
                return
            refusal = policy.message(as_map(data).get("code"))
            if error and refusal:
                # The policy can change mid-call. Stop capture before asking for
                # a fresh roster. The plugin always permits leaving our session.
                self._allowed = False
                self._reason = refusal
                self._finish(refusal)
                self.refreshRequested.emit()
                return
            if status == 503:
                self.refreshRequested.emit()
            if serial == self._serial:
                done(as_map(data), error, status)

        self.api.request("POST", ROOT + operation, result, body)

    def _answer(self, data, error, status):
        if error:
            if status in (0, 429) or status >= 500:
                wait = data.get("retryAfterMs")
                return self._retry(error, wait if type(wait) is int else 0)
            return self._finish(error, tell=False)
        if (
            type(data.get("session")) is not int
            or not isinstance(data.get("sdp"), str)
            or len(data["sdp"]) > 65536
        ):
            return self._finish("Invalid voice session.")
        self._session = data["session"]
        local = QUrl(self.api.base).host() in ("localhost", "127.0.0.1", "::1")
        self._write(answer=data["sdp"], local=local)
        self._apply_local()
        self._wait.start(16000)

    def _signal(self, text):
        try:
            event = as_map(loads(text))
        except (ValueError, TypeError):
            return
        if event.get("end"):
            # Never request leave on a replaced session. The new device owns it.
            self._session = None
            reason = str(event.get("reason") or "The server closed this voice session.")[:512]
            if event["end"] == "mumble":
                return self._retry(reason)
            return self._finish(reason, tell=False)
        state = as_map(event.get("self"))
        if self._session is None:
            return
        if state and type(state.get("channel")) is int and 0 <= state["channel"] < 2**31:
            if not self.connected:
                self._connected = True
                self._attempt = 0
                self._wait.stop()
                self._status = ""
                self.play_cue("join")
            self._restricted = bool(state.get("muted") or state.get("suppressed"))
            if self._restricted or self._number != state["channel"]:
                self._capture_epoch += 1
                self._want_mic = False
            self._number = state["channel"]
            self._remote_deaf = bool(state.get("selfDeafened"))
            self._remote_mute = bool(state.get("selfMuted"))
            if self._send_safety_state():
                return
            self._apply_local()
        elif isinstance(event.get("talking"), list):
            self._talking = [
                n for n in event["talking"] if type(n) is int and (n != self._session or self._recording)
            ]
        self.changed.emit()

    def _apply_local(self):
        recording = bool(
            self.connected
            and self._want_mic
            and not self._restricted
            and not self._remote_mute
            and not self.deafened
            and self._online()
        )
        if recording and not self._recording:
            # Resolve locally only when both the user and server allow capture.
            # A missing preference must never silently open the default input.
            try:
                source = self.microphone_source() if self.microphone_source is not None else ""
            except Exception:
                source = None
            if not isinstance(source, str) or len(source) > 512 or "\x00" in source:
                self._silence()
                self._status = (
                    "Selected microphone unavailable. Reconnect it or choose another in Settings."
                )
                return
            self._source_name = source
        self._recording = recording
        if not recording:
            self._source_name = ""
            if self._session in self._talking:
                self._talking.remove(self._session)
        if self._source_name:
            self._write(mic=True, deaf=False, source=self._source_name)
        else:
            self._write(mic=recording, deaf=self.deafened)
        if not self._pending.isActive() and (
            (self._want_mic and self._remote_mute) or (not self._deaf and self._remote_deaf)
        ):
            self._pending.start(2000)

    def _still_held(self):
        if self._want_mic and self.muted:
            self._want_mic = False
            self._status = "The voice server still has you muted. Try unmuting again."
        elif self._remote_deaf and not self._deaf:
            self._status = "The voice server still has you deafened. Try enabling audio again."
        self.changed.emit()

    def _send_safety_state(self):
        # Serialize with a previous unmute, move or join. The local worker is
        # already silent. An older response must never re-enable either path.
        if not self._safety_pending or not self.connected or self._busy:
            return False
        self._safety_pending = False
        self._state(False, self._deaf)
        return True

    def _silence(self):
        self._requested_state = None
        self._want_mic = False
        self._pending.stop()
        self._safety_pending = True
        if not self._send_safety_state():
            self._apply_local()
            self.changed.emit()

    def muteMicrophone(self):
        """A one-way command can also cancel an unmute awaiting confirmation."""
        if not self.active or (self.muted and not self.micPending):
            return False
        self._silence()
        return True

    def protectOutput(self):
        # Latch locally even when the remote side already reports deafened.
        # A server change, retry or late "Enable audio" response cannot lift it.
        if not self.active or (self._deaf and self._requested_state != (False, False)):
            return False
        self._deaf = True
        self.stop_cues()
        self._silence()
        return True

    @Slot()
    def toggleMute(self):
        if self.connected and not self._busy and not self._restricted and not self.deafened:
            self._state(not self._want_mic, False)

    @Slot()
    def toggleDeafen(self):
        if self.connected and not self._busy:
            if not self.deafened:
                self.stop_cues()
            self._state(False, not self.deafened)

    def _state(self, mic, deaf, after=None):
        if not self.connected:
            return
        self._busy = True
        self._requested_state = mic, deaf
        self._status = ""
        capture_epoch = self._capture_epoch
        self._want_mic = False
        self._deaf = deaf or self._deaf
        self._pending.stop()
        self._apply_local()  # Stop capture before waiting for a network response.
        self.changed.emit()

        def result(data, error, status):
            self._busy = False
            self._requested_state = None
            if self._send_safety_state():
                return
            if error:
                self._status = error
            else:
                self._deaf = deaf or bool(data.get("deafened"))
                self._want_mic = bool(
                    mic
                    and capture_epoch == self._capture_epoch
                    and not self._restricted
                    and data.get("muted") is False
                )
            self._apply_local()
            self.changed.emit()
            if after and not error:
                after()

        self._post("state", {"muted": not mic, "deafened": deaf}, result)

    @Slot(int)
    def move(self, number):
        if (
            not self.connected
            or self._busy
            or number < 0
            or self.channel == number
            or number not in (row["number"] for row in self._channels)
        ):
            return
        # A move must never expose a hot microphone to the destination.
        if self._want_mic:
            return self._state(False, False, lambda: self.move(number))
        self._busy = True
        self._status = "Moving…"
        self.changed.emit()

        def result(data, error, status):
            self._busy = False
            self._status = error
            if not error and data.get("channel") == number:
                self._number = number
            if self._send_safety_state():
                return
            self.changed.emit()

        self._post("move", {"channel": number}, result)
