"""Cards in a message, such as an announcement of Matty Plugin: their pictures, links and columns."""

import os
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QBuffer, QMetaObject, QObject, Qt, QTimer
from PySide6.QtGui import QImage
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_chat_gifs import SITE, Client, Transport

from matty.__main__ import _window
from matty.config import Config
from matty.formatting import CARD_PICTURES, MAX_TEXT, card_parts, card_words, decorate, markdown, one_line
from matty.media import Media

app = QApplication.instance() or QApplication([])

OWN = SITE + "/plugins/ceo.villa.matty/static/announce/6d6174747900000"
PHONE = "https://example.org/phone"
DESK = "https://example.org/desk"
AD = f"""![Matty on a phone]({OWN}1)

Free for *everybody*.

[![Get it for Android]({OWN}2 =300x83)]({PHONE}) [![Get it for Linux]({OWN}3 =300x83 "Now")]({DESK} "There")"""


def picture(name, url, link="", width=0, height=0):
    return dict(name=name, url=url, link=link, width=width, height=height)


def links(**card):
    return decorate(dict(id="p", props=dict(attachments=[card])), {}, set())["links"]


class CardText(unittest.TestCase):
    def test_pictures_on_lines_of_their_own_are_drawn_in_their_place(self):
        hero, words, buttons = card_parts(AD)
        self.assertEqual(hero["pictures"], [picture("Matty on a phone", OWN + "1")])
        self.assertIn("everybody", words["html"])
        self.assertEqual(
            buttons["pictures"],
            [
                picture("Get it for Android", OWN + "2", PHONE, 300, 83),
                picture("Get it for Linux", OWN + "3", DESK, 300, 83),
            ],
        )

    def test_sizes_as_mattermost_writes_them(self):
        for size, wanted in (("", (0, 0)), (" =20", (20, 0)), (" =20x30", (20, 30)), (" =x30", (0, 30))):
            for title in ("", ' "A title"', " 'x'", " (x)"):
                [part] = card_parts(f"![]({OWN}1{size}{title})")
                self.assertEqual(part["pictures"], [picture("Image", OWN + "1", "", *wanted)])

    def test_everything_else_stays_text(self):
        for text in (
            f"Look: ![a]({OWN}1)",
            f"![a]({OWN}1) and so on",
            f"```\n![a]({OWN}1)\n```",
            f"    ![a]({OWN}1)",
            f"\t![a]({OWN}1)",
            f"- ![a]({OWN}1)",
            f"![a]({OWN}1 =axb)",
            "[a](https://example.org)",
        ):
            self.assertEqual([list(part) for part in card_parts(text)], [["html"]], text)
        # Nothing is loaded from this computer.
        for text in ("![a](file:///etc/passwd)", "![a](javascript:alert)"):
            self.assertFalse(card_parts(text))
        self.assertFalse(card_parts(""))
        self.assertFalse(card_parts("\n\n"))

    def test_a_picture_in_a_link_is_read_as_that_link(self):
        html = markdown(f"See [![the shop]({OWN}2 =300x83)]({PHONE}) today")
        self.assertIn(f'href="{PHONE}"', html)
        self.assertIn("the shop", html)
        for left in ("announce", "=300", "](", "<img"):
            self.assertNotIn(left, html)
        self.assertIn(f'href="{OWN}1"', markdown(f"See ![a]({OWN}1 =300) today"))

    def test_only_so_many_are_drawn(self):
        parts = card_parts(f"![a]({OWN}1)\n" * 500)
        self.assertEqual(sum(len(part.get("pictures", [])) for part in parts), CARD_PICTURES)
        self.assertEqual(len(parts), CARD_PICTURES + 1)
        # A line is drawn whole or stays text, so nothing in it goes missing.
        [part] = card_parts(f"[![badge]({OWN}1)]({PHONE}) " * (CARD_PICTURES + 5))
        self.assertEqual(part["html"].count(PHONE), CARD_PICTURES + 5)

    def test_the_cards_of_a_message_share_the_limit(self):
        cards = [dict(text=f"![a]({OWN}1)\n" * 8)] * 20
        row = decorate(dict(id="p", props=dict(attachments=cards)), {}, set())
        drawn = [
            sum(len(part.get("pictures", [])) for part in card_parts(card["text"], card["room"]))
            for card in row["attachments"]
        ]
        self.assertEqual(drawn, [8, 8, 4] + [0] * 17)

    def test_code_stays_as_it_was_written(self):
        button = f"[![Get it]({OWN}2 =300x83)]({PHONE})"
        for text in (f"Write `{button}` for a button", f"Write ``{button}``", f"`![a]({OWN}1 =30)`"):
            for html in (markdown(text), card_parts(text)[0]["html"]):
                self.assertIn("](", html, text)
                self.assertIn("=30", html, text)
        # Also in a fence that nobody closed, such as a log that was cut off.
        [part] = card_parts(f"```\nfoo\n![a]({OWN}1)\nbar")
        self.assertIn("bar", part["html"])

    def test_what_looks_like_code_and_is_not_hides_no_picture(self):
        for text in (
            f"- Here`s the plan: ![the plan]({OWN}1)\n- Don`t forget lunch",
            f"# What`s new\n![the plan]({OWN}1 =30) now\nIt`s ready",
            f"\\`![the plan]({OWN}1)\\`",
        ):
            for html in (markdown(text), card_words(text)):
                self.assertRegex(html, f'href="{OWN}1"[^>]*>(<[^>]*>)*the plan<', text)
        # And what does not look like code stays as it was written.
        for text in (
            f"```\ncode\n\n![a]({OWN}1 =300)\n```",
            f"~~~\n![a]({OWN}1 =300)",
            f"    ![a]({OWN}1 =300)",
        ):
            for html in (markdown(text), card_words(text)):
                self.assertIn(f"![a]({OWN}1 =300)", html, text)

    def test_the_words_of_a_picture_are_only_words(self):
        name = "@bob :smile: **<b>** & #tag"
        [part] = card_parts(f"![{name}]({OWN}1)")
        self.assertEqual(part["pictures"][0]["name"], name)
        html = markdown(f"See ![{name}]({OWN}1?a=1&b=2)")
        self.assertIn("@bob :smile: **&lt;b&gt;** &amp; #tag</span></a>", html)
        self.assertIn(f'href="{OWN}1?a=1&amp;b=2"', html)
        self.assertEqual(
            one_line(f"See ![{name}]({OWN}1) and `![a]({OWN}2)`"), f"See {name} and ![a]({OWN}2)"
        )

    def test_what_looks_like_a_reference_and_is_none_stays(self):
        [part] = card_parts(f"[build-42]: failed ![status]({OWN}1)")
        self.assertIn("[build-42]: failed", part["html"])
        above, _, below = card_parts(f"[web-01]: CPU above 90%\n![graph]({OWN}1)\n[^1]: in the last hour")
        self.assertIn("CPU above", above["html"])
        self.assertIn("in the last hour", below["html"])

    def test_pieces_around_a_picture_know_the_links_of_each_other(self):
        text = f"See [the docs][1].\n\n![chart]({OWN}1)\n\nAnd [more][2].\n\n[1]: {PHONE}\n[2]: {DESK}"
        before, _, after = card_parts(text)
        self.assertIn(f'href="{PHONE}"', before["html"])
        self.assertIn(f'href="{DESK}"', after["html"])
        [before, _] = card_parts(f"See [the docs][1].\n\n![chart]({OWN}1)\n\n[1]: {PHONE}")
        self.assertIn(f'href="{PHONE}"', before["html"])

    def test_a_text_cut_off_says_so(self):
        self.assertIn("…", card_parts("word " * MAX_TEXT)[-1]["html"])
        self.assertIn("…", card_parts(f"![a]({OWN}1)\n" + "word " * MAX_TEXT)[-1]["html"])

    def test_each_line_begins_a_new_one(self):
        two = "web-01: ok\nweb-02: down"
        for html in (card_words(two), card_parts(two)[0]["html"]):
            self.assertRegex(html, r"web-01: ok(</p>\s*<p[^>]*>|<br ?/>)web-02: down")
        for text in ("a\n\nb", "```\none\ntwo\n```", "- a\n- b", "a|b\n-|-\nc|d", "# a\nb"):
            self.assertEqual(card_words(text), markdown(text), text)

    def test_a_new_line_in_a_list_is_no_new_item(self):
        for text, items, breaks in (
            ("1. First\n   details of it\n2. Second\n3. Third", 3, 1),
            ("- web-01: ok\n  uptime 5 days  \n  no errors\n- web-02: down", 2, 2),
            ("- [ ] to do\n  with detail\n- [x] done", 2, 1),
            ("- a\n  - b\n    more\n- c\nlazy", 3, 2),
            ("a\nb\n- c\n  d", 1, 1),
            ("- a\n  b\n" * 2000, 2000, 0),
        ):
            html = card_words(text)
            self.assertEqual((html.count("<li"), html.count("<br")), (items, breaks), text[:40])

    def test_a_picture_below_a_list_is_drawn_and_in_it_a_link(self):
        items, _, more = card_parts(f"- a\n- b\n![chart]({OWN}1)\n- c")
        self.assertEqual((items["html"].count("<li"), more["html"].count("<li")), (2, 1))
        [part] = card_parts(f"- Release\n  ![banner]({OWN}1)\n    - [Notes]({PHONE})")
        self.assertIn(f'href="{OWN}1"', part["html"])
        self.assertIn(f'href="{PHONE}"', part["html"])
        self.assertEqual(part["html"].count("<li"), 2)

    def test_a_long_text_of_short_lines_is_whole(self):
        text = "\n".join(f"12:15 ok {n}" for n in range(1200))
        self.assertLess(len(text), MAX_TEXT)
        self.assertIn("ok 1199<", card_words(text))

    def test_long_and_repeated_marks_are_quick(self):
        for mark in (
            "[![",
            "![](https://a",
            "[![](https://a",
            f"![a]({OWN}1 ",
            f"![a]({OWN}1) ",
            "![\n",
            "=9x9 ",
            "` ``",
            "[a]: b\n",
            "```\n```\n",
            "- a\n  b\n",
            "  b\n",
        ):
            text = "- a\n" + mark * (MAX_TEXT // len(mark) + 1)
            card_parts.cache_clear()
            begun = time.monotonic()
            card_parts(text)
            links(text=text, pretext=text)
            self.assertLess(time.monotonic() - begun, 2, mark)


class CardLinks(unittest.TestCase):
    def test_the_remote_finds_every_link_of_a_card(self):
        found = links(
            title="Get Matty",
            title_link="https://example.org/title",
            author_link="https://example.org/author",
            text=AD,
            fields=[dict(title="On your phone", value="[Obtainium](https://example.org/add?a=1&b=2) too")],
        )
        self.assertEqual(
            found,
            [
                "https://example.org/title",
                "https://example.org/author",
                OWN + "1",
                PHONE,
                DESK,
                "https://example.org/add?a=1&b=2",
            ],
        )

    def test_links_written_in_other_ways(self):
        post = "/team/pl/" + "a" * 26
        for text, wanted in (
            (f"Runbook: {PHONE}, or {DESK}!", [PHONE, DESK]),
            (f"Runbook: **{PHONE}**", [PHONE]),
            (f"a|b\n-|-\n{PHONE}|yes", [PHONE]),
            (
                f"- a\n    - [a]({PHONE}) / [b]({DESK})\n    - www.example.org",
                [PHONE, DESK, "http://www.example.org"],
            ),
            (f"(see {PHONE})", [PHONE]),
            (f"<{PHONE}>", [PHONE]),
            (f"[a]({post}) and {post[:-1]}b", [post, post[:-1] + "b"]),
            (f"[a]({PHONE}_(b)_(c))", [PHONE + "_(b)_(c)"]),
            (f"[a [b]]({PHONE})", [PHONE]),
            (f"`[a]({PHONE})` and\n```\n{PHONE}\n```", []),
        ):
            self.assertEqual(links(text=text), wanted, text)
            self.assertEqual(links(fields=[dict(value=text)]), wanted, text)

    def test_only_addresses_that_open_and_not_too_many(self):
        self.assertEqual(links(title_link="javascript:alert(1)", author_link=5, text="[a](file:///x)"), [])
        self.assertEqual(links(title_link="https://example.org/" + "a" * 9000), [])
        many = "\n".join(f"[a](https://example.org/{n})" for n in range(500))
        self.assertEqual(len(links(text=many)), 64)


class CardPictures(unittest.TestCase):
    def setUp(self):
        self.c = Client()
        self.c.api = Transport()
        self.c.api.my_id = "alice"
        self.c.api.base = SITE
        self.c.api.token = "private"
        self.c.imageProxyEnabled = False
        self.c.settings = {"remoteGifs": False}
        self.c.req = Mock(return_value=None)
        self.c.api.request = Mock(return_value=None)
        self.m = Media(self.c)
        self.addCleanup(self.m.clear)

    def test_the_pictures_of_announcements_come_from_this_server(self):
        key = "announce/6d61747479000001"
        for address in (OWN + "1", OWN.removeprefix(SITE) + "1"):
            self.assertEqual(self.m.cardKey(address), key)
        self.m.image(key)
        method, path = self.c.api.request.call_args.args[:2]
        self.assertEqual((method, path), ("GET", OWN.removeprefix(SITE) + "1"))
        self.c.req.assert_not_called()

    def test_from_another_site_only_a_gif(self):
        self.c.settings = {"remoteGifs": True}
        self.c.imageProxyEnabled = True
        other = OWN.replace("chat.example.org", "another.example.org") + "1"
        for address in ("https://example.org/chart.png", "https://example.org/a.webp", other):
            self.assertEqual(self.m.cardKey(address), "", address)
        self.assertEqual(
            self.m.cardKey("https://example.org/a.gif?b=1"), "proxy:https://example.org/a.gif?b=1"
        )

    def test_nothing_else_is_asked_for(self):
        for address in (
            OWN + "g",
            OWN + "11",
            OWN + "1?a=1",
            OWN[:-15] + "../../../api/v4/users",
            OWN.replace(SITE, "https://example.org") + "1",
            "https://example.org/a.png",
            "",
        ):
            self.assertEqual(self.m.cardKey(address), "", address)
        for key in ("announce/", "announce/../x", "announce/6d6174747900000g"):
            self.assertEqual(self.m.image(key), "", key)
        self.c.api.request.assert_not_called()
        self.c.api.my_id = ""
        self.assertEqual(self.m.cardKey(OWN + "1"), "")


class CardDrawing(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def run_window(self, check, mode="Desktop"):
        def probe(win, client):
            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            QTest.qWait(240)
            self.win, self.client = win, client
            self.view = win.findChild(QObject, "timeline")
            self.media = QQmlEngine.contextForObject(win).contextProperty("media")
            check()

        self.assertEqual(_window(app, Config(), mode, probe=probe), 0)

    def write(self, **card):
        self.client.raw[self.client.posts[-1]["id"]].update(message="", props=dict(attachments=[card]))
        self.client._render()
        QTest.qWait(250)

    def items(self, test):
        """What the function gives for the visible items of the last message that it gives anything for."""
        code = (
            """(function find(item) {
            const own = (%s)(item)
            let all = own ? [own] : []
            for (const child of item.children) if (child.visible) all = all.concat(find(child))
            return all
        })(this.itemAtIndex(this.count-1))"""
            % test
        )
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), self.view, code)
        value, _ = expr.evaluate()
        self.assertFalse(expr.hasError(), expr.error().toString())
        return value.toVariant() if hasattr(value, "toVariant") else value

    def pictures(self):
        return self.items(
            "item => item.picture?.url && ({name:item.picture.name, drawn:item.drawn, there:item.there,"
            " at:item.mapToItem(null,0,0,item.width,item.height)})"
        )

    def words(self, text):
        return self.items(
            f"item => item.text===undefined || !String(item.text).includes({text!r}) ? null :"
            " item.mapToItem(null,0,0,item.width,item.height)"
        )

    def test_without_pictures_their_words_are_the_links(self):
        def check():
            # The demo has no server that they could come from.
            self.write(text=AD)
            shown = self.pictures()
            self.assertEqual([one["drawn"] for one in shown], [False] * 3)
            with patch.object(self.client, "openPostLink") as opened:
                for one, link in zip(shown, (OWN + "1", PHONE, DESK), strict=True):
                    QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, one["at"].center().toPoint())
                    opened.assert_called_once_with(link)
                    opened.reset_mock()

        self.run_window(check)

    def test_choosing_an_emoji_leaves_the_card_behind_it_alone(self):
        def check():
            self.write(text="\n\n".join([AD] * 6))
            picker = self.win.findChild(QObject, "chatExpressions")
            message = self.win.findChild(QObject, "composer")
            behind = 0
            with patch.object(self.client, "openPostLink") as opened:
                for one in self.pictures():
                    message.setProperty("text", "")
                    QTest.keyClick(self.win, Qt.Key_E, Qt.ControlModifier)
                    QTest.qWait(400)
                    self.assertTrue(picker.property("opened"))
                    QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, one["at"].center().toPoint())
                    QTest.qWait(400)
                    behind += bool(message.property("text"))
                    if picker.property("visible"):
                        QMetaObject.invokeMethod(picker, "close")
                        QTest.qWait(400)
                opened.assert_not_called()
            self.assertGreater(behind, 0, "No link was behind an emoji")

        self.run_window(check)

    @contextmanager
    def server(self, *, have="2", other=b"no picture"):
        """The window signed in to a server that has only the second picture. What it was asked for."""
        image = QImage(640, 176, QImage.Format_RGB32)
        image.fill(Qt.red)
        buffer = QBuffer()
        buffer.open(QBuffer.WriteOnly)
        image.save(buffer, "PNG")
        raw = bytes(buffer.data())
        api, asked = self.client.api, []

        def request(method, path, callback, *_, **__):
            if path.startswith(OWN.removeprefix(SITE)[:-15]):
                asked.append(path[-1])
                data = raw if path[-1] in have else other
                QTimer.singleShot(0, lambda: callback(data, None, 200, {}))

        with (
            patch.multiple(api, demo=False, offline=False, base=SITE, my_id="alice", request=request),
            patch.object(self.client, "_demo", False),
        ):
            self.client.changed.emit()
            yield asked
        self.client.changed.emit()

    def drawn(self):
        for _ in range(40):
            shown = self.pictures()
            if any(one["there"] for one in shown):
                QTest.qWait(100)
                return self.pictures()
            QTest.qWait(50)
        self.fail(f"No picture is there: {shown}")

    def test_a_picture_is_drawn_and_leads_where_its_link_does(self):
        def check():
            with self.server() as asked, patch.object(self.client, "openPostLink") as opened:
                self.write(text=AD)
                hero, phone, desk = self.drawn()
                self.assertEqual(sorted(asked), ["1", "2", "3"])
                self.assertEqual([one["there"] for one in (hero, phone, desk)], [False, True, False])
                # Three hundred wide, as its writer says, and in its own shape.
                scale = self.items("item => item.picture?.url && ui.scale")[0]
                self.assertAlmostEqual(phone["at"].width(), 300 * scale, delta=1)
                self.assertAlmostEqual(phone["at"].height(), 300 * scale * 176 / 640, delta=1)
                center = phone["at"].center().toPoint()
                self.assertEqual(self.win.grabWindow().pixelColor(center).getRgb()[:3], (255, 0, 0))
                QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, center)
                opened.assert_called_once_with(PHONE)
                # The words of one that failed are where the picture was, and no higher than they need.
                for one in (hero, desk):
                    [words] = self.words(one["name"])
                    self.assertTrue(one["at"].contains(words), one["name"])
                    self.assertLess(words.height(), 40 * scale)

        self.run_window(check)

    def test_a_gif_without_a_frame_gives_way_to_its_words(self):
        # Its header is whole, and the rest of it is missing.
        broken = b"GIF89a" + bytes((64, 0, 32, 0, 0x80, 0, 0)) + bytes(11)

        def check():
            with self.server(other=broken), patch.object(self.client, "openPostLink") as opened:
                self.write(text=f"![chart]({OWN}1)")
                for _ in range(100):
                    [chart] = self.pictures()
                    if not chart["drawn"]:
                        break
                    QTest.qWait(50)
                self.assertFalse(chart["drawn"])
                [chart] = self.pictures()
                QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, chart["at"].center().toPoint())
                opened.assert_called_once_with(OWN + "1")

        self.run_window(check)

    def test_a_row_knows_its_height_before_it_is_drawn(self):
        # Otherwise the messages jump while somebody scrolls up to a card.
        cards = (
            dict(text=AD),
            dict(title="Poster", image_url=OWN + "2"),
            dict(text="Ready?", actions=[dict(id=str(n), name=f"Choice number {n}") for n in range(12)]),
        )

        def check():
            with self.server(have="123"):
                for card in cards:
                    self.write(**card)
                    if "actions" not in card:
                        self.drawn()
                    code = """(function () {
                        const last = this.itemAtIndex(this.count-1), row = this.itemAtIndex(this.count-2)
                        row.post = last.post
                        row.settle()
                        return row.implicitHeight
                    }).call(this)"""
                    expr = QQmlExpression(QQmlEngine.contextForObject(self.win), self.view, code)
                    height, _ = expr.evaluate()
                    self.assertFalse(expr.hasError(), expr.error().toString())
                    QTest.qWait(400)
                    [later] = (
                        QQmlExpression(
                            QQmlEngine.contextForObject(self.win),
                            self.view,
                            "[this.itemAtIndex(this.count-2).implicitHeight]",
                        )
                        .evaluate()[0]
                        .toVariant()
                    )
                    self.assertAlmostEqual(height, later, delta=1, msg=str(card)[:60])

        self.run_window(check)

    def test_the_large_picture_opens(self):
        def check():
            with (
                self.server(),
                patch.object(self.client, "openPostLink") as opened,
                patch.object(self.client, "openLink") as sent,
            ):
                self.write(title="Poster", image_url=OWN + "2", thumb_url=OWN + "3")
                [large] = self.drawn()
                self.assertFalse(self.words("Open image"))
                QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, large["at"].center().toPoint())
                opened.assert_called_once_with(OWN + "2")
                # One of another site that Matty does not draw keeps its button.
                self.write(title="Poster", image_url="https://example.org/a.png")
                self.assertFalse(self.pictures())
                [button] = self.words("Open image")[:1]
                QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, button.center().toPoint())
                sent.assert_called_once_with("https://example.org/a.png")

        self.run_window(check)

    def test_two_short_fields_share_a_row(self):
        def check():
            long = "Something to read that is far too long for one line of a narrow column " * 2
            self.write(
                fields=[
                    dict(title="First", value="one " + long, short=True),
                    dict(title="Second", value="**two**", short=True),
                    dict(title="Third", value="three", short=True),
                    dict(title="Fourth", value="four"),
                ]
            )
            first, second, third, fourth = (
                self.words(n)[0] for n in ("First", "Second", "Third", "Fourth")
            )
            self.assertEqual(first.y(), second.y())
            self.assertAlmostEqual(first.width(), second.width(), delta=1)
            self.assertGreater(second.x(), first.right())
            self.assertGreater(third.y(), first.y())
            self.assertGreater(fourth.y(), third.y())
            self.assertEqual(third.x(), fourth.x())

        self.run_window(check)


class Popups(unittest.TestCase):
    def test_a_click_in_a_popup_stays_there(self):
        """With the default policy a click also reaches the names, links and buttons in the chat behind it."""
        policy = "gesturePolicy: TapHandler.ReleaseWithinBounds"
        for name in (
            "ExpressionPicker",
            "PluginPlayer",
            "ProfileSheet",
            "Soundboard",
            "TvEmojiSections",
            "TvKeyboard",
            "TvMediaPicker",
            "WatcherList",
        ):
            code = (Path(__file__).parents[1] / "matty/qml" / f"{name}.qml").read_text()
            self.assertGreater(code.count("TapHandler {"), 0, name)
            self.assertEqual(code.count("TapHandler {"), code.count(policy), name)


if __name__ == "__main__":
    unittest.main()
