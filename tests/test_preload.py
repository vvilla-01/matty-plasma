"""Foreground scheduling, authenticated picture routes and cursor-driven chat refresh."""

import json
import unittest
from unittest.mock import Mock, patch

from PySide6.QtNetwork import QNetworkInformation

from matty.accounts import Account
from matty.plugin import Plugin
from matty.preload import ahead_channels, merge_changes, network_ready, power_saver
from matty.storage import History, ahead_pictures

if __package__:
    from . import test_media_history as fixture
    from . import test_plugin as panel
else:
    import test_media_history as fixture
    import test_plugin as panel


class LoadAhead(unittest.TestCase):
    setUp = fixture.EncryptedMedia.setUp
    collect = fixture.EncryptedMedia.collect
    drain = fixture.EncryptedMedia.drain
    enable = fixture.EncryptedMedia.enable

    @classmethod
    def setUpClass(cls):
        fixture.EncryptedMedia.setUpClass()
        cls.app = fixture.EncryptedMedia.app

    def prepare(self):
        c = self.c
        h = self.enable()
        c._settings["preload"] = True
        c.window = Mock()
        c._channels = [{"id": "elsewhere", "last_post_at": 10}]
        c._teamId = "team"
        c._custom = {"wave": "hands", "music": "notes"}
        self.net = self.enterContext(patch("matty.preload.network_ready", return_value=True))
        self.saving = self.enterContext(patch("matty.preload.power_saver", return_value=False))
        c.req.reset_mock()
        return c, h

    def sent(self, path):
        args = self.c.req.call_args.args
        self.assertEqual(args[0], "GET")
        self.assertTrue(args[1].startswith(path), args[1])
        return args[2]

    @staticmethod
    def attachment():
        return fixture.post(
            channel_id="elsewhere",
            metadata={
                "files": [
                    {"id": "image", "mime_type": "image/png", "has_preview_image": True},
                    {"id": "image2", "mime_type": "image/gif", "has_preview_image": True},
                    {"id": "../unsafe", "mime_type": "image/jpeg", "has_preview_image": True},
                    {"id": "video", "mime_type": "video/mp4", "has_preview_image": False},
                ],
                "reactions": [{"user_id": "someone", "emoji_name": "wave"}],
                "embeds": [{"type": "image", "url": "https://example.invalid/photo"}],
            },
            message="Listen to this :music: :music:",
        )

    def step(self):
        self.c._ahead.timer.stop()
        self.c._ahead.step()

    def test_priority_empty_archived_and_limits(self):
        channels = [{"id": str(i)} for i in range(25)]
        channels[4].update(unread=True)
        channels[8].update(unread=True)
        channels[6].update(delete_at=1)
        channels[11].update(last_post_at=0)
        result = ahead_channels(channels, {"8": 20, "3": 50}, "5")
        ids = [row["id"] for row in result]
        self.assertEqual(len(result), 12)
        self.assertEqual(ids[:3], ["8", "4", "3"])
        self.assertFalse({"5", "6", "11"} & set(ids))

    def test_confined_power_saver_uses_portal_and_never_talks_to_tuned(self):
        with (
            patch("matty.preload.Path.read_text", return_value="user:role:matty_plasma_t:s0"),
            patch("matty.preload.QDBusConnection") as bus,
            patch("matty.preload._power_property", return_value=True) as read,
        ):
            self.assertTrue(power_saver())
            bus.systemBus.assert_not_called()
            self.assertEqual(read.call_args.args[-1], "power-saver-enabled")
            read.return_value = None
            self.assertFalse(power_saver())

    def test_unconfined_power_profile_check_and_power_saver_stops_picture_round(self):
        with (
            patch("matty.preload.Path.read_text", return_value="user:role:unconfined_t:s0"),
            patch("matty.preload.QDBusConnection") as bus,
            patch("matty.preload._power_property", return_value="power-saver") as read,
        ):
            self.assertTrue(power_saver())
            bus.sessionBus.assert_not_called()
            self.assertEqual(read.call_args.args[-1], "ActiveProfile")
            read.return_value = "balanced"
            self.assertFalse(power_saver())
        c, _ = self.prepare()
        c._preload()
        self.sent("/channels/elsewhere/posts?")({"posts": {"parent": self.attachment()}}, "", 200, {})
        c._ahead.power_checked = 0
        self.saving.return_value = True
        self.step()
        self.assertEqual(c.req.call_count, 1)
        self.assertIsNone(c._ahead.scope)

    def test_local_network_budget_gate(self):
        info = Mock()
        info.reachability.return_value = QNetworkInformation.Reachability.Online
        info.isMetered.return_value = info.isBehindCaptivePortal.return_value = False
        with patch.object(QNetworkInformation, "instance", return_value=info):
            self.assertTrue(network_ready())
            info.isMetered.return_value = True
            self.assertFalse(network_ready())
            info.isMetered.return_value = False
            info.reachability.return_value = QNetworkInformation.Reachability.Unknown
            self.assertFalse(network_ready())
            info.reachability.return_value = QNetworkInformation.Reachability.Online
            info.supports.return_value = False
            self.assertFalse(network_ready())

    def test_preload_sequential_private_pictures_and_no_read_receipts(self):
        c, h = self.prepare()
        c._preload()
        self.sent("/channels/elsewhere/posts?per_page=100")(
            {"posts": {"parent": self.attachment()}}, "", 200, {}
        )
        self.assertEqual(c.req.call_count, 1)
        keys = list(ahead_pictures(h.get("elsewhere")))
        avatar = f"users/{fixture.USER}/image?_=0"
        self.assertEqual(keys, [avatar, "files/image/preview", "emoji/hands/image", "emoji/notes/image"])
        data = fixture.png()
        for key in keys:
            self.step()
            callback = self.sent("/" + key)
            self.assertEqual(c.req.call_args.kwargs, {"raw": True, "media": True})
            headers = {"cache-control": "private, no-store"} if key == "emoji/notes/image" else {}
            callback(data, "", 200, headers)
        self.step()
        self.assertEqual(c.req.call_count, 5)
        self.assertEqual(c._channelId, fixture.CID)
        self.assertEqual(c.raw["parent"]["channel_id"], fixture.CID)
        self.drain()
        self.assertFalse(h.get_media("elsewhere", "emoji/notes/image"))
        for key in keys[:-1]:
            self.assertEqual(h.get_media("elsewhere", key), data)
        c._preload()
        self.assertEqual(c.req.call_count, 5)
        c._ahead.last = None
        c._preload()
        # Snapshot is current. The only missing picture was the no-store emoji.
        self.sent("/emoji/notes/image")
        self.assertEqual(c.req.call_count, 6)

    def test_qubes_routing_skips_local_attachment_previews(self):
        c, _ = self.prepare()
        c._settings["disposableLinks"] = True
        c._preload()
        self.sent("/channels/elsewhere/posts?per_page=100")(
            {"posts": {"parent": self.attachment()}}, "", 200, {}
        )
        self.assertIn("emoji/hands/image", c._ahead.images)
        self.assertNotIn("files/image/preview", c._ahead.images)

    def test_hidden_disabled_switched_or_metered_mid_refresh_stops_preloading(self):
        c, h = self.prepare()
        for case in ("session", "disabled", "hidden", "metered", "team", "access", "foreground"):
            with self.subTest(case=case):
                c._ahead.reset()
                c._settings["preload"] = True
                c.window.isActive.return_value = True
                c.window.isVisible.return_value = True
                c._channels = [{"id": "elsewhere", "last_post_at": 10}]
                c._teamId = "team"
                self.net.return_value = True
                c.req.reset_mock()
                c._preload()
                callback = self.sent("/channels/elsewhere/posts?")
                if case == "session":
                    c.sessionEnded.emit()
                elif case == "disabled":
                    c.setting("preload", False)
                elif case == "hidden":
                    c.window.isVisible.return_value = False
                elif case == "metered":
                    self.net.return_value = False
                elif case == "team":
                    c._teamId = "another"
                elif case == "access":
                    c._channels.clear()
                else:
                    c.window.isActive.return_value = False
                callback({"posts": {"parent": self.attachment()}}, "", 200, {})
                self.step()
                self.assertFalse(h.get("elsewhere"))
                self.assertEqual(c.req.call_count, 1)

    def test_late_image_does_not_restore_revoked_data(self):
        c, h = self.prepare()
        c._preload()
        self.sent("/channels/elsewhere/posts?")({"posts": {"parent": self.attachment()}}, "", 200, {})
        self.step()
        pending = self.sent("/users/")
        c._forget_conversation("elsewhere")
        pending(fixture.png(), "", 200, {})
        self.step()
        self.drain()
        self.assertFalse(h.get("elsewhere"))
        self.assertFalse(list(h.directory.glob("*.media")))

    def test_catch_up_after_restart_respects_deletions_edits_and_out_of_order_socket(self):
        c, h = self.prepare()
        c._settings["showThreadReplies"] = False
        rows = [fixture.post(), fixture.post(id="second", create_at=12)]
        h.put(fixture.CID, rows, c.users, collapsed=True, watermark=20)
        c.window.isActive.return_value = False
        c._open(fixture.CID)
        self.assertEqual(len(c.raw), 2)
        callback = self.sent(f"/channels/{fixture.CID}/posts?since=20")
        latest = fixture.post(id="third", create_at=30)
        c.updatePost(latest)
        self.assertEqual(h.get(fixture.CID)["watermark"], 20)
        callback({"posts": {}}, "", 200, {})
        retry = self.sent(f"/channels/{fixture.CID}/posts?since=20")
        self.assertIsNot(callback, retry)
        response = {
            "parent": fixture.post(delete_at=45),
            "second": fixture.post(id="second", create_at=12, update_at=50, message="edited"),
            "third": latest,
        }
        retry({"posts": response, "order": ["second", "third"]}, "", 200, {})
        self.assertEqual(set(c.raw), {"second", "third"})
        self.assertEqual(c.raw["second"]["message"], "edited")
        snap = h.get(fixture.CID)
        self.assertEqual(snap["watermark"], 50)
        self.assertEqual(len(snap["posts"]), 2)
        self.assertFalse(h.get(fixture.CID, collapsed=False))
        c.load()
        self.sent(f"/channels/{fixture.CID}/posts?since=50")(
            {"posts": {str(i): {} for i in range(1000)}}, "", 200, {}
        )
        fresh = self.sent(f"/channels/{fixture.CID}/posts?per_page=100")
        fresh({"posts": {"third": latest}}, "", 200, {})
        self.assertEqual(list(c.raw), ["third"])

    def test_a_new_post_leaves_the_saved_page_and_joins_it_when_the_channel_opens(self):
        c, h = self.prepare()
        c._active = account = Account(c, fixture.SITE, "session", False)
        self.addCleanup(setattr, c, "_active", None)
        account.api.my_id, account.history = fixture.USER, h
        kept = fixture.post(id="kept", channel_id="elsewhere", create_at=12)
        later = fixture.post(id="later", channel_id="elsewhere", create_at=30, user_id="other")

        def saved():
            return [row["id"] for row in h.get("elsewhere").get("posts", ())]

        def save():
            h.put("elsewhere", [kept, dict(kept, id="gone", create_at=13)], c.users, watermark=20)
            self.assertEqual(saved(), ["kept", "gone"])

        for active in (True, False):
            with self.subTest(active=active):
                c._active = account if active else None
                save()
                account.recent.clear()
                account._event("posted", {"post": later})
                self.assertEqual(saved(), ["kept", "gone"])
                account._event("post_deleted", {"post": dict(kept, id="gone")})
                self.assertEqual(saved(), ["kept"])
                account._event("post_edited", {"post": dict(kept, message="Changed", edit_at=40)})
                self.assertEqual(saved(), [])
        c._active = account
        save()
        c._open("elsewhere")
        self.assertEqual([row["id"] for row in c.posts], ["kept", "gone"])
        self.sent("/channels/elsewhere/posts?since=20")({"posts": {"later": later}}, "", 200, {})
        self.assertEqual([row["id"] for row in c.posts], ["kept", "gone", "later"])
        self.assertEqual(saved(), ["kept", "gone", "later"])
        # The page of the channel stays as well while one of its threads is open.
        c._open("elsewhere", "kept")
        account._event("posted", {"post": dict(later, id="reply", root_id="kept", create_at=50)})
        self.assertEqual(saved(), ["kept", "gone", "later"])
        account._event("post_edited", {"post": dict(kept, message="Changed", edit_at=60)})
        self.assertEqual(saved(), [])

    def test_a_channel_counts_as_read_once_the_posts_since_its_saved_ones_are_there(self):
        c, h = self.prepare()
        kept = fixture.post(id="kept", channel_id="elsewhere", create_at=12)
        since, whole = "/channels/elsewhere/posts?since=20", "/channels/elsewhere/posts?per_page=100"

        def views():
            c.visibleState(True, True)
            return sum(call.args[1] == "/channels/members/me/view" for call in c.req.call_args_list)

        # The first is asked again by itself. After the second the whole page is asked for.
        for answers in (((since, 503),), ((since, 400), (whole, 503))):
            with self.subTest(answers=answers):
                h.put("elsewhere", [kept], c.users, watermark=20)
                c._open("elsewhere")
                for path, status in answers:
                    self.sent(path)(None, "Later", status, {})
                self.assertEqual([row["id"] for row in c.posts], ["kept"])
                self.assertEqual(views(), 0)
                # A post that comes meanwhile does not fill the gap before it.
                c.updatePost(fixture.post(id="live", channel_id="elsewhere", create_at=40), fresh=True)
                self.assertEqual([row["id"] for row in c.posts], ["kept", "live"])
                self.assertEqual(views(), 0)
                c.load()
                later = fixture.post(id="later", channel_id="elsewhere", create_at=30)
                self.sent("/channels/elsewhere/posts?")({"posts": {"later": later}}, "", 200, {})
                self.assertEqual(views(), 1)
                c.req.reset_mock()
        # The same holds for what was missed while there was no connection.
        c.load()
        self.sent("/channels/elsewhere/posts?since=")(None, "Later", 503, {})
        c.updatePost(fixture.post(id="next", channel_id="elsewhere", create_at=60), fresh=True)
        self.assertEqual((c.posts[-1]["id"], views()), ("next", 0))
        c.load()
        self.sent("/channels/elsewhere/posts?since=")({"posts": {}}, "", 200, {})
        self.assertEqual(views(), 1)

    def test_an_own_post_leaves_the_saved_page_once_it_is_delivered(self):
        c, h = self.prepare()
        c._active = account = Account(c, fixture.SITE, "session", False)
        self.addCleanup(setattr, c, "_active", None)
        account.api.my_id, account.history, c._teamId = fixture.USER, h, "team"
        for active in (True, False):
            with self.subTest(active=active), patch.object(account, "request") as request:
                c._open("elsewhere")
                h.put("elsewhere", [fixture.post(channel_id="elsewhere")], c.users, watermark=20)
                item = c.outbox.add("elsewhere", "", fixture.USER, "hello", [], 1)
                c._open(fixture.CID)
                c._active = account if active else None
                account.outbox = c.outbox
                c._deliver(account, item)
                answer = item.payload() | {"id": "mine", "user_id": fixture.USER, "create_at": 40}
                request.call_args.args[2](answer, "", 201, {})
                self.assertFalse(c.outbox.items)
                self.assertEqual(len(h.get("elsewhere")["posts"]), 1)

    def test_pre_upgrade_snapshot_serves_its_rows_while_filling_the_larger_page(self):
        c, h = self.prepare()
        c._settings["showThreadReplies"] = False
        cid = fixture.CID
        page = [fixture.post(id=str(i), create_at=i) for i in range(1, 101)]
        old = h.put(cid, page[-60:], c.users, collapsed=True, watermark=100)
        old.pop("page_size")
        h.path(cid).write_bytes(h._seal(json.dumps(old).encode(), h._context(cid)))
        c.window.isActive.return_value = False
        c._open(cid)
        self.assertEqual(len(c.posts), 60)
        self.sent(f"/channels/{cid}/posts?per_page=100")({"posts": {p["id"]: p for p in page}}, "")
        self.assertEqual(len(c.posts), 100)
        self.assertEqual(len(h.get(cid)["posts"]), 100)
        c._open(cid)
        self.assertEqual(len(c.posts), 100)
        self.sent(f"/channels/{cid}/posts?since=100")

    def test_loaded_older_page_remains_available_beyond_one_page(self):
        c, h = self.prepare()
        page = {
            str(i): fixture.post(id=str(i), create_at=i, message="msg", file_ids=[], metadata={})
            for i in range(1, 201)
        }
        c.load()
        self.sent(f"/channels/{fixture.CID}/posts?per_page=100")(
            {"posts": dict(list(page.items())[100:])}, "", 200, {}
        )
        older = self.sent(f"/channels/{fixture.CID}/posts?per_page=100")
        self.assertIn("before=101", c.req.call_args.args[1])
        older({"posts": dict(list(page.items())[:100])}, "", 200, {})
        self.assertEqual(len(h.get(fixture.CID)["posts"]), 200)
        self.assertEqual(h.get(fixture.CID)["watermark"], 200)

    def test_failed_refresh_retries_visible_chat_and_stops_after_channel_change(self):
        c, h = self.prepare()
        c._settings["showThreadReplies"] = False
        h.put(fixture.CID, [fixture.post()], c.users, collapsed=True, watermark=23)
        c._open(fixture.CID)
        self.sent(f"/channels/{fixture.CID}/posts?since=23")(None, "Offline", 0, {})
        self.assertIn("parent", c.raw)
        self.assertEqual(c._catchup.interval(), 3000)
        self.assertTrue(c._catchup.isActive())
        c.req.reset_mock()
        c.window.isVisible.return_value = False
        c._retry_catchup()
        c.req.assert_not_called()
        c.window.isVisible.return_value = True
        c._retry_catchup()
        self.sent(f"/channels/{fixture.CID}/posts?since=23")(None, "Later", 503, {})
        self.assertEqual(c._catchup.interval(), 10000)
        c._open("elsewhere")
        self.assertFalse(c._catchup.isActive())

    def test_toggle_preload_and_abort_on_window_hide(self):
        from PySide6.QtQuick import QQuickWindow
        from PySide6.QtTest import QTest

        c, _ = self.prepare()
        w = c.window = QQuickWindow()
        self.addCleanup(w.close)
        w.show()
        w.requestActivate()
        self.assertTrue(QTest.qWaitForWindowActive(w, 2000))
        c.req.return_value = reply = Mock()
        c.setting("preload", True)
        self.sent("/channels/elsewhere/posts?")
        self.assertTrue(c._ahead.scope)
        w.hide()
        QTest.qWait(20)
        reply.abort.assert_called_once()
        self.assertIsNone(c._ahead.scope)

    def test_picture_round_and_byte_limits_and_compact_mode(self):
        c, h = self.prepare()
        c._settings["showThreadReplies"] = False
        c._settings["compactMessages"] = True
        rows = [
            self.attachment() | {"id": str(i), "metadata": {"emojis": [{"id": "test" + str(i)}]}}
            for i in range(70)
        ]
        h.put("elsewhere", rows, c.users, collapsed=True, watermark=10)
        with patch("matty.preload.ROUND_BYTES", 12):
            c._preload()
            self.assertEqual(len(c._ahead.images), 59)
            self.sent("/emoji/test69/image")(fixture.png(), "", 200, {})
            self.step()
        self.assertEqual(c.req.call_count, 1)
        self.assertFalse(h.get_media("elsewhere", "emoji/test69/image"))

    def test_chat_byte_bound_minimal_participants_and_account_binding(self):
        c, h = self.prepare()
        person = {
            "id": "person",
            "username": "sample",
            "email": "private@example.invalid",
            "roles": "admin",
        }
        c.users["other"] = dict(person, id="other")
        row = fixture.post(
            participants=[person], metadata={"reactions": [{"user_id": "other", "emoji_name": "music"}]}
        )
        h.put(fixture.CID, [row], c.users)
        snap = h.get(fixture.CID)
        self.assertEqual(snap["posts"][0]["participants"], [{"id": "person"}])
        self.assertEqual(snap["people"]["person"], {"id": "person", "username": "sample"})
        self.assertNotIn("email", snap["people"]["other"])
        other = History(fixture.SITE, "other", fixture.KEY)
        other.directory.mkdir()
        other.path(fixture.CID).write_bytes(h.path(fixture.CID).read_bytes())
        self.assertFalse(other.get(fixture.CID))
        with patch("matty.storage.CHAT_BYTES", h.path(fixture.CID).stat().st_size):
            h.put("other", [fixture.post(channel_id="other")], {})
            self.assertFalse(h.path(fixture.CID).exists())
            self.assertTrue(h.get("other"))

    def test_edits_outside_window_and_deleted_threads(self):
        held = [fixture.post(id=str(i), create_at=i) for i in range(60, 120)]
        held[1]["root_id"] = "60"
        rows = merge_changes(
            held,
            {"60": fixture.post(id="60", delete_at=140), "1": fixture.post(id="1", create_at=1)},
            fixture.CID,
            False,
        )
        self.assertEqual(len(rows), 58)
        self.assertIsNone(merge_changes(held, {"parent": self.attachment()}, fixture.CID, False))

    def test_scoped_name_index_is_bounded_and_never_contains_full_records(self):
        c, h = self.prepare()
        h.put(fixture.CID, [fixture.post(user_id="later")], {})
        people = [
            {"id": uid, "username": uid.upper(), "email": "secret", "roles": "admin", "status": "online"}
            for uid in ("ancient", "other", "later")
        ]
        with patch("matty.storage.PEOPLE", 2):
            c._note_names(people)
            c._save_names()
        fresh = History(fixture.SITE, fixture.USER, fixture.KEY)
        self.assertEqual(list(fresh.names()), ["other", "later"])
        self.assertEqual(fresh.names()["later"], {"id": "later", "username": "LATER"})
        self.assertNotIn(b"LATER", (fresh.directory / "people.kept").read_bytes())
        self.assertEqual(list(fresh.get(fixture.CID)["people"]), ["later"])
        c.setting("cache", False)
        c._save_names()
        self.assertFalse(fresh.directory.exists())

    def test_a_name_is_noted_once_a_conversation_asks_for_it(self):
        """The chat of a stream asks for people whose names are not to be kept for it."""
        c, h = self.prepare()
        c._demo = False
        ids = ["a" * 26, "b" * 26, "c" * 26]
        people = [{"id": uid, "username": uid[0]} for uid in ids]
        c._channels = []
        asked = []
        with patch.object(c, "req", lambda _, path, done, body: asked.append((done, body))):
            c._fetchUsers(ids[:2], note=False)
            c._fetchUsers(ids[:1])
            self.assertEqual(len(asked), 1, "It is on the way")
            asked[0][0](people[:2], None)
            self.assertEqual(list(h.names()), ids[:1])
            c._fetchUsers(ids[1:])
            self.assertEqual([*asked[-1][1]], ids[2:])
            self.assertEqual(list(h.names()), ids[:2])
            asked[-1][0](people[2:], None)
            self.assertEqual(list(h.names()), ids)

    def test_board_and_banner_indices_require_current_access_and_etag_confirmation(self):
        c, h = self.prepare()
        c._settings["preload"] = False
        api = panel.Site()
        api.base, api.token, api.my_id = fixture.SITE, "token", fixture.USER
        owner = Mock(api=api, active=True, history=h, closed=False, client=c)
        p = Plugin(api, account=owner)
        self.addCleanup(p.reset)

        def connect(access):
            p.start()
            api.resolve("/access", dict(panel.fixture("access"), access=access))

        connect("linked")
        for key in ("boards", "banners"):
            p._read(key)
            api.resolve("/" + key, panel.fixture(key), etag='"test"')
            self.assertEqual(h.read_kept(key)["data"], panel.fixture(key))
        self.assertNotIn(b"Dave", (h.directory / "boards.kept").read_bytes())
        self.assertFalse(list(h.directory.glob("accounts.kept")))
        connect("locked")
        p._read("boards")
        self.assertFalse(p.boards or p._banners)
        self.assertFalse(any(call[1] == "/boards" for call in api.calls))
        connect("linked")
        for key in ("boards", "banners"):
            p._read(key)
            self.assertFalse(getattr(p, "_" + key))
            call = api.resolve("/" + key, None, status=304)
            self.assertEqual(call[3]["headers"], {"If-None-Match": '"test"'})
            self.assertEqual(getattr(p, "_" + key), panel.fixture(key))
        connect("linked")
        p._read("boards")
        p._read("banners")
        api.resolve(
            "/boards", panel.fixture("boards"), **{"cache-control": "private,no-store", "etag": '"n"'}
        )
        self.assertFalse(h.read_kept("boards"))
        c.setting("cache", False)
        api.resolve("/banners", None, status=304)
        self.assertFalse(p._banners)
        self.assertFalse(h.directory.exists())
