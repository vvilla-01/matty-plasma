"""Local picker, disposable media and remote events. Never browse a real library."""

import base64
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.media_picker import MediaPicker, _roots
from matty.paste import encode_png


class Conversation(QObject):
    sessionEnded = Signal()
    _sending = False
    room = "one"

    def __init__(self):
        super().__init__()
        self.attachments = []

    def _paste_context(self):
        return self.room

    def _can_upload(self):
        return True

    def _upload_bytes(self, name, data):
        self.attachments.append((name, data))


class PickerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root), XDG_CACHE_HOME=str(self.root))
        )
        self.paths = [self.root / x for x in ("Photos", "Movies", "Downloads")]
        self.photos, self.movies, self.downloads = self.paths
        for path in self.paths:
            path.mkdir()
        image = QImage(660, 320, QImage.Format_RGB32)
        image.fill(Qt.blue)
        image.setText("Comment", "private tag")
        self.photo = encode_png(image)
        self.source = self.photos / "sky.png"
        self.source.write_bytes(self.photo)
        self.enterContext(patch("matty.media_picker._roots", return_value=self.paths))
        self.client = Conversation()
        self.model = MediaPicker(self.client)
        self.addCleanup(self.model.shutdown)

    def wait(self):
        self.assertTrue(self.model.pool.waitForDone(9000))
        self.app.processEvents()
        self.assertFalse(self.model.loading)

    def test_xdg_does_not_expand_a_disabled_folder_to_all_home_files(self):
        with patch(
            "matty.media_picker.QStandardPaths.writableLocation",
            side_effect=[str(Path.home()), "/tmp/outside", str(Path.home() / ".hidden")],
        ):
            self.assertEqual(_roots(), [Path.home() / d for d in ("Pictures", "Videos", "Downloads")])

    def test_recent_is_sorted_and_limited_to_local_media_and_one_album_level(self):
        album = self.movies / "Recordings"
        album.mkdir()
        (album / "a.mp4").write_bytes(b"fixture")
        (album / "inner").mkdir()
        (album / "inner" / "deep.mov").write_bytes(b"fixture")
        (self.downloads / "extra.png").write_bytes(self.photo)
        (self.photos / ".private.jpg").write_bytes(b"skip")
        (self.photos / "doc.txt").write_bytes(b"skip")
        (self.photos / "linked.jpg").symlink_to(self.source)
        (self.photos / "outside").symlink_to(self.downloads, target_is_directory=True)
        (self.photos / "hard.png").hardlink_to(self.downloads / "extra.png")
        os.mkfifo(self.photos / "pipe.jpg")
        os.utime(self.source, (100, 100))
        m = self.model
        m.begin()
        self.wait()
        self.assertEqual([x.name for x, k in m.rows], ["a.mp4", "sky.png"])
        m.toggle(0)
        m.choose(2)
        self.wait()
        m.toggle(0)
        self.wait()
        self.assertEqual(m.folder, "Recordings")
        self.assertTrue(m.data(m.index(1), m.CHOSEN))
        self.assertTrue(m.up())
        self.wait()
        self.assertFalse(m.up())
        m.choose(1)
        self.wait()
        self.assertEqual(m.rowCount(), 1)
        m.toggle(0)
        self.assertEqual(m.picked, 2)
        self.assertFalse(self.client.attachments)
        self.assertTrue(m.attach())
        self.assertEqual(self.client.attachments, [("a.mp4", b"fixture"), ("sky.png", self.photo)])
        self.assertFalse(m.attach())

    def test_changed_files_targets_and_session_end_cancel_without_uploading(self):
        m = self.model
        m.begin()
        self.wait()
        m.toggle(0)
        self.client.room = "two"
        self.assertFalse(m.attach())
        self.client.room = "one"
        self.source.write_bytes(b"modified")
        self.assertFalse(m.attach())
        self.assertIn("changed", m.message)
        self.source.unlink()
        self.source.symlink_to(self.root / "private")
        self.assertFalse(m.attach())
        m.choose(3)
        self.client.sessionEnded.emit()
        self.wait()
        self.assertFalse(m.picked or m.rows or m.attach() or self.client.attachments)

    def test_selection_accounts_for_existing_files_and_cancel_discards_thumbnails(self):
        (self.movies / "frame.png").write_bytes(self.photo)
        self.client.attachments = [None] * 9
        m = self.model
        m.begin()
        self.wait()
        m.toggle(0)
        m.toggle(1)
        self.assertIn("10", m.message)
        self.assertEqual(m.picked, 1)
        m.data(m.index(0), m.THUMB)
        self.wait()
        url = m.data(m.index(0), m.THUMB)
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))
        self.assertNotIn(b"private tag", base64.b64decode(url.split(",")[1]))
        m.data(m.index(1), m.THUMB)
        m.clear()
        self.wait()
        self.assertFalse(m.rows or m.thumbs or m.pending or m.picked)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Requires FFmpeg")
    def test_one_silent_video_frame_and_no_playlist_expansion(self):
        subprocess.run(
            [
                "/usr/bin/ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:s=640x360:r=2:d=1",
                "-c:v",
                "rawvideo",
                "-threads",
                "1",
                str(self.movies / "clip.avi"),
            ],
            env={"LC_ALL": "C"},
            check=True,
            timeout=20,
        )
        m = self.model
        m.begin()
        self.wait()
        i = next(i for i, (_, kind) in enumerate(m.rows) if kind == "video")
        m.data(m.index(i), m.THUMB)
        self.wait()
        url = m.data(m.index(i), m.THUMB)
        frame = QImage.fromData(base64.b64decode(url.split(",")[1]))
        self.assertGreater(frame.pixelColor(20, 20).red(), 220)
        self.assertEqual(frame.width(), 320)
        (self.downloads / "bad.mp4").write_bytes(b"#EXTM3U\nfile:///never-open\n")
        m.choose(3)
        self.wait()
        with patch("matty.media_picker.video_frame") as run:
            m.data(m.index(0), m.THUMB)
            self.wait()
            run.assert_not_called()

    def test_remote_select_folder_back_attach_and_restore_focus(self):
        album = self.movies / "Clips"
        album.mkdir()
        (album / "blue.png").write_bytes(self.photo)

        def probe(window, client):
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1280, 720)
            window.requestActivate()
            client.demo()
            QTest.qWait(260)

            def press(key, name="mediaControls"):
                QTest.keyClick(window, key)
                QTest.qWait(130)
                for _ in range(80):
                    # The picker takes focus once its opening animation ends.
                    if not client.mediaPicker.loading and window.activeFocusItem().objectName() == name:
                        break
                    QTest.qWait(25)
                QTest.qWait(35)
                self.assertEqual(window.activeFocusItem().objectName(), name)

            with (
                patch.object(client, "_upload_bytes") as submit,
                patch.object(client, "_can_upload", return_value=True),
            ):
                QTest.keyClick(window, Qt.Key_Select)
                QTest.qWait(130)
                for _ in range(80):
                    if not client.mediaPicker.loading:
                        break
                    QTest.qWait(25)
                QTest.qWait(35)
                press(Qt.Key_Right, "composer")
                press(Qt.Key_Left, "chat-attachButton")
                press(Qt.Key_Select)
                control = window.activeFocusItem()
                model = client.mediaPicker
                self.assertEqual(model.rowCount(), 2)
                self.assertEqual(control.property("zone"), "grid")
                press(Qt.Key_Select)
                self.assertEqual(model.picked, 1)
                press(Qt.Key_Left)
                press(Qt.Key_Down)
                press(Qt.Key_Down)
                press(Qt.Key_Select)
                self.assertEqual(model.album, 2)
                press(Qt.Key_Select)
                self.assertEqual(model.folder, "Clips")
                press(Qt.Key_Back)
                self.assertFalse(model.folder)
                submit.assert_not_called()
                press(Qt.Key_Up)
                self.assertEqual(control.property("zone"), "attach")
                press(Qt.Key_Select, "chat-attachButton")
                submit.assert_called_once()
                press(Qt.Key_Select)
                press(Qt.Key_Select)
                press(Qt.Key_Escape, "chat-attachButton")
                self.assertEqual(model.picked, 0)
                submit.assert_called_once()

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
