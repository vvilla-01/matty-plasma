"""Playback lifecycle, visibility and input. No network or audio devices are required."""

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QObject, QPoint, Qt, QUrl
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QVideoFrame
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.network import Transport
from matty.pictures import PreviewProvider
from matty.plugin import BASE, CLIPS, Plugin

QML = Path(__file__).resolve().parents[1] / "matty" / "qml"
ACCESS = dict(access="linked", contract=4, configured=True, version="4.7.0")


class PlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Transport(offline=True)
        self.api.request = Mock()
        self.plugin = Plugin(self.api)
        self.player = self.plugin.player
        self.plugin.refresh()
        self.api.request.call_args.args[2](ACCESS.copy(), "", 200, {})
        self.plugin.selectSection(CLIPS)
        clips = [dict(id="one", title="First"), dict(id="two", title="Second")]
        self.api.request.call_args.args[2]({"clips": clips}, "", 200, {})
        self.api.request.reset_mock()

    def tearDown(self):
        self.plugin.reset()

    def test_headset_disconnect_latches_mute_without_toggling_it_back(self):
        self.assertFalse(self.player.protectOutput())
        self.plugin.playClip("one")
        # A delayed clip response must pick up the mute state before playing.
        self.assertTrue(self.player.protectOutput())
        self.assertFalse(self.player.protectOutput())
        self.assertTrue(self.player.muted)
        self.plugin.playClip("one")
        self.assertTrue(self.player.muted)
        self.assertEqual(self.api.request.call_count, 1)
        self.player.media = film = Mock()
        self.player.toggleMute()
        self.assertIs(film.muted, False)
        self.assertTrue(self.player.protectOutput())
        self.assertIs(film.muted, True)

    def test_headset_disconnect_mutes_live_sink_without_tearing_it_down(self):
        self.player._open("Live", handle="channel")
        self.player.audio = vol = Mock()
        self.assertTrue(self.player.protectOutput())
        self.assertTrue(self.player.active)
        self.assertFalse(self.player.protectOutput())
        self.player.interrupt()
        vol.set_property.assert_called_once_with("mute", True)
        self.player.toggleMute()
        vol.set_property.assert_called_with("mute", False)

    def test_reopening_shares_the_inflight_download_and_replacing_discards_it(self):
        self.plugin.playClip("one")
        request = self.api.request.call_args
        self.assertEqual(request.args[:2], ("GET", BASE + "/clips/video?id=one"))
        self.assertTrue(request.kwargs["media"] and request.kwargs["raw"])
        self.plugin.panelVisible(False)
        self.plugin.playClip("one")
        self.assertEqual(self.api.request.call_count, 1)
        self.plugin.playClip("two")
        self.assertEqual(self.api.request.call_count, 2)
        request.args[2](None, "Late failure", 400, {})
        self.assertEqual(self.player.title, "Second")
        self.assertFalse(self.player.error)
        self.api.request.call_args.args[2](b"not an MP4", "", 200, {})
        self.assertIn("MP4", self.player.error)
        self.plugin.playClip("two")
        self.assertEqual(self.api.request.call_count, 3)
        self.assertFalse(self.player.error)

    def test_revocation_while_in_chat_stops_playback_and_blocks_reopens(self):
        self.plugin.playClip("one")
        late = self.api.request.call_args.args[2]
        self.plugin.panelVisible(False)
        self.assertTrue(self.player.active)
        self.plugin.refresh()
        self.api.request.call_args.args[2](dict(ACCESS, access="locked"), "", 200, {})
        self.api.request.reset_mock()
        late(None, "Late failure", 400, {})
        self.plugin.playClip("one")
        self.assertFalse(self.player.active)
        self.assertFalse(self.player.error or self.player.title)
        self.api.request.assert_not_called()

    def player_engine(self, pictures=None):
        engine = QQmlApplicationEngine()
        if pictures:
            engine.addImageProvider("matty-preview", pictures)
        engine.rootContext().setContextProperty("plugin", self.plugin)
        engine.loadData(
            b"""
            import QtQuick
            import QtQuick.Controls as C
            import QtQuick.Layouts
            C.ApplicationWindow {
                id: ui
                visible: true
                width: 700
                height: 480
                property real scale: 1
                property color panel: "black"
                property color fg: "white"
                property color muted: "silver"
                property color accent: "blue"
                property color tint: "navy"
                property color line: "gray"
                property color subtle: "black"
                property bool quitting: false
                property bool showingPlugin: true
                property alias expanded: playback.expanded
                QtObject { id: client; property bool bigscreen: true }
                QtObject { id: media; signal video(string src) }
                onShowingPluginChanged: if (!showingPlugin) media.video("local")
                ColumnLayout {
                    anchors.fill: parent
                    PluginPlayer { id: playback; Layout.fillWidth: true }
                    C.Button { focus: true; Layout.fillHeight: true }
                }
            }
            """,
            QUrl.fromLocalFile(str(QML / "PlayerTest.qml")),
        )
        self.assertTrue(engine.rootObjects())
        return engine

    def test_live_overlay_releases_picture_and_focus_then_wakes_without_muting(self):
        engine = self.player_engine()
        window = engine.rootObjects()[0]
        controls = window.findChild(QObject, "playbackControls")
        idle = window.findChild(QObject, "playbackIdle")
        video = window.findChild(QObject, "playbackVideo")

        def wait_hidden():
            for _ in range(120):
                if not controls.property("visible"):
                    break
                QTest.qWait(15)
            self.assertFalse(controls.property("visible"))
            self.assertFalse(controls.property("enabled"))
            self.assertEqual(window.activeFocusItem().objectName(), "playbackSurface")
            self.assertTrue(window.property("expanded"))

        def check_shown():
            self.assertTrue(controls.property("visible") and controls.property("enabled"))
            self.assertEqual(controls.property("opacity"), 1.0)
            self.assertTrue(window.property("expanded"))

        try:
            window.requestActivate()
            self.player._open("Live", handle="channel")
            QTest.qWait(90)
            check_shown()
            self.assertFalse(idle.property("running"), "Loading must keep controls visible")
            idle.setProperty("interval", 250)
            sink = self.player.sink
            image = QImage(window.width(), window.height(), QImage.Format_ARGB32)
            image.fill(Qt.red)
            sink.setVideoFrame(QVideoFrame(image))
            self.player._ready = True
            self.player.changed.emit()
            self.assertTrue(idle.property("running"))
            wait_hidden()
            self.assertEqual(video.property("height"), window.height())
            self.assertEqual(video.property("width"), window.width())
            if window.rendererInterface().graphicsApi() == QSGRendererInterface.Software:
                pixels = window.grabWindow()
                self.assertEqual(
                    pixels.pixelColor(pixels.width() // 2, pixels.height() - 3).name(), "#ff0000"
                )
            QTest.keyClick(window, Qt.Key_Down)
            check_shown()
            self.assertEqual(window.activeFocusItem().objectName(), "playbackMute")
            QTest.keyClick(window, Qt.Key_Right)
            self.assertEqual(window.activeFocusItem().objectName(), "playbackResize")
            wait_hidden()
            QTest.keyClick(window, Qt.Key_Select)
            check_shown()
            self.assertFalse(self.player.muted)
            wait_hidden()
            for x in (100, 140, 180):
                QTest.mouseMove(window, QPoint(x, 100))
                QTest.qWait(20)
            check_shown()
            wait_hidden()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, QPoint(180, 100))
            check_shown()
            self.assertFalse(self.player.muted)
            wait_hidden()
            QTest.keyClick(window, Qt.Key_Back)
            QTest.qWait(320)
            self.assertFalse(window.property("expanded"))
            self.assertTrue(controls.property("visible") and controls.property("enabled"))
            self.assertFalse(idle.property("running"))
            self.assertTrue(self.player.active and sink.videoFrame().isValid())
        finally:
            self.plugin.reset()
            window.close()
            engine.deleteLater()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Making a clip requires ffmpeg")
    def test_a_clip_that_ended_shows_its_picture_until_it_plays_again(self):
        movie = Path(self.enterContext(tempfile.TemporaryDirectory())) / "clip.mp4"
        scenes = "color=red:s=160x90:r=10:d=1[a];color=black:s=160x90:r=10:d=0.5[b];[a][b]concat"
        command = ["ffmpeg", "-v", "error", "-filter_complex", scenes, "-c:v", "libvpx-vp9", str(movie)]
        subprocess.run(command, check=True, timeout=10)
        green = QImage(64, 36, QImage.Format_RGB32)
        green.fill(Qt.green)
        thumb = QBuffer()
        thumb.open(QIODevice.WriteOnly)
        green.save(thumb, "PNG")
        self.plugin.show_pictures(gallery := PreviewProvider())
        self.addCleanup(gallery.clear)
        engine = self.player_engine(gallery)
        window = engine.rootObjects()[0]
        cover = window.findChild(QObject, "clipEndPicture")

        def middle():
            return window.grabWindow().pixelColor(window.width() // 2, window.height() // 3)

        def until(condition):
            end = time.monotonic() + 8
            while not condition():
                self.assertLess(time.monotonic(), end, self.player.error)
                QTest.qWait(15)

        try:
            next(c for c in self.plugin._clips if c["id"] == "one")["thumb"] = "v1"
            self.plugin.playClip("one")
            picture, clip = (call.args for call in self.api.request.call_args_list)
            self.assertEqual(picture[1], BASE + "/clips/thumb?id=one&v=v1")
            clip[2](movie.read_bytes(), "", 200, {})
            picture[2](bytes(thumb.data()), "", 200, {})
            until(lambda: middle().red() > 200 and self.player.poster)
            self.assertFalse(cover.property("visible"))
            until(lambda: cover.property("opacity") == 1)
            self.assertTrue(self.player.ended)
            self.assertGreater(middle().green(), 200)
            QTest.keyClick(window, Qt.Key_Select)
            self.assertFalse(self.player.ended)
            self.assertTrue(cover.property("visible"))  # Still, or its black end would flash up.
            until(lambda: not cover.property("visible"))
            self.assertGreater(middle().red(), 200)
            until(lambda: cover.property("opacity") == 1)
            # Another server's page lets go of its pictures. The clip goes on with its own.
            self.plugin._cache.clear()
            gallery.clear()
            self.plugin.imagesChanged.emit()
            self.assertGreater(middle().green(), 200)
            self.assertEqual(self.api.request.call_count, 2)
            self.player.stop()
            self.assertFalse(self.player.poster or cover.property("visible"))
            # The server has no thumbnail of a new clip yet, so it is the picture the clip starts with.
            next(c for c in self.plugin._clips if c["id"] == "one")["thumb"] = ""
            self.plugin.playClip("one")
            clip = self.api.request.call_args.args
            self.assertNotIn("/thumb", clip[1])
            clip[2](movie.read_bytes(), "", 200, {})
            until(lambda: cover.property("opacity") == 1)
            self.assertGreater(middle().red(), 200)
            self.player.stop()
            self.assertFalse(self.player.poster or cover.property("visible"))
        finally:
            self.plugin.reset()
            window.close()
            engine.deleteLater()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_clips_stop_on_back_but_live_can_dock(self):
        engine = self.player_engine()
        window = engine.rootObjects()[0]
        self.assertIsInstance(window, QQuickWindow)
        try:
            window.requestActivate()
            QTest.qWait(50)
            self.plugin.playClip("one")
            QTest.qWait(50)
            self.assertTrue(window.property("expanded"))
            self.assertEqual(window.activeFocusItem().objectName(), "playbackSurface")
            resize = window.findChild(QObject, "playbackResize")
            self.assertFalse(resize.property("visible"))
            QTest.keyClick(window, Qt.Key_F)
            self.assertTrue(window.property("expanded"))
            reply = self.api.request.return_value
            late = self.api.request.call_args.args[2]
            sink = self.player.sink
            image = QImage(160, 90, QImage.Format_ARGB32)
            image.fill(Qt.red)
            sink.setVideoFrame(QVideoFrame(image))
            QTest.keyClick(window, Qt.Key_Back)
            QTest.qWait(50)
            self.assertFalse(window.property("expanded"))
            self.assertEqual(window.visibility(), QQuickWindow.Windowed)
            self.assertFalse(self.player.active or sink.videoFrame().isValid())
            self.assertEqual(self.player.replayId, "one")
            reply.abort.assert_called_once()
            late(b"0000ftyp", "", 200, {})
            self.assertIsNone(self.player.media)
            window.setProperty("showingPlugin", False)
            self.assertFalse(self.player.paused)
            self.plugin.playClip("one")
            self.assertEqual(self.api.request.call_count, 2)
            QTest.keyClick(window, Qt.Key_Escape)
            self.assertFalse(self.player.active or window.property("expanded"))
            self.player._open("Live", handle="channel")
            QTest.qWait(50)
            self.assertTrue(resize.property("visible"))
            self.assertIs(self.player.sink, sink)
            sink.setVideoFrame(QVideoFrame(image))
            QTest.keyClick(window, Qt.Key_Back)
            QTest.qWait(50)
            self.assertTrue(self.player.active and not window.property("expanded"))
            if window.rendererInterface().graphicsApi() == QSGRendererInterface.Software:
                pixels = window.grabWindow()
                self.assertEqual(pixels.pixelColor(24, 24).name(), "#ff0000")
            QTest.keyClick(window, Qt.Key_J, Qt.ControlModifier)
            QTest.keyClick(window, Qt.Key_Select)
            QTest.qWait(50)
            self.assertTrue(window.property("expanded"))
            self.assertIs(self.player.sink, sink)
            self.assertTrue(sink.videoFrame().isValid())
            QTest.keyClick(window, Qt.Key_Left)
            QTest.keyClick(window, Qt.Key_Select)
            self.assertTrue(self.player.muted)
            self.assertFalse(self.player.protectOutput())
            QTest.keyClick(window, Qt.Key_Select)
            self.assertFalse(self.player.muted)
            self.assertTrue(self.player.protectOutput())
            self.assertEqual(window.activeFocusItem().property("tip"), "Unmute")
            QTest.keyClick(window, Qt.Key_Select)
            self.assertFalse(self.player.muted)
            QTest.keyClick(window, Qt.Key_Escape)
            self.assertTrue(self.player.active)
            self.assertFalse(window.property("expanded"))
            self.plugin.reset()
            self.assertFalse(self.player.active or window.property("expanded"))
            self.assertFalse(self.player.replayId)
            self.assertFalse(sink.videoFrame().isValid())
        finally:
            self.plugin.reset()
            window.close()
            engine.deleteLater()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)
