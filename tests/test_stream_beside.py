"""A live stream on the desktop plays beside the chat, which stays in use. Nothing is received."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QMouseEvent
from PySide6.QtMultimedia import QVideoFrame
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.burn_in import DIMMED
from matty.config import Config

BEFORE = "ui.width-sidebar.width"


class StreamBeside(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(os.environ, XDG_CONFIG_HOME=self.home, XDG_CACHE_HOME=self.home, HOME=self.home)
        )

    def run_in(self, mode, check, size=(1280, 720), **settings):
        def probe(win, client):
            self.win, self.client, self.player = win, client, client.plugin.player
            win.showNormal()
            win.resize(*size)
            win.requestActivate()
            client.demo()
            QTest.qWait(260)
            self.player = client.plugin.player
            self.qml("chat.enter()")
            check()

        config = Config()
        config.settings.update(settings)
        self.assertEqual(_window(self.app, config, mode, probe=probe), 0)

    def qml(self, code):
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), self.win, code)
        result = expr.evaluate()[0]
        self.assertFalse(expr.hasError(), expr.error().toString())
        return result

    def item(self, name):
        found = self.win.findChild(QObject, name)
        self.assertIsNotNone(found, name)
        return found

    def play(self, width=1280, height=720, handle="demo"):
        self.player._open("Boss fight", handle=handle)
        self.settle()
        picture = QImage(width, height, QImage.Format_RGB32)
        picture.fill(Qt.red)
        self.player.sink.setVideoFrame(QVideoFrame(picture))
        self.player._ready = True
        self.player.changed.emit()
        self.settle()

    def settle(self):
        QTest.qWait(60)
        self.win.grabWindow()  # Finishes the layout.

    def press(self, *keys):
        for key in keys:
            QTest.keyClick(self.win, getattr(Qt, "Key_" + key))
            self.settle()

    def spot(self, item, x=0.5, y=0.5):
        return item.mapToScene(QPointF(item.width() * x, item.height() * y)).toPoint()

    def click(self, name):
        QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, self.spot(self.item(name)))
        self.settle()

    def focus(self):
        return self.qml("ui.activeFocusItem?.objectName")

    def box(self, name):
        item = self.item(name)
        return item.mapRectToScene(item.boundingRect())

    def assert_beside(self):
        self.assertTrue(self.qml("ui.streamBeside && !playback.expanded && chat.visible"))
        self.assertEqual(self.win.visibility(), QQuickWindow.Windowed)
        for _ in range(30):  # The page slides in.
            picture, timeline = self.box("playbackPicture"), self.box("timeline")
            if picture.left() >= timeline.right():
                break
            self.settle()
        self.assertGreaterEqual(picture.left(), timeline.right())
        self.assertGreaterEqual(timeline.width(), 300)

    def test_the_chat_and_every_other_page_stay_in_use(self):
        def check():
            self.assertEqual(self.focus(), "composer")
            self.play()
            self.assert_beside()
            self.assertEqual(self.focus(), "composer", "A stream must not take the keyboard")
            self.assertEqual(self.item("playbackTitle").property("text"), "Boss fight")
            self.press("H", "I")
            self.click("playbackMute")
            self.assertTrue(self.player.muted)
            self.press("O")
            self.assertEqual(self.item("composer").property("text"), "hio")
            before = self.client.channelId
            other = next(c["id"] for c in self.client.channels if c["id"] != before)
            self.client.selectChannel(other)
            self.settle()
            self.assertNotEqual(self.client.channelId, before)
            QTest.qWait(400)  # The page slides in.
            self.assert_beside()
            sink = self.player.sink
            self.qml("ui.showPlugin()")
            self.settle()
            self.assertTrue(self.qml("pluginPanel.visible && ui.streamBeside"))
            self.qml("ui.back()")
            self.qml("ui.settings()")
            self.settle()
            self.assertTrue(self.qml("preferences.visible && ui.streamBeside"))
            self.qml("preferences.close()")
            self.assertIs(self.player.sink, sink)
            self.assertTrue(self.player.active and sink.videoFrame().isValid())
            self.click("playbackStop")
            self.assertFalse(self.player.active or self.qml("playback.visible || streamDock.visible"))

        self.run_in("Desktop", check)

    def test_members_move_below_the_picture_and_back(self):
        def check():
            narrow = self.box("memberSidebar")
            self.play()
            picture, members = self.box("playbackPicture"), self.box("memberSidebar")
            self.assertGreaterEqual(members.top(), picture.bottom())
            self.assertGreater(members.width(), narrow.width())
            self.player.stop()
            self.settle()
            self.assertEqual(self.box("memberSidebar"), narrow)

        self.run_in("Desktop", check)

    def test_the_members_button_opens_them_elsewhere_when_they_do_not_fit(self):
        def check():
            self.play()
            self.win.resize(1280, 480)
            self.settle()
            self.settle()
            self.assert_beside()
            button = self.item("chat-members")
            self.assertFalse(self.item("memberSidebar").isVisible() or button.property("selected"))
            self.click("chat-members")
            QTest.qWait(300)
            self.assertTrue(self.item("memberPane").property("visible"))
            self.assertTrue(self.client.settings["members"], "They come back below the picture")

        self.run_in("Desktop", check)

    def test_picture_goes_above_the_chat_in_a_narrow_window_and_to_the_bar_in_a_low_one(self):
        def check():
            self.play()
            self.assert_beside()
            sink = self.player.sink
            self.win.resize(700, 720)
            top = self.qml("sidebar.mapToItem(null,0,0).y")
            self.settle()
            self.settle()
            self.assertTrue(self.qml("playback.open && !ui.streamBeside && chat.visible"))
            picture, composer = self.box("playbackPicture"), self.box("composer")
            self.assertLessEqual(picture.bottom(), composer.top())
            self.assertGreater(picture.height(), 200)
            self.assertLessEqual(composer.bottom(), 720)
            # One column. The channels need its height, so the stream waits in the bar.
            self.qml("ui.showNav=true")
            self.settle()
            self.assertFalse(self.qml("playback.open || playback.expanded"))
            self.assertFalse(self.item("playbackShrink").isVisible())
            self.assertEqual(self.qml("playback.height"), 78)
            self.assertEqual(self.qml("sidebar.height"), 720 - 78 - top)
            self.player._open("Another", handle="other")
            self.settle()
            self.assertTrue(self.qml("playback.open && chat.visible && !sidebar.visible"), "It is shown")
            # Two columns. The list of channels keeps all of its height.
            for width, height in ((890, 560), (1000, 700)):
                self.win.resize(width, height)
                self.settle()
                self.settle()
                self.assertTrue(self.qml("playback.open && !ui.streamBeside && sidebar.visible"))
                self.assertEqual(self.qml("sidebar.height"), height - top)
                self.assertGreaterEqual(self.box("playbackPicture").left(), self.qml("sidebar.width"))
                self.assertGreater(self.box("timeline").height(), 80)
            self.win.resize(900, 460)
            self.settle()
            self.settle()
            self.assertFalse(self.qml("playback.open || playback.expanded"))
            self.assertEqual(self.qml("playback.height"), 78)
            self.assertFalse(self.item("playbackShrink").isVisible())
            self.win.resize(1280, 720)
            self.settle()
            self.settle()
            self.assert_beside()
            self.assertIs(self.player.sink, sink)

        self.run_in("Desktop", check)

    def test_full_screen_and_the_bar_lead_back_to_the_chat(self):
        def check():
            self.play()
            sink = self.player.sink
            QTest.mouseDClick(
                self.win, Qt.LeftButton, Qt.NoModifier, self.spot(self.item("playbackPicture"))
            )
            self.settle()
            self.assertTrue(self.qml("playback.expanded"))
            self.assertEqual(self.win.visibility(), QQuickWindow.FullScreen)
            self.press("Escape")
            self.assert_beside()
            self.assertEqual(self.focus(), "composer")
            self.click("playbackShrink")
            self.assertEqual(self.qml("playback.height"), 78)
            self.assertFalse(self.qml("streamDock.visible"))
            self.assertEqual(self.focus(), "composer")
            self.click("playbackPicture")
            self.assert_beside()
            QTest.keyClick(self.win, Qt.Key_J, Qt.ControlModifier)
            self.settle()
            self.assertEqual(self.focus(), "playbackResize")
            self.press("Left")
            self.assertEqual(self.focus(), "playbackShrink")
            self.press("Return")
            self.assertEqual(self.focus(), "playbackShrink", "The keyboard follows its button")
            self.assertTrue(self.qml("ui.focusInActivity && playback.shrunk"))
            self.press("Return")
            self.assertEqual(self.focus(), "playbackShrink")
            self.assert_beside()
            self.press("Escape")
            self.assertEqual(self.focus(), "composer")
            self.assertTrue(self.player.active)
            self.click("playbackShrink")
            self.click("playbackResize")
            self.assertTrue(self.qml("playback.expanded"))
            self.press("F")
            self.assertTrue(self.qml("playback.shrunk && !playback.expanded"))
            # Choosing a stream shows its picture, whatever became of the last one.
            self.player.opening.emit()
            self.settle()
            self.assert_beside()
            self.assertIs(self.player.sink, sink)

        self.run_in("Desktop", check)

    def test_a_stream_that_ends_gives_the_keyboard_back(self):
        def check():
            self.play()
            self.qml("ui.focusActivity()")
            self.assertTrue(self.qml("ui.focusInActivity"))
            self.player.stop()
            self.settle()
            self.assertEqual(self.focus(), "composer")

        self.run_in("Desktop", check)

    def test_a_failed_stream_says_so_beside_the_chat(self):
        def check():
            self.play()
            self.player._failure(self.player.serial, "The stream ended.")
            self.settle()
            self.assertTrue(self.qml("ui.streamBeside && !playback.moving"))
            self.assertEqual(self.item("playbackProblem").property("text"), "The stream ended.")
            self.assertTrue(self.item("playbackProblem").isVisible())

        self.run_in("Desktop", check)

    def test_the_edge_sets_the_width_and_the_next_start_remembers_it(self):
        def drag(to):
            edge = self.spot(self.item("streamEdge"))
            QTest.mousePress(self.win, Qt.LeftButton, Qt.NoModifier, edge)
            for x in (edge.x() - 5, (edge.x() + to) // 2, to):
                QTest.mouseMove(self.win, QPoint(x, edge.y()))
                QTest.qWait(10)
            QTest.mouseRelease(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(to, edge.y()))
            self.settle()

        def stored():
            path = Path(self.home, "matty-plasma/settings.json")
            return json.loads(path.read_text())["settings"].get("streamShare") if path.exists() else None

        def check():
            self.play()
            edge = self.item("streamEdge")
            self.assertGreaterEqual(self.box("streamEdge").left(), self.box("timeline").right())
            first = self.qml("streamDock.width")
            drag(1280 - 540)
            self.assertAlmostEqual(self.qml("streamDock.width"), 540 + edge.width() / 2, delta=2)
            self.assertGreater(540, first)
            drag(400)
            self.assertAlmostEqual(self.qml("chat.width"), 400, delta=2)
            drag(1270)
            self.assertAlmostEqual(self.qml("streamDock.width"), 320, delta=2)
            share = self.client.settings["streamShare"]
            self.assertEqual(share, round(320000 / self.qml(BEFORE)))
            self.assertEqual(self.qml("ui.pulledShare"), 0)
            # The demo keeps nothing. A signed-in Matty writes the same settings.
            self.client.config.save()
            self.assertEqual(stored(), share)
            self.assertNotIn(b"streamShare", self.client.config.public())
            self.assertEqual(Config().settings["streamShare"], share)
            edge = self.spot(self.item("streamEdge"))
            QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, edge)
            QTest.mousePress(self.win, Qt.LeftButton, Qt.NoModifier, edge)
            at, left = QPointF(edge), Qt.LeftButton
            twice = QMouseEvent(QEvent.MouseButtonDblClick, at, at, left, left, Qt.NoModifier)
            self.app.sendEvent(self.win, twice)
            QTest.mouseMove(self.win, edge + QPoint(1, 0))
            QTest.mouseRelease(self.win, Qt.LeftButton, Qt.NoModifier, edge + QPoint(1, 0))
            self.settle()
            self.assertEqual(self.qml("streamDock.width"), first)
            self.assertEqual(self.client.settings["streamShare"], 0)
            self.client.config.save()
            self.assertIsNone(stored(), "An older Matty refuses settings that it does not know")

        self.run_in("Desktop", check)

    def test_only_the_still_page_around_the_picture_dims(self):
        def check():
            self.play()
            dim = self.item("burnInDim")
            burn_in = QQmlEngine.contextForObject(self.win).contextProperty("burnIn")
            burn_in._dim.setInterval(10_000_000)

            def red(at):
                return self.win.grabWindow().pixelColor(at).red()

            middle, chat = self.spot(self.item("playbackPicture")), self.spot(self.item("timeline"))
            software = self.win.rendererInterface().graphicsApi() == QSGRendererInterface.Software
            bright = red(middle)
            burn_in._enter(DIMMED)
            QTest.qWait(1100)
            self.assertEqual(dim.property("opacity"), 0.5)
            self.assertEqual(dim.property("gap"), self.box("playbackPicture"))
            if software:
                self.assertEqual((bright, red(middle)), (255, 255))
            for _ in range(3):
                burn_in.step()
            self.assertEqual(dim.property("gap"), self.box("playbackPicture"), "It follows the picture")
            self.qml("preferences.open()")
            burn_in._enter(DIMMED)  # Opening it woke the screen.
            self.assertEqual(dim.property("gap").width(), 0, "A dialog is still")
            other = QQuickWindow()
            other.show()
            other.requestActivate()
            QTest.qWait(40)
            self.assertTrue(burn_in.dimmed and not self.win.isActive())
            self.assertTrue(self.qml("preferences.visible"))
            self.assertEqual(dim.property("gap").width(), 0, "It is, with another application in use")
            other.close()
            self.win.requestActivate()
            self.qml("preferences.close()")
            QTest.qWait(400)
            burn_in._enter(DIMMED)  # So did coming back to Matty.
            self.assertEqual(dim.property("gap"), self.box("playbackPicture"))
            self.player._failure(self.player.serial, "The stream ended.")
            QTest.qWait(40)
            self.assertEqual(dim.property("gap").width(), 0)
            if software:
                self.assertLess(red(middle), 120)
            self.assertIsNotNone(chat)

        self.run_in("Desktop", check, theme="OLED")

    def test_a_tv_still_opens_full_screen_and_docks_to_the_bar(self):
        def check():
            self.play()
            self.assertTrue(self.qml("playback.expanded"))
            self.press("Back")
            self.assertTrue(self.player.active and not self.qml("playback.expanded || playback.open"))
            self.assertEqual(self.qml("playback.height"), self.qml("Math.round(78*ui.scale)"))
            self.assertFalse(self.item("playbackShrink").isVisible() or self.qml("streamDock.visible"))

        self.run_in("Bigscreen", check)

    def test_a_clip_opens_full_screen_as_before(self):
        def check():
            self.play()
            self.player._open("A clip", path="/clips/video?id=x")
            self.settle()
            self.assertTrue(self.qml("playback.expanded && !playback.open"))
            self.press("Escape")
            self.assertFalse(self.player.active or self.qml("playback.expanded"))

        self.run_in("Desktop", check)


if __name__ == "__main__":
    unittest.main()
