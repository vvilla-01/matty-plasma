"""Playback lifecycle, visibility and input. No network or audio devices are required."""

import os
import unittest
from pathlib import Path
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QEvent, Qt, QUrl
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QVideoFrame
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.network import Transport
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

    def test_fullscreen_minimize_remote_focus_and_session_reset(self):
        engine = QQmlApplicationEngine()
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
        window = engine.rootObjects()[0]
        self.assertIsInstance(window, QQuickWindow)
        try:
            window.requestActivate()
            QTest.qWait(50)
            self.plugin.playClip("one")
            QTest.qWait(50)
            self.assertTrue(window.property("expanded"))
            sink = self.player.sink
            image = QImage(160, 90, QImage.Format_ARGB32)
            image.fill(Qt.red)
            sink.setVideoFrame(QVideoFrame(image))
            QTest.keyClick(window, Qt.Key_Back)
            QTest.qWait(50)
            self.assertFalse(window.property("expanded"))
            self.assertEqual(window.visibility(), QQuickWindow.Windowed)
            window.setProperty("showingPlugin", False)
            QTest.qWait(50)
            self.assertTrue(self.player.paused)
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
            QTest.keyClick(window, Qt.Key_Escape)
            self.assertTrue(self.player.active)
            self.assertFalse(window.property("expanded"))
            self.plugin.playClip("one")
            self.assertEqual(self.api.request.call_count, 1)
            self.plugin.reset()
            self.assertFalse(self.player.active or window.property("expanded"))
            self.assertFalse(sink.videoFrame().isValid())
        finally:
            self.plugin.reset()
            window.close()
            engine.deleteLater()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)
