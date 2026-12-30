"""Replies in the main chat stand under what they quote, not under the first post of their thread."""

import os
import tempfile
import unittest
from time import perf_counter
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject, Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.quotes import Quotes, _key, excerpt, split
from matty.storage import History

if __package__:
    from . import test_thread_layout as layout
else:
    import test_thread_layout as layout


def post(pid, text, at, root="root", user="mara", channel="town", **more):
    return dict(
        id=pid,
        message=text,
        root_id="" if pid == root else root,
        user_id=user,
        channel_id=channel,
        create_at=1000000 + at,
        **more,
    )


class Reading(unittest.TestCase):
    def test_a_quote_and_the_words_below_it(self):
        for text, *wanted in (
            ("> one\n>\n> two\n\nanswer", ("one\n\ntwo", "answer")),
            # Either all of it was pasted behind one mark, or Matty before 0.45 left no blank line.
            ("> one\nanswer", ("one\nanswer", ""), ("one", "answer")),
            ("> one\ntwo\n\nanswer", ("one\ntwo", "answer"), ("one", "two\n\nanswer")),
            ("> one\r\n\r\nanswer\r\n", ("one", "answer")),
            ("> one\n\n> two\n\nanswer", ("one", "> two\n\nanswer")),
            ("> one\n\n    code", ("one", "    code")),
            ("> one", ("one", "")),
            ("Look:\n\n> one\n\nanswer", ("one", None)),
            ("```\n> one\n```",),
            ("```\n> one\n```\n> two", ("two", None)),
            ("    > code",),
            (">\n\nanswer",),
            ("a > b",),
            ("",),
            # Faces, not quotes.
            (">:(",),
            (">.> hm", (".> hm", "")),
            (">_>",),
            ("> :(",),
            # But one may be quoted.
            ("> :(\n\nWhy?", (":(", "Why?")),
            # An answer that has no words, or is a block of code, is never taken for a line of the quote.
            ("> one\n-_-", ("one", "-_-")),
            ("> one\n```sh\n\nls\n```", ("one", "```sh\n\nls\n```")),
        ):
            with self.subTest(text=text):
                self.assertEqual(split(text), tuple(wanted))

    def test_the_line_above_a_reply_holds_only_own_words(self):
        self.assertEqual(excerpt("Bring **snacks**,\nplease :pizza:"), "Bring snacks, please 🍕")
        self.assertEqual(excerpt("> older\n\nanswer"), "answer")
        self.assertEqual(excerpt("Plan:\n\n> doors at nine\n\nWho comes?"), "Plan: Who comes?")
        self.assertEqual(excerpt("> older"), "older")
        self.assertEqual(excerpt("```python\nprint(1)\n```"), "print(1)")
        self.assertEqual(excerpt("![cat](https://example.org/cat.gif)"), "cat")

    def source(self, message, *posts):
        quotes = Quotes()
        quotes.read(posts)
        found, certain, words, below = quotes.source(post("reply", message, 100))
        self.assertEqual(bool(found), bool(words))
        return found and found["id"], certain

    def test_the_writer_is_found_by_the_words(self):
        root = post("root", "Eight tonight?", 0)
        one = post("one", "Only *after* nine, and _with_ [snacks](https://example.org) :pizza:", 10)
        for quote, wanted in (
            ("Eight tonight?", "root"),
            (one["message"], "one"),
            # A browser writes its own Markdown for selected text.
            ("Only _after_ nine", "one"),
            ("with snacks 🍕", "one"),
            ("🍕", "one"),
            # Selected from the middle of a word.
            ("y after nine, and wi", "one"),
            ("ne", None),
            ("Something else", None),
            ("***", None),
        ):
            with self.subTest(quote=quote):
                self.assertEqual(self.source("> " + quote, root, one), (wanted, bool(wanted)))

    def test_whoever_quoted_it_before_did_not_write_it(self):
        root = post("root", "Eight tonight?", 0)
        one = post("one", "Only after nine", 10, user="finn")
        why = post("why", "> Only after nine\n\nWhy?", 20)
        bare = post("bare", "> Only after nine", 30, file_ids=["f"])
        for quote in ("> Only after nine", "> after nine", "> > Only after nine"):
            self.assertEqual(self.source(quote, root, one, why, bare), ("one", True))
            # Deleted or changed.
            self.assertEqual(self.source(quote, root, why, bare), (None, False))
        self.assertEqual(self.source("> > Only after nine\n>\n> Why?", root, one, why), ("why", True))
        self.assertEqual(self.source("> Why?", root, one, why), ("why", True))
        flyer = post("flyer", "The flyer:\n\n> Doors at eight\n\nSo after nine", 40)
        self.assertEqual(self.source("> after nine", root, one, flyer), ("flyer", False))

    def test_few_letters_are_not_found_inside_other_words(self):
        know, plus = post("know", "I know a place", 0), post("plus", "-1", 10)
        self.assertEqual(self.source("> no", know), (None, False))
        self.assertEqual(self.source("> +1", know, plus), (None, False))
        self.assertEqual(self.source("> -1", know, plus), ("plus", True))
        # Without spaces between words any part can be selected.
        self.assertEqual(self.source("> 九時", post("one", "今夜九時以降だけ", 0)), ("one", True))

    def test_signs_are_told_apart(self):
        sharp, plain = post("sharp", "C#", 0, user="finn"), post("plain", "C", 10)
        self.assertEqual(self.source("> C#", sharp, plain), ("sharp", True))
        self.assertEqual(self.source("> C", sharp, plain), ("plain", True))
        self.assertEqual(_key("C#,\n## a heading"), " C # , a heading ")
        more, less = post("more", "x > 5", 0, user="finn"), post("less", "x < 5", 10)
        self.assertEqual(self.source("> x > 5\n\nNo", more, less), ("more", True))
        # Only signs: the whole of a message or nothing.
        asked = post("asked", "Eight tonight?", 0)
        self.assertEqual(self.source("> ?\n\nWhat?", asked, post("what", "?", 10)), ("what", True))
        self.assertEqual(self.source("> ?\n\nWhat?", asked), (None, False))
        self.assertEqual(self.source("> -_-\n\nWhat?", asked, post("face", "-_-", 10)), ("face", True))
        # Quoted by somebody who added only a line of signs.
        self.assertEqual(self.source("> gone", asked, post("bare", "> gone\n\n---", 10)), (None, False))

    def test_lines_pasted_behind_one_mark(self):
        one = post("one", "Bring snacks\nBring drinks", 0)
        quotes = Quotes()
        quotes.read([one])
        for message, below in (
            ("> Bring snacks\nBring drinks\n\nWill do", "Will do"),
            ("> Bring snacks\nWill do", "Will do"),
        ):
            self.assertEqual(quotes.source(post("reply", message, 100))[3], below)

    def test_the_same_words_of_two_people_name_nobody(self):
        ok, too, late = (post(i, "ok", at, user=i) for i, at in (("a", 10), ("b", 20), ("c", 200)))
        self.assertEqual(self.source("> ok", ok, too, late), ("b", False))
        self.assertEqual(self.source("> ok", ok, late), ("a", True))
        self.assertEqual(self.source("> ok", ok, dict(too, user_id="a")), ("b", True))

    def test_a_long_thread_is_read_once(self):
        posts = [post(f"p{n}", f"Message {n}", n, root="p0") for n in range(300)]
        quotes, reply = Quotes(), post("reply", "> Message 7\n\nYes", 1000, root="p0")
        with patch("matty.quotes._key", side_effect=_key) as key:
            for _ in range(3):
                quotes.read([dict(row) for row in posts])
                self.assertEqual(quotes.source(reply)[0]["id"], "p7")
            self.assertEqual(key.call_count, 301)
            posts[7] = dict(posts[7], message="Message seven")
            quotes.read(posts)
            self.assertIsNone(quotes.source(reply)[0])
            self.assertEqual(key.call_count, 303)

    def test_text_made_to_be_slow(self):
        for part in (
            "[](",
            "![a](",
            "](",
            "[",
            ":a",
            "> ",
            "`",
            "`" * 8000 + "x" * 7999,
            "- ",
            "* ",
            ">\n",
            "[a](b",
        ):
            text = (part * 16000)[:16000]
            start = perf_counter()
            self.source("> x\n\n" + text, post("one", text, 0))
            self.source("> " + text, post("one", "x" + text, 0))
            self.assertLess(perf_counter() - start, 1, part[:9])


class Chat(unittest.TestCase):
    setUp, tearDown = layout.ThreadTimeline.setUp, layout.ThreadTimeline.tearDown
    make_client, until = layout.ThreadTimeline.make_client, layout.ThreadTimeline.until
    login, setUpClass = layout.ThreadTimeline.login, layout.ThreadTimeline.__dict__["setUpClass"]

    def show(self, rows, beyond=()):
        """Answer a request for the newest posts, with the rest of their threads as Mattermost sends it."""
        self.login()
        c = self.client
        c.users.update({uid: dict(id=uid, username=uid, nickname=uid.title()) for uid in ("mara", "finn")})
        with patch.object(c, "req") as fetch:
            c.load()
            posts = {p["id"]: p for p in (*rows, *beyond)}
            fetch.call_args.args[2]({"order": [p["id"] for p in rows], "posts": posts}, "")
        self.asked = [call.args for call in fetch.call_args_list[1:]]
        return c

    def row(self, pid="reply"):
        return next(row for row in self.client.posts if row["id"] == pid)

    def words(self, pid="reply"):
        return " ".join(part["html"] for part in self.row(pid)["parts"])

    def test_the_quoted_words_stand_above_the_answer(self):
        first = post("root", "Eight tonight?", 0)
        snacks = post("snacks", "Only **after nine**", 10, user="finn")
        reply = post("reply", "> Only **after nine**\n\nFine, @finn :wink:", 20)
        c = self.show([reply, post("plain", "See you", 30)], [first, snacks])
        # What the page brought along for its replies is no message of the page.
        self.assertEqual([row["id"] for row in c.posts], ["reply", "plain"])
        self.assertEqual(self.row()["replyTo"], "Finn · Only after nine")
        self.assertEqual(self.row()["quotedPost"], "snacks")
        self.assertIn("Fine", self.words())
        self.assertNotIn("after nine", self.words())
        # Copying, editing and quoting it take the whole message.
        self.assertEqual(self.row()["message"], reply["message"])
        self.assertEqual(self.row()["mentionNames"], ["@finn"])
        self.assertEqual(self.row("plain")["replyTo"], "Mara · Eight tonight?")
        self.assertEqual(self.row("plain")["quotedPost"], "")
        c.users["finn"]["nickname"] = "Finnegan"
        c._people()
        self.assertEqual(self.row()["replyTo"], "Finnegan · Only after nine")

    def test_a_quote_is_not_hidden_when_nobody_here_wrote_it(self):
        first = post("root", "Eight tonight?", 0)
        snacks = post("snacks", "Only after nine", 10, user="finn")
        self.show([first, snacks, post("reply", "> Only after nine\n\nFine", 20)])
        self.assertEqual(self.row()["quotedPost"], "snacks")
        for change in (dict(snacks, message="Never", edit_at=1000030), dict(snacks, delete_at=1000040)):
            self.client.updatePost(change)
            self.assertEqual((self.row()["replyTo"], self.row()["quotedPost"]), ("", ""))
            self.assertIn("Only after nine", self.words())
            self.assertIn("Fine", self.words())

    def test_a_live_reply_and_one_with_other_words_first(self):
        self.show([post("root", "Eight tonight?", 0), post("snacks", "Only after nine", 10, user="finn")])
        self.client.updatePost(post("reply", "Really?\n\n> after nine", 20))
        self.assertEqual(self.row()["replyTo"], "Finn · after nine")
        self.assertIn("Really?", self.words())
        self.assertIn("after nine", self.words())
        # Only a quote, only an emoji below one, and a quoted picture address that must not load again.
        self.client.updatePost(post("bare", "> Only after nine", 30))
        self.assertEqual(
            (self.row("bare")["replyTo"], self.row("bare")["parts"]), ("Finn · Only after nine", [])
        )
        self.client.updatePost(post("emoji", "> Only after nine\n\n:tada:", 40))
        self.assertTrue(self.row("emoji")["largeEmoji"])
        gif = "![cat](https://media.giphy.com/media/abc/giphy.gif)"
        self.client.updatePost(post("gif", gif, 50, user="finn"))
        self.client.updatePost(post("lol", f"> {gif}\n\nlol", 60))
        self.assertEqual(self.row("lol")["replyTo"], "Finn · cat")
        self.assertTrue(self.row("gif")["inlineGifs"])
        self.assertFalse(self.row("lol")["inlineGifs"])

    def test_a_live_reply_in_an_older_thread_asks_for_the_thread_once(self):
        c = self.show([post("hello", "Hello", 5, root="hello")])
        self.assertFalse(self.asked)
        snacks = post("snacks", "Only after nine", 1, user="ulla")
        with patch.object(c, "req") as fetch:
            c.updatePost(post("reply", "> Only after nine\n\nFine", 20))
            c.updatePost(post("more", "Yes", 30))
            asked = [call.args for call in fetch.call_args_list if call.args[1].endswith("/thread")]
            self.assertEqual([args[:2] for args in asked], [("GET", "/posts/root/thread")])
            self.assertEqual(self.row()["replyTo"], "")
            thread = {"root": post("root", "Eight tonight?", 0), "snacks": snacks}
            asked[0][2]({"posts": thread}, "")
            self.assertEqual(self.row()["replyTo"], "Unknown · Only after nine")
            self.assertEqual(self.row("more")["replyTo"], "Mara · Eight tonight?")
            # Somebody who left the conversation is in no list of members.
            path, names, wanted = fetch.call_args.args[1:4]
            self.assertEqual((path, wanted), ("/users/ids", ["ulla"]))
            names([dict(id="ulla", username="ulla", nickname="Ulla")], "")
        self.assertEqual(self.row()["replyTo"], "Ulla · Only after nine")
        self.assertEqual([row["id"] for row in c.posts], ["hello", "reply", "more"])

    def test_nobody_is_named_while_there_may_be_more_of_the_thread(self):
        c = self.show([post("hello", "Hello", 5, root="hello")])
        with patch.object(c, "req") as fetch:
            c.updatePost(post("late", "ok, see you Friday then", 20))
            c.updatePost(post("reply", "> Friday\n\nFine", 30))
            asked = [call.args for call in fetch.call_args_list if call.args[1].endswith("/thread")]
            self.assertEqual([args[1] for args in asked], ["/posts/root/thread"])
            self.assertEqual(self.row()["replyTo"], "Friday")
            friday = post("friday", "Friday", 1, user="finn")
            asked[0][2]({"posts": {"root": post("root", "When?", 0), "friday": friday}}, "")
        self.assertEqual((self.row()["replyTo"], self.row()["quotedPost"]), ("Finn · Friday", "friday"))
        # A thread that began in front of the reader is all there.
        with patch.object(c, "req") as fetch:
            c.updatePost(post("new", "Pizza?", 40, root="new", user="finn"))
            c.updatePost(post("yes", "> Pizza?\n\nYes", 50, root="new"))
            self.assertFalse([call for call in fetch.call_args_list if call.args[1].endswith("/thread")])
        self.assertEqual(self.row("yes")["replyTo"], "Finn · Pizza?")

    def test_the_line_stays_when_the_conversation_is_opened_again(self):
        beyond = [post("root", "Eight tonight?", 0), post("snacks", "Only after nine", 10, user="finn")]
        c = self.show([post("reply", "> Only after nine\n\nFine", 20), post("plain", "Yes", 30)], beyond)
        c._online = c._fresh_page = True
        with patch.object(c, "req"):
            c.thread("root", "snacks")
            c.thread("")
        self.assertEqual(self.row()["replyTo"], "Finn · Only after nine")
        self.assertEqual(self.row("plain")["replyTo"], "Mara · Eight tonight?")

    def test_the_encrypted_history_asks_for_the_threads_again(self):
        c = self.client
        beyond = [post("root", "Eight tonight?", 0), post("snacks", "Only after nine", 10, user="finn")]
        self.login()
        c.history = History(c.site, c.myId, "ab" * 32)
        self.show([post("reply", "> Only after nine\n\nFine", 20)], beyond)
        self.assertEqual(self.row()["replyTo"], "Finn · Only after nine")
        with patch.object(c, "req") as fetch:
            c.selectChannel("town")
            page = next(call.args for call in fetch.call_args_list if "/posts?since=" in call.args[1])
            page[2]({"order": [], "posts": {}}, "")
            self.assertEqual(fetch.call_args.args[1], "/posts/root/thread")
            fetch.call_args.args[2]({"posts": {row["id"]: row for row in beyond}}, "")
        self.assertEqual(self.row()["replyTo"], "Finn · Only after nine")

    def test_a_late_page_does_not_bring_a_deleted_message_back(self):
        snacks = post("snacks", "Only after nine", 10, user="finn")
        c = self.show([post("reply", "> Only after nine\n\nFine", 20)], [snacks])
        with patch.object(c, "req") as fetch:
            c.load("reply")
            c.updatePost(dict(snacks, delete_at=1000050))
            self.assertEqual(self.row()["replyTo"], "")
            older = post("older", "Yes", 15)
            fetch.call_args_list[0].args[2](
                {"order": ["older"], "posts": {"older": older, "snacks": snacks}}, ""
            )
        self.assertEqual([row["id"] for row in c.posts], ["older", "reply"])
        self.assertEqual(self.row()["replyTo"], "")

    def test_odd_posts_beside_the_page_do_no_harm(self):
        beyond = [
            post("other", "Only after nine", 5, channel="elsewhere"),
            dict(post("number", "", 6), message=7, create_at=None),
            dict(post("list", "", 7), root_id=["root"]),
        ]
        self.show([post("reply", "> Only after nine\n\nFine", 20), post("plain", "Yes", 30)], beyond)
        self.assertEqual((self.row()["replyTo"], self.row("plain")["replyTo"]), ("", ""))
        self.assertIn("Only after nine", self.words())


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def test_quote_answer_and_go_to_the_quoted_message(self):
        def probe(win, client):
            win.showNormal()
            win.resize(1100, 800)
            win.requestActivate()
            client.demo()
            QTest.qWait(240)
            view = win.findChild(QObject, "timeline")
            box = win.findChild(QObject, "composer")

            def qml(code):
                expr = QQmlExpression(QQmlEngine.contextForObject(view), view, code)
                value, _ = expr.evaluate()
                self.assertFalse(expr.hasError(), expr.error().toString())
                return value

            root, long = "lounge2", "One\n\n  two " + "and more " * 60
            client._demoPosts["lounge"].append(
                dict(
                    id="long", root_id=root, channel_id="lounge", user_id="finn", message=long, create_at=0
                )
                | dict(create_at=client.posts[-1]["create_at"] + 1)
            )
            client.thread(root)
            QTest.qWait(150)
            qml("chat.quote('\\n Alpha \\n\\nbeta\\n')")
            self.assertEqual(box.property("text"), ">  Alpha\n>\n> beta\n\n")
            for typed, gap in (("Hm", "\n\n"), ("Hm\n", "\n"), ("Hm\n\n", "")):
                box.setProperty("text", typed)
                box.setProperty("cursorPosition", len(typed))
                qml("chat.quote('x')")
                self.assertEqual(box.property("text"), typed + gap + "> x\n\n")
            box.setProperty("text", "")
            qml(f"chat.quote({long!r})")
            qml("chat.append('Nine is fine')")
            qml("chat.submit()")
            QTest.qWait(150)
            reply = client.posts[-1]
            self.assertTrue(reply["message"].startswith("> One\n>\n>   two and"), reply["message"])
            self.assertTrue(reply["message"].endswith("\n\nNine is fine"))
            self.assertNotIn("replyTo", reply)
            client.thread("")
            QTest.qWait(400)
            label = f"""(function find(item) {{
                if (item.objectName === "replyTo-{reply["id"]}") return item
                for (const child of item.children) {{ const hit=find(child); if (hit) return hit }}
                return null
            }})(this.contentItem)"""
            self.assertTrue(qml(label + ".text").startswith("Finn Ross · One two and more"))
            self.assertEqual(qml(label + ".lineCount"), 3)
            point = qml(label + ".mapToItem(null,20,8)")
            QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, point.toPoint())
            QTest.qWait(200)
            self.assertEqual(client.rootId, root)
            self.assertEqual(qml("chat.linkedPost"), "long")

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)


if __name__ == "__main__":
    unittest.main()
