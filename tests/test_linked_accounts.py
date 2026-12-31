"""Connecting one's own accounts: what is opened, whose answer is taken, and what never leaves here."""

import json
import unittest
from unittest.mock import Mock, patch
from urllib.parse import quote

from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QApplication

from matty import linked_accounts
from matty.linked_accounts import LATE, NOT_OURS, ODD, SCHEME, begin, deliver, encoded, opened, reaches
from matty.plugin import Plugin

if __package__:
    from .test_plugin import Site, fixture
else:
    from test_plugin import Site, fixture

BASE = "https://chat.example.com/mm"
STATE = "0123456789abcdef" * 4
BACK = BASE + "/plugins/ceo.villa.matty/api/v1/{}/callback"
EVIL = "https://other.example.com/plugins/ceo.villa.matty/api/v1/{}/callback"
ME = {
    "isAdmin": False,
    "twitch": {"available": True},
    "steam": {"available": True},
    "hytale": {"available": True, "connected": True, "name": "Steve_Hytale"},
}


def sign_in(service, back=None, state=STATE, start=None, **changes):
    """What the server answers when a sign-in begins."""
    back = back or BACK.format(service)
    if service == "steam":
        url = "https://steamcommunity.com/openid/login?openid.mode=checkid_setup&openid.return_to="
        url += quote(f"{back}?state={state}", safe="")
    else:
        host = {"twitch": "id.twitch.tv", "hytale": "oauth.accounts.hytale.com"}[service]
        url = (
            f"https://{host}/oauth2/authorize?client_id=x&redirect_uri={quote(back, safe='')}&state={state}"
        )
    return {"url": start or url, "finishAt": back, "expiresIn": 600, "returnTo": SCHEME} | changes


def link(service, query, back=BACK):
    """What the page at the end of a sign-in opens."""
    return f"{SCHEME}:/{service}?from={quote(back.format(service), safe='')}&{query}"


class Begin(unittest.TestCase):
    def test_the_address_and_its_state(self):
        for service in ("twitch", "steam", "hytale"):
            answer = sign_in(service)
            self.assertEqual(begin(service, answer, BASE), (answer["url"], STATE))
        # As the real server writes it.
        answer = fixture("twitch-app-connect-browser")
        self.assertEqual(begin("twitch", answer, BASE), (answer["url"], "0" * 64))
        # The same place, written in another way.
        sign_in_at = BACK.format("twitch").replace("chat.example.com", "Chat.Example.com:443")
        begin("twitch", sign_in("twitch", back=sign_in_at), BASE)

    def test_nothing_else_is_opened(self):
        good = sign_in("twitch")["url"]
        for answer in (
            None,
            [],
            {},
            sign_in("twitch", returnTo=""),  # An older server, whose page would end the sign-in.
            sign_in("twitch", returnTo="https"),
            sign_in("twitch", url=7),
            sign_in("twitch", start=good.replace("https:", "http:")),
            sign_in("twitch", start=good.replace("https:", "javascript:")),
            sign_in("twitch", start=good.replace("id.twitch.tv", "id.twitch.tv.example.com")),
            sign_in("twitch", start=good.replace("id.twitch.tv", "eviltwitch.tv")),
            sign_in("twitch", start=good.replace("id.twitch.tv", "id.twitch.tv@example.com")),
            sign_in("twitch", start=good.replace("id.twitch.tv", "me@id.twitch.tv")),
            sign_in("twitch", start=good.replace("id.twitch.tv", "id.twitch.tv:8443")),
            sign_in("twitch", start=good.replace("id.twitch.tv", "id.twitch.tv:x")),
            sign_in("twitch", start=good.replace("id.twitch.tv", "www.id.twitch.tv")),
            sign_in("twitch", start=good.replace("/oauth2/authorize", "/oauth2/authorize/elsewhere")),
            sign_in("twitch", start=good + "\n"),
            sign_in("twitch", start=good + "&é=1"),
            sign_in("twitch", start=good + "\\"),
            sign_in("twitch", start=good + "&x=" + "a" * 8200),
            sign_in("twitch", start=good + "&state=" + STATE),
            sign_in("twitch", start=good + "&redirect_uri=x"),
            sign_in("twitch", state="A" * 64),
            sign_in("twitch", state=""),
            sign_in("twitch", back=BASE + "/elsewhere"),
            sign_in("twitch", back=BACK.format("steam")),
            sign_in("steam", start="https://steamcommunity.com/openid/login?state=" + STATE),
        ):
            with self.subTest(answer=answer), self.assertRaises(ValueError) as refused:
                begin("twitch", answer, BASE)
            self.assertEqual(str(refused.exception), ODD)

    def test_a_sign_in_for_another_server_is_not_opened(self):
        """Its answer would go to whoever began it there."""
        for back in (
            "https://other.example.com/plugins/ceo.villa.matty/api/v1/twitch/callback",
            BACK.format("twitch").replace("https:", "http:"),
            BACK.format("twitch").replace(".com/", ".com:8443/"),
            BACK.format("twitch").replace("/mm/", "/"),
        ):
            with self.subTest(back=back), self.assertRaises(ValueError) as refused:
                begin("twitch", sign_in("twitch", back=back), BASE)
            self.assertIn("signed in at chat.example.com/mm", str(refused.exception))
            self.assertNotIn(STATE, str(refused.exception))

    def test_a_name_with_other_letters(self):
        """The server writes its name as people do, and Matty has it as the network does."""
        back = "https://b\u00fccher.example/plugins/ceo.villa.matty/api/v1/twitch/callback"
        begin("twitch", sign_in("twitch", back=back), "https://xn--bcher-kva.example")
        with self.assertRaises(ValueError):
            begin("twitch", sign_in("twitch", back=back), "https://bucher.example")
        for host in ("b" * 64 + ".example", ".example", "a..example"):
            with self.assertRaises(ValueError):
                begin("twitch", sign_in("twitch", back=back.replace("b\u00fccher.example", host)), BASE)

    def test_a_service_begins_at_its_own_page(self):
        """Steam's others can lead on to a sign-in for somebody else's server."""
        answer = sign_in("steam")
        for page in ("/openid/loginform/", "/openid/login/", "/linkfilter/", "/"):
            with self.subTest(page=page), self.assertRaises(ValueError):
                begin("steam", answer | {"url": answer["url"].replace("/openid/login", page)}, BASE)
        for host in ("hytale.com", "accounts.hytale.com"):
            answer = sign_in("hytale")
            answer["url"] = answer["url"].replace("oauth.accounts.hytale.com", host)
            begin("hytale", answer, BASE)
        answer["url"] = answer["url"].replace(host, "nothytale.com")
        with self.assertRaises(ValueError):
            begin("hytale", answer, BASE)

    def test_addresses_from_the_browser(self):
        self.assertEqual(
            opened(link("steam", "state=a&openid.sig=a%2Bb%3D&from=b")),
            ("steam", BACK.format("steam"), "state=a&openid.sig=a%2Bb%3D&from=b"),
        )
        good = f"{SCHEME}:/steam?from=a&"
        for address in (
            None,
            "",
            f"{SCHEME}:/steam",
            f"{SCHEME}:/steam?",
            f"{SCHEME}:/steam?a=b",
            f"{SCHEME}:/steam?a=b&from=a",
            f"{SCHEME}:/steam?from=&a=b",
            f"{SCHEME}:/steam?from=a",
            good,
            f"{SCHEME}://steam?from=a&a=b",
            f"{SCHEME}:/gitlab?from=a&a=b",
            f"{SCHEME}:/steam/../hytale?from=a&a=b",
            good + "a=b\n",
            good + 'a="b"',
            good + "a=b#c",
            good + "a=\udce9",
            good + "a=" + "b" * 7168,
            good + "a=" + "\u00e9" * 1200,
            good + "a=" + "\u00e9" * 100_000,
            f"{SCHEME}:/steam?from=" + "a" * 2049 + "&a=b",
            "https://chat.example.com/steam?from=a&a=b",
        ):
            self.assertIsNone(opened(address), address)

    def test_addresses_as_kdes_opener_writes_them(self):
        """It writes out spaces and other letters. Every answer is taken as the server's page wrote it."""
        named = "https://b\u00fccher.example/plugins/ceo.villa.matty/api/v1/{}/callback"
        for query, back in (
            (f"error=access_denied&error_description=The%20user%20denied%20you&state={STATE}", BACK),
            (f"code=a%2Bb%3D%26%25%2520&scope=openid%20hytale%3Aprofile&state={STATE}", BACK),
            (f"code=a&state={STATE}", named),
            ("a=%C3%A9%20%E2%82%AC%F0%9F%98%80%C2%85&b=%20", named),
        ):
            with self.subTest(query=query, back=back):
                sent = link("hytale", query, back)
                shown = QUrl(sent).toString()
                self.assertNotEqual(shown, sent)
                self.assertEqual((encoded(shown), encoded(sent)), (sent, sent))
                self.assertEqual(opened(shown), ("hytale", back.format("hytale"), query))

    def test_versions(self):
        for version, least, answer in (
            ("4.16.0", (4, 16), True),
            ("4.16.0+dev", (4, 16), True),
            ("5.0", (4, 16), True),
            ("4.9.9", (4, 11), False),
            ("4.15.9", (4, 16), False),
            ("", (4, 11), False),
            ("next", (4, 11), False),
        ):
            self.assertIs(reaches(version, least), answer, version)


class Accounts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Site()
        self.api.base = BASE
        self.p = Plugin(self.api)
        self.own = self.p.linkedAccounts
        self.opened, self.said, self.back, self.notices = [], [], [], []
        self.own.browse.connect(self.opened.append)
        self.own.said.connect(self.said.append)
        self.own.returned.connect(lambda: self.back.append(1))
        self.p.notice.connect(self.notices.append)

    def tearDown(self):
        self.p.reset()

    def start(self, version="4.16.0", access="linked", me=ME):
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), access=access, version=version))
        self.api.resolve("/streams", fixture("snapshot"), etag='"s"')
        self.api.resolve("/accounts", fixture("accounts"), etag='"a"')
        self.api.calls.clear()
        self.own.show()
        if me is not None:
            self.read(me)

    def read(self, me):
        self.assertEqual(self.api.resolve("/me?key=no", me)[0], "GET")

    def begin(self, service="steam", **changes):
        self.own.start(service)
        sent = self.api.resolve(f"/{service}/app-connect", sign_in(service, **changes))
        self.assertEqual((sent[0], sent[2]), ("POST", {"returnTo": SCHEME}))

    def finish(self, service, query, *here):
        return self.own.finish(service, BACK.format(service), query, *here)

    def row(self, service):
        return next((row for row in self.own.rows if row["service"] == service), None)

    def test_what_is_shown(self):
        self.start(me=None)
        self.assertTrue(self.own.loading)
        self.read(ME)
        self.assertFalse(self.own.loading)
        rows = [(r["service"], r["about"], r["step"]) for r in self.own.rows]
        self.assertEqual(
            rows,
            [
                ("twitch", "Show when you are live on Twitch", "connect"),
                ("steam", "Show your Steam status and game", "connect"),
                ("hytale", "Steve_Hytale", "disconnect"),
            ],
        )
        self.assertEqual((self.own.note, self.own.lost), ("", []))
        self.assertTrue(self.p.accountsOffered)

    def test_the_states_of_an_account(self):
        me = {
            "isAdmin": True,
            "twitch": {
                "available": False,
                "login": "dave_tv",
                "displayName": "Dave\u202e_TV",
                "live": True,
            },
            "steam": {"available": True, "connected": True, "name": "", "hidden": True},
            "hytale": {"available": False, "problem": "The Client ID is wrong."},
        }
        self.start(me=me)
        about = {r["service"]: (r["about"], r["step"]) for r in self.own.rows}
        self.assertEqual(about["twitch"], ("Dave_TV · Live now", "disconnect"))
        self.assertEqual(
            about["steam"], ("Your profile is private, so people here see you as offline", "disconnect")
        )
        self.assertEqual(about["hytale"], ("Not available: The Client ID is wrong.", ""))
        # Only admins hear of what isn't set up, and nobody of what an admin keeps them from.
        self.own.heard()
        self.read(
            me | {"isAdmin": False, "steam": {"available": True, "blocked": True, "lost": {"name": "x"}}}
        )
        self.assertEqual([r["service"] for r in self.own.rows], ["twitch"])
        self.assertEqual(self.own.lost, [])

    def test_somebody_who_is_not_linked_can_still_disconnect(self):
        self.start(access="letIn")
        self.assertEqual([(r["service"], r["step"]) for r in self.own.rows], [("hytale", "disconnect")])
        self.assertIn("linked their stream", self.own.note)
        self.own.start("steam")
        self.assertEqual(self.api.calls, [])

    def test_an_older_server(self):
        self.start(version="4.15.0")
        self.assertIn("4.16.0", self.own.note)
        self.assertIn("4.15.0", self.own.note)
        self.assertIn("They show here as well.", self.own.note)
        self.assertEqual([r["step"] for r in self.own.rows], ["", "", "disconnect"])
        self.own.start("steam")
        self.assertEqual(self.api.calls, [])
        # One that would send the stream key along is not even asked.
        self.p.reset()
        self.start(version="4.10.2", me=None)
        self.assertEqual((self.api.calls, self.own.loading, self.own.rows), ([], False, []))
        self.assertNotIn("show here", self.own.note)
        # The website would not connect them either.
        self.p.reset()
        self.start(version="4.15.0", access="letIn")
        self.assertIn("linked their stream", self.own.note)
        self.assertFalse(self.own.outdated)

    def test_connecting(self):
        self.start()
        self.own.start("steam")
        self.own.start("steam")
        self.assertEqual(len(self.api.calls), 1)
        self.assertEqual(self.row("steam")["working"], "Opening your browser…")
        answer = sign_in("steam")
        self.api.resolve("/steam/app-connect", answer)
        self.assertEqual((self.opened, self.own.waiting), ([answer["url"]], "steam"))
        self.own.reopen()
        self.assertEqual(self.opened, [answer["url"]] * 2)
        query = f"state={STATE}&openid.mode=id_res&openid.sig=a%2Bb%3D"
        self.assertTrue(self.finish("steam", query))
        self.assertEqual((self.own.waiting, self.back), ("", [1]))
        sent = self.api.resolve("/steam/app-finish", {"ok": True, "account": {}})
        self.assertEqual((sent[0], sent[2]), ("POST", {"query": query}))
        self.read(ME | {"steam": {"available": True, "connected": True, "name": "Dave"}})
        self.assertEqual((self.own.told, self.own.problem), ("Steam is connected as Dave.", ""))
        self.assertEqual(self.row("steam")["step"], "disconnect")
        # The page in the browser has a button that opens Matty again. An answer counts once.
        self.assertTrue(self.finish("steam", query))
        self.assertEqual((self.api.calls, self.own.told), ([], "Steam is connected as Dave."))
        # Also after the panel was stopped, because nobody looked at it any more.
        self.p.reset()
        self.assertTrue(self.finish("steam", query))
        self.start()
        self.own.start("twitch")
        self.assertFalse(self.finish("steam", query))

    def test_only_the_answer_to_what_was_started_here_is_taken(self):
        self.start()
        self.assertFalse(self.finish("steam", f"state={STATE}"))
        self.begin("twitch")
        for service, query in (
            ("steam", f"code=a&state={STATE}"),
            ("twitch", f"code=a&state={'f' * 64}"),
            ("twitch", "code=a"),
            ("twitch", f"code=a&state={STATE}&state={STATE}"),
            ("twitch", f"code=a&state={STATE}&state={'f' * 64}"),
        ):
            self.assertFalse(self.finish(service, query), query)
        self.assertEqual((self.api.calls, self.own.waiting), ([], "twitch"))
        self.own.cancel()
        self.assertFalse(self.finish("twitch", f"code=a&state={STATE}"))
        self.assertEqual((self.api.calls, self.own.waiting), ([], ""))

    def test_another_servers_page_cannot_give_it_back(self):
        """A server picks its states. One of them can be somebody's that waits at another server."""
        self.start()
        self.begin("twitch")
        query = f"code=a&state={STATE}"
        for back in (EVIL, BACK.replace("https", "http"), BACK.replace("/mm", ""), "{}", BACK + "/"):
            self.assertFalse(self.own.finish("twitch", back.format("twitch"), query), back)
        self.assertFalse(self.own.finish("twitch", BACK.format("steam"), query))
        self.assertEqual((self.api.calls, self.own.waiting), ([], "twitch"))
        self.assertTrue(self.own.finish("twitch", BACK.format("twitch"), query))
        self.assertFalse(self.own.finish("twitch", EVIL.format("twitch"), query))

    def test_it_is_awaited_until_the_server_has_said(self):
        self.start()
        rested = []
        self.own.rested.connect(lambda: rested.append(self.own.awaited))
        self.begin("steam")
        rested.clear()
        self.finish("steam", f"state={STATE}")
        self.own.hide()
        self.assertEqual((self.own.awaited, self.own.waiting, rested), (True, "", []))
        self.api.resolve("/steam/app-finish", {"ok": True})
        self.assertEqual((self.own.awaited, rested, self.said), (True, [], []))
        self.read(ME | {"steam": {"available": True, "connected": True, "name": "Dave"}})
        self.assertEqual((self.own.awaited, rested), (False, [False]))
        self.assertEqual(self.said, ["Steam is connected as Dave."])
        # The panel is emptied meanwhile, as when the server cannot check the app. The answer still comes.
        for state in ("a" * 64, "b" * 64):
            self.own.show()
            self.read(ME)
            self.begin("steam", state=state)
            self.finish("steam", f"state={state}")
            self.assertTrue(self.own.awaited)
            rested.clear()
            self.own.clear()
            self.assertEqual((self.own.awaited, rested), (False, [False]))
            self.api.resolve("/steam/app-finish", {"code": "blocked"}, "Not you.", 403)
            self.assertFalse(self.own.awaited)
        self.assertEqual(self.said[1:], ["Not you."] * 2)

    def test_the_page_is_closed_while_it_is_read_again(self):
        connected = ME | {"steam": {"available": True, "connected": True, "name": "Dave"}}
        for error, me, trouble, words in (
            ("", connected, "", "Steam is connected as Dave."),
            ("", None, "Offline.", "Steam is connected."),
            ("", ME, "", "The server did not say whether it worked. Try again in a moment."),
            ("Timed out.", connected, "", "Steam is connected as Dave."),
            ("Timed out.", None, "Offline.", "Timed out."),
            ("Timed out.", ME, "", "Timed out."),
        ):
            for closed in (True, False):
                with self.subTest(error=error, trouble=trouble, words=words, closed=closed):
                    self.p.reset()
                    self.said.clear()
                    self.start()
                    self.begin("steam")
                    self.finish("steam", f"state={STATE}")
                    self.api.resolve("/steam/app-finish", {"ok": not error}, error, 0 if error else 200)
                    if closed:
                        self.own.hide()
                    self.api.resolve("/me?key=no", me, trouble, 0 if trouble else 200)
                    self.assertEqual(self.said, [words] if closed else [])
                    if not closed:
                        self.assertIn(words, (self.own.told, self.own.problem))
                    self.assertFalse(self.own.awaited)

    def test_the_next_one_replaces_the_last(self):
        self.start()
        self.begin("twitch")
        self.begin("steam", state="b" * 64)
        self.assertEqual(self.own.waiting, "steam")
        self.assertFalse(self.finish("twitch", f"code=a&state={STATE}"))
        # Two at once: the last one pressed is the one that opens.
        self.own.start("twitch")
        self.own.start("steam")
        self.opened.clear()
        self.api.resolve("/twitch/app-connect", sign_in("twitch"))
        self.assertEqual((self.opened, self.own.waiting), ([], ""))
        self.api.resolve("/steam/app-connect", sign_in("steam"))
        self.assertEqual((len(self.opened), self.own.waiting), (1, "steam"))
        # Cancelled before the server answered.
        self.own.start("twitch")
        self.own.cancel()
        self.api.resolve("/twitch/app-connect", sign_in("twitch"))
        self.assertEqual((len(self.opened), self.own.waiting), (1, ""))

    def test_refusals_say_why(self):
        self.start()
        self.own.start("twitch")
        self.api.resolve("/twitch/app-connect", {"code": "rate_limited"}, "Too many tries.", 429)
        self.assertEqual((self.own.problem, self.opened, self.own.waiting), ("Too many tries.", [], ""))
        self.assertEqual(self.row("twitch")["working"], "")
        self.own.start("twitch")
        self.api.resolve("/twitch/app-connect", sign_in("twitch", returnTo=None))
        self.assertEqual((self.own.problem, self.opened), (ODD, []))
        self.begin("twitch")
        self.assertEqual(self.own.problem, "")
        self.finish("twitch", f"error=access_denied&state={STATE}")
        self.api.resolve("/twitch/app-finish", {"code": "cancelled"}, "You cancelled on Twitch.", 400)
        self.assertEqual((self.own.problem, self.api.calls), ("You cancelled on Twitch.", []))

    def test_an_answer_that_was_lost_may_have_counted(self):
        for error, status, code in (("Connection timed out.", 0, None), ("Used already.", 400, "expired")):
            for worked in (True, False):
                with self.subTest(error=error, worked=worked):
                    self.p.reset()
                    self.start()
                    self.begin("steam")
                    self.finish("steam", f"state={STATE}")
                    self.api.resolve("/steam/app-finish", {"code": code}, error, status)
                    self.assertEqual(self.own.problem, "")
                    held = {"available": True} | ({"connected": True, "name": "Dave"} if worked else {})
                    self.read(ME | {"steam": held})
                    self.assertEqual(self.own.problem, "" if worked else error)
                    self.assertEqual(self.own.told, "Steam is connected as Dave." if worked else "")

    def test_ten_minutes(self):
        self.start()
        self.begin("steam")
        self.assertEqual(self.own._late.interval(), 600_000)
        with patch.object(
            linked_accounts.time, "monotonic", return_value=linked_accounts.time.monotonic() + 601
        ):
            self.assertFalse(self.finish("steam", f"state={STATE}"))
        self.own._ran_out()
        self.assertEqual((self.own.problem, self.own.waiting), (LATE, ""))

    def test_the_page_can_be_closed_meanwhile(self):
        self.start()
        self.begin("steam")
        self.own.hide()
        self.assertEqual((self.own.shown, self.own.waiting), (False, "steam"))
        self.assertTrue(self.finish("steam", f"state={STATE}"))
        self.assertEqual((self.own.shown, self.back), (True, [1]))
        self.own.hide()
        self.read(ME)  # What the page asked for when it came back.
        self.api.resolve("/steam/app-finish", {"ok": True})
        self.api.resolve("/me?key=no", None, "Offline.", 0)
        self.assertEqual(self.said, ["Steam is connected."])

    def test_another_server_is_on_screen(self):
        self.start()
        self.begin("steam")
        self.p.park()
        self.assertTrue(self.finish("steam", f"state={STATE}", False))
        self.api.resolve("/steam/app-finish", {"code": "blocked"}, "An admin has turned it off.", 403)
        self.assertEqual(
            (self.said, self.back, self.own.shown), (["An admin has turned it off."], [], False)
        )

    def test_a_sign_in_ends_with_the_session(self):
        self.start()
        self.begin("steam")
        self.p.reset()
        self.assertEqual((self.own.waiting, self.own.shown), ("", False))
        self.assertFalse(self.finish("steam", f"state={STATE}"))
        self.assertFalse(self.own._late.isActive())

    def test_connected_somewhere_else_meanwhile(self):
        self.start()
        self.begin("steam")
        self.api.calls.clear()
        self.p.event("custom_ceo.villa.matty_me", {})
        self.read(ME | {"steam": {"available": True, "connected": True, "name": "Dave"}})
        self.assertEqual(self.own.waiting, "")

    def test_disconnecting(self):
        self.start()
        self.assertIn("Steve_Hytale", self.own.warning("hytale"))
        self.assertIn("Twitch hours", self.own.warning("twitch"))
        self.own.remove("hytale")
        self.own.remove("hytale")
        sent = self.api.resolve("/hytale/link", {"ok": True})
        self.assertEqual((sent[0], sent[2]), ("DELETE", None))
        self.assertIn("Hytale is disconnected.", self.own.told)
        self.read(ME | {"hytale": {"available": True}})
        self.assertEqual(self.row("hytale")["step"], "connect")
        self.own.remove("hytale")
        self.api.resolve("/hytale/link", {"code": "store"}, "Not now.", 503)
        self.assertEqual((self.own.problem, self.own.told), ("Not now.", ""))
        self.own.remove("gitlab")
        self.own.start("gitlab")
        self.assertEqual(self.api.calls, [])

    def test_an_account_that_somebody_else_connected(self):
        lost = {"available": True, "lost": {"login": "dave_tv", "at": 1794430000000}}
        self.start(me=ME | {"twitch": lost})
        self.assertIn("Your Twitch account dave_tv was connected to another", self.own.lost[0]["words"])
        self.own.dismiss("twitch")
        self.assertEqual(self.api.resolve("/twitch/notice", {"ok": True})[0], "POST")
        self.read(ME)
        self.assertEqual(self.own.lost, [])

    def test_nothing_of_a_sign_in_is_said(self):
        self.start()
        with self.assertNoLogs():
            self.begin("twitch")
            self.finish("twitch", f"code=the-code&state={STATE}")
        self.api.resolve("/twitch/app-finish", None, "", 200)
        self.read(ME)
        said = json.dumps(
            [self.own.problem, self.own.told, self.own.rows, self.own.note, self.said, self.notices]
        )
        for secret in (STATE, "the-code"):
            self.assertNotIn(secret, said)

    def test_the_account_that_waits_gets_it(self):
        self.start()
        self.begin("steam")
        other = Plugin(Site())
        other.api.base = "https://other.example.com"
        client = Mock()
        client.panels.return_value = [(other, True), (self.p, False)]
        self.assertFalse(deliver(client, link("steam", f"state={'f' * 64}")))
        client.feedback.emit.assert_called_once_with(NOT_OURS)
        self.assertEqual(self.own.waiting, "steam")
        self.assertTrue(deliver(client, link("steam", f"state={STATE}")))
        self.assertEqual((self.own.waiting, self.back), ("", []))
        client.feedback.emit.assert_called_once()
        self.assertFalse(deliver(client, "https://example.com"))
        other.reset()


if __name__ == "__main__":
    unittest.main()
