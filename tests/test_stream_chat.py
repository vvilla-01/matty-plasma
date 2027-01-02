"""The chat of a live stream: what is asked of the server, what is kept, and the box below the picture."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QDateTime, QEvent, QLocale, QObject, QPointF, Qt, Signal
from PySide6.QtGui import QGuiApplication, QImage, QKeyEvent
from PySide6.QtMultimedia import QVideoFrame
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.client import Client
from matty.config import Config
from matty.formatting import decorate
from matty.plugin import PREFIX, Plugin
from matty.stream_chat import FULL, KEPT, MOST, PAGE, StreamChat, message

if __package__:
    from .on_screen import OnScreen
    from .test_plugin import Site, fixture
else:
    from on_screen import OnScreen
    from test_plugin import Site, fixture

CHAT = fixture("stream-chat")
HANDLE, ROOM = CHAT["handle"], CHAT["room"]
DAILY = fixture("stream-chat-daily") | {"handle": HANDLE}
OVER = fixture("event-stream-chat-over") | {"handle": HANDLE}
ASKED = f"/stream-chat?handle={HANDLE}"
ERIN, DAVE = "uid-erin", "uid-dave"


def post(ident, text="hi", who=DAVE, at=10, **more):
    return {
        **{"id": ident, "create_at": at, "update_at": at, "edit_at": 0, "user_id": who},
        **{"username": who[4:], "who": who[4:].title(), "message": text, "metadata": {}},
        **more,
    }


class Reader(QObject):
    """As much of the client as the chat needs."""

    panelChanged, emojiChanged, sessionEnded = Signal(), Signal(), Signal()
    feedback = Signal(str)

    def __init__(self, plugin, uid):
        super().__init__()
        self.plugin, self.myId = plugin, uid
        self.users = {uid: {"id": uid, "username": uid[4:], "first_name": "Reader"}}
        self._members = []
        self.me, self._custom, self._clock_offset, self.canGif = self.users[uid], {}, 0, True
        self.wanted, self.noted = set(), []
        self.kept = set()
        self.favoriteReaction = {"name": "heart", "missing": False}

    def _contains_credential(self, text):
        return "secret" in text

    def _fetchUsers(self, ids, *, note=True):
        self.wanted |= set(ids) - set(self.users)
        self.kept |= set(ids) if note else set()

    isName = Client.isName

    def noteEmoji(self, name):
        self.noted.append(name)

    def matches(self, trigger, prefix):
        return [
            {"name": name, "title": name, "pick": name != prefix}
            for name in ("dan", "dave")
            if name.startswith(prefix)
        ]


class Messages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.start(ERIN)

    def start(self, uid):
        self.api = Site()
        self.api.my_id = uid
        self.p = Plugin(self.api)
        self.addCleanup(self.p.reset)
        self.reader = Reader(self.p, uid)
        self.chat = StreamChat(self.reader)
        self.notes, self.arrivals, self.back = [], [], []
        self.reader.feedback.connect(self.notes.append)
        self.chat.arrived.connect(self.arrivals.append)
        self.chat.restored.connect(self.back.append)
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), access="linked", version="4.17.0"))
        self.snapshot = fixture("snapshot")
        self.stream = next(s for s in self.snapshot["streams"] if s["handle"] == HANDLE)
        self.stream["userId"] = DAVE
        self.api.resolve("/streams", self.snapshot, etag='"s"')
        self.api.calls.clear()

    def play(self, handle=HANDLE):
        self.p.player._open("Dave", handle=handle)

    def reading(self, answer=CHAT, etag='"1"'):
        self.play()
        self.chat.looking = True
        call = self.api.resolve(ASKED, answer, etag=etag)
        self.assertEqual(call[0], "GET")

    def tell(self, **data):
        self.p.event(PREFIX + "stream_chat", {"handle": HANDLE, "room": ROOM} | data)

    def said(self):
        return [row["message"] for row in self.chat.posts]

    def asked(self):
        return [call[:2] for call in self.api.calls]

    def list_again(self, **change):
        self.stream.update(change)
        for key in [key for key, value in change.items() if value is None]:
            del self.stream[key]
        self.p._update(json.loads(json.dumps(self.snapshot)))

    def test_it_is_read_while_it_is_looked_at_and_only_then(self):
        self.assertFalse(self.chat.offered)
        self.play()
        self.assertTrue(self.chat.offered and self.chat.loading)
        self.assertEqual(self.asked(), [])
        self.chat.looking = True
        self.assertEqual(self.asked(), [("GET", ASKED)])
        self.api.resolve(ASKED, CHAT, etag='"1"')
        self.assertFalse(self.chat.loading)
        self.assertEqual(self.said(), ["Hello, everybody :wave:", "Welcome, **Erin**!"])
        first, second = self.chat.posts
        self.assertEqual(first["author"]["first_name"], "Reader")
        self.assertEqual(second["author"]["nickname"], "Dave", "The server says who somebody is at first")
        self.assertEqual(first["reacts"][0]["ids"], [DAVE])
        self.assertIn("<", second["parts"][0]["html"])
        self.assertEqual(
            (self.reader.wanted, self.reader.kept), ({DAVE}, set()), "Nobody’s name is kept for it"
        )
        # Once a beat, and with what is here already.
        self.chat._beat.timeout.emit()
        call = self.api.resolve(ASKED, None, status=304)
        self.assertEqual(call[3]["headers"], {"If-None-Match": '"1"'})
        self.assertEqual(len(self.chat.posts), 2)
        self.chat.looking = False
        self.assertFalse(self.chat._beat.isActive())
        self.tell(post=json.dumps(post("c")))
        self.assertEqual(len(self.chat.posts), 2)
        # Nobody told what changed meanwhile.
        self.chat.looking = True
        self.assertEqual(self.asked(), [("GET", ASKED)])

    def test_changes_arrive_and_the_later_one_counts(self):
        self.reading()
        self.assertEqual(fixture("event-stream-chat")["handle"], HANDLE)
        self.p.event(PREFIX + "stream_chat", fixture("event-stream-chat"))
        self.assertEqual(len(self.chat.posts), 2)
        self.tell(post=json.dumps(post("c", "third")))
        self.assertEqual((self.said()[-1], self.arrivals), ("third", [False]))
        self.tell(post=json.dumps(post("c", "third, changed", update_at=20, edit_at=20)))
        self.tell(post=json.dumps(post("c", "third")))
        self.assertEqual((self.said()[-1], self.arrivals), ("third, changed", [False]))
        self.tell(deleted="c")
        self.tell(post=json.dumps(post("c", "late", update_at=99)))
        self.assertEqual(len(self.chat.posts), 2)
        for strange in ({}, {"post": "{"}, {"post": "[]"}, {"post": '{"id":1}'}, {"post": 7}):
            self.tell(**strange)
        self.p.event(PREFIX + "stream_chat", {"handle": "other", "room": ROOM, "deleted": "a"})
        self.p.event(PREFIX + "stream_chat", "nothing")
        self.assertEqual(len(self.chat.posts), 2)

    def test_what_changes_while_an_answer_is_under_way_is_not_lost(self):
        self.reading()
        self.chat.again()
        self.chat.again()
        gone = CHAT["posts"][0]["id"]
        self.tell(post=json.dumps(post("c", "just now")))
        self.tell(deleted=gone)
        self.api.resolve(ASKED, CHAT, etag='"2"')
        self.assertEqual(self.said(), ["Welcome, **Erin**!", "just now"])
        self.assertEqual(self.asked(), [("GET", ASKED)], "The second wish to ask is not forgotten")

    def test_a_message_whose_deletion_nobody_told_of_does_not_stay(self):
        def beat():
            self.chat._beat.timeout.emit()
            return self.api.calls[-1][3]["headers"]

        self.reading()
        self.tell(post=json.dumps(post("c", "came and went")))
        self.assertEqual(beat(), {}, "What is here is no longer that answer")
        self.tell(post=json.dumps(post("d", "while it is under way")))
        self.api.resolve(ASKED, CHAT, etag='"1"')
        self.assertEqual(self.said()[2:], ["while it is under way"])
        self.assertEqual(beat(), {})
        self.api.resolve(ASKED, CHAT, etag='"1"')
        self.assertEqual(len(self.chat.posts), 2)
        self.assertEqual(beat(), {"If-None-Match": '"1"'})
        self.api.resolve(ASKED, None, status=304)
        # After a while away it stands for older messages too.
        for away in (self.chat.again, lambda: [setattr(self.chat, "looking", on) for on in (False, True)]):
            away()
            self.assertEqual(self.api.calls[-1][3]["headers"], {})
            self.api.resolve(ASKED, CHAT, etag='"1"')

    def test_a_read_that_failed_is_made_up_for(self):
        """The server stops telling somebody who has not asked for a while, whatever the reason."""
        held = [post(f"p{i}", at=i + 1) for i in range(PAGE + 1)]
        latest = CHAT | {"posts": held[1:]}
        for failing in (self.chat.again, self.chat._beat.timeout.emit):
            self.reading(latest)
            self.chat._raw["p0"] = message(held[0])
            failing()
            self.api.resolve(ASKED, None, "Bad gateway", 502)
            self.assertIn("p0", self.chat._raw)
            self.chat._beat.timeout.emit()
            self.assertEqual(self.api.calls[-1][3]["headers"], {})
            self.api.resolve(ASKED, latest, etag='"2"')
            self.assertNotIn("p0", self.chat._raw, "Deleted without a word")
            self.chat._beat.timeout.emit()
            self.assertEqual(self.api.calls[-1][3]["headers"], {"If-None-Match": '"2"'})
            self.api.resolve(ASKED, None, status=304)
            self.p.player.stop()

    def test_what_changed_without_a_new_time_is_drawn(self):
        self.reading(CHAT | {"posts": [post("a", "**a**", at=5)]})
        heart = {"reactions": [{"user_id": "uid-finn", "emoji_name": "heart", "create_at": 6}]}
        self.chat._beat.timeout.emit()
        self.api.resolve(ASKED, CHAT | {"posts": [post("a", "**a**", at=5, metadata=heart)]}, etag='"2"')
        self.assertEqual([r["name"] for r in self.chat.posts[0]["reacts"]], ["heart"])
        self.assertIn("uid-finn", self.reader.wanted, "Whoever only reacts has a name too")

    def test_without_events_it_is_cut_too(self):
        self.reading(CHAT | {"posts": []})
        for turn in range(5):
            posts = [post(f"p{turn}-{i}", at=turn * PAGE + i + 1) for i in range(PAGE)]
            self.chat._beat.timeout.emit()
            self.api.resolve(ASKED, CHAT | {"posts": posts}, etag=f'"{turn}"')
        self.assertLessEqual(len(self.chat._raw), FULL)
        self.assertEqual(self.chat.posts[-1]["id"], f"p4-{PAGE - 1}")
        # One from long before that somebody reacts to is no new message.
        self.tell(post=json.dumps(post("p0-0", at=1, update_at=9999)))
        self.assertNotIn("p0-0", self.chat._raw)
        self.assertEqual(self.arrivals, [])

    def test_a_message_on_its_way_when_the_chat_goes_off_can_be_discarded(self):
        self.reading()
        self.chat.send("hello", "")
        self.list_again(chat=False)
        self.assertEqual(self.said(), [], "Out of sight at once")
        self.list_again(chat=True)
        self.api.resolve(ASKED, CHAT, etag='"2"')
        mine = self.chat.posts[-1]
        self.assertEqual((mine["message"], mine["localOnly"]), ("hello", True))
        self.assertTrue(mine["sendError"])
        self.chat.resolvePost(mine["id"], False)
        self.assertNotIn("hello", self.said())

    def test_what_takes_long_to_draw_waits_for_its_turn(self):
        drawn = []

        def drawing(row, *args, **more):
            drawn.append(row["id"])
            return decorate(row, *args, **more)

        def page(*more):
            posts = [post(f"p{i}", f"**{i}**", at=i + 1) for i in range(5)]
            return {"handle": HANDLE, "room": ROOM, "moderate": False, "posts": [*posts, *more]}

        def bold():
            return [
                "<b" in str(row["parts"]) or "font-weight" in str(row["parts"]) for row in self.chat.posts
            ]

        self.enterContext(patch("matty.stream_chat.decorate", drawing))
        with patch("matty.stream_chat.TURN", 0):
            self.reading(page())
            self.assertEqual(self.said(), [f"**{i}**" for i in range(5)], "All of them can be read at once")
            self.assertEqual(bold(), [False] * 4 + [True], "The newest is drawn first")
            self.assertEqual(drawn, ["p4"])
            self.tell(post=json.dumps(post("c", "**new**", at=50)))
            self.assertEqual(bold(), [False] * 4 + [True] * 2)
            self.app.processEvents()
            deadline = time.monotonic() + 3
            while not all(bold()) and time.monotonic() < deadline:
                self.app.processEvents()
            self.assertEqual(bold(), [True] * 6)
            self.assertEqual(sorted(drawn), ["c", "p0", "p1", "p2", "p3", "p4"], "Each of them once")
        # Another answer draws only what is new in it.
        drawn.clear()
        self.chat._beat.timeout.emit()
        self.api.resolve(ASKED, page(post("c", "**new**", at=50), post("d", at=60)))
        self.assertEqual(drawn, ["d"])
        drawn.clear()
        self.reader.emojiChanged.emit()
        self.assertEqual(len(drawn), 7)

    def test_a_chat_that_ended_and_began_again_is_read_anew(self):
        self.reading()
        self.p.event(
            PREFIX + "stream_chat", {"handle": HANDLE, "room": "new", "post": json.dumps(post("n"))}
        )
        self.assertEqual(self.asked(), [("GET", ASKED)])
        self.api.resolve(
            ASKED, {"handle": HANDLE, "room": "new", "moderate": False, "posts": [post("n", "new")]}
        )
        self.assertEqual(self.said(), ["new"])
        # The first message of a chat that had none is its beginning.
        self.p.player.stop()
        self.reading({"handle": HANDLE, "room": "", "moderate": False, "posts": []})
        self.tell(post=json.dumps(post("c", "first")))
        self.assertEqual((self.said(), self.asked()), (["first"], []))

    def test_what_was_written_for_the_last_chat_stays_out_of_the_next(self):
        closed = []
        self.chat.closed.connect(lambda: closed.append(True))
        self.reading()
        mine = CHAT["posts"][0]["id"]
        self.chat.send("refused", "")
        self.chat.draft("more")
        self.api.resolve("/stream-chat", None, "Connection lost", 0)
        self.chat.send("refused too", mine)
        self.api.resolve("/stream-chat", None, "Connection lost", 0)
        self.chat.send("the first of the new one", "")
        closed.clear()
        # The same stream is on again after a while, and the player never heard that it was gone.
        self.chat.again()
        new = {"handle": HANDLE, "room": "new", "moderate": False, "posts": [post(mine, "new")]}
        self.api.resolve(ASKED, new)
        self.assertEqual((self.said(), closed), (["new", "the first of the new one"], [True]))
        self.assertEqual(self.chat.words(mine), "new")
        # And once more, as somebody writes.
        self.api.resolve("/stream-chat", None, "Connection lost", 0)
        self.chat._raw = {}
        self.tell(room="third", post=json.dumps(post("t", "hello")))
        self.assertEqual((self.said(), closed), (["hello"], [True] * 2))

    def test_a_chat_that_is_deleted_every_day_takes_nothing_of_what_was_being_written(self):
        closed, emptied = [], []
        self.chat.closed.connect(lambda: closed.append(True))
        self.chat.emptied.connect(lambda: emptied.append(True))
        mine = DAILY["posts"][0]["id"]
        self.reading(DAILY)
        at = QDateTime.fromMSecsSinceEpoch(DAILY["clears"]).time()
        self.assertEqual(self.chat.daily, QLocale().toString(at, QLocale.ShortFormat))
        self.chat.send("refused", "")
        self.chat.draft("more")
        self.api.resolve("/stream-chat", None, "Connection lost", 0)
        self.chat.send("better words", mine)
        closed.clear()
        self.p.event(PREFIX + "stream_chat", OVER)
        next_day = DAILY["clears"] + 86_400_000
        self.api.resolve(ASKED, DAILY | {"room": "", "clears": next_day, "posts": []})
        self.assertEqual((self.said(), closed, emptied), (["refused"], [], [True]))
        # The message that was being changed went with the others. Its new words come back.
        self.chat.draft("")
        back = []
        self.chat.reopened.connect(back.append)
        self.api.resolve("/stream-chat", {"code": "gone"}, "That message is gone.", 404)
        self.assertEqual((back, self.chat.words(mine)), ([mine], "better words"))
        # The first message of the day begins the next chat, and the refused one can go there.
        self.chat.resolvePost(self.chat.posts[0]["id"], True)
        self.api.resolve("/stream-chat", post("n", "refused", ERIN))
        self.assertEqual((self.said(), closed, emptied), (["refused"], [], [True]))

    def over(self, **data):
        self.p.event(PREFIX + "stream_chat", OVER | data)

    def test_a_chat_whose_day_is_over_stays_away(self):
        mine = DAILY["posts"][0]["id"]
        empty = DAILY | {"room": "", "clears": OVER["clears"], "posts": []}
        # The last message was told of while the answer was under way that has nothing any more.
        self.reading(DAILY)
        self.chat._ask()
        self.tell(post=json.dumps(post("late", "last of the day", at=DAILY["posts"][0]["create_at"] + 1)))
        self.assertEqual(self.said()[-1:], ["last of the day"])
        self.api.resolve(ASKED, empty)
        self.assertEqual(self.said(), [])
        self.over()
        self.api.resolve(ASKED, empty)

        # A reaction, a message, a read and an event from before, and all of them come after it.
        self.start(ERIN)
        self.reading(DAILY)
        self.chat.react(mine, "tada")
        self.chat.send("across", "")
        self.chat._ask()
        self.over()
        self.assertEqual((self.said(), self.chat._room), (["across"], ""))
        self.assertNotEqual(self.chat.daily, "")
        self.tell(post=json.dumps(DAILY["posts"][0]))
        self.api.resolve("/stream-chat/reaction", DAILY["posts"][0] | {"update_at": 2**50})
        self.assertEqual(self.said(), ["across"])
        key = self.chat.posts[0]["id"]
        sent = post("m", "across", ERIN, pending_post_id=key)
        self.api.resolve("/stream-chat", sent, status=201)
        self.assertEqual(self.said(), [])
        self.api.resolve(ASKED, DAILY, etag='"2"')
        self.assertEqual(self.said(), [])
        today = empty | {"room": "today", "posts": [sent]}
        self.api.resolve(ASKED, today, etag='"3"')
        self.assertEqual((self.said(), self.asked()), (["across"], []))

        # The word that it is over can come when somebody has begun the next one.
        self.over()
        self.assertEqual(self.said(), ["across"])
        self.api.resolve(ASKED, today, etag='"3"')
        self.assertEqual(self.said(), ["across"])

    def test_the_first_message_of_the_day_is_there_for_whoever_wrote_it(self):
        # Between the hour and the server's next look nobody has been told that the day is over, and
        # once somebody has begun the next chat nobody is. What I write then begins it.
        today = {"handle": HANDLE, "room": "today", "moderate": False, "clears": OVER["clears"]}
        for first in ("answer", "event"):
            for there in (DAILY, DAILY | {"room": "", "posts": []}):
                self.start(ERIN)
                self.reading(there)
                self.chat.send("good morning", "")
                mine = post("m", "good morning", ERIN, pending_post_id=self.chat.posts[-1]["id"])
                tell = lambda: self.tell(room="today", post=json.dumps(mine))
                if first == "event":
                    tell()
                self.api.resolve("/stream-chat", mine, status=201)
                if first == "answer":
                    tell()
                for _ in range(3):
                    if any(call[1] == ASKED for call in self.api.calls):
                        self.api.resolve(ASKED, today | {"posts": [mine]})
                self.assertEqual(self.said(), ["good morning"], (first, there["room"]))
                # And it is a message like any other from then on.
                self.tell(room="today", post=json.dumps(mine | {"message": "changed", "update_at": 11}))
                self.assertEqual(self.said(), ["changed"])
                self.chat.react("m", "tada")
                reacted = mine | {"message": "reacted", "update_at": 12}
                self.api.resolve("/stream-chat/reaction", reacted)
                self.assertEqual(self.said(), ["reacted"])

    def test_what_is_over_goes_also_where_nothing_can_be_read(self):
        self.reading(DAILY)
        self.over()
        self.assertEqual(self.said(), [])
        self.api.resolve(ASKED, None, "Connection lost", 0)
        self.assertEqual((self.said(), self.chat.problem, self.chat.loading), ([], "", False))
        # Nor does the first answer of all bring it, when it was under way for so long.
        self.p.player.stop()
        self.play()
        self.over()
        self.api.resolve(ASKED, DAILY)
        self.assertEqual((self.said(), self.chat.loading), ([], True))
        self.api.resolve(ASKED, DAILY | {"room": "", "posts": []})
        self.assertEqual((self.said(), self.chat.loading), ([], False))

    def test_the_first_message_of_the_day_is_there_though_little_is_answered(self):
        today = DAILY | {"room": "today", "posts": []}
        self.reading(DAILY)
        self.chat.send("good morning", "")
        key = self.chat.posts[-1]["id"]
        mine = post("m", "good morning", ERIN)
        self.over()
        self.tell(room="today", post=json.dumps(mine | {"pending_post_id": key}))
        self.assertEqual([(p["message"], p["localOnly"]) for p in self.chat.posts], [("good morning", False)])
        # A read from before it began, and then one that fails.
        self.api.resolve(ASKED, today | {"room": ""})
        self.assertEqual(self.said(), ["good morning"])
        self.api.resolve("/stream-chat", None, "Connection lost", 0)
        self.api.resolve(ASKED, None, "Connection lost", 0)
        self.assertEqual([(p["message"], p["localOnly"]) for p in self.chat.posts], [("good morning", False)])
        self.chat._beat.timeout.emit()
        self.api.resolve(ASKED, today | {"posts": [mine]})
        self.assertEqual((self.said(), self.asked()), (["good morning"], []))

    def test_what_began_a_chat_that_is_over_stays_away_too(self):
        empty = DAILY | {"room": "", "posts": []}
        self.reading(empty)
        self.chat.send("good night", "")
        late = post("m", "good night", ERIN, pending_post_id=self.chat.posts[-1]["id"])
        self.api.resolve("/stream-chat", late, status=201)
        # Nobody said yet what that chat is called.
        self.chat.react("m", "tada")
        self.tell(room="brief", post=json.dumps(late))
        self.over(deleted="brief")
        self.assertEqual(self.said(), [])
        self.api.resolve("/stream-chat/reaction", late | {"update_at": 2**50})
        self.assertEqual(self.said(), [])
        while self.asked():
            self.api.resolve(ASKED, empty)
        self.assertEqual(self.said(), [])

    def test_what_was_said_while_another_chat_was_read_is_asked_for(self):
        self.reading()
        new = {"handle": HANDLE, "room": "new", "moderate": False}
        first = post("q", "first", at=20)
        self.tell(room="new", post=json.dumps(first))
        self.chat.send("mine", "")
        mine = post("m", "mine", ERIN, at=21, pending_post_id=self.chat.posts[-1]["id"])
        self.api.resolve("/stream-chat", mine, status=201)
        self.api.resolve(ASKED, new | {"posts": [first]})
        self.api.resolve(ASKED, new | {"posts": [first, mine]})
        self.assertEqual((self.said(), self.asked()), (["first", "mine"], []))

    def test_it_can_be_switched_on_while_somebody_writes(self):
        closed = []
        self.reading(DAILY | {"clears": 0})
        self.chat.closed.connect(lambda: closed.append(True))
        self.chat.send("refused", "")
        self.chat.draft("more")
        self.api.resolve("/stream-chat", None, "Connection lost", 0)
        self.assertEqual(self.chat.daily, "")
        self.over()
        self.assertNotEqual(self.chat.daily, "")
        self.api.resolve(ASKED, DAILY | {"room": "", "clears": OVER["clears"], "posts": []})
        self.assertEqual((self.said(), closed), (["refused"], []))

    def test_only_a_chat_that_is_deleted_every_day_says_when(self):
        self.reading()
        self.assertEqual(self.chat.daily, "")
        for strange in (-1, 0, "3", None, True, 1.5, 2**80):
            self.chat.again()
            self.api.resolve(ASKED, DAILY | {"clears": strange})
            self.assertEqual(self.chat.daily, "", strange)
        self.chat.again()
        self.api.resolve(ASKED, DAILY)
        self.assertNotEqual(self.chat.daily, "")
        self.p.player.stop()
        self.assertEqual(self.chat.daily, "")

    def test_nothing_of_it_stays_when_the_stream_ends(self):
        self.reading()
        self.chat.draft("half a sentence")
        self.chat.send("on its way", "")
        self.snapshot["streams"].remove(self.stream)
        self.p._update(self.snapshot)
        self.assertFalse(self.p.player.active or self.chat.offered or self.chat._beat.isActive())
        self.assertEqual(
            (self.chat.posts, self.chat._raw, self.chat._pending, self.chat._draft), ([], {}, {}, "")
        )
        self.assertEqual(self.chat.model.rowCount(), 0)
        # An answer that was under way belongs to nothing any more.
        self.api.resolve("/stream-chat", post("c", "on its way", ERIN))
        self.assertEqual((self.chat.posts, self.notes, self.back), ([], [], []))

    def test_it_goes_out_of_sight_when_its_streamer_turns_it_off_and_comes_back(self):
        self.reading()
        self.list_again(chat=None)
        self.assertFalse(self.chat.offered or self.chat._beat.isActive())
        self.assertEqual(self.chat.posts, [])
        self.list_again(chat=True)
        self.api.resolve(ASKED, CHAT, etag='"1"')
        self.assertEqual(len(self.chat.posts), 2)

    def test_a_message_shows_at_once_and_is_there_once(self):
        self.reading()
        self.assertTrue(self.chat.send("Good evening", ""))
        row = self.chat.posts[-1]
        self.assertTrue(row["localOnly"] and not row["sendError"])
        self.assertEqual(self.arrivals, [True])
        method, path, body = self.api.calls[-1][:3]
        self.assertEqual(
            (method, path, body["handle"], body["message"]),
            ("POST", "/stream-chat", HANDLE, "Good evening"),
        )
        self.assertLessEqual(len(body["pending_post_id"]), 64)
        # The event is often faster than the answer.
        sent = post("mine", "Good evening", ERIN, pending_post_id=body["pending_post_id"])
        self.tell(post=json.dumps(sent))
        self.assertEqual([r["localOnly"] for r in self.chat.posts], [False] * 3)
        self.api.resolve("/stream-chat", sent, status=201)
        self.assertEqual((len(self.chat.posts), self.arrivals), (3, [True]))

    def test_a_refused_message_goes_back_to_whoever_wrote_it(self):
        self.reading()
        self.chat.send("Good evening", "")
        refusal = fixture("refusal-not-watching")
        self.api.resolve("/stream-chat", refusal, refusal["error"], 403)
        self.assertEqual((self.back, self.notes), (["Good evening"], [refusal["error"]]))
        self.assertEqual(len(self.chat.posts), 2)
        # Something else was begun, so it stays where it is, to send again or not.
        self.chat.send("Once more", "")
        self.chat.draft("another")
        self.api.resolve("/stream-chat", refusal, refusal["error"], 403)
        self.assertEqual(self.chat.posts[-1]["sendError"], refusal["error"])
        key = self.chat.posts[-1]["id"]
        self.chat.resolvePost(key, True)
        self.assertEqual(self.chat.posts[-1]["sendError"], "")
        self.api.resolve("/stream-chat", None, "No connection", 0)
        self.chat.resolvePost(key, False)
        self.assertEqual((len(self.chat.posts), self.back), (2, ["Good evening"]))

    def test_what_must_not_be_sent_is_not(self):
        self.reading()
        for text in ("", "  \n ", "my secret", "x" * (MOST + 1)):
            self.assertFalse(self.chat.send(text, ""))
        self.assertEqual((self.asked(), len(self.notes)), ([], 2))
        self.assertTrue(self.chat.send("😀" * MOST, ""))
        self.chat.sendGif("https://example.com/a.gif")
        self.assertEqual(len(self.api.calls), 1)

    def test_changing_deleting_and_reacting(self):
        self.reading()
        mine, theirs = (p["id"] for p in CHAT["posts"])
        self.assertTrue(self.chat.send("Hello, everybody :wave:", mine))
        self.assertFalse(self.chat.send("not mine", theirs))
        self.assertEqual(self.asked(), [])
        self.chat.send("Hello", mine)
        change = {"handle": HANDLE, "id": mine, "message": "Hello"}
        call = self.api.resolve("/stream-chat", post(mine, "Hello", ERIN, 1, update_at=9, edit_at=9))
        self.assertEqual((call[0], call[2]), ("PUT", change))
        self.assertEqual(self.said()[0], "Hello")
        self.chat.react(mine, "tada")
        call = self.api.resolve("/stream-chat/reaction", post(mine, "Hello", ERIN, 1, update_at=10))
        self.assertEqual(call[2], {"handle": HANDLE, "id": mine, "emoji_name": "tada", "on": True})
        self.assertEqual(self.reader.noted, ["tada"])
        self.tell(
            post=json.dumps(
                post(
                    theirs,
                    at=2,
                    update_at=11,
                    metadata={"reactions": [{"user_id": ERIN, "emoji_name": "heart"}]},
                )
            )
        )
        self.chat.quickReact(theirs)
        self.assertFalse(self.api.calls.pop()[2]["on"])
        self.chat.remove(theirs)
        self.assertEqual(self.asked(), [], "Only the streamer and administrators delete what others wrote")
        self.chat.remove(mine)
        call = self.api.resolve(f"{ASKED}&id={mine}", {"deleted": mine})
        self.assertEqual((call[0], len(self.chat.posts)), ("DELETE", 1))

    def test_the_words_of_a_refused_change_are_not_lost(self):
        self.reading()
        mine, back = CHAT["posts"][0]["id"], []
        before = self.chat.source(mine)
        self.chat.reopened.connect(back.append)
        self.assertTrue(self.chat.send("long and careful", mine))
        self.api.resolve("/stream-chat", None, "Connection lost", 0)
        self.assertEqual((back, self.said()[0]), ([mine], before))
        self.assertEqual(self.chat.words(mine), "long and careful")
        self.assertEqual(self.chat.words(mine), before, "Whoever lets them go begins with what is there")
        # Only the last change counts.
        self.chat.send("first", mine)
        self.chat.send("second", mine)
        first = self.api.calls.pop(-2)
        self.api.resolve("/stream-chat", post(mine, "second", ERIN, 1, update_at=9, edit_at=9))
        self.api.calls.append(first)
        self.api.resolve("/stream-chat", None, "Connection lost", 0)
        self.assertEqual((len(back), self.chat.words(mine)), (1, "second"))
        # Opened again while it is on its way: it can be taken back, and is not lost if it is refused.
        self.chat.send("regretted", mine)
        self.assertEqual(self.chat.words(mine), "regretted")
        self.assertTrue(self.chat.send("second", mine))
        self.assertEqual([call[2]["message"] for call in self.api.calls], ["regretted", "second"])
        self.api.calls.pop(0)
        self.api.resolve("/stream-chat", None, "Connection lost", 0)
        self.assertEqual((back, self.chat.words(mine)), ([mine] * 2, "second"))
        back.pop()
        # It was deleted in the meantime.
        self.chat.send("third", mine)
        self.api.resolve("/stream-chat", {"code": "gone"}, "It is gone.", 404)
        self.assertEqual((back, self.chat.words(mine), len(self.chat.posts)), ([mine] * 2, "third", 1))
        self.assertFalse(self.chat.send("third", mine), "Its words stay in the text field")

    def test_a_change_that_the_switch_cut_off_comes_back_once(self):
        self.reading()
        mine = CHAT["posts"][0]["id"]
        before = self.chat.source(mine)
        self.chat.send("on its way", mine)
        self.list_again(chat=None)
        self.list_again(chat=True)
        self.api.resolve(ASKED, CHAT, etag='"2"')
        self.assertEqual([self.chat.words(mine) for _ in range(2)], ["on its way", before])

    def test_what_was_deleted_before_the_chat_had_a_name_stays_away(self):
        self.reading(CHAT | {"room": "", "posts": []})
        self.chat.send("oops", "")
        key = self.api.calls[-1][2]["pending_post_id"]
        mine = post("m1", "oops", ERIN, pending_post_id=key)
        self.api.resolve("/stream-chat", mine, status=201)
        self.tell(post=json.dumps(mine))
        self.assertEqual(self.asked(), [("GET", ASKED)])
        self.chat.remove("m1")
        self.api.resolve(ASKED + "&id=m1", {"deleted": "m1"})
        self.api.resolve(ASKED, CHAT | {"posts": [mine]}, etag='"2"')
        self.assertEqual(self.said(), [])

    def test_a_streamer_may_delete_and_has_the_switch(self):
        self.start(DAVE)
        self.play()
        self.assertFalse(self.chat.own)
        self.api.resolve("/me?key=no", fixture("me-stream-chat"))
        self.assertTrue(self.chat.own and self.chat.wanted)
        self.chat.looking = True
        self.api.resolve(ASKED, CHAT | {"moderate": True})
        self.chat.remove(CHAT["posts"][0]["id"])
        self.assertEqual(self.api.calls.pop()[0], "DELETE")
        self.chat.turn(False)
        self.chat.turn(False)
        call = self.api.resolve("/me/stream-chat", {"on": False})
        self.assertEqual((call[0], call[2]), ("PUT", {"on": False}))
        self.assertEqual(self.asked(), [("GET", "/streams")])
        self.api.calls.clear()
        self.list_again(chat=None)
        self.api.resolve("/me?key=no", {"streamChat": {"on": False}})
        self.assertTrue(self.chat.offered, "Where it can be turned on again")
        self.assertFalse(self.chat.on or self.chat.wanted or self.chat.posts)
        self.chat.turn(True)
        self.api.resolve("/me/stream-chat", None, "Try again in a moment.", 503)
        self.assertEqual(self.notes, ["Try again in a moment."])
        self.assertFalse(self.chat.wanted or self.chat.switching)
        # An administrator turned it off for everybody.
        self.list_again(chat=True)
        self.list_again(chat=None)
        self.api.calls[:] = self.api.calls[-1:]
        self.api.resolve("/me?key=no", {})
        self.assertFalse(self.chat.offered)

    def test_an_older_plugin_is_not_asked(self):
        self.start(DAVE)
        self.p._access["version"] = "4.16.0"
        self.stream.pop("chat")
        self.p._update(json.loads(json.dumps(self.snapshot)))
        self.play()
        self.chat.looking = True
        self.assertEqual((self.asked(), self.chat.offered), ([], False))

    def test_a_plugin_with_chats_counts_whatever_its_number_is(self):
        self.start(DAVE)
        self.p._access["version"] = "4.16.0"
        self.play()
        self.api.resolve("/me?key=no", fixture("me-stream-chat"))
        self.assertTrue(self.chat.on and self.chat.own)

    def test_a_busy_chat_is_cut_and_reading_further_up_goes_on(self):
        page = [post(f"p{i:03}", str(i), at=100 + i) for i in range(PAGE)]
        self.reading({"handle": HANDLE, "room": ROOM, "moderate": False, "posts": page[:-1] + [page[-1]]})
        for i in range(PAGE, PAGE + 20):
            self.tell(post=json.dumps(post(f"p{i:03}", str(i), at=100 + i)))
        self.chat._beat.timeout.emit()
        latest = [post(f"p{i:03}", str(i), at=100 + i) for i in range(20, PAGE + 20)]
        self.api.resolve(ASKED, {"handle": HANDLE, "room": ROOM, "moderate": False, "posts": latest})
        self.assertEqual(self.said()[0], "0")
        self.assertEqual(len(self.chat.posts), PAGE + 20)
        for i in range(PAGE + 20, FULL + 1):
            self.tell(post=json.dumps(post(f"p{i:03}", str(i), at=100 + i)))
        self.assertEqual((len(self.chat.posts), self.said()[-1]), (KEPT, str(FULL)))

    def test_a_failure_is_said_only_while_there_is_nothing(self):
        self.play()
        self.chat.looking = True
        self.api.resolve(ASKED, None, "Mattermost did not answer.", 503)
        self.assertEqual(self.chat.problem, "Mattermost did not answer.")
        self.chat._beat.timeout.emit()
        self.api.resolve(ASKED, CHAT)
        self.assertEqual((self.chat.problem, len(self.chat.posts)), ("", 2))
        self.chat._beat.timeout.emit()
        self.api.resolve(ASKED, None, "Mattermost did not answer.", 503)
        self.assertEqual((self.chat.problem, len(self.chat.posts)), ("", 2))

    def test_strange_messages_do_not_hide_the_others(self):
        posts = [
            None,
            3,
            {"id": "x"},
            post("ok", "fine"),
            post("odd", "odd", metadata={"reactions": [7, {}]}),
            post("none", "none", at=11, metadata={"reactions": 5}),
            post("late", "late", at=12, edit_at=10**30, metadata=[]),
        ]
        self.reading({"handle": HANDLE, "room": ROOM, "moderate": "yes", "posts": posts})
        self.assertEqual(self.said(), ["fine", "odd", "none", "late"])
        self.assertFalse(self.chat.moderate)
        self.chat.react("odd", "tada")
        self.assertTrue(self.api.calls[-1][2]["on"])
        self.assertEqual(message(post("x", at=10**400))["create_at"], 0)

    def test_who_writes_here_is_suggested_first_and_copies_have_the_real_address(self):
        picture = post("g", "![gif](/api/v4/image?url=x)", message_source="![gif](https://e.com/x.gif)")
        self.reading({"handle": HANDLE, "room": ROOM, "moderate": False, "posts": [post("c"), picture]})
        rows = self.chat.matches("@", "da")
        self.assertEqual([(r["name"], r["title"]) for r in rows], [("dave", "Dave"), ("dan", "dan")])
        self.assertEqual([r.get("pick") for r in rows], [True, None])
        self.assertFalse(self.chat.matches("@", "dave")[0]["pick"], "Enter sends a whole name")
        self.assertEqual(self.chat.matches("~", "da"), [])
        self.chat.copy("g")
        self.assertEqual(QGuiApplication.clipboard().text(), "![gif](https://e.com/x.gif)")
        self.reader.users[DAVE] = {"id": DAVE, "username": "dave", "nickname": "Davey"}
        self.chat.people()
        self.assertEqual(self.chat.posts[0]["author"]["nickname"], "Davey")
        # A full stop behind somebody's name, and another name that begins like the two.
        for i, name in enumerate(("zoe", "zoe.b")):
            self.tell(post=json.dumps(post(f"z{i}", who="uid-" + name, at=20 + i)))
        self.assertEqual([r["pick"] for r in self.chat.matches("@", "zo")[:1]], [True])
        self.assertEqual(
            [(r["name"], r["pick"]) for r in self.chat.matches("@", "zoe.")], [("zoe.b", False)]
        )


class Box(OnScreen, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(os.environ, XDG_CONFIG_HOME=self.home, XDG_CACHE_HOME=self.home, HOME=self.home)
        )

    def run_in(self, check, size=(1280, 760), mode="Desktop", **settings):
        def probe(win, client):
            self.win, self.client, self.chat = win, client, client.streamChat
            win.showNormal()
            win.resize(*size)
            win.requestActivate()
            client.demo()
            QTest.qWait(260)
            self.qml("chat.enter()")
            check()

        config = Config()
        config.settings.update(settings)
        self.assertEqual(_window(self.app, config, mode, probe=probe), 0)

    def play(self, handle="a"):
        player = self.client.plugin.player
        player._open("Boss fight", handle=handle)
        QTest.qWait(60)
        picture = QImage(1280, 720, QImage.Format_RGB32)
        picture.fill(Qt.red)
        player.sink.setVideoFrame(QVideoFrame(picture))
        player._ready = True
        player.changed.emit()
        self.wait()

    def wait(self, ms=80):
        QTest.qWait(ms)
        self.win.grabWindow()  # Finishes the layout.

    def box(self, name):
        item = self.find(name)
        self.assertIsNotNone(item, name)
        return item.mapRectToScene(item.boundingRect())

    def click(self, name, button=Qt.LeftButton):
        item = self.find(name)
        self.assertIsNotNone(item, name)
        at = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QTest.mouseClick(self.win, button, Qt.NoModifier, at)
        self.wait(200)

    def type(self, text, key=None):
        for letter in text:
            QTest.keyClick(self.win, letter)
        if key:
            QTest.keyClick(self.win, key)
        self.wait()

    def focus(self):
        return self.qml("ui.activeFocusItem?.objectName")

    def said(self):
        return [row["message"] for row in self.chat.posts]

    def at_end(self):
        """Whether the last message stands right above the composer."""
        shown, last = self.box("streamChatTimeline"), self.qml("streamChat.lastPlace()")
        return abs(shown.bottom() - last.y()) < 6

    def test_it_is_below_the_picture_and_the_room_stays_in_use(self):
        def check():
            self.play()
            self.assertEqual(self.focus(), "composer", "A stream must not take the keyboard")
            picture, chat = self.box("playbackPicture"), self.box("streamChat")
            self.assertGreaterEqual(chat.top(), picture.bottom())
            self.assertEqual(chat.left(), picture.left())
            self.assertGreaterEqual(picture.left(), self.box("timeline").right())
            self.assertIsNone(self.find("memberSidebar"))
            self.assertEqual(len(self.said()), 7)
            self.assertTrue(self.at_end())
            self.type("room")
            self.click("streamComposer")
            self.type("hello :wave:", Qt.Key_Return)
            self.assertEqual(self.said()[-1], "hello :wave:")
            self.assertEqual(self.qml("streamEmoji.message()"), "")
            self.assertEqual(self.qml("emojiEditor.message()"), "room")
            self.assertTrue(self.at_end())
            self.assertNotIn("hello :wave:", [row["message"] for row in self.client.posts])
            self.client.plugin.player.stop()
            self.wait()
            self.assertIsNone(self.find("streamChat"))
            self.assertIsNotNone(self.find("memberSidebar"))
            self.assertEqual(self.said(), [])

        self.run_in(check)

    def test_names_are_offered_above_the_word_and_enter_takes_one(self):
        def check():
            self.play()
            self.click("streamComposer")
            self.type("thanks @fin")
            self.wait(150)
            names = self.box("streamCompletions")
            self.assertLess(names.bottom(), self.box("streamComposer").top())
            self.assertGreaterEqual(names.left(), self.box("streamChat").left())
            self.assertIsNone(self.find("completionList"), "The list of the channel's own field stays away")
            self.type("", Qt.Key_Escape)
            self.assertIsNone(self.find("streamCompletions"))
            self.assertIsNotNone(self.find("streamChat"))
            self.type("n")
            self.type("", Qt.Key_Backspace)
            self.assertIsNone(self.find("streamCompletions"), "It was sent away from this word")
            self.type(" @fin")
            self.wait(150)
            self.type("", Qt.Key_Return)
            self.assertEqual(self.qml("streamEmoji.message()"), "thanks @fin @finn ")
            self.type("", Qt.Key_Return)
            self.assertEqual(self.said()[-1].strip(), "thanks @fin @finn")

        self.run_in(check)

    def test_one_click_sends_while_the_picker_is_open(self):
        def check():
            self.play()
            self.click("streamEmotes")
            picker = self.win.findChild(QObject, "streamChatExpressions")
            deadline = time.monotonic() + 3
            while not picker.property("opened") and time.monotonic() < deadline:
                QTest.qWait(20)
            self.assertTrue(picker.property("opened"))
            self.qml("streamChat.append(':wave:', true)")
            self.click("streamSend")
            self.assertFalse(picker.property("visible"))
            self.assertEqual(self.said()[-1], ":wave:")
            self.assertEqual(self.focus(), "streamComposer")
            self.type("again")
            self.click("streamSend")
            self.assertEqual(self.said()[-1], "again")
            self.assertEqual(self.focus(), "streamComposer", "The cursor stays for the next message")

        self.run_in(check)

    def test_the_rest_of_a_sentence_goes_nowhere_when_the_chat_is_over(self):
        def check():
            self.play()
            self.click("streamComposer")
            self.type("and then ")
            self.client.plugin.player.stop()
            self.wait(200)
            self.type("we won", Qt.Key_Return)
            self.assertEqual(self.qml("emojiEditor.message()"), "")
            self.assertNotIn("we won", [row["message"] for row in self.client.posts])
            # The shortcut is the channel's again.
            QTest.keyClick(self.win, Qt.Key_E, Qt.ControlModifier)
            self.wait(400)
            self.assertTrue(self.win.findChild(QObject, "chatExpressions").property("visible"))

        self.run_in(check)

    def test_a_sentence_goes_on_when_the_chat_is_deleted_for_the_day(self):
        def check():
            self.play()
            self.click("streamComposer")
            theirs = self.chat.posts[-1]["id"]
            self.type("and then ")
            self.qml("streamChat.open(streamChat.room.posts[0],streamChat)")
            self.wait()
            self.assertTrue(self.qml("streamChat.menuOpen"))

            def over():
                self.chat._name("a room")
                self.chat._clears = DAILY["clears"]
                for row in [*self.chat.posts]:
                    self.client.plugin.sample_chats.drop("a", row["id"])
                self.chat._raw = {}
                self.chat._name("")
                self.chat._render()
                self.chat.changed.emit()
                self.wait(200)

            over()
            self.assertEqual((self.said(), self.qml("streamChat.menuOpen")), ([], False))
            self.assertIn(self.chat.daily, self.find("streamChatEmpty").property("explanation"))
            self.assertEqual(self.focus(), "streamComposer")
            self.type("we won", Qt.Key_Return)
            self.assertEqual(self.said(), ["and then we won"])
            shown, last = self.box("streamChatTimeline"), self.qml("streamChat.lastPlace()")
            self.assertTrue(shown.top() < last.y() < shown.bottom(), "The new day begins in view")
            # The same with a message that is being changed.
            mine = self.chat.posts[-1]["id"]
            self.assertNotEqual(mine, theirs)
            self.qml(f"streamChat.edit('{mine}')")
            self.type(" it")
            over()
            self.assertTrue(self.qml("streamChat.orphaned"))
            self.type("!", Qt.Key_Return)
            self.assertEqual(self.qml("streamEmoji.message()"), "and then we won it!")
            self.assertEqual(self.said(), [])

        self.run_in(check)

    def test_what_was_written_does_not_come_back_with_undo(self):
        def check():
            for emptied in (False, True):
                self.play()
                self.click("streamComposer")
                self.type("first", Qt.Key_Return)
                self.type("half a thought")
                if emptied:
                    QTest.keyClick(self.win, Qt.Key_A, Qt.ControlModifier)
                    QTest.keyClick(self.win, Qt.Key_Backspace)
                self.client.plugin.player.stop()
                self.wait()
                self.play()
                self.click("streamComposer")
                for _ in range(4):
                    QTest.keyClick(self.win, Qt.Key_Z, Qt.ControlModifier)
                    self.wait()
                    self.assertEqual(self.qml("streamEmoji.message()"), "")
                self.client.plugin.player.stop()
                self.wait()

        self.run_in(check)

    def test_a_mention_goes_where_the_name_was_pressed(self):
        def check():
            self.play()
            for aside, field in ((True, "streamEmoji"), (False, "emojiEditor")):
                self.qml(f"ui.profile({{id:'x',username:'finn'}},{str(aside).lower()})")
                self.wait(300)
                self.qml("extraUI.returnToChat()")
                self.client.mention("finn")
                self.wait(300)
                self.assertEqual(self.qml(f"{field}.message()"), "@finn ")
                self.assertEqual(self.focus(), "streamComposer" if aside else "composer")
            # A name in a message is a link. One that is nobody's leaves nothing behind for the next.
            user = next(u for u in self.client.users.values() if u["id"] != self.client.myId)
            for name, aside, shown in (
                (user["username"], True, True),
                (user["username"], False, False),
                ("nobody.at.all", True, False),
            ):
                self.client.openPostLink("matty:@" + name, aside)
                self.assertEqual(self.qml("ui.profileAside"), shown)
            self.client.openPostLink("matty:@" + user["username"], True)
            self.client._results = [user]
            self.client.result("people", user["id"])
            self.assertFalse(self.qml("ui.profileAside"), "Found in the search")

        self.run_in(check)

    def profile(self, field):
        """The profile of somebody without a conversation so far, opened while the cursor was in a text field."""
        new = {"id": "u" * 26, "username": "newbie", "nickname": "Newbie"}
        self.client.users[new["id"]] = new
        self.click(field)
        self.client.openPostLink("matty:@newbie", field == "streamComposer")
        self.wait(400)
        return new["id"]

    def test_a_mention_for_a_chat_that_is_over_goes_nowhere(self):
        def check():
            for ends in ("stream", "another", "chat"):
                self.play()
                self.profile("streamComposer")
                # A stream doesn't take the keyboard, so the cursor was in the channel all along.
                self.qml("extraUI.returnToChat()")
                self.wait(300)
                self.click("composer")
                self.client.openPostLink("matty:@newbie", True)
                self.wait(400)
                plugin = self.client.plugin
                if ends == "chat":
                    for row in plugin.streams:
                        row.pop("chat", None)
                    plugin.changed.emit()
                elif ends == "stream":
                    plugin.player.stop()
                else:
                    self.play("b")
                self.wait(200)
                self.assertFalse(self.words("sheetNote"))
                self.click("profileMention")
                self.wait(300)
                self.assertEqual(self.words("sheetNote"), "That chat is over.")
                self.type("only for them")
                self.assertEqual(
                    [self.qml(f"{field}.message()") for field in ("streamEmoji", "emojiEditor")],
                    ["", ""],
                    ends,
                )
                if ends == "chat":
                    for row in plugin.streams:
                        row["chat"] = True
                    plugin.changed.emit()
                    self.wait(200)
                    self.assertFalse(self.words("sheetNote"), "It is back")
                self.qml("extraUI.returnToChat()")
                self.wait(300)
                self.assertEqual(self.focus(), "composer")

        self.run_in(check)

    def test_a_private_message_is_not_begun_in_the_chat(self):
        def check():
            self.play()
            client, asked = self.client, []
            for field in ("streamComposer", "composer"):
                for answer in ("opens", "refused", "closed"):
                    uid = self.profile(field)
                    with (
                        patch.object(client, "_demo", False),
                        patch.object(
                            client, "req", lambda method, path, done, body=None: asked.append(done)
                        ),
                    ):
                        self.click("profileMessage")
                        self.click("profileMessage")
                    self.assertEqual(len(asked), 1)
                    self.type("private")
                    self.assertEqual(self.qml("streamEmoji.message()+emojiEditor.message()"), "", field)
                    room = client.channelId
                    if answer == "closed":
                        self.qml("extraUI.returnToChat()")
                        self.wait(300)
                    made = {"id": "d" * 26, "name": uid, "display_name": "Newbie", "type": "D", "peer": uid}
                    asked.pop()(*(None, "No.") if answer == "refused" else (made, ""))
                    self.wait(400)
                    if answer == "opens":
                        self.assertEqual((client.channelId, self.focus()), ("d" * 26, "composer"))
                        client._channels = [c for c in client._channels if c.get("peer") != uid]
                    else:
                        self.assertEqual(client.channelId, room)
                        self.assertEqual(
                            self.focus() == field, answer == "closed", "The profile is there still"
                        )
                        self.qml("extraUI.returnToChat()")
                        self.wait(300)

        self.run_in(check)

    def test_a_change_keeps_its_words_until_it_is_made(self):
        def check():
            self.play()
            self.click("streamComposer")
            self.type("hello", Qt.Key_Return)
            mine, chat, asked = self.chat.posts[-1]["id"], self.chat, []
            words = "streamEmoji.message()"

            def refused(text, error, status):
                """Send something that the server answers later."""
                real = chat.plugin
                with (
                    patch.object(
                        chat, "_request", lambda method, path, done, body=None: asked.append(done)
                    ),
                    patch.object(chat, "plugin", Mock(wraps=real, sample_chats=None)),
                ):
                    self.type(text, Qt.Key_Return)
                return lambda: (asked.pop()({}, error, status, {}), self.wait())

            self.qml(f"streamChat.edit('{mine}')")
            answer = refused(" again", "Connection lost", 0)
            self.assertEqual(self.qml(words), "")
            answer()
            self.assertEqual((self.qml("streamChat.editing"), self.qml(words)), (mine, "hello again"))
            QTest.keyClick(self.win, Qt.Key_Escape)
            # A new message that was begun waits for the change.
            self.type("half a thought")
            self.qml(f"streamChat.edit('{mine}')")
            self.assertEqual(self.qml(words), "hello")
            self.qml(f"streamChat.edit('{mine}')")
            QTest.keyClick(self.win, Qt.Key_Escape)
            self.assertEqual(self.qml(words), "half a thought")
            self.qml("ui.activeFocusItem.clear()")
            # A new message that is refused does not come into the middle of a change.
            answer = refused("not wanted", "No.", 400)
            self.qml(f"streamChat.edit('{mine}')")
            self.qml("ui.activeFocusItem.clear()")
            answer()
            self.assertEqual((self.qml("streamChat.editing"), self.qml(words)), (mine, ""))
            self.assertEqual(self.said()[-2:], ["hello", "not wanted"])
            # Somebody else deletes it while it is being changed.
            self.type("good wor")
            self.client.plugin.sample_chats.drop("a", mine)
            chat._lose(mine)
            self.wait()
            self.assertTrue(self.qml("streamChat.orphaned"))
            self.type("ds", Qt.Key_Return)
            self.assertEqual(self.qml(words), "good words")
            self.assertEqual(self.said()[-1], "not wanted", "The rest of a change is no message")
            QTest.keyClick(self.win, Qt.Key_Escape)
            self.assertEqual((self.qml("streamChat.editing"), self.qml(words)), ("", ""))

        self.run_in(check)

    def test_a_message_that_was_only_opened_keeps_what_was_written_elsewhere(self):
        def check():
            self.play()
            self.click("streamComposer")
            self.type("hello :wave:", Qt.Key_Return)
            mine, sent = self.chat.posts[-1]["id"], []
            words, samples = "streamEmoji.message()", self.client.plugin.sample_chats
            self.qml(f"streamChat.edit('{mine}')")
            self.chat._changed(samples.keep("a", self.chat._raw[mine] | {"message": "from the phone"}))
            self.wait()
            with patch.object(self.chat, "_edit", lambda *change: sent.append(change) or True):
                self.type("", Qt.Key_Return)
                self.assertEqual((sent, self.qml("streamChat.editing"), self.qml(words)), ([], "", ""))
                # What was written is saved, also when it says what was there before.
                self.qml(f"streamChat.edit('{mine}')")
                self.type("s", Qt.Key_Return)
                self.chat._edits[mine] = "not taken"
                self.qml(f"streamChat.edit('{mine}')")
                self.type("", Qt.Key_Return)
            self.assertEqual(sent, [(mine, "from the phones"), (mine, "not taken")])
            self.assertEqual(self.said()[-1], "from the phone")

        self.run_in(check)

    def test_a_second_press_does_not_send_the_words_that_come_back(self):
        def check():
            self.play()
            self.click("streamComposer")
            self.type("hello", Qt.Key_Return)
            mine, words = self.chat.posts[-1]["id"], "streamEmoji.message()"
            self.type("half a thought")
            for press in ("double click", "held key"):
                self.qml(f"streamChat.edit('{mine}')")
                self.type(" there")
                if press == "held key":
                    for again in (False, True, True):
                        self.app.sendEvent(
                            self.win,
                            QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier, "\r", again),
                        )
                        self.wait(QApplication.doubleClickInterval() if again else 0)
                else:
                    place = self.box("streamSend").center().toPoint()
                    QTest.mouseDClick(self.win, Qt.LeftButton, Qt.NoModifier, place)
                self.wait()
                self.assertEqual(self.qml(words), "half a thought", press)
                self.wait(QApplication.doubleClickInterval() + 50)
            self.assertEqual(self.said()[-1], "hello there there")
            self.type("", Qt.Key_Return)
            self.assertEqual((self.said()[-1], self.qml(words)), ("half a thought", ""))

        self.run_in(check)

    def test_the_emoji_shortcut_is_of_the_field_with_the_cursor(self):
        def check():
            own, rooms = (
                self.win.findChild(QObject, n) for n in ("streamChatExpressions", "chatExpressions")
            )
            self.assertIsNotNone(rooms)
            self.play()
            for field, opens, stays in (("streamComposer", own, rooms), ("composer", rooms, own)):
                self.click(field)
                QTest.keyClick(self.win, Qt.Key_E, Qt.ControlModifier)
                self.wait(400)
                self.assertEqual(
                    (opens.property("visible"), stays.property("visible")), (True, False), field
                )
                opens.setProperty("visible", False)
                self.wait(400)

        self.run_in(check)

    def test_an_error_of_the_server_is_only_words(self):
        def check():
            self.play()
            self.chat._raw = {}
            self.chat._render()
            self.chat._problem = '<img src="http://127.0.0.1:9/x"> <b>Sign in</b>'
            self.chat.changed.emit()
            self.wait()
            self.assertNotIn("<", self.find("streamChatEmpty").property("text"))

        self.run_in(check)

    def test_hiding_it_is_remembered_and_the_bar_brings_it_back(self):
        def check():
            self.play()
            self.assertIsNone(self.find("playbackChat"))
            self.click("streamChatHide")
            self.assertIsNone(self.find("streamChat"))
            self.assertFalse(self.chat.looking)
            self.assertIsNotNone(self.find("memberSidebar"))
            self.assertIs(self.client.settings["streamChat"], False)
            self.client.config.save()
            self.assertIs(Config().settings["streamChat"], False)
            self.assertNotIn(b"streamChat", self.client.config.public())
            self.client.plugin.player.stop()
            self.play("b")
            self.assertIsNone(self.find("streamChat"))
            self.click("playbackChat")
            self.assertEqual(self.focus(), "streamComposer")
            self.assertEqual(len(self.said()), 2)
            self.assertIsNone(self.find("playbackChat"))
            self.client.config.save()
            kept = json.loads(Path(self.home, "matty-plasma/settings.json").read_text())
            self.assertNotIn("streamChat", kept["settings"])

        self.run_in(check)

    def test_in_a_narrow_window_it_takes_the_place_of_the_room_when_asked(self):
        def check():
            self.play()
            self.assertIsNone(self.find("streamChat"))
            self.assertFalse(self.chat.looking)
            self.click("playbackChat")
            self.assertIsNone(self.find("timeline"))
            self.assertGreaterEqual(self.box("streamChat").top(), self.box("playbackPicture").bottom())
            self.assertEqual(self.focus(), "streamComposer")
            QTest.keyClick(self.win, Qt.Key_Escape)
            self.wait()
            self.assertIsNone(self.find("streamChat"))
            self.assertIsNotNone(self.find("timeline"))
            self.click("playbackChat")
            other = next(c["id"] for c in self.client.channels if c["id"] != self.client.channelId)
            self.client.selectChannel(other)
            self.wait()
            self.assertIsNotNone(self.find("timeline"), "A room that is chosen is shown")
            self.assertIs(self.client.settings["streamChat"], True)

        self.run_in(check, (760, 720))

    def test_messages_are_changed_deleted_and_reacted_to_from_the_menu(self):
        def check():
            self.play()
            self.click("streamComposer")
            self.type("frist", Qt.Key_Return)
            mine = self.chat.posts[-1]["id"]
            self.click("postText-" + mine, Qt.RightButton)
            self.assertTrue(self.qml("streamChat.menuOpen"))
            self.click("streamChatEdit")
            self.assertEqual(self.qml("streamEmoji.message()"), "frist")
            self.qml("ui.activeFocusItem.clear()")
            self.type("first", Qt.Key_Return)
            self.assertEqual(self.said()[-1], "first")
            self.click("postText-" + mine, Qt.RightButton)
            self.click("streamChatDelete")
            self.assertEqual(self.said()[-1], "first", "It asks first")
            self.qml("streamChat.room.react('a3','tada')")
            self.type("", Qt.Key_Return)
            self.qml("streamChat.room.remove('%s')" % mine)
            self.wait()
            self.assertNotEqual(self.said()[-1], "first")
            self.assertEqual(self.chat.posts[3]["reacts"][-1]["ids"], ["leo"])
            QTest.keyClick(self.win, Qt.Key_Escape)
            self.wait(200)
            # What others wrote is theirs.
            self.click("postText-a6", Qt.RightButton)
            self.assertIsNone(self.find("streamChatEdit"))
            self.assertIsNone(self.find("streamChatDelete"))

        self.run_in(check)

    def test_reading_further_up_is_left_alone_and_a_button_leads_back(self):
        def check():
            self.play()
            for i in range(25):
                self.chat._accept(message(post(f"n{i}", f"number {i}", "uid-finn", 9_000_000_000_000 + i)))
            for _ in range(40):  # So many at once take a slow machine a moment.
                self.wait()
                if self.at_end():
                    break
            self.assertTrue(self.at_end())
            self.assertIsNone(self.find("streamChatLatest"))
            self.find("streamChatTimeline").forceActiveFocus()
            for _ in range(2):
                QTest.keyClick(self.win, Qt.Key_PageUp)
            self.wait()
            there = self.find("streamChatTimeline").property("contentY")
            self.chat._accept(message(post("more", "one more", "uid-finn", 9_100_000_000_000)))
            self.wait()
            self.assertEqual(self.find("streamChatTimeline").property("contentY"), there)
            self.assertEqual(self.words("streamChatLatest"), "1 new message")
            self.click("streamChatLatest")
            self.assertTrue(self.at_end())
            self.assertIsNone(self.find("streamChatLatest"))

        self.run_in(check)

    def test_a_streamer_sees_the_switch_and_an_empty_box_while_it_is_off(self):
        def check():
            self.client.plugin._snapshot["streams"][0]["userId"] = "leo"
            self.play()
            self.chat._decided({"on": True})
            self.wait()
            turned = []
            with patch.object(self.chat, "_request", lambda *a, **k: turned.append(a)):
                self.click("streamChatSwitch")
            self.assertEqual(turned[0][:2], ("PUT", "/me/stream-chat"))
            turned[0][2]({"on": False}, "", 200, {})
            self.client.plugin._snapshot["streams"][0].pop("chat")
            self.client.plugin.cardsChanged.emit()
            self.wait()
            self.assertIn("off", self.words("streamChatEmpty"))
            self.assertIsNone(self.find("streamComposer"))
            self.assertFalse(self.find("streamChatSwitch").property("checked"))

        self.run_in(check)

    def test_a_low_window_and_a_television_have_no_room_for_it(self):
        def low():
            self.play()
            self.assertTrue(self.qml("ui.streamBeside"))
            self.assertIsNone(self.find("streamChat"))
            self.assertIsNone(self.find("playbackChat"))

        def television():
            self.client.plugin.player._open("Boss fight", handle="a")
            self.wait()
            self.assertIsNone(self.find("streamChat"))
            self.assertFalse(self.chat.looking)

        self.run_in(low, (1280, 470))
        self.run_in(television, (1280, 720), "Bigscreen")


if __name__ == "__main__":
    unittest.main()
