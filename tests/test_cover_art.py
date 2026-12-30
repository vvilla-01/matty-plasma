"""Verify music and video artwork, through a server's image proxy and without one."""

import os
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from decoding import settle
from PySide6.QtCore import QBuffer, QIODevice, QObject, Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.media import COVER_LIMIT, Media, anonymous_request
from matty.network import Transport

SPOTIFY = "https://i.scdn.co/image/" + "ab31" * 10
YOUTUBE = "https://i.ytimg.com/vi/fjEtMxir3xI/hqdefault.jpg"


def image(kind="PNG", size=64):
    pixels = QImage(size, size, QImage.Format_RGB32)
    pixels.fill(Qt.red)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    assert pixels.save(buffer, kind)
    return bytes(buffer.data())


class Client(QObject):
    prefs = Signal()
    sessionEnded = Signal()


class CoverArt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        c = self.client = Client()
        c.settings = dict(
            linkPreviews=True, disposableLinks=False, remoteGifs=False, remember=True, cache=True
        )
        c.online = c.imageProxyEnabled = c.serverConfigured = True
        c.req = Mock(return_value=None)
        c.api = Transport()
        c.api.my_id, c.api.token = "alice", "session"
        c.history = Mock()
        self.media = Media(c)
        self.addCleanup(c.api.reset)
        self.addCleanup(self.media.clear)
        self.received = []
        self.media.ready.connect(lambda key, src: self.received.append((key, src)))

    def load(self, url=YOUTUBE):
        key = self.media.coverKey(url)
        self.assertEqual(key, "cover:" + url)
        self.assertFalse(self.media.image(key))
        return self.client.req.call_args.args[2]

    def test_only_exact_artwork_paths_and_online_opt_in(self):
        m, c = self.media, self.client
        for variant in ["default", "hqdefault", "mqdefault", "sddefault", "maxresdefault"]:
            self.assertTrue(m.coverKey(YOUTUBE.replace("hqdefault", variant)))
        for url in [
            YOUTUBE + "?id=42",
            YOUTUBE + "#x",
            SPOTIFY[:-1],
            SPOTIFY + "f",
            SPOTIFY.replace("https:", "http:"),
            SPOTIFY.replace("co/", "co.example.org/"),
            YOUTUBE.replace("/vi/", "/../vi/"),
            YOUTUBE.replace("i.ytimg.com", "i.ytimg.com@x.test"),
            YOUTUBE.replace(".jpg", ".gif"),
            YOUTUBE.replace("/fj", "/f"),
            "file:///tmp/cover.jpg",
        ]:
            self.assertFalse(m.coverKey(url))
            self.assertFalse(m.image("cover:" + url))
        for obj, attr, value in [
            (c, "online", False),
            (c, "serverConfigured", False),
            (c.api, "my_id", ""),
            (c.api, "token", ""),
            (c.api, "offline", True),
            (c.api, "demo", True),
        ]:
            with patch.object(obj, attr, value):
                self.assertFalse(m.coverKey(SPOTIFY))
                self.assertFalse(m.image("cover:" + SPOTIFY))
        c.req.assert_not_called()

    def test_response_types_limits_and_no_disk_cache(self):
        m, c = self.media, self.client
        for bad in (
            b"GIF89a",
            b"<svg/>",
            b"\x89PNG\r\n\x1a\nacTL",
            image(size=1500),
            image() + bytes(COVER_LIMIT),
        ):
            self.load()(bad, "", 200)
        self.load()(image(), "", 302)
        self.assertFalse(self.received)
        self.assertFalse(m.cache)
        self.load()(image(), "", 200, {"cache-control": "private, no-store"})
        settle(m)
        self.assertTrue(self.received.pop()[1].startswith("image://matty-preview/"))
        self.assertFalse(m.cache)
        for url, kind in ((SPOTIFY, "JPEG"), (YOUTUBE, "PNG")):
            key = "cover:" + url
            callback = self.load(url)
            method, path, _ = c.req.call_args.args
            self.assertEqual((method, urlsplit(path).path), ("GET", "/image"))
            self.assertEqual(parse_qs(urlsplit(path).query), {"url": [url]})
            self.assertEqual(c.req.call_args.kwargs, {"raw": True, "media": True})
            count = c.req.call_count
            self.assertFalse(m.image(key))
            callback(image(kind), "", 200)
            settle(m)
            self.assertEqual(self.received.pop(), (key, m.image(key)))
            self.assertTrue(m.cache[key].startswith(f"data:image/{kind.lower()};"))
            self.assertEqual(c.req.call_count, count)
        self.assertFalse(c.history.mock_calls)
        c.sessionEnded.emit()
        self.assertFalse(m.cache)

    def test_opt_out_cancels_and_late_reply_cannot_repopulate(self):
        c, m = self.client, self.media
        for key, value in (("linkPreviews", False), ("disposableLinks", True)):
            self.load(SPOTIFY)(image(), "", 200)
            old = self.load()
            with patch.dict(c.settings, {key: value}):
                c.prefs.emit()
                self.assertFalse(m.pending or m.cache)
                self.assertFalse(m.coverKey(YOUTUBE))
                self.assertFalse(m.image("cover:" + SPOTIFY))
            current = self.load()
            old(image(), "", 200)
            self.assertIn("cover:" + YOUTUBE, m.pending)
            self.assertFalse(m.cache)
            c.sessionEnded.emit()
            current(image(), "", 200)
            self.assertFalse(m.cache)

    def test_authenticated_loopback_proxy_does_not_follow_redirect(self):
        c, m = self.client, self.media
        server = QTcpServer()
        self.assertTrue(server.listen(QHostAddress.LocalHost))
        self.addCleanup(server.close)
        c.api.base = f"http://127.0.0.1:{server.serverPort()}"
        c.req = lambda method, path, callback, **kw: c.api.request(method, "/api/v4" + path, callback, **kw)
        requests = []

        def accepted():
            peer = server.nextPendingConnection()

            def answer():
                if b"\r\n\r\n" not in bytes(peer.peek(peer.bytesAvailable())):
                    return
                requests.append(bytes(peer.readAll()).lower())
                peer.write(
                    b"HTTP/1.1 302 Found\r\nLocation: /other\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                )
                peer.disconnectFromHost()

            peer.readyRead.connect(answer)
            answer()

        server.newConnection.connect(accepted)
        m.image(m.coverKey(YOUTUBE))
        self.assertEqual(len(m.cover_replies), 1)
        self.assertEqual(next(iter(m.cover_replies)).readBufferSize(), COVER_LIMIT + 1)
        for _ in range(120):
            QTest.qWait(15)
            if not m.pending:
                break
        self.assertFalse(m.pending or m.cache or m.cover_replies or self.received)
        self.assertEqual(len(requests), 1)
        self.assertIn(b"authorization: bearer session", requests[0])
        self.assertTrue(requests[0].startswith(b"get /api/v4/image?url="))

    def test_the_servers_own_copy_comes_first(self):
        c, m = self.client, self.media
        c.plugin = Mock()
        c.plugin.keeps_copy.side_effect = lambda url: url != SPOTIFY
        copy = {"x-matty-picture": "copy", "cache-control": "private, max-age=3600"}
        with patch.object(m, "_anonymous", return_value=None) as anonymous:
            key = m.coverKey(YOUTUBE)
            for proxy, elsewhere in ((True, c.req), (False, anonymous)):
                c.imageProxyEnabled = proxy
                for data, error, status, headers in (
                    (None, "HTTP 404", 404, {}),
                    (image(), "", 200, {}),
                    (b"RIFF....WEBP", "", 200, copy),
                ):
                    self.assertFalse(m.image(key))
                    url, answered = c.plugin.picture.call_args.args
                    self.assertEqual(url, YOUTUBE)
                    elsewhere.assert_not_called()
                    answered(data, error, status, headers)
                    elsewhere.assert_called_once()
                    self.assertIn(key, m.pending, "still on its way, from the proxy or the site")
                    m._cancel_covers()
                    elsewhere.reset_mock()

            # No answer, or one that broke off, is no reason to ask the site.
            for status, headers in ((0, {}), (200, copy)):
                self.assertFalse(m.image(key))
                c.plugin.picture.call_args.args[1](None, "Operation canceled", status, headers)
                self.assertNotIn(key, m.pending)
            c.req.assert_not_called()
            anonymous.assert_not_called()

            # Opting out while the server is asked: nobody else is.
            self.assertFalse(m.image(key))
            answered = c.plugin.picture.call_args.args[1]
            c.settings["linkPreviews"] = False
            answered(None, "HTTP 404", 404, {})
            self.assertNotIn(key, m.pending)
            self.assertFalse(m.image(key))
            c.settings["linkPreviews"] = True
            self.assertFalse(m.image(key))
            answered = c.plugin.picture.call_args.args[1]
            m._cancel_covers()
            answered(None, "HTTP 404", 404, {})
            c.req.assert_not_called()
            anonymous.assert_not_called()

            # A site that is left alone is asked for as before.
            self.assertFalse(m.image(m.coverKey(SPOTIFY)))
            anonymous.assert_called_once()

        self.assertFalse(m.image(key))
        c.plugin.picture.call_args.args[1](image("JPEG"), "", 200, copy)
        self.until(lambda: self.received)
        self.assertEqual(self.received.pop(), (key, m.image(key)))

    def test_which_way_artwork_came(self):
        c, m = self.client, self.media
        self.load()(image("JPEG"), "", 200, {})
        self.until(lambda: self.received)
        key, _ = self.received.pop()
        self.assertEqual(m.way(key), "server")
        m.clear()
        c.imageProxyEnabled = False
        with patch.object(m, "_anonymous", return_value=None) as anonymous:
            m.image(key)
            url, got = anonymous.call_args.args
            self.assertEqual(url, YOUTUBE)
            got(image("JPEG"), "", 200)
            self.until(lambda: self.received)
            self.assertEqual(m.way(key), "site")
            # An answer that comes after everything was let go says nothing anymore.
            m.clear()
            got(image("JPEG"), "", 200)
            self.assertFalse(m.straight)

    def test_without_a_proxy_the_site_is_asked_without_the_session(self):
        c, m = self.client, self.media
        c.imageProxyEnabled = False
        server = QTcpServer()
        self.assertTrue(server.listen(QHostAddress.LocalHost))
        self.addCleanup(server.close)
        requests, answers = [], []

        def accepted():
            peer = server.nextPendingConnection()

            def answer():
                if b"\r\n\r\n" not in bytes(peer.peek(peer.bytesAvailable())):
                    return
                requests.append(bytes(peer.readAll()).lower())
                status, body = answers.pop(0)
                head = f"HTTP/1.1 {status}\r\nLocation: /other\r\nContent-Length: {len(body)}\r\n"
                peer.write(head.encode() + b"Connection: close\r\n\r\n" + body)
                peer.disconnectFromHost()

            peer.readyRead.connect(answer)
            answer()

        server.newConnection.connect(accepted)
        asked = []

        def local(url):
            asked.append(url)
            return anonymous_request(f"http://127.0.0.1:{server.serverPort()}/{len(asked)}")

        key = m.coverKey(YOUTUBE)
        self.enterContext(patch("matty.media.anonymous_request", local))
        # A redirect, a missing video and an oversized answer all leave the drawn stand-in.
        for reply in (
            ("302 Found", b""),
            ("404 Not Found", image("JPEG")),
            ("200 OK", image("JPEG") + bytes(COVER_LIMIT)),
        ):
            answers.append(reply)
            self.assertFalse(m.image(key))
            self.until(lambda: not m.pending)
            self.assertFalse(m.cache or m.cover_replies or self.received)
        answers.append(("200 OK", image("JPEG")))
        self.assertFalse(m.image(key))
        self.until(lambda: self.received)
        self.assertEqual(self.received.pop(), (key, m.image(key)))
        self.assertEqual((asked, len(requests)), ([YOUTUBE] * 4, 4))
        for request in requests:
            self.assertNotIn(b"authorization", request)
            self.assertNotIn(b"cookie", request)
            self.assertNotIn(b"referer", request)
        c.req.assert_not_called()
        # Turning link previews off also stops a request on its way.
        m.clear()
        self.assertFalse(m.image(key))
        self.assertEqual(len(m.cover_replies), 1)
        with patch.dict(c.settings, linkPreviews=False):
            c.prefs.emit()
        self.until(lambda: not m.cover_replies)
        self.assertFalse(m.pending or m.cache or self.received)

    def until(self, condition):
        for _ in range(200):
            if condition():
                return
            QTest.qWait(15)
        self.fail("Timed out")
