"""Server-provided Open Graph previews, address normalization and display text."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from matty.formatting import beside_card, decorate, link_card

YID = "jNQXAC9IVRw"
YOUTUBE = "https://youtu.be/" + YID
WATCH = "https://www.youtube.com/watch?v=" + YID
SID = "4PTG3Z6ehGkBFwjybzWkR8"
TRACK = "https://open.spotify.com/track/" + SID


def embed(address, **props):
    data = {"title": "Title", "description": "A test", **props}
    return {"type": "opengraph", "url": address, "data": data}


class LinkCards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_video_forms_and_time(self):
        for addr in [
            YOUTUBE,
            WATCH,
            "www.youtube.com/watch?v=" + YID,
            "https://youtube-nocookie.com/embed/" + YID,
            "https://m.youtube.com/live/" + YID,
        ]:
            card = link_card([embed(addr)])
            self.assertEqual((card["url"], card["provider"]), (WATCH, "YouTube"))
        card = link_card([embed(YOUTUBE + "?t=1h2m3s&si=tracking")])
        self.assertEqual(card["url"], WATCH + "&t=3723s")
        self.assertEqual(link_card([embed(YOUTUBE + "?t=9999999")])["url"], WATCH)
        self.assertEqual(link_card([embed("https://youtube.com/shorts/" + YID)])["kind"], "Shorts")
        playlist = "https://music.youtube.com/playlist?list=PLFgquLnL59alCl_2TQvOiD5Vgm1hCaGSI"
        self.assertEqual(link_card([embed(playlist + "&si=private")])["url"], playlist)

    def test_spotify_labels(self):
        card = link_card(
            [
                embed(
                    "https://play.spotify.com/intl-pt-BR/track/" + SID + "?si=secret",
                    title="Listen to Summer - Song by Emma | Spotify",
                    description="Listen to Summer on Spotify. Emma · Sunday · Song · 2022",
                )
            ]
        )
        self.assertEqual(card["url"], TRACK)
        self.assertEqual(
            (card["title"], card["kind"], card["description"]), ("Summer", "Song", "Emma · Sunday")
        )
        for path, kind in [
            ("show", "Podcast"),
            ("episode", "Podcast episode"),
            ("artist", "Artist"),
            ("album", "Album"),
            ("playlist", "Playlist"),
        ]:
            self.assertEqual(
                link_card([embed(TRACK.replace("/track/", "/embed/" + path + "/"))])["kind"], kind
            )

    def test_reject_unsafe_and_malformed_previews(self):
        for addr in [
            "file:///tmp/private",
            "javascript:alert(1)",
            "https://name@youtube.com/watch?v=" + YID,
            "https://example.org\\@youtube.com/watch?v=" + YID,
            "https://example.org:invalid/x",
        ]:
            self.assertFalse(link_card([embed(addr)]))
        for addr in [
            WATCH.replace(".com", ".com.example.org"),
            TRACK + "7",
            TRACK.replace(".com", ".com:8443"),
        ]:
            self.assertFalse(link_card([embed(addr)]).get("provider"))
        self.assertFalse(link_card([embed(WATCH, url="https://consent.example.org/")]))
        self.assertFalse(link_card([embed(WATCH, title="  ")]))
        self.assertFalse(
            link_card(
                [None, {}, {"data": ["Title"]}, {"type": "image", "url": WATCH, "data": {"title": "No"}}]
            )
        )

    def test_artwork_is_only_a_mattermost_media_key(self):
        card = link_card(
            [
                embed(
                    TRACK,
                    images=[
                        {"url": "https://cdn.example.org/anything.png"},
                        {"url": "https://site.test/chat/api/v4/files/abc/preview"},
                        {"url": "/api/v4/files/abc/../../secret"},
                        {"secure_url": "/api/v4/files/abc/thumbnail"},
                    ],
                )
            ]
        )
        self.assertEqual(
            card["artwork"],
            [
                {"site": "https://site.test/chat", "path": "files/abc/preview"},
                {"site": "", "path": "files/abc/thumbnail"},
            ],
        )

    def test_only_plain_matching_edges_are_removed(self):
        card = link_card([embed(WATCH)])
        for address in [YOUTUBE, WATCH, "<" + YOUTUBE + ">", YOUTUBE + "?si=tracking"]:
            self.assertEqual(beside_card(address, card), "")
            self.assertEqual(beside_card(address + " see this", card), "see this")
            self.assertEqual(beside_card("see this " + address, card), "see this")
            self.assertEqual(beside_card("one\n" + address + "\ntwo", card), "one\ntwo")
        for text in [
            "see " + YOUTUBE + " now",
            "[" + YOUTUBE + "](" + YOUTUBE + ")",
            "> " + YOUTUBE,
            "    " + YOUTUBE,
            "- " + YOUTUBE,
            "```\n" + YOUTUBE + "\n```",
            "`one\n" + YOUTUBE + "\ntwo`",
            YOUTUBE + "?",
            WATCH + ".",
            WATCH + "&t=45s",
            "https://youtu.be/aaaaaaaaaaa",
            TRACK,
        ]:
            self.assertEqual(beside_card(text, card), text)

    def test_original_and_markdown_cache_stay_intact(self):
        post = {"id": "p", "message": YOUTUBE, "metadata": {"embeds": [embed(YOUTUBE)]}}
        with_card = decorate(post, {}, set())
        self.assertEqual(with_card["message"], YOUTUBE)
        self.assertEqual(with_card["parts"], [])
        plain = decorate({"id": "p", "message": YOUTUBE}, {}, set(), with_card["body"])
        self.assertIn(YOUTUBE, plain["parts"][0]["html"])
        self.assertFalse(plain["linkCard"])
        self.assertEqual(
            decorate({"id": "x", "message": ":Wave:"}, {}, set(), custom={"Wave": "a1"})["custom"],
            [{"name": "Wave", "id": "a1"}],
        )
