"""Concurrent loopback REST and WebSocket sessions with deliberately colliding Mattermost IDs."""

import json
import threading
import unittest
from unittest.mock import patch
from urllib.parse import quote

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from matty.emblem import ROUTE
from matty.linked_accounts import NOT_OURS, SCHEME, deliver
from matty.media import Media
from matty.plugin import BASE, CLIPS, PREFIX

if __package__:
    from . import test_session as fixture
else:
    import test_session as fixture


def post(server, pid, sender="Otto", **fields):
    data = fixture.HELLO | {"id": pid, "create_at": 1797000100450} | fields
    server.broadcast(
        "posted", post=json.dumps(data), sender_name=sender, team_id="dev", mentions='["iris"]'
    )


def action(client, note, kind, text=""):
    session, _, _, channel, root, pid, team, timestamp = note
    client.serverAction(session, kind, channel, root, pid, text, team, timestamp)


def serve_panel(server, color, emblem=b"", **more):
    """Add a plugin with one stream and one clip. Both have a picture in one color."""
    image = QImage(64, 36, QImage.Format_RGB32)
    image.fill(QColor(color))
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    assert image.save(buffer, "PNG")
    picture = bytes(buffer.data())
    artwork = {"emblem": bool(emblem), "ghost": False}
    routes = {
        "/access": dict(access="linked", contract=4, configured=True, version="4.11.0", artwork=artwork),
        "/streams": {"streams": [dict(handle="same", title="Live", stillVersion="1")], **more},
        "/clips": {"clips": [dict(id="same", title="Clip", thumb="1")]},
        "/accounts": {},
        "/stills": picture,
        "/clips/thumb": picture,
    }
    core = server._dispatch

    def dispatch(method, path, body, headers):
        if path == ROUTE and emblem:
            return 200, emblem
        if not path.startswith(BASE):
            return core(method, path, body, headers)
        route = path.removeprefix(BASE)
        return (200, routes[route]) if route in routes else (404, {})

    server._dispatch = dispatch


class MultiServer(unittest.TestCase):
    # Reuse the isolated config, real Qt transport and event loop without inheriting the test cases.
    make_client = fixture.SessionTests.make_client
    until = fixture.SessionTests.until

    @classmethod
    def setUpClass(cls):
        fixture.SessionTests.setUpClass()
        cls.app = QApplication.instance()

    def setUp(self):
        fixture.SessionTests.setUp(self)
        self.other = fixture.Mattermost()
        self.other.token = "second-session"
        self.notes = []
        self.client.serverNotification.connect(lambda *args: self.notes.append(args))
        for name, server in (("Alpha", self.server), ("Beta", self.other)):
            server.messages["hello"] = dict(fixture.HELLO, message=name)
            self.client.saveServer(name, server.url, "")

    def tearDown(self):
        self.client.disconnectServer()
        for server in (self.server, self.other):
            server.close()
            self.assertEqual(server.errors, [])
            for _, path, _, headers in server.calls:
                if path != "/users/login":
                    self.assertEqual(headers.get("authorization"), "Bearer " + server.token)
            for packet in server.frames:
                if packet.get("action") == "authentication_challenge":
                    self.assertEqual(packet["data"], {"token": server.token})
        self.app.processEvents()

    def ready(self, server):
        c = self.client
        self.until(lambda: c.site == server.url and c.online and c.posts and not c.api.replies)

    def connect_both(self):
        c = self.client
        fixture.SessionTests.login(self, "password")
        c.chooseServers()
        self.assertFalse(c.signedIn)
        c.login(self.other.url, "token", "", self.other.token, "")
        self.ready(self.other)
        self.assertEqual({a["url"] for a in c.accounts if a["online"]}, {self.server.url, self.other.url})
        self.assertEqual([a["url"] for a in c.accounts if a["active"]], [self.other.url])

    def test_unread_routes_by_sign_in_and_server_without_consuming_another_server(self):
        self.connect_both()
        c = self.client
        c._settings["notifications"] = False
        post(self.server, "same")
        post(self.other, "same")
        self.until(lambda: c.unreadMentions == 2)
        self.assertFalse(self.notes)
        self.assertEqual({r["siteName"] for r in c.unreadRows}, {"Alpha", "Beta"})
        alpha = next(r["id"] for r in c.unreadRows if r["siteName"] == "Alpha")
        c.openUnread(alpha)
        self.ready(self.server)
        self.assertEqual(c.channelId, "town")
        self.server.broadcast("channel_viewed", channel_id="town", user_id="iris")
        self.until(lambda: c.unreadMentions == 1)
        self.assertEqual(c.unreadRows[0]["siteName"], "Beta")
        with patch.object(c, "_activate") as jump:
            c.openUnread(alpha)
            jump.assert_not_called()
        self.other.broadcast("channel_viewed", channel_id="town", user_id="iris")
        self.until(lambda: not c.unreadRows)
        self.assertFalse(self.notes)

    def test_parked_server_reconciles_membership_without_dropping_direct_messages(self):
        self.connect_both()
        c = self.client
        alpha = c._accounts[self.server.url]
        post(self.server, "lost")
        post(self.server, "dm", channel_id="direct")
        self.until(lambda: len(alpha.unreads) == 2)
        self.server.channels = [fixture.CHANNELS[1]]
        alpha.memberships()
        self.until(lambda: "town" not in alpha.channels and not alpha.api.replies)
        self.assertEqual(set(alpha.unreads), {"dm"})
        self.assertEqual(set(alpha.alerts), {"dm"})
        self.assertTrue(any(r["direct"] and r["siteName"] == "Alpha" for r in c.unreadRows))

    def test_parked_server_alerts_and_drafts_are_isolated_across_switches(self):
        c = self.client
        heard = []
        c.incoming.connect(heard.append)
        fixture.SessionTests.login(self)
        c.draft("Alpha draft")
        c.chooseServers()
        post(self.server, "same")
        self.until(lambda: self.notes)
        c.login(self.other.url, "token", "", self.other.token, "")
        self.ready(self.other)
        self.assertEqual(c.currentDraft(), "")
        c.draft("Beta draft")
        post(self.server, "same")  # replay
        post(self.server, "next")
        post(self.other, "same")
        self.until(lambda: len(self.notes) >= 3)
        first = self.notes[0][0]
        self.assertEqual([n[5] for n in self.notes if n[0] == first], ["same", "next"])
        self.assertEqual([n[5] for n in self.notes if n[0] != first], ["same"])
        self.assertTrue(all(n[1:3] == ("Matty", "New message") for n in self.notes))
        self.assertGreater(c.alertCount, 0)
        self.assertNotIn("next", c.raw)
        self.assertEqual(heard, [True] * 3)  # A replayed message makes no second sound.
        for server, label in ((self.server, "Alpha"), (self.other, "Beta")):
            c.activateServer(server.url)
            self.ready(server)
            self.assertEqual(c.currentDraft(), label + " draft")
            self.assertEqual(c.posts[0]["message"], label)
            self.assertEqual(len(server.sockets), 1)
            self.assertTrue(server.sockets[0].isValid())

    def test_background_thread_actions_use_origin_and_exact_timestamp(self):
        self.connect_both()
        c, a, b = self.client, self.server, self.other
        c._settings["showThreadReplies"] = False
        path = "/users/iris/teams/dev/threads/hello"
        read = path + "/read/1797000100450"
        a.overrides["PUT", read] = (200, {})
        a.overrides["GET", path] = (200, {"is_following": True})
        a.overrides["GET", "/posts/hello/thread"] = (200, {"posts": a.messages})
        post(a, "reply", root_id="hello")
        self.until(lambda: self.notes)
        note = self.notes[0]
        action(c, note, "reply", "answer")
        action(c, note, "read")
        self.until(lambda: "mine" in a.messages and any(r[:2] == ("PUT", read) for r in a.calls))
        self.assertEqual(c.site, b.url)
        self.assertEqual(a.messages["mine"]["message"], "answer")
        self.assertEqual(a.messages["mine"]["root_id"], "hello")
        self.assertFalse(any(r[1] in (read, "/posts") for r in b.calls))
        action(c, note, "open")
        self.ready(a)
        self.assertEqual((c.teamId, c.channelId, c.rootId), ("dev", "town", "hello"))
        self.assertTrue(b.sockets[0].isValid())

    def test_visible_foreground_does_not_silence_background_and_preferences_apply(self):
        self.connect_both()
        c = self.client
        self.other.overrides["POST", "/channels/members/me/view"] = (200, {})
        c.window = type("Active", (), {"isActive": lambda _: True})()
        c.visibleChat = c.atEnd = True
        c.setting("notifyAllDms", False)
        post(self.other, "visible")
        post(self.server, "my-post", user_id="iris")
        post(self.server, "system", type="system_join_channel")
        direct = dict(fixture.HELLO, id="silent", channel_id="direct")
        self.server.broadcast("posted", post=json.dumps(direct), channel_type="D")
        post(self.server, "background")
        self.until(lambda: self.notes and "visible" in c.raw)
        self.assertEqual([n[5] for n in self.notes], ["background"])
        c.setting("notifyAllDms", True)
        self.server.broadcast("posted", post=json.dumps(dict(direct, id="dm")), channel_type="D")
        self.until(lambda: len(self.notes) > 1)
        self.assertEqual(self.notes[-1][3:6], ("direct", "", "dm"))
        c.window = None

    def test_every_message_reaches_the_desktop_while_a_server_is_chosen(self):
        self.connect_both()
        c = self.client
        c.setting("notifyAll", True)
        c.window = type("Active", (), {"isActive": lambda _: True})()
        self.addCleanup(setattr, c, "window", None)
        plain = json.dumps(dict(fixture.HELLO, id="plain"))
        c.chooseServers()  # There is no banner without a workspace.
        self.server.broadcast("posted", post=plain, channel_type="O")
        self.until(lambda: self.notes)
        self.assertEqual([n[5] for n in self.notes], ["plain"])

    def test_every_signed_in_panel_shows_its_own_pictures(self):
        c = self.client
        media = Media(c)
        self.addCleanup(media.clear)
        c.show_pictures(media.previewProvider())
        serve_panel(self.server, "red")
        serve_panel(self.other, "blue")
        self.connect_both()
        parked = c._accounts[self.server.url].plugin
        heard = []
        parked.imagesChanged.connect(lambda: heard.append(1))
        # The same stream, clip and version on both servers. Come back to each once.
        for server, color in ((self.other, "blue"), (self.server, "red"), (self.other, "blue")):
            c.activateServer(server.url)
            self.ready(server)
            panel = c.plugin
            self.assertIsNot(panel, c._idle_plugin)
            self.until(lambda: panel.enabled and panel.streams)
            panel.selectSection(CLIPS)
            self.until(lambda: panel.clips)
            heard.clear()
            for kind in ("stream", "clip"):
                self.until(lambda: panel.preview(kind, "same"))
                token = panel.preview(kind, "same").removeprefix("image://matty-preview/")
                shown = media.previews.requestImage(token, None, None)
                self.assertEqual(shown.pixelColor(30, 20), QColor(color), kind)
            self.assertEqual(bool(heard), panel is parked)

    def test_the_tv_home_has_the_emblem_of_the_server_in_view(self):
        media = Media(self.client)
        self.addCleanup(media.clear)
        self.client.show_pictures(media.previewProvider())
        disc = b'<svg xmlns="http://www.w3.org/2000/svg"><circle cx="4" cy="4" r="4" fill="lime"/></svg>'
        serve_panel(self.server, "red", emblem=disc)
        serve_panel(self.other, "blue")
        self.connect_both()
        for server in (self.server, self.other, self.server):
            self.client.activateServer(server.url)
            self.ready(server)
            emblem = self.client.plugin.emblem
            if server is self.server:
                self.until(lambda: emblem.picture(True))
                token = emblem.picture(True).removeprefix("image://matty-preview/")
                shown = media.previews.requestImage(token, None, None)
                self.assertEqual(shown.pixelColor(shown.rect().center()), QColor("lime"))
            else:
                self.until(lambda: emblem.absent)
                self.assertFalse(emblem.picture(True))
        # Its admin takes it away, and all apps are told that their rights may have changed.
        serve_panel(self.server, "red")
        self.client.plugin._last_check = 0
        self.server.broadcast(PREFIX + "me")
        self.until(lambda: emblem.absent)

    def test_an_emblem_that_changed_while_disconnected_is_noticed(self):
        media = Media(self.client)
        self.addCleanup(media.clear)
        self.client.show_pictures(media.previewProvider())
        disc = b'<svg xmlns="http://www.w3.org/2000/svg"><circle cx="4" cy="4" r="4" fill="lime"/></svg>'
        serve_panel(self.server, "red", emblem=disc)
        self.connect_both()
        self.client.activateServer(self.server.url)
        self.ready(self.server)
        emblem = self.client.plugin.emblem
        self.until(lambda: emblem.picture(True))
        serve_panel(self.server, "red")
        self.server.sockets[-1].close()
        self.until(lambda: emblem.absent)

    def test_soundboard_waits_for_a_reader_who_was_in_voice_on_another_server(self):
        c = self.client
        people = [{"userId": "iris", "name": "Iris", "channel": 0}]
        serve_panel(self.server, "red", soundboard={"v": "1"}, voice={"channels": [], "people": people})
        serve_panel(self.other, "blue", soundboard={"v": "1"}, voice={"channels": [], "people": []})
        self.connect_both()
        changes, said = [], []
        c.boardChanged.connect(lambda: changes.append(1))
        c.feedback.connect(said.append)
        a, b = (c._accounts[server.url] for server in (self.server, self.other))
        for server in (self.server, self.other):
            c.activateServer(server.url)
            self.ready(server)
            self.until(lambda: c.plugin.enabled and c.plugin.streams)
        self.assertTrue(changes and a.plugin.soundboard.offered)
        self.assertFalse(b.plugin.soundboard.available and b.plugin.soundboard.offered)
        c._trim_panels()
        self.assertTrue(a.panel_running)
        # A key of the other server's sound was pressed. That server has the answer.
        a.plugin.soundboard.play("horn")
        self.until(lambda: said)
        calls = [path for _, path, *_ in self.server.calls]
        self.assertTrue(any(path.endswith("/sounds/play") for path in calls), calls)
        # Somebody who leaves can come back, and then the keys have to work again.
        voice = a.plugin._snapshot["voice"]
        a.plugin._update(dict(a.plugin._snapshot, voice={"channels": [], "people": []}))
        c._trim_panels()
        self.assertTrue(a.panel_running)
        self.assertFalse(a.plugin.soundboard.offered)
        a.plugin._update(dict(a.plugin._snapshot, voice=voice))
        self.assertTrue(a.plugin.soundboard.offered)
        a.plugin._drop()
        c._trim_panels()
        self.assertFalse(a.panel_running)

    def test_a_sign_in_comes_back_to_the_server_that_it_was_started_on(self):
        c, state, asked, said, answered = self.client, "5f" * 32, [], [], threading.Event()
        self.addCleanup(answered.set)
        for server, color in ((self.server, "red"), (self.other, "blue")):
            serve_panel(server, color)
        panel = self.server._dispatch

        def dispatch(method, path, body, headers):
            route = path.removeprefix(BASE)
            if route == "/access":
                return 200, panel(method, path, body, headers)[1] | {"version": "4.16.0"}
            if route.partition("?")[0] == "/me":
                return 200, {"steam": {"available": True, "connected": answered.is_set(), "name": "Iris"}}
            if not route.startswith("/steam/"):
                return panel(method, path, body, headers)
            asked.append((method, route, json.loads(body) if isinstance(body, (bytes, str)) else body))
            if route == "/steam/app-finish":
                answered.wait(10)
            back = quote(f"{self.server.url}{BASE}/steam/callback?state={state}", safe="")
            url = f"https://steamcommunity.com/openid/login?openid.return_to={back}"
            return 200, {"ok": True} if route == "/steam/app-finish" else {"url": url, "returnTo": SCHEME}

        self.server._dispatch = dispatch
        self.connect_both()
        c.feedback.connect(said.append)
        c.activateServer(self.server.url)
        self.ready(self.server)
        self.until(lambda: c.plugin.version == "4.16.0")
        own, opened = c.plugin.linkedAccounts, []
        own.browse.connect(opened.append)
        own.show()
        self.until(lambda: not own.loading)
        own.start("steam")
        self.until(lambda: own.waiting)
        self.assertEqual(len(opened), 1)
        # The reader looks at another server meanwhile.
        c.activateServer(self.other.url)
        self.ready(self.other)
        c._trim_panels()
        self.assertTrue(c._accounts[self.server.url].panel_running)
        query = f"state={state}&openid.mode=id_res"
        steam, other = (
            f"{SCHEME}:/steam?from={quote(site + BASE + '/steam/callback', safe='')}&{query}"
            for site in (self.server.url, self.other.url)
        )
        self.assertFalse(deliver(c, other))
        self.assertTrue(deliver(c, steam))
        # They look around while the server still asks Steam, and hear of it all the same.
        c._trim_panels()
        for site in (self.server.url, self.other.url):
            c.activateServer(site)
            self.until(lambda site=site: c.site == site)
            c._trim_panels()
        self.assertTrue(c._accounts[self.server.url].panel_running)
        self.assertEqual(said, [NOT_OURS])
        answered.set()
        self.until(lambda: len(said) == 2)
        self.assertEqual(said, [NOT_OURS, "Steam is connected as Iris."])
        finish = ("POST", "/steam/app-finish", {"query": query})
        self.assertEqual(asked, [("POST", "/steam/app-connect", {"returnTo": SCHEME}), finish])
        self.assertFalse(any("/steam/" in path for _, path, *_ in self.other.calls))
        self.until(lambda: not c._accounts[self.server.url].panel_running)

    def test_background_mute_and_remote_read_are_scoped_to_one_server(self):
        a, b = self.server, self.other
        a.overrides["GET", "/users/me/teams/dev/channels/members"] = (
            200,
            [{"channel_id": "direct", "notify_props": {"mark_unread": "mention"}}],
        )
        self.connect_both()
        dm = dict(fixture.HELLO, id="dm", channel_id="direct")
        for server in (a, b):
            server.broadcast("posted", post=json.dumps(dm), channel_type="D")
        post(a, "ping")
        self.until(
            lambda: any(n[5] == "ping" for n in self.notes) and any(n[5] == "dm" for n in self.notes)
        )
        self.assertCountEqual([n[5] for n in self.notes], ["dm", "ping"])
        self.assertEqual(self.client.alertCount, 1)
        a.broadcast("channel_viewed", channel_id="town", user_id="iris")
        self.until(lambda: self.client.alertCount == 0)

    def test_what_was_read_on_another_device_is_read_on_a_background_server(self):
        self.connect_both()
        c, a, b = self.client, self.server, self.other
        parked = c._accounts[a.url]
        self.until(lambda: not (parked.refresh.isActive() or parked.api.replies))
        for server in (a, b):
            post(server, "ping")
        self.until(lambda: c.unreadMentions == 2)
        asked = len(a.calls)
        a.broadcast("multiple_channels_viewed", channel_times={"town": 1797000100450})
        self.until(lambda: c.unreadMentions == 1)
        self.assertEqual([row["siteName"] for row in c.unreadRows], ["Beta"])
        self.assertFalse(parked.alerts)
        self.assertEqual(len(a.calls), asked)
        b.broadcast("multiple_channels_viewed", channel_times={"town": 1797000100450})
        self.until(lambda: not c.unreadRows)

    def test_counters_asked_for_before_a_view_on_another_device_do_not_undo_it(self):
        self.connect_both()
        c = self.client
        parked = c._accounts[self.server.url]
        self.until(lambda: not (parked.refresh.isActive() or parked.api.replies))
        base = "/users/me/teams/dev/channels"
        rooms = [dict(room, total_msg_count=4) for room in fixture.CHANNELS]
        counts = [{"channel_id": room["id"], "msg_count": 0} for room in rooms]
        rows = {
            parked: lambda: parked.channels,
            c._active: lambda: {row["id"]: row for row in c.channels},
        }
        for account, sender, ask in (
            (parked, parked, parked.memberships),
            (c._active, c, lambda: c._channelsForTeam("dev", False)),
        ):
            with self.subTest(active=account.active):
                account.seen("town", "")
                account.seen("direct", "")
                name = "req" if account.active else "request"
                with patch.object(sender, name) as request:
                    ask()
                    if not account.active:
                        request.call_args.args[2]([fixture.TEAM], "")
                    answers = {call.args[1]: call.args[2] for call in request.call_args_list}
                    account._event("multiple_channels_viewed", {"channel_times": {"town": 1797000100450}})
                    answers[base + "?include_deleted=false"]([dict(room) for room in rooms], "")
                    answers[base + "/members"](counts, "")
                now = rows[account]()
                self.assertFalse(now["town"].get("unread"))
                self.assertEqual((now["direct"]["unread"], now["direct"]["unreadCount"]), (True, 4))

    def test_previews_identify_origin_and_replies_reject_both_tokens(self):
        self.connect_both()
        c, a, b = self.client, self.server, self.other
        c.setting("previews", True)
        for server, label in ((a, "Alpha"), (b, "Beta")):
            post(server, label, sender="<Otto>", message="<img> & hi")
            self.until(lambda: self.notes and self.notes[-1][5] == label)
            note = self.notes[-1]
            self.assertEqual(note[1], f"{label} · <Otto>")
            self.assertEqual(note[2], "&lt;img&gt; &amp; hi")
            for token in (a.token, b.token):
                action(c, note, "reply", f"please check {token}")
            action(c, note, "reply", "ok")
            self.until(lambda: "mine" in server.messages)
        for server in (a, b):
            self.assertEqual([r[2]["message"] for r in server.calls if r[1] == "/posts"], ["ok"])

    def test_background_read_expiry_never_signs_out_or_marks_other_server(self):
        self.connect_both()
        c, a, b = self.client, self.server, self.other
        path = "/channels/members/iris/mark_read"
        a.overrides["POST", path] = (401, {"message": "Session expired"})
        post(a, "notice")
        self.until(lambda: self.notes)
        action(c, self.notes[0], "read")
        self.until(lambda: not a.sockets[0].isValid())
        self.assertIn(["town"], [r[2] for r in a.calls if r[1] == path])
        self.assertFalse(any(r[1] == path for r in b.calls))
        self.assertTrue(c.signedIn and c.online and c.site == b.url)
        post(b, "ok")
        self.until(lambda: self.notes[-1][5] == "ok")

    def test_failed_second_login_keeps_first_session_live(self):
        c = self.client
        fixture.SessionTests.login(self)
        c.chooseServers()
        c.login(self.other.url, "password", "iris", "bad", "")
        self.until(lambda: not c.busy)
        self.assertTrue(c.error)
        self.assertFalse(self.other.sockets)
        self.assertEqual([row["url"] for row in c.accounts], [self.server.url])
        post(self.server, "notice")
        self.until(lambda: self.notes)
        c.returnToServer()
        self.ready(self.server)
        self.assertEqual(len(self.server.sockets), 1)

    def test_reconnect_is_independent_and_replay_is_suppressed(self):
        self.connect_both()
        a, b = self.server, self.other
        post(a, "before")
        self.until(lambda: self.notes)
        a.sockets[-1].close()
        self.until(lambda: any(r["url"] == a.url and not r["online"] for r in self.client.accounts))
        post(b, "during")
        self.until(lambda: len(self.notes) > 1)
        self.until(lambda: len(a.sockets) > 1 and all(r["online"] for r in self.client.accounts))
        post(a, "before")
        post(a, "after")
        self.until(lambda: self.notes[-1][5] == "after")
        self.assertEqual([n[5] for n in self.notes], ["before", "during", "after"])
        self.assertEqual(len(b.sockets), 1)
        self.assertTrue(self.client.online)

    def test_old_notification_cannot_act_after_logout_and_sign_in_again(self):
        self.connect_both()
        c, a, b = self.client, self.server, self.other
        post(a, "old")
        self.until(lambda: self.notes)
        old = self.notes[0]
        c.signOutServer(a.url)
        self.until(lambda: not a.sockets[0].isValid() and len(c.accounts) == 1)
        self.assertTrue(any(r[1] == "/users/logout" for r in a.calls))
        self.assertEqual(c.site, b.url)
        c.chooseServers()
        fixture.SessionTests.login(self, "password")
        c.activateServer(b.url)
        self.ready(b)
        post(a, "fresh")
        self.until(lambda: len(self.notes) > 1)
        self.assertNotEqual(old[0], self.notes[-1][0])
        action(c, old, "reply", "stale")
        action(c, old, "open")
        action(c, old, "read")
        action(c, self.notes[-1], "reply", "fresh")
        self.until(lambda: "mine" in a.messages)
        self.assertEqual(c.site, b.url)
        self.assertEqual([r[2]["message"] for r in a.calls if r[1] == "/posts"], ["fresh"])
        self.assertNotIn("mine", b.messages)
        c.logout()
        self.until(lambda: len(c.accounts) == 1 and not b.sockets[0].isValid())
        self.assertTrue(a.sockets[-1].isValid())

    def test_expired_preferred_login_does_not_block_another_saved_login(self):
        c, a, b = self.client, self.server, self.other
        c.setting("remember", True)
        c.config.set_logins([a.url, b.url])
        a.overrides["GET", "/users/me"] = (401, {"message": "Expired"})
        wallet = self.enterContext(patch("matty.client.Wallet")).return_value
        saved = {s.url: {"token": s.token, "uid": "iris"} for s in (a, b)}
        wallet.get.side_effect = lambda url: saved.get(url, {})
        c.restore()
        self.ready(b)
        self.until(lambda: len(c.accounts) == 1)
        self.assertEqual(c.config.resume_sites, [b.url])
        self.assertFalse(a.sockets)
        self.assertTrue(b.sockets[0].isValid())
        wallet.forget.assert_called_once_with(a.url)

    def test_restore_only_successful_logins_and_never_in_a_template(self):
        wallet = self.enterContext(patch("matty.client.Wallet")).return_value
        saved = {}
        wallet.get.side_effect = lambda url: saved.get(url, {})
        wallet.save.side_effect = lambda url, data: saved.update({url: data})
        wallet.forget.side_effect = lambda url: saved.pop(url, None)
        self.client.setting("remember", True)
        self.connect_both()
        self.client.saveServer("Offline only", "https://unused.invalid", "")
        self.client.disconnectServer()
        self.until(lambda: all(not s.sockets[0].isValid() for s in (self.server, self.other)))
        wallet.get.reset_mock()
        template = self.make_client(template=True)
        template.restore()
        template.disconnectServer()
        disabled = self.make_client()
        disabled.config.settings.update(remember=True, autoConnect=False)
        disabled.restore()
        disabled.disconnectServer()
        wallet.get.assert_not_called()
        self.client = c = self.make_client()
        c.config.settings.update(remember=True, autoConnect=True)
        c.restore()
        self.ready(self.other)
        self.until(lambda: len(c.accounts) == 2 and all(r["online"] for r in c.accounts))
        self.assertEqual(
            {call.args[0] for call in wallet.get.call_args_list}, {self.server.url, self.other.url}
        )
        for server in (self.server, self.other):
            self.assertEqual(len(server.sockets), 2)
            for file in c.config.path.parent.iterdir():
                if file.is_file():
                    self.assertNotIn(server.token.encode(), file.read_bytes())
