"""Server-provided Open Graph previews, address normalization and display text."""

import os
import unittest
from urllib.parse import quote

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from matty.formatting import beside_card, decorate, link_card

YID = "jNQXAC9IVRw"
YOUTUBE = "https://youtu.be/" + YID
WATCH = "https://www.youtube.com/watch?v=" + YID
SID = "4PTG3Z6ehGkBFwjybzWkR8"
TRACK = "https://open.spotify.com/track/" + SID
EMBED = TRACK.replace("/track/", "/embed/track/")
STILL = f"https://i.ytimg.com/vi/{YID}/hqdefault.jpg"
FRAME = (
    '<iframe data-testid="embed-iframe" style="border-radius:12px" '
    f'src="{EMBED}?utm_source=generator&amp;theme=0&amp;t=42" '
    'width="420" height="152" frameBorder="0" allowfullscreen="" '
    'allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture" '
    'loading="lazy"></iframe>'
)


def embed(address, **props):
    data = {"title": "Title", "description": "A test", **props}
    return {"type": "opengraph", "url": address, "data": data}


def render(message, *embeds, enabled=True):
    post = {"id": "p", "message": message, "metadata": {"embeds": list(embeds)}}
    return decorate(post, {}, set(), link_previews=enabled)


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
        # Two names under "embed" are as long as a video's.
        player = playlist.replace("music.", "").replace("/playlist?", "/embed/videoseries?")
        card = link_card([embed(player)])
        self.assertEqual((card["url"], card["kind"]), (playlist.replace("music.", "www."), "Playlist"))
        self.assertFalse(
            link_card([embed("https://www.youtube.com/embed/live_stream?channel=UC1")]).get("provider")
        )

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
        self.assertTrue(link_card([embed(WATCH, title="  ")])["fallback"])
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
        plain = decorate({"id": "p", "message": YOUTUBE}, {}, set(), with_card["body"], link_previews=False)
        self.assertIn(YOUTUBE, plain["parts"][0]["html"])
        self.assertFalse(plain["linkCard"])
        self.assertEqual(
            decorate({"id": "x", "message": ":Wave:"}, {}, set(), custom={"Wave": "a1"})["custom"],
            [{"name": "Wave", "id": "a1"}],
        )

    def test_bare_media_without_server_title_has_native_card_and_one_safe_action(self):
        for raw, url, title in (
            (YOUTUBE + "?si=secret&t=90", WATCH + "&t=90s", "YouTube video"),
            ("<" + TRACK + "?si=tracking>", TRACK, "Spotify track"),
            (EMBED, TRACK, "Spotify track"),
        ):
            post = render(raw)
            card = post["linkCard"]
            self.assertEqual((card["title"], card["description"]), (title, ""))
            self.assertTrue(card["fallback"])
            self.assertEqual(card.get("coverUrl"), STILL if card["provider"] == "YouTube" else None)
            self.assertEqual((post["message"], post["parts"], post["links"]), (raw, [], [url]))
        for msg in ("see " + YOUTUBE, TRACK + " #music", TRACK + " " + YOUTUBE, f"[listen]({TRACK})"):
            self.assertFalse(render(msg)["linkCard"])
        self.assertIn("matty:#music", render(TRACK + " #music")["links"])
        self.assertEqual(render(YOUTUBE, embed(TRACK))["links"], [WATCH])

    def test_standalone_embed_is_inert_and_uses_original_spotify_attributes(self):
        for metadata in ([], [embed(TRACK, url=TRACK)]):
            post = render(FRAME, *metadata)
            self.assertEqual((post["message"], post["parts"], post["links"]), (FRAME, [], [TRACK]))
            self.assertNotIn("<iframe", post["body"])
            card = post["linkCard"]
            self.assertEqual((card["compact"], card["dark"], card["embedWidth"]), (True, True, 420))
            self.assertEqual(card["startSeconds"], 42)
            self.assertEqual(card["fallback"], not metadata)
        full = FRAME.replace('height="152"', "height='352'").replace('width="420"', 'width="100%"')
        card = render(full.replace("theme=0", "theme=1"))["linkCard"]
        self.assertEqual((card["compact"], card["dark"], card["embedWidth"]), (False, False, 0))
        card = render(FRAME.replace("152", "80").replace("420", "624px"))["linkCard"]
        self.assertEqual((card["compact"], card["embedWidth"]), (True, 624))
        self.assertFalse(render(FRAME, embed(TRACK), enabled=False)["linkCard"])
        self.assertFalse(render(EMBED, enabled=False)["linkCard"])

    def test_embed_link_and_metadata_preferences_preserve_time_only_as_data(self):
        raw = EMBED + "?theme=0&width=390px&height=152&t=37"
        for card in (
            render(raw, embed(TRACK))["linkCard"],
            render("Listen to this\n" + raw, embed(TRACK))["linkCard"],
            link_card([embed(raw, url=TRACK)]),
            link_card([embed(TRACK, url=raw)]),
        ):
            self.assertEqual((card["compact"], card["dark"], card["embedWidth"]), (True, True, 390))
            self.assertEqual((card["url"], card["startSeconds"]), (TRACK, 37))
        episode = TRACK.replace("track", "episode")
        for stamp, expected in (
            ("1", 1),
            ("86400", 86400),
            ("0", 0),
            ("86401", 0),
            ("-1", 0),
            ("2&t=3", 0),
        ):
            post = render(episode + "?t=" + stamp)
            self.assertEqual(post["linkCard"]["startSeconds"], expected)
            self.assertEqual(post["links"], [episode])

    def test_only_exact_standalone_spotify_iframes_are_replaced(self):
        for raw in (
            "    " + FRAME,
            "`" + FRAME + "`",
            "```html\n" + FRAME + "\n```",
            FRAME + "<script>alert(1)</script>",
            FRAME + FRAME,
            "example " + FRAME,
            FRAME.replace("iframe ", 'iframe onload="bad()" '),
            FRAME.replace("border-radius:12px", "background-image:url(https://example.org)"),
            FRAME.replace("iframe ", 'iframe srcdoc="bad" '),
            FRAME.replace("iframe ", f'iframe src="{TRACK}" '),
            FRAME.replace(EMBED, TRACK),
            FRAME.replace(EMBED, WATCH),
            FRAME.replace("https://", "http://"),
            FRAME.replace("open.spotify.com", "open.spotify.com.example.org"),
            FRAME.replace("open.spotify.com", "name@open.spotify.com"),
            FRAME.replace("open.spotify.com", "open.spotify.com:8443"),
            FRAME.replace("/embed/", "/embed//"),
            FRAME.replace(SID, SID[:-1]),
            FRAME.replace("loading=", "x" * 8192 + "loading="),
        ):
            self.assertFalse(render(raw, embed(TRACK))["linkCard"], raw[:60])
        for raw in (TRACK, YOUTUBE):
            self.assertFalse(render(f"`{raw}`", embed(raw))["linkCard"])
            self.assertFalse(render(f"```\n{raw}\n```", embed(raw))["linkCard"])

    def test_cover_candidates_are_only_exact_provider_paths_from_server_metadata(self):
        spotify = "https://i.scdn.co/image/" + "a1" * 20
        youtube = f"https://i.ytimg.com/vi/{YID}/hqdefault.jpg"
        for link, image in ((TRACK, spotify), (YOUTUBE, youtube)):
            for key in ("url", "secure_url"):
                card = render(link, embed(link, images=[{key: image}]))["linkCard"]
                self.assertEqual(card["coverUrl"], image)
        for link, invalid in (
            (TRACK, spotify + "?redirect=yes"),
            (TRACK, spotify + "#x"),
            (TRACK, spotify[:-1]),
            (TRACK, spotify.replace("https://", "http://")),
            (TRACK, youtube),
            (TRACK, "https://chat.example/api/v4/image?url=" + quote(spotify + "?redirect=yes", safe="")),
            (YOUTUBE, spotify),
            (YOUTUBE, youtube + "?param=1"),
            (YOUTUBE, youtube.replace(YID, "aaaaaaaaaaa")),
            (YOUTUBE, youtube.replace("hqdefault", "other")),
            (YOUTUBE, youtube.replace(".com/", ".com.example/")),
            (YOUTUBE, youtube + "\n"),
            (YOUTUBE, "https://chat.example/api/v4/image?url="),
        ):
            card = render(link, embed(link, images=[{"url": invalid}]))["linkCard"]
            # A video's own picture needs nothing but its checked id.
            self.assertEqual(card.get("coverUrl"), youtube if link == YOUTUBE else None, invalid)

    def test_cover_survives_the_servers_image_proxy(self):
        # Mattermost puts its own address in front of every picture then.
        spotify = "https://i.scdn.co/image/" + "a1" * 20
        large = STILL.replace("hqdefault", "maxresdefault")
        for link, image in ((TRACK, spotify), (YOUTUBE, large)):
            for site in ("https://chat.example", "https://chat.example/mattermost"):
                proxied = {"url": "", "secure_url": f"{site}/api/v4/image?url={quote(image, safe='')}"}
                card = render(link, embed(link, images=[proxied]))["linkCard"]
                self.assertEqual(card["coverUrl"], image)

    def test_video_keeps_its_picture_when_the_server_has_no_preview(self):
        shorts = "https://www.youtube.com/shorts/" + YID
        bare = {"type": "link", "url": shorts}
        card = render("Look at " + shorts, bare)["linkCard"]
        self.assertEqual((card["title"], card["url"], card["coverUrl"]), ("YouTube shorts", shorts, STILL))
        self.assertEqual(render(shorts, bare)["linkCard"]["coverUrl"], STILL)
        untitled = embed(shorts, title="")
        self.assertEqual(render("Look at " + shorts, untitled)["linkCard"]["coverUrl"], STILL)
        for other in (TRACK, "https://example.org/a"):
            self.assertFalse(render("Look at " + other, {"type": "link", "url": other})["linkCard"])
        # A list has no picture of its own. The server names one of its videos.
        playlist = "https://www.youtube.com/playlist?list=PLFgquLnL59alCl_2TQvOiD5Vgm1hCaGSI"
        self.assertNotIn("coverUrl", render(playlist, embed(playlist))["linkCard"])
        for first in (
            STILL + "?sqp=-oay&rs=AOn4",
            STILL.replace("/vi/", "/vi_webp/").replace("jpg", "webp"),
        ):
            card = render(playlist, embed(playlist, images=[{"url": first}]))["linkCard"]
            self.assertEqual(card["coverUrl"], STILL)

    def test_card_remembers_the_address_that_was_sent(self):
        sent = YOUTUBE + "?si=AbC&t=90"
        self.assertEqual(render(sent)["linkCard"]["link"], sent)
        self.assertEqual(render("See " + sent, embed(sent))["linkCard"]["link"], sent)
        page = "https://example.org/a?b=1&c=2#d"
        self.assertEqual(render("See " + page, embed(page))["linkCard"]["link"], page)
        self.assertEqual(render(FRAME)["linkCard"]["link"], TRACK)
