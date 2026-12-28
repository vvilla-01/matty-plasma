"""Local draft previews. No network, clipboard, personal files or audio devices."""

import base64
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QBuffer, QIODevice, QObject, Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.client import Client
from matty.config import Config
from matty.extras import Extras
from matty.network import Transport
from matty.outbox import Outbox
from matty.paste import encode_png
from matty.picture_encoding import avif_ready
from matty.plugin import Plugin
from matty.storage import History
from matty.upload_previews import picture
from matty.voice import Voice


class Reply(QObject):
    uploadProgress = Signal(int, int)

    def __init__(self, done):
        super().__init__()
        self.done = done
        self.running, self.aborted = True, False

    def complete(self, ident):
        self.running = False
        self.done({"file_infos": [{"id": ident}]}, "", 201, {})

    def isRunning(self):
        return self.running

    def abort(self):
        self.aborted = True
        self.running = False
        self.done(None, "Cancelled", 0, {})


class UploadTiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root), XDG_CACHE_HOME=str(self.root))
        )
        self.replies = []
        self.addCleanup(self.replies.clear)
        api = Transport(offline=True)
        c = self.client = Client(Config(), api, Plugin(api), Voice(api), Extras(api))
        self.addCleanup(c.disconnectServer)
        self.enterContext(patch.object(c, "req", self.submit))
        c._channelId = "room"
        c._uploads["room", ""] = c._attachments
        image = QImage(800, 400, QImage.Format_RGB32)
        image.fill(Qt.red)
        image.setText("Comment", "Synthetic private tag")
        self.image = encode_png(image)

    def submit(self, method, path, done, body, **kwargs):
        self.assertEqual((method, path), ("POST", "/files"))
        reply = Reply(done)
        self.replies.append(reply)
        return reply

    def test_preview_comes_from_clean_pixels_and_progress_is_per_attachment(self):
        c = self.client
        c._upload_bytes("picture.png", self.image)
        c._upload_bytes("notes.txt", b"sample")
        photo, document = c.attachments
        self.assertTrue(photo["preview"].startswith("data:image/webp;base64,"))
        raw = base64.b64decode(photo["preview"].split(",")[1])
        self.assertNotIn(b"Synthetic private tag", raw)
        image = QImage.fromData(raw)
        self.assertEqual(image.size().toTuple(), (192, 96))
        self.assertGreater(image.pixelColor(20, 20).red(), 240)
        self.assertFalse(document.get("preview"))
        self.assertEqual(document["size"], 6)
        self.replies[0].uploadProgress.emit(1, 4)
        self.replies[1].uploadProgress.emit(10, -1)
        self.assertEqual((photo["progress"], document["progress"]), (25, -1))
        self.replies[0].uploadProgress.emit(4, 4)
        self.assertEqual(photo["progress"], 99)
        self.replies[0].complete("image")
        self.assertEqual(photo["progress"], 100)
        self.assertEqual(photo["id"], "image")
        self.assertFalse(list(self.root.iterdir()))

    def test_removal_abort_retry_and_session_end_drop_stale_replies(self):
        c = self.client
        errors = []
        c.feedback.connect(errors.append)
        c._upload_bytes("photo.png", self.image)
        c.removeUpload(0)
        self.assertTrue(self.replies[0].aborted)
        c._upload_bytes("photo.png", self.image)
        self.replies[0].complete("stale")
        self.assertNotIn("id", c.attachments[0])
        c.disconnectServer()
        self.assertTrue(self.replies[1].aborted)
        self.replies[1].complete("stale")
        self.assertFalse(c.attachments or c._upload_previews.jobs or errors)

    @unittest.skipUnless(avif_ready(), "KDE's optional image formats are not installed")
    def test_photo_goes_as_avif_only_while_the_server_tests_it(self):
        c = self.client
        pixels = bytes(i % 256 for i in range(1600 * 3)) * 900
        image = QImage(pixels, 1600, 900, 1600 * 3, QImage.Format_RGB888)
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        self.assertTrue(image.save(buffer, "JPEG", 100))
        photo = bytes(buffer.data())

        def upload(raw=photo, name="camera.jpg"):
            c._upload_bytes(name, raw)
            self.assertTrue(c._upload_previews.worker.waitForDone(20000))
            self.app.processEvents()
            return c.attachments[-1]

        for switch, pictures, suffix in (
            (True, {}, ".jpg"),
            (True, {"types": ["image/webp"]}, ".jpg"),
            # The plugin has the test on, but it can't reach Mattermost's previews.
            (True, {"types": ["image/webp"], "avif": True}, ".jpg"),
            (True, {"photos": ["image/webp"]}, ".webp"),
            (False, {"photos": ["image/webp"], "avif": True}, ".webp"),
            (True, {"photos": ["image/webp"], "avif": True}, ".avif"),
        ):
            with self.subTest(switch=switch, pictures=pictures):
                c.config.settings["avifPhotos"] = switch
                c.plugin._snapshot = {"pictures": pictures}
                self.assertTrue(upload()["name"].endswith(suffix))
                self.assertFalse(c.avifResult)
        # The sizes appear once the server has the photo.
        self.replies[-1].complete("photo")
        self.assertRegex(
            c.avifResult,
            r"^Last photo made both ways: \d+ KiB as WebP, \d+ KiB as AVIF \(\d+% (smaller|larger)\), "
            r"\d+\.\d s (longer|less) to make\.$",
        )
        self.assertNotIn("avif", c.attachments[-1])
        self.assertTrue(upload(self.image, "screen.png")["name"].endswith(".png"))

    def test_document_and_playlist_never_enter_a_decoder(self):
        c = self.client
        self.assertFalse(picture(b"<svg></svg>"))
        with patch("matty.upload_previews.decoder.video_frame") as decoder:
            with self.assertRaisesRegex(ValueError, "metadata"):
                c._upload_bytes("video.webm", b"#EXTM3U\nhttps://example.invalid/stream")
            c._upload_bytes("notes.txt", b"local")
            QTest.qWait(20)
            decoder.assert_not_called()
        self.assertEqual(c.attachments[0]["name"], "notes.txt")
        self.assertFalse(c.attachments[0].get("preview"))
        self.replies[0].complete("../invalid")
        self.assertFalse(c.attachments)

    def test_encrypted_outbox_contains_only_server_id_and_name(self):
        c = self.client
        c._upload_bytes("photo.png", self.image)
        self.replies[0].complete("uploaded")
        history = History("https://chat.invalid", "alice", os.urandom(32).hex())
        box = Outbox()
        box.attach(history, self.fail)
        box.add("room", "", "alice", "text", c.attachments, 1)
        rows = json.loads(history._read(box.path, box.context, 1024 * 1024))
        name = c.attachments[0]["name"]
        self.assertRegex(name, r"^[a-f0-9]{32}\.png$")
        self.assertEqual(rows[0]["uploads"], [{"id": "uploaded", "name": name}])

    @unittest.skipUnless(shutil.which("ffmpeg"), "Optional video fixture generator requires ffmpeg")
    def test_video_frame_stays_with_original_draft_and_cancel_stops_decoder(self):
        video = subprocess.run(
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
        c = self.client
        c._upload_bytes("synthetic.webm", video)
        self.assertTrue(c._upload_previews.worker.waitForDone(10000))
        self.app.processEvents()
        self.replies[-1].complete("file")
        original = c.attachments[0]
        c._channelId = "another"
        c._attachments = c._uploads["another", ""] = []
        for _ in range(250):
            if original.get("preview"):
                break
            QTest.qWait(20)
        self.assertTrue(original.get("preview"))
        frame = QImage.fromData(base64.b64decode(original["preview"].split(",")[1]))
        self.assertGreater(frame.pixelColor(20, 20).red(), 220)
        self.assertFalse(c.attachments or c._upload_previews.jobs)
        c._upload_bytes("again.webm", video)
        self.assertTrue(c._upload_previews.worker.waitForDone(10000))
        self.app.processEvents()
        c._upload_previews._next_frame()
        self.assertIsNotNone(c._upload_previews.decoding)
        c.removeUpload(0)
        self.assertTrue(self.replies[-1].aborted)
        self.assertIsNone(c._upload_previews.decoding)
        self.assertFalse(c._upload_previews.jobs)

    def test_tv_strip_navigation_progress_and_last_removal_restore_composer_focus(self):
        def probe(window, client):
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1280, 720)
            window.requestActivate()
            client.demo()
            QTest.qWait(260)

            def press(key, name=""):
                QTest.keyClick(window, key)
                QTest.qWait(100)
                if name:
                    self.assertEqual(window.activeFocusItem().objectName(), name)

            press(Qt.Key_Select)
            press(Qt.Key_Right, "composer")
            with patch.object(client, "req", self.submit):
                client._upload_bytes("photo.png", self.image)
                client._upload_bytes("notes.txt", b"note")
            QTest.qWait(70)
            press(Qt.Key_Up, "removeUpload0")
            button = window.activeFocusItem()
            self.replies[0].uploadProgress.emit(50, 100)
            QTest.qWait(30)
            self.assertEqual(button, window.activeFocusItem())
            self.assertRegex(button.property("tip"), r"[0-9a-f]{32}\.png")
            press(Qt.Key_Right, "removeUpload1")
            press(Qt.Key_Down, "composer")
            press(Qt.Key_Up, "removeUpload1")
            press(Qt.Key_Select, "removeUpload0")
            self.assertTrue(self.replies[1].aborted)
            self.replies[0].complete("image")
            self.assertIn("Remove", window.activeFocusItem().property("tip"))
            press(Qt.Key_Select, "composer")
            self.assertFalse(client.attachments)
            with patch.object(client, "req", self.submit):
                client._upload_bytes("notes.txt", b"note")
            QTest.qWait(50)
            press(Qt.Key_Up, "removeUpload0")
            self.replies[-1].complete("../invalid")
            QTest.qWait(50)
            self.assertEqual(window.activeFocusItem().objectName(), "composer")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
