"""A bearer token of the server's making: when it is asked for, who sees it, and how soon it is gone again."""

import json
import unittest
from unittest.mock import Mock, patch

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from matty.own_token import LONGEST, MARK, UNREADABLE, _let_go, after_unlink, offer, secret
from matty.plugin import ACCOUNT, LIVE, PREFIX, Plugin

if __package__:
    from .test_plugin import Site, fixture
else:
    from test_plugin import Site, fixture

SHOW, NEW = "/me/publish-key/show", "/me/publish-key/new"
NEXT = "aaaaaaaa-0000-4000-8000-000000000002"


class Words(unittest.TestCase):
    def test_what_the_server_offers(self):
        for name, wanted in (
            ("access-can-set-up", "make"),
            ("access-set-up", "show"),
            ("access-token-replaced", "show"),
            ("access", ""),  # Matty Plugin 4.14 and older say nothing about it.
            ("access-whip", ""),
        ):
            with self.subTest(name):
                self.assertEqual(offer(fixture(name)), wanted)
        linked, locked = {"access": "linked"}, {"access": "locked"}
        for odd in (
            linked | {"publishKey": {"canMake": True}},
            locked | {"publishKey": {"made": True}},
            locked | {"publishKey": {"canMake": "yes"}},
            locked | {"publishKey": []},
            {},
        ):
            with self.subTest(odd):
                self.assertEqual(offer(odd), "")

    def test_what_comes_after_unlinking(self):
        for me, wanted in (
            ({"alsoMember": True, "alsoLetIn": True}, "member"),
            ({"alsoLetIn": True}, "letIn"),
            ({"alsoLetIn": False}, "locked"),
            ({}, ""),
            ({"alsoLetIn": "yes"}, ""),
        ):
            with self.subTest(me):
                self.assertEqual(after_unlink(me), wanted)

    def test_the_clipboard_is_told_that_it_is_a_secret(self):
        data = secret("pass")
        # The words that Plasma's clipboard looks for.
        self.assertEqual(data.data("x-kde-passwordManagerHint").data(), b"secret")
        self.assertEqual(data.text(), "pass")

    def test_only_what_matty_copied_goes_with_it(self):
        QApplication.instance() or QApplication([])
        clipboard, data = QGuiApplication.clipboard(), secret("pass")
        clipboard.setMimeData(data)
        clipboard.setText("something else")
        _let_go(data)
        self.assertEqual(clipboard.text(), "something else")
        clipboard.setMimeData(data := secret("pass"))
        _let_go(data)
        self.assertEqual(clipboard.text(), "")


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Site()
        self.p = Plugin(self.api)
        self.own = self.p.ownToken
        self.notices, self.questions = [], []
        self.p.notice.connect(self.notices.append)
        self.own.unlinkAsked.connect(self.questions.append)
        self.addCleanup(self.p.reset)

    def start(self, name, **more):
        self.p.start()
        self.api.resolve("/access", self.access(name, **more))
        if self.p.enabled:
            self.api.resolve("/streams", fixture("snapshot"), etag='"s"')
        self.api.calls.clear()
        self.p._last_check -= 5  # The access is not read again at once.

    def access(self, name, **more):
        return dict(fixture(name), version="4.15.0", **more)

    def asked(self):
        return [(call[0], call[1]) for call in self.api.calls]


class Entering(Case):
    def test_an_older_plugin_offers_nothing(self):
        self.start("access")
        self.assertFalse(self.p.canSetUp or self.own.made or self.own.replaced)
        self.p.setUpStreaming()
        self.own.show(15)
        self.own.copy()
        self.own.renew(15)
        self.assertEqual(self.asked(), [])

    def test_one_press_makes_it_and_opens_where_it_is_shown(self):
        self.start("access-can-set-up")
        self.assertTrue(self.p.canSetUp)
        self.p.setUpStreaming()
        self.assertEqual(self.p.entering, "make")
        # Both ways in wait.
        self.p.setUpStreaming()
        self.p.link("a-token-of-my-own")
        self.p.link("")
        self.assertEqual((self.asked(), self.notices), ([("POST", "/me/publish-key")], []))
        self.api.resolve("/me/publish-key", fixture("publish-key-set-up"))
        self.assertEqual(self.p.entering, "make")
        self.api.resolve("/access", self.access("access-set-up"))
        self.assertEqual((self.p.entering, self.p.section), ("", ACCOUNT))
        self.assertTrue(self.p.enabled and self.own.made)
        self.assertFalse(self.p.canSetUp)
        # It isn't on the screen, and nothing asked for it.
        self.assertEqual(self.own.token, "")
        self.assertNotIn(("POST", SHOW), self.asked())
        self.assertEqual(self.notices, [])

    def test_the_stream_key_is_not_kept(self):
        self.start("access-can-set-up")
        self.p.setUpStreaming()
        with self.assertNoLogs():
            self.api.resolve("/me/publish-key", fixture("publish-key-set-up"))
            self.api.resolve("/access", self.access("access-set-up"))
        kept = repr([vars(self.p), vars(self.own)])
        self.assertNotIn(fixture("publish-key-set-up")["streamKey"], kept)

    def test_the_servers_own_event_can_come_first(self):
        self.start("access-can-set-up")
        self.p.setUpStreaming()
        self.p.event(PREFIX + "me", {})
        self.api.resolve("/access", self.access("access-set-up"))
        self.assertEqual((self.p.entering, self.p.section), ("", ACCOUNT))
        self.p.selectSection(LIVE)
        self.api.resolve("/me/publish-key", fixture("publish-key-set-up"))
        # The late answer does not take the reader back.
        self.assertEqual((self.p.entering, self.p.section), ("", LIVE))

    def read(self, name, **more):
        """The access, read while something else is under way."""
        self.p.refresh()
        self.api.resolve("/access", self.access(name, **more))

    def test_reading_the_access_meanwhile_changes_nothing(self):
        for way, path, name, more, section in (
            (self.p.setUpStreaming, "/me/publish-key", "access-set-up", {}, ACCOUNT),
            (lambda: self.p.link("my-own-token"), "/me/link", "access-whip", {"access": "linked"}, LIVE),
        ):
            for access in ("locked", "letIn"):
                with self.subTest(path, access=access):
                    self.start("access-can-set-up", access=access)
                    # The read that opening the panel starts, and later the one of the Refresh button.
                    self.p.refresh()
                    way()
                    self.api.resolve("/access", self.access("access-can-set-up", access=access))
                    trying = self.p.entering
                    self.assertTrue(trying)
                    self.read("access-can-set-up", access=access)
                    self.assertEqual(self.p.entering, trying)
                    self.api.resolve(path, fixture("publish-key-set-up"))
                    self.assertEqual(self.p.entering, trying)
                    self.api.resolve("/access", self.access(name, **more))
                    self.assertEqual((self.p.entering, self.p.section), ("", section))
                    self.p.reset()
                    self.api.calls.clear()

    def test_a_refusal_is_said_whatever_was_read_meanwhile(self):
        self.start("access-can-set-up")
        for way, path in (
            (self.p.setUpStreaming, "/me/publish-key"),
            (lambda: self.p.link("my-own-token"), "/me/link"),
        ):
            with self.subTest(path):
                self.notices.clear()
                way()
                self.read("access-can-set-up")
                self.api.resolve(path, {"code": "unreachable"}, "Broadcast Box did not answer.", 502)
                self.assertEqual((self.p.entering, self.notices), ("", ["Broadcast Box did not answer."]))
                self.assertTrue(self.p.canSetUp)

    def test_a_yes_that_opened_nothing_can_be_tried_again(self):
        self.start("access-can-set-up")
        self.p.setUpStreaming()
        self.api.resolve("/me/publish-key", fixture("publish-key-set-up"))
        self.api.resolve("/access", self.access("access-can-set-up"))
        self.assertEqual(self.p.entering, "")
        self.assertTrue(self.p.canSetUp)

    def test_a_matty_that_is_kept_out_itself_ends_the_wait(self):
        self.start("access-can-set-up")
        self.p.setUpStreaming()
        self.api.resolve("/me/publish-key", {"code": "app_outdated"}, "This Matty is too old.", 403)
        self.assertEqual(self.p.entering, "")
        self.assertTrue(self.p.appBlocked)

    def test_somebody_let_in_can_make_one_too(self):
        self.start("access-can-set-up", access="letIn")
        self.assertTrue(self.p.enabled and self.p.canSetUp)
        self.p.setUpStreaming()
        self.api.resolve("/me/publish-key", fixture("publish-key-set-up"))
        self.api.resolve("/access", self.access("access-set-up"))
        self.assertEqual((self.p.access, self.p.entering, self.p.section), ("linked", "", ACCOUNT))

    def test_a_refusal_is_said_and_read_again(self):
        self.start("access-can-set-up")
        self.p.setUpStreaming()
        refusal = fixture("refusal-publish-key-guest")
        self.api.resolve("/me/publish-key", refusal, refusal["error"], 403)
        self.assertEqual((self.p.entering, self.notices), ("", [refusal["error"]]))
        # The offer was out of date.
        self.api.resolve("/access", self.access("access"))
        self.assertFalse(self.p.canSetUp)

    def test_a_server_that_is_out_of_reach_can_be_asked_again(self):
        self.start("access-can-set-up")
        self.p.setUpStreaming()
        self.api.resolve("/me/publish-key", {"code": "unreachable"}, "Broadcast Box did not answer.", 502)
        self.assertEqual((self.asked(), self.notices), ([], ["Broadcast Box did not answer."]))
        self.p.setUpStreaming()
        self.assertEqual(self.asked(), [("POST", "/me/publish-key")])

    def test_another_server_ends_the_wait(self):
        self.start("access-can-set-up")
        self.p.setUpStreaming()
        self.p.reset()
        self.assertEqual(self.p.entering, "")
        self.assertFalse(self.p.canSetUp)

    def test_a_token_of_ones_own_still_opens_the_panel(self):
        self.start("access-can-set-up")
        self.p.link("  Bearer my-own-token ")
        self.assertEqual(self.p.entering, "link")
        self.p.setUpStreaming()
        self.assertEqual(self.asked(), [("POST", "/me/link")])
        sent = self.api.resolve("/me/link", {"access": "linked"})
        self.assertEqual(sent[2], {"token": "my-own-token"})
        self.api.resolve("/access", self.access("access-whip", access="linked"))
        self.assertTrue(self.p.enabled)
        self.assertEqual((self.p.entering, self.own.made, self.p.section), ("", False, LIVE))
        self.p.link("")
        self.assertEqual(self.notices, ["Paste your bearer token first."])


class Showing(Case):
    def setUp(self):
        super().setUp()
        self.start("access-set-up")
        self.token = fixture("publish-key-shown")["token"]

    def shown(self, seconds=15):
        self.own.show(seconds)
        self.api.resolve(SHOW, fixture("publish-key-shown"))

    def test_it_is_asked_for_by_a_press_and_goes_by_itself(self):
        self.assertEqual((self.own.token, self.asked()), ("", []))
        self.own.show(15)
        self.assertTrue(self.own.busy)
        self.own.show(15)
        self.assertEqual(self.asked(), [("POST", SHOW)])
        self.api.resolve(SHOW, fixture("publish-key-shown"))
        self.assertEqual((self.own.token, self.own.busy), (self.token, False))
        self.assertEqual(self.own._timer.interval(), 15_000)
        self.own._timer.timeout.emit()
        self.assertEqual(self.own.token, "")
        self.assertEqual((self.asked(), self.notices), ([], []))

    def test_no_page_can_leave_it_up_for_long(self):
        self.shown(600)
        self.assertEqual(self.own._timer.interval(), LONGEST * 1000)

    def test_hide(self):
        self.shown()
        self.own.hide()
        self.assertEqual((self.own.token, self.own._timer.isActive()), ("", False))

    def test_hidden_while_it_is_on_its_way(self):
        self.own.show(15)
        self.own.hide()
        self.api.resolve(SHOW, fixture("publish-key-shown"))
        self.assertEqual((self.own.token, self.own.busy), ("", False))

    def test_shown_again_while_it_is_on_its_way(self):
        self.own.show(15)
        self.own.hide()
        self.own.show(15)
        self.assertEqual(self.asked(), [("POST", SHOW)])
        self.api.resolve(SHOW, fixture("publish-key-shown"))
        self.assertEqual((self.own.token, self.own.busy), (self.token, False))

    def test_it_goes_when_the_window_is_out_of_sight(self):
        window = Mock(isExposed=Mock(return_value=True))
        self.own._window = window
        with patch("matty.own_token.isValid", return_value=True):
            self.shown()
            self.assertTrue(self.own._look.isActive())
            for drawn, there in ((True, True), (False, True), (True, True), (False, True), (False, False)):
                window.isExposed.return_value = drawn
                self.own._look.timeout.emit()
                # One picture that comes late is not enough.
                self.assertEqual(bool(self.own.token), there)
        self.assertFalse(self.own._look.isActive())

    def test_another_server_or_page_takes_it_away(self):
        for leave in (self.own.close, self.p.park, self.p.reset):
            with self.subTest(leave.__name__):
                if not self.p.enabled:
                    self.start("access-set-up")
                self.shown()
                leave()
                self.assertEqual(self.own.token, "")
                if self.own.made:
                    self.own.show(15)
                    leave()
                    self.assertFalse(self.own.busy)
                    self.api.resolve(SHOW, fixture("publish-key-shown"))
                    self.assertEqual(self.own.token, "")
                self.p.reset()
                self.api.calls.clear()

    def test_copy_without_showing(self):
        self.own.copy()
        self.assertEqual(self.asked(), [("POST", SHOW)])
        self.api.resolve(SHOW, fixture("publish-key-shown"))
        self.assertEqual((self.own.token, self.notices), ("", ["Copied"]))
        data = QGuiApplication.clipboard().mimeData()
        self.assertTrue(data.text() == self.token and data.data(MARK) == b"secret")

    def test_copy_what_is_shown_asks_nothing(self):
        self.shown()
        QGuiApplication.clipboard().clear()
        self.own.copy()
        self.assertEqual((self.asked(), self.notices), ([], ["Copied"]))
        self.assertTrue(QGuiApplication.clipboard().text() == self.token == self.own.token)

    def test_a_new_one_takes_the_place_of_the_old(self):
        self.shown()
        self.own.renew(60)
        self.assertEqual((self.own.token, self.asked()), ("", [("POST", NEW)]))
        self.api.resolve(NEW, {"token": NEXT})
        self.assertEqual((self.own.token, self.own._timer.interval()), (NEXT, 60_000))

    def test_a_new_one_does_not_wait_for_the_old(self):
        self.own.show(15)
        self.own.renew(15)
        self.own.renew(15)
        self.assertEqual(self.asked(), [("POST", SHOW), ("POST", NEW)])
        self.api.resolve(SHOW, fixture("publish-key-shown"))
        self.assertEqual((self.own.token, self.own.busy), ("", True))
        self.api.resolve(NEW, {"token": NEXT})
        self.assertEqual((self.own.token, self.own.busy, self.notices), (NEXT, False, []))

    def test_a_press_while_another_is_answered_is_not_lost(self):
        for presses, path, token, shown in (
            ((lambda: self.own.show(15), self.own.copy), SHOW, self.token, True),
            ((self.own.copy, lambda: self.own.show(15)), SHOW, self.token, True),
            ((self.own.copy, self.own.hide), SHOW, self.token, False),
            ((lambda: self.own.renew(15), self.own.copy), NEW, NEXT, True),
            # The old one would be worth nothing by then.
            ((self.own.copy, lambda: self.own.renew(15)), NEW, NEXT, True),
        ):
            QGuiApplication.clipboard().clear()
            self.notices.clear()
            for press in presses:
                press()
            self.api.resolve(path, {"token": token})
            self.assertEqual((self.own.token, self.notices), (token if shown else "", ["Copied"]))
            self.assertTrue(QGuiApplication.clipboard().text() == token)
            self.own.close()
            self.api.calls.clear()

    def test_a_refusal_forgets_what_it_was_wanted_for(self):
        self.own.show(15)
        self.own.copy()
        self.api.resolve(SHOW, {"code": "busy"}, "Try again in a moment.", 503)
        self.assertEqual(self.notices, ["Try again in a moment."])
        self.own.copy()
        self.api.resolve(SHOW, fixture("publish-key-shown"))
        self.assertEqual((self.own.token, self.notices[1:]), ("", ["Copied"]))

    def test_a_refusal_says_nothing_of_the_token(self):
        self.own.show(15)
        self.api.resolve(SHOW, {"code": "session"}, "Sign in to see your bearer token.", 403)
        self.assertEqual((self.own.token, self.own.busy), ("", False))
        self.assertEqual((self.notices, self.asked()), (["Sign in to see your bearer token."], []))
        # What the page shows is out of date.
        self.own.copy()
        self.api.resolve(SHOW, {"code": "not_made"}, "There is none.", 404)
        self.api.resolve("/access", self.access("access-whip", access="linked"))
        self.assertFalse(self.own.made)

    def test_an_answer_that_is_no_token(self):
        for answer in (None, [], {}, {"token": ""}, {"token": 7}, {"token": "a b"}, {"token": "x" * 2049}):
            self.notices.clear()
            self.own.show(15)
            with self.subTest(json.dumps(answer)[:40]):
                self.api.resolve(SHOW, answer)
                self.assertEqual((self.own.token, self.notices), ("", [UNREADABLE]))

    def test_neither_a_file_nor_the_log_gets_it(self):
        with patch("builtins.open", side_effect=AssertionError("a file")), self.assertNoLogs():
            self.shown()
            self.own.copy()
            self.own.renew(15)
            self.api.resolve(NEW, {"token": NEXT})
            self.own.hide()
        self.assertFalse(NEXT in repr(vars(self.own)) or self.token in repr(vars(self.p)))

    def test_an_unknown_answer_does_not_take_it_off_the_page(self):
        self.shown()
        unsure = self.access("access")
        unsure["access"] = "unknown"
        self.p.refreshAccess()
        self.api.resolve("/access", unsure)
        self.assertTrue(self.own.made and self.own.token)
        self.assertEqual(self.p.streamAddress, "https://tv.example.com/api/whip")


class Replaced(Case):
    def test_the_notice_goes_once_the_reader_has_the_new_one(self):
        for take in (lambda: self.own.show(15), self.own.copy):
            self.start("access-token-replaced")
            self.assertTrue(self.own.made and self.own.replaced)
            self.assertEqual((self.asked(), self.notices), ([], []))
            take()
            self.api.resolve(SHOW, self.another())
            self.assertTrue(self.own.replaced)
            self.api.resolve("/access", self.access("access-set-up"))
            self.assertTrue(self.own.made)
            self.assertFalse(self.own.replaced)
            # The page with the token goes on saying it for as long as it is open.
            self.assertEqual(self.own.news, "new")
            self.own.hide()
            self.assertEqual(self.own.news, "new")
            self.own.close()
            self.assertFalse(self.own.news)
            self.p.reset()
            self.api.calls.clear()

    def another(self, token=NEXT):
        return dict(fixture("publish-key-shown"), token=token, replaced=True)

    def test_only_the_answer_may_say_it(self):
        # The password changed, and this very request found out.
        for take in (lambda: self.own.show(15), self.own.copy):
            self.start("access-set-up")
            take()
            self.assertFalse(self.own.news)
            self.api.resolve(SHOW, self.another())
            self.assertEqual((self.own.news, self.own.replaced), ("new", False))
            # Asked for once more, it is not another one than before.
            self.own.hide()
            self.own.show(15)
            self.api.resolve(SHOW, fixture("publish-key-shown"))
            self.assertTrue(self.own.news)
            self.p.reset()
            self.assertFalse(self.own.news)
            self.api.calls.clear()

    def test_one_of_ones_own_making_is_no_news(self):
        self.start("access-set-up")
        self.own.show(15)
        self.api.resolve(SHOW, self.another())
        self.own.renew(15)
        self.assertTrue(self.own.news)
        self.api.resolve(NEW, {"token": NEXT})
        self.assertFalse(self.own.news)

    def test_the_notice_stays_until_somebody_had_the_token(self):
        # The server says no more of it once it has answered, whoever was there to hear.
        for name in ("access-token-replaced", "access-set-up"):
            for take in (lambda: self.own.show(15), self.own.copy):
                for leave in (self.own.close, self.p.park):
                    self.start(name)
                    take()
                    leave()
                    self.api.resolve(SHOW, self.another())
                    self.p.event(PREFIX + "me", {})
                    self.api.resolve("/access", self.access("access-set-up"))
                    self.assertEqual((self.own.token, self.own.busy, self.own.news), ("", False, "new"))
                    self.assertTrue(self.own.replaced)
                    take()
                    self.api.resolve(SHOW, fixture("publish-key-shown"))
                    self.assertEqual((self.own.replaced, self.own.news), (False, "new"))
                    self.own.close()
                    self.assertEqual(self.own.news, "")
                    self.p.reset()
                    self.api.calls.clear()
                    self.notices.clear()

    def test_the_notice_stays_if_it_was_hidden_or_lost_on_the_way(self):
        def hidden():
            self.own.hide()
            self.api.resolve(SHOW, self.another())

        for on_the_way in (hidden, lambda: self.api.resolve(SHOW, None, "Connection timed out.", 0)):
            self.start("access-token-replaced")
            self.own.show(15)
            self.p.event(PREFIX + "me", {})
            self.api.resolve("/access", self.access("access-set-up"))
            on_the_way()
            self.assertEqual((self.own.token, self.own.replaced, self.own.news), ("", True, "new"))
            self.p.reset()
            self.api.calls.clear()

    def test_a_refusal_changes_nothing_about_the_notice(self):
        for name, news in (("access-set-up", ""), ("access-token-replaced", "new")):
            for ask, path in ((self.own.show, SHOW), (self.own.renew, NEW)):
                self.start(name)
                ask(15)
                self.api.resolve(path, {"code": "unreachable"}, "Broadcast Box did not answer.", 502)
                self.assertEqual((self.own.replaced, self.own.news), (bool(news), news))
                self.p.reset()
                self.api.calls.clear()

    def test_what_came_of_a_new_one_is_said_though_the_page_is_gone(self):
        for doc, error, status, news in (
            ({"token": NEXT}, "", 200, "made"),
            (None, "Connection timed out.", 0, "unsure"),
            ({"code": "busy"}, "Try again in a moment.", 503, ""),
        ):
            with self.subTest(news):
                self.start("access-set-up")
                self.notices.clear()
                self.own.renew(15)
                self.own.close()
                self.api.resolve(NEW, doc, error, status)
                self.assertEqual((self.own.token, self.own.replaced, self.own.news), ("", bool(news), news))
                self.assertEqual(self.notices, [error] if error else [])
                self.own.show(15)
                self.api.resolve(SHOW, fixture("publish-key-shown"))
                self.assertFalse(self.own.replaced)
                self.p.reset()
                self.api.calls.clear()

    def test_what_comes_late_says_nothing_of_another_link(self):
        self.start("access-token-replaced")
        self.own.show(15)
        self.p.event(PREFIX + "me", {})
        self.api.resolve("/access", self.access("access-whip", access="linked"))
        self.p._last_check -= 5
        self.p.event(PREFIX + "me", {})
        self.api.resolve("/access", self.access("access-set-up"))
        self.api.resolve(SHOW, self.another())
        self.assertEqual(
            (self.own.made, self.own.token, self.own.replaced, self.own.news), (True, "", False, "")
        )

    def test_what_comes_late_says_nothing_once_the_token_was_seen(self):
        self.start("access-token-replaced")
        self.own.show(15)
        self.own.close()
        self.own.show(15)
        first, second = [call[4] for call in self.api.calls]
        second(self.another(), "", 200, {})
        first(self.another(), "", 200, {})
        self.api.resolve("/access", self.access("access-set-up"))
        self.assertEqual((self.own.token, self.own.replaced, self.own.news), (NEXT, False, "new"))

    def test_replaced_while_the_old_one_is_on_its_way(self):
        self.start("access-set-up")
        self.own.show(15)
        self.p.event(PREFIX + "me", {})
        self.api.resolve("/access", self.access("access-token-replaced"))
        self.assertEqual(self.asked(), [("POST", SHOW)] * 2)
        self.api.resolve(SHOW, fixture("publish-key-shown"))
        self.assertEqual((self.own.token, self.own.busy), ("", True))
        self.api.resolve(SHOW, self.another())
        self.assertEqual((self.own.token, self.own.news), (NEXT, "new"))

    def test_the_old_one_does_not_stay_on_the_screen(self):
        self.start("access-set-up")
        self.own.show(60)
        self.api.resolve(SHOW, fixture("publish-key-shown"))
        self.p.event(PREFIX + "me", {})
        self.api.resolve("/access", self.access("access-token-replaced"))
        self.assertEqual((self.own.token, self.own.replaced), ("", True))


class Unlinking(Case):
    def ask(self, me, error=""):
        self.own.askUnlink()
        self.own.askUnlink()
        self.assertEqual(self.asked(), [("GET", "/me?key=no")])
        self.api.resolve("/me?key=no", me, error, 502 if error else 200)

    def test_the_question_says_what_comes_after(self):
        self.start("access-set-up")
        self.ask({"alsoMember": True})
        self.ask({"alsoLetIn": True})
        self.ask({"alsoLetIn": False})
        self.ask(None, "Not now.")  # The question comes all the same.
        self.assertEqual(self.questions, ["member", "letIn", "locked", ""])
        self.assertEqual(self.notices, [])

    def test_with_a_token_of_ones_own_it_is_as_before(self):
        self.start("access-whip", access="linked")
        self.own.askUnlink()
        self.assertEqual((self.questions, self.asked()), ([""], []))

    def test_the_answer_for_a_page_that_is_gone(self):
        self.start("access-set-up")
        self.own.askUnlink()
        self.own.close()
        self.api.resolve("/me?key=no", {"alsoLetIn": False})
        self.assertEqual(self.questions, [])

    def test_looking_at_the_token_meanwhile_does_not_stop_the_question(self):
        self.start("access-set-up")
        self.own.askUnlink()
        self.own.show(15)
        self.api.resolve("/me?key=no", {"alsoLetIn": True})
        self.assertEqual(self.questions, ["letIn"])
