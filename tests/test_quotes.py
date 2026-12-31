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
from matty.quotes import Quotes, _find, _key, excerpt, split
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

    def test_nobody_is_named_for_words_that_are_not_quite_theirs(self):
        root = post("root", "I took the money from the register", 0, user="mia")
        one = post("one", "> I took the money from the register\n\nI see.", 10, user="finn")
        two = post("two", "My therapist is now here, near this place", 20, user="ana")
        for quote, wanted in (
            # What the message quotes and its answer, selected together: with all of the marks, with
            # none and with some.
            ("> > I took the money from the register\n>\n> I see.", ("one", True)),
            ("> I took the money from the register\n> I see.", ("one", False)),
            ("> > I took the money\n> from the register\n> I see.", ("one", False)),
            ("> from the register\n> I see.", ("one", False)),
            ("> > from the register\n>\n> I see.", ("one", True)),
            # The same letters, with other spaces between them.
            ("> My the rapist is now here", ("two", False)),
            ("> My therapist is nowhere, near this", ("two", False)),
            ("> y therapist is now here, ne", ("two", True)),
            ("> therapist is **now** here", ("two", True)),
        ):
            with self.subTest(quote=quote):
                self.assertEqual(self.source(quote, root, one, two), wanted)
        stars = post("stars", "***", 0)
        self.assertEqual(self.source("> ***\n\nWhy?", stars), ("stars", True))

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
        # The other one was changed since: he did not say the opposite. Nor in a part of it.
        changed = dict(less, message="x is 5")
        self.assertEqual(self.source("> x < 5\n\nNo", more, changed), ("more", False))
        self.assertEqual(self.source("> **x** > 5\n\nNo", more, less), ("more", True))
        price = post("price", "Buy when the price > 5, please", 0, user="finn")
        low = post("low", "Or the price < 5?", 10)
        self.assertEqual(self.source("> price > 5\n\nNo", price), ("price", True))
        self.assertEqual(self.source("> price < 5\n\nNo", price), ("price", False))
        self.assertEqual(self.source("> price < 5\n\nNo", price, low), ("low", True))
        # The marks of quotes in the quote are none.
        self.assertEqual(self.source("> > > the price > 5", price), ("price", True))
        # One who quotes the other and says the opposite is no second writer, nor the only one once
        # the other is gone.
        opposite = post("opposite", "> x < 5\n\nx > 5", 20, user="finn")
        self.assertEqual(self.source("> x < 5\n\nYes", less, opposite), ("less", True))
        self.assertEqual(self.source("> x < 5\n\nYes", changed, opposite), ("opposite", False))
        only, no = dict(less, message="Only if x < 5"), dict(less, message="No, x < 5")
        opposite["message"] = "> Only if x < 5\n\nNo, x > 5!"
        self.assertEqual(self.source("> x < 5\n\nYes", only, opposite), ("less", True))
        # A part with the right one comes before the whole of another.
        self.assertEqual(self.source("> x < 5\n\nYes", more, no), ("less", True))
        three, heart = post("three", "3", 0, user="finn"), post("heart", "<3", 10)
        self.assertEqual(self.source("> 3\n\nGreat", three, heart), ("three", True))
        self.assertEqual(self.source("> <3\n\nGreat", three, heart), ("heart", True))
        # An address in < and > is shown without them.
        link = post("link", "See <https://e.org/a_b> first", 0)
        for quoted in ("[https://e.org/a_b](https://e.org/a_b)", "<https://e.org/a_b>"):
            self.assertEqual(self.source(f"> See {quoted}\n\nOK", link), ("link", True))
        for address in ("HTTPS://e.org/a_b", "ftp://e.org", "www.e.org", "www2.e.org/a", "ana@e.org"):
            link = post("link", f"Ana <{address}> asked", 0)
            for quoted in (address, f"[{address}](mailto:{address})", f"<{address}>"):
                self.assertEqual(self.source(f"> Ana {quoted}\n\nOK", link), ("link", True))
        for text in ("<@ana>", "<ana@>", "<a b@c>", "<b@c", "<www.>", "<e.org>"):
            self.assertEqual(_key(text).split()[0], "<")
        # Much of it.
        rows = [f"<item>{n}</item>" for n in range(40)]
        code = post("code", "\n".join(["```", *rows, "```"]), 0)
        quoted = "\n".join("> " + row for row in rows[:30])
        self.assertEqual(self.source(quoted + "\n\nOK", code), ("code", True))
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
        # Somebody selected them, and got the marks of the browser: those the other one wrote.
        for one, two in (
            ("*so*", "_so_"),
            ("- pizza", "pizza"),
            ("**ok**", "ok"),
            ("👍", ":+1:"),
            ("see [this](https://e.org)", "see this"),
        ):
            with self.subTest(one=one):
                a, b = post("a", one, 0, user="finn"), post("b", two, 10)
                self.assertEqual(self.source("> " + one, a, b), ("a", False))
                self.assertEqual(self.source("> " + two, a, b), ("b", False))
                self.assertEqual(self.source("> " + two, dict(a, user_id="mara"), b), ("b", True))

    def test_a_part_is_looked_for_in_the_newest_messages_only(self):
        one = post("one", "It starts after nine", 0, user="finn")
        more = [post(f"m{n:02}", "Only words. " * 1300, 1 + n) for n in range(20)]
        self.assertEqual(self.source("> after nine", one, *more[:10]), ("one", True))
        self.assertEqual(self.source("> after nine", one, *more), (None, False))
        # The whole of one is found wherever it is.
        self.assertEqual(self.source("> It starts _after_ nine", one, *more), ("one", True))
        # Somebody further back may have written the same.
        self.assertEqual(self.source("> Only words", one, *more), ("m19", False))

    def test_only_what_changed_before_a_reply_is_looked_up_again(self):
        one, reply = (
            post("one", "Only after nine", 10, user="finn"),
            post("reply", "> Only after nine", 100),
        )
        quotes = Quotes()

        def found(*posts):
            quotes.read(posts)
            post, certain, *_ = quotes.source(reply)
            return post and post["id"], certain

        with patch("matty.quotes._find", side_effect=_find) as find:
            self.assertEqual(found(one, reply), ("one", True))
            self.assertEqual(found(one, reply, post("later", "Only after nine", 200)), ("one", True))
            self.assertEqual(find.call_count, 1)
            self.assertEqual(found(one, reply, post("two", "Only after nine", 50)), ("two", False))
            self.assertEqual(found(dict(one, message="Only after ten"), reply), (None, False))
            self.assertEqual(found(one, reply), ("one", True))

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

    def quick(self, posts, limits=(3, 0.2)):
        quotes = Quotes()
        for limit in limits:
            start = perf_counter()
            quotes.read(posts)
            for row in posts[1:]:
                quotes.source(row)
            self.assertLess(perf_counter() - start, limit, posts[1]["message"][:20])
            posts.append(post("new", "> tonight\n\nYes", 1000))

    def test_a_thread_full_of_long_messages(self):
        for part in ("一", "a ", "so many words "):
            text = (part * 16000)[:7900]
            self.quick(
                [post("root", "Eight tonight?", 0)]
                + [
                    post(f"p{n}", f"> {text}b{text[:2000]}\nabc\n\n{text[:6000]}{n}", n)
                    for n in range(1, 100)
                ]
            )
        # A search takes long where nearly everything fits, all the way.
        for part, size in ((" a", 1240), ("a", 2480), ("a", 1000)):
            text = part * size
            for quote in (
                part * 240 + " < aa <" + part * 8,
                part * 124 + " <" + part * 124,
                part * 45 + "<b",
            ):
                self.quick(
                    [post("root", "Eight tonight?", 0)]
                    + [post(f"p{n}", text + f"\n\n> {text}" * (n % 2), n) for n in range(1, 200)]
                    + [post(f"r{n}", f"> {quote}\n\n{n}", 200 + n) for n in range(100)]
                )
        # The same words, and marks that are no words.
        for marks in ("*", "<>", "<", ">"):
            text = "ok" + (marks * 16000)[:16000]
            nearly = "> ok" + marks * 48 + ("<" if marks != "<" else ">") + marks * 49
            for replies in (["> ok"], [f"> {text}", f"> ok{text[8000:]}<<"], [nearly]):
                self.quick(
                    [post("root", "ok", 0)]
                    + [post(f"p{n}", text, n) for n in range(1, 200)]
                    + [post(f"r{n}", f"{replies[n % len(replies)]}\n\n{n}", 200 + n) for n in range(100)]
                )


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

    def test_a_reply_is_shown_without_the_words_above_it(self):
        with patch("matty.client.excerpt", side_effect=IndexError):
            self.show(
                [post("root", "Eight tonight?", 0), post("reply", "Yes", 20), post("plain", "See you", 30)]
            )
        self.assertEqual([row["id"] for row in self.client.posts], ["root", "reply", "plain"])
        self.assertEqual((self.row()["replyTo"], self.row()["quotedPost"]), ("", ""))
        self.assertIn("Yes", self.words())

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

    def threads(self, fetch):
        return [call.args for call in fetch.call_args_list if call.args[1].endswith("/thread")]

    def test_a_change_to_a_message_before_the_list_does_not_add_it(self):
        c = self.show([post("hello", "Hello", 5, root="hello")])
        first = post("root", "When?", 0, edit_at=1000010, update_at=1000010)
        with patch.object(c, "req") as fetch:
            c.receive("post_edited", {"post": first})
            c.updatePost(post("late", "ok, see you Friday then", 20))
            self.assertFalse(self.threads(fetch))
            c.updatePost(post("reply", "> Friday\n\nFine", 30))
            self.assertEqual([row["id"] for row in c.posts], ["hello", "late", "reply"])
            self.assertEqual(
                (self.row()["replyTo"], self.row("late")["replyTo"]), ("Friday", "Mara · When?")
            )
            (thread,) = self.threads(fetch)
            # An answer from before the change.
            old = {"root": post("root", "Wen?", 0), "friday": post("friday", "Friday", 1, user="finn")}
            thread[2]({"posts": old}, "")
            self.assertEqual(
                (self.row()["replyTo"], self.row("late")["replyTo"]), ("Finn · Friday", "Mara · When?")
            )
            c.load("hello")
            c.receive("post_edited", {"post": dict(first, message="When, then?", update_at=1000040)})
            fetch.call_args.args[2]({"order": ["friday", "root"], "posts": old}, "")
        self.assertEqual([row["id"] for row in c.posts], ["root", "friday", "hello", "late", "reply"])
        self.assertEqual(
            (self.row("root")["message"], self.row("late")["replyTo"]),
            ("When, then?", "Mara · When, then?"),
        )

    def test_a_change_to_an_old_message_waits_for_the_first_page(self):
        c = self.show([post("hello", "Hello", 5, root="hello")])
        old = post("root", "0 votes", 0, update_at=1000000)
        pinned = dict(old, message="1 vote", update_at=1000020, participants=None)
        for inside in (False, True):
            with self.subTest(inside=inside), patch.object(c, "req") as fetch:
                c._recent_pages.clear()
                c._fresh_page = False
                c.selectChannel("town")
                page = next(call.args for call in fetch.call_args_list if "/posts?" in call.args[1])
                c.receive("post_edited", {"post": pinned})
                self.assertFalse(c.posts)
                c.receive("posted", {"post": post(f"new{inside}", "Yes", 30, update_at=1000040)})
                rows = [post("late", "ok, see you Friday then", 10), *([old] if inside else [])]
                page[2](
                    {"order": [row["id"] for row in rows], "posts": {row["id"]: row for row in rows}}, ""
                )
                self.assertEqual(
                    [row["id"] for row in c.posts], ["root"] * inside + ["late", f"new{inside}"]
                )
                self.assertEqual(self.row("late")["replyTo"], "Mara · 1 vote" if inside else "")
                self.assertEqual(sum("/posts?" in call.args[1] for call in fetch.call_args_list), 1)
        self.assertEqual(self.row("root")["message"], "1 vote")
        # A page that is newer than the change counts, and what only a page tells stays.
        for later, wanted in ((1000060, "2 votes"), (1000010, "1 vote")):
            with self.subTest(later=later), patch.object(c, "req") as fetch:
                c._recent_pages.clear()
                c._fresh_page = False
                c.selectChannel("town")
                c.receive("post_edited", {"post": pinned})
                row = dict(old, message="2 votes", update_at=later, participants=[{"id": "finn"}])
                page = next(call.args for call in fetch.call_args_list if "/posts?" in call.args[1])
                page[2]({"order": ["root"], "posts": {"root": row}}, "")
                self.assertEqual(self.row("root")["message"], wanted)
                self.assertEqual(c.raw["root"]["participants"], [{"id": "finn"}])
        # Also when that page did not come.
        with patch.object(c, "req") as fetch:
            c._recent_pages.clear()
            c._fresh_page = False
            c.selectChannel("town")
            fetch.call_args.args[2](None, "Bad gateway", 502)
            c.receive("post_edited", {"post": pinned})
            self.assertFalse(c.posts)
            c.receive("posted", {"post": post("friday", "Friday", 30, user="finn")})
            c.receive("posted", {"post": post("reply", "> Friday\n\nGood", 40)})
            self.assertEqual([row["id"] for row in c.posts], ["friday", "reply"])
            self.assertEqual(self.row()["replyTo"], "Friday")
            self.assertEqual(len(self.threads(fetch)), 1)

    def test_an_older_version_does_not_replace_a_newer_one(self):
        c = self.show([post("hello", "Hello", 5, root="hello")])
        c.receive("post_edited", {"post": post("new", "Freitag (Friday)", 10, update_at=1000012)})
        c.receive("posted", {"post": post("new", "Freitag", 10, update_at=1000010)})
        self.assertEqual(self.row("new")["message"], "Freitag (Friday)")
        c.receive("post_deleted", {"post": post("new", "Freitag", 10, update_at=1000010)})
        self.assertEqual([row["id"] for row in c.posts], ["hello"])
        # The reader's own is no longer on its way then. Nor is it lost in an empty conversation.
        for rows in (["hello"], []):
            with self.subTest(rows=rows), patch.object(c, "req"):
                c.raw = {pid: row for pid, row in c.raw.items() if pid in rows}
                c._render()
                c.send("Freitag", "")
                (item,) = c.outbox.items.values()
                pid = f"own{len(rows)}"
                own = post(pid, "Freitag (Friday)", 20, root=pid, user=c.myId, update_at=1000022)
                c.receive("post_edited", {"post": own})
                self.assertEqual(len(c.posts), len(rows) + 2)
                late = dict(own, message="Freitag", update_at=1000020, pending_post_id=item.key)
                c.receive("posted", {"post": late})
                self.assertEqual([row["id"] for row in c.posts], [*rows, own["id"]])
                self.assertEqual(self.row(own["id"])["message"], "Freitag (Friday)")

    def test_messages_from_before_the_first_login_of_the_socket(self):
        first, friday = post("root", "When?", 0), post("friday", "Friday", 10, user="finn")
        c = self.show([first, friday])
        c._online = c._synced = False
        with patch.object(c, "req") as fetch:
            c.updatePost(post("mine", "> Only after nine\n\nFine", 15, root="other"))
            c._connection(True)
            # The answer that is on its way may be too old.
            self.assertEqual([args[1] for args in self.threads(fetch)], ["/posts/other/thread"] * 2)
            c.updatePost(post("reply", "> Friday\n\nGood", 40))
            self.assertEqual(self.row()["replyTo"], "Friday")
            missed = post("missed", "Friday", 30, user="ulla")
            self.threads(fetch)[-1][2]({"posts": {row["id"]: row for row in (first, friday, missed)}}, "")
            self.assertEqual((self.row()["replyTo"], self.row()["quotedPost"]), ("Friday", "missed"))
            self.assertFalse(any("/posts?" in call.args[1] for call in fetch.call_args_list))

    def test_nobody_is_named_for_what_was_written_after_a_lost_connection(self):
        first, friday = post("root", "When?", 0), post("friday", "Friday", 10, user="finn")
        for history in (False, True):
            with self.subTest(history=history):
                c = self.client
                self.login()
                c.history = History(c.site, c.myId, "ab" * 32) if history else None
                c = self.show([first, friday, post("before", "> Friday\n\nFine", 20)])
                with patch.object(c, "req") as fetch:
                    c._connection(False)
                    c._connection(True)
                    page = next(call.args for call in fetch.call_args_list if "/posts?" in call.args[1])
                    c.updatePost(post("reply", "> Friday\n\nGood", 40))
                    c.updatePost(post("plain", "Yes", 50))
                    self.assertEqual(self.row("before")["replyTo"], "Finn · Friday")
                    self.assertEqual(
                        (self.row()["replyTo"], self.row("plain")["replyTo"]), ("Friday", "Mara · When?")
                    )
                    self.assertFalse(self.threads(fetch))
                    page[2](None, "Timed out", 0)
                    self.assertEqual(self.row()["replyTo"], "Friday")
                    (thread,) = self.threads(fetch)
                    missed = post("missed", "Friday", 30, user="ulla")
                    thread[2]({"posts": {row["id"]: row for row in (first, friday, missed)}}, "")
                    self.assertEqual(
                        (self.row()["replyTo"], self.row()["quotedPost"]), ("Friday", "missed")
                    )
                    # Nothing is missing once the page came.
                    c.load()
                    rows = [
                        first,
                        friday,
                        post("before", "> Friday\n\nFine", 20),
                        post("reply", "> Friday\n\nGood", 40),
                    ]
                    fetch.call_args.args[2](
                        {"order": [row["id"] for row in rows], "posts": {row["id"]: row for row in rows}},
                        "",
                    )
                    self.assertEqual(self.row("before")["replyTo"], "Finn · Friday")
                    c.updatePost(post("new", "> When?\n\nSoon", 60))
                    self.assertEqual(self.row("new")["replyTo"], "Mara · When?")
                    self.assertEqual(len(self.threads(fetch)), 1)

    def test_a_gap_is_kept_with_the_encrypted_history(self):
        c = self.client
        self.login()
        c.history = History(c.site, c.myId, "ab" * 32)
        first, friday = post("root", "When?", 0), post("friday", "Friday", 10, user="finn")
        self.show([first, friday, post("gone", "Hm", 15), post("before", "> Friday\n\nFine", 20)])
        with patch.object(c, "req") as fetch:
            c._connection(False)
            c.updatePost(post("reply", "> Friday\n\nGood", 40))
            c.selectChannel("elsewhere")
            # Written anew when somebody deletes a message in it.
            c.updatePost(post("gone", "Hm", 15, delete_at=1000050))
            for _ in range(2):
                c.selectChannel("town")
                self.assertEqual([row["id"] for row in c.posts], ["root", "friday", "before", "reply"])
                self.assertEqual(self.row("before")["replyTo"], "Finn · Friday")
                self.assertEqual(self.row()["replyTo"], "Friday")
            fetch.call_args.args[2]({"order": [], "posts": {}}, "")
            self.assertEqual(self.row()["replyTo"], "Finn · Friday")
            c.selectChannel("town")
            self.assertEqual(self.row()["replyTo"], "Finn · Friday")

    def test_a_thread_asked_for_before_the_connection_was_lost_is_too_old(self):
        c = self.show([post("hello", "Hello", 5, root="hello")])
        old = {"root": post("root", "When?", 0), "friday": post("friday", "Friday", 1, user="finn")}
        with patch.object(c, "req") as fetch:
            c.updatePost(post("reply", "> Friday\n\nFine", 30))
            c._connection(False)
            c.load()
            fetch.call_args.args[2](None, "Bad gateway", 502)
            first, second = self.threads(fetch)
            first[2]({"posts": old}, "")
            self.assertEqual(self.row()["replyTo"], "")
            missed = post("missed", "Friday", 20, user="ulla")
            second[2]({"posts": {**old, "missed": missed}}, "")
            self.assertEqual((self.row()["replyTo"], self.row()["quotedPost"]), ("Friday", "missed"))

    def test_a_thread_that_did_not_come_is_asked_for_again(self):
        c = self.show([post("hello", "Hello", 5, root="hello")])
        with patch.object(c, "req") as fetch:
            for at, status in ((20, 0), (30, 429), (40, 502), (50, 404)):
                c.updatePost(post(f"reply{at}", "> Only after nine\n\nFine", at))
                self.assertEqual(len(self.threads(fetch)), at // 10 - 1)
                self.threads(fetch)[-1][2](None, "Not now", status)
            c.updatePost(post("reply60", "Fine", 60))
            self.assertEqual(len(self.threads(fetch)), 4)

    def test_every_thread_is_asked_for_in_turn(self):
        c = self.show([post("hello", "Hello", 5, root="hello")])
        with patch.object(c, "req") as fetch:
            c.load("hello")
            page = fetch.call_args.args[2]
            for n in range(30):
                c.updatePost(post(f"reply{n}", "> Only after nine\n\nFine", 20 + n, root=f"root{n}"))
            self.assertFalse(self.threads(fetch))
            # They wait for the older page, which does not come.
            page(None, "Timed out", 504)
            self.assertEqual(len(self.threads(fetch)), 20)
            for n, (_, path, got) in enumerate(self.threads(fetch)):
                root = path.split("/")[2]
                got({"posts": {root: post(root, "Only after nine", 1, root=root, user="finn")}}, "")
                self.assertEqual(len(self.threads(fetch)), 20 if n < 19 else 30)
            for *_, got in self.threads(fetch)[20:]:
                got(None, "Not now", 503)
            self.assertEqual(len(self.threads(fetch)), 30)
            # A server that has enough to do is not asked for the others at once.
            for n in range(30, 60):
                c.updatePost(post(f"reply{n}", "> Only after nine\n\nFine", 20 + n, root=f"root{n}"))
            waiting = self.threads(fetch)[30:]
            self.assertEqual(len(waiting), 20)
            for *_, got in waiting:
                got(None, "Not now", 429)
            self.assertEqual(len(self.threads(fetch)), 50)
            # One that fails by itself does not keep the rest away.
            c.updatePost(post("reply60", "> Only after nine\n\nFine", 90, root="root60"))
            waiting = self.threads(fetch)[50:]
            self.assertEqual(len(waiting), 20)
            for n, (*_, got) in enumerate(waiting):
                got(*((None, "Not now", 502) if n == 5 else ({"posts": {}}, "")))
            self.assertGreater(len(self.threads(fetch)), 70)
        self.assertEqual(sum(row.get("replyTo") == "Finn · Only after nine" for row in c.posts), 20)

    def test_a_remembered_page_keeps_what_its_threads_need(self):
        beyond = [post("root", "When?", 0), post("friday", "Friday", 1, user="finn")]
        c = self.show([post("first", "Hm", 5)], beyond)
        with patch.object(c, "req"):
            c.updatePost(post("live", "Friday", 10))
            for n in range(100):
                c.updatePost(post(f"m{n}", "Hello", 20 + n, root=f"m{n}"))
            c.updatePost(post("reply", "> Friday\n\nFine", 200))
            self.assertEqual(self.row()["replyTo"], "Friday")
            c._online = c._fresh_page = True
            c.thread("root")
            c.thread("")
            self.assertEqual(len(c.posts), 100)
            self.assertEqual(self.row()["replyTo"], "Friday")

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
            rows = (
                post("older", "Yes", 15),
                snacks,
                post("start", "Pizza?", 7, root="start"),
                post("yes", "Yes!", 8, root="start"),
            )
            c.updatePost(dict(rows[2], delete_at=1000050))
            fetch.call_args_list[0].args[2](
                {"order": [row["id"] for row in rows], "posts": {row["id"]: row for row in rows}}, ""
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
