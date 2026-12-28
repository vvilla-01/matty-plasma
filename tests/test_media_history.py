"""Encrypted chat pictures, recent-post scope and late replies. No real accounts or network."""

import base64
import gc
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from chosen import Chosen
from decoding import settle
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.client import Client
from matty.config import DEFAULTS, Config
from matty.extras import Extras
from matty.media import Media, image_source
from matty.network import Transport
from matty.picture_info import probe
from matty.plugin import Plugin
from matty.storage import POSTS, History
from matty.voice import Voice

SITE = "https://chat.example.invalid/subsite"
KEY = "ac" * 32
USER = "privateuser"
CID = "privatechannel"
GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")
PHOTO = "files/sensitivephoto/preview"
MOVIE = "files/privatevideo/still"


def png():
    image = QImage(32, 24, QImage.Format_RGB32)
    image.fill(Qt.red)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    assert image.save(buffer, "PNG")
    return bytes(buffer.data())


def post(**changes):
    return (
        dict(
            id="parent",
            user_id=USER,
            channel_id=CID,
            create_at=10,
            message="private message ![gif](" + SITE + "/api/v4/files/inlinegif)",
            file_ids=["sensitivephoto"],
            metadata={"files": [{"id": "privatevideo", "mime_type": "video/webm"}]},
        )
        | changes
    )


class EncryptedMedia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.temp = Path(temp)
        self.chosen = Chosen(self)
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))
        self.wallet = self.enterContext(patch("matty.client.Wallet")).return_value
        self.wallet.get.return_value = {"uid": USER, "key": KEY}
        cfg = Config()
        cfg.settings.update(remember=True, cache=False, remoteGifs=True)
        self.api = api = Transport()
        self.c = c = Client(cfg, api, Plugin(api), Voice(api), Extras(api))
        self.media = Media(c)
        self.addCleanup(self.collect)
        self.addCleanup(c.disconnectServer)
        self.addCleanup(self.drain)
        c.req = Mock(return_value=None)
        c._signedIn = True
        c._myId = api.my_id = USER
        c._site = api.base = SITE
        c._channelId = api.channel_id = CID
        c.users[USER] = {"id": USER, "username": "iris"}
        api.token = "session"
        c.raw = {"parent": post()}

    def enable(self):
        self.c.setting("cache", True)
        self.assertIsNotNone(self.c.history)
        return self.c.history

    def collect(self):
        # The next test decodes pictures in a worker thread. If Python collected
        # this client there, its running timers would crash the event loop.
        self.api = self.c = self.media = None
        gc.collect()

    def drain(self):
        self.assertTrue(self.media.writer.waitForDone(5000))

    def request(self, key):
        self.c.req.reset_mock()
        self.assertFalse(self.media.image(key))
        self.c.req.assert_called_once()
        return self.c.req.call_args.args[2]

    def test_round_trip_restart_tampering_and_permissions(self):
        h = self.enable()
        sample = png()
        self.request(PHOTO)(sample, "", 200, {})
        gif = "files/inlinegif"
        self.request(gif)(GIF, "", 200, {})
        self.drain()
        self.assertEqual(h.get_media(CID, PHOTO), sample)
        self.assertEqual(h.get_media(CID, gif), GIF)
        files = list(h.directory.glob("*.media"))
        self.assertEqual(len(files), 2)
        for path in files:
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("sensitivephoto", str(path))
            self.assertNotIn(USER, str(path))
            self.assertNotIn(CID, str(path))
            for secret in (GIF, sample, b"private message", b"sensitivephoto", b"inlinegif"):
                self.assertNotIn(secret, path.read_bytes())
        self.media.clear()
        self.c.history = reopened = History(SITE, USER, KEY)
        self.assertFalse(reopened.get_media(CID, PHOTO))  # Verify the snapshot first.
        self.assertEqual(reopened.get(CID)["posts"], [post()])
        self.c.req.reset_mock()
        self.media.image(PHOTO)
        self.assertEqual(self.media.cache[PHOTO], image_source(sample))
        movie = self.media.image(gif).removeprefix("movie:")
        reels = self.media.previews.reels
        self.assertEqual(reels[movie], image_source(GIF))
        self.c.req.assert_not_called()
        self.media.clear()
        self.assertFalse(reels)
        for path in files:
            path.write_bytes(path.read_bytes()[:-1])
        self.assertFalse(reopened.get_media(CID, PHOTO))
        self.request(PHOTO)(sample, "", 200, {})
        self.drain()
        self.assertEqual(reopened.get_media(CID, PHOTO), sample)

    def test_same_id_isolated_by_site_account_channel_variant_and_key(self):
        h = self.enable()
        h.put_media(CID, PHOTO, GIF)
        sealed = next(h.directory.glob("*.media")).read_bytes()
        for base, user, channel, key, path in (
            (SITE + "/else", USER, CID, KEY, PHOTO),
            (SITE, "other", CID, KEY, PHOTO),
            (SITE, USER, "else", KEY, PHOTO),
            (SITE, USER, CID, KEY, "files/sensitivephoto"),
            (SITE, USER, CID, "ad" * 32, PHOTO),
        ):
            with self.subTest(base=base, user=user, channel=channel, path=path, key=key):
                other = History(base, user, key)
                other.put(channel, [post(channel_id=channel)], {})
                other.put_media(channel, path, GIF)
                dest, _ = other._picture(channel, path)
                self.assertNotEqual(sealed, dest.read_bytes())
                dest.write_bytes(sealed)
                self.assertFalse(other.get_media(channel, path))

    def test_no_external_unrelated_invalid_or_no_store_data(self):
        h = self.enable()
        for key in ("users/user/image", "files/notinchat", "emoji/e/image", "teams/t/image"):
            self.request(key)(GIF, "", 200, {})
        self.request(PHOTO)(png(), "", 200, {"cache-control": "Private, NO-STORE"})
        self.request("files/inlinegif")(b"<html>not an image</html>", "", 200, {})
        url = "https://media3.giphy.com/media/xyz123/200.gif"
        with patch.object(self.media, "_external_gif", return_value=None) as external:
            for proxy in (False, True):
                self.c._imageProxyEnabled = proxy
                self.media.image(self.media.gifKey(url))
                external.call_args.args[1](GIF, "", 200, {})
        h.put_media(CID, "public:" + url, GIF)
        h.put_media(CID, "files/../sensitivephoto", GIF)
        self.drain()
        self.assertFalse(list(h.directory.glob("*.media")))
        settle(self.media)
        self.assertTrue(self.media.image(PHOTO))  # A no-store image can still be displayed.

    def test_recent_window_channel_eviction_and_byte_and_file_caps(self):
        h = self.enable()
        h.put_media(CID, PHOTO, GIF)
        h.put(
            CID,
            [post()]
            + [
                post(id=str(i), create_at=i + 11, message="", metadata={}, file_ids=[])
                for i in range(POSTS)
            ],
            {},
        )
        h.put_media(CID, PHOTO, GIF)
        self.assertEqual(len(h.get(CID)["posts"]), POSTS)
        self.assertFalse(list(h.directory.glob("*.media")))
        h.put(CID, [post()], {})
        with patch("matty.storage.MEDIA_FILES", 2):
            for key in (PHOTO, MOVIE, "files/inlinegif"):
                h.put_media(CID, key, GIF)
            self.assertEqual(len(list(h.directory.glob("*.media"))), 2)
        with patch("matty.storage.MEDIA_BYTES", len(GIF) + 28):
            h.put_media(CID, PHOTO, GIF)
            self.assertEqual(len(list(h.directory.glob("*.media"))), 1)
        os.utime(h.path(CID), (1, 1))
        with patch("matty.storage.CHANNELS", 1):
            h.put("other", [post(channel_id="other")], {})
        self.assertFalse(h.path(CID).exists())
        self.assertFalse(list(h.directory.glob("*.media")))

    def test_late_image_after_post_delete_and_thread_cleanup(self):
        h = self.enable()
        c = self.c
        reply = post(id="reply", root_id="parent", message="response")
        c.raw["reply"] = reply
        c._cache(CID, c.raw.values())
        h.put_media(CID, MOVIE, GIF)
        pending = self.request(PHOTO)
        c.updatePost(dict(post(), delete_at=55))
        pending(png(), "", 200, {})
        self.drain()
        self.assertFalse(c.raw)
        self.assertFalse(h.get(CID)["posts"])
        self.assertFalse(list(h.directory.glob("*.media")))
        h.put("elsewhere", [post(channel_id="elsewhere")], {})
        h.put_media("elsewhere", PHOTO, GIF)
        c.updatePost(post(channel_id="elsewhere", delete_at=55))
        self.assertFalse(h.path("elsewhere").exists())
        self.assertFalse(list(h.directory.glob("*.media")))

    def test_inactive_delete_preserves_unrelated_pictures_and_people(self):
        h = self.enable()
        other = "elsewhere"
        survivor = post(id="keep", channel_id=other, file_ids=["keep"], metadata={}, message="hello")
        h.put(
            other,
            [post(channel_id=other), post(id="reply", channel_id=other, root_id="parent"), survivor],
            self.c.users,
        )
        h.put_media(other, PHOTO, GIF)
        h.put_media(other, "files/keep", GIF)
        self.c.updatePost(post(channel_id=other, delete_at=55))
        current = h.get(other)
        self.assertEqual(current["posts"], [survivor])
        self.assertEqual(current["people"][USER]["username"], "iris")
        self.assertEqual(h.get_media(other, "files/keep"), GIF)
        self.assertFalse(h.get_media(other, PHOTO))
        self.assertEqual(len(list(h.directory.glob("*.media"))), 1)

    def test_ephemeral_messages_and_edited_out_attachments_are_excluded(self):
        h = self.enable()
        h.put_media(CID, PHOTO, GIF)
        revised = post(message="edited", metadata={}, file_ids=[], edit_at=12)
        self.c.updatePost(revised)
        self.c.receive("ephemeral_message", {"post": post(id="temporary")})
        self.assertIn("temporary", self.c.raw)
        self.assertEqual(h.get(CID)["posts"], [revised])
        self.assertFalse(list(h.directory.glob("*.media")))
        h.put_media(CID, PHOTO, GIF)
        self.assertFalse(h.get_media(CID, PHOTO))

    def test_late_preload_and_page_cannot_restore_a_deleted_message(self):
        h = self.enable()
        c = self.c
        c.config.settings["preload"] = True
        c._channels = [{"id": "elsewhere"}]
        c.window = Mock()
        with (
            patch("matty.preload.network_ready", return_value=True),
            patch("matty.preload.power_saver", return_value=False),
        ):
            c._preload()
        late = c.req.call_args.args[2]
        c.updatePost(post(channel_id="elsewhere", delete_at=55))
        late({"posts": {"parent": post(channel_id="elsewhere")}}, "", 200, {})
        self.assertFalse(h.path("elsewhere").exists())
        c.load()
        stale = c.req.call_args.args[2]
        c.updatePost(post(delete_at=55))
        stale({"posts": {"parent": post()}}, "", 200, {})
        self.assertFalse(h.get(CID)["posts"])
        self.assertFalse(c.raw)
        fresh = c.req.call_args.args[2]
        self.assertIsNot(fresh, stale)
        fresh({"posts": {"parent": post()}}, "", 200, {})
        h.put_media(CID, PHOTO, GIF)
        c.load()
        c.req.call_args.args[2](None, "Denied", 403, {})
        self.assertFalse(h.path(CID).exists())
        self.assertFalse(list(h.directory.glob("*.media")))

    def test_wipe_on_disable_import_forget_and_pending_logout(self):
        c = self.c
        for action in ("disable", "import", "forget", "logout"):
            with self.subTest(action=action):
                self.media.clear()
                h = self.enable()
                h.put_media(CID, MOVIE, GIF)
                pending = self.request(PHOTO)
                if action == "disable":
                    c.setting("cache", False)
                elif action == "import":
                    file = self.temp / "public.json"
                    file.write_text(json.dumps({"settings": {"cache": False}}))
                    self.chosen.paths = [file]
                    c.importSettings()
                elif action == "forget":
                    c.forget(SITE)
                else:
                    c.logout()
                    self.assertTrue(c.busy)
                pending(png(), "", 200, {})
                c._cache(CID, [post()])
                self.drain()
                self.assertIsNone(c.history)
                self.assertFalse(h.directory.parent.exists())

    def test_queued_writes_cannot_cross_delete_or_wipe_and_reenable(self):
        h = self.enable()
        jobs = []
        with patch.object(self.media, "_enqueue", side_effect=lambda job, size: jobs.append(job)):
            self.request(PHOTO)(png(), "", 200, {})
            self.request("files/inlinegif")(GIF, "", 200, {})
        self.assertEqual(len(jobs), 2)
        self.c.updatePost(post(delete_at=55))
        jobs[0]()
        self.assertFalse(list(h.directory.glob("*.media")))
        self.c.setting("cache", False)
        self.c.raw = {"parent": post()}
        self.enable()
        jobs[1]()
        self.assertFalse(list(h.directory.glob("*.media")))

    def test_default_template_demo_and_failed_wallet_are_memory_only(self):
        self.assertFalse(DEFAULTS["cache"])
        self.request(PHOTO)(png(), "", 200, {})
        c = self.c
        c.setting("remember", False)
        c.setting("cache", True)
        self.assertIsNone(c.history)
        c.config.settings["remember"] = True
        for attr in ("_template", "_demo"):
            with patch.object(c, attr, True):
                c.setting("cache", True)
                self.assertIsNone(c.history)
        self.wallet.save.assert_not_called()
        self.wallet.save.side_effect = RuntimeError
        c.setting("cache", True)
        self.assertIsNone(c.history)
        self.assertFalse(History.folder(SITE).exists())

    def test_disk_failures_preserve_display_and_remove_invalid_snapshots(self):
        h = self.enable()
        sample = png()
        with patch("matty.storage.atomic", side_effect=OSError):
            self.request(PHOTO)(sample, "", 200, {})
            self.drain()
            settle(self.media)
            self.assertTrue(self.media.image(PHOTO))
            self.assertEqual(self.media.cache[PHOTO], image_source(sample))
            self.assertFalse(list(h.directory.glob("*.media")))
            self.c.updatePost(post(delete_at=33))
        self.assertFalse(h.path(CID).exists())
        self.assertIsNone(self.c.history)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Optional test fixture generation requires ffmpeg")
    def test_only_the_decoded_frame_is_kept_and_reused(self):
        h = self.enable()
        clip = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:size=160x90:rate=5",
                "-frames:v",
                "4",
                "-c:v",
                "libvpx",
                "-threads",
                "1",
                "-f",
                "webm",
                "pipe:1",
            ],
            check=True,
            capture_output=True,
            timeout=10,
        ).stdout
        self.request(MOVIE)(clip, "", 206, {})
        deadline = time.monotonic() + 6
        while self.media.still_key and time.monotonic() < deadline:
            QTest.qWait(20)
        self.drain()
        frame = h.get_media(CID, MOVIE)
        self.assertEqual(probe(frame), ("webp", 160, 90))
        self.assertNotIn(clip, frame)
        self.assertFalse(h.get_media(CID, "files/privatevideo"))
        self.media.clear()
        self.c.req.reset_mock()
        self.media.image(MOVIE)
        self.assertEqual(self.media.cache[MOVIE], image_source(frame))
        self.c.req.assert_not_called()
