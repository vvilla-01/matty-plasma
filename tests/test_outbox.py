import os
import unittest
from unittest.mock import patch

from matty.outbox import Outbox
from matty.storage import History

if __package__:
    from . import test_delivery as delivery
else:
    import test_delivery as delivery


class Recovery(unittest.TestCase):
    make_client = delivery.Delivery.make_client
    until = delivery.Delivery.until
    tearDown = delivery.Delivery.tearDown
    confirm = delivery.Delivery.confirm

    @classmethod
    def setUpClass(cls):
        delivery.Delivery.setUpClass()
        cls.app = delivery.Delivery.app

    def setUp(self):
        delivery.Delivery.setUp(self)
        self.vault = self.enterContext(patch("matty.client.Wallet")).return_value
        saved = {}
        self.vault.get.side_effect = lambda url: saved.get(url, {})
        self.vault.save.side_effect = lambda url, state: saved.update({url: state})
        self.client.setting("remember", True)
        self.client.setting("cache", True)
        self.client.setting("keepOutbox", True)
        self.box = self.owner.outbox
        self.path = self.box.path

    def test_isolated_encrypted_restore_requires_review(self):
        c = self.client
        c._attachments.append({"id": "first", "name": "vacation.jpeg", "path": "/do/not/keep"})
        c.send("unconfirmed post", "")
        self.assertNotIn(b"vacation", self.path.read_bytes())
        self.assertNotIn(b"unconfirmed post", self.path.read_bytes())
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        clean = Outbox()
        clean.attach(self.owner.history, self.fail)
        item = next(iter(clean.items.values()))
        self.assertEqual(item.payload(), self.calls[0][1])
        self.assertNotIn("path", item.uploads[0])
        self.assertFalse(item.waiting)
        self.assertTrue(item.error)
        h = self.owner.history
        for other in (
            History("https://else.invalid", h.user, self.owner.key),
            History(h.base, "other", self.owner.key),
            History(h.base, h.user, os.urandom(32).hex()),
        ):
            other.directory = h.directory
            wrong = Outbox()
            wrong.attach(other, self.feedback.append)
            self.assertFalse(wrong.items)
        self.calls[0][0](self.confirm(), "", 201, {})
        self.assertFalse(self.path.exists())

    def test_drain_in_order_and_never_automatically_replay_ambiguous_result(self):
        self.owner._connection(False)
        self.client.send("first", "")
        self.client.send("second", "")
        self.assertTrue(self.path.is_file())
        self.assertFalse(self.calls)
        self.assertEqual(self.client.unsentCount, 2)
        self.owner._connection(True)
        self.assertEqual(len(self.calls), 1)
        self.calls[0][0](None, "Lost receipt", 0, {})
        self.until(lambda: len(self.calls) == 2)
        self.assertEqual(self.calls[1][1]["message"], "second")
        self.calls[1][0](self.confirm(1), "", 201, {})
        self.owner._connection(False)
        self.owner._connection(True)
        self.app.processEvents()
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.client.unsentCount, 1)
        self.client.resolvePost(self.calls[0][1]["pending_post_id"], False)
        self.assertFalse(self.path.exists())

    def test_disabling_clears_and_cancels_offline_dispatch(self):
        self.owner._connection(False)
        self.client.send("pending", "")
        self.client.setting("keepOutbox", False)
        self.assertFalse(self.path.exists())
        self.owner._connection(True)
        self.assertFalse(self.calls)
        self.assertIsNone(self.box.history)
        self.client.setting("keepOutbox", True)
        self.assertTrue(self.path.is_file())
        self.client.setting("cache", False)
        self.assertFalse(self.path.exists())
        self.assertIsNone(self.box.history)

    def test_purge_on_membership_loss_or_wallet_clear(self):
        self.client.send("pending", "")
        self.box.forget(self.client.channelId)
        self.assertFalse(self.path.exists())
        self.client.send("pending", "")
        self.client.forget(self.owner.site)
        self.assertFalse(self.path.exists())
        self.calls[1][0](None, "Late failure", 503, {})
        self.assertFalse(self.path.exists())
