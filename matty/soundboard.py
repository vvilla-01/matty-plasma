"""The soundboard. Matty Plugin plays its sounds into the Mumble channel that the reader is in.

The server decides what plays. This only says beforehand what it would refuse,
in the same words as Matty on Android, and reads the board again after a refusal.
"""

import math
import re
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from .emoji import EMOJI
from .server_json import line, loads
from .server_json import number as _number

IDENT = re.compile(r"[a-zA-Z0-9_-]{1,64}")
COOLDOWN = 10000  # While the server has not said how long it is.
LONGEST = 10 * 60 * 1000  # No wait on the server is longer. A wrong clock is.
GAP = 250  # The quiet after every sound, which is part of what the plugin's event tells.
WHY = {
    "blocked": "An admin has turned the soundboard off for you.",
    "not_in_voice": "Join a voice channel to see and play its sounds.",
    "muted": "You’re muted. Unmute to play sounds.",
    "deafened": "You’re deafened. Undeafen to play sounds.",
    "suppressed": "You may not speak in this channel, so you can’t play sounds in it.",
    "not_registered": "Only registered Mumble names can play sounds. Register yours on the Mumble server to use them.",
    "two_sessions": "You’re in voice twice. Leave one of them to play sounds.",
    "bot_offline": "{name} can’t reach voice just now.",
    "bot_cannot": "{name} can’t play in {channel}. An admin needs to check its Mumble permissions.",
}
UNREADABLE = "The server can’t read its sounds just now. Ask an admin to look at the soundboard."


def _map(value):
    return value if isinstance(value, dict) else {}


def _here(data, names, server, now):
    """The server's times in an answer, on this computer's clock. The server's own said server as it came.

    What the answer took to get here is left in, so a sound is never ready before the server is.
    """
    times = {name: _number(data.get(name)) for name in names}
    return {name: value - server + now if value > 0 else 0 for name, value in times.items()}


def _seconds(ms):
    count = max(1, math.ceil(ms / 1000))
    return "1 second" if count == 1 else f"{count} seconds"


def _sound(row):
    """A row for the board, or nothing. The picture of a custom emoji is loaded by its ID."""
    ident, name = row.get("id"), line(row.get("name"), 64)
    if not isinstance(ident, str) or not IDENT.fullmatch(ident) or not name:
        return None
    emoji = _map(row.get("emoji"))
    label, picture = line(emoji.get("name"), 64), emoji.get("id")
    custom = emoji.get("kind") == "custom" and isinstance(picture, str) and IDENT.fullmatch(picture)
    ms = min(max(0, _number(row.get("ms"))), LONGEST)
    return {
        "id": ident,
        "name": name,
        "image": picture if custom else "",
        "symbol": "" if custom else EMOJI.get(label, "🔊"),
        "emoji": label,
        "length": f"{ms / 1000:.1f} s",
        "owner": line(row.get("owner"), 128),
        "mine": row.get("mine") is True,
    }


class Soundboard(QObject):
    changed = Signal()  # The sounds, and whether there is a board.
    moved = Signal()  # What it is doing just now.
    told = Signal(str)  # What came of a sound while nobody has the board open.

    def __init__(self, plugin):
        super().__init__(plugin)
        self.plugin = plugin
        self._reads = 0
        # For the next change only. How far a bar has come, the window counts itself.
        self._tick = QTimer(self, singleShot=True, timerType=Qt.PreciseTimer)
        self._tick.timeout.connect(self._changes)
        self._quiet = QTimer(self, singleShot=True, interval=6000)
        self._quiet.timeout.connect(lambda: self._say(""))
        self._offered = self._available = False
        self._forget()

    def _forget(self):
        self._reads += 1
        self._open = self._reading = self._again = False
        self._board, self._sounds = {}, []
        self.names = None  # Every sound there is, once the server has listed them all.
        self._place = self._version = None
        self._own = {}
        self._heard = self._heard_at = self._wait = 0
        self._offset = None  # How far the server's clock is ahead, once an answer told it.
        self.awaited = False  # The reader was in voice here, and can come back at any time.
        self._pressed = self._trouble = self._said = ""
        self._tick.stop()
        self._quiet.stop()

    def clear(self):
        """The server or its permission is gone, and with it every answer still on its way."""
        self._forget()
        self.follow()
        self.changed.emit()
        self.moved.emit()

    available = Property(bool, lambda self: self._available, notify=changed)
    offered = Property(bool, lambda self: self._offered, notify=changed)
    loading = Property(bool, lambda self: self._reading, notify=moved)
    sounds = Property("QVariantList", lambda self: self._sounds, notify=changed)
    trouble = Property(str, lambda self: self._trouble, notify=moved)
    said = Property(str, lambda self: self._said, notify=moved)
    pressed = Property(str, lambda self: self._pressed, notify=moved)
    phase = Property("QVariantMap", lambda self: self._phase(), notify=moved)
    loaded = Property(bool, lambda self: bool(self._board), notify=changed)

    @Property(str, notify=moved)
    def note(self):
        """The line above the sounds: a wait, what is in the way, or where they are heard."""
        return self._words(self._phase())

    # Following the plugin.

    def follow(self):
        """The snapshot, the reader's access or their call changed."""
        plugin = self.plugin
        board = _map(plugin._snapshot.get("soundboard"))
        available = bool(board) and plugin.enabled and plugin.access == "linked"
        people = _map(plugin._snapshot.get("voice")).get("people")
        mine = [
            (p.get("channel"), p.get("muted"), p.get("deaf"))
            for p in (people if isinstance(people, list) else [])
            if isinstance(p, dict) and p.get("userId") == plugin.api.my_id
        ]
        # The plugin tells of a call a moment after it began here.
        here = bool(plugin.voice and plugin.voice.connected)
        offered = available and (bool(mine) or here)
        self.awaited = self.awaited or offered
        place, version = (mine, here), board.get("v")
        stale = place != self._place or version != self._version
        self._place, self._version = place, version
        if (available, offered) != (self._available, self._offered):
            self._available, self._offered = available, offered
            self.changed.emit()
        if self._open and stale and available:
            self.read()

    def heard(self, data):
        """A sound plays in the reader's channel until then, or has ended."""
        if isinstance(data.get("payload"), str):
            try:
                data = _map(loads(data["payload"]))
            except ValueError:
                return
        now, server = self._now(), _number(data.get("now"))
        exact = server > 0
        if not exact and self._offset is not None:
            server = now + self._offset
        until = _here(data, ("busyUntil",), server, now)["busyUntil"] if server > 0 else 0
        if self._board:
            self._board["busyUntil"] = 0
        playing = now < until < now + LONGEST
        self._heard, self._heard_at = (until, now) if playing else (0, 0)
        # Up to 4.12.0 the clocks may be half a second apart here, and that is no sound cut short.
        if exact and self._cut(until) or not playing:
            self.read()
        self._changes()

    def _cut(self, until):
        """Whether the server stopped the reader's own sound early, because they were muted, left or moved.

        Then it is over, and their wait counts from there. A tenth of a second is only the network's.
        """
        own, ended = self._own, until - GAP
        if not own or not own["startedAt"] < ended <= own["endsAt"] - 100:
            return False
        self._own = {**own, "endsAt": ended, "cooldownUntil": ended + own["cooldownUntil"] - own["endsAt"]}
        return True

    @Slot(bool)
    def show(self, shown):
        self._open = bool(shown) and self._available
        self._again = False
        self._quiet.stop()
        self._said = ""
        self.read()
        self._changes()

    @Slot()
    def read(self):
        if not self._open or not self._available:
            return
        if self._reading:
            self._again = True
            return
        self._reading, self._again = True, False
        ticket = self._reads

        def loaded(data, error, status, headers):
            if ticket != self._reads:
                return
            self._reading = False
            self._clock(data, headers)
            if error or not isinstance(data, dict):
                if _map(data).get("code") == "off":
                    self._board, self._sounds = {}, []
                self._trouble = error or "Unexpected response."
            else:
                self._took(data)
            self.changed.emit()
            self._changes()
            if self._again:
                self.read()

        self._ask("GET", "/sounds", loaded)
        self.moved.emit()

    def _ask(self, method, path, answered):
        self.plugin._request(method, path, answered)

    def _took(self, board):
        now = self._now()
        times = _here(board, ("cooldownUntil", "busyUntil"), now + (self._offset or 0), now)
        self._board = board = {**board, **times}
        self._wait = 0  # The board has its own word on that.
        self._trouble = ""
        rows = board.pop("sounds", None)
        if isinstance(rows, list):
            self._sounds = [sound for row in rows if (sound := _sound(_map(row)))]
            limits = _map(board.get("limits"))
            if not rows and limits and _number(limits.get("left")) <= 0:
                self._trouble = UNREADABLE
            elif limits:
                self.names = {sound["id"]: sound["name"] for sound in self._sounds}
        # One that was cut short is over sooner than its announcement said.
        if self._heard <= now:
            self._heard = 0

    # What it is doing.

    def _clock(self, data, headers):
        """Every time is told on the server's clock. This is how far that one is ahead."""
        # Up to 4.12.0 only the start of a sound told it, which is a moment before its answer.
        server = _number(_map(data).get("now")) or _number(_map(data).get("startedAt"))
        if server <= 0:
            try:
                # The header has whole seconds. Half of one is the smallest mistake.
                server = parsedate_to_datetime(headers.get("date", "")).timestamp() * 1000 + 500
            except (TypeError, ValueError, OverflowError):
                return
        self._offset = server - self._now()

    def _now(self):
        return time.time() * 1000

    def _why(self):
        board = self._board
        voice = _map(board.get("voice"))
        if not board:
            return ""
        if board.get("blocked") is True:
            return "blocked"
        if voice.get("why"):
            return voice["why"] if isinstance(voice["why"], str) else "?"
        if voice.get("in") is not True:
            return "not_in_voice"
        return "" if _map(board.get("bot")).get("ok") is True else "bot_cannot"

    def _phase(self):
        """In order: what nothing undoes, the reader's own sound, their wait, somebody else's sound.

        The part is how much of the sound has played, or how much of a wait is left, and
        left is for how long that goes on, in milliseconds.
        """
        now, own, board = self._now(), self._own, self._board
        if why := self._why():
            return {"state": "off", "why": why}

        def ahead(value):
            return value if now < _number(value) < now + LONGEST else 0

        if end := ahead(own.get("endsAt")):
            length = max(1, end - _number(own.get("startedAt")))
            part = min(1, max(0, 1 - (end - now) / length))
            return {"state": "playing", "id": own["id"], "part": part, "left": end - now}
        mine = ahead(own.get("cooldownUntil"))
        if until := max(mine, ahead(self._wait), ahead(board.get("cooldownUntil"))):
            wait = _number(_map(board.get("limits")).get("cooldownMs")) or COOLDOWN
            if mine == until:
                wait = until - _number(own.get("endsAt"))
            return {
                "state": "waiting",
                "id": own.get("id", ""),
                "part": min(1, (until - now) / max(1, wait)),
                "left": until - now,
            }
        if until := max(ahead(self._heard), ahead(board.get("busyUntil"))):
            since = self._heard_at if self._heard >= until else now
            part = min(1, (until - now) / max(1, until - since))
            return {"state": "busy", "part": part, "left": until - now}
        return {"state": "ready"}

    def _words(self, phase):
        state = phase["state"]
        channel = line(_map(self._board.get("voice")).get("channel"), 128)
        if state == "off":
            words = WHY.get(phase["why"], "Sounds can’t be played just now.")
            return words.format(name=self.plugin.name, channel=channel or "your channel")
        if state == "waiting":
            return f"Ready again in {_seconds(phase['left'])}"
        if state == "busy":
            return "Another sound is playing"
        return f"Plays in {channel}" if channel else ""

    def _changes(self):
        phase = self._phase()
        if self._open and (left := phase.get("left")):
            if phase["state"] == "waiting":  # Its words change with each second of it.
                left -= 1000 * (math.ceil(left / 1000) - 1)
            self._tick.start(math.ceil(left))
        else:
            self._tick.stop()
        self.moved.emit()

    def _say(self, words):
        self._said = words
        if words and not self._open:
            self._said = ""
            self.told.emit(words)
        elif words:
            self._quiet.start()
        self.moved.emit()

    # Playing.

    @Slot(str)
    def play(self, ident):
        """Play a sound, unless something known is in the way."""
        if not self._offered or self._pressed or not IDENT.fullmatch(ident):
            return
        phase = self._phase()
        # An unopened board does not hear of a mute. Then the server has the answer.
        if phase["state"] != "ready" and (self._open or phase["state"] != "off"):
            if phase["state"] == "playing":
                return
            self._say(self._words(phase) + ("" if phase["state"] == "off" else "."))
            return
        self._pressed, self._said = ident, ""
        ticket = self._reads

        def answered(data, error, status, headers):
            if ticket != self._reads:
                return
            self._pressed = ""
            self._clock(data, headers)
            data = _map(data)
            if error:
                self._refused(data.get("code"), _number(data.get("retryAfterMs")), error)
            else:
                now = self._now()
                times = ("startedAt", "endsAt", "cooldownUntil")
                self._own = {"id": ident, **_here(data, times, now + (self._offset or 0), now)}
            self._changes()

        self._ask("POST", "/sounds/play?" + urlencode({"id": ident}), answered)
        self.moved.emit()

    def _refused(self, code, wait, error):
        if 0 < wait < LONGEST:
            if code == "cooldown":
                self._wait = self._now() + wait
                error = f"Ready again in {_seconds(wait)}."
            elif code == "busy":
                self._heard_at = self._now()
                self._heard = self._heard_at + wait
            elif code == "too_many":
                error = f"That’s a lot of sounds this minute. Try again in {_seconds(wait)}."
        self._say(error)
        # Whatever it was, the board was wrong about it.
        self.read()
