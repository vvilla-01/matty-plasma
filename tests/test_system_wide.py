"""The server's system-wide notification: its rules, its way through the client, and the bar itself."""

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QAccessible, QColor, QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.formatting import (
    MAX_LINE,
    MAX_LINES,
    MAX_TEXT,
    inline_markdown,
    message_links,
    one_line,
    words,
)
from matty.system_wide import COLOR, INK, OFF, Dismissals, SystemWide, colors, contrast, notice

if __package__:
    from . import test_multiserver as servers
    from . import test_session as fixture
    from . import test_twitch_player as twitch
else:
    import test_multiserver as servers
    import test_session as fixture
    import test_twitch_player as twitch

SITE = "https://chat.example.com"
PAGE = QColor("#101820")


def config(text="Back at **ten**", **more):
    """The settings as Mattermost sends them: every value is a string."""
    return {
        "Version": "12.2.1",
        "EnableBanner": "true",
        "BannerText": text,
        "BannerColor": "#f2a93b",
        "BannerTextColor": "#333333",
        "AllowBannerDismissal": "true",
        **more,
    }


OFF_NOW = config("", EnableBanner="false")


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_configuration_says_on_off_or_nothing(self):
        shown = notice(config())
        self.assertEqual((shown.text, shown.line), ("Back at **ten**", "Back at ten"))
        self.assertEqual((shown.color, shown.ink, shown.dismissable), ("#f2a93b", "#333333", True))
        self.assertTrue(notice(config(EnableBanner=" TRUE ")).mark)
        self.assertFalse(notice(config(AllowBannerDismissal="false")).dismissable)
        self.assertFalse(notice({"EnableBanner": "true", "BannerText": "Hi"}).dismissable)
        for off in (OFF_NOW, config(EnableBanner="1"), config(" \n\t"), {"EnableBanner": "false"}):
            self.assertIs(notice(off), OFF)
        # Somebody who is not signed in gets no such keys. A failed read has no settings at all.
        for silent in ({}, {"Version": "12.2.1"}, {"BannerText": "Hi"}, {"EnableBanner": "true"}, None, []):
            self.assertIsNone(notice(silent), silent)
        self.assertIsNone(notice(config(None)))
        self.assertIsNone(notice(config(["Hi"])))

    def test_mark_belongs_to_the_exact_text_and_not_to_its_colors(self):
        mark = notice(config()).mark
        self.assertEqual(mark, notice(config(BannerColor="red", AllowBannerDismissal="false")).mark)
        self.assertNotEqual(mark, notice(config("Back at **ten** ")).mark)
        long = "x" * (MAX_TEXT + 10)
        self.assertNotEqual(notice(config(long)).mark, notice(config(long + "y")).mark)
        self.assertLessEqual(len(notice(config(long)).text), MAX_TEXT + 1)

    def test_late_answer_does_not_bring_an_older_text_back(self):
        bar = SystemWide()
        early, late = bar.ask(), bar.ask()
        self.assertTrue(bar.hear(config("Second"), late))
        self.assertFalse(bar.hear(config("First"), early))
        self.assertEqual(bar.notice.text, "Second")
        on_its_way = bar.ask()
        self.assertTrue(bar.hear(config("Live")))
        self.assertFalse(bar.hear(config("Second"), on_its_way))
        self.assertEqual(bar.notice.text, "Live")
        self.assertTrue(bar.hear(OFF_NOW, bar.ask()))
        self.assertIs(bar.notice, OFF)

    def test_answer_that_says_nothing_changes_nothing_and_overtakes_nothing(self):
        bar = SystemWide()
        bar.hear(config())
        bar.spoken = True
        early, late = bar.ask(), bar.ask()
        for silent in ({}, None, {"EnableBanner": "true"}):
            self.assertFalse(bar.hear(silent, late))
            self.assertFalse(bar.hear(silent))
        self.assertEqual(bar.notice.text, "Back at **ten**")
        self.assertTrue(bar.spoken)
        self.assertTrue(bar.hear(config("New"), early))
        self.assertFalse(bar.spoken, "Another text is read aloud again")
        bar.spoken = True
        bar.hear(config("New", BannerColor="red"))
        self.assertTrue(bar.spoken, "Another color is not")

    def test_colors_that_an_administrator_can_type(self):
        for value, expected in {
            "#f2a93b": "#f2a93b",
            " #F2A93B ": "#f2a93b",
            "#1af": "#11aaff",
            "#1aff": "#11aaff",
            "#11223300": "#101820",  # CSS puts the opacity last. Qt would read a dark green.
            "#ffffff80": "#888c90",
            "red": "#ff0000",
            "RebeccaBlue": COLOR,
            "transparent": "#101820",
            "rgb(1,2,3)": "#010203",
            "rgb(100%, 0%, 50%)": "#ff0080",
            "rgba(255, 255, 255, .5)": "#888c90",
            "rgb(255 255 255 / 50%)": "#888c90",
            "rgb(999,-5,0)": "#ff0000",
        }.items():
            self.assertEqual(colors(value, "", PAGE)[0].name(), expected, value)
        for broken in ("", "  ", "#12", "#12345", "#ggg", "rgb(1,2)", "rgb()", "rgb(a,b,c)", "url(x)", "0"):
            self.assertEqual(colors(broken, "", PAGE)[0].name(), COLOR, broken)
        for hostile in (
            "rgb(" + "9" * 90 + ",0,0)",
            "(" * 100,
            "#" * 100,
            "rgb(1,2,3" * 11,
            "\ud800",
            "\0",
        ):
            self.assertEqual(colors(hostile, hostile, PAGE)[0].name(), COLOR)

    def test_text_is_always_readable(self):
        self.assertAlmostEqual(contrast(QColor("white"), QColor("black")), 21)
        self.assertEqual(contrast(QColor("red"), QColor("red")), 1)
        self.assertEqual(colors("", "", PAGE)[1].name(), INK)
        self.assertEqual(colors("#1f6feb", "#ffffff", PAGE)[1].name(), "#ffffff")
        self.assertEqual(colors("red", "red", PAGE)[1].name(), "#000000")
        self.assertEqual(colors("#222222", "#333333", PAGE)[1].name(), "#ffffff")
        # What shows through a see-through color decides as well.
        self.assertEqual(colors("transparent", "#333333", QColor("white"))[1].name(), "#333333")
        self.assertEqual(colors("transparent", "#333333", PAGE)[1].name(), "#ffffff")
        self.assertEqual(colors("white", "#00000010", PAGE)[1].name(), "#000000")
        # White on these two grays is just over and just under the limit.
        self.assertGreater(contrast(QColor("#949494"), QColor("white")), 3)
        self.assertEqual(colors("#949494", "white", PAGE)[1].name(), "#ffffff")
        self.assertLess(contrast(QColor("#959595"), QColor("white")), 3)
        self.assertEqual(colors("#959595", "white", PAGE)[1].name(), "#000000")
        self.assertEqual(colors("#f2a93b", "#ffffff", PAGE)[1].name(), "#000000")
        for back in ("#777777", "#808080", "lime", "blue", "#f2a93b", "transparent"):
            self.assertGreaterEqual(contrast(*colors(back, back, PAGE)), 3, back)


class Words(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_bar_has_the_words_without_their_markup(self):
        for text, line in {
            "**Bold**, _soft_ and `code`": "Bold, soft and code",
            "See the [status page](https://status.example.com)": "See the status page",
            "Done :tada: :customcat:": "Done 🎉 :customcat:",
            "Ask @iris in ~town-square #now": "Ask @iris in ~town-square #now",
            "One\r\n\r\ntwo\n  three": "One two three",
            "# Not a title": "# Not a title",
            "- one\n- two": "- one - two",
            "<b>Hello</b> <img src=x>": "<b>Hello</b> <img src=x>",
            "![Plan](https://example.com/plan.png)": "Plan",
            "10 * 2 * 3 & more": "10 * 2 * 3 & more",
        }.items():
            self.assertEqual(one_line(text), line)

    def test_whole_text_keeps_its_lines_but_starts_no_block(self):
        text = "# Title\n\n1. one\n- two\n> three\n| a |\n|---|\n```\n    four\n---"
        body = inline_markdown(text)
        for tag in ("<h1", "<ol", "<ul", "<li", "<blockquote", "<table", "<pre", "<hr"):
            self.assertNotIn(tag, body)
        self.assertEqual(body.count("<p "), 10)
        self.assertIn(">&nbsp;</p>", body)
        self.assertIn(">- two</p>", body)
        self.assertEqual(inline_markdown("One").count("<p "), 1)
        body = inline_markdown("**a** _b_ __c__ `d`")
        self.assertEqual((body.count("font-weight:700"), body.count("font-style:italic")), (2, 1))
        self.assertNotIn("underline", body)

    def test_links_are_the_ones_matty_opens_and_nothing_is_loaded(self):
        body = inline_markdown(
            "[Site](https://example.com/?a=1&b=2) https://other.example.com @iris #tag ~town "
            "[mail](mailto:a@example.com) [file](file:///etc/passwd) [script](javascript:alert(1)) "
            "![Photo](https://example.com/a.png) ![](file:///x.png) ![x][r] :customcat:\n\n"
            "[r]: https://example.com/r.png",
            {"customcat": "cat"},
        )
        self.assertNotIn("<img", body)
        for refused in ("mailto:", "file:", "javascript:", "matty:"):
            self.assertNotIn(f'href="{refused}', body)
        self.assertIn('<a href="matty-emoji:cat">', body)
        self.assertEqual(
            message_links([{"html": body}])[0],
            [
                "https://example.com/?a=1&b=2",
                "https://other.example.com",
                "https://example.com/a.png",
                "https://example.com/r.png",
            ],
        )

    def test_title_of_a_link_changes_nothing(self):
        text = (
            '[Status](https://example.com/s "Now \\"live\\" > here") [script](javascript:alert(1) "Run") '
            "![Plan](https://example.com/plan.png \"Big\") ![](https://example.com/b.png 'Small' )"
        )
        body = inline_markdown(text)
        self.assertNotIn("javascript", body)
        self.assertEqual(
            message_links([{"html": body}])[0],
            ["https://example.com/s", "https://example.com/plan.png", "https://example.com/b.png"],
        )
        self.assertEqual(one_line(text), "Status script Plan Image")

    def test_words_for_a_screen_reader_have_no_markup(self):
        body = inline_markdown(
            "# **Tonight** &\nSee [the <page>](https://example.com) :customcat:", {"customcat": "cat"}
        )
        self.assertEqual(words(body), "# Tonight &\nSee the <page> :customcat:")

    def test_silly_text_is_cut_and_harmless(self):
        line = one_line("word " * 5000)
        self.assertTrue(line.endswith("…"))
        self.assertLessEqual(len(line), MAX_LINE + 1)
        body = inline_markdown("a\n" * 30000)
        self.assertLessEqual(body.count("<p "), MAX_LINES + 1)
        self.assertLessEqual(len(inline_markdown("&" * 90000)), 6 * MAX_TEXT)
        for text in ("[" * 9000, "*" * 9000, "`" * 9000, "\0\ud800\u202e", ":" * 9000, "\u2029" * 99 + "x"):
            one_line(text)
            inline_markdown(text)
            self.assertNotIn("\u202e", one_line(text))


class DismissedFile(unittest.TestCase):
    """What somebody put away is remembered, without saying which server or text it was."""

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))
        self.config = Config()
        self.config.settings["remember"] = True
        self.file = self.config.dismissed_file
        self.marks = [notice(config(text)).mark for text in ("One", "Two")]

    def again(self):
        """As the next start of Matty reads it."""
        return Dismissals(self.config)

    def test_survives_a_restart_and_names_nobody(self):
        one, two = self.marks
        self.again().put(SITE, "iris", one)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertRegex(self.file.read_text(), "^[0-9a-f]{128} [0-9a-f]{64}$")
        self.assertNotIn("config", Path(self.file).read_text())
        known = self.again()
        self.assertTrue(known.holds(SITE, "iris", one))
        self.assertFalse(known.holds(SITE, "iris", two))
        self.assertFalse(known.holds(SITE, "otto", one))
        self.assertFalse(known.holds("https://other.example.com", "iris", one))
        self.assertFalse(known.holds(SITE, "iris", ""))
        known.put(SITE, "iris", two)
        self.assertFalse(self.again().holds(SITE, "iris", one))
        self.assertTrue(self.again().holds(SITE, "iris", two))

    def test_changed_or_switched_off_text_is_forgotten(self):
        one, two = self.marks
        for later in (two, OFF.mark):
            known = self.again()
            known.put(SITE, "iris", one)
            known.heard(SITE, "iris", one)
            self.assertTrue(self.again().holds(SITE, "iris", one))
            known.heard(SITE, "iris", later)
            known.heard(SITE, "iris", one)
            self.assertFalse(known.holds(SITE, "iris", one), "The same text came back, and shows again")
            self.assertFalse(self.file.exists())

    def test_sign_out_forgets_one_server(self):
        one, _ = self.marks
        known = self.again()
        for site, user in ((SITE, "iris"), (SITE, "otto"), ("https://other.example.com", "iris")):
            known.put(site, user, one)
        known.forget(SITE)
        known = self.again()
        self.assertFalse(known.holds(SITE, "iris", one) or known.holds(SITE, "otto", one))
        self.assertTrue(known.holds("https://other.example.com", "iris", one))

    def test_nothing_is_kept_without_saved_sessions_or_in_a_template(self):
        one, _ = self.marks
        self.config.settings["remember"] = False
        known = self.again()
        known.put(SITE, "iris", one)
        self.assertTrue(known.holds(SITE, "iris", one))
        self.assertFalse(self.file.exists())
        self.config.settings["remember"] = True
        known.save()
        self.assertTrue(self.file.exists())
        self.config.settings["remember"] = False
        self.assertFalse(self.again().holds(SITE, "iris", one))
        known.save()
        self.assertFalse(self.file.exists())
        self.assertTrue(known.holds(SITE, "iris", one))
        template = Config(template=True)
        template.settings["remember"] = True
        known = Dismissals(template)
        known.put(SITE, "iris", one)
        known.save()
        self.assertFalse(template.dismissed_file.exists())

    def test_damaged_file_is_read_as_far_as_it_makes_sense(self):
        one, two = self.marks
        known = self.again()
        known.put(SITE, "iris", one)
        entry = self.file.read_bytes()
        for damage in (b"", b"\xff\x00", b"{}", entry[:-1], entry.upper(), b"\n" * 60000, b"x" * 70000):
            self.file.write_bytes(damage)
            self.assertFalse(self.again().holds(SITE, "iris", one), damage[:20])
        self.file.write_bytes(b"nonsense\n" + entry + b"\n\n" + entry[:40])
        self.assertTrue(self.again().holds(SITE, "iris", one))
        self.file.unlink()
        self.file.symlink_to("/etc/passwd")
        self.assertFalse(self.again().holds(SITE, "iris", one))
        self.file.unlink()
        many = self.again()
        for i in range(Dismissals.MOST + 20):
            many.put(SITE, str(i), two)
        self.assertEqual(len(self.file.read_text().splitlines()), Dismissals.MOST)
        self.assertFalse(self.again().holds(SITE, "0", two))
        self.assertTrue(self.again().holds(SITE, str(Dismissals.MOST + 19), two))


class ThroughTheClient(unittest.TestCase):
    """Real requests and events of a loopback server."""

    make_client = fixture.SessionTests.make_client
    until = fixture.SessionTests.until
    login = fixture.SessionTests.login
    tearDown = fixture.SessionTests.tearDown

    @classmethod
    def setUpClass(cls):
        fixture.SessionTests.setUpClass()
        cls.app = fixture.SessionTests.app

    def setUp(self):
        fixture.SessionTests.setUp(self)
        self.serve(config())

    def serve(self, answer, code=200):
        self.server.overrides["GET", "/config/client"] = (code, answer)

    def reads(self):
        return sum(path == "/config/client" for _, path, *_ in self.server.calls)

    def line(self):
        return self.client.systemWide.get("line", "")

    def change(self, line, **more):
        """An administrator saves another text. Every client hears it at once."""
        self.server.broadcast("config_changed", config=config(line, **more))
        self.until(lambda: self.line() == line)

    def test_shows_after_sign_in_and_follows_every_change(self):
        c = self.client
        self.assertEqual(c.systemWide, {})
        moves = []
        c.systemWideChanged.connect(lambda: moves.append(self.line()))
        self.login()
        self.assertEqual(moves, ["Back at ten"], "The page makes room only once")
        self.assertEqual(
            {k: v for k, v in c.systemWide.items() if k != "mark"},
            dict(line="Back at ten", color="#f2a93b", ink="#333333", canDismiss=True),
        )
        reads = self.reads()
        self.change("Back at eleven")
        # Mattermost sends some values as JSON in a string.
        self.server.broadcast("config_changed", config=json.dumps(config("In a string")))
        self.until(lambda: self.line() == "In a string")
        self.server.broadcast("config_changed", config=OFF_NOW)
        self.until(lambda: not c.systemWide)
        self.change("Once more", AllowBannerDismissal="false")
        self.assertFalse(c.systemWide["canDismiss"])
        self.assertEqual(self.reads(), reads, "An event has all of it")
        c.chooseServers()
        self.assertEqual(c.systemWide, {})

    def test_reads_again_after_another_license_and_a_lost_connection(self):
        self.login()
        self.serve(config("With a license"))
        self.server.broadcast("license_changed", license={"IsLicensed": "true"})
        self.until(lambda: self.line() == "With a license")
        self.serve(OFF_NOW)
        sockets = len(self.server.sockets)
        self.server.sockets[-1].abort()
        self.until(lambda: not self.client.online)
        self.assertEqual(self.line(), "With a license", "A lost connection says nothing")
        self.client._active.api.listen()
        self.until(lambda: len(self.server.sockets) > sockets and self.client.online)
        self.until(lambda: not self.client.systemWide)

    def test_silence_and_failure_hide_nothing_and_forget_nothing(self):
        self.login()
        c = self.client
        self.change("Put away")
        c.dismissSystemWide()
        self.assertEqual(c.systemWide, {})
        for answer, code in (({}, 200), ({"message": "Down"}, 500), ([], 200)):
            self.serve(answer, code)
            c._read_config()
            self.until(lambda: not c.api.replies)
            self.server.broadcast("config_changed", config={})
            self.server.broadcast("config_changed", config="not JSON")
            self.server.broadcast("config_changed")
        self.change("Still there")
        c._read_config()
        self.until(lambda: not c.api.replies)
        self.assertEqual(self.line(), "Still there")

    def test_overtaken_read_does_not_bring_the_old_text_back(self):
        self.login()
        c = self.client
        with patch.object(c, "req") as fetch:
            c._read_config()
            answer = fetch.call_args.args[2]
        self.change("Newer")
        answer(config("Older"), "")
        self.assertEqual(self.line(), "Newer")

    def test_dismissal_lasts_until_the_text_changes_or_is_switched_off(self):
        self.login()
        c = self.client
        c.dismissSystemWide()
        self.assertEqual(c.systemWide, {})
        c._read_config()
        self.until(lambda: not c.api.replies)
        self.assertEqual(c.systemWide, {})
        self.change("Another text")
        c.dismissSystemWide()
        self.server.broadcast("config_changed", config=config("Another text", BannerColor="red"))
        self.server.broadcast("config_changed", config=config("Another text", AllowBannerDismissal="false"))
        self.until(lambda: c.systemWide)
        self.assertFalse(c.systemWide["canDismiss"])
        c.dismissSystemWide()
        self.assertTrue(c.systemWide, "Not allowed any more")
        self.server.broadcast("config_changed", config=config("Another text"))
        self.until(lambda: not c.systemWide)
        self.server.broadcast("config_changed", config=OFF_NOW)
        self.change("Another text")

    def test_sign_out_and_a_new_sign_in_show_it_again(self):
        c = self.client
        c.config.settings["remember"] = True
        self.login()
        c.dismissSystemWide()
        self.assertTrue(c.config.dismissed_file.exists())
        # Quitting is no sign-out.
        c.disconnectServer()
        self.assertTrue(c.config.dismissed_file.exists())
        self.login()
        self.assertEqual(c.systemWide, {})
        c.logout()
        self.until(lambda: not c._accounts)
        self.assertFalse(c.config.dismissed_file.exists())
        self.login()
        self.assertEqual(self.line(), "Back at ten")

    def test_sign_out_that_waits_for_the_server_keeps_no_dismissal(self):
        c = self.client
        c.config.settings["remember"] = True
        self.login("password")
        c.dismissSystemWide()
        with patch.object(c, "req") as send:
            c.logout()
            done = send.call_args.args[2]
        self.assertTrue(c.busy and c.signedIn)
        seen = []
        c.systemWideChanged.connect(lambda: seen.append(self.line()))
        # An answer or a change in the meantime must not show it for one last moment.
        c._read_config()
        self.until(lambda: not c.api.replies)
        self.server.broadcast("config_changed", config=config("Another text"))
        self.server.broadcast("license_changed")
        reads = self.reads()
        self.until(lambda: self.reads() > reads and not c.api.replies)
        done({}, "")
        self.assertFalse(c.signedIn)
        self.assertEqual(seen, [])
        self.serve(config())
        self.login("password")
        with patch.object(c, "req") as send:
            c.logout()
            done = send.call_args.args[2]
        c.dismissSystemWide()
        self.assertEqual(c.systemWide, {})
        # Matty may also quit before the server answers.
        self.assertFalse(c.config.dismissed_file.exists())
        done({}, "")
        self.login("password")
        self.assertEqual(self.line(), "Back at ten")

    def remembered(self):
        """Somebody dismissed the bar, and Matty starts again with a saved session."""
        c = self.client
        vault = self.enterContext(patch("matty.client.Wallet")).return_value
        vault.get.return_value = {"token": self.server.token, "uid": "iris"}
        c.setting("remember", True)
        c.saveServer("Chat", self.server.url, "")
        self.login()
        c.dismissSystemWide()
        c.disconnectServer()
        self.assertTrue(c.config.dismissed_file.exists())
        self.client = c = self.make_client()
        c.config.settings.update(remember=True, autoConnect=True)
        c._preferences()
        c._dismissals = Dismissals(c.config)  # As a start with these settings reads them.
        return c

    def test_saved_session_remembers_and_an_expired_one_does_not(self):
        c = self.remembered()
        c.restore()
        self.until(lambda: c.online and c.posts and not c.api.replies)
        self.assertEqual(c._active.system_wide.notice.line, "Back at ten")
        self.assertEqual(c.systemWide, {})
        c.disconnectServer()
        self.assertTrue(c.config.dismissed_file.exists())
        self.server.overrides["GET", "/users/me"] = (401, {"message": "Expired"})
        c.restore()
        self.until(lambda: not c.busy)
        self.assertFalse(c.signedIn or c.config.dismissed_file.exists())
        del self.server.overrides["GET", "/users/me"]
        self.login()
        self.assertEqual(self.line(), "Back at ten")

    def test_removed_server_is_forgotten(self):
        c = self.remembered()
        c.forget("https://other.example.com")
        self.assertTrue(c.config.dismissed_file.exists())
        c.forget(self.server.url)
        self.assertFalse(c.config.dismissed_file.exists())

    def test_imported_settings_without_saved_sessions_delete_the_file(self):
        c = self.remembered()
        file = self.temp / "defaults.json"
        for remember in (True, False):
            file.write_text(json.dumps({"settings": {"remember": remember}}))
            c._import(file)
            self.assertEqual(self.feedback[-1], "Settings imported.")
            self.assertEqual(c.config.dismissed_file.exists(), remember)

    def test_expired_session_shows_it_again_after_the_next_sign_in(self):
        self.login()
        c = self.client
        c.dismissSystemWide()
        c._session_expired(c._active)
        self.assertFalse(c.signedIn)
        self.login()
        self.assertEqual(self.line(), "Back at ten")

    def test_session_setting_decides_what_is_saved(self):
        self.login()
        c = self.client
        c.dismissSystemWide()
        self.assertFalse(c.config.dismissed_file.exists())
        with patch("matty.client.Wallet"):
            c.setting("remember", True)
            self.assertTrue(c.config.dismissed_file.exists())
            c.setting("remember", False)
        self.assertFalse(c.config.dismissed_file.exists())
        self.assertEqual(c.systemWide, {}, "It is still known until Matty quits")

    def test_settings_that_cannot_be_written_are_said_and_do_not_matter(self):
        self.login()
        c = self.client
        c.config.settings["remember"] = True
        with patch("matty.system_wide.atomic", side_effect=OSError):
            c.dismissSystemWide()
        self.assertEqual(c.systemWide, {})
        self.assertIn("Could not save", self.feedback[-1])

    def test_read_aloud_once_for_each_text(self):
        c = self.client
        self.assertEqual(c.unspokenSystemWide(), "")
        self.login()
        self.assertEqual([c.unspokenSystemWide() for _ in range(2)], ["Back at ten", ""])
        self.server.broadcast("config_changed", config=config(BannerColor="red"))
        self.until(lambda: c.systemWide["color"] == "red")
        self.assertEqual(c.unspokenSystemWide(), "")
        self.change("Another text")
        self.assertEqual(c.unspokenSystemWide(), "Another text")
        self.server.broadcast("config_changed", config=OFF_NOW)
        self.until(lambda: not c.systemWide)
        self.change("Another text")
        self.assertEqual(c.unspokenSystemWide(), "Another text", "It appeared again")

    def test_whole_text_has_the_links_and_emoji_of_this_server(self):
        self.login()
        c = self.client
        self.change(
            "See the page :customcat:", BannerText="See [the page](https://example.com) :customcat:"
        )
        whole = c.systemWideText()
        self.assertEqual(whole["links"], ["https://example.com"])
        self.assertEqual(whole["custom"], [{"id": "cat"}])
        self.assertEqual(whole["words"], "See the page :customcat:")
        self.assertFalse(any("/emoji/cat" in path for _, path, *_ in self.server.calls))
        c.dismissSystemWide()
        self.assertEqual(c.systemWideText(), {})

    def test_demo_and_template_have_no_bar(self):
        self.client.demo()
        self.assertTrue(self.client.signedIn)
        self.assertEqual(self.client.systemWide, {})
        self.client.dismissSystemWide()
        self.assertEqual(self.client.systemWideText(), {})
        self.client.logout()
        template = self.make_client(template=True)
        self.assertEqual(template.systemWide, {})
        template.disconnectServer()


class SeveralServers(unittest.TestCase):
    make_client = fixture.SessionTests.make_client
    until = fixture.SessionTests.until
    tearDown = servers.MultiServer.tearDown
    ready = servers.MultiServer.ready
    connect_both = servers.MultiServer.connect_both
    setUpClass = classmethod(servers.MultiServer.setUpClass.__func__)

    def setUp(self):
        servers.MultiServer.setUp(self)
        self.serve(self.server, config("Alpha"))
        self.serve(self.other, config("Beta"))

    def serve(self, server, answer):
        server.overrides["GET", "/config/client"] = (200, answer)

    def test_only_the_server_on_screen_has_a_bar_and_a_switch_shows_what_is_known(self):
        self.connect_both()
        c = self.client
        seen = []
        c.systemWideChanged.connect(lambda: seen.append((c.site, c.systemWide.get("line"))))
        c.activateServer(self.server.url)
        self.assertEqual(c.systemWide["line"], "Alpha", "Known before the server answers")
        self.ready(self.server)
        self.other.broadcast("config_changed", config=config("Beta two"))
        parked = c._accounts[self.other.url]
        self.until(lambda: parked.system_wide.notice.text == "Beta two")
        self.assertEqual(c.systemWide["line"], "Alpha")
        self.serve(self.other, config("Beta two"))
        c.activateServer(self.other.url)
        self.assertEqual(c.systemWide["line"], "Beta two")
        self.ready(self.other)
        self.assertEqual(
            [row for row in seen if row[1]], [(self.server.url, "Alpha"), (self.other.url, "Beta two")]
        )

    def test_same_text_on_two_servers_is_dismissed_on_one(self):
        self.serve(self.other, config("Alpha"))
        self.connect_both()
        c = self.client
        c.dismissSystemWide()
        self.assertEqual(c.systemWide, {})
        c.activateServer(self.server.url)
        self.ready(self.server)
        self.assertEqual(c.systemWide["line"], "Alpha")
        # Switched off and on again while nobody looks at it.
        parked = c._accounts[self.other.url]
        self.other.broadcast("config_changed", config=OFF_NOW)
        self.until(lambda: not parked.system_wide.notice.text)
        self.other.broadcast("config_changed", config=config("Alpha"))
        self.until(lambda: parked.system_wide.notice.text)
        c.activateServer(self.other.url)
        self.assertEqual(c.systemWide["line"], "Alpha")
        self.ready(self.other)

    def test_server_in_the_background_reads_again_what_nobody_repeats(self):
        self.connect_both()
        c = self.client
        parked = c._accounts[self.server.url]
        self.assertEqual(parked.system_wide.notice.line, "Alpha")
        self.serve(self.server, config("With a license"))
        self.server.broadcast("license_changed", license={"IsLicensed": "true"})
        self.until(lambda: parked.system_wide.notice.line == "With a license")
        self.serve(self.server, OFF_NOW)
        self.server.sockets[-1].abort()
        self.until(lambda: not parked.online)
        parked.api.listen()
        self.until(lambda: not parked.system_wide.notice.text)
        self.assertEqual(c.systemWide["line"], "Beta")
        seen = []
        c.systemWideChanged.connect(lambda: seen.append(c.systemWide.get("line")))
        c.activateServer(self.server.url)
        self.ready(self.server)
        self.assertEqual(seen, [None], "The old text must not come back for a moment")

    def test_expired_session_of_one_of_several_servers_is_forgotten(self):
        c = self.client
        c.setting("remember", True)
        c.config.set_logins([self.server.url, self.other.url])
        vault = self.enterContext(patch("matty.client.Wallet")).return_value
        saved = {s.url: {"token": s.token, "uid": "iris"} for s in (self.server, self.other)}
        vault.get.side_effect = lambda url: saved.get(url, {})
        for site in saved:
            c._dismissals.put(site, "iris", notice(config("Alpha")).mark)
        self.server.overrides["GET", "/users/me"] = (401, {"message": "Expired"})
        c.restore()
        self.ready(self.other)
        self.until(lambda: len(c.accounts) == 1)
        self.assertFalse(c._dismissals.holds(self.server.url, "iris", notice(config("Alpha")).mark))


class Bar(unittest.TestCase):
    """In a real window, with a remote and with a mouse."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))
        self.server = fixture.Mattermost()
        self.addCleanup(self.server.close)
        for uid in ("otto", "iris"):
            self.server.overrides["GET", f"/users/{uid}/image"] = (404, {})
        self.server.overrides["POST", "/channels/members/me/view"] = (200, {})

    def run_in(self, mode, check, answer=None, size=(1280, 720), **settings):
        self.server.overrides["GET", "/config/client"] = (200, answer or config())
        cfg = Config()
        cfg.settings.update(remember=False, notifications=False, **settings)

        def probe(win, client):
            self.win, self.client = win, client
            win.showNormal()
            win.resize(*size)
            win.requestActivate()
            QTest.mouseMove(win, QPoint(size[0] // 2, size[1] // 2))
            self.assertFalse(self.item("systemWideBar").isVisible(), "Nothing before the sign-in")
            client.api.offline = False  # Only the loopback fixture is configured.
            client.login(self.server.url, "token", "", self.server.token, "")
            self.until(lambda: client.online and client.posts and not client.api.replies)
            QTest.qWait(300)
            check()
            client.disconnectServer()

        self.assertEqual(_window(self.app, cfg, mode, probe=probe), 0)
        self.assertEqual(self.server.errors, [])

    def until(self, condition):
        for _ in range(300):
            if condition():
                return
            QTest.qWait(10)
        self.fail("Timed out")

    def change(self, answer):
        before = self.client.systemWide
        self.server.broadcast("config_changed", config=answer)
        self.until(lambda: self.client.systemWide != before)
        QTest.qWait(60)

    def qml(self, code):
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), self.win, code)
        result = expr.evaluate()[0]
        self.assertFalse(expr.hasError(), expr.error().toString())
        return result

    def inside(self, name, code):
        item = self.item(name)
        expr = QQmlExpression(QQmlEngine.contextForObject(item), item, code)
        result = expr.evaluate()[0]
        self.assertFalse(expr.hasError(), expr.error().toString())
        return result.toVariant() if hasattr(result, "toVariant") else result

    def accessible(self, name):
        """Whether a screen reader finds a button there, and what it calls it."""
        return self.inside(
            name, "[Accessible.role===Accessible.Button && !Accessible.ignored, Accessible.name]"
        )

    def read_aloud(self, top=None):
        """Every name that a screen reader finds in the window."""
        top = top or QAccessible.queryAccessibleInterface(self.win)
        names = [top.text(QAccessible.Name)]
        for i in range(top.childCount()):
            if child := top.child(i):
                names += self.read_aloud(child)
        return names

    def item(self, name):
        found = self.win.findChild(QObject, name)
        self.assertIsNotNone(found, name)
        return found

    def press(self, *keys):
        for key in keys:
            QTest.keyClick(self.win, getattr(Qt, "Key_" + key))
            QTest.qWait(80)

    def hold(self, key):
        """Longer than it takes for a key to repeat."""
        key = getattr(Qt, "Key_" + key)
        QTest.keyPress(self.win, key)
        for _ in range(3):
            QTest.qWait(40)
            repeat = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, "", True)
            QApplication.sendEvent(self.win, repeat)
        QTest.keyRelease(self.win, key)
        QTest.qWait(80)

    def click(self, name):
        item = self.item(name)
        middle = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, middle)
        QTest.qWait(150)

    def focus(self):
        return self.qml("ui.activeFocusItem?.objectName")

    def top(self, item):
        return self.qml(f"{item}.mapToItem(null,0,0).y")

    def test_remote_goes_up_to_the_bar_reads_and_dismisses_it(self):
        def check():
            bar = self.item("systemWideBar")
            self.assertTrue(bar.isVisible())
            self.assertFalse(self.qml("ui.hasActivity"))
            self.assertTrue(self.qml("home.visible"), "The bar alone does not change where a start ends")
            self.assertGreaterEqual(self.top("home"), bar.height())
            for _ in range(6):
                if self.focus() == "systemWideOpen":
                    break
                self.press("Up")
            self.assertEqual(self.focus(), "systemWideOpen")
            self.press("Up", "Left")
            self.assertEqual(self.focus(), "systemWideOpen")
            self.press("Right", "Right")
            self.assertEqual(self.focus(), "systemWideDismiss")
            self.press("Left", "Select")
            self.assertTrue(self.item("systemWideText").property("visible"))
            self.assertEqual(self.focus(), "systemWideClose")
            self.press("Left")
            self.assertEqual(self.focus(), "systemWideTextDismiss", "It has no links to choose from")
            self.press("Back")
            self.assertFalse(self.item("systemWideText").property("visible"))
            self.assertEqual(self.focus(), "systemWideOpen")
            self.press("Down")
            self.assertTrue(self.qml("home.visible && !ui.focusInActivity"))
            self.press("Up")
            self.assertEqual(self.focus(), "systemWideOpen")
            self.press("Right", "Select")
            self.assertFalse(bar.isVisible())
            self.assertEqual(self.top("home"), 0)
            self.assertTrue(self.qml("ui.activeFocusItem.visible && !ui.focusInActivity"))

        self.run_in("Bigscreen", check)

    def test_remote_gets_there_from_the_channels_and_the_server_menu(self):
        def check():
            self.qml("ui.resumeChat()")
            QTest.qWait(250)
            self.assertTrue(self.qml("chat.visible && !home.visible"))
            bar = self.item("systemWideBar")
            self.assertTrue(bar.isVisible())
            self.assertGreaterEqual(self.top("chat"), bar.height())
            # Left from the messages to the channels, the shortcuts and the rail with Servers on top.
            self.press("Left", "Left", "Left")
            for _ in range(8):
                if self.focus() == "systemWideOpen":
                    break
                self.press("Up")
            self.assertEqual(self.focus(), "systemWideOpen")
            self.press("Back")
            self.assertTrue(self.qml("!ui.focusInActivity && ui.activeFocusItem.visible"))
            self.qml("sidebar.switchServer()")
            QTest.qWait(250)
            way = self.item("showActivity")
            self.assertTrue(way.isVisible())
            self.assertEqual(way.property("title"), "System-wide notification")
            for _ in range(6):
                if way.hasActiveFocus():
                    break
                self.press("Down")
            self.assertTrue(way.hasActiveFocus())
            self.hold("Select")
            self.assertTrue(self.item("systemWideText").property("opened"), "It opens what it is called")
            self.assertEqual(self.focus(), "systemWideClose")
            self.press("Select")
            self.assertFalse(self.qml("ui.popupFocused"))
            self.assertTrue(self.qml("!ui.focusInActivity && ui.activeFocusItem.visible"))

        self.run_in("Bigscreen", check)

    def test_remote_goes_up_from_the_chat_and_a_held_key_does_nothing_more(self):
        def check():
            self.qml("ui.resumeChat()")
            QTest.qWait(250)
            self.assertTrue(self.qml("chat.onTimeline"))
            for _ in range(4):
                self.press("Up")
                if self.focus() == "systemWideOpen":
                    break
                header = self.focus()
            self.assertEqual(self.focus(), "systemWideOpen")
            self.assertTrue(header.startswith("chat-"), header)
            self.press("Down")
            self.assertEqual(self.focus(), header)
            self.press("Down")
            self.assertTrue(self.qml("chat.onTimeline"))
            for key in ("Select", "Return", "Enter"):
                self.qml("ui.focusActivity()")
                self.hold(key)
                self.assertTrue(self.item("systemWideText").property("visible"), key)
                self.assertEqual(self.focus(), "systemWideClose")
                self.hold(key)
                self.assertFalse(self.qml("ui.popupFocused"), key)
                self.assertEqual(self.focus(), "systemWideOpen")
                # The bar goes, and what gets the remote instead must not be pressed as well.
                self.press("Back", "Up", "Up")
                self.assertEqual(self.focus(), header)
                self.press("Up", "Right")
                self.assertEqual(self.focus(), "systemWideDismiss")
                self.hold(key)
                self.assertEqual(self.client.systemWide, {})
                self.assertEqual(self.focus(), header, key)
                self.assertFalse(self.qml("ui.popupFocused"), key)
                self.press("Up")
                self.assertTrue(self.qml("chat.onTimeline"), "As before without a bar")
                self.change(config("After " + key))

        self.run_in("Bigscreen", check)

    def test_remote_gets_there_from_the_matty_panel(self):
        servers.serve_panel(self.server, "red")

        def check():
            self.until(lambda: self.client.plugin.streams)
            self.qml("ui.showPlugin()")
            self.until(lambda: self.focus() == "pluginTab0")
            top = self.item("pluginBack").mapToScene(QPointF(0, 0)).y()
            self.assertGreaterEqual(top, self.item("systemWideBar").height())
            self.press("Up")
            self.assertEqual(self.focus(), "pluginBack")
            self.press("Up")
            self.assertEqual(self.focus(), "systemWideOpen")
            self.press("Down")
            self.assertEqual(self.focus(), "pluginBack")
            self.press("Up", "Right")
            self.hold("Select")
            self.assertEqual(self.client.systemWide, {})
            self.assertTrue(self.qml("pluginPanel.visible"), "Holding OK does not press Back as well")
            self.assertEqual(self.focus(), "pluginBack")

        self.run_in("Bigscreen", check)

    def test_bar_is_above_the_call_and_the_player_in_the_same_chain(self):
        def check():
            c = self.client
            c._settings["allowWebRTC"] = True
            c.voice._number = 1
            c.voice.changed.emit()
            self.assertTrue(self.qml("ui.inCall && callBar.visible"))
            self.twitch = c.twitch
            twitch.TwitchPlayer.play(self)
            self.assertTrue(self.item("twitchPlayback").isVisible())
            self.assertLessEqual(self.item("systemWideBar").height(), self.top("callBar"))
            self.assertLess(self.top("callBar"), self.top("twitchPlayback"))
            self.qml("ui.focusActivity()")
            self.assertEqual(self.focus(), "twitchReturn", "The nearest one comes first")
            self.press("Up")
            self.assertTrue(self.qml("ui.focusedBar===callBar"))
            self.press("Up")
            self.assertEqual(self.focus(), "systemWideOpen")
            self.press("Down")
            self.assertTrue(self.qml("ui.focusedBar===callBar"))
            self.press("Down")
            self.assertEqual(self.focus(), "twitchReturn")
            c.voice._number = -1
            c.voice.changed.emit()
            self.press("Up")
            self.assertEqual(self.focus(), "systemWideOpen")
            self.press("Down")
            self.assertEqual(self.focus(), "twitchReturn")
            c.twitch.stop()

        self.run_in("Bigscreen", check)

    def test_focus_is_not_lost_when_the_server_takes_the_bar_away(self):
        def check():
            bar, sheet = self.item("systemWideBar"), self.item("systemWideText")
            for open_sheet in (False, True):
                self.qml("ui.focusActivity()")
                self.assertEqual(self.focus(), "systemWideOpen")
                if open_sheet:
                    self.press("Select")
                    self.assertTrue(sheet.property("visible"))
                self.change(OFF_NOW)
                self.assertFalse(bar.isVisible() or sheet.property("visible"))
                self.assertTrue(self.qml("ui.activeFocusItem.visible && !ui.focusInActivity"))
                self.change(config())
                self.assertTrue(bar.isVisible())
                self.assertFalse(self.qml("ui.focusInActivity"), "A new bar must not take the remote")
            self.qml("ui.focusActivity()")
            self.press("Right")
            self.change(config(AllowBannerDismissal="false"))
            self.assertFalse(self.item("systemWideDismiss").isVisible())
            self.assertEqual(self.focus(), "systemWideOpen")
            self.press("Right", "Select")
            self.assertTrue(sheet.property("visible"))
            self.assertFalse(self.item("systemWideTextDismiss").isVisible())
            self.press("Select")
            self.assertFalse(sheet.property("visible"))

        self.run_in("Bigscreen", check)

    def test_long_text_is_read_with_a_remote_and_its_links_ask_first(self):
        text = "Read [the plan](https://plan.example.com/long)\n" + "Many words in this line. " * 6 + "\n"

        def check():
            self.qml("ui.focusActivity()")
            self.press("Select")
            page = self.item("systemWidePage")
            self.assertEqual(self.focus(), "systemWidePage")
            self.press("Down")
            self.assertGreater(page.property("contentY"), 0)
            for _ in range(40):
                if self.focus() != "systemWidePage":
                    break
                self.press("Down")
            self.assertTrue(page.property("atYEnd"))
            self.assertEqual(self.focus(), "systemWideClose")
            self.press("Left", "Left")
            self.assertEqual(self.focus(), "systemWideLinks")
            self.press("Select")
            choices = self.item("notificationLinks")
            self.until(lambda: choices.property("opened"))
            asked = []
            self.client.linkRequest.connect(lambda *args: asked.append(args))
            self.press("Select")
            self.until(lambda: asked)
            self.assertEqual(asked, [("https://plan.example.com/long",)])
            self.assertFalse(choices.property("visible"))
            self.assertFalse(self.item("systemWideText").property("visible"))
            self.until(lambda: self.focus() == "cancelconfirmLinkButton")
            self.press("Select")
            self.until(lambda: not self.qml("ui.popupFocused"))
            self.assertEqual(self.focus(), "systemWideOpen")

        self.run_in("Bigscreen", check, config(text * 30))

    def test_open_text_follows_the_server_and_a_link_only_goes_where_it_says(self):
        def check():
            asked = []
            self.client.linkRequest.connect(asked.append)
            self.qml("ui.focusActivity()")
            self.press("Select", "Left", "Left")
            self.assertEqual(self.focus(), "systemWideLinks")
            self.change(config("Read [the new plan](https://new.example.com)"))
            self.assertEqual(self.focus(), "systemWideLinks")
            self.assertIn("the new plan", self.item("systemWideWhole").property("text"))
            self.inside("systemWideText", 'follow("https://old.example.com")')
            self.assertTrue(self.item("systemWideText").property("visible"))
            self.assertEqual(asked, [])
            self.change(config("No plan"))
            self.assertIn("No plan", self.item("systemWideWhole").property("text"))
            self.assertFalse(self.item("systemWideLinks").isVisible())
            self.assertEqual(self.focus(), "systemWideClose")

        self.run_in("Bigscreen", check, config("Read [the plan](https://old.example.com)"))

    def test_screen_reader_gets_the_whole_text_without_markup(self):
        self.addCleanup(QAccessible.setActive, QAccessible.isActive())
        QAccessible.setActive(True)
        text = (
            "**Tonight** see [the plan](https://plan.example.com)\n"
            + "Many words in this line. " * 6
            + "\n"
        )

        def check():
            whole = self.client.systemWideText()["words"]
            self.assertTrue(whole.startswith("Tonight see the plan\nMany"))
            self.qml("ui.focusActivity()")
            self.press("Select")
            self.assertEqual(self.focus(), "systemWidePage")
            page = QAccessible.queryAccessibleInterface(self.item("systemWidePage"))
            self.assertEqual(page.role(), QAccessible.StaticText)
            self.assertEqual(page.text(QAccessible.Name), whole)
            self.assertTrue(page.state().focusable and page.state().focused)
            names = self.read_aloud()
            self.assertEqual(names.count(whole), 1)
            self.assertFalse([name for name in names if "<p" in name or "<span" in name])

        self.run_in("Bigscreen", check, config(text * 30))

    def test_mouse_opens_the_text_and_dismisses_without_taking_the_keyboard(self):
        def check():
            c, bar = self.client, self.item("systemWideBar")
            self.assertTrue(bar.isVisible())
            self.assertGreaterEqual(self.top("chat"), bar.height())
            line = self.item("systemWideLine")
            self.assertTrue(line.property("truncated"))
            self.assertEqual(self.qml("systemWideBar.color.toString()"), "#1f6feb")
            self.assertEqual(QColor(line.property("color")).name(), "#ffffff")
            # What is read aloud is read once.
            self.assertTrue(c._active.system_wide.spoken)
            spoken = {name: self.accessible(name) for name in ("systemWideOpen", "systemWideDismiss")}
            self.assertEqual(
                spoken,
                dict(
                    systemWideOpen=[True, f"System-wide notification. {c.systemWide['line']}"],
                    systemWideDismiss=[True, "Dismiss system-wide notification"],
                ),
            )
            before = self.focus()
            self.click("systemWideOpen")
            self.assertTrue(self.item("systemWideText").property("visible"))
            self.press("Escape")
            self.assertFalse(self.item("systemWideText").property("visible"))
            self.assertEqual(self.focus(), before)
            self.click("systemWideDismiss")
            self.assertFalse(bar.isVisible())
            self.assertEqual(self.focus(), before)
            self.change(config("Another"))
            self.assertTrue(bar.isVisible())
            self.assertFalse(line.property("truncated"))
            self.click("systemWideOpen")
            self.click("systemWideTextDismiss")
            self.assertFalse(bar.isVisible() or self.item("systemWideText").property("visible"))

        self.run_in(
            "Desktop",
            check,
            config("Long words " * 40, BannerColor="#1f6feb", BannerTextColor="white"),
            size=(560, 600),
        )

    def test_keyboard_reaches_the_bar_without_a_player(self):
        def check():
            QTest.keyClick(self.win, Qt.Key_J, Qt.ControlModifier)
            QTest.qWait(80)
            self.assertEqual(self.focus(), "systemWideOpen")
            self.press("Right")
            self.assertEqual(self.focus(), "systemWideDismiss")
            self.press("Return")
            self.assertFalse(self.item("systemWideBar").isVisible())
            self.assertTrue(self.qml("ui.activeFocusItem.visible"))

        self.run_in("Desktop", check)

    def test_viewer_has_the_whole_window_and_silence(self):
        def bright():
            return self.win.grabWindow().pixelColor(1, 1).lightness() > 100

        def check():
            c = self.client
            self.assertTrue(bright())
            self.qml('chat.viewer.present([{id:"file1",name:"a.png",mime:"image/png",kind:"image"}],0)')
            QTest.qWait(150)
            self.assertTrue(self.qml("ui.mediaSurface"))
            self.assertFalse(bright())
            self.change(config("Meanwhile"))
            self.assertFalse(bright())
            self.assertFalse(c._active.system_wide.spoken)
            QTest.keyClick(self.win, Qt.Key_J, Qt.ControlModifier)
            self.assertFalse(self.qml("ui.focusInActivity"))
            self.qml("chat.viewer.close()")
            self.until(lambda: c._active.system_wide.spoken)
            self.assertTrue(bright())

        for mode in ("Desktop", "Bigscreen"):
            with self.subTest(mode):
                self.run_in(mode, check)

    def test_small_window_cuts_nothing_but_the_line(self):
        def check():
            bar, line = self.item("systemWideBar"), self.item("systemWideLine")
            self.assertGreaterEqual(line.height(), line.property("contentHeight"))
            self.assertGreater(bar.height(), line.property("contentHeight"))
            for name in ("systemWideOpen", "systemWideDismiss"):
                item = self.item(name)
                self.assertGreaterEqual(min(item.width(), item.height()), 36, name)
                self.assertLessEqual(item.mapToScene(QPointF(item.width(), 0)).x(), self.win.width())
            self.click("systemWideOpen")
            sheet = self.item("systemWideText")
            self.assertLessEqual(sheet.property("height"), self.win.height())
            close = self.item("systemWideClose")
            self.assertLess(close.mapToScene(QPointF(0, close.height())).y(), self.win.height())

        self.run_in("Desktop", check, config("Words " * 900), size=(560, 360))

    def test_spared_panel_gets_the_color_only_in_an_edge_and_the_icon(self):
        def check():
            self.assertTrue(self.qml("ui.sparePanel"))
            self.assertEqual(self.qml("systemWideBar.color.toString()"), self.qml("ui.panel.toString()"))
            self.assertEqual(QColor(self.item("systemWideEdge").property("color")).name(), "#f2a93b")
            self.assertLess(self.item("systemWideEdge").height(), 6)
            self.assertEqual(self.qml("systemWideBar.symbol.toString()"), "#f2a93b")
            self.assertEqual(self.qml("systemWideBar.ink.toString()"), self.qml("ui.fg.toString()"))
            # A dark color would hide the icon. It gets the lowered white of the text, not a full one.
            for dark in ("black", "#7a0000"):
                self.change(config(BannerColor=dark, BannerTextColor="white"))
                self.assertEqual(self.qml("systemWideBar.symbol.toString()"), self.qml("ui.fg.toString()"))
            self.assertLess(self.qml("ui.fg.hslLightness"), 0.9)

        self.run_in("Bigscreen", check, theme="OLED")


if __name__ == "__main__":
    unittest.main()
