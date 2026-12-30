"""Thread layout migration and inline replies over the loopback Mattermost transport."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from matty.config import Config, atomic, validate
from matty.storage import History

if __package__:
    from . import test_session as fixture
else:
    import test_session as fixture


class ThreadSettings(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=str(self.home)))
        self.public = self.home / "defaults.json"

    def settings(self, path, **values):
        atomic(path, json.dumps({"settings": values}).encode())

    def test_new_and_legacy_private_defaults_are_inline_until_changed(self):
        cfg = Config()
        self.assertTrue(cfg.settings["showThreadReplies"])
        self.settings(cfg.path, collapsed=True, showTyping=False)
        migrated = Config()
        self.assertFalse(migrated.warning)
        self.assertTrue(migrated.settings["showThreadReplies"])
        self.assertFalse(migrated.settings["showTyping"])
        migrated.settings["showThreadReplies"] = False
        migrated.save()
        saved = json.loads(cfg.path.read_text())["settings"]
        self.assertNotIn("collapsed", saved)
        self.assertFalse(saved["showThreadReplies"])
        self.assertFalse(Config().settings["showThreadReplies"])

    def test_qubes_defaults_and_legacy_private_precedence(self):
        personal = Config().path
        for values, expected in (
            ({"collapsed": True}, False),
            ({"collapsed": False}, True),
            ({"showThreadReplies": False}, False),
            ({"showThreadReplies": True}, True),
        ):
            with self.subTest(values=values):
                self.settings(self.public, **values)
                self.settings(personal, collapsed=True)
                self.assertEqual(Config(self.public).settings["showThreadReplies"], expected)
                # The old inline preference was explicit. A TemplateVM must ignore it.
                self.settings(personal, collapsed=False)
                self.assertTrue(Config(self.public).settings["showThreadReplies"])
                template = Config(self.public, template=True)
                self.assertFalse(template.warning)
                self.assertEqual(template.settings["showThreadReplies"], expected)
                self.public.write_bytes(template.public())
                exported = json.loads(self.public.read_text())["settings"]
                self.assertNotIn("collapsed", exported)
                self.assertEqual(exported["showThreadReplies"], expected)

    def test_invalid_or_conflicting_keys_are_rejected(self):
        for values in (
            {"collapsed": 1},
            {"collapsed": "false"},
            {"showThreadReplies": 0},
            {"showThreadReplies": None},
            {"showThreadReplies": True, "collapsed": True},
            {"collapsed": False, "showThreadReplies": True},
        ):
            for private in (False, True):
                with self.subTest(values=values, private=private), self.assertRaises(ValueError):
                    validate({"settings": values}, private=private)


def post(pid, offset, root=""):
    stamp = fixture.HELLO["create_at"] + offset
    return dict(fixture.HELLO, id=pid, message=pid, root_id=root, create_at=stamp)


class ThreadTimeline(unittest.TestCase):
    # Reuse the local HTTP/WebSocket server without inheriting the other session tests.
    setUp = fixture.SessionTests.setUp
    tearDown = fixture.SessionTests.tearDown
    make_client = fixture.SessionTests.make_client
    until = fixture.SessionTests.until
    login = fixture.SessionTests.login

    @classmethod
    def setUpClass(cls):
        fixture.SessionTests.setUpClass()
        cls.app = fixture.SessionTests.app

    def ids(self):
        return [row["id"] for row in self.client.posts]

    def page(self, requests):
        paths = [r.args[1] for r in requests.call_args_list if "/channels/town/posts?" in r.args[1]]
        return parse_qs(urlsplit(paths[-1]).query)

    def test_busy_thread_keeps_live_replies_during_a_slow_page(self):
        self.login()
        c = self.client
        initial = dict(fixture.HELLO, reply_count=1)
        first = post("first", 1, "hello")
        with patch.object(c, "req") as fetch:
            c.load()
            complete = fetch.call_args.args[2]
            c.updatePost(first)
            c.updatePost(post("second", 2, "hello"))
            c.updatePost(post("third", 3, "older"))
            complete({"posts": {"hello": initial, "first": first}}, "")
            self.assertEqual(self.ids(), ["hello", "first", "second", "third"])
            self.assertEqual(c.posts[0]["reply_count"], 2)
            self.assertIn("Otto", c.posts[2]["replyTo"])
            self.assertEqual(c.posts[3]["replyTo"], "")
            self.assertFalse(c.loading)
            # The page is not asked for again, only the thread that no reply on it belongs to.
            self.assertEqual([call.args[1] for call in fetch.call_args_list[1:]], ["/posts/older/thread"])

    def test_inline_replies_interleave_across_pages_live_events_and_cache(self):
        c = self.client
        self.server.messages = {
            "middle": post("middle", 20),
            "reply": post("reply", 30, "hello"),
            "last": post("last", 40),
        }
        with patch.object(c, "req", wraps=c.req) as requests:
            self.login()
            self.assertEqual(self.page(requests)["collapsedThreads"], ["false"])
            self.assertEqual(self.ids(), ["middle", "reply", "last"])
            # Populate the encrypted cache and its REST watermark without a wallet.
            c.history = History(c.site, c.myId, "ab" * 32)
            c.load()
            self.until(lambda: not c.api.replies)
            self.server.messages = {
                "hello": fixture.HELLO,
                "early": post("early", 10, "hello"),
                "middle": self.server.messages["middle"],
            }
            c.older()
            self.until(lambda: not c.api.replies)
            self.assertEqual(self.page(requests)["before"], ["middle"])
            self.assertEqual(self.page(requests)["collapsedThreads"], ["false"])
        self.assertEqual(self.ids(), ["hello", "early", "middle", "reply", "last"])
        # A parent arriving on the older page must also fill in an existing reply's context.
        for row in (c.posts[1], c.posts[3]):
            self.assertIn("Hello", row["replyTo"])
        self.server.broadcast("posted", post=json.dumps(post("live", 35, "hello")))
        self.until(lambda: "live" in self.ids())
        expected = ["hello", "early", "middle", "reply", "live", "last"]
        self.assertEqual(self.ids(), expected)
        snapshot = c.history.get("town", collapsed=False)
        self.assertEqual([p["id"] for p in snapshot["posts"]], expected)
        self.assertFalse(c.history.get("town", collapsed=True))
        # Read the saved channel before any network callback can refill it.
        self.server.messages = {"catchup": post("catchup", 50, "hello")}
        with patch.object(c, "req", wraps=c.req) as requests:
            c.selectChannel("town")
            self.assertEqual(self.ids(), expected)
            self.assertEqual(self.page(requests)["since"], [str(snapshot["watermark"])])
            self.until(lambda: not c.api.replies)
        self.assertEqual(self.ids(), [*expected, "catchup"])

    def test_grouped_mode_survives_restart_and_can_be_reversed(self):
        self.server.messages["child"] = post("child", 20, "hello")
        self.login()
        c = self.client
        self.assertEqual(self.ids(), ["hello", "child"])
        with patch.object(c, "req", wraps=c.req) as requests:
            c.setting("showThreadReplies", False)
            self.until(lambda: not c.api.replies)
            self.assertEqual(self.page(requests)["collapsedThreads"], ["true"])
        self.assertEqual(self.ids(), ["hello"])
        c.disconnectServer()
        c = self.client = self.make_client()
        self.login()
        self.assertFalse(c.settings["showThreadReplies"])
        self.assertEqual(self.ids(), ["hello"])
        self.server.messages["second"] = post("second", 30, "hello")
        self.server.broadcast("posted", post=json.dumps(self.server.messages["second"]))
        self.until(lambda: "second" in c.raw)
        self.assertEqual(self.ids(), ["hello"])
        c.setting("showThreadReplies", True)
        self.until(lambda: not c.api.replies)
        self.assertEqual(self.ids(), ["hello", "child", "second"])
        self.assertTrue(Config().settings["showThreadReplies"])

    def test_changing_layout_inside_a_thread_keeps_its_draft_separate(self):
        child = post("child", 20, "hello")
        self.server.messages["child"] = child
        self.server.messages["other"] = post("other", 30)
        self.server.overrides["GET", "/users/iris/teams/dev/threads/hello"] = (200, {"is_following": True})
        self.server.overrides["GET", "/posts/hello/thread"] = (
            200,
            {"order": ["child"], "posts": {"hello": fixture.HELLO, "child": child}},
        )
        self.login()
        c = self.client
        c.draft("channel draft")
        c.thread("hello")
        self.until(lambda: not c.api.replies)
        c.draft("reply draft")
        for inline in (False, True):
            c.setting("showThreadReplies", inline)
            self.until(lambda: not c.api.replies)
            self.assertEqual(c.rootId, "hello")
            self.assertEqual(self.ids(), ["hello", "child"])
            self.assertEqual(c.currentDraft(), "reply draft")
        c.thread("")
        self.until(lambda: not c.api.replies)
        self.assertEqual(self.ids(), ["hello", "child", "other"])
        self.assertEqual(c.currentDraft(), "channel draft")
