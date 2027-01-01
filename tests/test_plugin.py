"""Contract regression checks. All HTTP responses are local, including refusals."""

import base64
import hashlib
import json
import ssl
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from chosen import Chosen
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication as QCoreApplication

from matty.formatting import decorate
from matty.pictures import PreviewProvider
from matty.plugin import BASE, BOARDS, CLIPS, PREFIX, Plugin, looks_like_token
from matty.release import DIGESTS, PINS, _manifest_matches, _verify, verify_release

if __package__:
    from .test_banner import GIF
else:
    from test_banner import GIF

FIXTURES = Path(__file__).parent / "fixtures"
# 32x18 red pixels.
AVIF = base64.b64decode(
    "AAAAIGZ0eXBhdmlmAAAAAGF2aWZtaWYxbWlhZk1BMUIAAADrbWV0YQAAAAAAAAAhaGRscgAAAAAAAAAAcGljdAAAAAAAAAAAAAAA"
    "AAAAAAAOcGl0bQAAAAAAAQAAAB5pbG9jAAAAAEQAAAEAAQAAAAEAAAETAAAAHgAAAChpaW5mAAAAAAABAAAAGmluZmUCAAAAAAEA"
    "AGF2MDFDb2xvcgAAAABqaXBycAAAAEtpcGNvAAAAFGlzcGUAAAAAAAAAIAAAABIAAAAQcGl4aQAAAAADCAgIAAAADGF2MUOBAAwA"
    "AAAAE2NvbHJuY2x4AAEADQABgAAAABdpcG1hAAAAAAAAAAEAAQQBAoMEAAAAJm1kYXQSAAoGGBE/FgQgMhIUgAQQQQQAAS2QL2u2"
    "97+00aM="
)


def fixture(name):
    return json.loads((FIXTURES / "plugin" / f"{name}.json").read_text())


class Site:
    my_id = "u-bob"
    channel_id = "games"
    allow_webrtc = False

    def __init__(self):
        self.calls = []

    def request(self, method, path, callback, body=None, **options):
        assert path.startswith(BASE + "/")
        self.calls.append((method, path[len(BASE) :], body, options, callback))

    def resolve(self, path, doc, error="", status=200, **headers):
        for i, call in enumerate(self.calls):
            if call[1] == path:
                self.calls.pop(i)
                call[4](doc, error, status, headers)
                return call
        raise AssertionError(f"No {path} request. Have {[x[1] for x in self.calls]}")


class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.api = Site()
        self.p = Plugin(self.api)
        self.messages = []
        self.p.notice.connect(self.messages.append)

    def tearDown(self):
        self.p.reset()

    def test_what_changes_while_it_is_asked_is_asked_for_again(self):
        self.linked()
        self.api.calls.clear()
        self.p.refresh()
        self.p._last_check -= 5
        self.p.refreshAccess()
        self.assertEqual([call[1] for call in self.api.calls], ["/access"])
        self.api.resolve("/access", {}, "Not found", 404)
        self.assertTrue(self.p._retry.isActive())

    def linked(self):
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), access="linked", name="Game nights"))
        self.api.resolve("/streams", fixture("snapshot"), etag='"s"')
        self.api.resolve("/looks", fixture("looks"), etag='"l"')
        self.api.resolve("/accounts", fixture("accounts"), etag='"a"')
        self.api.resolve("/release", None, "Not present", 404)

    def clips(self):
        self.linked()
        self.p.selectSection(CLIPS)
        clip = dict(fixture("clip-top"), canDownload=True)
        self.api.resolve("/clips", {"clips": [clip]})
        return clip["id"]

    def test_server_name_people_plans_and_activity(self):
        self.linked()
        self.assertEqual(self.p.name, "Game nights")
        self.assertTrue(self.p.available and self.p.enabled)
        self.assertEqual(self.p.liveCount, 2)
        bob = self.p.person("u-bob")
        self.assertTrue(bob["voice"] and bob["muted"])
        self.assertFalse(bob["live"])
        self.assertTrue(self.p.person("u-dave")["live"])
        twitch = dict(service="twitch", name="Dave_TV", state="", url="https://www.twitch.tv/dave_tv")
        self.assertIn(twitch, self.p.person("acdave00000000000000000000")["links"])
        self.assertIn("Best Clipper, all time", bob["awards"])
        self.assertIn(dict(art="clip_best", studs=0, label="Best Clipper, all time"), bob["badges"])
        self.assertTrue(self.p.plans[0]["attending"])
        self.assertEqual(self.p.person("acboss00000000000000000000")["activity"], "Playing Factorio")
        self.p.selectSection(BOARDS)
        self.api.resolve("/boards", fixture("boards"))
        self.assertEqual(self.p.boards["month"][0]["title"], "Bob Turner")
        self.assertEqual(self.p.person("u-bob")["rows"][0]["title"], "Runner-up")

    def test_websocket_snapshot_and_conditional_reads(self):
        self.linked()
        event = fixture("event-streams")
        self.p.event(PREFIX + "streams", event)
        self.assertEqual(self.p.liveCount, 1)
        self.p.refresh()
        self.api.resolve("/access", dict(fixture("access"), access="linked"))
        streams = self.api.resolve("/streams", None, status=304)
        self.assertEqual(streams[3]["headers"], {"If-None-Match": f'"{event["tag"]}"'})
        self.assertEqual(self.p.liveCount, 1)
        accounts = self.api.resolve("/accounts", None, status=304)
        self.assertEqual(accounts[3]["headers"], {"If-None-Match": '"a"'})

    def test_locked_discards_accounts_and_ignores_outstanding_callbacks(self):
        self.linked()
        self.p.event(PREFIX + "accounts", {})
        self.p.refresh()
        self.api.resolve("/access", dict(fixture("access"), access="locked"))
        self.api.resolve("/accounts", fixture("accounts"))
        self.assertFalse(self.p.enabled)
        self.assertEqual(self.p.person("acboss00000000000000000000")["activity"], "")
        self.assertFalse(self.p.player.active)

    def test_contract_older_or_app_check_required(self):
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), contract=3))
        self.assertFalse(self.p.enabled)
        self.assertIn("4.0.0", self.p.error)
        self.assertEqual(self.api.calls, [])
        self.p.refresh()
        self.api.resolve("/access", dict(fixture("access"), app={"check": "require", "state": "none"}))
        self.assertFalse(self.p.enabled)
        self.assertIn("verified copy", self.p.error)
        self.assertNotIn("/streams", [x[1] for x in self.api.calls])

    def test_unknown_does_not_clear_a_valid_session(self):
        self.linked()
        self.p.refresh()
        self.api.resolve("/access", dict(fixture("access"), access="unknown"))
        self.assertTrue(self.p.enabled)
        self.assertTrue(self.p.person("u-dave")["live"])

    def test_clip_vote_plan_join_and_share(self):
        clip = self.clips()
        self.assertEqual(self.p.clips[0]["top"], 1)
        self.p.vote(clip, False)
        vote = self.api.resolve("/clips/vote?id=" + clip, {"voted": False, "upvotes": 1})
        self.assertEqual(vote[2], {"up": False})
        self.assertEqual(self.p.clips[0]["upvotes"], 1)
        plan = self.p.plans[0]["id"]
        self.p.join(plan, False)
        self.assertEqual(self.api.resolve("/schedule/join", {"ok": True})[2], {"join": False, "id": plan})
        self.p.share("clip", clip, "games")
        self.assertEqual(self.api.resolve("/clips/share?id=" + clip, {})[2], {"channelId": "games"})
        self.p.share("plan", plan, "games")
        self.assertEqual(self.api.resolve("/schedule/share", {})[2], {"channelId": "games", "id": plan})

    def test_only_canonical_post_types_activate_cards(self):
        ident = fixture("clip-top")["id"]
        post = dict(id="a", user_id="bob", message="fallback", props={"villanet_clip_id": ident})
        for kind in ("", "custom_villanet_clip_copy", "custom_villanet_plan"):
            plain = decorate(dict(post, type=kind), {}, set())
            self.assertTrue(plain["parts"])
            self.assertFalse(plain["clip"] or plain["plan"])
        post["type"] = "custom_villanet_clip"
        card = decorate(post, {}, set())
        self.assertEqual(card["clip"], ident)
        self.assertFalse(card["parts"])
        post["props"]["villanet_clip_gone"] = "deleted"
        self.assertTrue(decorate(post, {}, set())["clipGone"])
        for invalid in ("", "ab", [ident], ident + ",", ident.upper()):
            post["props"]["villanet_clip_id"] = invalid
            self.assertFalse(decorate(post, {}, set())["clip"])
        plan = dict(id="b", user_id="bob", message="fallback", type="custom_villanet_plan")
        for start, known in (
            (1790946000000, 1790946000000),
            ("5", 5),
            (None, 0),
            (-1, 0),
            (1e30, 0),
            ("x", 0),
        ):
            props = {"villanet_plan_id": "00000000000000d4", "villanet_plan_starts_at": start}
            self.assertEqual(decorate(dict(plan, props=props), {}, set())["planStart"], known)

    def test_the_picture_of_a_title_is_asked_by_its_own_name_only(self):
        self.linked()
        gallery = PreviewProvider()
        self.addCleanup(gallery.clear)
        self.p.show_pictures(gallery)
        picture = (Path(__file__).parents[1] / "data/icons/512.png").read_bytes()
        for ref, size in (
            ("../users/x", "cover"),
            ("tmdb:movie:1&size=x", "cover"),
            ("tmdb:movie:1", "huge"),
        ):
            self.assertEqual(self.p.titlePicture(ref, size), "")
        self.assertFalse([path for _, path, *_ in self.api.calls if "/media/image" in path])
        for size in ("cover", "backdrop"):
            self.assertEqual(self.p.titlePicture("steam:620", size), "")
            self.api.resolve("/media/image?ref=steam%3A620&size=" + size, picture)
            until = time.monotonic() + 10
            while not self.p.titlePicture("steam:620", size):
                self.assertLess(time.monotonic(), until)
                QTest.qWait(10)

    def test_visible_clip_requests_coalesce_and_deletions_are_final(self):
        self.linked()
        ids = [f"{i:016x}" for i in range(27)]
        for ident in [*ids, ids[0], "invalid-id"]:
            self.p.trackClip(ident, True)
        self.p.trackClip(ids[0], False)
        self.p.trackClip(ids[-1], False)
        self.p._shared.pump()
        self.api.resolve("/clips/cards?ids=" + ",".join(ids[:25]), {"cards": dict.fromkeys(ids[:25])})
        self.p._shared.pump()
        self.api.resolve("/clips/cards?ids=" + ids[25], {"cards": {ids[25]: None}})
        self.assertEqual(self.p.sharedClip(ids[0]), {"state": "gone"})
        self.p._shared.changed()
        self.p._shared.pump()
        self.p.playSharedClip(ids[0])
        self.assertFalse(self.api.calls)

    def test_shared_clip_authorization_and_reset(self):
        clip = fixture("clip-top")
        ident = clip["id"]
        self.p.trackClip(ident, True)
        self.p._shared.pump()
        self.assertFalse(self.api.calls)
        self.linked()
        self.p.trackClip(ident, True)
        self.p._shared.pump()
        self.p.refresh()
        self.api.resolve("/access", dict(fixture("access"), access="locked"))
        self.api.resolve("/clips/cards?ids=" + ident, {"cards": {ident: clip}})
        self.api.resolve("/release", None, "Not present", 404)
        self.assertEqual(self.p.sharedClip(ident), {"state": "locked"})
        self.assertFalse(self.p.sharedPoster(ident))
        self.p.playSharedClip(ident)
        self.p.vote(ident, True)
        self.assertFalse(self.p.player.active or self.api.calls)
        self.assertNotEqual(self.p.shareOwner, Plugin(self.api).shareOwner)

    def test_shared_player_requires_matching_details_and_rechecks_on_replay(self):
        clip = fixture("clip-top")
        ident = clip["id"]
        details = "/clips/clip?id=" + ident
        self.linked()
        self.p.trackClip(ident, True)
        self.p._shared.pump()
        self.api.resolve("/clips/cards?ids=" + ident, {"cards": {ident: clip}})
        self.p.playSharedClip(ident)
        self.api.resolve(details, dict(clip, id="wrong"))
        self.assertTrue(self.p.player.error)
        self.assertFalse(self.api.calls)
        self.p.playSharedClip(ident)
        self.p.player.dismiss()
        self.api.resolve(details, clip)
        self.assertFalse(self.p.player.active or self.api.calls)
        self.assertEqual(self.p.player.replayId, ident)
        self.p.playSharedClip(ident)
        self.api.resolve(details, dict(clip, leadMs=200))
        self.assertEqual(self.p.player.clipInfo["leadMs"], 200)
        # Its picture for the end. Usually the card has loaded it already.
        self.api.resolve(f"/clips/thumb?id={ident}&v={clip['thumb']}", None, "Unavailable", 503)
        self.assertFalse(self.p.player.poster)
        self.p.vote(ident, False)
        self.api.resolve("/clips/vote?id=" + ident, dict(voted=False, upvotes=1))
        self.assertFalse(self.p.player.clipInfo["voted"])
        self.p.player.dismiss()
        self.api.resolve("/clips/video?id=" + ident, None, "Too late", 400)
        self.assertFalse(self.p.player.error or self.p.player.clipInfo)
        self.p.playSharedClip(ident)
        self.api.resolve(details, None, "Expired", 410)
        self.assertEqual(self.p.sharedClip(ident)["state"], "gone")
        self.p.reset()
        self.assertFalse(self.p.player.replayId or self.api.calls)

    def test_failed_moving_cover_is_tried_again_and_becomes_a_still(self):
        ident, thumb = self.clips(), fixture("clip-top")["thumb"]
        path = f"/clips/thumb?id={ident}&v={thumb}"
        gallery = PreviewProvider()
        self.addCleanup(gallery.clear)
        self.p.show_pictures(gallery)
        self.p.trackClip(ident, True)
        self.p._shared.pump()
        self.api.resolve("/clips/cards?ids=" + ident, {"cards": {ident: fixture("clip-top")}})
        again = []
        self.p.imagesChanged.connect(lambda: again.append(self.p.preview("clip", ident)))
        self.assertFalse(self.p.preview("clip", ident))
        self.api.resolve(path, None, "Unavailable", 503)
        # The page asks at every change. A failure must not turn that into a stream of requests.
        self.assertTrue(again)
        self.assertFalse(self.api.calls)
        self.p.refresh()
        self.api.resolve("/access", dict(fixture("access"), access="linked"))
        self.api.resolve(path, GIF)
        until = time.monotonic() + 10
        while not self.p.preview("clip", ident):
            self.assertLess(time.monotonic(), until)
            QTest.qWait(10)
        shown = self.p.preview("clip", ident)
        self.assertTrue(shown.startswith("image://"))
        self.assertEqual(self.p.sharedPoster(ident), shown)

    def test_pictures_come_as_avif_only_while_the_server_tests_it(self):
        ident, thumb = self.clips(), fixture("clip-top")["thumb"]
        path = f"/clips/thumb?id={ident}&v={thumb}"
        snapshot = dict(self.p._snapshot)
        self.p.show_pictures(PreviewProvider())

        def loaded(raw, pictures, ready=True):
            self.p._cache.clear()
            self.p._snapshot = dict(snapshot, pictures=pictures)
            with patch("matty.plugin.avif_ready", return_value=ready):
                self.p.preview("clip", ident)
            call = self.api.resolve(path, raw)
            return call[3].get("headers", {}).get("Accept", ""), bool(self.p._cache[path])

        test = {"types": ["image/webp"], "avif": True}
        self.assertEqual(loaded(AVIF, test), ("image/avif,image/webp,image/*", True))
        self.assertTrue(self.p.avifTest)
        self.assertEqual(loaded(GIF, test), ("image/avif,image/webp,image/*", True))
        self.assertEqual(loaded(AVIF, test, ready=False), ("", False))
        for off in (None, {}, [], {"types": ["image/webp"]}, dict(test, avif=1), dict(test, avif=False)):
            with self.subTest(pictures=off):
                self.assertEqual(loaded(AVIF, off), ("", False))
                self.assertFalse(self.p.avifTest)
        # Banners and other pictures never become AVIF.
        self.p._snapshot = dict(snapshot, pictures=test)
        with patch("matty.plugin.avif_ready", return_value=True):
            for other in ("/banner?user=u-bob&v=" + "0" * 16, "/channel/picture?handle=bob&v=1"):
                self.p._picture(other)
                self.assertNotIn("headers", self.api.resolve(other, AVIF)[3])
                self.assertFalse(self.p._cache[other])

    def test_the_server_names_the_picture_types_it_takes(self):
        self.linked()
        for pictures, taken in (
            ({"types": ["image/webp"]}, True),
            ({"types": ["image/png"]}, False),
            ({"types": "image/webp"}, False),
            ({}, False),
            (None, False),
            ("image/webp", False),
        ):
            self.p._snapshot = dict(self.p._snapshot, pictures=pictures)
            self.assertEqual(self.p.takes("image/webp"), taken, pictures)
        for pictures, webp, avif in (
            ({"photos": ["image/webp"], "avif": True}, True, True),
            ({"photos": ["image/webp"]}, True, False),
            ({"types": ["image/webp"], "avif": True}, False, False),
        ):
            self.p._snapshot = dict(self.p._snapshot, pictures=pictures)
            self.assertEqual(self.p.takes("image/webp", "photos"), webp, pictures)
            self.assertEqual(self.p.avifPhotos, avif, pictures)
        del self.p._snapshot["pictures"]
        self.assertFalse(self.p.takes("image/webp") or self.p.avifTest or self.p.avifPhotos)

    def test_reopening_a_profile_tries_a_failed_banner_again(self):
        self.linked()
        self.p._banners = {"version": "", "people": {"u-bob": {"v": "0" * 16}}}
        path = "/banner?user=u-bob&v=" + "0" * 16
        self.p._snapshot = dict(self.p._snapshot, banners={"version": ""})
        self.p.profile("u-bob")
        self.api.resolve(path, None, "Unavailable", 503)
        self.p._notify()
        self.assertNotIn(path, [call[1] for call in self.api.calls])
        self.p.closeProfile()
        self.p.profile("u-bob")
        self.api.resolve(path, GIF)
        self.assertTrue(self.p._banner().startswith("data:image/gif"))

    def test_vote_refresh_cannot_roll_back_local_result(self):
        self.linked()
        clip = fixture("clip-top")
        ident = clip["id"]
        path = "/clips/cards?ids=" + ident
        self.p.trackClip(ident, True)
        self.p._shared.pump()
        self.p._update(dict(self.p._snapshot, clips={"version": "new"}))
        self.api.resolve(path, {"cards": {ident: clip}})
        entry = self.p._shared.entries[ident]
        self.assertLess(entry.due, time.monotonic() + 34)
        entry.due = 0
        self.p._shared.pump()
        self.p.vote(ident, False)
        self.api.resolve("/clips/vote?id=" + ident, {"upvotes": 1, "voted": False})
        self.api.resolve(path, {"cards": {ident: clip}})
        self.assertEqual(self.p.sharedClip(ident)["upvotes"], 1)
        self.assertFalse(self.p.sharedClip(ident)["voted"])
        self.p.trackClip(ident, False)
        self.p._update(dict(self.p._snapshot, clips={"version": "newer"}))
        self.assertFalse(self.p._shared.timer.isActive())
        self.assertFalse(self.p.sharedPoster(ident))
        self.assertFalse(self.api.calls)

    def test_shared_clip_votes_playback_and_expiration(self):
        ident = self.clips()
        clip = fixture("clip-top")
        path = "/clips/cards?ids=" + ident
        self.p.trackClip(ident, True)
        self.p._shared.pump()
        self.api.resolve(path, {"cards": {ident: dict(clip, id="wrong")}})
        self.assertEqual(self.p.sharedClip(ident)["state"], "retry")
        self.p.retryClip(ident)
        self.api.resolve(path, {"cards": {ident: clip}})
        self.assertEqual(self.p.sharedClip(ident)["top"], 1)
        self.p.sharedPoster(ident)
        req = self.api.resolve(f"/clips/thumb?id={ident}&v={clip['thumb']}", b"")
        self.assertTrue(req[3]["media"])
        self.p.vote(ident, False)
        self.p.vote(ident, False)
        self.api.resolve("/clips/vote?id=" + ident, dict(voted=False, upvotes=1))
        self.assertFalse(self.api.calls)
        self.assertEqual(self.p.sharedClip(ident)["upvotes"], 1)
        self.assertFalse(self.p.clips[0]["voted"])
        self.p.playSharedClip(ident)
        self.assertTrue(self.p.player.active)
        self.api.resolve("/clips/clip?id=" + ident, clip)
        self.api.resolve("/clips/video?id=" + ident, None, "expired", 410)
        self.assertEqual(self.p.sharedClip(ident), {"state": "gone"})
        other = "1234567890abcdef"
        self.p.trackClip(other, True)
        self.p._shared.pump()
        expired = dict(clip, id=other, expiresAt=int(time.time() * 1000) - 5000)
        self.api.resolve("/clips/cards?ids=" + other, {"cards": {other: expired}})
        self.assertEqual(self.p.sharedClip(other), {"state": "gone"})
        self.assertFalse(self.api.calls)

    def test_download_rejects_foreign_ticket_and_redirect(self):
        clip = self.clips()
        chosen = Chosen(self)
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "clip.mp4"
            chosen.target = target
            self.p.saveClip(clip, False)
            self.api.resolve("/clips/download-ticket", {"url": "https://example.invalid/clip"})
            self.assertEqual(self.api.calls, [])
            chosen.target = target
            self.p.saveClip(clip, False)
            doc = fixture("clip-download-ticket")
            self.api.resolve("/clips/download-ticket", doc)
            self.api.resolve(doc["url"][len(BASE) :], None, status=303, location="//example.invalid/clip")
            self.assertEqual(self.api.calls, [])
            self.assertFalse(target.exists())

    def test_download_uses_authorized_media(self):
        clip = self.clips()
        chosen = Chosen(self)
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "clip.mp4"
            chosen.target = target
            self.p.saveClip(clip, False)
            doc = fixture("clip-download-ticket")
            self.api.resolve("/clips/download-ticket", doc)
            request = self.api.resolve(
                doc["url"][len(BASE) :], None, status=303, location="download?d=clip.3.ac"
            )
            self.assertTrue(request[3]["media"])
            data = b"0000ftypisom"
            request = self.api.resolve("/clips/download?d=clip.3.ac", data)
            self.assertTrue(request[3]["media"] and request[3]["raw"])
            self.assertEqual(target.read_bytes(), data)

    def test_token_guard(self):
        token = "12345678-4321-1234-abcd-000000000000"
        self.assertTrue(looks_like_token(token))
        self.assertTrue(looks_like_token("  bEARER " + token.upper() + "\n"))
        self.assertFalse(looks_like_token("hi"))
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), access="locked"))
        self.p.link("Bearer " + token)
        request = self.api.resolve("/me/link", {}, "No", 403)
        self.assertEqual(request[2], {"token": token})
        self.assertEqual(self.messages[-1], "No")

    def test_demo_cannot_start_webrtc_or_make_http_requests(self):
        self.p.demo()
        self.p.refresh()
        self.p.watch("a")
        self.p.playClip("clip1")
        self.p.vote("clip1", True)
        self.assertEqual(self.p.clips[0]["upvotes"], 15)
        self.p.join("plan1", True)
        self.assertTrue(self.p.plans[0]["attending"])
        self.assertFalse(self.p.player.active)
        self.assertEqual(self.api.calls, [])

    def test_webrtc_policy_prevents_signaling(self):
        self.linked()
        self.p.watch(self.p.streams[0]["handle"])
        self.assertFalse(self.p.player.active)
        self.assertIn("WebRTC", self.messages[-1])
        self.assertEqual(self.api.calls, [])


class ReleaseTests(unittest.TestCase):
    def test_builtin_cert_pins(self):
        for alg, pin in DIGESTS.items():
            pem = (PINS / f"matty-{alg}.pem").read_text()
            self.assertEqual(hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest(), pin)

    def test_manifest_validation(self):
        manifest = (FIXTURES / "verify" / "manifest.txt").read_text()
        self.assertTrue(_manifest_matches(manifest, "4.0.0"))
        self.assertFalse(_manifest_matches(manifest, "4.0.1"))
        for old, new in (
            ("plugin.json", "../plugin.json"),
            ("files 3", "files 4"),
            ("plugin.json", "assets/icon.svg"),
            (" 43 ", " 043 "),
        ):
            self.assertFalse(_manifest_matches(manifest.replace(old, new), "4.0.0"))

    def test_both_release_signatures_and_context(self):
        fixture_dir = FIXTURES / "verify"
        manifest = (fixture_dir / "manifest.txt").read_bytes()
        with tempfile.TemporaryDirectory() as folder:
            keys = Path(folder)
            digests = {}
            doc = {}
            for alg in ("mldsa87", "rsa"):
                pem = (fixture_dir / f"throwaway-{alg}.pem").read_text()
                (keys / f"matty-{alg}.pem").write_text(pem)
                digests[alg] = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
                doc[alg] = base64.b64encode((fixture_dir / f"manifest.{alg}.sig").read_bytes())
            self.assertTrue(_verify(doc, manifest, keys, digests))
            self.assertFalse(_verify(doc, manifest + b"\n", keys, digests))
            self.assertFalse(_verify(doc, manifest, PINS, DIGESTS))
            doc["mldsa87"] = base64.b64encode((fixture_dir / "manifest.mldsa87-context.sig").read_bytes())
            self.assertFalse(_verify(doc, manifest, keys, digests))
            self.assertNotIn("Manifest verified", verify_release({"state": "signed"}, "4.0.0"))
