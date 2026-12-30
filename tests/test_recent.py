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

    def test_snapshot_is_detached_reusable_and_bounded(self):
        for channel in range(7):
            self.store(str(channel))
        self.assertIsNone(self.pages.get("0"))
        raw, rendered, _ = self.pages.get("1")
        self.assertEqual(raw["0"]["message"], "text")
        self.assertEqual(rendered, {"text": "html"})
        raw["0"]["message"] = "modified"
        self.assertEqual(self.pages.get("1")[0]["0"]["message"], "text")
        self.store("new")
        self.assertIsNone(self.pages.get("2"))
        self.store("long", PAGE + 1)
        raw, *_ = self.pages.get("long")
        self.assertEqual(len(raw), 100)
        self.assertNotIn("0", raw)

    def test_keep_one_hundred_eligible_messages_with_newer_local_and_ephemeral_rows(self):
        raw = {str(i): dict(id=str(i), channel_id="chat", message="text") for i in range(105)}
        rows = [dict(id=pid, body="html") for pid in raw]
        raw["101"]["channel_id"] = "other"
        raw["102"]["delete_at"] = 1
        raw["103"]["type"] = "system_ephemeral"
        rows[-1]["localOnly"] = True
        self.pages.remember("chat", rows, raw)
        posts, *_ = self.pages.get("chat")
        self.assertEqual(list(posts), [str(i) for i in range(1, 101)])

    def test_reuse_throughout_session_until_invalidated(self):
        with patch("time.monotonic", return_value=10):
            self.store("chat")
        with patch("time.monotonic", return_value=7210):
            self.assertIsNotNone(self.pages.get("chat"))
        self.pages.clear()
        self.assertIsNone(self.pages.get("chat"))

    def test_expanded_formatting_cannot_displace_messages_that_fit(self):
        self.pages.MAX_BYTES = 16 * 1024
        raw = {str(i): dict(id=str(i), channel_id="chat", message="text") for i in range(100)}
        rows = [dict(id=pid, body="html" * 100) for pid in raw]
        self.pages.remember("chat", rows, raw)
        posts, markup, _ = self.pages.get("chat")
        self.assertEqual(posts, raw)
        self.assertFalse(markup)

    def test_reactions_and_byte_eviction(self):
        for fields in ({"type": "system_ephemeral"}, {"delete_at": 1}, {"metadata": {"x" * 2048}}):
            self.store("private", **fields)
            self.assertIsNone(self.pages.get("private"))
        self.pages.MAX_BYTES = 1000
        self.store("big", props="x" * 1001)
        self.assertIsNone(self.pages.get("big"))
        for name in "abc":
            self.store(name, props="x" * 300)
        self.assertIsNone(self.pages.get("a"))
        self.assertIsNotNone(self.pages.get("b"))
        self.pages.reaction("0")
        self.assertIsNone(self.pages.get("c"))
