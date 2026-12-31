"""Loopback read counters, transient events and durable navigation state."""

import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

if __package__:
    from . import test_session as fixture
else:
    import test_session as fixture


class Unreads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.SessionTests.setUpClass()
        cls.app = QApplication.instance()

    setUp = fixture.SessionTests.setUp
    make_client = fixture.SessionTests.make_client
    tearDown = fixture.SessionTests.tearDown
    until = fixture.SessionTests.until
    login = fixture.SessionTests.login

    def send(self, pid, channel="town", mention=False, settle=True, **fields):
        post = dict(
            fixture.HELLO,
            id=pid,
            channel_id=channel,
            create_at=1700000000000,
            message="Never copy this into Unread",
        )
        post.update(fields)
        self.client._active._event(
            "posted", dict(post=post, team_id="dev", mentions=["iris"] if mention else [])
        )
        if settle:
            self.app.processEvents()
        return post

    def test_server_counts_survive_disabled_notifications_and_merge_live_messages(self):
        self.server.channels[0] = dict(fixture.CHANNELS[0], total_msg_count=7)
        self.server.overrides["GET", "/users/me/teams/dev/channels/members"] = (
            200,
            [dict(channel_id="town", msg_count=4, mention_count=1)],
        )
        c = self.client
        c._settings["notifications"] = False
        arrivals = []
        c.unreadArrived.connect(lambda key, mention: arrivals.append((key, mention)))
        self.login()
        self.until(lambda: c.unreadMentions == 1)
        self.assertEqual(c.unreadRows[0]["messages"], 3)
        self.send("second", mention=True)
        self.send("second", mention=True)
        self.send("system", type="system_join_channel")
        self.send("self", user_id="iris")
        self.assertEqual(c.unreadRows[0]["messages"], 4)
        self.assertEqual(c.unreadMentions, 2)
        self.assertEqual(arrivals, [])
        self.assertFalse(c._active.alerts)
        self.assertNotIn("Never copy", repr((c.unreadRows, c._active.unreads)))
        self.assertNotIn(self.server.token, repr(c.unreadRows))
        c._active._event("channel_viewed", dict(channel_id="town", user_id="otto"))
        self.app.processEvents()
        self.assertEqual(c.unreadMentions, 2)
        c._active._event("channel_viewed", dict(channel_id="town", user_id="iris"))
        self.until(lambda: not c.unreadRows)
        self.assertFalse(c.channel["unread"])

    def test_channels_viewed_on_another_device_are_read_here_up_to_their_time(self):
        self.login()
        c, account, redrawn = self.client, self.client._active, []
        self.send("ping", mention=True)
        self.send("dm", channel="direct")
        self.send("later", channel="direct", create_at=1700000000100)
        c.navigation.connect(lambda: redrawn.append(1))
        for times in ({"elsewhere": 1700000000000}, {"town": True, "direct": 0}, {"town": "1"}, [], None):
            account._event("multiple_channels_viewed", {"channel_times": times})
        self.assertFalse(redrawn)
        self.assertEqual(set(account.unreads), {"ping", "dm", "later"})
        times = {"town": 1700000000000, "direct": 1700000000000}
        account._event("multiple_channels_viewed", {"channel_times": times})
        self.until(lambda: len(c.unreadRows) == 1)
        self.assertEqual((set(account.unreads), set(account.alerts)), ({"later"}, {"later"}))
        self.assertFalse(c.channel["unread"])
        row = next(row for row in c.channels if row["id"] == "direct")
        self.assertEqual((row["unread"], row["unreadCount"]), (True, 1))
        # A mark that only the server's counters gave goes as well, and what is read stays untouched.
        c.channel.update(unread=True, unreadCount=4, last_post_at=1600000000000)
        redrawn.clear()
        account._event(
            "multiple_channels_viewed",
            {"channel_times": {"town": 1600000000000, **{f"read{i}": 1600000000000 for i in range(50)}}},
        )
        self.assertFalse(c.channel["unread"])
        self.assertEqual(len(redrawn), 1)

    def test_muting_deletion_and_expired_desktop_notification(self):
        self.server.overrides["GET", "/users/me/teams/dev/channels/members"] = (
            200,
            [dict(channel_id="town", msg_count=1, notify_props={"mark_unread": "mention"})],
        )
        self.login()
        c = self.client
        arrivals = []
        c.unreadArrived.connect(lambda key, mention: arrivals.append((key, mention)))
        self.send("quiet")
        self.assertFalse(c.unreadRows)
        self.assertFalse(arrivals)
        mention = self.send("ping", mention=True)
        self.assertEqual(arrivals, [(c.unreadRows[0]["id"], True)])
        c._active.dismiss("ping")
        self.app.processEvents()
        self.assertEqual(c.unreadMentions, 1)
        c._active._event("post_deleted", dict(post=mention))
        self.until(lambda: not c.unreadRows)
        self.assertFalse(c.unreadMentions)

    def test_a_banner_tells_a_mention_from_what_follows_it(self):
        self.login()
        c, arrivals = self.client, []
        c.unreadArrived.connect(lambda key, mention: arrivals.append(mention))
        self.send("ping", mention=True)
        self.send("chatter")
        self.assertEqual(c.unreadRows[0]["mentions"], 1)
        self.assertEqual(arrivals, [True, False])

    def test_of_two_messages_at_once_the_mention_has_the_banner(self):
        self.login()
        self.server.overrides["GET", "/channels/alerts/members/me"] = (200, {})
        c, arrivals = self.client, []
        self.send("ping", mention=True)
        self.send("chatter", channel="alerts")
        c.unreadArrived.connect(lambda key, mention: arrivals.append((key.split(":")[1], mention)))
        # The rows put the channel with the earlier mention first.
        self.send("help", channel="alerts", mention=True, settle=False)
        self.send("later", create_at=1700000000100)
        self.assertEqual([row["id"].split(":")[1] for row in c.unreadRows], ["town", "alerts"])
        self.assertEqual(arrivals, [("alerts", True)])

    def test_no_banner_for_a_muted_channel_of_a_team_that_was_not_opened(self):
        self.login()
        c, arrivals, asked = self.client, [], []
        c.unreadArrived.connect(lambda key, mention: arrivals.append((key.split(":")[1], mention)))
        request = c._active.request

        def note(method, path, done, body=None):
            if path.endswith("/members/me") and path.startswith("/channels/lab"):
                asked.append(done)
            else:
                request(method, path, done, body)

        self.enterContext(patch.object(c._active, "request", note))
        self.send("one", channel="labquiet")
        self.send("two", channel="labloud")
        self.assertEqual((arrivals, len(asked)), ([], 2))
        asked[0]({"notify_props": {"mark_unread": "mention"}}, "")
        asked[1]({"notify_props": {"mark_unread": "all"}}, "")
        self.app.processEvents()
        self.assertEqual(arrivals, [("labloud", False)])
        self.send("three", channel="labquiet", mention=True)
        self.assertEqual(arrivals[1:], [("labquiet", True)])

    def test_thread_receipts_and_channel_read_are_scoped(self):
        c = self.client
        c._settings["showThreadReplies"] = False
        self.login()
        self.send("reply", mention=True, root_id="hello")
        self.send("dm", channel="direct")
        self.send("another")
        self.assertEqual(
            [(r["thread"], r["direct"]) for r in c.unreadRows],
            [(True, False), (False, True), (False, False)],
        )
        self.assertEqual(c.unreadRows[1]["label"], "Otto")
        thread = c.unreadRows[0]["id"]
        c._active.seen("town", "")
        self.until(lambda: len(c.unreadRows) == 2)
        with patch.object(c, "_open") as opened:
            c.openUnread(thread)
            opened.assert_called_once_with("town", "hello")
        c._active.seen("town", "hello", 1700000000000)
        self.until(lambda: len(c.unreadRows) == 1)
        self.assertTrue(c.unreadRows[0]["direct"])
        c._active._event("user_removed", dict(channel_id="direct", user_id="iris"))
        self.until(lambda: not c.unreadRows)

    def test_reconnect_respects_remote_read_and_keeps_grouped_and_newer_replies(self):
        c = self.client
        c._settings["showThreadReplies"] = False
        self.login()
        self.send("rootping", mention=True)
        self.send("reply", mention=True, root_id="hello")
        self.assertEqual(c.unreadMentions, 2)
        self.server.overrides["GET", "/users/me/teams/dev/channels/members"] = (
            200,
            [dict(channel_id="town", msg_count=1, last_viewed_at=1700000000000)],
        )
        c._sync()
        self.until(lambda: c.unreadMentions == 1 and not c.api.replies)
        self.assertTrue(c.unreadRows[0]["thread"])
        self.assertEqual(set(c._active.alerts), {"reply"})
        self.send("next", mention=True, create_at=1700000000100)
        c._sync()
        self.until(lambda: not c.api.replies)
        self.assertEqual(c.unreadMentions, 2)
        self.assertEqual(set(c._active.unreads), {"next", "reply"})

    def test_server_read_of_root_does_not_depend_on_hidden_reply_timestamp(self):
        c = self.client
        c._settings["showThreadReplies"] = False
        self.login()
        c.channel.update(unread=True, mentions=1, last_post_at=1700000001000)
        c.navigation.emit()
        self.until(lambda: c.unreadMentions == 1)
        c._active.seen("town", "", 1700000000000, inline=False, delivered=True)
        self.until(lambda: not c.unreadRows)

    def test_read_through_one_mention_keeps_newer_equal_timestamp(self):
        self.login()
        c = self.client
        self.send("first", mention=True)
        self.send("second", mention=True)
        c._active.seen("town", "", 1700000000000, "first")
        self.app.processEvents()
        self.assertEqual(list(c._active.unreads), ["second"])
        self.assertEqual(c.unreadMentions, 1)
        self.assertEqual(c.channel["mentions"], 1)
