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
        self._ahead = None  # How far the server's clock is ahead of this one, as far as it told.
        self._nothing_told()
        self.awaited = False  # The reader was in voice here, and can come back at any time.
        self._pressed = self._trouble = self._said = ""
        self._tick.stop()
        self._quiet.stop()

    def _nothing_told(self):
        """Who may play when. Every time is by the server's clock, as it told it.

        The first of each pair is until when, the second is when the server said so. Of two words
        on the same thing the one it said later counts, whichever got here last.
        """
        self._own = {}
        self._wait = (0, 0)
        self._busy = (0, 0)
        self._since = 0  # From when the bar of somebody's sound runs.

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
        """A sound plays in the reader's channel until then, or has ended. And until when they wait."""
        if isinstance(data.get("payload"), str):
            try:
                data = _map(loads(data["payload"]))
            except ValueError:
                return
        now = _number(data.get("now"))
        if now > 0:
            self._hear(now)
        elif self._ahead is None:
            # Up to 4.12.0 only an answer tells the server's clock. The one on its way may be from before this.
            self.read()
            return
        said = now if now > 0 else self._now()
        before, own = self._busy, self._own
        self._told_busy(_number(data.get("busyUntil")), said)
        if "cooldownUntil" in data:
            self._told_wait(_number(data["cooldownUntil"]), said)
        elif self._busy is before:
            return  # Said before what is known already, and overtaken by it.
        # Up to 4.12.0. Over, or the reader's own stopped early. What the wait is now is the server's to say.
        elif not self._ahead_of(self._busy[0]) or self._own is not own:
            self.read()
        self._changes()

    # What the server told of who may play when.

    def _hear(self, now, asked=None, within=0):
        """The server's clock said now in a word that has just come.

        What a word took to get here is not known, only that it took something. So what it says is
        the least that the server can be ahead, and the highest such word is the nearest. An answer
        gives a most as well, by when it was asked for. A word above that is stale, because one of
        the clocks was set. Told low, a sound is never ready before the server is.
        within is how much later it may have been, for a clock that is told in whole seconds.
        """
        before, least = self._ahead, now - self._clock()
        stale = before is None or asked is not None and before > now + within - asked
        self._ahead = least if stale else max(before, least)
        # What was told before the clock was known, or before it was set back, would count as later
        # than what is told now. The board brings what is still so.
        if before is None or self._ahead < before - 1000:
            self._nothing_told()

    def _answered(self, data, headers, asked):
        """What an answer says of the server's clock. Returns when what it tells was so."""
        # Up to 4.12.0 only the start of a sound told it, which is a moment before its answer.
        now = _number(data.get("now")) or _number(data.get("startedAt"))
        if now > 0:
            self._hear(now, asked)
            return now
        try:
            date = parsedate_to_datetime(headers.get("date", "")).timestamp() * 1000
        except (TypeError, ValueError, OverflowError):
            date = 0
        if date > 0:
            self._hear(date, asked, 1000)  # It has whole seconds.
        # A word with no time was so when it was asked for. What was heard since then is newer.
        return asked + (self._ahead or 0)

    def _told_busy(self, until, said):
        """A sound plays until then, or has ended."""
        if said < self._busy[1]:
            return
        # A later word on the same sound leaves its bar where it is. It does not fill up again.
        if self._busy[0] <= said:
            self._since = said
        self._busy = (until, said)
        self._cut_short()

    def _cut_short(self):
        """The server stopped the reader's own sound early, because they were muted, left or moved.

        The word that anybody's sound has ended is one on theirs when it ended in the middle of it.
        Then it is over, and their wait counts from there. A tenth of a second is only the packets'.
        """
        own, (until, said) = self._own, self._busy
        ended = until - GAP
        # Up to 4.12.0 the event does not say when it was said, and what is taken for that can be a little
        # early: by less than the shortest sound there is, whose start would read as an end otherwise.
        if not own or ended > said + 240 or not own["startedAt"] < ended <= own["endsAt"] - 100:
            return
        until = ended + own["cooldownUntil"] - own["endsAt"]
        self._own = {**own, "endsAt": ended, "cooldownUntil": until}
        if self._wait[1] <= said:
            self._wait = (until, said)

    def _told_wait(self, until, said):
        """Until when the reader waits, or 0. Sooner than after their own sound, that one was stopped early.

        Said after that wait, it is about a sound they started on another device. Then it is on no tile.
        """
        if said < self._wait[1]:
            return
        if self._own and said >= self._own["cooldownUntil"]:
            self._own = {}
        own = self._own
        if own and (early := own["cooldownUntil"] - max(until, said)) > 100:
            ends = {name: own[name] - early for name in ("endsAt", "cooldownUntil")}
            self._own = {**own, **ends}
        self._wait = (until, said)

    def _told_play(self, own, said):
        """The reader's own sound has started. What the server said since then may have got here first."""
        since = self._wait
        self._own, self._wait = own, (own["cooldownUntil"], said)
        self._cut_short()
        if since[1] > said:
            self._told_wait(*since)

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
        ticket, asked = self._reads, self._clock()

        def loaded(data, error, status, headers):
            if ticket != self._reads:
                return
            self._reading = False
            said = self._answered(_map(data), headers, asked)
            if error or not isinstance(data, dict):
                if _map(data).get("code") == "off":
                    self._board, self._sounds = {}, []
                self._trouble = error or "Unexpected response."
            else:
                self._took(data, said)
            self.changed.emit()
            self._changes()
            if self._again:
                self.read()

        self._ask("GET", "/sounds", loaded)
        self.moved.emit()

    def _ask(self, method, path, answered):
        self.plugin._request(method, path, answered)

    def _took(self, board, said):
        self._told_busy(_number(board.get("busyUntil")), said)
        self._told_wait(_number(board.get("cooldownUntil")), said)
        self._board = board = dict(board)
        self._trouble = ""
        rows = board.pop("sounds", None)
        if isinstance(rows, list):
            self._sounds = [sound for row in rows if (sound := _sound(_map(row)))]
            limits = _map(board.get("limits"))
            if not rows and limits and _number(limits.get("left")) <= 0:
                self._trouble = UNREADABLE
            elif limits:
                self.names = {sound["id"]: sound["name"] for sound in self._sounds}

    # What it is doing.

    def _clock(self):
        """This computer's own clock in milliseconds. Nobody can set it, and it goes on in standby."""
        return time.clock_gettime(time.CLOCK_BOOTTIME) * 1000

    def _now(self):
        """What the server's clock says, as far as it told."""
        return self._clock() + (self._ahead or 0)

    def _ahead_of(self, value):
        """A time that is still to come, or 0."""
        now = self._now()
        return value if now < value < now + LONGEST else 0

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

        if end := self._ahead_of(own.get("endsAt", 0)):
            length = max(1, end - own["startedAt"])
            part = min(1, max(0, 1 - (end - now) / length))
            return {"state": "playing", "id": own["id"], "part": part, "left": end - now}
        if self._pressed:
            # The word that a sound has begun gets here before the answer to the press that began it. Until
            # then the tiles stay as they are, or they would say for a moment that something else plays.
            return {"state": "ready"}
        if until := self._ahead_of(self._wait[0]):
            wait = _number(_map(board.get("limits")).get("cooldownMs")) or COOLDOWN
            if own and own["cooldownUntil"] >= until:
                wait = own["cooldownUntil"] - own["endsAt"]
            part = min(1, (until - now) / max(1, wait))
            return {"state": "waiting", "id": own.get("id", ""), "part": part, "left": until - now}
        if until := self._ahead_of(self._busy[0]):
            part = min(1, (until - now) / max(1, until - self._since))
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
            # The timer stands still in standby, and the server does not.
            self._tick.start(min(1000, math.ceil(left)))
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
        ticket, asked = self._reads, self._clock()

        def answered(data, error, status, headers):
            if ticket != self._reads:
                return
            self._pressed = ""
            data = _map(data)
            said = self._answered(data, headers, asked)
            if error:
                self._refused(data.get("code"), _number(data.get("retryAfterMs")), error)
            else:
                times = ("startedAt", "endsAt", "cooldownUntil")
                self._told_play({"id": ident, **{name: _number(data.get(name)) for name in times}}, said)
            self._changes()

        self._ask("POST", "/sounds/play?" + urlencode({"id": ident}), answered)
        self.moved.emit()

    def _refused(self, code, wait, error):
        if 0 < wait < LONGEST:
            if code == "cooldown":
                self._told_wait(self._now() + wait, self._now())
                error = f"Ready again in {_seconds(wait)}."
            elif code == "busy":
                self._told_busy(self._now() + wait, self._now())
            elif code == "too_many":
                error = f"That’s a lot of sounds this minute. Try again in {_seconds(wait)}."
        self._say(error)
        # Whatever it was, the board was wrong about it.
        self.read()
