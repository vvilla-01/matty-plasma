"""Optimistic posts, reaction settings and independent account state."""

import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from matty.config import Config, validate

if __package__:
    from . import test_link_cards as links
    from . import test_session as fixture
else:
    import test_link_cards as links
    import test_session as fixture


class Delivery(unittest.TestCase):
    make_client = fixture.SessionTests.make_client
    until = fixture.SessionTests.until
    tearDown = fixture.SessionTests.tearDown

    @classmethod
    def setUpClass(cls):
        fixture.SessionTests.setUpClass()
        cls.app = QApplication.instance()

    def setUp(self):
        fixture.SessionTests.setUp(self)
        fixture.SessionTests.login(self)
        self.owner = self.client._active
        self.calls = []
        request = self.owner.request

        def dispatch(method, path, callback, body=None):
            if (method, path) == ("POST", "/posts"):
                self.calls.append((callback, body))
            else:
                return request(method, path, callback, body)

        self.enterContext(patch.object(self.owner, "request", dispatch))

    def confirm(self, index=0, **changes):
        return (
            dict(self.calls[index][1], id="server" + str(index), user_id="iris", create_at=2900000 + index)
            | changes
        )

    def test_retry_uses_the_same_pending_id_and_attachments_without_touching_a_new_draft(self):
        c = self.client
        c._attachments.append({"id": "first", "name": "pic.png"})
        c.draft("before")
        c.send("before", "")
        key = c.posts[-1]["id"]
        self.assertTrue(c.sending)
        self.assertFalse(c.composerBusy)
        self.assertEqual(self.calls[0][1]["pending_post_id"], key)
        self.assertEqual(c.currentDraft(), "")
        self.assertFalse(c.attachments)
        self.assertNotIn(key, c.raw)
        self.assertEqual(c._last_delivered()["id"], "hello")
        c.draft("new draft")
        c._attachments.append({"id": "second", "name": "video.mov"})
        self.calls[0][0](None, "Timed out", 0, {})
        self.assertFalse(c.sending)
        self.assertEqual(c.posts[-1]["sendError"], "Timed out")
        c.resolvePost(key, True)
        c.resolvePost(key, True)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[1][1], self.calls[0][1])
        self.assertEqual(self.calls[1][1]["file_ids"], ["first"])
        self.calls[1][0](self.confirm(1), "", 201, {})
        self.assertEqual(c.posts[-1]["id"], "server1")
        self.assertEqual(c.currentDraft(), "new draft")
        self.assertEqual(c.attachments[0]["id"], "second")
        self.assertFalse(c.outbox.items)

    def test_socket_confirmation_beats_late_http_failure(self):
        c = self.client
        c.send("first", "")
        c.send("second", "")
        self.assertNotEqual(self.calls[0][1]["pending_post_id"], self.calls[1][1]["pending_post_id"])
        c.receive("posted", {"post": self.confirm(0)})
        self.calls[0][0](None, "Timed out", 0, {})
        self.calls[1][0](None, "Unavailable", 503, {})
        self.assertEqual([p["message"] for p in c.posts[-2:]], ["first", "second"])
        self.assertEqual(len(c.outbox.items), 1)
        c.resolvePost(c.posts[-1]["id"], False)
        self.assertEqual(c.posts[-1]["id"], "server0")
        self.assertFalse(c.outbox.items)

    def test_confirmed_quit_blocks_new_sends_but_preserves_real_acknowledgements(self):
        c = self.client
        c.send("already submitted", "")
        c.draft("new draft")
        c.begin_shutdown()
        c.send("new draft", "")
        c._enqueue("late shortcut", standalone=True)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(c.outbox.items), 1)
        self.assertEqual(c.currentDraft(), "new draft")
        self.calls[0][0](self.confirm(), "", 201, {})
        self.assertEqual(c.posts[-1]["id"], "server0")
        self.assertFalse(c.outbox.items)

    def test_parked_server_and_thread_do_not_leak_or_replay(self):
        c = self.client
        self.server.overrides["GET", "/posts/hello/thread"] = (200, {"posts": {"hello": fixture.HELLO}})
        self.server.overrides["GET", "/users/iris/teams/dev/threads/hello"] = (200, {"is_following": True})
        c.thread("hello")
        self.until(lambda: not c.loading)
        c.send("private reply", "")
        key = c.posts[-1]["id"]
        c.chooseServers()
        self.assertFalse(c.signedIn)
        self.calls[0][0](None, "Timed out", 0, {})
        self.assertFalse(c.outbox.items)
        self.assertIn(key, self.owner.outbox.items)
        c.resolvePost(key, True)
        self.assertEqual(len(self.calls), 1)
        c.activateServer(self.server.url)
        self.until(lambda: c.signedIn and c.channelId == "town" and not c.loading)
        c.thread("")
        self.until(lambda: not c.loading)
        self.assertNotIn(key, [p["id"] for p in c.posts])
        c.resolvePost(key, True)
        self.assertEqual(len(self.calls), 1)
        c.thread("hello")
        self.until(lambda: not c.loading)
        self.assertEqual(c.posts[-1]["id"], key)
        c._forget_conversation("town")
        self.assertFalse(self.owner.outbox.items)

    def test_stale_snapshot_cannot_erase_confirmed_send_without_cache(self):
        c = self.client
        self.assertIsNone(c.history)
        snapshots = []
        with patch.object(c, "req", side_effect=lambda method, path, cb, *a, **kw: snapshots.append(cb)):
            c.load()
            c.send("delivered", "")
            self.calls[0][0](self.confirm(), "", 201, {})
            snapshots[0]({"posts": {"hello": fixture.HELLO}}, "")
            self.assertEqual(c.posts[-1]["message"], "delivered")
            self.assertEqual([row["id"] for row in c.posts], ["hello", "server0"])
            self.assertFalse(c.outbox.items or c.loading)
            self.assertEqual(len(snapshots), 1)
            # A later refresh includes the same confirmation. It should
            # replace the merged row without appending another copy.
            c.load()
            self.assertEqual(len(snapshots), 2)
            snapshots[1]({"posts": {"hello": fixture.HELLO, "server0": self.confirm()}}, "")
            self.assertEqual([row["id"] for row in c.posts], ["hello", "server0"])
            self.assertFalse(c.loading)

    def test_membership_revocation_and_logout_block_retry(self):
        c = self.client
        c.send("draft", "")
        key = c.posts[-1]["id"]
        self.calls[0][0](None, "Timed out", 0, {})
        c._closing.add(self.owner)
        c.resolvePost(key, True)
        self.assertEqual(len(self.calls), 1)
        c._closing.clear()
        c.draft("newer")
        with patch.object(c, "_sync"):
            self.owner._event("user_removed", {"channel_id": "town", "user_id": "iris"})
        self.assertFalse(self.owner.outbox.items)
        self.assertFalse(c.channelId)
        self.assertFalse(c.drafts)
        self.assertFalse(c.posts)

    def test_confirmation_must_match_owner_and_destination(self):
        c = self.client
        c.send("ours", "")
        key = c.posts[-1]["id"]
        c.updatePost(self.confirm(user_id="otto"))
        self.assertIn(key, c.outbox.items)
        self.calls[0][0](self.confirm(channel_id="foreign"), "", 201, {})
        self.assertIn(key, c.outbox.items)
        self.assertTrue(c.posts[-1]["sendError"])
        c.disconnectServer()
        self.assertFalse(self.owner.outbox.items)

    def test_separate_gif_is_explicit_and_never_uses_draft_or_uploads(self):
        c = self.client
        c.setting("remoteGifs", True)
        c._got_config({"GiphySdkKey": "fixture"}, "")
        c.draft("keep editing")
        c._attachments.append({"id": "first", "name": "photo.jpg"})
        url = "https://media3.giphy.com/media/xyz/giphy.gif"
        c.sendGif(url)
        self.assertFalse(self.calls)
        c.setting("sendGifsImmediately", True)
        c.sendGif("https://unrelated.example/giphy.gif")
        c.sendGif(url)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][1]["message"], f"![gif]({url})")
        self.assertEqual(self.calls[0][1]["file_ids"], [])
        self.calls[0][0](self.confirm(), "", 201, {})
        self.assertEqual(c.currentDraft(), "keep editing")
        self.assertEqual(c.attachments[0]["id"], "first")
        c.setting("remoteGifs", False)
        c.sendGif(url)
        self.assertEqual(len(self.calls), 1)

    def test_typing_privacy_and_previews_apply_live(self):
        c = self.client
        data = {"channel_id": "town", "user_id": "otto"}
        c.receive("typing", data)
        self.assertTrue(c.typing)
        c.setting("showTyping", False)
        c.receive("typing", data)
        self.assertFalse(c.typing)
        with patch.object(self.owner.api, "send") as send:
            c.setting("sendTyping", False)
            c.draft("silent")
            send.assert_not_called()
            c.setting("sendTyping", True)
            c.draft("typing")
            send.assert_called_once()
        c.updatePost(
            dict(fixture.HELLO, message=links.YOUTUBE, metadata={"embeds": [links.embed(links.YOUTUBE)]})
        )
        self.assertTrue(c.posts[0]["linkCard"])
        c.setting("linkPreviews", False)
        self.assertFalse(c.posts[0]["linkCard"])
        self.assertIn(links.YOUTUBE, c.posts[0]["parts"][0]["html"])
        self.assertEqual(Config().settings["linkPreviews"], False)

    def test_quick_reactions_validate_and_do_not_export_my_recents(self):
        c = self.client
        c.setting("doubleTapReaction", "rocket")
        self.assertEqual(c.quickReactions()[0]["name"], "rocket")
        with self.assertRaises(ValueError):
            validate({"settings": {"doubleTapReaction": "<markup>"}})
        c.noteEmoji("joy")
        self.assertEqual(c.quickReactions()[1]["name"], "joy")
        self.assertNotIn("joy", c.config.path.read_text())
        c.chooseServers()
        self.assertNotIn("joy", c.recentEmoji())
