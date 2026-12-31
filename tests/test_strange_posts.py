"""Messages and answers made to stop Matty. Any member of a channel can write such a message."""

import json
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from matty.formatting import (
    _DRAWN,
    _KEY,
    _MARK,
    MAX_ITEMS,
    MAX_TEXT,
    Tables,
    card_parts,
    card_words,
    decorate,
    inline_markdown,
    markdown,
    one_line,
    plain_row,
    rich_parts,
)
from matty.server_json import LEVELS, loads

app = QApplication.instance() or QApplication([])
PICTURE = "![a](http://b.c/d.png)"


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

    def test_a_long_list_ends_as_text(self):
        for item in ("- a\n", "1. a\n", "2) a\n", "- a\n\n", "> - a\n", "-\ta\r\n"):
            items = MAX_ITEMS + 200
            html = markdown(item * items + "- **last**")
            self.assertEqual(html.count("<li"), MAX_ITEMS, item)
            self.assertIn("- <span", html[html.rindex("<li") :], item)
            self.assertIn("font-weight", html, item)
            self.assertLessEqual(card_words(item * items).count("<li"), MAX_ITEMS, item)

    def test_a_list_in_a_list_in_a_list(self):
        self.assertEqual(markdown("- - 1. a\n- b").count("<li"), 4)
        self.assertEqual(markdown("- + * " * 5 + "a").count("<li"), 15)
        self.assertLess(markdown("- + a\n" * 2500).count("<li"), MAX_ITEMS)
        for text in ("- + " * 4000, "1. 1) " * 2700 + "a", "- > " * 4000, "> - + " * 2700):
            html = markdown("- first\n\n" + text)
            self.assertEqual(html.count("<li"), 1, text[:9])
            self.assertLess(len(html), 3 * MAX_TEXT, text[:9])
        for rule in ("- " * 40, "* " * 40, "***", "- - -"):
            self.assertIn("<hr", markdown("a\n\n" + rule), rule)

    def test_several_lists_share_one_limit(self):
        text = "- a\n" * 900 + "\n```\n" + "- b\n" * 900 + "```\n"
        parts = decorate(dict(id="p", message=text * 2 + "- c\n" * 900), {}, set())["parts"]
        self.assertEqual(sum(part.get("html", "").count("<li") for part in parts), MAX_ITEMS)
        self.assertEqual(parts[1]["code"], ("- b\n" * 900).strip())
        cards = attachments(*[dict(text="- a\n" * 900)] * 4)
        self.assertEqual(sum(card_words(card["text"]).count("<li") for card in cards), MAX_ITEMS)

    def test_the_code_of_a_message_shares_one_limit_for_colors(self):
        def colored(*blocks, name="py"):
            text = "".join(f"```{name}\n{code}\n```\n" for code in blocks)
            parts = rich_parts(text, "", {})
            self.assertEqual([part["code"] for part in parts], [*blocks])
            return [part["syntax"] for part in parts]

        lines = ("a" * 99 + "\n") * 48 + "a"
        self.assertEqual(colored(lines, lines, lines), ["Python", "", ""])
        self.assertEqual(colored(lines, lines, "a" * 199, "a"), ["Python", "", "Python", ""])
        self.assertEqual(colored("a\n" * 199, "a\n" * 100, "a\n" * 99), ["Python", "", "Python"])
        for end in ("\n", "\r", "\r\n", "\u2029", "\ufdd0", "\ufdd1"):
            self.assertEqual(colored(f"a{end}" * 299 + "a", "a"), ["Python", ""], ascii(end))
            self.assertEqual(colored(f"a{end}" * 299 + f"a{end}a"), [""], ascii(end))
        self.assertEqual(colored("a" * 1000, "a" * 1001, "a\n" + "a" * 1000), ["Python", "", "Python"])
        self.assertEqual(colored("\U0001f600" * 500, "\U0001f600" * 501), ["Python", ""])
        # Code that has none anyway takes nothing from the others.
        text = f"```\n{lines}\n```\n```cobol\n{lines}\n```\n```Rust\n{lines}\n```\n```a.py\na\n```"
        parts = rich_parts(text, "", {})
        self.assertEqual([part["syntax"] for part in parts], ["", "", "Rust", ""])
        self.assertEqual([part["language"] for part in parts], ["", "cobol", "Rust", "a.py"])
        for name, known in (("JS", "JavaScript"), ("shell", "Bash"), ("c++", "C++"), ("C#", "C#")):
            self.assertEqual(colored("a", name=name), [known])

    def test_the_first_character_is_read_as_any_other(self):
        for first in ("\ufeff", "\ufffe", "\ufffe\u2d00\u2000", "\ud800", "\udc00"):
            for text in ("- a", "- a \U0001f600"):
                html = markdown(first + text)
                self.assertNotIn("<li", html, ascii(first + text))
                self.assertIn(text, html)
        self.assertIn("&#649\ufffd78;", markdown("&#649\ud80078;").replace("&amp;", "&"))

    def test_only_a_picture_has_the_number_of_one(self):
        link = 'href="http://b.c/d.png"'
        for mark, drawn in (
            ("\ufdd2", "\ufdd3"),
            ("&#64978;", "&#64979;"),
            ("&#xFDD2;", "&#Xfdd3;"),
            ("&#x00fdd2;", "&#x00fdd3;"),
            ("&#9979904;", "&#9980928;"),
            ("&#649\ud80078;", "&#649\ud80079;"),
        ):
            for number in ("0", "5"):
                for text in (
                    f"{mark}{number}{mark} {PICTURE}",
                    f"[{mark}{number}{mark}](matty:picture{number}) {PICTURE}",
                    f"\\[{mark}{number}{mark}\\](matty:picture{number}) {PICTURE}",
                ):
                    for html in (markdown(text), inline_markdown(text), card_words(text)):
                        self.assertEqual(html.count(link), 1, ascii(text))
                    self.assertIn(number, one_line(text))
                    self.assertTrue(one_line(text).endswith(" a"), ascii(text))
                    row = decorate(
                        dict(id="p", message=text, props=dict(attachments=[dict(text=text)])), {}, set()
                    )
                    self.assertEqual(row["links"].count("http://b.c/d.png"), 1)
            parts = card_parts(f"{drawn}0 0 0 5{drawn}\n\n{PICTURE}")
            self.assertEqual(sum(len(part.get("pictures", ())) for part in parts), 1, drawn)

    def test_a_number_without_a_picture_stays_as_it_is(self):
        for number in ("1", "99999", "7" * 900):
            for text in (
                f"[{_MARK}{number}{_MARK}](matty:picture{number})",
                f"`[{_MARK}{number}{_MARK}](matty:picture{number})`",
            ):
                for read in (markdown, inline_markdown, one_line, card_words):
                    self.assertIn(number, read(f"{text} {PICTURE}"))
        parts = card_parts(f"{_DRAWN}0 1 99999{_DRAWN}\n\n{PICTURE}")
        self.assertEqual([len(part["pictures"]) for part in parts], [1, 1])

    def test_pictures_side_by_side_have_a_link_each(self):
        first, second = PICTURE.replace("a", "first", 1), "![second](http://b.c/e.png)"
        for text in (first + second, f"[{first}](http://b.c/d.png)[{second}](http://b.c/e.png)"):
            for read in (markdown, inline_markdown, card_words):
                self.assertRegex(read(text), r'"http://b.c/d.png".*>first<.*"http://b.c/e.png".*>second<')
        for text in (first + second, f"- {first}{second}", f"[\\{first}", f"[b {first}](http://b.c)"):
            for read in (markdown, inline_markdown, one_line, card_words, card_parts):
                shown = str(read(text))
                self.assertIn("first", shown, text)
                self.assertNotIn(_KEY, shown, text)

    def test_a_message_that_fails_is_shown_as_it_was_written(self):
        text = "*a* < b\n\n  <b>c</b>"
        row = plain_row(dict(id="p", user_id="u", message=text, props=7, metadata=5), {}, {"p"})
        self.assertEqual((row["message"], row["saved"]), (text, True))
        [part] = row["parts"]
        self.assertIn("*a* &lt; b\n\n  &lt;b&gt;c", part["html"])
        for message in ("", None, 5):
            row = plain_row(dict(id="p", message=message), {}, set())
            self.assertIn("cannot be shown", row["parts"][0]["html"])
        row = plain_row(dict(id="p", message="a", user_id=["u"], channel_id={}, root_id=5), {}, set())
        self.assertEqual((row["user_id"], row["channel_id"], row["root_id"]), ("", "", ""))
        self.assertIn("a", row["parts"][0]["html"])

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
