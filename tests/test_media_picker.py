"""Local picker, disposable media and remote events. Never browse a real library."""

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
from chosen import Chosen
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty import files_picker
from matty.__main__ import _window
from matty.config import Config
from matty.media_picker import MediaPicker, _roots
from matty.paste import encode_png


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
        self.model = MediaPicker()
        self.attached = []
        self.model.attached.connect(lambda items: self.attached.append([item.name for item in items]))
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
        self.assertFalse(self.attached)
        self.assertTrue(m.attach())
        self.assertEqual(self.attached, [["a.mp4", "sky.png"]])

    def test_changed_files_are_not_attached(self):
        m = self.model
        m.begin()
        self.wait()
        self.assertFalse(m.attach())
        m.toggle(0)
        self.source.write_bytes(b"modified")
        self.assertFalse(m.attach())
        self.assertIn("changed", m.message)
        self.source.unlink()
        self.source.symlink_to(self.root / "private")
        self.assertFalse(m.attach())
        m.choose(3)
        m.clear()
        self.wait()
        self.assertFalse(m.picked or m.rows or m.attach() or self.attached)

    def test_selection_accounts_for_existing_files_and_cancel_discards_thumbnails(self):
        (self.movies / "frame.png").write_bytes(self.photo)
        m = self.model
        m.taken = 9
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

    def test_the_button_asks_the_helper_and_takes_the_focus_back(self):
        chosen = Chosen(self)

        def probe(window, client):
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1280, 720)
            window.requestActivate()
            client.demo()
            QTest.qWait(260)
            for key in (Qt.Key_Select, Qt.Key_Right, Qt.Key_Left):
                QTest.keyClick(window, key)
                QTest.qWait(200)
            self.assertEqual(window.activeFocusItem().objectName(), "chat-attachButton")
            with (
                patch.object(client, "_upload_bytes") as submit,
                patch.object(client, "_can_upload", return_value=True),
            ):
                chosen.paths = [self.source]
                QTest.keyClick(window, Qt.Key_Select)
                QTest.qWait(60)
                submit.assert_called_once()
                self.assertEqual(submit.call_args.args[0], "sky.png")
                self.assertEqual(chosen.asked, [("pick", 0)])
                # "Other files" leads to the desktop's dialog.
                chosen.paths = []
                QTest.keyClick(window, Qt.Key_Select)
                QTest.qWait(60)
                self.assertEqual(chosen.asked[1:], [("pick", 0), ("attachments", "")])
                submit.assert_called_once()
            self.assertEqual(window.activeFocusItem().objectName(), "chat-attachButton")
            submitted = chosen.styles[0]
            self.assertEqual(files_picker.style(submitted)["scale"], window.property("scale"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def run_picker(self, probe, taken=0):
        colors = dict.fromkeys(files_picker.COLORS, "#ff102030")
        order = json.dumps({"style": {"scale": 1.2, **colors}, "taken": taken})

        def opened(window, model):
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1280, 720)
            window.requestActivate()

            def press(key):
                QTest.keyClick(window, key)
                QTest.qWait(60)
                settled()

            def settled():
                for _ in range(120):
                    focus = window.activeFocusItem()
                    if not model.loading and focus and focus.objectName() == "mediaControls":
                        return
                    QTest.qWait(25)
                self.fail("The picker did not take the focus.")

            settled()
            probe(window, model, press)

        return files_picker.run(self.app, order, opened)

    def test_remote_select_folder_back_and_attach(self):
        album = self.movies / "Clips"
        album.mkdir()
        (album / "blue.png").write_bytes(self.photo)

        def probe(window, model, press):
            control = window.activeFocusItem()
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
            press(Qt.Key_Up)
            self.assertEqual(control.property("zone"), "attach")
            QTest.keyClick(window, Qt.Key_Select)
            QTest.qWait(300)

        result = self.run_picker(probe)
        self.assertEqual([Path(path).name for path, _ in result["files"]], ["blue.png"])
        self.assertFalse(result["other"])

    def test_infrared_keys_that_qt_does_not_know(self):
        def raw(window, scan, symbol):
            for edge in (QEvent.KeyPress, QEvent.KeyRelease):
                event = QKeyEvent(edge, Qt.Key_unknown, Qt.NoModifier, scan, symbol, 0)
                self.app.sendEvent(window, event)
            QTest.qWait(60)

        def probe(window, model, press):
            raw(window, 360, 0x10081160)
            self.assertEqual(model.picked, 1)
            raw(window, 360, 0x10081160)
            self.assertEqual(model.picked, 0)
            raw(window, 182, 0)
            QTest.qWait(300)
            self.assertTrue(window.property("finished"))

        self.assertEqual(self.run_picker(probe), {"files": [], "other": False})

    def test_back_attaches_nothing_and_other_files_asks_for_the_dialog(self):
        def leave(window, model, press):
            press(Qt.Key_Select)
            press(Qt.Key_Left)
            QTest.keyClick(window, Qt.Key_Escape)
            QTest.qWait(300)

        def others(window, model, press):
            press(Qt.Key_Left)
            for _ in range(4):
                press(Qt.Key_Down)
            QTest.keyClick(window, Qt.Key_Select)
            QTest.qWait(300)

        self.assertEqual(self.run_picker(leave), {"files": [], "other": False})
        self.assertEqual(self.run_picker(others), {"files": [], "other": True})

    def test_only_colors_and_a_size_come_from_the_application(self):
        good = {"scale": 1.0, **dict.fromkeys(files_picker.COLORS, "#80123456")}
        self.assertEqual(files_picker.style(good)["bg"], "#123456")
        for change in (
            {"scale": 0},
            {"scale": float("nan")},
            {"fg": "red"},
            {"fg": "image://x/y"},
            {"bg": 3},
        ):
            with self.assertRaises((ValueError, TypeError)):
                files_picker.style(good | change)
