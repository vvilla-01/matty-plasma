"""Messages and answers made to stop Matty. Any member of a channel can write such a message."""

import json
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from matty.formatting import MAX_TEXT, Tables, card_words, decorate, markdown
from matty.server_json import LEVELS, loads

app = QApplication.instance() or QApplication([])


def table(columns, rows, end="\n"):
    return end.join(["a|" * columns, "-|" * columns, *["b|" * columns] * rows])


def attachments(*cards):
    return decorate(dict(id="p", props=dict(attachments=list(cards))), {}, set())["attachments"]


class StrangePosts(unittest.TestCase):
    def quick(self, text):
        begun = time.monotonic()
        html = markdown(text)
        self.assertLess(time.monotonic() - begun, 1, text[:40])
        return html

    def test_a_usual_table_is_shown_as_one(self):
        for end in ("\n", "\r\n", "\r"):
            html = markdown(table(5, 40, end) + end * 2 + "**after**")
            self.assertEqual(html.count("<tr"), 41)
            self.assertIn("font-weight", html)

    def test_a_table_that_would_stop_the_window_stays_text(self):
        for text in (
            table(2, 3500),
            table(1000, 20),
            table(3, 2500, "\r"),
            "\n".join("> * " + line for line in table(2, 1500).split("\n")),
            (table(4, 40) + "\n\n") * 20,
            table(8000, 0),
        ):
            html = self.quick(text)
            self.assertLessEqual(html.count("<td"), 1500)
        html = markdown("**before**\n\n" + table(2, 3000))
        self.assertNotIn("<table", html)
        self.assertIn("font-weight", html)

    def test_several_tables_share_one_limit(self):
        begun = time.monotonic()
        text = (table(5, 30) + "\n```\nx\n```\n") * 24
        parts = decorate(dict(id="p", message=text), {}, set())["parts"]
        self.assertLess(sum(part.get("html", "").count("<td") for part in parts), 1500)
        cards = attachments(*[dict(text=table(5, 100))] * 20)
        html = "".join(markdown(card["text"]) for card in cards)
        self.assertLess(html.count("<td"), 1500)
        card = attachments(
            dict(pretext=table(2, 200), text=table(2, 200), fields=[dict(value=table(2, 240))] * 33)
        )[0]
        texts = [card["pretext"], card["text"], *(field["value"] for field in card["fields"])]
        self.assertLess(sum(card_words(text).count("<td") for text in texts), 1500)
        self.assertLess(time.monotonic() - begun, 4)

    def test_code_keeps_its_lines(self):
        code = table(3, 900)
        part = decorate(dict(id="p", message=f"```\n{code}\n```"), {}, set())["parts"][0]
        self.assertEqual(part["code"], code)

    def test_only_the_line_under_the_titles_changes(self):
        limit = Tables()
        limit.cells = -1
        self.assertEqual(limit.limit("a|b\n-|-\nc|d"), "a|b\n-\\|-\nc|d")
        self.assertEqual(limit.limit("a - b | c"), "a - b | c")

    def test_long_and_repeated_marks_are_quick(self):
        for text in ("[" * 60000, "![" * 30000, "[a](" * 20000, ":" * 60000, "`" * 60000, "* " * 30000):
            self.quick(text)
            begun = time.monotonic()
            decorate(dict(id="p", message=text[:MAX_TEXT]), {}, set())
            self.assertLess(time.monotonic() - begun, 2, text[:10])
        self.assertIn("…", markdown("a " * MAX_TEXT))

    def test_other_types_in_a_message_leave_it_readable(self):
        for props in (
            7,
            [],
            "text",
            None,
            dict(attachments=5),
            dict(attachments=[None, 3, "x"]),
            dict(attachments={"0": {}}),
            dict(override_username=["x"], attachments=[]),
        ):
            row = decorate(dict(id="p", user_id="u", message="Hello", props=props), {}, set())
            self.assertIn("Hello", row["body"])
            self.assertEqual(row["attachments"], [])
            self.assertIsInstance(row["author"]["username"], str)
        for meta in (5, [], dict(reactions=3), dict(reactions=[{}, 1, dict(emoji_name=[], user_id={})])):
            row = decorate(dict(id="p", message="Hello", metadata=meta), {}, set())
            self.assertEqual((row["reacts"], row["files"]), ([], []))

    def test_a_card_cannot_ask_for_millions_of_rows(self):
        card = attachments(dict(fields=50_000_000, actions=50_000_000, text=5, title=None))[0]
        self.assertEqual((card["fields"], card["actions"], card["text"], card["title"]), ([], [], "5", ""))
        card = attachments(
            dict(
                fields=[dict(title="t", value={"a": 1})] * 5000,
                actions=[dict(id="a", options=9_000_000), *[dict(id="b", options=[{}] * 9000)] * 500],
                text="x" * 500_000,
            )
        )[0]
        self.assertEqual((len(card["fields"]), len(card["actions"])), (50, 25))
        self.assertEqual(card["actions"][0]["options"], [])
        self.assertEqual(len(card["actions"][1]["options"]), 200)
        self.assertLess(len(card["text"]), 40000)
        self.assertEqual(len(attachments(*[{}] * 900)), 20)
        card = attachments(dict(fields=[dict(title="t", value={"a": 1}), dict(value=None)]))[0]
        self.assertEqual([field["value"] for field in card["fields"]], ['{"a": 1}', ""])


class DeepAnswers(unittest.TestCase):
    def test_usual_answers_are_read(self):
        for value in ({}, [], 5, "x", None, {"a": [1, {"b": [None]}]}, [[]] * 1000):
            self.assertEqual(loads(json.dumps(value)), value)
        self.assertIsInstance(loads(b"[" * LEVELS + b"]" * LEVELS), list)

    def test_what_is_nested_too_deep_is_left_out(self):
        def levels(value):
            count = 0
            while type(value) in (dict, list) and value:
                value = value["a"] if type(value) is dict else value[0]
                count += 1
            return count + (type(value) in (dict, list))

        # A Mattermost server passes on up to 10000 levels.
        for depth in (LEVELS, LEVELS + 1, 900, 9990):
            for text in ("[" * depth + "]" * depth, '{"a":' * depth + "{}" + "}" * depth):
                page = loads('{"before": 1, "a": ' + text + ', "after": [2]}')
                self.assertEqual((page["before"], page["after"]), (1, [2]))
                self.assertEqual(levels(page), LEVELS)
        with self.assertRaises(ValueError):
            loads("[" * 2_000_000)

    def test_what_is_no_json_is_refused(self):
        for text in ("", "{", "[1,", "\x00", b"\xff\xfe\xfa"):
            with self.assertRaises(ValueError):
                loads(text)
