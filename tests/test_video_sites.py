"""Which links OpenTubeX and FreeTube get, and in which form."""

import unittest

from PySide6.QtCore import QUrl

from data import vacuumtube as broker
from matty import freetube, opentubex, vacuumtube

VIDEO = "abc123_X-Yz"
WATCH = "https://www.youtube.com/watch?v=" + VIDEO
UUID = "9db9f3f1-9b54-44ed-9e91-461d262d2205"
SHORT = "kkGMgK9ZtnKfYAgnEtQxbv"

# The link, where it goes, and whether opening it starts something to watch or hear.
# Matty for Android has the same list in VideoSitesTest.kt.
LINKS = (
    ("https://twitch.tv/monstercat?tt_medium=x", "https://www.twitch.tv/monstercat", True),
    ("https://m.twitch.tv/monstercat/clips", "https://www.twitch.tv/monstercat/clips", True),
    (
        "https://www.twitch.tv/videos/1234567890?t=1h2m3s",
        "https://www.twitch.tv/videos/1234567890?t=1h2m3s",
        True,
    ),
    ("https://www.twitch.tv/a_b/clip/Some-Clip_1?x=y", "https://www.twitch.tv/a_b/clip/Some-Clip_1", True),
    ("https://clips.twitch.tv/SomeClip-abc", "https://clips.twitch.tv/SomeClip-abc", True),
    (
        "http://www.rumble.com/v6abc1-a-title.html?e9s=src_v1",
        "https://rumble.com/v6abc1-a-title.html",
        True,
    ),
    (
        "https://rumble.com/v6abc1-a-title.html?start=90&mref=1",
        "https://rumble.com/v6abc1-a-title.html?start=90",
        True,
    ),
    ("https://rumble.com/c/Some.Channel/", "https://rumble.com/c/Some.Channel", True),
    ("https://rumble.com/user/someone/videos", "https://rumble.com/user/someone/videos", True),
    ("https://kick.com/some-one", "https://kick.com/some-one", True),
    ("https://kick.com/some-one?clip=clip_01ABC&x=1", "https://kick.com/some-one?clip=clip_01ABC", True),
    ("https://www.kick.com/one/videos/" + UUID, "https://kick.com/one/videos/" + UUID, True),
    ("https://odysee.com/@name:a/a-video:4?r=me&t=12", "https://odysee.com/@name:a/a-video:4?t=12", True),
    ("https://odysee.com/@name", "https://odysee.com/@name", True),
    (
        "https://dailymotion.com/video/x8abcde?start=30",
        "https://www.dailymotion.com/video/x8abcde?start=30",
        True,
    ),
    ("https://www.dailymotion.com/somebody", "https://www.dailymotion.com/somebody", True),
    ("https://dai.ly/x8abcde?start=90", "https://www.dailymotion.com/video/x8abcde?start=90", True),
    ("https://m.soundcloud.com/a-b/c-d?si=1#t=1:23", "https://soundcloud.com/a-b/c-d#t=1:23", True),
    ("https://soundcloud.com/a/c#t=1%3A23", "https://soundcloud.com/a/c#t=1:23", True),
    ("https://soundcloud.com/a", "https://soundcloud.com/a", True),
    ("https://soundcloud.com/a/sets/b/s-Abc12?si=1", "https://soundcloud.com/a/sets/b/s-Abc12", False),
    ("https://on.soundcloud.com/AbCdEf1", "https://on.soundcloud.com/AbCdEf1", False),
    ("https://b23.tv/AbCdEf1?share_source=x", "https://b23.tv/AbCdEf1", False),
    (
        "https://odysee.com/@Some'Body:b0/A-(LONG)-TITLE!,-1*2+3:b",
        "https://odysee.com/@Some%27Body:b0/A-%28LONG%29-TITLE%21%2C-1%2A2%2B3:b",
        True,
    ),
    (
        "https://www.bilibili.com/video/BV1xx411c7mD/?p=2&spm=1",
        "https://www.bilibili.com/video/BV1xx411c7mD?p=2",
        True,
    ),
    ("https://space.bilibili.com/12345", "https://space.bilibili.com/12345", True),
    (
        "https://space.bilibili.com/12345/upload/video?tid=0",
        "https://space.bilibili.com/12345/upload/video",
        True,
    ),
    ("https://live.bilibili.com/6", "https://live.bilibili.com/6", True),
    ("https://media.ccc.de/v/37c3-1-opening#t=60", "https://media.ccc.de/v/37c3-1-opening#t=60", True),
    ("https://media.ccc.de/c/37c3", "https://media.ccc.de/c/37c3", True),
    ("https://sp.nicovideo.jp/watch/sm9?from=1", "https://www.nicovideo.jp/watch/sm9", True),
    ("https://nico.ms/sm9", "https://nico.ms/sm9", True),
    ("https://vimeo.com/76979871", "https://vimeo.com/76979871", True),
    ("https://vimeo.com/76979871/0a1b2c3d4e?share=copy", "https://vimeo.com/76979871/0a1b2c3d4e", True),
    (
        "https://www.tiktok.com/@some.one/video/7123456789012345678?_r=1",
        "https://www.tiktok.com/@some.one/video/7123456789012345678",
        True,
    ),
    ("https://vm.tiktok.com/ZMabc123/", "https://vm.tiktok.com/ZMabc123", True),
    ("https://instagram.com/reel/Cabc123_-x1/?igsh=1", "https://www.instagram.com/reel/Cabc123_-x1", True),
    (
        "https://www.instagram.com/some.one/p/Cabc123_-x1/",
        "https://www.instagram.com/some.one/p/Cabc123_-x1",
        False,
    ),
    ("https://m.facebook.com/watch/?v=123456&ref=1", "https://www.facebook.com/watch?v=123456", True),
    (
        "https://www.facebook.com/some.page/videos/a-title/123456/",
        "https://www.facebook.com/some.page/videos/a-title/123456",
        True,
    ),
    ("https://vk.com/video-22822305_456241864", "https://vk.com/video-22822305_456241864", True),
    ("https://vkvideo.ru/clip-1_2", "https://vkvideo.ru/clip-1_2", True),
    ("https://artist.bandcamp.com/track/a-song?from=x", "https://artist.bandcamp.com/track/a-song", True),
    ("https://artist.bandcamp.com/album/all-of-it", "https://artist.bandcamp.com/album/all-of-it", False),
    ("https://twitter.com/a/status/123/video/1?s=20", "https://x.com/a/status/123/video/1", True),
    ("https://x.com/_a_/status/123", "https://x.com/_a_/status/123", False),
    ("https://soundcloud.com/_x_/song", "https://soundcloud.com/_x_/song", True),
    ("https://kick.com/-abc", "https://kick.com/-abc", True),
    (
        "https://www.instagram.com/_a.b_/reel/Cabc123_-x1/",
        "https://www.instagram.com/_a.b_/reel/Cabc123_-x1",
        True,
    ),
    ("https://x.com/a/status/123?s=20", "https://x.com/a/status/123", False),
    (
        "https://old.reddit.com/r/videos/comments/1abc/a_title/?utm=1",
        "https://www.reddit.com/r/videos/comments/1abc/a_title",
        False,
    ),
    (
        "https://bsky.app/profile/a.bsky.social/post/3kabc",
        "https://bsky.app/profile/a.bsky.social/post/3kabc",
        False,
    ),
)
# PeerTube is on servers of its own, which Matty can't know.
ANYWHERE = (
    (
        "https://framatube.org/w/" + SHORT + "?start=1m5s",
        "https://framatube.org/w/" + SHORT + "?start=1m5s",
    ),
    ("https://tube.example.net/videos/watch/" + UUID, "https://tube.example.net/videos/watch/" + UUID),
)
OTHERS = (
    "https://www.twitch.tv/directory/category/chess",
    "https://www.twitch.tv/login",
    "https://www.twitch.tv/a/subscribe",
    "https://www.twitch.tv/",
    "https://clips.twitch.tv/embed?clip=x",
    "https://twitch.tv.example.org/monstercat",
    "https://user@www.twitch.tv/monstercat",
    "https://www.twitch.tv:8443/monstercat",
    "https://rumble.com/",
    "https://rumble.com/editor-picks",
    "https://rumble.com/c/../v1.html/x",
    "https://kick.com/browse",
    "https://kick.com/video/" + UUID,
    "https://odysee.com/$/latest",
    "https://www.dailymotion.com/us",
    "https://www.dailymotion.com/signin",
    "https://soundcloud.com/discover",
    "https://soundcloud.com/you/likes",
    "https://soundcloud.com/a/sets",
    "https://nico.ms/im1234567",
    "https://nico.ms/lv1234567",
    "https://www.bilibili.com/",
    "https://vimeo.com/blog",
    "https://www.tiktok.com/@some.one",
    "https://www.instagram.com/some.one/",
    "https://www.facebook.com/watch",
    "https://www.facebook.com/watch?v=1&v=2",
    "https://www.facebook.com/some.page",
    "https://bandcamp.com/track/a-song",
    "https://a.b.bandcamp.com/track/a-song",
    "https://x.com/a",
    "https://www.reddit.com/r/videos/",
    "https://localhost/w/" + SHORT,
    "https://127.0.0.1/w/" + SHORT,
    "https://[::1]/w/" + SHORT,
    "https://tube.example.net:8443/w/" + SHORT,
    "https://tube.example.net/w/" + SHORT[:-1] + "0",
    "https://www.youtube.com/w/" + SHORT,
    "https://www.youtube.com/",
    "https://example.org/",
    "ftp://rumble.com/v6abc1.html",
)


class Sites(unittest.TestCase):
    def test_each_link_is_rebuilt_and_the_launcher_takes_it(self):
        for source, target, media in LINKS:
            found = opentubex.site(QUrl(source))
            self.assertIsNotNone(found, source)
            self.assertEqual(tuple(found), (target, media, True), source)
            self.assertTrue(broker.SITES.fullmatch(target), target)
            self.assertEqual(opentubex.destination(QUrl(source)), target)
            self.assertEqual(freetube.destination(QUrl(source)), "")
        for source, target in ANYWHERE:
            self.assertEqual(tuple(opentubex.site(QUrl(source))), (target, True, False), source)
            self.assertTrue(broker.PEERTUBE.fullmatch(target), target)
            self.assertFalse(broker.SITES.fullmatch(target), target)

    def test_what_is_rebuilt_stays_the_same_when_it_is_rebuilt_again(self):
        for target in [row[1] for row in LINKS + ANYWHERE]:
            self.assertEqual(opentubex.destination(QUrl(target)), target)

    def test_other_pages_stay_in_the_browser(self):
        for source in OTHERS:
            self.assertEqual(opentubex.destination(QUrl(source)), "", source)

    def test_a_strange_start_time_or_a_long_address_is_not_passed_on(self):
        page = "https://www.twitch.tv/videos/1"
        for time in ("1h&t=2", "%0a1", "-1", "x", "1" * 13, "h1", ""):
            self.assertEqual(opentubex.destination(QUrl(f"{page}?t={time}")), page, time)
        long = "https://odysee.com/@a:1/" + "b" * 250
        self.assertEqual(opentubex.destination(QUrl(long)), long)
        self.assertEqual(
            opentubex.destination(QUrl("https://odysee.com/@" + "a" * 250 + "/" + "b" * 250)), ""
        )

    def test_youtube_goes_to_both_apps_except_its_front_page(self):
        for player in (opentubex, freetube):
            self.assertEqual(
                player.destination(QUrl(f"https://youtu.be/{VIDEO}?si=x&t=65")), WATCH + "&t=65s"
            )
            self.assertEqual(player.destination(QUrl("https://www.youtube.com/")), "")
            for channel in (
                "@matty",
                "@matty/live",
                "@matty/featured",
                "@%E3%81%82/videos",
                "c/Matty",
                "user/matty/about",
                "channel/UC0123456789012345678901/community",
            ):
                target = "https://www.youtube.com/" + channel
                source = QUrl(f"http://m.youtube.com/{channel}/?si=x")
                self.assertEqual(player.destination(source), target)
                self.assertTrue(broker.YOUTUBE.fullmatch(target), target)
            for other in (
                "@matty/membership",
                "@matty/community?lb=UgkxAbc",
                "c/",
                "user/a/b",
                "channel/matty",
                "account",
                "feed/you",
                "embed/live_stream?channel=UC0123456789012345678901",
            ):
                self.assertEqual(player.destination(QUrl("https://www.youtube.com/" + other)), "", other)

    def test_a_video_goes_on_with_its_playlist_unless_that_is_a_mix(self):
        playlist = "PL0123456789abcdef"
        source = f"{WATCH}&list=%s&index=3&t=1m5s"
        for player in (opentubex, freetube):
            target = f"{WATCH}&t=65s&list={playlist}"
            self.assertEqual(player.destination(QUrl(source % playlist)), target)
            self.assertEqual(
                player.destination(QUrl(f"https://youtu.be/{VIDEO}?list={playlist}")),
                f"{WATCH}&list={playlist}",
            )
            self.assertTrue(broker.YOUTUBE.fullmatch(target))
            for listed in ("RD" + VIDEO, "RDMMabcdefghijkl", "WL", "x%26y0123456789ab", ""):
                self.assertEqual(player.destination(QUrl(source % listed)), WATCH + "&t=65s", listed)
        # VacuumTube gets what it always got.
        self.assertEqual(vacuumtube.destination(QUrl(source % playlist)), WATCH + "&t=65s")
        self.assertEqual(vacuumtube.destination(QUrl("https://www.youtube.com/c/Matty")), "")


if __name__ == "__main__":
    unittest.main()
