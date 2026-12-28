"""Authenticated attachments, gallery controls, cancellation and session isolation."""

import base64
import os
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from decoding import settle
from PySide6.QtCore import Property, QBuffer, QEvent, QIODevice, QObject, Qt, QUrl, Signal
from PySide6.QtGui import QImage, QPainter
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.media import (
    INDEX_LIMIT,
    STILL_LIMIT,
    VIDEO_LIMIT,
    Media,
    _mp4_index,
    filename,
    image_source,
    video_format,
)
from matty.network import Transport
from matty.storage import IMAGE_LIMIT
from matty.whep import SoftwareVideoFrame  # noqa: F401 - registers the software video output with QML


def png():
    image = QImage(40, 30, QImage.Format_RGB32)
    image.fill(Qt.blue)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    assert image.save(buffer, "PNG")
    return bytes(buffer.data())


def oriented_jpeg(orientation, width=160):
    image = QImage(width, width // 2, QImage.Format_RGB32)
    image.fill(Qt.red)
    with QPainter(image) as painter:
        painter.fillRect(width // 2, 0, width // 2, width // 2, Qt.blue)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    assert image.save(buffer, "JPEG", 92)
    raw = bytes(buffer.data())
    exif = b"Exif\0\0" + struct.pack("<2sHIHHHIHHI", b"II", 42, 8, 1, 0x112, 3, 1, orientation, 0, 0)
    return raw[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + raw[2:]


class Client(QObject):
    sessionEnded = Signal()
    bigscreen = Property(bool, lambda self: True, constant=True)

    def __init__(self):
        super().__init__()
        self.api = Transport()
        self.api.my_id = "me"
        self.pending = []

    def req(self, method, path, callback, **kw):
        if self.api.base:
            return self.api.request(method, "/api/v4" + path, callback, **kw)
        self.pending.append((path, callback, kw))


class MediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = Client()
        self.media = Media(self.client)
        self.addCleanup(self.media.clear)
        self.addCleanup(self.client.api.reset)

    def until(self, condition):
        until = time.monotonic() + 6
        while not condition():
            if time.monotonic() > until:
                self.fail("Timed out waiting for media")
            QTest.qWait(20)

    def test_gallery_order_miniature_and_safe_filename(self):
        sample = png()
        mini = base64.b64encode(sample).decode()
        files = [
            dict(id="doc", mime_type="text/plain"),
            dict(id="a", mime_type="image/gif", width=400, height=300, mini_preview=mini),
            dict(id="b", mime_type="video/mp4", name="../bad\u202ename.mp4"),
            dict(id="../elsewhere", mime_type="video/mp4"),
            dict(id="c", mime_type="video/webm", has_preview_image=True),
        ]
        rows = self.media.galleryFiles(files)
        self.assertEqual([r["preview"] for r in rows], ["files/a", "files/b/still", "files/c/preview"])
        self.assertEqual(rows[0]["aspect"], 4 / 3)
        self.assertTrue(rows[0]["hasDimensions"])
        self.assertFalse(rows[1]["hasDimensions"])
        self.assertEqual(rows[1]["aspect"], 16 / 9)
        self.assertEqual(rows[0]["miniature"], "mini/a")
        self.assertEqual(self.media.miniatures["mini/a"], image_source(sample))
        self.assertFalse(rows[1]["miniature"] or self.media.image("mini/b"))
        self.assertFalse(self.media.image("mini/a"))
        settle(self.media)
        self.assertTrue(self.media.image("mini/a").startswith("image://matty-preview/"))
        self.assertFalse(image_source(sample, pixels=10))
        self.assertFalse(image_source(b"<svg/>"))
        self.assertEqual(rows[1]["name"], "_bad_name.mp4")
        self.assertEqual(filename(files[2]["name"]), rows[1]["name"])
        self.assertEqual(filename(".."), "Attachment")

    def test_clear_disregards_late_callbacks_and_same_id(self):
        m = self.media
        m.image("files/x")
        m.image("files/x")
        m.image("files/v/still")
        m.play("movie")
        self.assertEqual(len(self.client.pending), 3)
        img, probe, movie = self.client.pending
        self.client.sessionEnded.emit()
        self.assertIsNone(m.fd)
        self.assertFalse(m.pending)
        m.image("files/x")
        m.image("files/v/still")
        img[1](png(), "", 200, {})
        probe[1](b"old reply", "", 206, {})
        movie[1](b"\x00\x00\x00\x18ftypisom", "", 200, {})
        self.assertFalse(m.cache)
        self.assertEqual(m.pending, {"files/x"})
        self.assertEqual(m.still_key, "files/v/still")
        self.assertIsNone(m.fd)
        self.client.pending[3][1](png(), "", 200, {})
        settle(m)
        self.assertTrue(m.image("files/x"))
        self.client.sessionEnded.emit()
        self.assertFalse(m.cache)

    def test_chat_preview_reuse_eviction_and_session_isolation(self):
        engine = QQmlApplicationEngine()
        provider = self.media.previewProvider()
        engine.addImageProvider("matty-preview", provider)
        engine.rootContext().setContextProperty("client", self.client)
        engine.rootContext().setContextProperty("media", self.media)
        engine.loadData(
            b"""
            import QtQuick
            Item {
                id: ui
                property real scale: 1
                property color accent: "blue"
                property color panel: "black"
                property color fg: "white"
                property color subtle: "gray"
                property var files: []
                property var kept
                function save() { kept = strip.itemAt(0) }
                function reused() { return kept === strip.itemAt(0) }
                function aspect() { return strip.itemAt(0)?.aspect ?? 0 }
                GalleryStrip { id: strip; width: 360; files: ui.files; inView: true }
            }
            """,
            QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "matty/qml/PreviewTest.qml")),
        )
        self.assertTrue(engine.rootObjects())
        root = engine.rootObjects()[0]

        def display(name):
            root.setProperty(
                "files",
                self.media.galleryFiles(
                    [dict(id=name, name=name, mime_type="image/jpeg", width=3000, height=1500)]
                ),
            )

        def preview(name):
            return f"files/{name}/preview"

        def load(name):
            display(name)
            path, respond, _ = self.client.pending[-1]
            self.assertEqual(path, "/" + preview(name))
            respond(oriented_jpeg(6, 3000), "", 200, {})
            self.until(lambda: root.aspect() == 0.5 and self.media.decodedPreview(preview(name)))

        try:
            with patch.dict("matty.pictures.BUDGETS", chat=3 * 1024**2):
                load("one")
                token = provider.tokens[preview("one")]
                self.assertEqual(provider.pixels["chat"][token].size().toTuple(), (540, 1080))
                self.assertGreater(provider.used["chat"], 0)
                root.save()
                display("one")
                self.assertTrue(root.reused())
                # Simulate Qt pooling and later recreating this group of images.
                for _ in range(12):
                    root.setProperty("files", [])
                    display("one")
                    self.assertEqual(root.aspect(), 0.5)
                self.assertEqual(len(self.client.pending), 1)
                load("two")
                self.assertNotIn(token, provider.pixels["chat"])
                self.assertLessEqual(provider.used["chat"], 3 * 1024**2)
                display("one")
                # Correct shape is available before the background decode.
                self.assertEqual(root.aspect(), 0.5)
                self.until(lambda: self.media.decodedPreview(preview("one")))
                self.assertEqual(len(self.client.pending), 2)
                self.client.sessionEnded.emit()
                self.assertFalse(provider.sources or any(provider.pixels.values()) or provider.aspects)
                self.assertFalse(any(provider.used.values()))
                self.assertTrue(provider.requestImage(token, None, None).isNull())
                root.setProperty("files", [])
                load("one")
                self.assertNotEqual(token, provider.tokens[preview("one")])
                self.assertEqual(len(self.client.pending), 3)
        finally:
            engine.deleteLater()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_hot_thumbnails_survive_large_attachments_and_evict_in_usage_order(self):
        sample = png()
        source = image_source(sample)
        size = len(source)
        with patch("matty.media.IMAGE_BUDGETS", (size, size * 2)):
            for key in ("users/user/image?_=1", "files/pic/preview", "files/large", "files/bigger"):
                self.media.image(key)
                self.client.pending[-1][1](sample, "", 200, {})
            self.assertNotIn("files/large", self.media.cache)
            self.assertEqual(self.media.cache["users/user/image?_=1"], source)
            settle(self.media)
            self.assertTrue(self.media.image("users/user/image?_=1"))
            self.media.image("emoji/custom/image")
            self.client.pending[-1][1](sample, "", 200, {})
            self.assertNotIn("files/pic/preview", self.media.cache)
            self.assertTrue(self.media.image("users/user/image?_=1"))
            self.assertEqual(len(self.client.pending), 5)
        self.client.sessionEnded.emit()
        self.assertFalse(self.media.cache)
        self.assertFalse(self.media.image("users/user/image?_=1"))
        self.assertEqual(len(self.client.pending), 6)

    def test_playback_cancel_oversize_and_invalid_bytes(self):
        m = self.media
        played = []
        errors = []
        m.video.connect(played.append)
        m.videoFailed.connect(errors.append)
        m.play("../notafile")
        m.play("big", VIDEO_LIMIT + 1)
        self.assertEqual(len(errors), 2)
        self.assertFalse(self.client.pending)
        m.play("first")
        m.play("second")
        self.client.pending[0][1](b"\x00\x00\x00\x18ftypisom", "", 200, {})
        self.assertFalse(played)
        self.client.pending[1][1](b"#EXTM3U\nhttps://example.org/", "", 200, {})
        self.assertIsNone(m.fd)
        self.assertFalse(played)
        self.assertEqual(len(errors), 3)
        self.assertFalse(video_format(b"RIFF....WEBP"))

    def test_still_budget_queue_and_failed_probe(self):
        m = self.media
        for key in ["files/a/still", "files/b/still", "files/a/still"]:
            self.assertFalse(m.image(key))
        self.assertEqual(len(self.client.pending), 1)
        path, done, kw = self.client.pending[0]
        self.assertEqual(path, "/files/a")
        self.assertEqual(kw["headers"]["Range"], f"bytes=0-{STILL_LIMIT - 1}")
        done(b"invalid video", "", 206, {})
        self.assertEqual(self.client.pending[1][0], "/files/b")
        self.client.pending[1][1](None, "Server busy", 503, {})
        m.image("files/a/still")
        m.image("files/b/still")
        self.assertEqual([r[0] for r in self.client.pending], ["/files/a", "/files/b", "/files/b"])

    def test_video_tile_recovers_missing_server_preview(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("client", self.client)
        engine.addImageProvider("matty-preview", self.media.previewProvider())
        engine.rootContext().setContextProperty("media", self.media)
        qml = Path(__file__).resolve().parents[1] / "matty/qml/TileHarness.qml"
        engine.loadData(
            b"""
            import QtQuick
            Item {
                id: ui
                property real scale: 1
                property color accent: "blue"
                property color panel: "black"
                property color fg: "white"
                property color subtle: "gray"
                GalleryTile {
                    width: 180; height: 110
                    file: media.galleryFiles([{id:"a", name:"A", mime_type:"video/mp4",has_preview_image:true}])[0]
                }
            }
            """,
            QUrl.fromLocalFile(str(qml)),
        )
        self.assertTrue(engine.rootObjects())
        try:
            self.assertEqual(self.client.pending[0][0], "/files/a/preview")
            self.client.pending[0][1](None, "Unavailable", 404, {})
            self.assertEqual(self.client.pending[1][0], "/files/a")
            self.assertEqual(self.media.still_key, "files/a/still")
            self.assertEqual(self.client.pending[1][2]["headers"]["Range"], f"bytes=0-{STILL_LIMIT - 1}")
        finally:
            engine.deleteLater()
            self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_a_picture_the_server_cannot_draw_is_loaded_itself_once(self):
        m = self.media

        def tile(ident, mime="image/webp", **file):
            [row] = m.galleryFiles([dict(id=ident, name=ident, mime_type=mime, size=5000) | file])
            self.assertFalse(m.image(row["preview"]))
            return row["preview"]

        def refuse(status=400):
            self.client.pending[-1][1](None, "No preview", status, {})

        key = tile("a")
        self.assertEqual(self.client.pending[-1][0], "/files/a/preview")
        refuse()
        path, respond, options = self.client.pending[-1]
        self.assertEqual(path, "/files/a")
        self.assertTrue(options["raw"] and options["media"])
        respond(png(), "", 200, {})
        self.until(lambda: m.image(key))
        self.assertEqual(len(self.client.pending), 2)
        # The original is no better: say so, and don't ask in circles.
        tile("b")
        refuse()
        refuse()
        self.assertEqual(len(self.client.pending), 4)
        others = (
            dict(has_preview_image=True),
            dict(size=IMAGE_LIMIT + 1),
            dict(size=0),
            dict(mime="image/heic"),
            dict(mime="image/svg+xml"),
        )
        for number, file in enumerate(others):
            with self.subTest(file=file):
                tile(f"other{number}", **file)
                count = len(self.client.pending)
                refuse()
                self.assertEqual(len(self.client.pending), count)
        tile("c")
        refuse(404)
        self.assertEqual(self.client.pending[-1][0], "/files/c/preview")
        # Another session's answer starts nothing.
        tile("d")
        self.client.sessionEnded.emit()
        count = len(self.client.pending)
        refuse()
        self.assertEqual(len(self.client.pending), count)
        self.assertFalse(m.unpreviewed)

    def test_scrolling_prefers_recent_and_revisited_tiles_with_a_bounded_queue(self):
        for i in range(50):
            self.media.image(f"files/tile{i}/still")
        self.assertEqual(len(self.media.stills), 32)
        self.assertEqual(len(self.client.pending), 1)
        self.media.image("files/tile30/still")
        self.client.pending[0][1](None, "Not found", 404, {})
        self.assertEqual(self.client.pending[1][0], "/files/tile30")
        self.client.pending[1][1](None, "Not found", 404, {})
        self.assertEqual(self.client.pending[2][0], "/files/tile49")

    def test_mp4_tail_limits_range_validation_and_stale_session(self):
        data = b"\x00\x00\x00\x0cftypisom" + STILL_LIMIT.to_bytes(4) + b"mdat"
        offset = 12 + STILL_LIMIT
        size = offset + 10
        head = f"bytes 0-{len(data) - 1}/"
        self.assertEqual(_mp4_index(data, head + str(size)), (offset, size))
        for bad in ("", "bytes 1-19/500", head + str(offset + INDEX_LIMIT + 1), head + str(offset)):
            self.assertIsNone(_mp4_index(data, bad))
        for stale in (False, True):
            self.media.image("files/movie/still")
            self.client.pending[-1][1](data, "", 206, {"content-range": head + str(size)})
            path, respond, options = self.client.pending[-1]
            self.assertEqual(path, "/files/movie")
            self.assertEqual(options["headers"]["Range"], f"bytes={offset}-{size - 1}")
            if stale:
                self.client.sessionEnded.emit()
                self.media.image("files/movie/still")
            respond(
                b"0123456789",
                "",
                206,
                {"content-range": f"bytes {offset if stale else 0}-{size - 1}/{size}"},
            )
            self.assertIsNone(self.media._decoding)
            self.assertEqual(bool(self.media.still_key), stale)
            self.assertFalse(self.media.cache)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Optional test fixture generation requires ffmpeg")
    def test_mp4_trailing_index_decodes_without_fetching_the_middle(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "tail.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:size=160x90:rate=5",
                "-frames:v",
                "8",
                "-c:v",
                "libvpx-vp9",
                "-threads",
                "1",
                str(path),
            ],
            check=True,
            timeout=10,
        )
        clip = path.read_bytes()
        start, end = clip.index(b"mdat") - 4, clip.index(b"moov") - 4
        self.assertEqual(int.from_bytes(clip[start : start + 4]), end - start)
        # Inflate the media box without changing any of its sample offsets.
        offset = 3 * STILL_LIMIT
        head = (clip[:start] + (offset - start).to_bytes(4) + clip[start + 4 : end]).ljust(
            STILL_LIMIT, b"\0"
        )
        tail = clip[end:]
        size = offset + len(tail)
        key = "files/movie/still"
        self.media.image(key)
        self.client.pending[0][1](head, "", 206, {"content-range": f"bytes 0-{len(head) - 1}/{size}"})
        _, respond, options = self.client.pending[1]
        self.assertEqual(options["headers"]["Range"], f"bytes={offset}-{size - 1}")
        respond(tail, "", 206, {"content-range": f"bytes {offset}-{size - 1}/{size}"})
        self.until(lambda: not self.media.still_key)
        self.assertTrue(self.media.cache[key].startswith("data:image/webp;base64,"))
        self.assertEqual(len(self.client.pending), 2)

    def test_loopback_incremental_and_oversize(self):
        """Test the real transport. An ignored Range with a huge Content-Length must abort early."""
        server = QTcpServer()
        self.assertTrue(server.listen(QHostAddress.SpecialAddress.LocalHost, 0))
        self.addCleanup(server.close)
        self.client.api.base = f"http://127.0.0.1:{server.serverPort()}"
        self.client.api.token = "session"
        sent = b"\x00\x00\x00\x18ftypisom" + b"x" * (STILL_LIMIT + 52)
        requests = []

        def answer(socket):
            if b"\r\n\r\n" not in bytes(socket.peek(socket.bytesAvailable())):
                return
            request = bytes(socket.readAll()).lower()
            requests.append(request)
            probe = b"range:" in request
            socket.write(f"HTTP/1.1 200 OK\r\nContent-Length: {len(sent)}\r\n\r\n".encode())
            if not probe:
                socket.write(sent)
                socket.disconnectFromHost()
            socket.flush()

        def accepted():
            socket = server.nextPendingConnection()
            socket.readyRead.connect(lambda: answer(socket))
            answer(socket)

        server.newConnection.connect(accepted)
        m = self.media
        m.image("files/v/still")
        self.until(lambda: not m.still_key)
        self.assertIn("files/v/still", m.no_still)
        played = []
        m.video.connect(played.append)
        m.play("v")
        self.until(lambda: played)
        self.assertEqual(len(requests), 2)
        self.assertTrue(all(b"authorization: bearer session" in r for r in requests))
        self.assertIn(b"range: bytes=0-", requests[0])
        self.assertNotIn(b"range:", requests[1])
        self.assertEqual(os.pread(played[0], len(sent) + 1, 0), sent)
        m.closeVideo()
        self.assertIsNone(m.fd)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Optional test fixture generation requires ffmpeg")
    def test_webm_still(self):
        data = subprocess.run(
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
        key = "files/movie/still"
        self.media.image(key)
        self.client.pending[0][1](data, "", 206, {})
        self.until(lambda: not self.media.still_key)
        self.assertTrue(self.media.cache[key].startswith("data:image/webp;base64,"))
        self.assertEqual(len(self.client.pending), 1)
        self.assertIsNone(self.media._decoding)

    def test_gallery_remote_keyboard_and_cleanup(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("client", self.client)
        engine.addImageProvider("matty-preview", self.media.previewProvider())
        engine.rootContext().setContextProperty("media", self.media)
        qml = Path(__file__).resolve().parents[1] / "matty/qml/MediaHarness.qml"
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
                property string saved: ""
                property bool silent: gallery.audio.muted
                width: 720; height: 480; visible: true
                Gallery { id: gallery; onSaveRequested: file=>ui.saved=file.id }
                Component.onCompleted: gallery.present(media.galleryFiles([
                    {id:"a", name:"A", mime_type:"image/png"},
                    {id:"b", name:"B", mime_type:"video/mp4"},
                    {id:"c", name:"C", mime_type:"image/png"}
                ]), 0)
            }
        """,
            QUrl.fromLocalFile(str(qml)),
        )
        self.assertTrue(engine.rootObjects())
        win = engine.rootObjects()[0]
        try:
            win.requestActivate()
            gallery = win.findChild(QObject, "attachmentGallery")
            self.assertFalse(gallery.protectOutput())
            self.client.pending[0][1](png(), "", 200, {})
            self.until(lambda: gallery.property("loaded"))
            QTest.keyClick(win, Qt.Key_Select)
            self.assertEqual(gallery.property("zoom"), 2)
            QTest.keyClick(win, Qt.Key_Right)
            self.assertEqual(gallery.property("position"), 0)
            QTest.keyClick(win, Qt.Key_Select)
            QTest.keyClick(win, Qt.Key_Right)
            self.assertEqual(gallery.property("position"), 1)
            self.assertIsNotNone(self.media.fd)
            gallery.setProperty("chrome", False)
            self.assertTrue(gallery.protectOutput())
            self.assertTrue(gallery.property("chrome"))
            self.assertFalse(gallery.protectOutput())
            self.assertTrue(win.property("silent"))
            QTest.keyClick(win, Qt.Key_Right)
            self.assertIsNone(self.media.fd)
            self.assertEqual(gallery.property("position"), 2)
            self.client.pending[-1][1](png(), "", 200, {})
            self.until(lambda: gallery.property("loaded"))
            QTest.keyClick(win, Qt.Key_Down)
            QTest.keyClick(win, Qt.Key_Select)
            self.assertEqual(win.property("saved"), "c")
            QTest.keyClick(win, Qt.Key_Back)
            self.until(lambda: not gallery.property("visible"))
            self.assertEqual(gallery.property("position"), -1)
        finally:
            win.hide()
            engine.deleteLater()
            self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
