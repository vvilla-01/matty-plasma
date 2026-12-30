"""Simulated signed-in GIF responses. No third-party requests are made."""

import base64
import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch
from urllib.parse import parse_qs, quote, urlsplit

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QNetworkRequest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.formatting import beside_gifs, decorate
from matty.media import STRAIGHT, Media, anonymous_request, giphy_asset, image_source, passed_on
from matty.network import Transport
from matty.pictures import moving
from matty.plugin import BASE, Plugin

URL = "https://media3.giphy.com/media/xyz123/200.gif?cid=abc"
SITE = "https://chat.example.org/site"
PICTURE = BASE + "/picture"
FIXTURES = Path(__file__).parent / "fixtures/plugin"
GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")
# One that moves, and one that doesn't.
WEBP = base64.b64decode(
    "UklGRsQAAABXRUJQVlA4WAoAAAACAAAAAAAAAAAAQU5JTQYAAAAAAAAAAABBTk1GSgAAAAAAAAAAAAAAAAAAAGQAAAJWUDgg"
    "MgAAADABAJ0BKgEAAQABQCYloAADcAD+8ut///mwP/bz/wR6Af//0uD//pcH//S4P/SkAAAAQU5NRkYAAAAAAAAAAAAAAAAA"
    "AABkAAAAVlA4IC4AAAA0AQCdASoBAAEAAAAmJaAAA3AA/vtV4///S4P/+lwf/9Lg/9Lg//rV5Vesq6AA"
)
STILL = base64.b64decode(
    "UklGRjwAAABXRUJQVlA4IDAAAADQAQCdASoBAAEAAUAmJaACdLoB+AADsAD+8ut//NgVzXPv9//S4P0uD9Lg/9KQAAA="
)


class Client(QObject):
    sessionEnded = Signal()
    prefs = Signal()
    feedback = Signal(str)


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

    def test_gif_posted_while_the_image_proxy_is_on(self):
        def shown(address, images=None):
            url = SITE + "/api/v4/image?url=" + quote(address, safe="")
            meta = {"images": images(address, url) if images else None}
            row = decorate({"id": "p", "message": f"![wave]({url})", "metadata": meta}, {}, set())
            return row["inlineGifs"] == [{"url": url, "source": url}]

        gif, still = {"format": "gif", "width": 2, "height": 2}, {"format": "png", "width": 2, "height": 2}
        named = "https://media.example.org/200.gif?cid=1&rid=200.gif"
        unnamed = "https://media.example.org/wave?cid=1"
        for address in (named, unnamed):
            # A new post comes with the metadata under the address as it was typed: Mattermost reads the
            # picture first and changes the addresses in the message after.
            self.assertTrue(shown(address, lambda own, url: {own: gif}), address)
            # Loaded again, the same post has it under the new address.
            self.assertTrue(shown(address, lambda own, url: {url: gif}), address)
        # Mattermost has no metadata of a picture its site was too slow to send.
        self.assertTrue(shown(named))
        self.assertFalse(shown(unnamed))
        self.assertFalse(shown(unnamed, lambda own, url: {own: still}))
        self.assertFalse(shown(unnamed, lambda own, url: {url: still}))
        self.assertFalse(shown(unnamed, lambda own, url: {own + "&other": gif}))
        for query in ("", "url=", "url=%ff", "x=" + quote(unnamed, safe="")):
            url = SITE + "/api/v4/image?" + query
            row = decorate({"id": "p", "message": f"![wave]({url})"}, {}, set())
            self.assertFalse(row["inlineGifs"], query)

    def test_endless_addresses_in_a_link_preview_are_not_read(self):
        link = "https://media.example.org/page"
        start = SITE + "/api/v4/image?url=" + quote("https://media.example.org/200.gif?a=1", safe="")

        def previews(address):
            pictures = [{"secure_url": address}] * 4
            meta = {"embeds": [{"type": "opengraph", "url": link, "data": {"images": pictures}}]}
            return decorate({"id": "p", "message": link, "metadata": meta}, {}, set())["inlineGifs"]

        self.assertEqual(previews(start), [{"url": link, "source": start}])
        with patch("matty.formatting.parse_qs") as read:
            self.assertFalse(previews(start + "&a=1" * 250_000))
            read.assert_not_called()

    def test_address_rewritten_to_the_image_proxy_of_this_server(self):
        address = "https://media.example.org/image.gif?size=2&v=a%20b"
        rewritten = SITE + "/api/v4/image?url=" + quote(address, safe="")
        self.assertFalse(self.m.gifKey(rewritten))
        self.c.imageProxyEnabled = True
        row = decorate({"id": "p", "message": f"Hello ![wave]({rewritten})"}, {}, set())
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

    def keeping(self, *left):
        """A Matty Plugin that keeps copies of the pictures of every site but those left alone."""
        self.c.api.request = Mock(return_value=None)
        self.c.plugin = Plugin(self.c.api)
        self.addCleanup(self.c.plugin.reset)
        self.c.plugin._access = {"access": "letIn", "contract": 4, "pictures": {"except": list(left)}}
        self.c.plugin._gif_search = False
        return self.c.api.request

    def test_the_servers_own_copy_comes_first(self):
        ask = self.keeping("giphy.com")
        address = "https://media.example.org/image.gif?size=2&v=a%20b"
        for proxy, key in ((True, "proxy:" + address), (False, "copy:" + address)):
            self.c.imageProxyEnabled = proxy
            self.assertEqual(self.m.gifKey(address), key)
            self.assertEqual(self.m.image(key), "")
            method, path, answer = ask.call_args.args
            self.assertEqual((method, urlsplit(path).path), ("GET", PICTURE))
            self.assertEqual(parse_qs(urlsplit(path).query), {"url": [address]})
            # Never the header of a request that the app itself decided to make.
            self.assertEqual(ask.call_args.kwargs, {"raw": True, "media": True})
            answer(GIF, "", 200, {"x-matty-picture": "copy"})
            self.assertEqual(self.m.cache[key], image_source(GIF))
            self.m.clear()
        self.c.req.assert_not_called()
        # The server can have the GIF as a WebP that moves, whatever its address ends in.
        for proxy, key in ((True, "proxy:" + address), (False, "copy:" + address)):
            self.c.imageProxyEnabled = proxy
            self.assertEqual(self.m.image(key), "")
            ask.call_args.args[2](WEBP, "", 200, {"x-matty-picture": "copy"})
            self.assertEqual(self.m.cache[key], image_source(WEBP))
            self.assertTrue(moving(self.m.cache[key]))
            self.m.clear()
        self.c.req.assert_not_called()
        # A copy counts only as the moving picture it should be.
        failed = Mock()
        self.m.imageFailed.connect(failed)
        self.m.image("copy:" + address)
        ask.call_args.args[2](b"<svg/>", "", 200, {"x-matty-picture": "copy"})
        failed.assert_called_once()
        self.assertFalse(self.m.cache or self.m.pending)

    def test_without_a_copy_the_gif_loads_as_before(self):
        ask = self.keeping()
        self.c.imageProxyEnabled = True
        address = "https://media.example.org/image.gif"
        for answer in (
            (None, "Not found", 404, {}),
            (None, "Busy", 503, {}),
            (b"<html>", "", 200, {}),
            (b"RIFF....WEBP", "", 200, {"x-matty-picture": "copy"}),
            (STILL, "", 200, {"x-matty-picture": "copy"}),
            (b"", "", 304, {"x-matty-picture": "copy"}),
        ):
            self.c.req.reset_mock()
            self.m.image(self.m.gifKey(address))
            self.c.req.assert_not_called()
            ask.call_args.args[2](*answer)
            method, path, got = self.c.req.call_args.args
            self.assertEqual((method, path), ("GET", "/image?url=" + quote(address, safe="")))
            got(GIF, "", 200, {})
            self.assertIn("proxy:" + address, self.m.cache)
            self.m.clear()
        # GIPHY's own servers, without a sign-in, when there is no proxy.
        self.c.imageProxyEnabled = False
        self.m.http = Mock()
        self.m.http.get.return_value.header.return_value = 0
        self.m.image(self.m.gifKey(URL))
        self.m.http.get.assert_not_called()
        ask.call_args.args[2](None, "Not found", 404, {})
        self.assertEqual(self.m.http.get.call_args.args[0].url().toString(), URL)
        self.assertFalse(self.m.http.get.call_args.args[0].hasRawHeader("Authorization"))
        self.m.clear()
        # With only the copy to show, a missing one is a missing GIF.
        self.c.req.reset_mock()
        self.m.http.get.reset_mock()
        self.m.image(self.m.gifKey(address))
        ask.call_args.args[2](None, "Not found", 404, {})
        self.assertFalse(self.m.pending or self.c.req.called or self.m.http.get.called)

    def test_no_answer_is_no_reason_to_ask_the_site(self):
        ask = self.keeping()
        self.m.http = Mock()
        failed = Mock()
        self.m.imageFailed.connect(failed)
        copy = {"x-matty-picture": "copy"}
        for proxy in (True, False):
            self.c.imageProxyEnabled = proxy
            for answer in (
                (None, "Operation canceled", 0, {}),
                (None, "Response exceeds the size limit.", 200, copy),
                (None, "Operation canceled", 200, copy),
            ):
                failed.reset_mock()
                self.m.image(self.m.gifKey(URL))
                ask.call_args.args[2](*answer)
                failed.assert_called_once()
                self.assertFalse(self.m.pending or self.c.req.called or self.m.http.get.called)

    def test_a_search_is_nothing_anybody_posted(self):
        thumb = "https://media3.giphy.com/media/xyz123/100.gif?cid=abc"
        # Through Mattermost's image proxy while it is on and nothing is kept, and otherwise from GIPHY.
        self.c.imageProxyEnabled = True
        key = self.m.searchKey(thumb)
        self.assertEqual(key, "search:" + thumb)
        ask = self.keeping("giphy.com")
        self.m.image(key)
        self.assertEqual(self.c.req.call_args.args[:2], ("GET", "/image?url=" + quote(thumb, safe="")))
        self.c.req.call_args.args[2](GIF, "", 200, {})
        self.assertIn(key, self.m.cache)
        self.m.clear()
        self.c.req.reset_mock()
        self.m.http = Mock()
        self.m.http.get.return_value.header.return_value = 0
        for proxy, sites in ((False, ("giphy.com",)), (False, ()), (True, ())):
            # A web server set up for the copies would have Matty Plugin answer for the image proxy,
            # and keep what nobody posted.
            ask = self.keeping(*sites)
            self.c.imageProxyEnabled = proxy
            self.m.http.get.reset_mock()
            self.m.image(key)
            self.assertEqual(self.m.http.get.call_args.args[0].url().toString(), thumb)
            self.assertIn(key, self.m.pending)
            self.m.clear()
            ask.assert_not_called()
            self.c.req.assert_not_called()
        # Nothing but GIPHY's, and nothing at all once remote GIFs are off.
        self.m.http.get.reset_mock()
        for address in (
            "",
            "https://media.example.org/a.gif",
            SITE + "/api/v4/files/abc",
            "https://media.tenor.com/abcd/a.gif",
        ):
            self.assertEqual(self.m.searchKey(address), "")
            self.assertEqual(self.m.image("search:" + address), "")
        self.c.settings["remoteGifs"] = False
        self.c.prefs.emit()
        self.assertFalse(self.m.searchKey(thumb) or self.m.image(key) or self.m.pending)
        self.m.http.get.assert_not_called()

    def searching(self):
        """A Matty Plugin that asks GIPHY itself, as well as keeping copies."""
        ask = self.keeping()
        self.told({"access": "letIn", "contract": 4, "pictures": {"except": []}, "gifSearch": True})
        ask.reset_mock()
        self.c.canGif, self.c._giphy = True, "the-key"
        self.m.http = Mock()
        self.m.http.get.return_value.header.return_value = 0
        self.m.http.get.return_value.bytesAvailable.return_value = 0
        self.found, self.failed = Mock(), Mock()
        self.m.gifs.connect(self.found)
        self.m.gifsFailed.connect(self.failed)
        return ask

    def told(self, data, error="", status=200):
        """What the plugin answers when it is asked what it does."""
        self.c.plugin.refresh()
        asked = [c.args for c in self.c.api.request.call_args_list if c.args[1] == BASE + "/access"]
        asked[-1][2](data, error, status, {})

    def answered(self, code, body=b""):
        """GIPHY itself answers this computer."""
        reply = self.m.http.get.return_value
        reply.error.return_value.value = 0
        reply.property.return_value = None
        reply.attribute.return_value = code
        reply.readAll.return_value = body
        reply.finished.connect.call_args_list[-1].args[0]()

    def test_the_server_searches_in_this_computers_place(self):
        ask = self.searching()
        self.c.imageProxyEnabled = True
        self.m.searchGif("tired cat")
        method, path, answer = ask.call_args.args
        self.assertEqual((method, urlsplit(path).path), ("GET", BASE + "/gifs/search"))
        self.assertEqual(
            parse_qs(urlsplit(path).query),
            {"api_key": ["the-key"], "q": ["tired cat"], "rating": ["g"], "limit": ["18"]},
        )
        answer((FIXTURES / "gifs-search.json").read_bytes(), "", 200, {})
        posted = "https://media2.giphy.com/media/v1.Y2lkPTc5/JIX9t2j0ZTN9S/200.gif?rid=200.gif"
        thumb = "https://media2.giphy.com/media/v1.Y2lkPTc5/JIX9t2j0ZTN9S/100.gif?rid=100.gif"
        self.found.assert_called_once_with([{"url": posted, "thumb": thumb}])
        # The previews come the same way, and are no copies.
        key = self.m.searchKey(thumb)
        self.assertEqual(self.m.image(key), "")
        method, path, answer = ask.call_args.args
        self.assertEqual((method, urlsplit(path).path), ("GET", BASE + "/gifs/picture"))
        self.assertEqual(parse_qs(urlsplit(path).query), {"url": [thumb]})
        self.assertEqual(ask.call_args.kwargs, {"raw": True, "media": True})
        answer(GIF, "", 200, {"cache-control": "private, max-age=3600"})
        self.assertEqual(self.m.cache[key], image_source(GIF))
        self.m.searchGif("")
        self.assertEqual(urlsplit(ask.call_args.args[1]).path, BASE + "/gifs/trending")
        self.m.http.get.assert_not_called()
        self.c.req.assert_not_called()

    def test_a_refused_search_is_not_taken_to_giphy(self):
        ask = self.searching()
        busy = "Too many GIFs are being loaded right now. Try again in a moment."
        for answer, said in (
            (({"error": busy}, busy, 503, {}), busy),
            (({}, "This server can't reach GIPHY.", 502, {}), "This server can't reach GIPHY."),
            ((None, "Connection timed out.", 0, {}), "Connection timed out."),
            ((None, "", 204, {}), "GIFs aren't loading. Try again."),
        ):
            self.failed.reset_mock()
            self.m.searchGif("cat")
            ask.call_args.args[2](*answer)
            self.failed.assert_called_once_with(said)
        # Nor is a preview, whatever is said of it.
        key = self.m.searchKey("https://media3.giphy.com/media/xyz123/100.gif")
        for status in (0, 307, 404, 503):
            self.m.image(key)
            ask.call_args.args[2](None, "No", status, {})
            self.assertFalse(self.m.pending or self.m.cache)
        self.m.http.get.assert_not_called()
        self.c.req.assert_not_called()
        # An answer that nobody waits for any more says nothing.
        self.failed.reset_mock()
        self.m.searchGif("cat")
        late = ask.call_args.args[2]
        self.c.settings["remoteGifs"] = False
        self.c.prefs.emit()
        late({}, "Busy", 503, {})
        late((FIXTURES / "gifs-search.json").read_bytes(), "", 200, {})
        self.failed.assert_not_called()
        self.assertNotIn(call([{"url": URL}]), self.found.call_args_list)

    def test_a_server_that_no_longer_searches(self):
        for status, code in ((307, ""), (404, ""), (501, ""), (403, "locked"), (403, "watch_only")):
            ask = self.searching()
            self.m.searchGif("tired cat")
            ask.call_args.args[2]({"code": code}, "HTTP " + str(status), status, {})
            asked = self.m.http.get.call_args.args[0]
            self.assertEqual(asked.url().host(), "api.giphy.com")
            self.assertFalse(asked.hasRawHeader("Authorization"))
            self.failed.assert_not_called()
            # What it finds comes from there too, until the server says otherwise.
            ask.reset_mock()
            self.m.image(self.m.searchKey("https://media3.giphy.com/media/xyz123/100.gif"))
            ask.assert_not_called()
            self.assertEqual(self.m.http.get.call_args.args[0].url().host(), "media3.giphy.com")
            # It says so once it runs again.
            self.told({"access": "letIn", "contract": 4, "gifSearch": True})
            self.m.http.get.reset_mock()
            self.m.searchGif("tired cat")
            self.assertEqual(urlsplit(ask.call_args.args[1]).path, BASE + "/gifs/search")
            self.m.http.get.assert_not_called()
            self.m.clear()

    def test_a_server_that_has_not_said_yet_is_asked(self):
        self.searching()
        plugin = self.c.plugin
        for tell in (
            lambda: None,
            lambda: self.told({}, "Busy", 503),
            lambda: self.told(None, "Timed out", 0),
        ):
            plugin.reset()
            tell()
            self.c.api.request.reset_mock()
            self.m.http.get.reset_mock()
            self.m.searchGif("cat")
            self.assertEqual(urlsplit(self.c.api.request.call_args.args[1]).path, BASE + "/gifs/search")
            self.m.http.get.assert_not_called()
        # Having heard that there is no plugin, or no such thing in it, nobody needs to ask it.
        for answer in (
            ({}, "Not found", 404),
            ({}, "Disabled", 501),
            ({"access": "letIn", "contract": 4},),
        ):
            plugin.reset()
            self.told(*answer)
            self.c.api.request.reset_mock()
            self.m.searchGif("cat")
            self.c.api.request.assert_not_called()
            self.assertEqual(self.m.http.get.call_args.args[0].url().host(), "api.giphy.com")
        # Another sign-in has heard nothing yet.
        plugin.reset()
        self.assertTrue(plugin.searches_gifs)

    def test_a_gif_without_a_preview_is_left_out(self):
        ask = self.searching()
        whole = json.loads((FIXTURES / "gifs-search.json").read_text())
        bare = json.loads(json.dumps(whole["data"][0]))
        del bare["images"]["fixed_height_small"]
        self.m.searchGif("cat")
        ask.call_args.args[2](json.dumps({"data": [bare, None, *whole["data"]]}).encode(), "", 200, {})
        self.assertEqual(len(self.found.call_args.args[0]), 1)
        self.failed.assert_not_called()

    def test_giphys_own_failure_is_said(self):
        self.searching()
        self.told({"access": "letIn", "contract": 4})
        said = Mock()
        self.c.feedback.connect(said)
        for code, body in ((429, b"{}"), (200, b"<html>"), (200, b'{"data": {}}')):
            self.failed.reset_mock()
            self.m.searchGif("cat")
            self.answered(code, body)
            self.failed.assert_called_once_with("Giphy search failed.")
            said.assert_called_with("Giphy search failed.")
        self.found.assert_not_called()

    def test_only_giphys_addresses_are_taken_from_the_server(self):
        gif = "https://media0.giphy.com/a.gif"
        route = "/site" + BASE + "/gifs/picture?url="
        self.assertEqual(passed_on(route + quote(gif, safe="")), gif)
        for address in (
            None,
            7,
            "",
            gif,
            "https://example.org" + route + quote(gif, safe=""),
            "/site/api/v4/image?url=" + quote(gif, safe=""),
            route + quote(gif, safe="") + "&url=" + quote(gif, safe=""),
            route,
            route.replace("url=", "u=") + quote(gif, safe=""),
            route + "%ff",
        ):
            self.assertEqual(passed_on(address), "", address)
        ask = self.searching()
        self.m.searchGif("cat")
        answer = (FIXTURES / "gifs-search.json").read_text()
        for real, other in (
            ("media2.giphy.com%2Fmedia%2Fv1.Y2lkPTc5%2FJIX9t2j0ZTN9S%2F100.gif", "example.org%2F100.gif"),
            ("https://media2.giphy.com/media", "https://example.org/media"),
        ):
            self.assertIn(real, answer)
            self.found.reset_mock()
            ask.call_args.args[2](answer.replace(real, other).encode(), "", 200, {})
            self.found.assert_called_once_with([])

    def test_who_asks_giphy(self):
        self.searching()
        plugin = self.c.plugin
        self.assertTrue(plugin.searches_gifs)
        for word in (None, False, "yes", 1):
            self.told({"access": "letIn", "contract": 4, "gifSearch": word})
            self.assertFalse(plugin.searches_gifs)
        self.told({"access": "letIn", "contract": 4, "gifSearch": True})
        # A server that refuses this copy of Matty says so to a search as well.
        plugin._refusal = "app_unverified"
        self.assertTrue(plugin.searches_gifs)
        self.c.api.token = ""
        self.assertFalse(plugin.searches_gifs)

    def test_only_a_public_key_is_loaded_from_its_site(self):
        self.m.http = Mock()
        got = Mock()
        for key in ("copy:" + URL, "files/abc:" + URL, "search:https://media.example.org/a.gif"):
            self.assertIsNone(self.m._remote_gif(key, got))
        QTest.qWait(1)
        self.assertEqual(got.call_args_list, [call(None, "GIF unavailable.")] * 3)
        self.m.http.get.assert_not_called()

    def loaded(self, key, code=200, body=GIF):
        """The site of an address answers this computer, which asks it for a picture."""
        reply = self.m.http.get.return_value = Mock()
        reply.header.return_value = reply.bytesAvailable.return_value = 0
        reply.error.return_value.value = 0
        reply.property.return_value = None
        reply.attribute.return_value = code
        reply.readAll.return_value = body
        self.m.image(key)
        return [c.args[0] for c in reply.finished.connect.call_args_list]

    def test_which_way_a_gif_came(self):
        ask = self.searching()
        self.c.plugin._gif_search = False
        self.assertEqual(self.m.way(""), "")
        with patch.object(self.c.plugin, "keeps_copy", return_value=False):
            for key in (self.m.gifKey(URL), self.m.searchKey(URL)):
                for finished in self.loaded(key):
                    finished()
                self.assertIn(key, self.m.cache)
                self.assertEqual(self.m.way(key), "site")
        # The same one again, and this time the server has a copy.
        key = self.m.gifKey(URL)
        self.m._drop(key)
        self.m.image(key)
        ask.call_args.args[2](GIF, "", 200, {"x-matty-picture": "copy"})
        self.assertIn(key, self.m.cache)
        self.assertEqual(self.m.way(key), "server")
        # Through the image proxy, and found by the server itself.
        self.c.imageProxyEnabled = self.c.plugin._gif_search = True
        for address, asked in (("https://media.example.org/image.gif", self.c.req), (URL, ask)):
            key = self.m.searchKey(address) if asked is ask else self.m.gifKey(address)
            self.m._drop(key)
            self.m.image(key)
            if asked is not ask:
                ask.call_args.args[2](None, "Not found", 404, {})
            asked.call_args.args[2](GIF, "", 200, {})
            self.assertIn(key, self.m.cache)
            self.assertEqual(self.m.way(key), "server")

    def test_what_handed_out_nothing_is_not_remembered(self):
        self.searching()
        with patch.object(self.c.plugin, "keeps_copy", return_value=False):
            key = self.m.gifKey(URL)
            for finished in self.loaded(key, 404, b""):
                finished()
            self.assertFalse(self.m.straight)
            # Nothing of it stays for the next account either.
            late = self.loaded(key)
            self.c.sessionEnded.emit()
            for finished in late:
                finished()
            self.assertFalse(self.m.straight or self.m.cache)
        for number in range(STRAIGHT):
            self.m._came_straight(f"public:{number}")
        # This one is still on the screen.
        self.assertEqual(self.m.way("public:0"), "site")
        self.m._came_straight("public:one more")
        self.assertEqual(len(self.m.straight), STRAIGHT)
        self.assertIn("public:0", self.m.straight)
        self.assertNotIn("public:1", self.m.straight)

    def test_nobody_else_is_asked_after_opting_out_or_leaving(self):
        ask = self.keeping()
        self.c.imageProxyEnabled = True
        key = self.m.gifKey("https://media.example.org/image.gif")
        for leave in ("optOut", "session"):
            self.m.image(key)
            answer = ask.call_args.args[2]
            if leave == "optOut":
                self.c.settings["remoteGifs"] = False
                self.c.prefs.emit()
                self.assertFalse(self.m.image(key))
                self.c.settings["remoteGifs"] = True
            else:
                self.c.sessionEnded.emit()
            answer(None, "Canceled", 0, {})
            self.assertFalse(self.m.pending or self.m.cache)
        # The proxy was switched off meanwhile: that address is no longer asked for through it.
        self.m.image(key)
        self.c.imageProxyEnabled = False
        ask.call_args.args[2](None, "Not found", 404, {})
        self.assertFalse(self.m.pending)
        self.c.req.assert_not_called()

    def test_which_sites_have_copies(self):
        self.keeping("giphy.com", "example.net", "", 7)
        plugin = self.c.plugin
        self.assertTrue(plugin.keepsPictures)
        for address, kept in {
            "https://notgiphy.com/a.gif": True,
            "https://giphy.com.example.org/a.gif": True,
            "https://media1.giphy.com/a.gif": False,
            "https://GIPHY.com/a.gif": False,
            "https://media.giphy.com./a.gif": False,
            "https://a.b.example.net/a.gif": False,
            "https://[::1/a.gif": False,
            "/a.gif": False,
        }.items():
            self.assertEqual(plugin.keeps_copy(address), kept, address)
        # GIPHY is left alone, so its GIFs come from there as they always did.
        self.assertEqual(self.m.gifKey(URL), "public:" + URL)
        # What is not a plain https picture is not asked for here either.
        for address in (
            "http://media.example.org/a.gif",
            "https://127.0.0.1/a.gif",
            "https://media.example.org:8443/a.gif",
        ):
            self.assertFalse(self.m.gifKey(address))
        self.c.settings["remoteGifs"] = False
        self.assertFalse(self.m.gifKey("https://media.example.org/image.gif"))
        self.c.settings["remoteGifs"] = True
        for word in (None, True, [], "yes"):
            plugin._access["pictures"] = word
            self.assertFalse(plugin.keepsPictures)
            self.assertFalse(self.m.gifKey("https://media.example.org/image.gif"))
        plugin._access["pictures"] = {"except": None}
        self.assertTrue(plugin.keeps_copy("https://media.example.org/image.gif"))
        # As long as it is once it is written into another address.
        self.assertTrue(plugin.keeps_copy("https://media.example.org/" + "a" * 4000 + ".gif"))
        self.assertFalse(plugin.keeps_copy("https://media.example.org/" + "/" * 3900 + ".gif"))
        self.assertFalse(plugin.keeps_copy("https://media.example.org/" + "\u5b57" * 1000 + ".gif"))
        # A server that refuses this copy of Matty is not asked.
        plugin._refusal = "app_unverified"
        self.assertFalse(plugin.keeps_copy("https://media.example.org/image.gif"))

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
