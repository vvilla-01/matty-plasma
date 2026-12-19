"""Contract regression checks. All HTTP responses are local, including refusals."""

import base64
import hashlib
import json
import ssl
import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication as QCoreApplication

from matty.plugin import BASE, BOARDS, CLIPS, PREFIX, Plugin, looks_like_token
from matty.release import DIGESTS, PINS, _manifest_matches, _verify, verify_release

FIXTURES = Path(__file__).parent / "fixtures"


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

    def linked(self):
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), access="linked", name="Game nights"))
        self.api.resolve("/streams", fixture("snapshot"), etag='"s"')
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
        self.assertIn("Best Clipper, all time", bob["awards"])
        self.assertTrue(self.p.plans[0]["attending"])
        self.assertEqual(self.p.person("acboss00000000000000000000")["activity"], "Playing Factorio")
        self.p.selectSection(BOARDS)
        self.api.resolve("/boards", fixture("boards"))
        self.assertEqual(self.p.boards["month"][0]["title"], "Bob Turner")
        self.assertEqual(self.p.person("u-bob")["rows"][0]["title"], "Runner-up")

    def test_websocket_snapshot_and_conditional_reads(self):
        self.linked()
        self.p.event(PREFIX + "streams", fixture("event-streams"))
        self.assertEqual(self.p.liveCount, 1)
        self.p.refresh()
        self.api.resolve("/access", dict(fixture("access"), access="linked"))
        streams = self.api.resolve("/streams", None, status=304)
        self.assertEqual(streams[3]["headers"], {"If-None-Match": '"ff8fd9d2232eee31"'})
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

    def test_contract_older_or_android_attestation_required(self):
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), contract=3))
        self.assertFalse(self.p.enabled)
        self.assertIn("4.0.0", self.p.error)
        self.assertEqual(self.api.calls, [])
        self.p.refresh()
        self.api.resolve("/access", dict(fixture("access"), app={"check": "require", "state": "none"}))
        self.assertFalse(self.p.enabled)
        self.assertIn("Android", self.p.error)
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

    def test_download_rejects_foreign_ticket_and_redirect(self):
        clip = self.clips()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "clip.mp4"
            self.p.download(clip, target.as_uri())
            self.api.resolve("/clips/download-ticket", {"url": "https://example.invalid/clip"})
            self.assertEqual(self.api.calls, [])
            self.p.download(clip, target.as_uri())
            doc = fixture("clip-download-ticket")
            self.api.resolve("/clips/download-ticket", doc)
            self.api.resolve(doc["url"][len(BASE) :], None, status=303, location="//example.invalid/clip")
            self.assertEqual(self.api.calls, [])
            self.assertFalse(target.exists())

    def test_download_uses_authorized_media(self):
        clip = self.clips()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "clip.mp4"
            self.p.download(clip, target.as_uri())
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
