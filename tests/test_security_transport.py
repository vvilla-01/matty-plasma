"""Synthetic sessions and browser events only. No network, wallet or embedded browser."""

import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QUrl
from PySide6.QtNetwork import QHostAddress, QNetworkCookie, QNetworkProxy, QNetworkReply, QTcpServer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.client import Client
from matty.config import Config
from matty.extras import Extras
from matty.network import FETCHED_ADDRESS, Transport
from matty.offline import keep_interface_offline
from matty.plugin import BASE, Plugin
from matty.server_json import loads
from matty.sso_process import SignIn as SignInProcess
from matty.voice import Voice

SITE = "https://example.invalid/team"


class TransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=directory))
        self.api = Transport()
        self.api.base = SITE
        self.api.http = Mock()
        self.addCleanup(self.api.reset)

    def client(self):
        plugin = Plugin(self.api)
        voice = Voice(self.api)
        plugin.voice = voice
        client = Client(Config(), self.api, plugin, voice, Extras(self.api))
        self.addCleanup(client.disconnectServer)
        return client

    def test_require_canonical_secure_site_for_both_transports(self):
        self.api.my_id = "iris"
        with patch("matty.network.QWebSocket") as open_socket:
            for site, token in (
                ("http://example.invalid", "synthetic"),
                (SITE + "?query", "synthetic"),
                ("https://user@example.invalid", "synthetic"),
                (SITE, "invalid token"),
                (SITE, 42),
            ):
                self.api.base, self.api.token = site, token
                done = Mock()
                self.api.request("GET", "/api/v4/users/me", done)
                self.api.listen()
                self.app.processEvents()
                self.assertTrue(done.call_args.args[1])
            open_socket.assert_not_called()
            self.api.http.sendCustomRequest.assert_not_called()

    def test_extra_headers_are_limited_to_expected_metadata(self):
        for headers in (
            {"Authorization": "unrelated"},
            {"Cookie": "unrelated"},
            {"If-None-Match": "bad\nvalue"},
            {"X-Stream-Handle": " " * 9000},
        ):
            done = Mock()
            self.api.request("GET", "/plugins/example/status", done, headers=headers)
            self.app.processEvents()
            self.assertTrue(done.call_args.args[1])
        self.api.http.sendCustomRequest.assert_not_called()

    def reply(self, body, status, headers=()):
        reply = self.api.http.sendCustomRequest.return_value
        reply.rawHeaderPairs.return_value = headers
        reply.bytesAvailable.return_value = len(body)
        reply.attribute.return_value = status
        reply.error.return_value = QNetworkReply.NetworkError.NoError
        reply.property.return_value = False
        reply.isOpen.return_value = True
        reply.readAll.return_value = body
        reply.finished.connect.call_args.args[0]()

    def test_error_feedback_does_not_repeat_credentials_or_urls(self):
        self.api.token = "session-sample"
        for value in ("session-sample", "sample-password", "sample-mfa"):
            done = Mock()
            self.api.request(
                "POST", "/api/v4/users/login", done, {"password": "sample-password", "token": "sample-mfa"}
            )
            self.reply(b'{"message":"Rejected ' + value.encode() + b'"}', 401)
            self.assertEqual(done.call_args.args[1], "HTTP 401")
        for key in ("t", "d"):
            done = Mock()
            self.api.request("GET", f"/plugins/example/clips/download?{key}=sample-ticket", done)
            self.reply(b'{"message":"Expired sample-ticket"}', 403)
            self.assertEqual(done.call_args.args[1], "HTTP 403")
        done = Mock()
        self.api.request("GET", "/plugins/example/lookup?private=yes", done)
        self.reply(b"", 0)
        self.api.http.sendCustomRequest.return_value.errorString.assert_not_called()

    def test_only_login_can_supply_a_session_header(self):
        for method, path, expected in (
            ("GET", "/api/v4/users/me", {}),
            ("POST", "/api/v4/users/login", {"token": "synthetic"}),
        ):
            done = Mock()
            self.api.request(method, path, done)
            self.reply(b"{}", 200, [(b"Token", b"synthetic"), (b"Set-Cookie", b"test")])
            self.assertEqual(done.call_args.args[3], expected)
        done = Mock()
        self.api.request("POST", "/api/v4/users/login", done)
        self.reply(b"{}", 200, [(b"Token", b"first"), (b"Token", b"second")])
        self.assertFalse(done.call_args.args[3].get("token"))

    def test_close_discards_pending_callbacks_and_socket_events(self):
        self.api.my_id, self.api.token = "iris", "synthetic"
        done = Mock()
        self.api.request("GET", "/api/v4/users/me", done)
        with patch("matty.network.QWebSocket") as factory:
            self.api.listen()
            old = factory.return_value
            self.api.reset()
            self.api.base, self.api.token = SITE, "new-session"
            self.api.socket = new = Mock()
            self.api.waiting = True
            old.connected.connect.call_args.args[0]()
            old.pong.connect.call_args.args[0]()
            self.reply(b"{}", 401)
            new.sendTextMessage.assert_not_called()
            self.assertTrue(self.api.waiting)
            done.assert_not_called()
            self.api.http.clearAccessCache.assert_called_once()

    def test_pictures_that_a_slow_site_holds_up_do_not_hold_up_the_chat(self):
        server = QTcpServer()
        self.assertTrue(server.listen(QHostAddress.LocalHost))
        self.addCleanup(server.close)
        waiting = []

        def accepted():
            while server.hasPendingConnections():
                peer = server.nextPendingConnection()

                def read(peer=peer):
                    if b" /api/v4/users/me " not in bytes(peer.readAll()):
                        waiting.append(peer)
                        return
                    peer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
                    peer.disconnectFromHost()

                peer.readyRead.connect(read)
                if peer.bytesAvailable():
                    read()

        server.newConnection.connect(accepted)
        api = Transport()
        self.addCleanup(api.reset)
        api.base, api.token = f"http://127.0.0.1:{server.serverPort()}", "synthetic"
        # Qt makes six connections to one server. These would have used up every one.
        for path in (BASE + "/picture?url=", "/api/v4/image?url="):
            for number in range(6):
                reply = api.request("GET", f"{path}{number}", Mock(), raw=True, media=True)
                self.assertIs(reply.manager(), api.fetched)
                self.assertEqual(reply.request().transferTimeout(), 30000)
        done = Mock()
        self.assertIs(api.request("GET", "/api/v4/users/me", done).manager(), api.http)
        for _ in range(200):
            QTest.qWait(10)
            if done.called and waiting:
                break
        self.assertEqual(done.call_args.args[:2], ({}, ""))
        self.assertTrue(waiting)

    def test_a_picture_with_too_long_an_address_costs_no_connection(self):
        self.api.token, self.api.fetched = "synthetic", self.api.http
        for path in (BASE + "/picture?url=", "/api/v4/image?url="):
            done, room = Mock(), FETCHED_ADDRESS - len(self.api.base + path)
            self.api.request("GET", path + "a" * (room + 1), done, raw=True, media=True)
            self.api.http.sendCustomRequest.assert_not_called()
            QTest.qWait(1)
            self.assertEqual(done.call_args.args, (None, "The picture's address is too long.", 0, {}))
            self.api.request("GET", path + "a" * room, Mock(), raw=True, media=True)
            self.api.http.sendCustomRequest.assert_called_once()
            self.api.http.sendCustomRequest.reset_mock()

    def test_another_sites_answer_is_not_this_servers_word(self):
        self.api.my_id, self.api.token = "iris", "synthetic"
        self.api.fetched = self.api.http
        expired, refused = Mock(), Mock()
        self.api.expired.connect(expired)
        self.api.appRefused.connect(refused)
        huge = b"[" + b"[]," * 30000 + b"0]"
        with patch("matty.network.loads", wraps=loads) as read:
            # Mattermost's image proxy hands on whatever the other site said.
            for body, status in (
                (b"GIF89a", 401),
                (b'{"message":"Sign in"}', 401),
                (huge, 410),
                (b"{", 500),
            ):
                done = Mock()
                self.api.request("GET", "/api/v4/image?url=x", done, raw=True, media=True)
                self.reply(body, status)
                self.assertEqual(done.call_args.args[0], {})
                self.assertTrue(done.call_args.args[1])
                self.assertEqual(done.call_args.args[2], status)
            read.assert_not_called()
            expired.assert_not_called()
            # The plugin's own refusals still count, and no answer to a failure is read without end.
            self.api.request("GET", BASE + "/picture?url=x", Mock(), raw=True, media=True)
            self.reply(b'{"code":"app_outdated"}', 403)
            refused.assert_called_once_with("app_outdated")
            read.reset_mock()
            self.api.request("GET", "/api/v4/files/a", Mock(), raw=True, media=True)
            self.reply(huge, 404)
            read.assert_not_called()
            done = Mock()
            self.api.request("GET", "/api/v4/posts", done)
            self.reply(huge, 200)
            self.assertEqual(len(done.call_args.args[0]), 30001)
        self.api.request("GET", "/api/v4/files/a", Mock(), raw=True, media=True)
        self.reply(b'{"id":"api.expired","message":"Sign in","status_code":401}', 401)
        expired.assert_called_once_with()

    def test_only_mattermosts_own_error_ends_or_takes_away_anything(self):
        self.api.my_id, self.api.token = "iris", "synthetic"
        expired = Mock()
        self.api.expired.connect(expired)

        def answered(body, status, path="/api/v4/users/me"):
            done = Mock()
            self.api.request("GET", path, done)
            self.reply(body, status)
            return done.call_args.args[1:3]

        for status in (401, 403, 404, 410):
            own = json.dumps({"id": "api.error", "message": "No.", "status_code": status}).encode()
            for body in (
                b"<html>Forbidden</html>",
                b"",
                b"[]",
                b'{"message":"No."}',
                own.replace(b'"api.error"', b"5"),
                own.replace(str(status).encode(), b"400"),
            ):
                with self.subTest(status=status, body=body):
                    error, seen = answered(body, status)
                    self.assertIn(error, (f"HTTP {status}", "No."))
                    self.assertEqual(seen, 502)
            self.assertEqual(answered(b"<html>" + b" " * 17 * 1024 * 1024, status)[1], 502)
            expired.assert_not_called()
            self.assertEqual(answered(own, status), ("No.", status))
            self.assertEqual(expired.call_count, int(status == 401))
            expired.reset_mock()
            # A plugin has errors of its own form.
            self.assertEqual(answered(b"Not found", status, BASE + "/access")[1], status)
        self.assertEqual(answered(b"<html>", 400)[1], 400)

    def test_wrong_websocket_target_receives_no_credentials(self):
        self.api.my_id, self.api.token = "iris", "synthetic"
        with patch("matty.network.QWebSocket") as factory:
            self.api.listen()
            socket = factory.return_value
            socket.requestUrl.return_value = QUrl("wss://other.invalid/")
            socket.connected.connect.call_args.args[0]()
            socket.abort.assert_called_once()
            socket.sendTextMessage.assert_not_called()

    def test_wallet_restore_binds_saved_user_even_after_a_retry(self):
        client = self.client()
        with patch("matty.client.Wallet") as wallet, patch.object(client, "req") as send:
            wallet.return_value.get.return_value = {"token": "sample", "uid": "iris"}
            client.login(SITE, "wallet", "", "", "")
            send.call_args.args[2](None, "Retry", 503, {})
            client.retryNow()
            send.call_args.args[2]({"id": "otto"}, "", 200, {})
            self.assertFalse(client.signedIn or client.api.token or client.busy)
            self.assertIn("saved account", client.error)
            wallet.return_value.save.assert_not_called()

    def test_reject_invalid_login_token_and_keep_verified_token(self):
        client = self.client()
        with (
            patch.object(client, "req") as send,
            patch("matty.client.Account") as account,
            patch.object(client, "_mount"),
        ):
            client.login(SITE, "password", "iris", "synthetic", "")
            send.call_args.args[2]({"id": "iris"}, "", 200, {"token": "bad token"})
            self.assertFalse(client.api.token or client.busy)
            account.assert_not_called()
            client.login(SITE, "token", "", "sample", "")
            send.call_args.args[2]({"id": "iris"}, "", 200, {"token": "unrelated"})
            account.assert_called_once_with(client, SITE, "sample", True)

    def test_signin_process_has_only_browser_environment(self):
        private = {
            "QTWEBENGINE_REMOTE_DEBUGGING": "123",
            "QTWEBENGINE_DISABLE_SANDBOX": "1",
            "HTTPS_PROXY": "sample",
            "PCSCLITE_CSOCK_NAME": "/run/pcscd/pcscd.comm",
            "LIBVA_DRIVERS_PATH": "/tmp/drivers",
            "VK_LOADER_DRIVERS_DISABLE": "other",
            "QT_FORCE_STDERR_LOGGING": "0",
        }
        with patch.dict(os.environ, private, DISPLAY=":7"):
            flow = SignInProcess(SITE, Mock(), Mock())
            self.addCleanup(flow.close)
            env = flow.worker.processEnvironment()
            self.assertEqual(env.value("DISPLAY"), ":7")
            for key in (*private, "DBUS_SESSION_BUS_ADDRESS", "HOME"):
                self.assertFalse(env.contains(key))

    def test_signin_callback_is_bound_to_site_scope_and_cookie_path(self):
        from matty.sso import SignIn

        flow = Mock(site=QUrl(SITE), tokens=set(), callback=False)
        flow.same.side_effect = lambda url: SignIn.same(flow, url)
        nav = Mock()
        nav.isMainFrame.return_value = True
        nav.url.return_value = QUrl(SITE + "/login/gitlab/complete?code=private")
        SignIn.navigation(flow, nav)
        self.assertTrue(flow.callback)
        SignIn.show_origin(flow, nav.url())
        title = flow.setWindowTitle.call_args.args[0]
        self.assertIn("https://example.invalid", title)
        self.assertNotIn("private", title)
        cookie = QNetworkCookie(b"MMAUTHTOKEN", b"sample")
        cookie.setSecure(True)
        cookie.setDomain("example.invalid")
        cookie.setPath("/other")
        SignIn.capture(flow, cookie)
        self.assertFalse(flow.tokens)
        cookie.setPath("/team/")
        SignIn.capture(flow, cookie)
        self.assertEqual(flow.tokens, {"sample"})
        nav.url.return_value = QUrl(SITE + "-other/")
        SignIn.navigation(flow, nav)
        self.assertFalse(flow.callback or flow.tokens)

    def test_the_interface_is_off_the_network_again_after_the_signin_window(self):
        from matty.sso import QWebEngineView, SignIn

        kind = QNetworkProxy.ProxyType
        self.addCleanup(QNetworkProxy.setApplicationProxy, QNetworkProxy(kind.NoProxy))
        # The window without a browser in it.
        self.enterContext(patch("matty.sso.QWebEngineProfile"))
        self.enterContext(patch("matty.sso.SignInRequests"))
        self.enterContext(patch("matty.sso.PrivatePage"))
        self.enterContext(patch.multiple(SignIn, setPage=Mock(), page=Mock(), load=Mock()))
        self.enterContext(patch.object(SignIn, "url", return_value=QUrl(SITE)))
        self.enterContext(patch.object(QWebEngineView, "closeEvent"))

        def way_out():
            return QNetworkProxy.applicationProxy().type()

        for finished in (True, False):
            keep_interface_offline()
            said, before = [], []

            def told(value):
                said.append(value)
                before.append(way_out())

            flow = SignIn(SITE, told, told)
            self.assertEqual(way_out(), kind.NoProxy)
            if finished:
                flow.callback, flow.tokens = True, {"sample"}
                flow.loaded(True)
            else:
                flow.close()
            self.assertEqual(said, ["sample" if finished else "Sign-in cancelled."])
            self.assertEqual((before, way_out()), ([kind.Socks5Proxy], kind.Socks5Proxy))

    def test_signin_requests_allow_only_secure_pages_and_inline_images_or_fonts(self):
        from matty.sso import QWebEngineUrlRequestInfo, SignInRequests

        kind = QWebEngineUrlRequestInfo.ResourceType
        for url, resource, allowed in (
            (SITE, kind.ResourceTypeMainFrame, True),
            ("https://id.example.invalid", kind.ResourceTypeScript, True),
            ("http://example.invalid", kind.ResourceTypeMainFrame, False),
            ("file:///sample", kind.ResourceTypeScript, False),
            ("https://user@example.invalid", kind.ResourceTypeImage, False),
            ("data:image/png,abc", kind.ResourceTypeImage, True),
            ("data:text/html,abc", kind.ResourceTypeMainFrame, False),
        ):
            info = Mock()
            info.requestUrl.return_value = QUrl(url)
            info.resourceType.return_value = resource
            SignInRequests.interceptRequest(None, info)
            self.assertEqual(info.block.called, not allowed)


class DiagnosticPrivacy(unittest.TestCase):
    def test_escaped_credential_and_bidi_display_controls(self):
        from matty.network import error_message

        for value in ("invalid sample%2Fvalue", "code\u202echeck", "x" * 4100):
            self.assertEqual(error_message({"message": value}, 400, None, ["sample/value"]), "HTTP 400")
