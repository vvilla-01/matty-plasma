"""A web server in front of Mattermost that answers for it, with a page of its own."""

import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from matty.storage import History

if __package__:
    from . import test_session as fixture
else:
    import test_session as fixture

PAGE = b"<html><title>403 Forbidden</title></html>"


class Gateway(unittest.TestCase):
    make_client = fixture.SessionTests.make_client
    until = fixture.SessionTests.until
    login = fixture.SessionTests.login

    @classmethod
    def setUpClass(cls):
        fixture.SessionTests.setUpClass()
        cls.app = QApplication.instance()

    def setUp(self):
        fixture.SessionTests.setUp(self)
        self.other = fixture.Mattermost()
        self.wallet = {}
        vault = self.enterContext(patch("matty.client.Wallet")).return_value
        vault.get.side_effect = lambda site: self.wallet.get(site, {})
        vault.save.side_effect = lambda site, state: self.wallet.update({site: state})
        vault.forget.side_effect = lambda site: self.wallet.pop(site, None)
        for key in ("remember", "cache", "keepOutbox"):
            self.client.setting(key, True)

    def tearDown(self):
        self.other.close()
        fixture.SessionTests.tearDown(self)

    def in_front(self, status=403, server=None):
        """Every request gets this page until the returned context ends."""
        return patch.object(server or self.server, "_dispatch", lambda *_: (status, PAGE))

    def unsent(self):
        """A post that waits for the connection, with its conversation, in memory and on the disk."""
        self.login()
        c, owner = self.client, self.client._active
        owner._connection(False)
        c.send("not sent yet", "")
        self.assertEqual([p["message"] for p in c.posts], ["Hello **Iris**", "not sent yet"])
        self.kept(owner)
        return c, owner

    def kept(self, owner):
        files = History(owner.site, "iris", self.wallet[owner.site]["key"])
        self.assertTrue(files.get("town"))
        self.assertTrue((files.directory / "pending.posts").is_file())
        self.assertIn(owner.site, self.client.config.resume_sites)

    def test_an_open_conversation_and_what_was_not_sent_stay(self):
        c, owner = self.unsent()
        for status in (401, 403, 404, 410):
            with self.subTest(status), self.in_front(status):
                c.load()
                self.until(lambda: not c.api.replies)
                self.assertEqual([p["message"] for p in c.posts], ["Hello **Iris**", "not sent yet"])
                self.assertTrue(c.signedIn and c._catchup.isActive())
                self.kept(owner)
        # Mattermost's own word counts.
        self.server.overrides["GET", "/channels/town/posts"] = (403, {"message": "Gone"})
        c.load()
        self.until(lambda: not c.api.replies)
        self.assertFalse(c.posts or c.outbox.items or c.history.get("town"))

    def test_a_post_that_did_not_get_through_can_be_sent_again(self):
        self.login()
        c = self.client
        with self.in_front():
            c.send("wait for me", "")
            key = c.posts[-1]["id"]
            self.until(lambda: c.posts[-1]["sendError"])
        self.assertEqual((c.posts[-1]["id"], c.currentDraft()), (key, ""))
        self.assertTrue(c.outbox.path.is_file())
        c.resolvePost(key, True)
        self.until(lambda: c.posts[-1]["id"] == "mine")
        self.assertFalse(c.outbox.items)
        # A refusal by Mattermost gives the words back.
        c.send("refused", "")
        self.until(lambda: c.currentDraft() == "refused")
        self.assertFalse(c.outbox.items)

    def test_a_refused_connection_is_checked_again_and_stays_signed_in(self):
        c, owner = self.unsent()
        for status in (401, 403):
            with self.subTest(status), self.in_front(status):
                owner.api.rejected.emit()
                self.until(lambda: not owner.api.replies)
                self.assertFalse(owner.checking or owner.closed)
                self.assertIs(c._active, owner)
                self.kept(owner)
        self.server.token = "another-session"
        owner.api.rejected.emit()
        self.until(lambda: not c.signedIn)
        self.assertEqual((c.error, self.wallet), ("Session expired. Sign in again.", {}))

    def test_a_start_waits_for_the_saved_account(self):
        c, owner = self.unsent()
        c.disconnectServer()
        for status in (401, 403):
            with self.subTest(status), self.in_front(status):
                c.restore()
                self.until(lambda: c.retrying)
                self.assertEqual(c.error, f"HTTP {status}")
                self.kept(owner)
                c.cancel()
        c.restore()
        self.until(lambda: c.online and c.posts and not c.api.replies)
        self.assertEqual(c.unsentCount, 1)

    def test_a_start_with_two_saved_accounts_keeps_both(self):
        c, owner = self.unsent()
        c.chooseServers()
        self.other.token = "second-session"
        c.login(self.other.url, "token", "", self.other.token, "")
        self.until(lambda: c.site == self.other.url and c.online and c.posts and not c.api.replies)
        c.disconnectServer()
        with self.in_front():
            c.restore()
            self.until(lambda: c.site == self.other.url and c.online and c.posts and not c.api.replies)
            waiting = c._accounts[self.server.url]
            self.until(waiting.retry.isActive)
            self.kept(owner)
        waiting.authenticate()
        self.until(lambda: waiting.online)


if __name__ == "__main__":
    unittest.main()
