import unittest
from unittest.mock import patch

from matty.recent import PAGE, RecentPages


class RecentPageTests(unittest.TestCase):
    def setUp(self):
        self.pages = RecentPages()

    def store(self, channel, count=1, **fields):
        posts = {
            str(i): dict(id=str(i), channel_id=channel, message="text", **fields) for i in range(count)
        }
        rows = [dict(id=pid, body="html") for pid in posts]
        self.pages.remember(channel, rows, posts)
        posts["0"]["message"] = "modified"

    def test_snapshot_is_detached_single_use_and_bounded(self):
        for channel in range(7):
            self.store(str(channel))
        self.assertIsNone(self.pages.take("0"))
        raw, rendered = self.pages.take("1")
        self.assertEqual(raw["0"]["message"], "text")
        self.assertEqual(rendered, {"text": "html"})
        self.assertIsNone(self.pages.take("1"))
        self.store("long", PAGE + 1)
        raw, _ = self.pages.take("long")
        self.assertEqual(len(raw), PAGE)
        self.assertNotIn("0", raw)

    def test_expiry_edits_reactions_and_byte_eviction(self):
        with patch("matty.recent.time.monotonic", side_effect=[10, 10 + self.pages.TTL]):
            self.store("old")
            self.assertIsNone(self.pages.take("old"))
        for fields in ({"type": "system_ephemeral"}, {"delete_at": 1}, {"metadata": {"x" * 2048}}):
            self.store("private", **fields)
            self.assertIsNone(self.pages.take("private"))
        self.pages.MAX_BYTES = 1000
        self.store("big", props="x" * 1001)
        self.assertIsNone(self.pages.take("big"))
        for name in "abc":
            self.store(name, props="x" * 300)
        self.assertIsNone(self.pages.take("a"))
        self.assertIsNotNone(self.pages.take("b"))
        self.pages.reaction("0")
        self.assertIsNone(self.pages.take("c"))
