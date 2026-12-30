"""The desktop app check of Matty Plugin 4.9. Local keys only, no wallet, network or system release."""

import base64
import hashlib
import unittest
import unittest.mock
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication
from test_plugin import Site, fixture

from matty import __version__, attest, computer_key, plugin
from matty.plugin import Plugin

RELEASE = {"manifest": b"matty-release-manifest 1\n", "rsa": b"r" * 512, "mldsa87": b"m" * 4627}
WORD = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="


class Vault(dict):
    """The two calls a computer key uses."""

    def get(self, name):
        return super().get(name, "")

    def save(self, name, value):
        self[name] = value


class ProofTests(unittest.TestCase):
    def test_origin_has_one_spelling(self):
        for site, expected in {
            "https://Chat.Example.com": "https://chat.example.com",
            "https://chat.example.com:443/team": "https://chat.example.com",
            "https://chat.example.com:8443/team": "https://chat.example.com:8443",
            "http://localhost:80": "http://localhost",
            "http://127.0.0.1:8065": "http://127.0.0.1:8065",
            "https://[2001:DB8:0:0:0:0:0:1]:444": "https://[2001:db8::1]:444",
            "https://[::ffff:192.0.2.1]": "https://192.0.2.1",
            "https://xn--bcher-kva.example": "https://xn--bcher-kva.example",
            "https://b\u00fccher.example": "https://xn--bcher-kva.example",
        }.items():
            self.assertEqual(attest.origin(site), expected)
        for site in ("", "ftp://example.com", "chat.example.com"):
            with self.assertRaises(ValueError):
                attest.origin(site)

    def test_signed_text_matches_the_contract_vector(self):
        # The contract gives the manifest's digest and the digest of the text to sign.
        digest = "28b526084ee16e4b19948c7ca88add49ecc3d7e89194f668b612bc6d47cd4fcf"
        text = computer_key.message("https://chat.example.com", "uid-alice", WORD, digest)
        self.assertEqual(
            hashlib.sha256(text).hexdigest(),
            "771be2dbe1fd642a5087f12eaf2b81ae0cfd12c1d741f2adc0cbe26c515522d0",
        )

    def test_a_key_signs_no_other_text(self):
        good = ("https://chat.example.com", "u1", WORD, "0" * 64)
        computer_key.message(*good)
        for place, bad in (
            (0, "https://chat.example.com/path"),
            (0, "ftp://chat.example.com"),
            (1, "u1\nmore"),
            (1, ""),
            (2, "short"),
            (2, WORD + "\n"),
            (3, "0" * 63),
            (3, None),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                computer_key.message(*good[:place], bad, *good[place + 1 :])

    def test_body_verifies_with_the_key_it_carries(self):
        key = computer_key.Key()
        body = attest.body(key, "https://chat.example.com/team", "u-bob", WORD, RELEASE)
        self.assertEqual(set(body), {"challenge", "origin", "desktop"})
        proof = body["desktop"]
        der = base64.b64decode(proof["key"], validate=True)
        public = serialization.load_der_public_key(der)
        public.verify(
            base64.b64decode(proof["signature"], validate=True),
            computer_key.message(
                "https://chat.example.com", "u-bob", WORD, hashlib.sha256(RELEASE["manifest"]).hexdigest()
            ),
            ec.ECDSA(hashes.SHA256()),
        )
        self.assertEqual(
            computer_key.fingerprint(der).replace(":", "").lower(), hashlib.sha256(der).hexdigest()
        )
        self.assertEqual(proof["manifest"].encode(), RELEASE["manifest"])
        self.assertEqual(base64.b64decode(proof["mldsa87"]), RELEASE["mldsa87"])

    def test_one_key_for_each_server_and_account(self):
        vault = Vault()

        def public(site, uid):
            return computer_key.saved(vault, computer_key.entry(site, uid)).public

        first = public("https://a.example", "u1")
        self.assertEqual(first, public("https://a.example", "u1"))
        for site, uid in (("https://b.example", "u1"), ("https://a.example", "u2")):
            self.assertNotEqual(first, public(site, uid))
        # A damaged entry must not silently turn this into a computer nobody approved.
        name = computer_key.entry("https://a.example", "u1")
        vault[name] = '{"private": "damaged"}'
        with self.assertRaises(ValueError):
            public("https://a.example", "u1")
        self.assertEqual(vault[name], '{"private": "damaged"}')

    def test_when_to_prove(self):
        app = {"check": "require", "state": "none", "desktop": "approved"}
        self.assertTrue(attest.wanted(app, "1.0.0"))
        self.assertTrue(attest.wanted(dict(app, check="report", desktop="signed"), "1.0.0"))
        for change in ({"desktop": ""}, {"desktop": "later"}, {"check": "off"}, {"minimum": "999.0.0"}):
            self.assertFalse(attest.wanted(dict(app, **change), "1.0.0"))
        passed = dict(app, state="verified", version="1.0.0")
        self.assertFalse(attest.wanted(passed, "1.0.0", again=True))
        self.assertTrue(attest.wanted(passed, "1.0.1"))
        refused = dict(app, state="unverified")
        self.assertFalse(attest.wanted(refused, "1.0.0"))
        self.assertTrue(attest.wanted(refused, "1.0.0", again=True))

    def test_when_a_proof_earns_the_achievement(self):
        app = {"check": "report", "state": "none", "earn": "plasma"}
        self.assertTrue(attest.earns(app))
        self.assertFalse(
            attest.wanted(app, "1.0.0", again=True), "a server without computers offers no retry"
        )
        for change in (
            {"earn": ""},
            {"earn": "android"},
            {"earn": ["plasma"]},
            {"check": "off"},
            {"minimum": "999.0.0"},
            {"desktop": "approved"},
            {"desktop": "signed"},
        ):
            self.assertFalse(attest.earns(dict(app, **change)))
        self.assertFalse(attest.earns(None))

    def test_server_words_are_plain_and_bounded(self):
        self.assertEqual(attest.reason({"reason": "One\n\u202etwo\x00 three"}), "One two three")
        self.assertLessEqual(len(attest.reason({"reason": "a" * 9000})), attest.REASON_LIMIT)
        self.assertEqual(attest.reason({"reason": ["no"]}), "")


class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Site()
        self.api.base = "https://chat.example.com"
        self.panel = Plugin(self.api)
        self.addCleanup(self.panel.reset)
        self.release = ("verified", "", RELEASE)
        self.enterContext(patch.object(plugin, "installed_release", lambda: self.release))

    def access(self, **app):
        doc = fixture("access-app-desktop")
        doc["app"] = {"check": "require", "desktop": "approved", "state": "none", **app}
        return doc

    def grant(self, **app):
        self.panel.refresh()
        self.api.resolve("/access", self.access(**app))
        self.settle()

    def settle(self):
        self.assertTrue(QThreadPool.globalInstance().waitForDone(4000))
        self.app.processEvents()

    def paths(self):
        return [call[1] for call in self.api.calls if call[1].startswith("/app/")]

    def report(self):
        return self.panel.verificationReport

    def test_proves_while_blocked_then_opens(self):
        self.grant()
        self.assertFalse(self.panel.enabled)
        self.assertEqual(self.report()["sessionState"], "checking")
        call = self.api.resolve("/app/challenge", fixture("app-challenge"))
        self.assertEqual((call[0], call[2]), ("POST", None))
        call = self.api.resolve("/app/attest", fixture("app-attest-desktop-verified"))
        self.assertEqual(call[2]["challenge"], fixture("app-challenge")["challenge"])
        self.assertEqual(call[2]["origin"], "https://chat.example.com")
        self.assertNotIn("chain", call[2])
        self.api.resolve("/access", self.access(state="verified", version=__version__))
        self.settle()
        self.assertTrue(self.panel.enabled)
        self.assertEqual(self.report()["sessionState"], "verified")
        self.assertEqual(self.paths(), [])

    def test_unapproved_computer_shows_its_fingerprint_and_waits(self):
        self.grant()
        self.api.resolve("/app/challenge", fixture("app-challenge"))
        verdict = fixture("app-attest-desktop-unapproved")
        self.api.resolve("/app/attest", verdict)
        self.api.resolve("/access", self.access(state="unverified", reason=verdict["reason"]))
        self.settle()
        status = self.report()
        self.assertEqual(status["sessionState"], "blocked")
        self.assertEqual(status["serverReason"], verdict["reason"])
        self.assertRegex(status["fingerprint"], r"\A(?:[0-9A-F]{2}:){31}[0-9A-F]{2}\Z")
        self.assertTrue(status["canProve"])
        self.grant(state="unverified")
        self.assertEqual(self.paths(), [])
        self.panel.proveAgain()
        self.settle()
        self.assertEqual(self.paths(), ["/app/challenge"])

    def test_a_wallet_that_closes_meanwhile_ends_the_attempt(self):
        self.grant()
        with patch.object(computer_key.Key, "sign", side_effect=RuntimeError("The wallet refused")):
            self.api.resolve("/app/challenge", fixture("app-challenge"))
        self.assertEqual(self.paths(), [])
        report = self.report()
        self.assertIn("Unlock your wallet", report["sessionDetail"])
        self.assertTrue(report["canProve"])

    def test_spent_challenge_is_replaced_once(self):
        self.grant()
        for _ in range(2):
            self.api.resolve("/app/challenge", fixture("app-challenge"))
            self.api.resolve("/app/attest", {"code": "conflict"}, "Spent", 409)
        self.assertEqual(self.paths(), [])
        report = self.report()
        self.assertNotIn("Spent", report["sessionDetail"])
        self.assertEqual(report["serverReason"], "Spent")

    def test_repeated_none_does_not_loop(self):
        self.grant()
        self.api.resolve("/app/challenge", None, "Busy", 503)
        for _ in range(3):
            self.grant()
            self.assertEqual(self.paths(), [])

    def test_only_a_verified_release_asks(self):
        for state in ("unsigned", "failed", "unavailable"):
            self.release = (state, "", None)
            self.panel.reset()
            self.api.calls.clear()
            self.grant()
            self.assertEqual(self.paths(), [])
            self.assertEqual(self.report()["fingerprint"], "")
            self.assertEqual(self.report()["sessionState"], "blocked")

    def test_plugin_that_takes_no_computers_is_never_asked(self):
        self.panel.refresh()
        doc = self.access()
        del doc["app"]["desktop"]
        self.api.resolve("/access", doc)
        self.settle()
        self.assertEqual(self.paths(), [])

    def earn(self, **app):
        """A server where no computer may pass, and an achievement to earn."""
        doc = fixture("access-app-earn")
        doc["app"].update(app)
        self.panel.refresh()
        self.api.resolve("/access", doc)
        self.settle()

    def test_the_achievement_is_earned_without_a_word(self):
        self.earn()
        before = self.report()
        self.assertTrue(self.panel.enabled)
        self.assertNotEqual(before["sessionState"], "checking")
        self.api.resolve("/app/challenge", fixture("app-challenge"))
        call = self.api.resolve(
            "/app/attest",
            {"state": "unverified", "reason": "This server does not accept Matty on a computer."},
        )
        self.assertIn("manifest", call[2]["desktop"])
        self.assertEqual(self.report(), before)
        self.assertEqual(before["fingerprint"], "")
        # Asked for again, it is not tried again. The copy of the release is the same.
        for _ in range(3):
            self.panel._last_check = 0
            self.panel._busy = False
            self.earn()
            self.assertEqual(self.paths(), [])

    def test_an_achievement_that_is_not_answered_is_tried_later(self):
        self.earn()
        before = self.report()
        self.api.resolve("/app/challenge", None, "Busy", 503)
        self.assertEqual(self.report(), before)
        self.earn()
        self.assertEqual(self.paths(), [])
        self.panel._earn_after = 0
        self.earn()
        self.assertEqual(self.paths(), ["/app/challenge"])

    def test_the_achievement_leaves_the_wallet_and_this_computers_key_alone(self):
        account = unittest.mock.Mock()
        account.client.settings = {"remember": True}
        self.panel._account = lambda: account
        own = computer_key.Key()
        with patch.object(plugin, "Wallet") as wallet:
            wallet.return_value.computer.return_value = own
            self.earn()
            self.api.resolve("/app/challenge", fixture("app-challenge"))
            call = self.api.resolve("/app/attest", {"state": "unverified"})
            self.assertNotEqual(call[2]["desktop"]["key"], base64.b64encode(own.public).decode())
            wallet.assert_not_called()

    def test_a_server_that_accepts_computers_gets_no_second_proof(self):
        verdict = fixture("app-attest-desktop-unapproved")
        self.grant(state="unverified", reason=verdict["reason"], earn="plasma")
        self.assertEqual(self.report()["sessionState"], "blocked")
        self.assertEqual(self.paths(), [])

    def test_a_proof_that_opens_the_server_is_never_the_silent_one(self):
        self.grant(earn="plasma")
        self.assertEqual(self.report()["sessionState"], "checking")
        self.assertRegex(self.report()["fingerprint"], r"\A(?:[0-9A-F]{2}:){31}")
        self.api.resolve("/app/challenge", None, "Busy", 503)
        self.assertEqual(self.report()["serverReason"], "Busy")

    def test_the_silent_one_delays_no_other(self):
        self.earn()
        self.api.resolve("/app/challenge", None, "Busy", 503)
        # An administrator lets computers in.
        self.grant()
        self.assertEqual(self.paths(), ["/app/challenge"])
        self.assertEqual(self.report()["sessionState"], "checking")

    def test_a_proof_that_something_waits_for_takes_over_from_the_silent_one(self):
        self.earn()
        late = next(call for call in self.api.calls if call[1] == "/app/challenge")
        self.api.calls.remove(late)
        # An administrator lets computers in while the server has not answered yet.
        self.grant()
        self.assertEqual(self.report()["sessionState"], "checking")
        self.assertRegex(self.report()["fingerprint"], r"\A(?:[0-9A-F]{2}:){31}")
        self.assertEqual(self.paths(), ["/app/challenge"])
        late[4](None, "Busy", 503, {})
        self.assertEqual(self.report()["sessionState"], "checking")
        self.api.resolve("/app/challenge", fixture("app-challenge"))
        self.assertEqual(self.paths(), ["/app/attest"])

    def test_the_achievement_can_be_offered_after_another_proof(self):
        self.grant()
        self.api.resolve("/app/challenge", fixture("app-challenge"))
        self.api.resolve("/app/attest", fixture("app-attest-desktop-unapproved"))
        # An administrator takes computers off again, and this account now counts.
        self.api.calls.clear()
        self.panel._busy = False
        self.earn()
        self.assertEqual(self.paths(), ["/app/challenge"])

    def test_an_unsigned_copy_earns_nothing(self):
        self.release = ("unsigned", "", None)
        self.earn()
        before = self.report()
        self.assertEqual(self.paths(), [])
        self.assertEqual(before["sessionDetail"], self.report()["sessionDetail"])
        self.assertNotIn("no signed release", before["sessionDetail"])

    def test_late_answers_do_not_cross_sessions(self):
        self.grant()
        stale = next(call for call in self.api.calls if call[1] == "/app/challenge")
        self.panel.reset()
        self.api.calls.clear()
        stale[4](fixture("app-challenge"), "", 200, {})
        self.assertEqual(self.api.calls, [])
        self.assertEqual(self.report()["fingerprint"], "")


if __name__ == "__main__":
    unittest.main()
