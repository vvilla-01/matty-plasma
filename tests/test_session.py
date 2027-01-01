"""Loopback Mattermost with a real Qt HTTP client, WebSocket upgrade and controller."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from chosen import Chosen
from PySide6.QtCore import QUrl
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtWebSockets import QWebSocketServer
from PySide6.QtWidgets import QApplication

from matty.client import PLAYERS, Client
from matty.config import Config
from matty.extras import Extras
from matty.formatting import decorate
from matty.network import Transport
from matty.plugin import Plugin
from matty.voice import Voice

ME = {"id": "iris", "username": "iris", "first_name": "Iris"}
PEER = {"id": "otto", "username": "otto", "first_name": "Otto"}
TEAM = {"id": "dev", "name": "dev", "display_name": "Development"}
CHANNELS = [
    {"id": "town", "type": "O", "display_name": "Town Square", "name": "town-square", "total_msg_count": 1},
    {"id": "direct", "type": "D", "display_name": "", "name": "iris__otto"},
]
HELLO = {
    "id": "hello",
    "user_id": "otto",
    "channel_id": "town",
    "message": "Hello **Iris**",
    "create_at": 1000000,
}


class Mattermost:
    """One local port for REST and WebSocket traffic. No third-party test server."""

    def __init__(self):
        self.rest = QTcpServer()
        self.ws = QWebSocketServer("Test", QWebSocketServer.SslMode.NonSecureMode, self.rest)
        self.rest.newConnection.connect(self._accepted)
        self.ws.newConnection.connect(self._connected)
        assert self.rest.listen(QHostAddress.SpecialAddress.LocalHost, 0)
        self.url = f"http://127.0.0.1:{self.rest.serverPort()}/mattermost"
        self.calls = []
        self.frames = []
        self.sockets = []
        self.errors = []
        self.token = "sample-session"
        self.messages = {"hello": HELLO}
        self.channels = list(CHANNELS)
        self.overrides = {}
        self.uploaded = b""

    def close(self):
        for socket in self.sockets:
            if socket.isValid():
                socket.abort()
        self.ws.close()
        self.rest.close()
        self.rest.deleteLater()

    def _accepted(self):
        while self.rest.hasPendingConnections():
            socket = self.rest.nextPendingConnection()
            socket.readyRead.connect(lambda s=socket: self._read(s))
            if socket.bytesAvailable():
                self._read(socket)

    def _connected(self):
        sock = self.ws.nextPendingConnection()
        self.sockets.append(sock)

        def frame(text):
            packet = json.loads(text)
            self.frames.append(packet)
            if packet.get("action") == "authentication_challenge":
                ok = packet.get("data") == {"token": self.token}
                sock.sendTextMessage(
                    json.dumps({"seq_reply": packet["seq"], "status": "OK" if ok else "FAIL"})
                )

        sock.textMessageReceived.connect(frame)

    def broadcast(self, name, **data):
        self.sockets[-1].sendTextMessage(json.dumps({"event": name, "data": data}))

    def _read(self, socket):
        packet = bytes(socket.peek(socket.bytesAvailable()))
        if b"\r\n\r\n" not in packet:
            return
        header, payload = packet.split(b"\r\n\r\n", 1)
        first, *rest = header.decode("latin1").split("\r\n")
        method, target, _ = first.split(" ")
        headers = dict((k.lower(), v.strip()) for k, v in (row.split(":", 1) for row in rest))
        if len(payload) < int(headers.get("content-length", 0)):
            return
        socket.readyRead.disconnect()
        path = urlsplit(target).path.removeprefix("/mattermost")
        if path == "/api/v4/websocket":
            self.ws.handleConnection(socket)
            return
        socket.readAll()
        body = json.loads(payload) if headers.get("content-type") == "application/json" else payload
        route = path.removeprefix("/api/v4")
        self.calls.append((method, route, body, headers))
        code, result = self._dispatch(method, route, body, headers)
        if code >= 400 and path != route and isinstance(result, dict):
            # Mattermost gives each of its errors these three.
            result = {"id": "test.app_error", "message": "Refused.", "status_code": code, **result}
        extra = ""
        if route == "/users/login" and code == 200:
            extra = f"Token: {self.token}\r\nSet-Cookie: MMAUTHTOKEN=forbidden\r\n"
        if code == 302:
            extra = "Location: /mattermost/api/v4/redirected\r\n"
        if isinstance(result, bytes):
            data, kind = result, "application/octet-stream"
        else:
            data, kind = json.dumps(result).encode(), "application/json"
        socket.write(
            (
                f"HTTP/1.1 {code} Test\r\nContent-Type: {kind}\r\n"
                f"Content-Length: {len(data)}\r\n{extra}Connection: close\r\n\r\n"
            ).encode()
            + data
        )
        socket.flush()
        socket.disconnectFromHost()

    def _dispatch(self, method, path, body, headers):
        if path == "/users/login":
            if body != {"login_id": "iris", "password": "for-test-only", "token": "123456"}:
                return 401, {"message": "Enter your MFA code."}
            return 200, ME
        if headers.get("authorization") != "Bearer " + self.token:
            return 401, {"message": "Invalid session."}
        if "cookie" in headers:
            self.errors.append("Cookie reused")
        if path == "/plugins/ceo.villa.matty/api/v1/access":
            return 404, {"message": "Plugin absent"}
        if path == "/files" and method == "POST":
            self.uploaded = body
            return 201, {"file_infos": [{"id": "file1"}]}
        if path == "/files/file1":
            return 200, b"example attachment"
        if path == "/redirect":
            return 302, {"message": "Moved"}
        if path == "/posts" and method == "POST":
            if body["message"] == "refused":
                return 403, {"message": "Read only."}
            post = dict(body, id="mine", user_id="iris", create_at=2000000)
            self.messages[post["id"]] = post
            return 201, post
        if path == "/posts/mine/patch":
            self.messages["mine"].update(body)
            return 200, self.messages["mine"]
        if path == "/posts/mine" and method == "DELETE":
            self.messages.pop("mine")
            return 200, {"status": "OK"}
        if path == "/reactions":
            return 201, body
        if (method, path) in self.overrides:
            return self.overrides[(method, path)]
        table = {
            "/users/me": ME,
            "/users/me/teams": [TEAM],
            "/users/me/teams/unread": [{"team_id": "dev", "mention_count": 1}],
            "/users/me/preferences": [],
            "/config/client": {},
            "/emoji": [{"id": "cat", "name": "customcat"}],
            "/users/iris/teams/dev/channels/categories": {
                "categories": [{"id": "custom", "display_name": "Community", "channel_ids": ["town"]}],
                "order": ["custom"],
            },
            "/users/me/teams/dev/channels": self.channels,
            "/users/me/teams/dev/channels/members": [
                {"channel_id": "town", "msg_count": 0, "last_viewed_at": 900000}
            ],
            "/users/ids": [PEER],
            "/users": [ME, PEER],
            "/users/status/ids": [{"user_id": "otto", "status": "online"}],
            "/channels/town/posts": {"order": list(self.messages)[::-1], "posts": self.messages},
            "/channels/direct/posts": {"order": [], "posts": {}},
            "/channels/town/members/me": {"channel_id": "town", "notify_props": {}},
            "/channels/direct/members/me": {"channel_id": "direct", "notify_props": {}},
            "/users/logout": {"status": "OK"},
        }
        if path not in table:
            self.errors.append(f"Unexpected {method} {path}")
            return 404, {"message": "Unexpected path."}
        return 200, table[path]


class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.temp = Path(temp)
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))
        self.server = Mattermost()
        self.feedback = []
        self.client = self.make_client()

    def make_client(self, template=False):
        config = Config(template=template)
        config.settings.update(remember=False, cache=False, previews=False, notifications=True)
        api = Transport(offline=template)
        plugin = Plugin(api)
        voice = Voice(api)
        plugin.voice = voice
        client = Client(config, api, plugin, voice, Extras(api))
        client.feedback.connect(self.feedback.append)
        return client

    def tearDown(self):
        self.client.disconnectServer()
        self.server.close()
        self.app.processEvents()
        self.assertEqual(self.server.errors, [])

    def until(self, condition, timeout=4):
        deadline = time.monotonic() + timeout
        while not condition():
            self.app.processEvents()
            if time.monotonic() > deadline:
                self.fail(
                    f"Timed out. {self.client.error} {self.feedback} "
                    f"{[c[1] for c in self.server.calls]} {len(self.server.frames)} frames"
                )
            time.sleep(0.002)

    def login(self, method="token"):
        if method == "token":
            self.client.login(self.server.url, "token", "", self.server.token, "")
        else:
            self.client.login(self.server.url, "password", "iris", "for-test-only", "123456")
        self.until(lambda: self.client.online and self.client.posts and not self.client.api.replies)

    def test_workspace_app_refusal_belongs_to_the_active_account(self):
        self.login()
        client = self.client
        self.until(lambda: not client.plugin.busy)
        panel = client.plugin
        self.assertIsNot(panel, client._idle_plugin)
        client.api.appRefused.emit("app_unverified")
        self.assertTrue(panel.appBlocked)
        self.assertFalse(client._idle_plugin.appBlocked)
        self.assertTrue(client.posts and client.online)
        client.api.token = "another-session"
        client.api.appRefused.emit("app_outdated")
        self.assertIn("verified copy", panel.error)
        client.api.token = self.server.token

    def test_recent_page_precedes_full_refresh_and_clears_on_denial(self):
        self.login()
        c = self.client
        self.assertFalse(c.history)
        c.selectChannel("direct")
        self.server.messages["hello"] = dict(HELLO, message="Replaced")
        c.selectChannel("town")
        self.assertEqual(c.raw["hello"]["message"], HELLO["message"])
        self.assertIn("Iris", c.posts[0]["body"])
        self.until(lambda: not c.api.replies)
        self.assertEqual(c.raw["hello"]["message"], "Replaced")
        c.selectChannel("direct")
        self.server.overrides["GET", "/channels/town/posts"] = (403, {"message": "Gone"})
        c.selectChannel("town")
        self.assertIn("Replaced", c.posts[0]["body"])
        self.until(lambda: not c.api.replies)
        self.assertFalse(c.posts)
        c.selectChannel("direct")
        c.selectChannel("town")
        self.assertFalse(c.posts)
        self.until(lambda: not c.api.replies)

    def test_latest_hundred_survive_rapid_switches_and_prepend_reuses_decorated_posts(self):
        c = self.client
        self.server.messages = {str(i): dict(HELLO, id=str(i), create_at=i) for i in range(101, 201)}
        self.login()
        self.assertFalse(c.history)
        self.assertEqual(len(c.posts), 100)
        with patch.object(c, "req") as fetch:
            c.atEnd = False
            c.nearStart()
            path, respond = fetch.call_args.args[1:3]
            self.assertIn("per_page=100", path)
            self.assertIn("before=101", path)
            older = {str(i): dict(HELLO, id=str(i), create_at=i) for i in range(1, 102)}
            with patch("matty.client.decorate", wraps=decorate) as render:
                respond({"posts": older}, "")
                self.assertEqual(render.call_count, 100)
            self.assertEqual(len(c.posts), 200)
            for other in ("town", "direct", "direct"):
                c.selectChannel(other)
                c.selectChannel("town")
                self.assertIn("/channels/town/posts?per_page=100", fetch.call_args.args[1])
                self.assertEqual([p["id"] for p in c.posts], [str(i) for i in range(101, 201)])
            with patch("matty.client.decorate", wraps=decorate) as render:
                fetch.call_args.args[2]({"posts": self.server.messages}, "")
                render.assert_not_called()
            self.assertFalse(c.history)

    def test_presence_of_other_people_is_asked_for_and_survives_a_changed_profile(self):
        asked = self.server.overrides
        asked["POST", "/users/status/ids"] = (
            200,
            [dict(user_id="otto", status="away"), None, {"user_id": 7}],
        )
        self.login()
        c = self.client
        self.until(lambda: not c.api.replies)
        self.assertEqual(c.users["otto"]["status"], "away")
        # Mattermost tells nobody else about a change. The regular refresh has to notice it.
        seen = []
        c.navigation.connect(lambda: seen.append(c.directRows[0]["person"].get("status")))
        asked["POST", "/users/status/ids"] = (200, [dict(user_id="otto", status="dnd")])
        c.refreshTimer.timeout.emit()
        self.until(lambda: not c.api.replies)
        self.assertEqual(c.users["otto"]["status"], "dnd")
        self.assertEqual(seen[-1], "dnd")
        self.assertEqual([u.get("status") for u in c.memberRows() if u["id"] == "otto"], ["dnd"])
        changed = dict(PEER, nickname="Ottoline", props={"customStatus": '{"text": "Lunch"}'})
        self.server.broadcast("user_updated", user=changed)
        self.until(lambda: c.users["otto"].get("nickname") == "Ottoline")
        self.assertEqual(c.users["otto"]["status"], "dnd")
        self.assertEqual(c.directRows[0]["person"]["status"], "dnd")
        # A status this app does not know, or an answer for another account, changes nothing.
        asked["POST", "/users/status/ids"] = (200, [dict(user_id="otto", status="ooo")])
        c.refreshTimer.timeout.emit()
        self.until(lambda: not c.api.replies)
        self.assertEqual(c.users["otto"]["status"], "dnd")
        with patch.object(c, "req") as fetch:
            c._presence(["otto"])
            c.users = {"otto": dict(PEER)}
            fetch.call_args.args[2]([dict(user_id="otto", status="online")], "")
        self.assertNotIn("status", c.users["otto"])

    def test_presence_is_asked_for_in_batches_and_only_of_people_shown(self):
        self.login()
        c = self.client
        people = [f"p{i}" for i in range(450)]
        c.users.update({uid: dict(id=uid) for uid in people})
        with patch.object(c, "req") as fetch:
            c._presence([*people, "p0", "stranger", None])
            self.assertEqual([len(call.args[3]) for call in fetch.call_args_list], [200, 200, 50])
            fetch.reset_mock()
            c._presence([])
            fetch.assert_not_called()

    def test_a_team_reopens_at_its_own_channel_after_a_direct_message(self):
        self.login()
        c = self.client
        self.assertEqual(c.channelId, "town")
        c.leaveDirect()
        self.assertEqual(c.channelId, "town")
        c.selectChannel("direct")
        c.leaveDirect()
        self.assertEqual(c.channelId, "town")
        c.selectChannel("direct")
        c.selectTeam("dev")
        self.until(lambda: c.channelId and not c.api.replies)
        self.assertEqual(c.channelId, "town")

    def test_direct_messages_are_ordered_by_their_last_post(self):
        group = dict(id="group", type="G", name="g" * 40, display_name="iris, otto, pia", last_post_at=2000)
        self.server.channels = [dict(CHANNELS[0]), dict(CHANNELS[1], last_post_at=1000), group]
        self.login()
        c = self.client
        self.assertEqual([r["id"] for r in c.directRows], ["group", "direct"])
        for cid, author, stamp, first in (
            ("direct", "otto", 3000, "direct"),
            ("group", "iris", 4000, "group"),
            ("direct", "otto", 3500, "group"),
            ("town", "otto", 9000, "group"),
        ):
            post = dict(id=f"n{stamp}", channel_id=cid, user_id=author, message="Hi", create_at=stamp)
            self.server.broadcast("posted", post=json.dumps(post))
            self.until(lambda pid=post["id"]: pid in c._recent_events)
            self.assertEqual(c.directRows[0]["id"], first)

    def test_thread_event_invalidates_recent_parent_channel(self):
        self.login()
        c = self.client
        with patch.object(c, "req"):
            c.thread("hello")
            self.assertIsNotNone(c._recent_pages.get("town"))
            c.updatePost(dict(HELLO, delete_at=123))
            c.selectChannel("town")
            self.assertFalse(c.posts)

    def test_busy_channel_does_not_restart_the_first_page_on_each_new_post(self):
        self.login()
        c = self.client
        with patch.object(c, "req") as fetch:
            c.load()
            reply = fetch.call_args.args[2]
            for i in range(25):
                c.updatePost(dict(HELLO, id=f"arrival{i}", create_at=1100000 + i))
            reply({"posts": {"hello": HELLO, "first": dict(HELLO, id="first", create_at=1)}}, "")
            self.assertEqual(len([r for r in fetch.call_args_list if "/posts?" in r.args[1]]), 1)
            self.assertEqual(
                [r["id"] for r in c.posts], ["first", "hello", *[f"arrival{i}" for i in range(25)]]
            )
            self.assertFalse(c._loading)

    def test_inflight_page_does_not_undo_reaction_or_resurrect_a_deletion(self):
        self.login()
        c = self.client
        with patch.object(c, "req") as fetch:
            c.load()
            stale = fetch.call_args.args[2]
            c._reaction({"post_id": "hello", "user_id": "iris", "emoji_name": "heart"}, True)
            stale({"posts": {"hello": HELLO}}, "")
            self.assertEqual(c.posts[0]["reacts"][0]["ids"], ["iris"])
            retry = fetch.call_args.args[2]
            self.assertIsNot(stale, retry)
            c.updatePost(dict(HELLO, delete_at=123))
            retry({"posts": {"hello": HELLO}}, "")
            self.assertFalse(c.posts)
            self.assertIsNot(fetch.call_args.args[2], retry)

    def test_disconnected_response_cannot_override_reconnect_refresh(self):
        self.login()
        c = self.client
        with patch.object(c, "req") as fetch:
            c.load()
            stale = fetch.call_args.args[2]
            c._connection(False)
            c._connection(True)
            fresh = fetch.call_args.args[2]
            self.assertIsNot(fresh, stale)
            fresh({"posts": {"hello": dict(HELLO, message="New")}}, "")
            stale({"posts": {"hello": HELLO}}, "")
            self.assertEqual(c.posts[0]["message"], "New")
            c.selectChannel("direct")
            c.selectChannel("town")
            self.assertEqual(c.posts[0]["message"], "New")

    def test_live_deletion_below_a_hundred_does_not_disable_history_paging(self):
        self.server.messages = {str(i): dict(HELLO, id=str(i), create_at=i) for i in range(1, 101)}
        self.login()
        c = self.client
        with patch.object(c, "req") as fetch:
            c.updatePost(dict(self.server.messages["1"], delete_at=500))
            self.assertEqual(len(c.posts), 99)
            c.atEnd = False
            c.nearStart()
            self.assertIn("before=2", fetch.call_args.args[1])

    def test_recent_page_invalidated_on_team_change_or_loss_of_membership(self):
        self.login()
        c = self.client
        with patch.object(c, "req") as fetch:
            c.selectChannel("direct")
            self.assertIsNotNone(c._recent_pages.get("town"))
            fetch.call_args.args[2](
                {"posts": {"message": dict(HELLO, id="message", channel_id="direct")}}, ""
            )
            c.receive("user_removed", {"user_id": "iris", "channel_id": "town"})
            self.assertIsNone(c._recent_pages.get("town"))
            c.selectChannel("another")
            self.assertIsNotNone(c._recent_pages.get("direct"))
            c.selectTeam("elsewhere")
            self.assertIsNone(c._recent_pages.get("direct"))

    def test_recent_page_invalidated_on_remote_edit_and_disconnect(self):
        self.login()
        c = self.client
        for action in ("edit", "disconnect"):
            c.selectChannel("direct")
            if action == "edit":
                c.receive("post_edited", {"post": json.dumps(dict(HELLO, message="Edited"))})
            else:
                c._connection(False)
            self.assertIsNone(c._recent_pages.get("town"))
            c.selectChannel("town")
            self.assertFalse(c.posts)
            self.until(lambda: not c.api.replies)

    def test_spotify_link_launch_setting_and_browser_fallback(self):
        client = self.client
        url = "https://open.spotify.com/intl-de/track/4uLU6hMCjMI75M1A2tKUQC?si=tracking"
        prompts = []
        client.linkRequest.connect(prompts.append)
        client.config.settings.update(disposableLinks=False, confirmLinks=True)
        with (
            patch("matty.spotify.available", return_value=True) as installed,
            patch("matty.spotify.launch", return_value=True) as launch,
            patch("matty.vacuumtube.available") as youtube,
            patch("matty.client.QDesktopServices.openUrl", return_value=True) as browser,
        ):
            client.openPostLink(url)
            self.assertEqual(client.linkApp(url), "Spotify")
            launch.assert_called_once()
            self.assertFalse(prompts)
            browser.assert_not_called()
            client.openLink(url)
            self.assertEqual(prompts, [url])
            installed.reset_mock()
            client.config.settings["disposableLinks"] = True
            client.openPostLink(url)
            client.config.settings.update(disposableLinks=False, useSpotify=False)
            client.openPostLink(url)
            self.assertEqual(client.linkApp(url), "")
            self.assertEqual(prompts, [url] * 3)
            installed.assert_not_called()
            client.config.settings.update(useSpotify=True, confirmLinks=False)
            installed.return_value = False
            client.openPostLink(url)
            self.assertEqual(client.playerStatus["Spotify"], "missing")
            browser.assert_called_once_with(QUrl(url))
            youtube.assert_not_called()
            launch.assert_called_once()

    def test_spotify_stale_lookup_cannot_open_an_earlier_song(self):
        c = self.client
        url = "https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC"
        c.config.settings.update(disposableLinks=False, confirmLinks=True)
        with (
            patch("matty.spotify.available", return_value=True) as installed,
            patch("matty.spotify.checking", return_value=True),
            patch("matty.spotify.launch") as launch,
        ):
            c.openPostLink(url)
            callback = installed.call_args.args[0]
            c.openPostLink("https://example.test/other")
            callback()
            launch.assert_not_called()

    def test_youtube_post_activation_only_bypasses_prompt_for_fixed_player(self):
        c = self.client
        url = "https://youtu.be/fjEtMxir3xI?t=90"
        prompts = []
        c.linkRequest.connect(prompts.append)
        c.config.settings.update(disposableLinks=False, confirmLinks=True)
        with (
            patch("matty.vacuumtube.available", return_value=True),
            patch("matty.vacuumtube.launch", return_value=True) as launch,
        ):
            c.openPostLink(url)
            self.assertEqual(prompts, [])
            c.config.settings["disposableLinks"] = True
            c.openPostLink(url)
            c.config.settings.update(disposableLinks=False, youTubeApp="Browser")
            c.openPostLink(url)
            self.assertEqual(prompts, [url, url])
            launch.assert_called_once()

    def test_youtube_confirmation_destination_and_disposable_precedence(self):
        client = self.client
        url = "https://youtu.be/fjEtMxir3xI?t=90&si=tracking"
        prompts = []
        client.linkRequest.connect(prompts.append)
        client.config.settings.update(disposableLinks=False, confirmLinks=True)
        with (
            patch("matty.vacuumtube.available", return_value=True) as installed,
            patch("matty.opentubex.available", return_value=False),
            patch("matty.freetube.available", return_value=False),
            patch("matty.vacuumtube.launch", return_value=True) as launch,
            patch("matty.client.QDesktopServices.openUrl", return_value=True) as browser,
            patch("matty.qubes._request", return_value=True) as qube,
        ):
            client.openLink(url)
            self.assertEqual(prompts, [url])
            self.assertEqual(client.linkApp(url), "VacuumTube")
            launch.assert_not_called()
            client.launch(url)
            self.assertEqual(launch.call_args.args[0], QUrl(url))
            client.config.settings.update(disposableLinks=True, confirmLinks=False)
            installed.reset_mock()
            client.openLink(url)
            qube.assert_called_once_with("OpenURL", ["@dispvm", url], client.qubes._result)
            client.config.settings.update(disposableLinks=False, youTubeApp="Browser")
            client.openLink(url)
            installed.assert_not_called()
            client.config.settings["youTubeApp"] = "Automatic"
            installed.return_value = False
            client.openLink(url)
            self.assertEqual(client.playerStatus["VacuumTube"], "missing")
            client.openLink("https://www.youtube.com.example.org/watch?v=fjEtMxir3xI")
            self.assertEqual(browser.call_count, 3)
            launch.assert_called_once()

    def test_a_profile_knows_whether_its_link_was_in_the_chat_of_a_stream(self):
        client, shown, asked = self.client, [], []
        client._demo = False
        client.showProfile.connect(lambda user, aside: shown.append((user["username"], aside)))
        client.users["f"] = {"id": "f", "username": "finn"}
        with patch.object(client, "req", lambda method, path, done: asked.append((path, done))):
            for name in ("finn", "zoe"):
                for aside in (True, False):
                    client.openPostLink("matty:@" + name, aside)
            self.assertEqual(shown, [("finn", True), ("finn", False)])
            self.assertEqual([path for path, _ in asked], ["/users/username/zoe"] * 2)
            # Only the last link that was pressed brings somebody up.
            for _, done in asked:
                done({"id": "z", "username": "zoe"}, None, 200, {})
            self.assertEqual(shown[2:], [("zoe", False)])
            client.openPostLink("matty:@zoe", True)
            client.stayHere()
            asked.pop()[1]({"id": "z", "username": "zoe"}, None, 200, {})
            self.assertEqual(len(shown), 3, "Another profile was opened")
            client.openPostLink("matty:@zoe", True)
            asked.pop()[1]({"id": "z", "username": "zoe"}, None, 200, {})
            self.assertEqual(shown[3:], [("zoe", True)])

    def test_a_new_conversation_takes_nobody_away_from_where_they_went(self):
        client, asked, told = self.client, [], []
        client._demo = False
        client._channels = [{"id": "town", "name": "town", "type": "O"}]
        client.directAnswered.connect(told.append)
        made = {"id": "d", "name": "me__f", "type": "D", "peer": "f"}
        with (
            patch.object(client, "req", lambda method, path, done, body=None: asked.append(done)),
            patch.object(client, "_open") as opened,
            patch.object(client, "_sync"),
        ):
            client.direct("f")
            asked.pop()(made, None, 201, {})
            self.assertEqual(told, [True])
            opened.assert_called_once_with("d")
            client.direct("f")
            self.assertEqual((len(asked), told, opened.call_count), (0, [True, True], 2), "It is there now")
            for elsewhere in (client.stayHere, lambda: setattr(client, "_gen", client._gen + 1)):
                client.direct("g")
                elsewhere()
                asked.pop()(made | {"id": "e", "peer": "g"}, None, 201, {})
            self.assertEqual((opened.call_count, told[2:]), (2, [False]))
            with patch.object(client, "feedback") as feedback:
                client.direct("h")
                asked.pop()(None, "You can't write to them.", 403, {})
            feedback.emit.assert_called_once_with("You can't write to them.")
            self.assertEqual((opened.call_count, told[3:]), (2, [False]))

    def test_youtube_probe_cannot_open_stale_links_or_run_in_template(self):
        client = self.client
        client.config.settings.update(disposableLinks=False, confirmLinks=False)
        url = "https://www.youtube.com/watch?v=fjEtMxir3xI"
        with (
            patch("matty.vacuumtube.available", return_value=False) as installed,
            patch("matty.vacuumtube.checking", return_value=True),
            patch("matty.vacuumtube.launch") as launch,
            patch("matty.client.QDesktopServices.openUrl") as browser,
        ):
            template = self.make_client(template=True)
            template.checkPlayers()
            template.openLink(url)
            installed.assert_not_called()
            client.openLink(url)
            reply = installed.call_args.args[0]
            client.openLink("matty:@here")
            installed.return_value = True
            reply()
            launch.assert_not_called()
            browser.assert_not_called()

    def installed(self, *names):
        """Fake the launcher: these apps are there. Returns what each was asked to open."""
        opened = []
        for name, player in PLAYERS.items():

            def available(done=None, *, refresh=False, name=name):
                if done:
                    done()
                return name in names

            self.enterContext(patch.object(player, "available", side_effect=available))
            self.enterContext(patch.object(player, "checking", return_value=False))
            self.enterContext(
                patch.object(
                    player,
                    "launch",
                    lambda url, done, name=name: opened.append((name, url.toString())) or True,
                )
            )
        return opened

    def test_an_export_brings_every_choice_of_apps_back(self):
        c = self.client
        file = Path(self.enterContext(tempfile.TemporaryDirectory())) / "matty.json"
        choices = (("Automatic", True), ("Browser", True), ("FreeTube", False))
        for app, sites in choices:
            c.setting("youTubeApp", app)
            c.setting("useOpenTubeX", sites)
            file.write_bytes(c.config.public())
            for other, switch in choices:
                c.setting("youTubeApp", other)
                c.setting("useOpenTubeX", switch)
                c._import(file)
                self.assertEqual((c.settings["youTubeApp"], c.settings["useOpenTubeX"]), (app, sites))
        # A short profile leaves alone what it says nothing of.
        for settings in ({"theme": "Dim"}, {"theme": "OLED", "useVacuumTube": True}):
            file.write_text(json.dumps({"settings": settings}))
            c._import(file)
            self.assertEqual(c.settings["theme"], settings["theme"])
            self.assertEqual((c.settings["youTubeApp"], c.settings["useOpenTubeX"]), choices[-1])

    def test_youtube_opens_in_the_first_app_there_is_or_in_the_chosen_one(self):
        c = self.client
        url = "https://youtu.be/fjEtMxir3xI"
        c.config.settings.update(disposableLinks=False, confirmLinks=True)
        prompts = []
        c.linkRequest.connect(prompts.append)
        opened = self.installed("OpenTubeX", "FreeTube")
        c.openPostLink(url)
        self.assertEqual(c.linkApp(url), "OpenTubeX")
        self.assertEqual(c.linkApps(url), ["FreeTube", "Browser"])
        for app in ("FreeTube", "OpenTubeX"):
            c.setting("youTubeApp", app)
            self.assertTrue(c.settings["useVacuumTube"])
            c.openPostLink(url)
        self.assertEqual(opened, [("OpenTubeX", url), ("FreeTube", url), ("OpenTubeX", url)])
        self.assertEqual(prompts, [])
        # An app that was chosen and isn't there leaves the link to the browser.
        c.setting("youTubeApp", "VacuumTube")
        c.openPostLink(url)
        self.assertEqual((c.linkApp(url), c.linkApps(url)), ("", ["OpenTubeX", "FreeTube"]))
        c.setting("youTubeApp", "Browser")
        self.assertFalse(c.settings["useVacuumTube"])
        c.openPostLink(url)
        self.assertEqual((prompts, len(opened)), ([url, url], 3))
        c.setting("youTubeApp", "mpv")
        self.assertEqual(c.settings["youTubeApp"], "Browser")

    def test_other_sites_open_in_opentubex_and_unknown_servers_are_asked_about(self):
        c = self.client
        c.config.settings.update(disposableLinks=False, confirmLinks=True)
        prompts = []
        c.linkRequest.connect(prompts.append)
        opened = self.installed("VacuumTube", "OpenTubeX", "FreeTube")
        videos = ["https://www.twitch.tv/monstercat", "https://rumble.com/v6abc1-a-title.html"]
        for url in videos:
            c.openPostLink(url)
            self.assertEqual(c.linkApps(url), ["Browser"])
        self.assertEqual(opened, [("OpenTubeX", url) for url in videos])
        self.assertEqual(prompts, [])
        # Elsewhere in the window the question comes first, as for every other app.
        c.openLink(videos[0])
        tube = "https://tube.example.net/w/kkGMgK9ZtnKfYAgnEtQxbv"
        c.openPostLink(tube)
        self.assertEqual((prompts, len(opened)), ([videos[0], tube], 2))
        self.assertEqual(c.linkApp(tube), "OpenTubeX")
        # A post on a social network may be text alone. It goes there only when asked to.
        post = "https://x.com/somebody/status/123"
        c.openPostLink(post)
        self.assertEqual((c.linkApp(post), c.linkApps(post)), ("", ["OpenTubeX"]))
        self.assertEqual((prompts[2:], len(opened)), ([post], 2))
        c.setting("useOpenTubeX", False)
        c.openPostLink(videos[1])
        self.assertEqual((prompts[3:], len(opened)), ([videos[1]], 2))
        self.assertEqual(c.linkApps(videos[1]), ["OpenTubeX"])
        self.assertEqual(c.linkApps("https://example.org/"), [])

    def test_a_link_can_be_sent_to_another_app_or_to_the_browser(self):
        c = self.client
        url = "https://youtu.be/fjEtMxir3xI"
        tube = "https://tube.example.net/w/kkGMgK9ZtnKfYAgnEtQxbv"
        c.config.settings.update(disposableLinks=False, confirmLinks=True)
        asked = []
        c.linkChoice.connect(lambda *args: asked.append(args))
        opened = self.installed("VacuumTube", "OpenTubeX", "FreeTube")
        c.checkPlayers()
        with patch("matty.client.QDesktopServices.openUrl", return_value=True) as browser:
            c.openLinkIn(url, "FreeTube")
            self.assertEqual((opened, asked), ([("FreeTube", url)], []))
            c.openLinkIn(url, "Browser")
            self.assertEqual(asked, [(url, "Browser")])
            browser.assert_not_called()
            c.launch(*asked[0])
            browser.assert_called_once_with(QUrl(url))
            c.setting("useOpenTubeX", False)
            c.openLinkIn(tube, "OpenTubeX")
            self.assertEqual(asked[1:], [(tube, "OpenTubeX")])
            c.launch(*asked[1])
            self.assertEqual(opened[1:], [("OpenTubeX", tube)])
            # Neither the app that gets it anyway, nor one that can't open it.
            for link, app in ((url, "VacuumTube"), (url, "Spotify"), (url, "sh"), (tube, "FreeTube")):
                c.openLinkIn(link, app)
            c.setting("confirmLinks", False)
            c.openLinkIn(url, "Browser")
            self.assertEqual((len(asked), len(opened), browser.call_count), (2, 2, 2))
            # Another qube takes every link, whatever was picked a moment before.
            c.setting("disposableLinks", True)
            self.assertEqual((c.linkApp(url), c.linkApps(url)), ("", []))
            c.openLinkIn(url, "FreeTube")
            with patch("matty.qubes._request", return_value=True) as qube:
                c.launch(url, "FreeTube")
                qube.assert_called_once()
            self.assertEqual((len(opened), browser.call_count), (2, 2))

    def test_an_app_that_comes_first_is_waited_for_and_a_later_one_is_not(self):
        c = self.client
        url = "https://youtu.be/fjEtMxir3xI"
        c.config.settings.update(disposableLinks=False, confirmLinks=False)
        opened = self.installed("VacuumTube", "OpenTubeX", "FreeTube")
        waiting = dict(VacuumTube=True, OpenTubeX=False, FreeTube=True)
        answers = {}
        for name, busy in waiting.items():
            PLAYERS[name].checking.return_value = busy
            PLAYERS[name].available.side_effect = lambda done=None, name=name, **_: (
                answers.setdefault(name, done) is None or True
            )
        c.openPostLink(url)
        self.assertEqual(opened, [])
        answers["VacuumTube"]()
        self.assertEqual(opened, [("VacuumTube", url)])
        answers["FreeTube"]()
        self.assertEqual(len(opened), 1)

    def test_the_only_video_link_of_a_message(self):
        c = self.client
        c.config.settings.update(disposableLinks=False)
        video, other = "https://youtu.be/fjEtMxir3xI", "https://rumble.com/v6abc1.html"
        plain = ["matty:@anna", "https://example.org/", "text"]
        self.assertEqual(c.appLink([*plain, video, video]), video)
        self.assertEqual(c.appLink([video, *plain, other]), "")
        self.assertEqual(c.appLink(plain), "")
        c.config.settings["disposableLinks"] = True
        self.assertEqual(c.appLink([video]), "")

    def test_local_permalinks_use_own_authenticated_ids_and_focus_linked_reply(self):
        self.login()
        client = self.client
        root, reply = "a" * 26, "b" * 26
        original = dict(HELLO, id=root)
        child = dict(HELLO, id=reply, root_id=root, create_at=1000010)
        server = self.server
        server.overrides["GET", "/posts/" + root] = (200, original)
        server.overrides["GET", "/posts/" + reply] = (200, child)
        server.overrides["GET", "/posts/" + root + "/thread"] = (
            200,
            {"posts": {root: original, reply: child}, "order": [reply, root]},
        )
        server.overrides["GET", "/users/iris/teams/dev/threads/" + root] = (200, {})
        focused, external = [], []
        client.focusPost.connect(focused.append)
        client.linkRequest.connect(external.append)
        for prefix, key in (("", root), (server.url, reply)):
            client.openLink(prefix + "/dev/pl/" + key + "?source=chat#post")
            self.until(lambda: focused and focused[-1] == key and not client.api.replies)
            self.assertEqual((client.channelId, client.rootId), ("town", root))
        self.assertEqual(focused, [root, reply])
        client.openLink(server.url + "/dev/channels/town-square")
        self.until(lambda: not client.api.replies)
        self.assertEqual((client.channelId, client.rootId), ("town", ""))
        self.assertFalse(external)

    def test_permalinks_reject_foreign_sites_malformed_paths_and_stale_results(self):
        self.login()
        client, site = self.client, self.server.url
        client.config.settings["confirmLinks"] = True
        key = "a" * 26
        path = "/dev/pl/" + key
        external = []
        client.linkRequest.connect(external.append)
        with patch.object(client, "req") as request:
            for url in (
                "https://other.invalid" + path,
                "//other.invalid" + path,
                site + "2" + path,
                site.replace("://", "://user@") + path,
                site + path + "../bad",
                site + path + "0",
                site + path.replace("/pl/", "/pl/%2F"),
                site.replace("/mattermost", "") + path,
            ):
                client.openLink(url)
                self.assertEqual(external[-1], url)
            request.assert_not_called()
            client.openLink(path)
            late = request.call_args.args[2]
            self.assertEqual(request.call_args.args[:2], ("GET", "/posts/" + key))
            client.openLink(path)
            newer = request.call_args.args[2]
            late(dict(HELLO, id=key), "")
            self.assertFalse(client.rootId)
            newer(dict(HELLO, id=key, channel_id="../not-an-id"), "")
            self.assertFalse(client.rootId)
            client.openLink(path)
            late = request.call_args.args[2]
            client.selectChannel("direct")
            late(dict(HELLO, id=key), "")
            self.assertEqual((client.channelId, client.rootId), ("direct", ""))

    def test_last_successful_server_wins_over_the_star_and_unsuccessful_logins(self):
        c = self.client
        c.setting("remember", True)
        saved = {}
        with patch("matty.client.Wallet") as wallet:
            vault = wallet.return_value
            vault.get.side_effect = lambda url: saved.get(url, {})
            vault.save.side_effect = lambda url, state: saved.update({url: state})
            vault.forget.side_effect = lambda url: saved.pop(url, None)
            c.saveServer("Chat", self.server.url, "")
            self.assertFalse(c.config.resume_site)
            self.login("password")
            self.assertEqual(self.server.url, Config().resume_site)
            self.assertEqual(c.config.resume_file.stat().st_mode & 0o777, 0o600)
            c.disconnectServer()
            c.saveServer("Other", "https://other.invalid", "")
            self.assertEqual("https://other.invalid", Config().default)
            self.assertEqual(self.server.url, Config().resume_site)
            with patch.object(c, "req") as send:
                c.login("https://other.invalid", "password", "unknown", "bad", "")
                send.call_args.args[2](None, "Invalid", 401, {})
            self.assertEqual(self.server.url, Config().resume_site)
            self.client = fresh = self.make_client()
            fresh.config.settings.update(remember=True, autoConnect=True)
            fresh._preferences()
            self.server.calls.clear()
            fresh.restore()
            self.until(lambda: fresh.online and fresh.posts and not fresh.api.replies)
            self.assertEqual(self.server.calls[0][:2], ("GET", "/users/me"))
            self.assertNotIn("/users/login", [call[1] for call in self.server.calls])
            self.assertEqual(fresh.site, self.server.url)
            for path in (fresh.config.path, fresh.config.resume_file):
                self.assertNotIn("for-test-only", path.read_text())
                self.assertNotIn(self.server.token, path.read_text())
            fresh.logout()
            self.until(lambda: not fresh.signedIn)
            self.assertFalse(Config().resume_site)
            self.assertNotIn(self.server.url, saved)

    def test_resume_disabled_or_expired_and_template_does_not_read_wallet(self):
        c = self.client
        c.setting("remember", True)
        c.saveServer("Chat", self.server.url, "")
        c.config.last_login(self.server.url)
        with patch("matty.client.Wallet") as wallet:
            template = self.make_client(template=True)
            template.restore()
            template.disconnectServer()
            c.setting("autoConnect", False)
            c.restore()
            wallet.assert_not_called()
            self.assertTrue(c.config.resume_file.exists())
            c.setting("autoConnect", True)
            wallet.return_value.get.return_value = {"token": "expired"}
            c.restore()
            self.until(lambda: not c.busy)
            self.assertFalse(c.signedIn)
            self.assertFalse(c.config.resume_file.exists())
            c.restore()
            self.assertEqual(wallet.return_value.get.call_count, 1)

    def test_wallet_unavailable_never_writes_token_or_reuses_previous_site(self):
        c = self.client
        c.setting("remember", True)
        c.saveServer("Chat", self.server.url, "")
        old = c.saveServer("Previously used", "https://old.invalid", "")
        c.config.last_login(old)
        with patch("matty.client.Wallet", side_effect=RuntimeError):
            self.login()
        self.assertTrue(c.signedIn)
        self.assertFalse(Config().resume_site)
        self.assertNotIn(self.server.token, c.config.path.read_text())
        self.assertTrue(any("wallet" in message for message in self.feedback))

    def test_remember_can_be_enabled_later_and_forgotten(self):
        c = self.client
        self.login()
        self.assertFalse(c.config.resume_site)
        with patch("matty.client.Wallet") as wallet:
            wallet.return_value.get.return_value = {}
            c.setting("remember", True)
            self.assertEqual(Config().resume_site, self.server.url)
            c.setting("remember", False)
            self.assertFalse(Config().resume_site)
            wallet.return_value.forget.assert_called_once_with(self.server.url)

    def test_image_proxy_default_and_config(self):
        c = self.client
        self.assertTrue(c.settings["autoplayGifs"])
        self.assertFalse(c.imageProxyEnabled)
        c._got_config({"ImageProxyEnabled": "true"}, "")
        self.assertTrue(c.imageProxyEnabled)
        c._got_config({"HasImageProxy": "false", "ImageProxyEnabled": "true"}, "")
        self.assertFalse(c.imageProxyEnabled)
        c._got_config({"HasImageProxy": True}, "")
        self.assertTrue(c.imageProxyEnabled)
        c.disconnectServer()
        self.assertFalse(c.imageProxyEnabled)

    def test_wallet_restore_backoff_and_retry_with_real_loopback(self):
        c = self.client
        with patch("matty.client.Wallet") as wallet:
            wallet.return_value.get.return_value = {"token": self.server.token}
            with patch.object(c, "req") as send:
                c.login(self.server.url, "wallet", "", "", "")
                self.assertEqual(send.call_args.args[:2], ("GET", "/users/me"))
                send.call_args.args[2](None, "Temporarily unavailable", 503, {})
                self.assertTrue(c.busy and c.retrying and c.restoring)
                self.assertEqual(c.restoreTimer.interval(), 2000)
                c.retryNow()
                self.assertFalse(c.retrying)
                send.call_args.args[2](None, "Bad gateway", 502, {})
                self.assertEqual(c.restoreTimer.interval(), 4000)
            c.retryNow()
            self.until(lambda: c.online and c.posts and not c.api.replies)
            self.assertFalse(c.restoreTimer.isActive() or c.busy or c.restoring)
            self.assertEqual(wallet.return_value.get.call_count, 1)

    def test_cancel_restore_after_transport_failure(self):
        c = self.client
        with patch("matty.client.Wallet") as wallet:
            wallet.return_value.get.return_value = {"token": self.server.token}
            self.server.rest.close()
            c.login(self.server.url, "wallet", "", "", "")
            self.until(lambda: c.retrying or not c.busy)
            self.assertTrue(c.restoreTimer.isActive())
            c.cancel()
            c.retryNow()
            self.assertFalse(c.busy or c.restoring or c.restoreTimer.isActive())
            self.assertEqual(c.api.token, "")
            self.assertFalse(c.api.replies)

    def test_no_retry_of_password_token_or_expired_session(self):
        c = self.client
        with patch("matty.client.Wallet") as wallet, patch.object(c, "req") as send:
            wallet.return_value.get.return_value = {"token": self.server.token}
            for method, status in [("password", 503), ("token", 502), ("wallet", 401), ("wallet", 0)]:
                c.login(self.server.url, method, "iris", "test", "")
                send.call_args.args[2](None, "Rejected", status, {"transient": "true"})
                self.assertFalse(c.busy or c.retrying or c.restoreTimer.isActive())
                self.assertEqual(c.api.token, "")

    def test_custom_emoji_pages_and_repeated_pages(self):
        c = self.client
        first = [{"id": f"a{i}", "name": f"emote_{i}"} for i in range(200)]
        with patch.object(c, "req") as send:
            c._got_emoji(first, "")
            self.assertIn("page=1&per_page=200", send.call_args.args[1])
            send.call_args.args[2](first, "", 200, {})
            self.assertEqual(send.call_count, 1)
            send.call_args.args[2](
                [{"name": "bonus", "id": "z9"}, {"name": "bad", "id": "../x"}], "", 200, {}
            )
            self.assertEqual(len(c._custom), 201)
            self.assertEqual(c._custom["bonus"], "z9")

    def test_predict_edit_window_using_server_clock(self):
        c = self.client
        c._myId = "iris"
        c._channelId = "town"
        c.raw = {"x": {"id": "x", "user_id": "iris", "create_at": 1000000}}
        c._got_config({"PostEditTimeLimit": "60"}, "", 200, {"date": "Thu, 01 Jan 1970 00:17:30 GMT"})
        self.assertEqual(c.editReason("x"), "")
        c._clock_offset += 15000
        self.assertIn("1 minute", c.editReason("x"))
        c.send("too late", "x")
        self.assertIn("1 minute", self.feedback[-1])
        c._got_config({"PostEditTimeLimit": "0"}, "")
        self.assertIn("disabled", c.editReason("x"))
        c._got_config({"PostEditTimeLimit": "-1"}, "")
        self.assertEqual(c.editReason("x"), "")

    def test_sidebar_stats_notify_props_and_leave(self):
        c, server = self.client, self.server
        server.channels.append(dict(id="play", name="play", type="P", display_name="Play"))
        stats = "/channels/play/stats"
        mute = "/channels/play/members/iris/notify_props"
        leave = "/channels/play/members/iris"
        server.overrides.update(
            {
                ("GET", stats): (200, {"member_count": 41}),
                ("GET", "/channels/play/posts"): (200, {"posts": {}}),
                ("PUT", mute): (200, {}),
                ("DELETE", leave): (403, {"message": "You may not leave."}),
            }
        )
        self.login()
        self.assertTrue(c.posts[0]["newDivider"])
        self.assertEqual(c.sidebarRows[0]["display_name"], "Community")
        c.foldCategory("custom")
        self.assertTrue(c.sidebarRows[0]["folded"])
        self.assertEqual(c.sidebarRows[1]["id"], "town")
        c.search("direct", "Ot")
        self.assertEqual([x["id"] for x in c.results], ["direct"])
        c.leaveChannel("town")
        c.result("direct", "direct")
        c.leaveChannel("direct")
        c.selectChannel("play")
        c.inspectChannel()
        self.until(lambda: not c.api.replies)
        self.assertEqual(c.channelInfo["member_count"], 41)
        c.muteChannel(True)
        c.muteChannel(False)
        self.until(lambda: not c.channelBusy)
        self.assertTrue(c.channel["muted"])
        self.assertEqual(
            [e[2] for e in server.calls if e[1] == mute],
            [{"channel_id": "play", "user_id": "iris", "mark_unread": "mention"}],
        )
        c.draft("unsent")
        c.leaveChannel("play")
        self.until(lambda: not c.channelBusy)
        self.assertEqual(c.channelId, "play")
        self.assertEqual(c.currentDraft(), "unsent")
        server.overrides["DELETE", leave] = (200, {"status": "OK"})
        c.leaveChannel("play")
        self.until(lambda: c.channelId == "town" and not c.api.replies)
        self.assertNotIn(("play", ""), c.drafts)
        self.assertNotIn("play", [x.get("id") for x in c.sidebarRows])

    def test_several_membership_events_are_answered_with_one_read(self):
        self.login()
        c, timer = self.client, self.client._memberships
        self.assertEqual({u["id"] for u in c.members}, {"iris", "otto"})
        self.server.calls.clear()
        with patch.object(timer, "start", wraps=timer.start) as start:
            for number in range(20):
                c.receive("user_added", {"channel_id": "town", "user_id": f"new{number}"})
            # What is known already shows at once.
            c.receive("user_removed", {"channel_id": "town", "user_id": "otto"})
            self.assertEqual([u["id"] for u in c.members], ["iris"])
            # Another event does not put it off.
            start.assert_called_once_with()
        self.assertFalse(c.api.replies)
        self.until(lambda: not (timer.isActive() or c.api.replies))
        asked = [path for _, path, *_ in self.server.calls]
        for path in ("/users/me/teams/dev/channels", "/users/me/teams/dev/channels/members", "/users"):
            self.assertEqual(asked.count(path), 1, path)
        self.assertEqual({u["id"] for u in c.members}, {"iris", "otto"})
        c.receive("channel_updated", {})
        self.assertTrue(timer.isActive())
        c.chooseServers()
        self.assertFalse(timer.isActive())

    def test_revoke_membership_drops_displayed_posts_and_jumps_to_next(self):
        self.login()
        c = self.client
        self.server.channels = [CHANNELS[1]]
        with patch.object(c, "_drop_history", wraps=c._drop_history) as remove:
            c._sync()
            self.until(lambda: c.channelId == "direct" and not c.api.replies)
            remove.assert_called_once_with("town")
        self.assertEqual(c.posts, [])
        self.assertEqual(c.raw, {})

    def test_notification_routing_and_read_cutoff(self):
        self.login()
        c = self.client
        c._settings["showThreadReplies"] = False
        notices = []
        c.notification.connect(lambda *a: notices.append(a))
        c.window = type("Active", (), {"isActive": lambda _: True})()
        c.visibleChat = c.atEnd = True
        reply = dict(HELLO, id="reply1", root_id="hello", create_at=1797000100450)
        c._alert(reply, {"mentions": '["iris2"]'})
        self.assertFalse(notices)
        c.receive("posted", {"post": reply, "mentions": ["iris"], "team_id": "remote"})
        c.receive("posted", {"post": reply, "mentions": ["iris"], "team_id": "remote"})
        self.assertEqual(
            notices, [("Matty", "New message", "town", "hello", "reply1", "remote", 1797000100450.0)]
        )
        c._rootId = "hello"
        c._alert(reply, {"mentions": ["iris"]})
        self.assertEqual(len(notices), 1)
        c._active.record("town", "other", "sibling", reply["create_at"] - 1)
        c._active.seen("town", "")
        self.assertEqual(set(c._active.alerts), {"reply1", "sibling"})
        c._settings["showThreadReplies"] = True
        path = "/users/iris/teams/remote/threads/hello/read/1797000100450"
        self.server.overrides["PUT", path] = (200, {})
        c.notificationAction("read", "town", "hello", "reply1", "", "remote", notices[0][-1])
        self.until(lambda: not c.api.replies)
        self.assertIn(("PUT", path), [row[:2] for row in self.server.calls])
        self.assertEqual(set(c._active.alerts), {"sibling"})
        c.window = None

    def test_which_new_messages_are_heard(self):
        self.login()
        c, heard = self.client, []
        c.incoming.connect(heard.append)
        c._settings["notifyAllDms"] = False
        post = dict(HELLO, id="new1", create_at=1797000100450)
        mention = {"mentions": '["iris"]'}

        def arrives(expected, data=None, **changes):
            heard.clear()
            c._alert(dict(post, **changes), data or {})
            self.assertEqual(heard, expected, changes)

        arrives([False])
        arrives([True], mention)
        arrives([True], channel_id="direct")
        arrives([], mention, user_id="iris")
        arrives([], type="system_join_channel")
        arrives([], delete_at=5)
        for channel in c._channels:
            channel["muted"] = True
        arrives([])
        arrives([], mention)
        # A server lists the reader as mentioned in each direct message.
        arrives([], mention, channel_id="direct")
        for channel in c._channels:
            channel["muted"] = False
        # The chat that is being read stays quiet.
        c.window = type("Active", (), {"isActive": lambda _: True})()
        c.visibleChat = c.atEnd = True
        arrives([], mention)
        c.window = None

    def test_every_message_reaches_the_desktop_once_the_setting_is_on(self):
        self.login()
        c, notes, gone = self.client, [], []
        c.serverNotification.connect(lambda *args: notes.append(args))
        c.dismissAlert.connect(lambda session, post: gone.append(post))
        account, site = c._active, c.accountName(c.site)
        front = []
        c.window = type("Window", (), {"isActive": lambda _: bool(front)})()
        self.addCleanup(setattr, c, "window", None)
        post = dict(HELLO, message="Doors at <eight>", create_at=1797000100450)
        data = {"team_id": "dev", "channel_display_name": "Town Square", "sender_name": "@otto"}

        def arrives(pid, expected, **changes):
            notes.clear()
            c._passing.clear()  # More than a second after the one before.
            c._alert(dict(post, id=pid, **changes), data)
            self.assertEqual([(n[1], n[2], n[5]) for n in notes], expected, pid)

        arrives("off", [])
        c._settings["notifyAll"] = True
        c._settings["previews"] = True
        title = f"{site} · # Town Square · @otto"
        arrives("one", [(title, "Doors at &lt;eight&gt;", "one")])
        # A busy channel keeps one notification, with its newest message.
        arrives("two", [(title, "Doors at &lt;eight&gt;", "two")])
        self.assertEqual((gone, set(account.alerts)), (["one"], {"two"}))
        # The badge of a server counts what is meant for the reader.
        self.assertEqual(account.summary()["alerts"], 0)
        # With the switch for direct messages off, they are like any other message.
        c._settings["notifyAllDms"] = False
        arrives("chat", [(f"{site} · @otto", "Doors at &lt;eight&gt;", "chat")], channel_id="direct")
        self.assertEqual(account.summary()["alerts"], 0)
        account.seen("direct", "")
        c._settings["notifyAllDms"] = True
        c._settings["previews"] = False
        # The sound has a setting of its own.
        c._settings["messageSounds"] = "Off"
        arrives("silent", [("Matty", "New message", "silent")])
        front.append(True)  # Matty shows its own banner there, unless that is off.
        arrives("front", [])
        c._settings["activityBanners"] = False
        arrives("private", [("Matty", "New message", "private")])
        c._settings["activityBanners"] = True
        front.clear()
        c._settings["notifications"] = False
        arrives("none", [])
        c._settings["notifications"] = True
        for channel in c._channels:
            channel["muted"] = True
        arrives("muted", [])
        for channel in c._channels:
            channel["muted"] = False
        # A direct message and a mention stay as they are, beside the one for the channel.
        arrives("dm", [("Matty", "New message", "dm")], channel_id="direct")
        c._alert(dict(post, id="ping"), dict(data, mentions='["iris"]'))
        self.assertEqual(set(account.alerts), {"private", "dm", "ping"})
        self.assertEqual(account.summary()["alerts"], 2)
        account.seen("town", "")
        self.assertEqual(set(account.alerts), {"dm"})

    def test_a_busy_channel_has_one_notification_a_second(self):
        self.login()
        c, notes, gone = self.client, [], []
        c._settings.update(notifyAll=True, notifyAllDms=False)
        c.serverNotification.connect(lambda *args: notes.append(args[5]))
        c.dismissAlert.connect(lambda session, post: gone.append(post))
        account = c._active
        post = dict(HELLO, create_at=1797000100450)
        timer = self.enterContext(patch("matty.client.QTimer.singleShot"))

        def arrives(*pids, **changes):
            for pid in pids:
                c._alert(dict(post, id=pid, **changes), {"team_id": "dev"})

        def later():
            wait, _, done = timer.call_args.args
            timer.reset_mock()
            self.assertEqual(wait, 1000)
            notes.clear()
            done()
            return notes

        # The first shows at once, and of the others the newest.
        arrives("one", "two", "three")
        self.assertEqual((notes, gone), (["one"], []))
        self.assertEqual((later(), gone), (["three"], ["one"]))
        arrives("four")
        self.assertEqual(later(), ["four"])
        self.assertEqual((later(), set(account.alerts)), ([], {"four"}))
        # Another channel and a mention do not wait for it.
        arrives("five")
        notes.clear()
        arrives("chat", channel_id="direct")
        c._alert(dict(post, id="ping"), {"team_id": "dev", "mentions": '["iris"]'})
        self.assertEqual(notes, ["chat", "ping"])
        c._passing.clear()

        # What was read or deleted in that second stays away, and so does all of it in front.
        front = []
        c.window = type("Window", (), {"isActive": lambda _: bool(front)})()
        self.addCleanup(setattr, c, "window", None)
        for name, change in (
            ("read", lambda: account.seen("town", "")),
            ("deleted", lambda: account._remove_unread("last")),
            ("in front", lambda: front.append(True)),
            ("off", lambda: (front.clear(), c._settings.update(notifyAll=False))),
        ):
            with self.subTest(name):
                c._settings["notifyAll"] = True
                front.clear()
                arrives("first", "last")
                change()
                self.assertEqual(later(), [])
                self.assertEqual(c._passing, {})
        c._settings["notifyAll"] = True
        front.clear()
        arrives("first", "last")
        account.close()
        self.assertEqual(later(), [])

    def test_the_title_of_a_notification_is_short_plain_text(self):
        self.login()
        c, notes = self.client, []
        c._settings.update(notifyAll=True, previews=True)
        c.serverNotification.connect(lambda *args: notes.append(args[1:3]))
        site = c.accountName(c.site)
        long = "Release planning for the summer festival 2027"
        for sender, channel, expected in (
            ("@otto", "Q&A Victor's <b>room</b>", "# Q&A Victor's <b>room</b> · @otto"),
            ("Otto\n\n\nO'Brien", " Town\u2028 \u2029Square\t", "# Town Square · Otto O'Brien"),
            ("o" * 41, long, "# " + long[:39] + "… · " + "o" * 39 + "…"),
            ("\n", "\n", "# Channel · Mattermost"),
        ):
            for mentions, title in (("[]", expected), ('["iris"]', expected.split(" · ")[1])):
                with self.subTest(title):
                    notes.clear()
                    c._passing.clear()
                    c._alert(
                        dict(HELLO, message="Bread & <b>"),
                        dict(sender_name=sender, channel_display_name=channel, mentions=mentions),
                    )
                    self.assertEqual(notes, [(f"{site} · {title}", "Bread &amp; &lt;b&gt;")])

    def test_only_the_newest_message_shows_once_its_channel_is_known(self):
        self.login()
        c, notes, asked = self.client, [], []
        c._settings["notifyAll"] = True
        c.serverNotification.connect(lambda *args: notes.append(args[5]))
        account = c._active
        request = account.request

        def note(method, path, done, body=None):
            if path.endswith("/members/me"):
                asked.append(done)
            else:
                request(method, path, done, body)

        self.enterContext(patch.object(account, "request", note))
        loud = {"notify_props": {"mark_unread": "all"}}
        post = dict(HELLO, channel_id="alerts", create_at=1797000100450)

        def arrives(pid):
            c._alert(dict(post, id=pid), {"team_id": "lab"})

        arrives("one")
        arrives("two")
        self.assertEqual((notes, len(asked)), ([], 1))
        asked.pop()(loud, "")
        self.assertEqual((notes, set(account.alerts)), (["two"], {"two"}))
        # Deleted or read before the server answered.
        for event, data in (
            ("post_deleted", {"post": dict(post, id="three")}),
            ("channel_viewed", {"channel_id": "alerts"}),
        ):
            with self.subTest(event):
                notes.clear()
                account._mutes.clear()
                c._passing.clear()
                arrives("three")
                account._event(event, data)
                asked.pop()(loud, "")
                self.assertEqual(notes, [])

    def test_a_thread_that_is_not_followed_can_be_marked_as_read(self):
        self.login()
        c, account, notes, asked, problems = self.client, self.client._active, [], [], []
        c._settings["notifyAll"] = True
        c._settings["showThreadReplies"] = False
        c.serverNotification.connect(lambda *args: notes.append(args))
        c.feedback.connect(problems.append)
        reply = dict(HELLO, id="reply1", root_id="hello", create_at=1797000100450)
        c._alert(reply, {"team_id": "dev"})
        session, _, _, channel, root, pid, team, stamp = notes[0]
        self.assertEqual((root, set(account.alerts), set(account.unreads)), ("hello", {pid}, {pid}))
        with patch.object(account, "request", side_effect=lambda *a: asked.append(a)):
            for status, left in ((500, {pid}), (404, set())):
                c.serverAction(session, "read", channel, root, pid, "", team, stamp)
                method, path, done = asked.pop()
                self.assertEqual(
                    (method, path), ("PUT", "/users/iris/teams/dev/threads/hello/read/1797000100450")
                )
                done(None, "It failed", status)
                self.assertEqual((set(account.alerts), set(account.unreads)), (left, left))
        self.assertEqual(problems, ["It failed"])

    def test_a_team_that_was_not_opened_keeps_its_muted_channels_quiet(self):
        self.login()
        c, heard, asked = self.client, [], []
        c.incoming.connect(heard.append)
        account = c._active
        request = account.request

        def note(method, path, done, body=None):
            if path.startswith("/channels/alerts"):
                asked.append(done)
                self.assertEqual((method, path), ("GET", "/channels/alerts/members/me"))
            else:
                request(method, path, done, body)

        self.enterContext(patch.object(account, "request", note))
        post = dict(HELLO, id="new1", channel_id="alerts", create_at=1797000100450)
        elsewhere = {"team_id": "lab"}
        quiet, loud = ({"notify_props": {"mark_unread": mark}} for mark in ("mention", "all"))
        c._alert(post, elsewhere)
        c._alert(dict(post, id="new2"), elsewhere)
        self.assertEqual((heard, len(asked)), ([], 1))
        asked[0](quiet, "")
        c._alert(dict(post, id="new3"), elsewhere)
        self.assertEqual((heard, len(asked)), ([], 1))
        account._event("channel_member_updated", {"channelMember": "{}"})
        c._alert(dict(post, id="new4"), elsewhere)
        asked[1]({}, "Offline")
        c._alert(dict(post, id="new5"), dict(elsewhere, mentions='["iris"]'))
        asked[2](loud, "")
        c._alert(dict(post, id="new6"), elsewhere)
        self.assertEqual((heard, len(asked)), ([True, False], 3))
        # Another change while the server is still asked loses nothing.
        account._event("channel_member_updated", {"channelMember": "{}"})
        c._alert(dict(post, id="new7"), elsewhere)
        account._event("channel_member_updated", {"channelMember": "{}"})
        asked[3](loud, "")
        self.assertEqual((heard, len(asked)), ([True, False, False], 4))

    def test_a_plugin_that_starts_again_is_asked_what_it_does(self):
        self.login()
        account = self.client._active
        asked = self.enterContext(patch.object(account.plugin, "refreshAccess"))
        ours = {"id": "ceo.villa.matty", "version": "4.14.0"}
        for manifest in (ours, json.dumps(ours)):
            asked.reset_mock()
            account._event("plugin_enabled", {"manifest": manifest})
            asked.assert_called_once_with()
        asked.reset_mock()
        for event, data in (
            ("plugin_enabled", {"manifest": {"id": "com.example.other"}}),
            ("plugin_enabled", {"manifest": None}),
            ("plugin_enabled", {}),
            ("plugin_disabled", {"manifest": ours}),
        ):
            account._event(event, data)
        account.panel_running = False
        account._event("plugin_enabled", {"manifest": ours})
        account.panel_running = True
        asked.assert_not_called()

    def test_inline_notification_opens_channel_and_replies_in_thread(self):
        self.login()
        c = self.client
        self.assertTrue(c.settings["showThreadReplies"])
        c.selectChannel("direct")
        self.until(lambda: not c.api.replies)
        notes = []
        c.serverNotification.connect(lambda *args: notes.append(args))
        post = dict(HELLO, id="reply1", root_id="hello", create_at=1100000)
        self.server.messages["reply1"] = post
        c.receive("posted", {"post": post, "mentions": ["iris"], "team_id": "dev"})
        session, _, _, channel, root, pid, team, stamp = notes[0]
        self.assertEqual((channel, root, pid), ("town", "hello", "reply1"))
        c.serverAction(session, "open", channel, root, pid, "", team, stamp)
        self.until(lambda: "reply1" in c.raw and not c.api.replies)
        self.assertEqual((c.channelId, c.rootId), ("town", ""))
        self.assertEqual(c.posts[-1]["id"], "reply1")
        c.serverAction(session, "reply", channel, root, pid, "answer", team, stamp)
        self.until(lambda: "mine" in self.server.messages)
        self.assertEqual(self.server.messages["mine"]["root_id"], "hello")

        # A later reply with the same server timestamp must survive the first read.
        c._alert(dict(post, id="reply2"), {"mentions": ["iris"]})
        path = "/channels/members/iris/mark_read"
        self.server.overrides["POST", path] = (200, {})
        c.serverAction(session, "read", channel, root, pid, "", team, stamp)
        self.until(lambda: "reply1" not in c._active.alerts)
        self.assertIn(("POST", path, ["town"]), [row[:3] for row in self.server.calls])
        self.assertEqual(set(c._active.alerts), {"reply2"})
        self.assertTrue(c.channel["unread"])

    def test_viewing_inline_replies_clears_push_through_visible_post(self):
        from matty.push import Push

        self.login()
        c, account = self.client, self.client._active
        push = Push(c.config, c, inactive=True)
        data = dict(channel="town", root="hello", post="reply1", user="iris", at=1100000)
        with patch.object(account, "online", False), patch("matty.push.atomic"):
            push.message({"url": c.site}, data, {})
        account.record("town", "next", "reply2", 1200000)
        account.record("direct", "other", "unrelated", 1000000)
        self.assertEqual(set(account.alerts), {"reply1", "reply2", "unrelated"})
        c.updatePost(dict(HELLO, id="reply1", root_id="hello", create_at=data["at"]))
        c.window = type("Active", (), {"isActive": lambda _: True})()
        c.visibleChat = c.atEnd = True
        with patch.object(c, "req") as view:
            c.markViewed()
            self.assertEqual(view.call_args.args[:2], ("POST", "/channels/members/me/view"))
            view.call_args.args[2]({}, "")
        c.window = None
        self.assertEqual(set(account.alerts), {"reply2", "unrelated"})

    def test_direct_preferences_and_notification_reply_deduplication(self):
        self.login()
        c = self.client
        alerts = []
        c.notification.connect(lambda *a: alerts.append(a))
        event = dict(HELLO, id="dm1", channel_id="direct")
        c._settings["notifyAllDms"] = False
        c._alert(event, {})
        self.assertFalse(alerts)
        c._settings["notifyAllDms"] = True
        c._alert(event, {})
        self.assertEqual(len(alerts), 1)
        c._alert(dict(event, type="system_join_channel"), {})
        self.assertEqual(len(alerts), 1)
        c._channels[-1]["muted"] = True
        c._alert(event, {})
        self.assertEqual(len(alerts), 1)
        calls = []
        with patch.object(c, "req", side_effect=lambda *a: calls.append(a)):
            for reply in ("ok", "ok", self.server.token, " "):
                c.notificationAction("reply", "direct", "thread", "dm1", reply)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][:2], ("POST", "/posts?set_online=false"))
        self.assertEqual(calls[0][3]["pending_post_id"], calls[1][3]["pending_post_id"])
        self.assertEqual(calls[0][3]["root_id"], "thread")

    def test_read_fallback_and_newer_message_race(self):
        self.login()
        c = self.client
        event = dict(HELLO, id="dm1", channel_id="direct")
        c._alert(event, {})
        pending = []
        with patch.object(c, "req", side_effect=lambda *a: pending.append(a)):
            c.notificationAction("read", "direct", "", "dm1", "")
            self.assertEqual(pending[0][1], "/channels/members/iris/mark_read")
            self.assertEqual(pending[0][3], ["direct"])
            pending[0][2]({}, "Permission denied", 403)
            self.assertEqual(len(pending), 1)
            c.notificationAction("read", "direct", "", "dm1", "")
            pending[1][2]({}, "Not found", 404)
            self.assertEqual(pending[2][1], "/channels/members/me/view")
            c._alert(dict(event, id="dm2"), {})
            pending[2][2]({}, "")
            self.assertTrue(c.channels[-1]["unread"])
            c.notificationAction("read", "direct", "", "dm2", "")
            pending[3][2]({}, "")
            self.assertFalse(c.channels[-1]["unread"])

    def test_mentions_use_account_and_team_then_open_reply_in_context(self):
        self.login()
        c, server = self.client, self.server
        root = dict(HELLO, message="@iris welcome")
        reply = dict(
            root, id="reply", message="@iris join us?", root_id="hello", user_id="jane", create_at=2000000
        )
        posts = {
            "hello": root,
            "reply": reply,
            "removed": dict(reply, id="removed", delete_at=1),
            "bad": dict(reply, id="bad", root_id="../other"),
        }
        server.overrides["POST", "/teams/dev/posts/search"] = 200, {"posts": posts, "order": list(posts)}
        server.overrides["POST", "/users/ids"] = (
            200,
            [{"id": "jane", "username": "jane", "nickname": "Jane"}],
        )
        server.overrides["GET", "/posts/hello/thread"] = (
            200,
            {"posts": {"hello": root, "reply": reply}, "order": ["reply", "hello"]},
        )
        server.overrides["GET", "/users/iris/teams/dev/threads/hello"] = 200, {}
        c.search("mentions", "from:someone")
        self.until(lambda: not c.searching and not c.api.replies)
        self.assertIn(
            {"terms": "@iris", "is_or_search": False, "page": 0, "per_page": 60},
            [body for _, path, body, _ in server.calls if path == "/teams/dev/posts/search"],
        )
        self.assertEqual([p["id"] for p in c.results], ["reply", "hello"])
        self.assertEqual(c.resultAuthor("jane"), "Jane")
        self.assertEqual(c.rootId, "")
        focused = []
        c.focusPost.connect(focused.append)
        c.result("mentions", "reply")
        self.until(lambda: focused and not c.api.replies)
        self.assertEqual((c.channelId, c.rootId, focused), ("town", "hello", ["reply"]))

    def test_activity_ignores_stale_feeds_and_never_uses_template_network(self):
        offline = self.make_client(template=True)
        with patch.object(offline, "req") as send:
            offline.search("mentions", "old query")
            send.assert_not_called()
            self.assertFalse(offline.searching or offline.results)
        self.login()
        c = self.client
        pending = []
        with patch.object(c, "req", side_effect=lambda *a: pending.append(a)):
            c.search("mentions", "")
            c.search("saved", "")
            pending[0][2]({"posts": {"hello": HELLO}}, "")
            self.assertTrue(c.searching)
            self.assertFalse(c.results)
            pending[1][2](None, "Not allowed.")
            self.assertEqual(c.searchError, "Not allowed.")
            c.search("mentions", "")
            self.assertFalse(c.searchError)
            late = pending[-1][2]
            c.selectTeam("elsewhere")
            late({"posts": {"hello": HELLO}}, "")
            self.assertFalse(c.searching or c.results)
            with patch.dict(c._me, username="iris in:secret"):
                with patch.object(c, "req") as send:
                    c.search("mentions", "")
                    send.assert_not_called()

    def test_unread_threads_and_member_pagination(self):
        self.server.overrides["GET", "/users/iris/teams/dev/threads"] = (
            200,
            {
                "threads": [
                    {"post": HELLO, "unread_replies": 3, "participants": [PEER], "last_reply_at": 3000},
                    {"post": dict(HELLO, id="seen"), "unread_replies": 0},
                ]
            },
        )
        self.login()
        c = self.client
        c.search("unreadThreads", "")
        self.until(lambda: not c.searching)
        self.assertEqual(len(c.results), 1)
        self.assertEqual(c.results[0]["participants"], [PEER])
        self.assertEqual(c.results[0]["unreadReplies"], 3)
        requests = []
        with patch.object(c, "req", side_effect=lambda *a: requests.append(a)):
            c._loadMembers("town")
            page = [dict(id="p" + str(i), username=str(i)) for i in range(200)]
            requests[0][2](page, "")
            self.assertIn("page=1", requests[-1][1])
            requests[-1][2]([page[-1], ME], "")
            self.assertEqual(len(c.members), 201)
            c._loadMembers("town")
            obsolete = requests[-1][2]
            c._loadMembers("town")
            requests[-1][2]([ME], "")
            obsolete([PEER], "")
            self.assertEqual([m["id"] for m in c.members], ["iris"])

    def test_recent_channel_roster_reappears_then_refreshes_and_clears_on_denial(self):
        self.login()
        c = self.client
        requests = []
        with patch.object(c, "req", side_effect=lambda *a: requests.append(a)), patch.object(c, "load"):
            c._loadMembers("town")
            requests[-1][2]([ME, PEER], "")
            c.selectChannel("second")
            self.assertFalse(c.members)
            obsolete = requests[-1][2]
            c.receive("status_change", {"user_id": "otto", "status": "online"})
            c.selectChannel("town")
            self.assertEqual([u["id"] for u in c.members], ["otto", "iris"])
            obsolete([PEER], "")
            self.assertEqual(len(c.members), 2)
            requests[-1][2]([ME], "")
            self.assertEqual([u["id"] for u in c.members], ["iris"])
            c.selectChannel("second")
            c.selectChannel("town")
            self.assertEqual(len(c.members), 1)
            requests[-1][2](None, "Denied", 403)
            self.assertNotIn("town", c._rosters)
            self.assertFalse(c.members)

    def test_presence_and_profile_updates_reuse_rendered_posts(self):
        c = self.client
        self.server.messages = {
            str(i): dict(HELLO, id=str(i), user_id="iris", create_at=i + 1) for i in range(100)
        }
        self.server.messages["0"].update(
            user_id="otto", message="**Look** https://example.invalid/otter.gif", reply_count=1
        )
        self.server.messages["1"]["root_id"] = "0"
        self.server.messages["2"]["metadata"] = {"reactions": [{"user_id": "otto", "emoji_name": "heart"}]}
        self.server.messages["3"].update(reply_count=1, participants=[{"id": "otto"}])
        self.login()
        c.receive("status_change", {"user_id": "otto", "status": "online"})
        old = c._posts
        self.assertEqual(len(old), 100)
        self.assertTrue(old[0]["inlineGifs"])
        changed = []
        c.timelineModel.dataChanged.connect(lambda start, *_: changed.append(start.row()))
        with patch("matty.client.decorate", wraps=decorate) as render:
            c.users["other"] = {"id": "other", "username": "other"}
            with patch.object(c, "_label_channels") as labels, patch.object(c, "_sort_members") as sort:
                c.receive("status_change", {"user_id": "other", "status": "online"})
                labels.assert_not_called()
                sort.assert_not_called()
            self.assertIs(c._posts, old)
            c.receive("status_change", {"user_id": "otto", "status": "away"})
            self.assertEqual(changed, [0, 3])
            self.assertEqual(c.posts[0]["author"]["status"], "away")
            self.assertEqual(c.posts[3]["faces"][0]["status"], "away")
            self.assertEqual(old[3]["faces"][0]["status"], "online")
            changed.clear()
            c.receive("user_updated", {"user": dict(PEER, nickname="River")})
            self.assertEqual(changed, [0, 1, 2, 3])
            self.assertTrue(c.posts[1]["replyTo"].startswith("River · "))
            self.assertEqual(c.posts[2]["reacts"][0]["users"], ["River"])
            self.assertEqual(old[2]["reacts"][0]["users"], ["Otto"])
            self.assertIs(c._posts[0]["parts"], old[0]["parts"])
            self.assertIs(c._posts[0]["inlineGifs"], old[0]["inlineGifs"])
            self.assertIs(c._posts[99], old[99])
            render.assert_not_called()
            projected = c.posts
            c._render()
            self.assertEqual(render.call_count, 100)
            self.assertEqual(c.posts, projected)

    def test_one_message_that_fails_leaves_the_others(self):
        self.server.messages = {
            n: dict(HELLO, id=n, message=f"text {n}", create_at=k + 1) for k, n in enumerate("abc")
        }
        deep = []
        for _ in range(9900):
            deep = [deep]
        self.server.messages["a"]["props"] = dict(
            attachments=[7, {"fields": 50_000_000}], override_username=9, other=deep
        )

        def failing(post, *args, **options):
            if post.get("message") in ("text b", "Pending"):
                raise IndexError
            return decorate(post, *args, **options)

        with patch("matty.client.decorate", failing):
            self.login()
            self.client.outbox.add("town", "", "iris", "Pending", [], 2000000)
            self.client._render()
        posts = self.client.posts
        self.assertEqual([row["id"] for row in posts[:3]], ["a", "b", "c"])
        self.assertEqual(posts[0]["attachments"][0]["fields"], [])
        self.assertIn("text b", posts[1]["body"])
        self.assertIn("text c", posts[2]["body"])
        self.assertIn("Pending", posts[3]["body"])
        self.assertTrue(posts[3]["localOnly"])
        # Another message with these words is read as usual.
        self.assertNotIn("text b", self.client._html)

    def test_a_message_with_other_than_text_leaves_the_others(self):
        rows = self.server.messages = {}
        for number, fields in enumerate(
            (
                dict(message=["x"]),
                dict(message={"x": 1}),
                dict(user_id=["x"]),
                dict(user_id="iris", root_id="p2"),
                dict(),
            )
        ):
            pid = f"p{number}"
            rows[pid] = dict(HELLO, id=pid, message=f"text {pid}", create_at=number + 1) | fields
        self.login()
        for pid, writer in (("p5", ["x"]), ("p6", "otto")):
            row = dict(HELLO, id=pid, message=f"text {pid}", create_at=9, user_id=writer)
            self.client.receive("posted", {"post": row})
        posts = self.client.posts
        self.assertEqual([row["id"] for row in posts], [*rows, "p5", "p6"])
        for row in posts[:2]:
            self.assertIn("cannot be shown", row["body"])
        for row in posts[2:]:
            self.assertIn("text " + row["id"], row["body"])

    def test_member_pages_update_author_and_outbox_without_reformatting(self):
        self.login()
        c = self.client
        item = c.outbox.add("town", "", "iris", "Pending", [], 2000000)
        item.error = "Retry"
        c._render()
        with patch.object(c, "req") as fetch, patch("matty.client.decorate", wraps=decorate) as render:
            c._loadMembers("town")
            fetch.call_args.args[2]([dict(ME, nickname="Violet"), dict(PEER, nickname="River")], "")
            fetch.call_args.args[2]([{"user_id": "otto", "status": "dnd"}], "")
            render.assert_not_called()
        self.assertEqual(c.posts[0]["author"]["nickname"], "River")
        self.assertEqual(c.posts[0]["author"]["status"], "dnd")
        self.assertEqual(c.posts[-1]["author"]["nickname"], "Violet")
        self.assertEqual(c.posts[-1]["sendError"], "Retry")
        self.assertTrue(c.posts[-1]["localOnly"])
        projected = c.posts
        c._render()
        self.assertEqual(c.posts, projected)

    def test_rosters_bounded_and_invalidated_on_membership_change_or_logout(self):
        self.login()
        c = self.client
        requests = []
        with patch.object(c, "req", side_effect=lambda *a: requests.append(a)), patch.object(c, "load"):
            for i in range(13):
                c.selectChannel(f"room{i}")
                requests[-1][2]([PEER], "")
            self.assertEqual(len(c._rosters), 12)
            self.assertNotIn("room0", c._rosters)
            c.receive("user_removed", {"user_id": "otto", "channel_id": "room12"})
            self.assertNotIn("room12", c._rosters)
            self.assertFalse(c.members)
            c._forget_conversation("room11")
            self.assertNotIn("room11", c._rosters)
        c.disconnectServer()
        self.assertFalse(c._rosters)

    def test_member_stats_racing_with_unread_and_live_post(self):
        self.login()
        c = self.client
        requests = []
        with patch.object(c, "req", side_effect=lambda *a: requests.append(a)):
            c._channelsForTeam("dev", False)
            outdated = next(r[2] for r in requests if r[1].endswith("channels/members"))
            c._alert(dict(HELLO, id="other", create_at=1100000), {"mentions": ["iris"]})
            outdated([dict(channel_id="town", msg_count=1, mention_count=0)], "")
            self.assertTrue(c.channel["unread"])
            self.assertEqual(c.channelMentions, 1)
            c.postAction("hello", "unread")
            mark = requests[-1][2]
            c.selectChannel("direct")
            mark({}, "")
            self.assertFalse(c.channel.get("unread"))
            c.selectChannel("town")
            self.assertEqual(c._unread_since, HELLO["create_at"] - 1)

    def test_inline_reply_context_completions_and_earlier_page(self):
        self.login()
        c = self.client
        c.updatePost(dict(HELLO, id="child", create_at=2000000, root_id="hello"))
        self.assertIn("Otto", c.posts[-1]["replyTo"])
        self.assertEqual(c.posts[0]["faces"][0]["id"], "otto")
        self.assertEqual(c.completions("@", "Ott")[0]["name"], "otto")
        self.assertFalse(c.completions("~", "iris__otto"))
        self.assertLessEqual(len(c.completions(":", "")), 6)
        c.raw = {str(i): dict(HELLO, id=str(i), create_at=i + 1) for i in range(100)}
        c._render()
        with patch.object(c, "req") as fetch:
            c.atEnd = True
            c.nearStart()
            fetch.assert_not_called()
            c.atEnd = False
            c.nearStart()
            self.assertIn("before=0", fetch.call_args.args[1])
            fetch.call_args.args[2]({"posts": {}}, "")
            c.nearStart()
            self.assertEqual(fetch.call_count, 1)

    def test_password_mfa_and_navigation(self):
        c = self.client
        c.login(self.server.url, "password", "iris", "for-test-only", "")
        self.until(lambda: not c.busy)
        self.assertEqual(c.error, "Enter your MFA code.")
        self.assertFalse(c.signedIn)
        self.login("password")
        self.assertEqual(c.teamId, "dev")
        self.assertEqual(c.channelId, "town")
        self.assertEqual(c.members[0]["status"], "online")
        self.assertEqual(c.channels[1]["display_name"], "Otto")
        self.assertEqual(c.posts[0]["message"], HELLO["message"])
        self.assertTrue(c.channel["unread"])
        self.assertTrue(any(e["name"] == "customcat" for e in c.emoji))
        c.draft("Unsent")
        c.selectChannel("direct")
        self.until(lambda: not c.loading)
        self.assertEqual(c.currentDraft(), "")
        c.selectChannel("town")
        self.until(lambda: not c.loading)
        self.assertEqual(c.currentDraft(), "Unsent")
        c.logout()
        self.until(lambda: not c.signedIn)
        self.assertIn("/users/logout", [row[1] for row in self.server.calls])
        self.assertEqual(c.api.token, "")

    def test_token_upload_send_react_edit_and_delete(self):
        self.login()
        c = self.client
        source = self.temp / "note.txt"
        source.write_bytes(b"example attachment")
        chosen = Chosen(self)
        chosen.paths = [source]
        c.chooseAttachments()
        self.until(lambda: c.attachments and c.attachments[0].get("id"))
        self.assertIn(b'filename="note.txt"', self.server.uploaded)
        self.assertIn(b"\r\n\r\ntown\r\n", self.server.uploaded)
        self.assertIn(source.read_bytes(), self.server.uploaded)
        c.draft("refused")
        c.send("refused", "")
        self.until(lambda: not c.sending)
        self.assertIn("Read only.", self.feedback)
        self.assertEqual(c.currentDraft(), "refused")
        self.assertTrue(c.attachments)
        c.send("A note", "")
        self.until(lambda: not c.sending)
        self.assertEqual(c.posts[-1]["file_ids"], ["file1"])
        self.assertEqual(c.attachments, [])
        self.assertEqual(c.currentDraft(), "")
        c.react("mine", "wave")
        self.until(lambda: c.posts[-1]["reacts"])
        c.send("Updated note", "mine")
        self.until(lambda: not c.sending)
        self.assertEqual(c.posts[-1]["message"], "Updated note")
        target = self.temp / "download.txt"
        chosen.target = target
        c.download("file1", "note.txt")
        self.until(target.exists)
        self.assertEqual(target.read_bytes(), source.read_bytes())
        self.assertNotIn("x-requested-with", self.server.calls[-1][3])
        c.postAction("mine", "delete")
        self.until(lambda: len(c.posts) == 1)
        c.logout()
        self.assertFalse(c.signedIn)
        self.assertNotIn("/users/logout", [row[1] for row in self.server.calls])

    def test_realtime_events_and_reconnect(self):
        self.login()
        c, server = self.client, self.server
        notices = []
        c.notify.connect(lambda *args: notices.append(args))
        self.assertEqual(server.frames[0]["action"], "authentication_challenge")
        server.broadcast("typing", user_id="otto", channel_id="town")
        self.until(lambda: "Otto" in c.typing)
        note = dict(HELLO, id="later", message="After joining", create_at=3000000)
        server.broadcast("posted", post=json.dumps(note), mentions='["iris"]', sender_name="Otto")
        self.until(lambda: bool(notices))
        self.assertEqual(notices[0], ("Matty", "New message", "town"))
        self.assertEqual(c.posts[-1]["id"], "later")
        server.broadcast("post_deleted", post=json.dumps(note))
        self.until(lambda: len(c.posts) == 1)
        server.sockets[-1].close()
        self.until(lambda: not c.online)
        server.messages["later"] = note
        self.until(lambda: c.online and len(c.posts) == 2)
        self.assertEqual(len(server.sockets), 2)
        self.assertEqual(c.posts[-1]["message"], "After joining")

    def test_redirect_is_refused_and_expired_session_is_cleared(self):
        self.login()
        result = []
        c = self.client
        c.req("GET", "/redirect", lambda *args: result.append(args))
        self.until(lambda: bool(result))
        self.assertEqual(result[0][2], 302)
        self.assertTrue(result[0][1])
        self.server.token = "changed"
        c.refreshMe()
        self.until(lambda: not c.signedIn)
        self.assertIn("expired", c.error)
        self.assertEqual(c.api.token, "")
        self.assertEqual(c.posts, [])

    def test_template_exports_no_secrets_and_never_authenticates(self):
        self.client = c = self.make_client(template=True)
        site = c.saveServer("Local", self.server.url, "")
        c.setting("mode", "Bigscreen")
        c.setting("allowWebRTC", False)
        c.login(site, "password", "iris", "for-test-only", "123456")
        c.login(site, "token", "", "sample-session", "")
        c.demo()
        path = self.temp / "default.json"
        Chosen(self).target = path
        c.exportSettings()
        self.app.processEvents()
        self.assertFalse(c.signedIn)
        self.assertFalse(c.api.token)
        self.assertFalse(self.server.calls or self.server.frames or self.server.sockets)
        self.assertFalse(c.config.path.exists())
        self.assertNotIn("sample-session", path.read_text())
        self.assertNotIn("for-test-only", path.read_text())
        loaded = Config(path=path)
        self.assertEqual(loaded.default, site)
        self.assertEqual(loaded.settings["mode"], "Bigscreen")
        self.assertFalse(loaded.settings["allowWebRTC"])
