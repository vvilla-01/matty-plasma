"""Social contract checks with an offline Mattermost transport and plugin fixtures."""

import json
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from matty.extras import Extras, award_line, custom_status, last_online, local_time
from matty.plugin import BASE, Plugin


def fixture(name):
    return json.loads((Path(__file__).parent / "fixtures" / "plugin" / f"{name}.json").read_text())


class ProfileText(unittest.TestCase):
    def test_selected_clock_and_fractional_dst_offset(self):
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        zone = {"automaticTimezone": "Asia/Kathmandu", "manualTimezone": "America/New_York"}
        user = {"timezone": zone}
        self.assertIn("New York · 5h behind", local_time(user, now))
        self.assertIn("New York · 4h behind", local_time(user, now.replace(month=7)))
        zone["useAutomaticTimezone"] = "true"
        self.assertIn("Kathmandu · 5h 45m ahead", local_time(user, now))
        zone["automaticTimezone"] = "UTC"
        self.assertTrue(local_time(user, now).endswith("UTC"))
        for bad in ["Bad/City", "../etc", {}, "x" * 1000]:
            zone["automaticTimezone"] = bad
            self.assertEqual(local_time(user, now), "")

    def test_relative_age_and_calendar_boundaries(self):
        now = datetime(2026, 1, 7, 0, 30).timestamp() * 1000
        for minutes, words in [
            (-2, "just now"),
            (0, "just now"),
            (1, "1 min ago"),
            (90, "1 hr ago"),
            (23 * 60, "23 hr ago"),
            (24 * 60, "yesterday"),
            (25 * 60, "2 days ago"),
        ]:
            self.assertEqual(last_online(now - 60000 * minutes, now), words)
        self.assertIn("2025", last_online(now - 86400000 * 10, now))
        for bad in [None, "yesterday", 0, -1, 1e100]:
            self.assertEqual(last_online(bad, now), "")

    def test_expired_custom_status_and_server_names(self):
        status = {"emoji": "desk_cat", "text": "Away", "expires_at": "2020-01-01T10:00:00Z"}
        self.assertFalse(custom_status({"props": {"customStatus": json.dumps(status)}}))
        status["duration"] = "dont_clear"
        self.assertEqual(custom_status({"props": {"customStatus": status}})["glyph"], ":desk_cat:")
        for props in [None, [], {"customStatus": "{bad"}, {"customStatus": 12}]:
            self.assertFalse(custom_status({"props": props}))

    def test_board_details_and_unknown_kind(self):
        rows = fixture("boards")["people"]["u-bob"]["rows"]
        lines = "\n".join(map(award_line, rows))
        for words in [
            "25h watching others",
            "12 upvotes on 3 clips",
            "25 hours watching",
            "On the podium 1 month",
            "#2 in",
            "2026",
        ]:
            self.assertIn(words, lines)
        self.assertEqual(award_line({"kind": "new", "title": "New trophy"}), "New trophy")


class Profiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = SimpleNamespace(
            base="https://invalid.example", token="test", my_id="me", demo=False, request=Mock()
        )
        self.extras = Extras(self.api)
        self.plugin = Plugin(self.api)
        self.plugin._access = {"contract": 4, "access": "linked", "configured": True, "lastSeen": True}
        self.extras.lastSeenRequested.connect(self.plugin.lastSeen)
        self.addCleanup(self.plugin.reset)

    def open(self, uid="friend"):
        self.api.request.reset_mock()
        self.plugin.profile(uid)
        self.extras.profile({"id": uid})
        return {call.args[1]: call.args[2] for call in self.api.request.call_args_list}

    def seen_reads(self):
        return [
            call.args[2]
            for call in self.api.request.call_args_list
            if call.args[1].startswith(BASE + "/people/seen?")
        ]

    def test_no_seen_read_for_self_bot_online_or_unconfirmed(self):
        for uid, bot, presence, permission in [
            ("me", False, "offline", True),
            ("bot", True, "offline", True),
            ("friend", False, "dnd", True),
            ("friend", False, "online", True),
            ("friend", False, "offline", False),
            ("friend", False, "", True),
        ]:
            self.plugin._access["lastSeen"] = permission
            callbacks = self.open(uid)
            callbacks["/api/v4/users/" + uid + "/status"]({"status": presence}, "")
            self.assertFalse(self.seen_reads())
            callbacks["/api/v4/users/" + uid]({"id": uid, "is_bot": bot}, "")
            self.assertFalse(self.seen_reads())

    def test_last_seen_scoped_to_one_opening(self):
        callbacks = self.open()
        callbacks["/api/v4/users/friend"]({"id": "friend"}, "")
        callbacks["/api/v4/users/friend/status"]({"status": "offline", "last_activity_at": 111}, "")
        (reply,) = self.seen_reads()
        reply({"id": "friend", "seen": 222}, "", 200, {})
        self.assertEqual(self.plugin.person("friend")["seen"], 222)
        self.assertEqual(self.extras.state["last"], 111)
        self.plugin.closeProfile()
        self.extras.closeProfile()
        self.open()
        reply({"id": "friend", "seen": 333}, "", 200, {})
        self.assertEqual(self.plugin.person("friend")["seen"], 0)

    def test_late_rest_cannot_override_newer_events_or_reopened_sheet(self):
        old = self.open()
        current = self.open()
        old["/api/v4/users/friend"]({"id": "friend", "nickname": "stale"}, "")
        self.assertNotIn("nickname", self.extras.state["user"])
        self.extras.event("status_change", {"user_id": "friend", "status": "away"})
        self.extras.event("user_updated", {"user": json.dumps({"id": "friend", "nickname": "new"})})
        current["/api/v4/users/friend"]({"id": "friend", "nickname": "old"}, "")
        current["/api/v4/users/friend/status"]({"status": "offline"}, "")
        self.assertEqual(self.extras.state["presence"], "away")
        self.assertEqual(self.extras.state["user"]["nickname"], "new")
        self.assertFalse(self.seen_reads())

    def test_activity_is_scoped_and_steam_url_is_strict(self):
        uid = "acboss00000000000000000000"
        self.plugin._accounts = fixture("accounts")
        account = self.plugin._accounts["people"][uid]
        result = self.plugin.person(uid)
        self.assertEqual(result["steamGame"], "Factorio")
        self.assertEqual(result["links"][0]["url"], account["steam"]["url"])
        self.assertEqual(result["links"][0]["state"], "game")
        account["steam"]["url"] += "?next=https://invalid.example"
        account["activity"] = {"kind": "playing"}
        self.assertFalse(self.plugin.person(uid)["links"][0]["url"])
        self.assertEqual(self.plugin.person(uid)["activity"], "In a game")
        account["activity"] = {"kind": "new", "title": "unrecognized"}
        self.assertFalse(self.plugin.person(uid)["activity"])
        self.plugin._access["access"] = "locked"
        self.assertFalse(self.plugin.person(uid)["steamGame"])
        self.assertFalse(self.plugin.person(uid)["links"])
