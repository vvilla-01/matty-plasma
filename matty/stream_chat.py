"""The chat of the live stream that is playing, for everybody who watches it.

From Matty Plugin 4.17. Its messages are posts in a channel without members that
the server makes for that one stream and deletes with everything in it when the
stream is over, or every day where a stream never is (from 4.18). Only the plugin
hands them out, so nothing here asks Mattermost for them, and nothing of them is
kept: not in the encrypted cache, not in the outbox and not in the drafts.
"Chatting with a stream" in the plugin's contract/README.md has the routes, the
event and the refusals.
"""

import time
from urllib.parse import urlencode

from PySide6.QtCore import Property, QDateTime, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from shiboken6 import isValid

from .formatting import decorate, decorate_people, display, plain_row
from .free_times import clock
from .linked_accounts import reaches
from .server_json import line, loads, number
from .timeline import TimelineModel

PATH = "/stream-chat"
SINCE = (4, 17)
# Asking is also how the server knows that somebody is looking. It forgets them after 90 seconds.
HEARTBEAT = 30_000
# Characters. The server counts them alike.
MOST = 4000
# What one answer holds, what is kept here of a busy chat, and how far it may grow before it is cut.
PAGE, KEPT, FULL = 200, 400, 600
# Seconds that drawing may take before the window gets its turn again.
TURN = 0.1
# A refusal with one of these is about the message. It goes back to whoever wrote it.
REFUSED = (400, 403, 404, 409, 413, 422)
OFFLINE = "The chat can’t be read right now. Matty tries again in a moment."
UNSURE = "No delivery confirmation from the server."


def _map(value):
    return value if isinstance(value, dict) else {}


def _number(value):
    return number(value) if type(value) is int else 0


def _word(value):
    return value if isinstance(value, str) else ""


def message(value):
    """One message as the chat's rows are made of, or None if it is not one."""
    row = _map(value)
    reactions = _map(row.get("metadata")).get("reactions")
    if not _word(row.get("id")) or not _word(row.get("user_id")) or not isinstance(row.get("message"), str):
        return None
    return {
        **{key: _number(row.get(key)) for key in ("create_at", "update_at", "edit_at")},
        **{key: _word(row.get(key)) for key in ("pending_post_id", "username", "who", "message_source")},
        **{key: row[key] for key in ("id", "user_id", "message")},
        "metadata": {
            "reactions": [r for r in reactions if isinstance(r, dict)]
            if isinstance(reactions, list)
            else []
        },
    }


class StreamChat(QObject):
    changed = Signal()
    timeline = Signal()
    arrived = Signal(bool)  # A message was added. Whether it is the reader's own.
    restored = Signal(str)  # The server refused this text, and nothing else was begun.
    reopened = Signal(str)  # The server didn't take a change of this message. words() has what it was.
    closed = Signal()  # Another stream, another chat of the same one, or none.
    emptied = Signal()  # The same stream's next day: every message is gone, and everybody still here.

    def __init__(self, client):
        super().__init__(client)
        self.client = client
        self.plugin = None
        self._links = []
        self._looking = False
        self._serial = 0
        self._handle = ""
        self._posts = []
        self._model = TimelineModel(self)
        self._beat = QTimer(self, interval=HEARTBEAT)
        self._beat.timeout.connect(self._ask)
        self._forget()
        client.panelChanged.connect(self._bind)
        client.emojiChanged.connect(self._redraw)
        client.sessionEnded.connect(self._bind)
        self._bind()

    def _forget(self):
        """Nothing stays of a chat once its stream is over or another one plays."""
        self._serial += 1
        self._beat.stop()
        self._room = self._tag = self._problem = self._draft = ""
        # _gone: messages that were deleted, and whole chats of this stream's.
        self._raw, self._gone, self._pending = {}, set(), {}
        self._edits = {}  # What a message was changed to last, until the server has taken it.
        self._changing = {}  # The number of that change, while it is on its way.
        self._since = None  # What changed while an answer was under way.
        self._late = set()  # Whose rows are still to be drawn.
        self._asking = self._again = self._missed = self._read = False
        self._clears = 0  # When all of it is deleted next, where that is every day and the stream goes on.
        self._days = 0  # How many whole chats of this stream the server said are over.
        self._moderate = self._on = self._own = self._switching = False
        self._wanted = None  # What the reader decided for their own streams, once it is known.
        self._count = 0

    handle = Property(str, lambda self: self._handle, notify=changed)
    offered = Property(bool, lambda self: self._on or self._own, notify=changed)
    on = Property(bool, lambda self: self._on, notify=changed)
    own = Property(bool, lambda self: self._own, notify=changed)
    switching = Property(bool, lambda self: self._switching, notify=changed)
    loading = Property(bool, lambda self: self._on and not self._read and not self._problem, notify=changed)
    problem = Property(str, lambda self: self._problem, notify=changed)
    moderate = Property(bool, lambda self: self._moderate, notify=changed)
    daily = Property(str, lambda self: self._hour(), notify=changed)
    posts = Property("QVariantList", lambda self: self._posts, notify=timeline)
    model = Property(QObject, lambda self: self._model, constant=True)

    def _hour(self):
        """The time of day, here, at which a chat that is deleted every day goes. Nothing for any other."""
        at = QDateTime.fromMSecsSinceEpoch(self._clears).time()
        return clock(at.hour(), at.minute()) if self._clears else ""

    # Which stream it is.

    def _bind(self):
        plugin = self.client.plugin
        if plugin is not self.plugin:
            if self.plugin is not None and isValid(self.plugin):
                for signal, slot in self._links:
                    signal.disconnect(slot)
            self.plugin = plugin
            self._links = [
                (plugin.cardsChanged, self._follow),
                (plugin.changed, self._follow),
                (plugin.player.changed, self._follow),
                (plugin.streamChatted, self.heard),
            ]
            for signal, slot in self._links:
                signal.connect(slot)
        self._follow()

    def _follow(self):
        plugin = self.plugin
        player = plugin.player
        ready = plugin.enabled or plugin.demoMode
        handle = player.handle if ready and player.active else ""
        row = next((s for s in plugin.streams if s.get("handle") == handle), {}) if handle else {}
        on = row.get("chat") is True
        mine = bool(handle) and plugin.access == "linked" and row.get("userId") == self.client.myId
        if handle != self._handle:
            self._forget()
            self._handle = handle
            self.closed.emit()
            self._render()
        elif on == self._on and (mine or not self._own):
            return
        was, self._on = self._on, on
        if was and not on:
            # Out of sight at once. If it is turned on again, what was written comes back.
            self._clear()
        if mine:
            self._know()
        elif self._own:
            self._own = False
        self._look()
        self.changed.emit()

    def _clear(self):
        self._serial += 1
        self._beat.stop()
        self._room = self._tag = self._problem = ""
        self._raw, self._gone, self._since, self._late = {}, set(), None, set()
        self._asking = self._again = self._missed = self._read = False
        # The answers come too late now to be told from others'. What was written isn't lost by that.
        self._changing = {}
        for item in self._pending.values():
            item["error"] = item["error"] or UNSURE
        self._render()

    def _set_looking(self, on):
        if on != self._looking:
            self._looking = on
            self._look()

    # Whether the chat is on the screen. Nothing is asked for otherwise.
    looking = Property(bool, lambda self: self._looking, _set_looking)

    def _look(self):
        if not (self._looking and self._on):
            self._beat.stop()
        elif not self._beat.isActive():
            self._beat.start()
            # It was away for a while, and nobody told what changed.
            self._ask(whole=True)

    # Reading.

    @Slot()
    def again(self):
        """The connection to the server is back."""
        if self._beat.isActive():
            self._beat.start()
            self._ask(whole=True)

    def _ask(self, whole=False):
        if self.plugin.sample_chats:
            return QTimer.singleShot(0, self, self._sampled)
        if self._asking:
            self._again = self._again or whole
            return
        whole, self._missed = whole or self._missed, False
        serial, self._asking, self._since, self._moved = self._serial, True, {}, False
        before = self._room
        # It names the answer that is here already. To be told that it still holds says nothing of
        # older messages, so after a while away all of it is asked for.
        headers = {"If-None-Match": self._tag} if self._tag and not whole else {}

        def answered(data, error, status, meta):
            if serial != self._serial:
                return
            self._asking = False
            since, self._since = self._since, None
            if status != 304:
                posts = _map(data).get("posts")
                if error or not isinstance(posts, list):
                    # What is there stays. The next question comes by itself. After a while
                    # without an answer the server stops telling, so that one is for all of it.
                    self._missed = True
                    self._problem = "" if self._read else error or OFFLINE
                    self.changed.emit()
                    return self._once_more()
                room = _word(data.get("room"))
                if room in self._gone or self._room not in (before, room):
                    # From before that chat was over, or the one that is here began.
                    self._missed = True
                    return self._once_more()
                self._tag = "" if self._moved else meta.get("etag", "")
                self._take_all(data, [m for m in map(message, posts) if m], since, whole)
            self._read, self._problem = True, ""
            if status != 304:
                self._moderate = data.get("moderate") is True
            self.changed.emit()
            self._once_more()

        self._request("GET", self._path(), answered, headers=headers)

    def _once_more(self):
        if self._again:
            self._again = False
            self._ask(whole=True)

    def _sampled(self):
        if sample := self.plugin.sample_chats:
            self._read = True
            self._raw = {p["id"]: p for p in map(message, sample.posts(self._handle))}
            self._render()
            self.changed.emit()

    def _request(self, method, path, done, body=None, **options):
        # Access that is read anew in the meantime changes nothing for the stream that plays on.
        self.plugin._request(method, path, done, body, lasting=True, **options)

    def _path(self, **more):
        return PATH + "?" + urlencode({"handle": self._handle, **more})

    def _take_all(self, data, posts, since, whole):
        room, self._clears = _word(data.get("room")), max(0, _number(data.get("clears")))
        if room != self._room:
            # What was told meanwhile was of the chat that was here.
            # If not, the next answer has it.
            self._again = self._again or bool(self._room and since)
            since = {} if self._room else since
            self._name(room)
            self._raw = {}
        held = self._raw
        self._raw = {p["id"]: p for p in posts if p["id"] not in self._gone}
        if not whole and len(posts) >= PAGE:
            # The answer has the latest only. Whoever reads further up keeps what they have.
            oldest = min(p["create_at"] for p in posts)
            self._raw.update((key, p) for key, p in held.items() if p["create_at"] < oldest)
        for p in since.values():
            self._newer(p)
        self._cut()
        self._settle(self._raw.values())
        # Most of it was here before, and is drawn already.
        self._render({key for key, p in self._raw.items() if held.get(key) != p})

    def _name(self, room):
        """Whose messages these are. A chat without a name is the same one once it has got one."""
        was, self._room = self._room, room
        if was:
            self._gone = set()
            self._since = None if self._since is None else {}
        if was and self._clears:
            # What somebody is writing is for the same people as before.
            self.emptied.emit()
        elif was:
            # What was written for the last one is not for those who read this one. But a message
            # that is still on its way may be what began it.
            self._edits, self._changing = {}, {}
            self._pending = {key: item for key, item in self._pending.items() if not item["error"]}
            self.closed.emit()

    def _cut(self):
        """Nobody reads back further than that, and every change goes through all of it."""
        if len(self._raw) > FULL:
            latest = sorted(self._raw.values(), key=lambda row: row["create_at"])[-KEPT:]
            self._raw = {row["id"]: row for row in latest}

    def _move(self):
        """What is here is no longer the last answer.

        A message can come and go while only its coming is told of. With that answer's tag the
        server would go on saying that nothing has changed, and the message would stay.
        """
        self._tag, self._moved = "", True

    def _newer(self, p):
        """Take a message in, unless a later state of it is here or it is gone."""
        if p["id"] in self._gone or self._raw.get(p["id"], {}).get("update_at", -1) > p["update_at"]:
            return False
        self._raw[p["id"]] = p
        return True

    def _settle(self, posts):
        """Messages that arrived are not on their way any more."""
        for p in posts:
            if p["pending_post_id"] and p["user_id"] == self.client.myId:
                self._pending.pop(p["pending_post_id"], None)

    @Slot("QVariant")
    def heard(self, data):
        """Something changed in a chat that this reader is looking at."""
        data = _map(data)
        if not self._beat.isActive() or data.get("handle") != self._handle:
            return
        room, deleted = _word(data.get("room")), _word(data.get("deleted"))
        if deleted and not room:
            return self._over(deleted, data)
        if room in self._gone:
            return
        if room != self._room:
            if self._room and self._raw:
                # That chat ended and began again.
                return self._ask(whole=True)
            self._name(room)
            if self._raw or self._asking:
                # What is here or on its way may be from before it had others' messages.
                self._ask(whole=True)
        if deleted:
            return self._lose(deleted)
        try:
            p = message(loads(data.get("post", "")))
        except (TypeError, ValueError):
            return
        if p:
            self._accept(p)

    def _over(self, room, data):
        """A whole chat is gone while its stream goes on. The next may have begun by now, and that one stays."""
        if room == self._room:
            self._clears = max(0, _number(data.get("clears"))) or self._clears
            self._name("")
            self._raw = {}
            self._render(set())
            self.changed.emit()
        self._gone.add(room)
        self._days += 1
        self._ask(whole=True)

    def _accept(self, p):
        new = p["id"] not in self._raw and p["id"] not in self._gone
        awaited = p["pending_post_id"] in self._pending
        self._move()
        if (
            new
            and len(self._raw) >= PAGE
            and p["create_at"] < min(m["create_at"] for m in self._raw.values())
        ):
            return  # Older than all that is here, and only changed.
        if self._since is not None:
            self._since[p["id"]] = p
        if not self._newer(p):
            return
        self._settle([p])
        self._cut()
        self._render({p["id"]})
        if new and not awaited:
            self.arrived.emit(p["user_id"] == self.client.myId)

    def _lose(self, ident):
        self._move()
        self._gone.add(ident)
        if self._raw.pop(ident, None):
            self._render(set())

    # Drawing.

    def _people(self):
        """Who wrote, as far as Matty knows them, and otherwise by the name that the server sent."""
        known, people = self.client.users, {}
        for p in self._raw.values():
            uid = p["user_id"]
            people[uid] = known.get(uid) or {"id": uid, "username": p["username"], "nickname": p["who"]}
        people.setdefault(self.client.myId, known.get(self.client.myId) or self.client.me)
        for p in self._raw.values():
            for r in p["metadata"]["reactions"]:
                uid = _map(r).get("user_id")
                if isinstance(uid, str) and uid in known:
                    people.setdefault(uid, known[uid])
        return people

    def _redraw(self):
        if self._posts:
            self._render()

    def people(self):
        """A name, a picture or somebody's presence changed."""
        if self._posts:
            people, rows = self._people(), []
            for row in self._posts:
                row = row.copy()
                decorate_people(row, people)
                rows.append(row)
            self._show(rows)

    def _render(self, changed=None):
        """changed: whose rows to draw anew. None is all of them, as after a change of the emoji.

        The newest are drawn first, at least one at a time. Anybody who watches can write what
        takes long to draw, so the rest waits for its turn, as it was before or with its plain words.
        """
        prior = {row["id"]: row for row in self._posts}
        anew = self._raw.keys() if changed is None else changed | self._late
        people, custom = self._people(), self.client._custom
        posts = sorted(self._raw.values(), key=lambda p: p["create_at"])
        drawn, late, until = {}, set(), None
        for p in reversed(posts):
            ident, held = p["id"], prior.get(p["id"])
            same = held is not None and held["update_at"] == p["update_at"]
            if same and ident not in anew:
                drawn[ident] = held.copy()
            elif until is None or time.monotonic() < until:
                until = until or time.monotonic() + TURN
                drawn[ident] = self._drawn(p, people, custom)
            else:
                late.add(ident)
                drawn[ident] = held.copy() if same else self._drawn(p, people, None, plain=True)
        if late and not self._late:
            QTimer.singleShot(0, self, self._rest)
        self._late = late
        rows = []
        for p in posts:
            row = drawn[p["id"]]
            last = rows[-1] if rows else None
            row["grouped"] = bool(
                last
                and last["user_id"] == row["user_id"]
                and row["create_at"] - last["create_at"] < 300_000
            )
            rows.append(row)
        for p in self._pending.values() if self._on else ():
            rows.append(self._drawn(p, people, custom) | {"localOnly": True, "sendError": p["error"]})
        self._show(rows)
        # Asked for once. Their rows come right when the answer is here. That somebody wrote here
        # is no reason to keep their name on the disk.
        uids = {p["user_id"] for p in self._raw.values()}
        uids |= {r.get("user_id") for p in self._raw.values() for r in p["metadata"]["reactions"]}
        self.client._fetchUsers({uid for uid in uids if isinstance(uid, str)}, note=False)

    def _rest(self):
        if self._late:
            late, self._late = self._late, set()
            self._render(late)

    @staticmethod
    def _drawn(p, people, custom, plain=False):
        post = {key: value for key, value in p.items() if key not in ("username", "who", "error")}
        post["channel_id"] = post["root_id"] = ""
        try:
            if plain:
                row = plain_row(post, people, ())
            else:
                row = decorate(post, people, (), None, custom, link_previews=False)
        except Exception:
            # One strange message must not hide the others.
            row = plain_row(post, people, ())
        return row | {"localOnly": False, "newDivider": False, "grouped": False}

    def _show(self, rows):
        if rows != self._posts:
            self._posts = rows
            self.timeline.emit()

    # Writing.

    @Slot(str)
    def draft(self, begun):
        """What is being written or changed. Nothing else may go into the text field meanwhile."""
        self._draft = begun

    @Slot(str, str, result=bool)
    def send(self, text, edit):
        """Whether the composer can be emptied."""
        text = text.strip("\n")
        if not self._on or not text.strip():
            return False
        if self.client._contains_credential(text):
            self.client.feedback.emit("This looks like a token. Use the plugin unlock or sign-in field.")
            return False
        if len(text) > MOST:
            self.client.feedback.emit(
                f"A message here can have {MOST:,} characters. This one has {len(text):,}."
            )
            return False
        if edit:
            return self._edit(edit, text)
        self._count += 1
        now = int(time.time() * 1000) + self.client._clock_offset
        key = f"{self.client.myId}:{now}:{self._count}"
        self._pending[key] = {
            **{"id": key, "pending_post_id": key, "user_id": self.client.myId, "message": text},
            **{"create_at": now, "update_at": now, "edit_at": 0, "metadata": {"reactions": []}},
            **{"username": "", "who": "", "message_source": "", "error": ""},
        }
        self._render(set())
        self.arrived.emit(True)
        self._deliver(key)
        return True

    @Slot(str)
    def sendGif(self, url):
        from .media import giphy_asset

        if self.client.canGif and giphy_asset(url):
            self.send(f"![gif]({url})", "")

    def _deliver(self, key):
        serial, item, day = self._serial, self._pending[key], self._days
        if sample := self.plugin.sample_chats:
            return self._changed(sample.keep(self._handle, item))

        def answered(data, error, status, _):
            if serial != self._serial or self._pending.get(key) is not item:
                return
            p = message(data)
            if p and not error:
                self._pending.pop(key)
                if day == self._days:
                    return self._accept(p)
                # It may be in the chat that is over, or in the one after it.
                self._render(set())
                return self._ask(whole=True)
            why = error or UNSURE
            if status in REFUSED and not self._draft:
                self._pending.pop(key)
                self._render(set())
                self.client.feedback.emit(why)
                self.restored.emit(item["message"])
                return
            item["error"] = why
            self._render(set())

        body = {"handle": self._handle, "message": item["message"], "pending_post_id": key}
        self._request("POST", PATH, answered, body)

    @Slot(str, bool)
    def resolvePost(self, key, retry):
        item = self._pending.get(key)
        if not item or not item["error"]:
            return
        if retry:
            item["error"] = ""
            self._render(set())
            self._deliver(key)
        else:
            self._pending.pop(key)
            self._render(set())

    def _change(self, method, path, body, done, failed=None):
        serial, room, day = self._serial, self._room, self._days

        def answered(data, error, status, _):
            if serial != self._serial:
                return
            if error:
                self.client.feedback.emit(error)
                if status == 404 and _map(data).get("code") == "gone" and body:
                    self._lose(body["id"])
                if failed:
                    failed()
            else:
                # What it says of a message in a chat that is over is for nobody any more.
                done(data if day == self._days and room in ("", self._room) else None)

        self._request(method, path, answered, body)

    def _changed(self, data):
        p = message(data)
        if p:
            self._accept(p)

    def _edit(self, ident, text):
        p = self._raw.get(ident)
        if not p or p["user_id"] != self.client.myId:
            self.client.feedback.emit("That message isn’t there any more.")
            return False
        if text == self.source(ident) and ident not in self._changing:
            return True
        if sample := self.plugin.sample_chats:
            self._changed(sample.keep(self._handle, p | {"message": text, "edit_at": 1}))
            return True
        self._count += 1
        mine = self._changing[ident] = self._count
        self._edits[ident] = text

        def done(data):
            if self._changing.get(ident) == mine:
                del self._changing[ident], self._edits[ident]
            self._changed(data)

        def failed():
            if self._changing.get(ident) == mine:
                del self._changing[ident]
                self.reopened.emit(ident)

        body = {"handle": self._handle, "id": ident, "message": text}
        self._change("PUT", PATH, body, done, failed)
        return True

    @Slot(str, result=str)
    def words(self, ident):
        """What somebody who changes a message begins with. A change that the server didn't take comes back once."""
        text = self._edits.get(ident) or self.source(ident)
        if ident not in self._changing:
            self._edits.pop(ident, None)
        return text

    @Slot(str, result=str)
    def source(self, ident):
        """The words as they were written. Pictures in them can have another address where they are drawn."""
        p = self._raw.get(ident) or {}
        return p.get("message_source") or p.get("message", "")

    @Slot(str)
    def copy(self, ident):
        if text := self.source(ident):
            QGuiApplication.clipboard().setText(text)
            self.client.feedback.emit("Copied to clipboard")

    @Slot(str)
    def remove(self, ident):
        p = self._raw.get(ident)
        if not p or not (self._moderate or p["user_id"] == self.client.myId):
            return
        if sample := self.plugin.sample_chats:
            sample.drop(self._handle, ident)
            return self._lose(ident)
        serial = self._serial

        def answered(data, error, status, _):
            if serial != self._serial:
                return
            if error and _map(data).get("code") != "gone":
                self.client.feedback.emit(error)
            else:
                self._lose(ident)

        self._request("DELETE", self._path(id=ident), answered)

    # Reactions, by the names that the chat's rows and sheets call them.

    @Slot(str, str)
    def react(self, ident, name):
        p = self._raw.get(ident)
        if not p or not name:
            return
        mine = (self.client.myId, name)
        others = [r for r in p["metadata"]["reactions"] if (r.get("user_id"), r.get("emoji_name")) != mine]
        add = len(others) == len(p["metadata"]["reactions"])
        if sample := self.plugin.sample_chats:
            more = [{"user_id": mine[0], "emoji_name": name, "create_at": 1}] if add else []
            return self._changed(sample.keep(self._handle, p | {"metadata": {"reactions": others + more}}))

        def done(data):
            if add:
                self.client.noteEmoji(name)
            self._changed(data)

        body = {"handle": self._handle, "id": ident, "emoji_name": name, "on": add}
        self._change("POST", PATH + "/reaction", body, done)

    @Slot(str)
    def quickReact(self, ident):
        choice = self.client.favoriteReaction
        if choice["missing"]:
            self.client.feedback.emit(
                "Favorite server emoji unavailable. Choose a reaction in Settings → Chat."
            )
        else:
            self.react(ident, choice["name"])

    @Slot(str, str, result="QVariantList")
    def matches(self, trigger, prefix):
        """Like the client's, with whoever is writing here before everybody else."""
        found = self.client.matches(trigger, prefix) if trigger != "~" else []
        if trigger != "@":
            return found
        term, here = prefix.casefold(), {}
        for p in sorted(self._raw.values(), key=lambda p: -p["create_at"]):
            user = self.client.users.get(p["user_id"]) or {
                "id": p["user_id"],
                "username": p["username"],
                "nickname": p["who"],
            }
            name, title = user.get("username") or "", display(user)
            if (
                name
                and p["user_id"] != self.client.myId
                and any(words.startswith(term) for words in (name.casefold(), *title.casefold().split()))
            ):
                here.setdefault(name, {"name": name, "title": title, "user": user})
        rows = [*here.values(), *(row for row in found if row["name"] not in here)]
        if here:
            rows.sort(key=lambda row: row["name"].casefold() != term)
            for row in rows:
                row.pop("pick", None)
                row["title"] = line(row["title"], 128, " ") or row["name"]
            # Somebody whose name doesn't begin with the word can still be who was meant: "victor." is victor.
            rows[0]["pick"] = not self.client.isName(
                term, {p["username"] for p in self._raw.values()} | {*here}
            )
        return rows[:40]

    # The switch of whoever streams.

    def _know(self):
        """Ask whether the reader has a switch for the chat of their own streams, and where it stands."""
        # A stream that has a chat says it too, whatever number a plugin that isn't released yet has.
        if self.plugin.demoMode or not (self._on or reaches(self.plugin.version, SINCE)):
            return
        serial = self._serial

        def answered(data, error, *_):
            if serial == self._serial and not error:
                self._decided(_map(data).get("streamChat"))

        self._request("GET", "/me?key=no", answered)

    def _decided(self, word):
        on = _map(word).get("on")
        self._own, self._wanted = isinstance(on, bool), on if isinstance(on, bool) else None
        self.changed.emit()

    @Property(bool, notify=changed)
    def wanted(self):
        return self._on if self._wanted is None else self._wanted

    @Slot(bool)
    def turn(self, on):
        if not self._own or self._switching or on == self.wanted:
            return
        serial, self._switching = self._serial, True
        self.changed.emit()

        def answered(data, error, *_):
            self._switching = False
            if error:
                self.client.feedback.emit(error)
            elif serial == self._serial:
                self._decided(data)
                # The list of streams says it to everybody. This asks at once.
                self.plugin._read("streams")
            self.changed.emit()

        self._request("PUT", "/me/stream-chat", answered, {"on": on})
