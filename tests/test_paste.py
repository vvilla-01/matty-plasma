"""Clipboard previews and one-shot uploads scoped to the original conversation."""

import base64
import gc
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from chosen import Chosen
from PySide6.QtCore import QMimeData, Qt, QUrl
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from matty.client import Client
from matty.config import Config
from matty.extras import Extras
from matty.files import desktop_files
from matty.local_files import open_chosen
from matty.network import Transport
from matty.paste import MAX_BYTES, TRANSFER, encode_png
from matty.plugin import Plugin
from matty.upload_limits import MAX_UPLOAD, MIB, effective_limit, server_limit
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
        self.chosen = Chosen(self)
        self.mime = QMimeData()
        gui = self.enterContext(patch("matty.client.QGuiApplication"))
        gui.clipboard.return_value.mimeData.return_value = self.mime
        self.image = QImage(800, 400, QImage.Format_RGB32)
        self.image.fill(Qt.red)
        self.mime.setImageData(self.image)

    def tearDown(self):
        # The next test prepares files in a worker thread. If Python collected
        # this client there, its running timers would crash the event loop.
        self.client = None
        gc.collect()

    def copy(self, *paths):
        """Copied in a file manager, which gives a key for the files."""
        self.mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
        self.mime.setData(TRANSFER[0], b"key")
        self.chosen.paths = paths

    def attach(self, path):
        self.chosen.paths = [path]
        self.client.chooseAttachments()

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
        # Text that comes with a drawing in a format that nothing here reads.
        self.mime.clear()
        self.mime.setText("words")
        self.mime.setData("image/x-emf", b"drawing")
        self.assertFalse(c.previewPaste())
        self.assertFalse(self.errors)
        c.req.assert_not_called()

    def test_files_are_reviewed_and_replacement_requires_new_confirmation(self):
        c = self.client
        paths = [self.folder / name for name in ("report.txt", 'another".txt')]
        for p in paths:
            p.write_bytes(b"approved content")
        self.mime.clear()
        self.copy(*paths)
        self.assertEqual(c.previewPaste()["names"], ["report.txt", "another_.txt"])
        c.req.assert_not_called()
        c.confirmPaste()
        self.assertEqual(c.req.call_count, 2)
        for call in c.req.call_args_list:
            self.assertIn(b"approved content", call.args[3])
        c.req.reset_mock()
        self.copy(paths[0])
        c.previewPaste()
        paths[0].write_bytes(b"other content")
        c.confirmPaste()
        self.assertIn("changed", self.errors[-1])
        c.req.assert_not_called()

    def test_named_files_have_to_be_picked_and_a_drag_uses_its_key(self):
        c = self.client
        path = self.folder / "report.txt"
        path.write_bytes(b"approved content")
        url = QUrl.fromLocalFile(str(path))
        self.mime.clear()
        self.mime.setUrls([url])
        # A program that only names files. The dialog opens in their folder.
        self.assertEqual(c.previewPaste(), {"handled": True})
        c.dropFiles("", [url])
        self.assertEqual(self.chosen.asked, [("attachments", str(self.folder))] * 2)
        c.req.assert_not_called()
        self.chosen.paths = [path]
        c.dropFiles("one-time-key\0", [url])
        self.assertEqual(self.chosen.asked[-1], ("received", "one-time-key"))
        c.req.assert_called_once()
        c.dropFiles("", [QUrl("https://example.org/a.png")])
        self.assertIn("local files", self.errors[-1])

    def test_the_key_counts_even_if_qt_cannot_tell_the_names(self):
        # Qt asks the desktop for the names by itself when there is a key. In the RPM it gets no answer.
        path = self.folder / "report.txt"
        path.write_bytes(b"approved content")
        self.mime.clear()
        self.mime.setData("text/uri-list", b"")
        self.mime.setData(TRANSFER[0], b"one-time-key")
        self.chosen.paths = [path]
        with patch.object(QMimeData, "urls", side_effect=AssertionError("This would use up the key")):
            self.assertEqual(self.client.previewPaste()["names"], ["report.txt"])
        self.assertEqual(self.chosen.asked, [("received", "one-time-key")])

    def test_one_unusable_file_does_not_cost_the_others(self):
        paths = [self.folder / name for name in ("one.txt", "broken.jpg", "three.txt")]
        for path in paths:
            path.write_bytes(b"content")
        self.chosen.paths = paths
        self.client.chooseAttachments()
        self.assertEqual(self.client.req.call_count, 2)
        self.assertEqual(len(self.errors), 1)
        self.client.req.reset_mock()
        self.chosen.paths = [paths[0], self.folder, paths[2]]
        self.client.dropFiles("one-time-key", [])
        self.assertEqual(self.client.req.call_count, 2)
        self.assertIn(self.folder.name, self.errors[-1])

    def test_dialog_result_goes_only_to_the_conversation_it_was_opened_for(self):
        c = self.client
        path = self.folder / "report.txt"
        path.write_bytes(b"approved content")
        self.chosen.paths = [path]
        finish = []
        with patch.object(
            desktop_files, "choose", side_effect=lambda kind, done, folder: finish.append(done)
        ):
            c.chooseAttachments()
        c._channelId = "elsewhere"
        finish[0]([open_chosen(path)], "")
        self.assertIn("Conversation changed", self.errors[-1])
        c._signedIn = False
        c.chooseAttachments()
        self.assertFalse(self.chosen.asked)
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
            stream.truncate(MAX_UPLOAD + 1)
        self.copy(path)
        self.assertNotIn("names", c.previewPaste())
        self.assertIn("256 MiB", self.errors[-1])
        c.req.assert_not_called()

    def finish_preparation(self):
        self.assertTrue(self.client._upload_previews.worker.waitForDone(4000))
        self.app.processEvents()

    def test_large_recording_stays_with_original_thread_and_never_sends_raw_bytes(self):
        c = self.client
        path = self.folder / "screen.avi"
        with path.open("wb") as stream:
            stream.write(b"RIFF....AVI private-recording")
            stream.truncate(140153543)
        self.copy(path)
        draft = c._attachments
        prepared = ("screen.webm", "video/webm", b"compressed")
        with patch("matty.upload_preparation.compress_recording", return_value=prepared) as encode:
            self.assertEqual(c.previewPaste()["names"], ["screen.avi"])
            encode.assert_not_called()
            c.confirmPaste()
            self.assertTrue(draft[0]["preparing"])
            c.req.assert_not_called()
            c._channelId, c._rootId, c._attachments = "elsewhere", "", []
            self.finish_preparation()
            encode.assert_called_once()
        self.assertFalse(c.attachments or self.errors)
        c.req.assert_called_once()
        _, _, done, body = c.req.call_args.args
        self.assertIn(b'name="channel_id"\r\n\r\ntown\r\n', body)
        self.assertRegex(
            body, rb'filename="[a-f0-9]{32}\.webm"\r\nContent-Type: video/webm\r\n\r\ncompressed'
        )
        self.assertNotIn(b"screen.", body)
        self.assertNotIn(b"private-recording", body)
        done({"file_infos": [{"id": "result"}]}, "", 201, {})
        self.assertEqual(draft[0]["id"], "result")
        self.assertGreater(draft[0]["saved"], 90)

    def test_failed_compression_and_file_changes_drop_pending_item(self):
        c = self.client
        path = self.folder / "screen.avi"
        path.write_bytes(b"RIFF....AVI " + bytes(1024 * 1024))

        def mutate(*args, **kwargs):
            path.write_bytes(b"changed")
            return "screen.webm", "video/webm", b"partial"

        for action in (ValueError("Could not compress"), mutate):
            with patch("matty.upload_preparation.compress_recording", side_effect=action):
                self.attach(path)
                self.finish_preparation()
                self.assertFalse(c.attachments or c._upload_previews.jobs)
                c.req.assert_not_called()
        self.assertIn("Could not compress", self.errors[0])
        self.assertIn("changed", self.errors[1])

    def test_discard_restart_and_account_logout_suppress_queued_results(self):
        c = self.client
        c._active = SimpleNamespace(serial="current")
        for action in ("remove", "session", "signout", "replace"):
            c._upload_bytes("test.txt", bytes(200000))
            self.assertTrue(c._upload_previews.worker.waitForDone(4000))
            c.accountEnded.emit("another")
            self.assertEqual(len(c.attachments), 1)
            if action == "remove":
                c.removeUpload(0)
            elif action == "session":
                c.sessionEnded.emit()
            elif action == "signout":
                c.accountEnded.emit("current")
            else:
                c.api.epoch += 1
            self.app.processEvents()
            self.assertFalse(c.attachments or c._upload_previews.jobs)
            c.req.assert_not_called()
        c._active = None

    def test_false_video_extension_does_not_raise_final_limit(self):
        path = self.folder / "screen.webm"
        with path.open("wb") as stream:
            stream.truncate(MAX_BYTES + 1)
        self.attach(path)
        self.finish_preparation()
        self.assertFalse(self.client.attachments)
        self.assertIn("metadata", self.errors[-1])
        self.client.req.assert_not_called()

    def test_server_upload_limit_and_error_source(self):
        for v in (None, 0, True, 2.5, "12mb", "-1", "1" * 40):
            self.assertIsNone(server_limit(v))
        for v in (2 * MIB, str(2 * MIB)):
            self.assertEqual(effective_limit(server_limit(v)), 2 * MIB)
        c = self.client
        c._got_config({"MaxFileSize": "1024"}, "")
        self.assertEqual(c._server_file_limit, 1024)
        with self.assertRaisesRegex(ValueError, "1 KiB"):
            c._upload_bytes("notes.txt", bytes(1025))
        c.req.assert_not_called()
        c._upload_bytes("notes.txt", bytes(1024))
        c.req.call_args.args[2](None, "large", 413, {})
        self.assertIn("HTTP 413", self.errors[-1])
        self.assertFalse(c.attachments)
        c.disconnectServer()
        self.assertIsNone(c._server_file_limit)

    def test_async_upload_rechecks_new_server_limit(self):
        c = self.client
        c._upload_bytes("notes.txt", bytes(200000))
        c._server_file_limit = 1024
        self.finish_preparation()
        self.assertIn("1 KiB", self.errors[-1])
        self.assertFalse(c.attachments)
        c.req.assert_not_called()

    def test_large_batch_preparation_respects_pending_transfer_and_cancel(self):
        c = self.client
        first = self.folder / "one.txt"
        first.write_bytes(bytes(9 * MIB))
        self.attach(first)
        c._upload_bytes("two.txt", bytes(200000))
        self.finish_preparation()
        c.req.assert_called_once()
        self.assertEqual(len(c._upload_previews.waiting), 1)
        c.removeUpload(0)
        self.finish_preparation()
        self.assertEqual(c.req.call_count, 2)
        self.assertEqual(c.attachments[0]["name"], "two.txt")
        self.assertFalse(c._upload_previews.waiting)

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
