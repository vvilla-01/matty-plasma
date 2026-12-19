"""Loopback Mattermost with a real Qt HTTP client, WebSocket upgrade and controller."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from PySide6.QtCore import QUrl
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtWebSockets import QWebSocketServer
from PySide6.QtWidgets import QApplication

from matty.client import Client
from matty.config import Config
from matty.extras import Extras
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
        table = {
            "/users/me": ME,
            "/users/me/teams": [TEAM],
            "/users/me/teams/unread": [{"team_id": "dev", "mention_count": 1}],
            "/users/me/preferences": [],
            "/config/client": {},
            "/emoji": [{"id": "cat", "name": "customcat"}],
            "/users/me/teams/dev/channels": CHANNELS,
            "/users/me/teams/dev/channels/members": [{"channel_id": "town", "msg_count": 0}],
            "/users/ids": [PEER],
            "/users": [ME, PEER],
            "/users/status/ids": [{"user_id": "otto", "status": "online"}],
            "/channels/town/posts": {"order": list(self.messages)[::-1], "posts": self.messages},
            "/channels/direct/posts": {"order": [], "posts": {}},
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
        c.upload(QUrl.fromLocalFile(str(source)))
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
        c.download("file1", QUrl.fromLocalFile(str(target)))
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
        c.configFile(QUrl.fromLocalFile(str(path)), True)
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
