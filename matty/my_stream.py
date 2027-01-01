"""What the reader decides about their own stream: its title, what is on, its chat and clips of it."""

import re

from PySide6.QtCore import Property, QObject, Signal, Slot

from .linked_accounts import KEYLESS, reaches
from .server_json import line

IDENT = re.compile(r"(?:tmdb:(?:movie|tv)|steam|igdb):[0-9]{1,12}")
KINDS = ("movie", "game")
TITLE_MOST, PLAYING_MOST = 200, 80
SECRET = "That looks like your bearer token. Everybody would see it, so it was not saved."


def _map(value):
    return value if isinstance(value, dict) else {}


def _line(value, most):
    """A line break becomes a space. The count is that of the server, in characters."""
    return " ".join(line(value, most, " ").split())


class MyStream(QObject):
    changed = Signal()
    opened = Signal()  # Everything is known, and a form can be filled in.
    saved = Signal()
    found = Signal()

    def __init__(self, plugin, secret):
        super().__init__(plugin)
        self.plugin = plugin
        self._secret = secret
        self._ticket = self._search = 0
        self._forget()

    def _forget(self):
        self._ticket += 1
        self._search += 1
        self._waiting = 0
        self._busy = self._shown = False
        self._problem = ""
        self._title = None  # Not known, or not to be changed.
        self._hidden = False
        self._on = None  # The same, for (category, title, ref).
        self._clips = {}
        self._chat = None  # The same, for whether people can chat with their streams.
        self._kinds = {}
        self._suggestions = []

    def clear(self):
        self._forget()
        self.changed.emit()
        self.found.emit()

    shown = Property(bool, lambda self: self._shown, notify=changed)
    loading = Property(bool, lambda self: self._waiting > 0, notify=changed)
    busy = Property(bool, lambda self: self._busy, notify=changed)
    problem = Property(str, lambda self: self._problem, notify=changed)
    titleKnown = Property(bool, lambda self: self._title is not None, notify=changed)
    title = Property(str, lambda self: self._title or "", notify=changed)
    hidden = Property(bool, lambda self: self._hidden, notify=changed)
    onKnown = Property(bool, lambda self: self._on is not None, notify=changed)
    category = Property(str, lambda self: self._on[0] if self._on else "", notify=changed)
    playing = Property(str, lambda self: self._on[1] if self._on else "", notify=changed)
    playingRef = Property(str, lambda self: self._on[2] if self._on else "", notify=changed)
    clips = Property("QVariantMap", lambda self: self._clips, notify=changed)
    chatKnown = Property(bool, lambda self: self._chat is not None, notify=changed)
    chat = Property(bool, lambda self: bool(self._chat), notify=changed)
    suggestions = Property("QVariantList", lambda self: self._suggestions, notify=found)

    def _keyless(self):
        return reaches(self.plugin.version, KEYLESS)

    @Slot()
    def show(self):
        self._forget()
        plugin = self.plugin
        if plugin.enabled and plugin.access == "linked" and not plugin.demoMode:
            self._shown = True
            self._waiting = 2 + self._keyless()
            self._ask("GET", "/me/profile", self._profiled)
            self._ask("GET", "/nowplaying", self._heard)
            # The document without the key. An older server would send the key too.
            if self._keyless():
                self._ask("GET", "/me?key=no", self._read)
        self.changed.emit()

    @Slot()
    def hide(self):
        self.clear()

    def _ask(self, method, path, done, body=None):
        ticket = self._ticket

        def answered(data, error, status, headers):
            if ticket != self._ticket:
                return
            done(_map(data), error)
            last = method == "GET" and self._waiting == 1
            if method == "GET" and self._waiting:
                self._waiting -= 1
            self.changed.emit()
            if last and ticket == self._ticket:
                self.opened.emit()

        self.plugin._request(method, path, answered, body)

    def _profiled(self, data, error):
        if error or data.get("available") is not True:
            self._title = None
            message = _line(data.get("message"), 300)
            self._problem = error or message or "The title of your stream cannot be read right now."
            return
        self._title = _line(data.get("motd"), TITLE_MOST)
        self._hidden = data.get("isPublic") is False

    def _heard(self, data, error):
        if error:
            self._on = None
            self._problem = self._problem or error
            return
        on = _map(data.get("nowPlaying"))
        kind, title = on.get("category"), _line(on.get("title"), PLAYING_MOST)
        ref = _map(on.get("media")).get("ref")
        ref = ref if isinstance(ref, str) and IDENT.fullmatch(ref) else ""
        self._on = (kind, title, ref) if kind in KINDS and title else ("", "", "")

    def _read(self, data, error):
        if error:
            return
        kinds = _map(data.get("media"))
        self._kinds = {"movie": kinds.get("movies") is True, "game": kinds.get("games") is True}
        said = _map(data.get("clipsStreamer"))
        on = _map(self.plugin._snapshot.get("clips")).get("enabled") is True
        if on and isinstance(said.get("allowed"), bool):
            self._clips["allowed"] = said["allowed"]
        if isinstance(said.get("downloads"), bool):
            self._clips["downloads"] = said["downloads"]
        self._chatted(_map(data.get("streamChat")), "")

    # Looking a title up.

    @Slot(str, str)
    def search(self, kind, words):
        self._search += 1
        search, words = self._search, _line(words, PLAYING_MOST)
        if self._suggestions:
            self._suggestions = []
            self.found.emit()
        if not self._shown or kind not in KINDS or not self._kinds.get(kind) or len(words) < 2:
            return
        # Nobody else is to read what does not belong in a title.
        if self._secret(words):
            return

        def answered(data, error):
            if search != self._search or error:
                return
            rows = data.get("results")
            for row in rows[:8] if isinstance(rows, list) else []:
                row = _map(row)
                ref, title = row.get("ref"), _line(row.get("title"), PLAYING_MOST)
                if title and isinstance(ref, str) and IDENT.fullmatch(ref):
                    about = " · ".join(filter(None, (_line(row.get(k), 40) for k in ("label", "year"))))
                    self._suggestions.append({"ref": ref, "title": title, "about": about})
            self.found.emit()

        self._ask("POST", "/media/search", answered, {"kind": kind, "q": words})

    # Saving.

    @Slot("QVariantMap")
    def save(self, form):
        """Send only what differs, one after the other. After a failure the rest can be sent again."""
        if not self._shown or self._busy or self._waiting:
            return
        title, playing = _line(form.get("title"), 4096), _line(form.get("playing"), 4096)
        kind = form.get("category") if form.get("category") in KINDS else ""
        ref = form.get("ref") if IDENT.fullmatch(str(form.get("ref") or "")) else ""
        steps = []
        self._problem = ""
        if self._title is not None and (title != self._title or self._hidden):
            if len(title) > TITLE_MOST:
                self._problem = f"A title can have {TITLE_MOST} characters."
            steps.append(("POST", "/me/profile", {"motd": title, "isPublic": True}, self._profiled))
        on = (kind, playing, ref) if kind else ("", "", "")
        if self._on is not None and on != self._on:
            if not kind:
                steps.append(("DELETE", "/nowplaying", None, self._heard))
            else:
                if not playing:
                    self._problem = "Say what is on, or choose Nothing."
                elif len(playing) > PLAYING_MOST:
                    self._problem = f"What is on can have {PLAYING_MOST} characters."
                body = {"category": kind, "title": playing} | ({"media": ref} if ref else {})
                steps.append(("POST", "/nowplaying", body, self._heard))
        for key, sent in (("allowed", "allow"), ("downloads", "downloads")):
            value = form.get(key)
            if key in self._clips and isinstance(value, bool) and value != self._clips[key]:
                steps.append(("PUT", "/clips/streamer", {sent: value}, self._decided))
        chat = form.get("chat")
        if self._chat is not None and isinstance(chat, bool) and chat != self._chat:
            steps.append(("PUT", "/me/stream-chat", {"on": chat}, self._chatted))
        if self._secret(title) or self._secret(playing):
            self._problem = SECRET
        if self._problem:
            self.changed.emit()
            return
        self._busy = True
        self.changed.emit()
        self._next(steps, bool(steps))

    def _decided(self, data, error):
        for key in self._clips:
            if isinstance(data.get(key), bool):
                self._clips = self._clips | {key: data[key]}

    def _chatted(self, data, error):
        if isinstance(data.get("on"), bool):
            self._chat = data["on"]

    def _next(self, steps, some):
        if not steps:
            self._busy = False
            self.saved.emit()
            if some:
                self.plugin.notice.emit("Your stream is updated.")
                self.plugin._read("streams")
            self.changed.emit()
            return
        (method, path, body, took), *rest = steps

        def answered(data, error):
            if error:
                # What was known of this part still holds.
                self._busy, self._problem = False, error
                return
            took(data, "")
            if self._problem:
                self._busy = False
            else:
                self._next(rest, some)

        self._ask(method, path, answered, body)
