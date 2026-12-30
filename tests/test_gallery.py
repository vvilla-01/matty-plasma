"""Remote, pointer and playback interactions in the real gallery with local media."""

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QBuffer, QEvent, QIODevice, QObject, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_media import Client, oriented_jpeg, png

from matty.media import Media

QML = Path(__file__).resolve().parents[1] / "matty" / "qml"


def picture(width, height, color):
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(color)
    data = QBuffer()
    data.open(QIODevice.WriteOnly)
    image.save(data, "PNG")
    return bytes(data.data().toBase64()).decode()


class GalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = Client()
        self.media = Media(self.client)
        self.addCleanup(self.media.clear)
        self.addCleanup(self.client.api.reset)
        engine = self.engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("client", self.client)
        engine.rootContext().setContextProperty("media", self.media)
        engine.addImageProvider("matty-preview", self.media.previewProvider())
        engine.loadData(
            b"""
            import QtQuick
            import QtQuick.Controls as C
            C.ApplicationWindow {
                id: ui
                property real scale: 1
                property color accent: "blue"
                property color tint: "#224488"
                property color fg: "white"
                property bool silent: gallery.audio.muted
                property int at: gallery.moviePlayer.position
                property bool seekable: gallery.moviePlayer.seekable
                width: 850; height: 530; visible: true
                Gallery { id: gallery; workspace:"example" }
                function present(index) {
                    const files=[]
                    for (let i=0; i<15; i++) files.push({
                        id:"a"+i,name:"File "+i,mime_type: i===2 ? "video/webm":"image/png"
                    })
                    gallery.present(media.galleryFiles(files),index)
                }
            }
            """,
            QUrl.fromLocalFile(str(QML / "GalleryTest.qml")),
        )
        self.assertTrue(engine.rootObjects())
        self.win = engine.rootObjects()[0]
        self.addCleanup(self.close)
        self.win.requestActivate()
        self.gallery = self.win.findChild(QObject, "attachmentGallery")
        self.pager = self.win.findChild(QQuickItem, "galleryPager")
        self.key = lambda k: QTest.keyClick(self.win, k)

    def close(self):
        self.gallery.reset()
        self.win.hide()
        self.engine.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def until(self, condition):
        until = time.monotonic() + 4
        while not condition():
            if time.monotonic() > until:
                self.fail(f"Timed out in gallery. {self.gallery.property('problem')}")
            QTest.qWait(20)

    def photo(self, n=0):
        self.win.present(n)
        self.client.pending[-1][1](png(), "", 200, {})
        self.until(lambda: self.gallery.property("loaded"))
        QTest.qWait(40)

    def focus(self, name):
        visited = []
        for _ in range(14):
            active = self.win.activeFocusItem()
            if active and active.objectName() == name:
                return
            visited.append(active.objectName() or active.property("tip") if active else None)
            self.key(Qt.Key_Down)
        self.fail(
            f"Could not focus {name} via {visited}, overlay opacity {self.gallery.property('overlayOpacity')}"
        )

    def test_gallery_honors_all_exif_orientations_on_original_jpeg(self):
        # The encoded raster has a red left half and a blue right half.
        # Verify which half is painted at the top left after each transform.
        for orientation in range(1, 9):
            with self.subTest(orientation=orientation):
                index = orientation + 2
                self.win.present(index)
                path, reply, _ = self.client.pending[-1]
                self.assertEqual(path, f"/files/a{index}")
                reply(oriented_jpeg(orientation), "", 200, {})
                self.until(lambda: self.gallery.property("loaded"))
                QTest.qWait(300)
                page = self.gallery.property("page")
                image = page.findChild(QQuickItem, "galleryPhoto")
                width = image.property("paintedWidth")
                height = image.property("paintedHeight")
                self.assertAlmostEqual(width / height, 2 if orientation <= 4 else 0.5, places=2)
                frame = self.win.grabWindow()
                point = image.mapToScene(
                    QPointF(image.width() / 2 - width / 5, image.height() / 2 - height / 5)
                )
                pixel = frame.pixelColor((point * frame.devicePixelRatio()).toPoint())
                self.assertGreater(abs(pixel.red() - pixel.blue()), 160)
                self.assertEqual(pixel.red() > pixel.blue(), orientation in (1, 4, 5, 6))

    def test_remote_info_and_channel_buttons_keep_immersive_mode(self):
        self.photo()
        self.key(Qt.Key_Info)
        self.assertFalse(self.gallery.property("chrome") or self.pager.isVisible())
        self.key(Qt.Key_ChannelDown)
        self.assertEqual(self.gallery.property("position"), 1)
        self.assertFalse(self.gallery.property("chrome"))
        self.key(Qt.Key_ChannelDown)
        self.assertEqual(self.gallery.property("position"), 2)
        self.assertIsNotNone(self.media.fd)
        self.key(Qt.Key_ChannelUp)
        self.assertIsNone(self.media.fd)
        self.assertEqual(self.gallery.property("position"), 1)
        self.assertFalse(self.gallery.property("chrome"))
        self.key(Qt.Key_Menu)
        self.assertTrue(self.pager.isVisible())
        self.key(Qt.Key_Back)
        self.assertFalse(self.gallery.property("visible"))
        self.photo(3)
        self.assertTrue(self.gallery.property("chrome"))

    def test_remote_dot_selection_is_lazy_and_can_pass_a_video(self):
        self.photo()
        self.focus("galleryPager")
        for _ in range(18):
            self.key(Qt.Key_Right)
        self.assertEqual(self.pager.property("cursor"), 14)
        title = self.win.findChild(QQuickItem, "galleryPageTitle")
        self.assertIn("File 14", title.property("text"))
        self.assertEqual(self.pager.property("count"), 9)
        self.assertGreater(self.pager.property("first"), 0)
        self.assertIsNone(self.media.fd)
        self.assertEqual(len(self.client.pending), 1)
        self.key(Qt.Key_Left)
        self.key(Qt.Key_Select)
        self.assertEqual(self.gallery.property("position"), 13)
        self.assertEqual(self.client.pending[-1][0], "/files/a13")
        self.assertEqual(len(self.client.pending), 2)
        self.assertEqual(self.win.activeFocusItem().objectName(), "gallerySurface")

    def test_dot_click_moves_directly_without_toggling_overlays(self):
        self.photo()
        point = self.pager.mapToScene(QPointF(self.pager.width() / 2, self.pager.height() / 2)).toPoint()
        QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, point)
        QTest.qWait(500)
        self.assertEqual(self.gallery.property("position"), 4)
        self.assertTrue(self.gallery.property("chrome"))
        self.assertEqual(len(self.client.pending), 2)

    def test_swipe_commits_once_but_zoomed_drag_only_pans(self):
        self.photo()

        def drag():
            QTest.mousePress(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(520, 260))
            for x in range(500, 309, -20):
                QTest.mouseMove(self.win, QPoint(x, 260), 10)
            QTest.mouseRelease(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(300, 260))

        self.key(Qt.Key_Select)
        drag()
        self.assertLess(self.gallery.property("offsetX"), 0)
        self.assertEqual(self.gallery.property("position"), 0)
        self.key(Qt.Key_Select)
        drag()
        self.assertEqual(self.gallery.property("position"), 1)
        self.assertEqual(len(self.client.pending), 2)

    def test_no_file_name_over_the_picture_on_a_television(self):
        self.photo()
        name = self.win.findChild(QQuickItem, "galleryName")
        self.assertTrue(name.isVisible())
        self.assertEqual(name.property("text"), "")
        # The buttons beside it keep their place at the right.
        self.assertGreater(name.width(), self.win.width() / 2)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Optional video fixture generator unavailable")
    def test_a_video_that_ended_shows_its_picture_until_it_plays_again(self):
        movie = Path(self.enterContext(tempfile.TemporaryDirectory())) / "dark-end.webm"
        scenes = "color=red:s=160x90:r=10:d=1[a];color=black:s=160x90:r=10:d=0.5[b];[a][b]concat"
        command = ["ffmpeg", "-v", "error", "-filter_complex", scenes, "-c:v", "libvpx", str(movie)]
        subprocess.run(command, check=True, timeout=10)
        cover = self.win.findChild(QQuickItem, "galleryEndPicture")

        def middle():
            return self.win.grabWindow().pixelColor(self.win.width() // 2, self.win.height() // 3)

        # What the chat shows of it, in green so that no picture of the video looks like it.
        self.media._remember("files/a2/still", "data:image/png;base64," + picture(64, 36, Qt.green))
        self.win.present(2)
        self.client.pending[-1][1](movie.read_bytes(), "", 200, {})
        self.until(lambda: middle().red() > 200)
        self.assertFalse(cover.isVisible())
        self.until(lambda: cover.opacity() == 1)
        self.assertGreater(middle().green(), 200)
        self.assertTrue(self.gallery.property("chrome"))
        shades = []
        cover.visibleChanged.connect(lambda: shades.append(self.win.property("at")))
        self.key(Qt.Key_Return)
        self.assertTrue(cover.isVisible())  # Still, or its black end would flash up.
        self.until(lambda: shades)
        self.assertGreater(middle().red(), 200)
        self.until(lambda: cover.opacity() == 1)
        # Its server's pictures are gone on another one, but not this.
        self.gallery.setProperty("previewHost", self.win.contentItem())
        self.media.video_origin = 1, "channel", "post"
        self.gallery.metaObject().invokeMethod(self.gallery, "switchWorkspace")
        self.client.sessionEnded.emit()
        self.assertTrue(self.gallery.property("docked") and cover.isVisible())
        self.assertGreater(middle().green(), 200)
        self.gallery.reset()
        self.assertFalse(cover.isVisible() or self.gallery.property("poster"))

    @unittest.skipUnless(shutil.which("ffmpeg"), "Optional video fixture generator unavailable")
    def test_video_auto_hide_seek_pause_and_headset_protection(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        movie = Path(folder) / "silent.webm"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:size=160x90:rate=5",
                "-t",
                "25",
                "-c:v",
                "libvpx",
                "-threads",
                "1",
                str(movie),
            ],
            check=True,
            timeout=10,
        )
        # A previous bounded poster request could not read this container.
        self.media.no_still["files/a2/still"] = None
        self.win.present(2)
        self.client.pending[-1][1](movie.read_bytes(), "", 200, {})
        self.until(lambda: self.win.property("seekable") and self.win.property("at") > 100)
        self.until(lambda: "files/a2/still" in self.media.cache)
        self.assertNotIn("files/a2/still", self.media.no_still)
        self.assertTrue(self.media.cache["files/a2/still"].startswith("data:image/webp;base64,"))
        self.assertEqual(len(self.client.pending), 1)
        idle = self.win.findChild(QObject, "galleryVideoIdle")
        strip = self.win.findChild(QQuickItem, "galleryActionStrip")
        self.assertEqual(idle.property("interval"), 4000)
        idle.setProperty("interval", 180)
        self.until(lambda: not self.gallery.property("chrome"))
        QTest.mouseMove(self.win, QPoint(240, 190))
        QTest.mouseMove(self.win, QPoint(300, 220))
        self.until(lambda: self.gallery.property("chrome"))
        self.until(lambda: not self.gallery.property("chrome"))
        self.key(Qt.Key_MediaPause)
        self.until(lambda: self.gallery.property("chrome"))
        at = self.win.property("at")
        self.key(Qt.Key_AudioForward)
        self.until(lambda: self.win.property("at") >= at + 9500)
        self.key(Qt.Key_AudioRewind)
        self.until(lambda: self.win.property("at") < at + 1000)
        # A paused recording keeps its controls even if pause interrupted
        # the fade. A slider must not pin them once playback resumes.
        QTest.qWait(260)
        self.assertTrue(self.gallery.property("chrome") and strip.isVisible())
        self.assertEqual(strip.opacity(), 1)
        self.key(Qt.Key_MediaPlay)
        self.until(lambda: self.win.property("seekable"))
        self.focus("gallerySeek")
        self.key(Qt.Key_Right)
        self.assertTrue(self.gallery.property("chrome"))
        self.until(lambda: not strip.isVisible())
        self.assertEqual(strip.opacity(), 0)
        self.assertEqual(self.win.activeFocusItem().objectName(), "gallerySurface")
        self.focus("gallerySeek")
        self.key(Qt.Key_Down)
        self.assertEqual(self.win.activeFocusItem().objectName(), "galleryMute")
        self.until(lambda: not self.gallery.property("chrome"))
        self.assertEqual(self.win.activeFocusItem().objectName(), "gallerySurface")
        self.key(Qt.Key_Info)
        self.assertTrue(self.gallery.property("chrome"))
        self.key(Qt.Key_Info)
        self.assertFalse(self.gallery.property("chrome"))
        self.assertTrue(self.gallery.protectOutput())
        self.assertTrue(self.win.property("silent") and self.gallery.property("chrome"))
        self.key(Qt.Key_ChannelDown)
        self.assertIsNone(self.media.fd)
        self.assertTrue(self.win.property("silent"))
