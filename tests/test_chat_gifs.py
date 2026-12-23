"""Simulated signed-in GIF responses. No third-party requests are made."""

import base64
import os
import unittest
from unittest.mock import Mock
from urllib.parse import parse_qs, quote, urlsplit

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QNetworkRequest
from PySide6.QtWidgets import QApplication

from matty.formatting import beside_gifs, decorate
from matty.media import Media, anonymous_request, giphy_asset, image_source
from matty.network import Transport

URL = "https://media3.giphy.com/media/xyz123/200.gif?cid=abc"
SITE = "https://chat.example.org/site"
GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")


class Client(QObject):
    sessionEnded = Signal()
    prefs = Signal()


class ChatGifs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.c = Client()
        self.c.api = Transport()
        self.c.api.my_id = "alice"
        self.c.api.base = SITE
        self.c.api.token = "private"
        self.c.imageProxyEnabled = False
        self.c.settings = {"remoteGifs": True}
        self.c.req = Mock(return_value=None)
        self.m = Media(self.c)
        self.addCleanup(self.m.clear)

    def test_only_matching_rendered_parts_disappear(self):
        for token in [
            URL,
            "<" + URL + ">",
            "![gif](" + URL + ")",
            "![A wave](" + URL + ")",
            "[GIF](" + URL + ")",
        ]:
            message = "Hello " + token + " https://example.org"
            item = decorate({"id": "p", "message": message}, {}, set())
            self.assertEqual(item["message"], message)
            self.assertEqual(item["inlineGifs"], [{"url": URL, "source": URL}])
            self.assertIn("giphy.com", item["parts"][0]["html"])
            rendered = self.m.gifHtml(item["parts"][0]["gifText"], [], [URL])
            self.assertNotIn("giphy.com", rendered)
            self.assertIn("https://example.org", rendered)
            self.assertIn("Hello", rendered)
        around = "[![Build](" + URL + ")](https://ci.example.org/1)"
        for text in ["`" + URL + "`", "[Descriptive link](" + URL + ")", around, "See " + around + " now"]:
            self.assertEqual(beside_gifs(text, [URL]), text)
        self.assertFalse(decorate({"id": "p", "message": "```\n" + URL + "\n```"}, {}, set())["inlineGifs"])

    def test_embedded_link_and_share_page(self):
        page = "https://giphy.com/gifs/a-wave-xyz123"
        meta = {
            "embeds": [
                {"type": "opengraph", "url": page, "data": {"images": [{"url": URL}], "title": "GIF"}}
            ]
        }
        row = decorate({"id": "e", "message": page, "metadata": meta}, {}, set())
        self.assertEqual(row["inlineGifs"], [{"url": page, "source": URL}])
        self.assertFalse(self.m.gifHtml(row["parts"][0]["gifText"], [], [page]))
        self.assertEqual(
            decorate({"id": "r", "message": page}, {}, set())["inlineGifs"][0]["source"],
            "https://media.giphy.com/media/xyz123/giphy.gif",
        )

    def test_external_policy_and_anonymous_request(self):
        self.assertTrue(giphy_asset(URL))
        self.assertEqual(self.m.gifKey(URL), "public:" + URL)
        tenor = "https://media.tenor.com/abcd1234/game-night.gif"
        self.assertEqual(self.m.gifKey(tenor), "public:" + tenor)
        self.assertFalse(self.m.gifKey("https://media.tenor.com.other.invalid/abcd/game-night.gif"))
        request = anonymous_request(URL)
        self.assertFalse(request.hasRawHeader("Authorization"))
        self.assertEqual(
            request.attribute(QNetworkRequest.RedirectPolicyAttribute), QNetworkRequest.ManualRedirectPolicy
        )
        for address in [
            "https://host.test/photo.gif",
            "http://media.giphy.com/1.gif",
            "https://media.giphy.com.evil.test/1.gif",
            "https://user@media.giphy.com/media/a.gif",
            "https://media.giphy.com:8192/media/a.gif",
        ]:
            self.assertFalse(self.m.gifKey(address))
        self.c.settings["remoteGifs"] = False
        self.c.prefs.emit()
        self.assertFalse(self.m.gifKey(URL))
        self.assertFalse(self.m.image("public:" + URL))
        self.c.req.assert_not_called()

    def test_proxy_callback_invalid_response_and_session_change(self):
        self.c.imageProxyEnabled = True
        address = "https://media.example.org/image.gif"
        key = self.m.gifKey(address)
        self.m.image(key)
        req = self.c.req.call_args
        self.assertEqual(req.args[0], "GET")
        self.assertEqual(urlsplit(req.args[1]).path, "/image")
        self.assertEqual(parse_qs(urlsplit(req.args[1]).query), {"url": [address]})
        req.args[2]({"message": "no"}, "no", 403, {})
        self.assertFalse(self.m.cache)
        self.m.image(key)
        late = self.c.req.call_args.args[2]
        self.c.sessionEnded.emit()
        late(GIF, "", 200, {})
        self.assertFalse(self.m.cache)

    def test_address_rewritten_to_the_image_proxy_of_this_server(self):
        address = "https://media.example.org/image.gif?size=2&v=a%20b"
        rewritten = SITE + "/api/v4/image?url=" + quote(address, safe="")
        self.assertFalse(self.m.gifKey(rewritten))
        self.c.imageProxyEnabled = True
        row = decorate({"id": "p", "message": f"Hello ![wave]({rewritten})"}, {}, set())
        # This address does not end in .gif. Mattermost says in the metadata that it is one.
        self.assertFalse(row["inlineGifs"])
        meta = {"images": {rewritten: {"format": "gif", "width": 2, "height": 2}}}
        row = decorate({"id": "p", "message": f"Hello ![wave]({rewritten})", "metadata": meta}, {}, set())
        self.assertEqual(row["inlineGifs"], [{"url": rewritten, "source": rewritten}])
        for link in (rewritten, rewritten.removeprefix(SITE)):
            self.assertEqual(self.m.gifKey(link), "proxy:" + address)
        self.m.image(self.m.gifKey(rewritten))
        method, path = self.c.req.call_args.args[:2]
        self.assertEqual((method, urlsplit(path).path), ("GET", "/image"))
        self.assertEqual(parse_qs(urlsplit(path).query), {"url": [address]})
        inner = quote("https://media.example.org/image.gif", safe="")
        for link in (
            "https://other.example.org/api/v4/image?url=" + inner,
            "http://chat.example.org/site/api/v4/image?url=" + inner,
            SITE + ".example.net/api/v4/image?url=" + inner,
        ):
            # Another server's link is only ever a page of its own, fetched through this proxy.
            self.assertIn(self.m.gifKey(link), ("", "proxy:" + link))
        for path in (
            "image?url=" + quote("http://media.example.org/image.gif", safe=""),
            "image?url=" + quote("https://user@media.example.org/image.gif", safe=""),
            "image?url=" + quote("https://media.example.org:8443/image.gif", safe=""),
            "image?url=" + quote("https://127.0.0.1/image.gif", safe=""),
            "image?url=" + quote("https://localhost/image.gif", safe=""),
            "image?url=" + quote("file:///etc/passwd", safe=""),
            "image?url=" + quote("/api/v4/users/me", safe=""),
            "image?url=" + inner + "&url=" + inner,
            "image?url=" + inner + "&x=1",
            "image?url=" + inner + "%0a",
            "image?url=%ff",
            "image?url=",
            "image?URL=" + inner,
            "image/?url=" + inner,
            "image/../users/me?url=" + inner,
            "images?url=" + inner,
            "users/me",
        ):
            self.assertEqual(self.m.gifKey(SITE + "/api/v4/" + path), "", path)
        # A link inside a link never reaches this server's own files.
        for own in ("/api/v4/files/abc", "/api/v4/image?url=" + inner):
            self.c.req.reset_mock()
            self.assertEqual(
                self.m.image(self.m.gifKey(SITE + "/api/v4/image?url=" + quote(SITE + own))), ""
            )
            self.c.req.assert_not_called()
        self.c.settings["remoteGifs"] = False
        self.assertFalse(self.m.gifKey(rewritten))

    def test_authenticated_gif_stays_in_private_memory(self):
        self.c.settings["remoteGifs"] = False
        key = self.m.gifKey(SITE + "/api/v4/files/abc")
        self.assertEqual(key, "files/abc")
        self.m.image(key)
        self.assertEqual(self.c.req.call_args.args[:2], ("GET", "/files/abc"))
        self.c.req.call_args.args[2](GIF, "", 200, {})
        kind, _, token = self.m.image(key).partition(":")
        self.assertEqual(kind, "movie")
        self.assertEqual(self.m.previews.reels[token], image_source(GIF))
        self.c.sessionEnded.emit()
        self.assertFalse(self.m.previews.reels)
