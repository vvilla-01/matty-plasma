"""Local privacy and file boundaries. All files and server replies are synthetic."""

import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtWidgets import QApplication

from matty.config import Config, atomic, read
from matty.media import Media
from matty.outbox import Outbox
from matty.paste import prepare, read_file
from matty.share import selection
from matty.storage import History

SITE = "https://chat.example.invalid"
GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")


class PrivateData(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                XDG_CONFIG_HOME=str(self.root / "config"),
                XDG_CACHE_HOME=str(self.root / "cache"),
            )
        )
        self.history = History(SITE, "alice", os.urandom(32).hex())

    def test_only_bounded_regular_files_can_be_imported(self):
        path = self.root / "template.json"
        os.mkfifo(path)
        with patch("os.open", side_effect=AssertionError), self.assertRaises(ValueError):
            read(path)
        path.unlink()
        for raw in (b"[" * 2000 + b"]" * 2000, b" " * 256001):
            path.write_bytes(raw)
            cfg = Config(path, template=True)
            self.assertTrue(cfg.warning)
            self.assertFalse(cfg.settings["autoConnect"])
            self.assertFalse(cfg.path.exists())

    def test_session_requires_trusted_settings_and_marker(self):
        cfg = Config()
        cfg.servers = [dict(name="Chat", url=SITE)]
        cfg.settings.update(remember=True, autoConnect=True)
        cfg.save()
        cfg.last_login(SITE)
        self.assertEqual(Config().resume_site, SITE)
        marker = self.root / "other"
        cfg.resume_file.rename(marker)
        cfg.resume_file.symlink_to(marker)
        self.assertFalse(Config().resume_sites)
        cfg.resume_file.unlink()
        marker.rename(cfg.resume_file)
        cfg.path.chmod(0o666)
        reloaded = Config()
        self.assertTrue(reloaded.warning)
        self.assertFalse(reloaded.resume_sites)

    def test_state_directory_must_be_owned_and_non_writable_by_others(self):
        cfg = Config()
        cfg.save()
        with patch("os.geteuid", return_value=os.geteuid() + 1):
            with self.assertRaises(PermissionError):
                cfg.save()
            self.assertTrue(Config().warning)
        cfg.path.parent.chmod(0o777)
        with self.assertRaises(PermissionError):
            cfg.save()
        self.assertTrue(Config().warning)

    def test_export_and_private_save_preserve_other_files_and_cleanup(self):
        path = self.root / "destination"
        path.write_bytes(b"old")
        link = self.root / "hardlink"
        link.hardlink_to(path)
        for export in (True, False):
            with self.assertRaises(FileExistsError):
                atomic(link, b"new", export=export)
        self.assertTrue(path.samefile(link))
        link.unlink()
        with patch("os.replace", side_effect=OSError), self.assertRaises(OSError):
            atomic(path, b"new")
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertEqual(path.read_bytes(), b"old")

    def test_linked_cache_root_blocks_reads_writes_and_cleanup(self):
        history = self.history
        history.put("room", [], {})
        self.assertTrue(history.get("room"))
        pending = history.directory / "pending.posts"
        pending.write_bytes(b"other")
        root = history.directory.parents[1]
        moved = self.root / "elsewhere"
        root.rename(moved)
        root.symlink_to(moved)
        self.assertFalse(history.get("room"))
        for operation in (
            lambda: history.put("room", [], {}),
            lambda: history.remove("room"),
            lambda: History.clear_outboxes(SITE),
            lambda: History.wipe(SITE),
        ):
            with self.assertRaises(PermissionError):
                operation()
        self.assertEqual(pending.read_bytes(), b"other")
        self.assertTrue(history.path("room").exists())

    def test_only_account_directories_can_have_their_outboxes_cleared(self):
        history = self.history
        history.put("room", [], {})
        pending = history.directory / "pending.posts"
        pending.write_bytes(b"remove")
        unrelated = history.directory.parent / "other" / "pending.posts"
        unrelated.parent.mkdir()
        unrelated.write_bytes(b"keep")
        History.clear_outboxes(SITE)
        self.assertFalse(pending.exists())
        self.assertEqual(unrelated.read_bytes(), b"keep")
        outside = self.root / "outside"
        history.directory.rename(outside)
        history.directory.symlink_to(outside)
        pending.write_bytes(b"protected")
        with self.assertRaises(PermissionError):
            History.clear_outboxes(SITE)
        self.assertEqual(pending.read_bytes(), b"protected")

    def test_link_to_authentic_outbox_is_not_restored(self):
        box = Outbox()
        box.attach(self.history, self.fail)
        box.add("channel", "", self.history.user, "pending", [], 1)
        original = self.root / "saved"
        box.path.rename(original)
        box.path.symlink_to(original)
        fresh = Outbox()
        warning = Mock()
        fresh.attach(self.history, warning)
        warning.assert_called_once()
        self.assertFalse(fresh.items)
        self.assertIsNone(fresh.history)
        self.assertTrue(original.exists())

    def test_cleanup_only_evicts_matty_cache_names(self):
        history = self.history
        history.put("room", [], {})
        unrelated = history.directory / "notes.enc"
        unrelated.write_bytes(b"other")
        with patch("matty.storage.CHAT_BYTES", 0):
            history.put("room", [], {})
        self.assertEqual(unrelated.read_bytes(), b"other")
        self.assertFalse(history.get("room"))

    @staticmethod
    def paste(path):
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        return prepare(mime, 0)[0][0]

    def test_clipboard_and_share_reject_hidden_and_linked_files(self):
        hidden = self.root / ".private"
        hidden.write_bytes(b"local")
        link = self.root / "alias.txt"
        link.symlink_to(hidden)
        hardlink = self.root / "notes.txt"
        hardlink.hardlink_to(hidden)
        for path in (hidden, link, hardlink, Path("/proc/self/status")):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    self.paste(path)
                with self.assertRaises(ValueError):
                    selection([path])

    def test_upload_rechecks_directory_even_when_the_selected_file_is_unchanged(self):
        folder = self.root / "documents"
        folder.mkdir()
        path = folder / "notes.txt"
        path.write_bytes(b"reviewed")
        attachment = self.paste(path)
        self.assertEqual(attachment.read(), b"reviewed")
        moved = self.root / "elsewhere"
        folder.rename(moved)
        folder.symlink_to(moved)
        with self.assertRaises(ValueError):
            attachment.read()
        with self.assertRaises(ValueError):
            read_file(path)


class RemoteGifPrivacy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_opt_out_drops_remote_handles_and_late_replies_only(self):
        client = Mock(imageProxyEnabled=True, history=None)
        client.settings = {"remoteGifs": True}
        client.api = Mock(base=SITE, demo=False, offline=False, my_id="alice")
        client.req.return_value = None
        media = Media(client)
        self.addCleanup(media.clear)
        remote = media.gifKey("https://images.example.invalid/a.gif")
        for key in ("files/abc", remote):
            media.image(key)
            client.req.call_args.args[2](GIF, "", 200, {})
        token = media.image(remote).removeprefix("movie:")
        self.assertIn(token, media.previews.reels)
        pending = media.gifKey("https://images.example.invalid/b.gif")
        media.image(pending)
        late = client.req.call_args.args[2]
        client.settings["remoteGifs"] = False
        media._preferences_changed()
        self.assertNotIn(token, media.previews.reels)
        self.assertNotIn(remote, media.cache)
        self.assertIn("files/abc", media.cache)
        client.settings["remoteGifs"] = True
        media.image(pending)
        late(GIF, "", 200, {})
        self.assertNotIn(pending, media.cache)
        self.assertIn(pending, media.pending)
