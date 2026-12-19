"""Clipboard previews and one-shot uploads scoped to the original conversation."""

import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QMimeData, Qt, QUrl
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from matty.client import Client
from matty.config import Config
from matty.extras import Extras
from matty.network import Transport
from matty.paste import MAX_BYTES, encode_png
from matty.plugin import Plugin
from matty.voice import Voice


class PasteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = Path(folder)
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=folder))
        api = Transport()
        c = self.client = Client(Config(), api, Plugin(api), Voice(api), Extras(api))
        c._signedIn = True
        c._site, c._myId = "https://example.org", "iris"
        c._channelId, c._rootId = "town", "post1"
        c._channel = {"display_name": "Town Square"}
        c.req = Mock()
        self.errors = []
        c.feedback.connect(self.errors.append)
        self.mime = QMimeData()
        gui = self.enterContext(patch("matty.client.QGuiApplication"))
        gui.clipboard.return_value.mimeData.return_value = self.mime
        self.image = QImage(800, 400, QImage.Format_RGB32)
        self.image.fill(Qt.red)
        self.mime.setImageData(self.image)

    def test_preview_cancel_and_confirm_original_pixels_once(self):
        c = self.client
        before = set(self.folder.iterdir())
        review = c.previewPaste()
        self.assertEqual(review["destination"], "Town Square")
        self.assertTrue(review["thread"])
        self.assertEqual(review["site"], c.site)
        thumb = QImage.fromData(base64.b64decode(review["preview"].split(",")[1]))
        self.assertEqual(thumb.width(), 440)
        self.assertEqual(thumb.pixelColor(0, 0), Qt.red)
        self.assertFalse(c.attachments)
        c.cancelPaste()
        c.confirmPaste()
        c.req.assert_not_called()
        c.previewPaste()
        self.image.fill(Qt.blue)
        self.mime.setImageData(self.image)
        c.confirmPaste()
        c.confirmPaste()
        c.req.assert_called_once()
        method, path, done, body = c.req.call_args.args
        self.assertEqual((method, path), ("POST", "/files"))
        self.assertIn(b'name="channel_id"\r\n\r\ntown\r\n', body)
        self.assertIn(b"Content-Type: image/png", body)
        image = QImage.fromData(body[body.index(b"\x89PNG") :])
        self.assertEqual(image.width(), 800)
        self.assertEqual(image.pixelColor(0, 0), Qt.red)
        done({"file_infos": [{"id": "attached"}]}, "", 201, {})
        self.assertEqual(c.attachments[0]["id"], "attached")
        self.assertEqual(set(self.folder.iterdir()), before)

    def test_text_remote_links_and_encoded_image(self):
        c = self.client
        self.mime.clear()
        self.mime.setText("ordinary :wave: text")
        self.assertFalse(c.previewPaste())
        self.mime.setUrls([QUrl("https://example.org/image.png")])
        self.assertFalse(c.previewPaste())
        self.mime.clear()
        self.mime.setData("image/png", encode_png(self.image))
        self.assertTrue(c.previewPaste().get("preview"))
        c.req.assert_not_called()

    def test_files_are_reviewed_and_replacement_requires_new_confirmation(self):
        c = self.client
        paths = [self.folder / name for name in ("report.txt", 'another".txt')]
        for p in paths:
            p.write_bytes(b"approved content")
        self.mime.clear()
        self.mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
        self.assertEqual(c.previewPaste()["names"], ["report.txt", "another_.txt"])
        c.req.assert_not_called()
        c.confirmPaste()
        self.assertEqual(c.req.call_count, 2)
        for call in c.req.call_args_list:
            self.assertIn(b"approved content", call.args[3])
        c.req.reset_mock()
        self.mime.setUrls([QUrl.fromLocalFile(str(paths[0]))])
        c.previewPaste()
        paths[0].write_bytes(b"other content")
        c.confirmPaste()
        self.assertIn("changed", self.errors[-1])
        c.req.assert_not_called()

    def test_capacity_checked_at_preview_and_confirmation(self):
        c = self.client
        c._attachments = [{} for _ in range(9)]
        self.assertTrue(c.previewPaste().get("preview"))
        c._attachments.append({})
        c.confirmPaste()
        self.assertNotIn("names", c.previewPaste())
        c._attachments.clear()
        path = self.folder / "large.bin"
        with path.open("wb") as stream:
            stream.truncate(MAX_BYTES + 1)
        self.mime.setUrls([QUrl.fromLocalFile(str(path))])
        self.assertNotIn("names", c.previewPaste())
        self.assertIn("64 MiB", self.errors[-1])
        c.req.assert_not_called()

    def test_destination_changes_and_unavailable_sessions(self):
        c = self.client
        for field, value in (
            ("_channelId", "other"),
            ("_rootId", ""),
            ("_myId", "other"),
            ("_site", "https://other.invalid"),
            ("_gen", 3),
        ):
            with self.subTest(field=field):
                self.assertIn("preview", c.previewPaste())
                with patch.object(c, field, value):
                    c.confirmPaste()
        for field, value in (
            ("_signedIn", False),
            ("_demo", True),
            ("_template", True),
            ("_sending", True),
        ):
            with self.subTest(field=field), patch.object(c, field, value):
                self.assertNotIn("names", c.previewPaste())
                c.confirmPaste()
        c.previewPaste()
        c.api.reset()
        c.confirmPaste()
        c.previewPaste()
        c._reset()
        self.assertIsNone(c._paste)
        c.confirmPaste()
        c.req.assert_not_called()
