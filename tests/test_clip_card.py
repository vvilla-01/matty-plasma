"""On the desktop a clip opens over the page, and only the person makes it full screen. Nothing is received."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from on_screen import OnScreen
from PySide6.QtCore import QObject, QPoint, QRectF, Qt
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QVideoFrame
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config

INFO = dict(id="one", clipper=dict(name="Bob"), streamer=dict(name="Dave"), upvotes=9, canVote=True)


class Reel(QObject):
    """A clip that is there, without its file."""

    playing, resting, seekable = True, False, True
    position, duration = 2000, 30000

    def play(self):
        self.playing = True

    def pause(self):
        self.playing = False

    def seek(self, ms):
        self.position = ms

    def close(self):
        pass


class ClipCard(OnScreen, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home, HOME=home))

    def run_in(self, mode, check, size=(1280, 720)):
        def probe(win, client):
            self.win, self.client = win, client
            win.showNormal()
            win.resize(*size)
            win.requestActivate()
            client.demo()
            QTest.qWait(260)
            self.player = client.plugin.player
            self.qml("chat.enter()")
            check()

        self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)

    def play(self, width=1280, height=720):
        self.player._open("Last one standing", path="/clips/video?id=one")
        self.player._clip_info = dict(INFO)
        self.player.media = self.reel = Reel()
        picture = QImage(width, height, QImage.Format_RGB32)
        picture.fill(Qt.red)
        self.player.sink.setVideoFrame(QVideoFrame(picture))
        self.player._ready = True
        self.player.changed.emit()
        self.player.progress.emit()
        self.drawn()

    def drawn(self):
        QTest.qWait(60)
        self.win.grabWindow()  # Finishes the layout.

    def is_card(self):
        self.drawn()
        self.assertTrue(self.qml("playback.card && !playback.filled"))
        self.assertEqual(self.win.visibility(), QQuickWindow.Windowed)

    def is_full(self):
        self.drawn()
        self.assertTrue(self.qml("playback.filled && !playback.card"))
        self.assertEqual(self.win.visibility(), QQuickWindow.FullScreen)
        self.assertEqual(self.box("playbackPicture"), QRectF(0, 0, self.win.width(), self.win.height()))

    def is_gone(self):
        self.drawn()
        self.assertFalse(self.player.active or self.qml("playback.expanded"))
        self.assertEqual(self.win.visibility(), QQuickWindow.Windowed)

    def test_a_clip_leaves_the_window_and_the_page_around_it(self):
        def check():
            for width, height in ((1280, 720), (560, 450), (700, 900), (1000, 460), (1900, 1000)):
                self.win.resize(width, height)
                self.drawn()
                self.play()
                self.is_card()
                self.assertEqual((self.win.width(), self.win.height()), (width, height))
                picture = self.box("playbackPicture")
                self.assertAlmostEqual(picture.width() / picture.height(), 16 / 9, delta=0.02)
                self.assertGreaterEqual(min(picture.left(), picture.top()), 14)
                self.assertLess(picture.right(), width - 14)
                self.assertLessEqual(picture.width(), 1280)
                controls = self.box("playbackControls")
                self.assertGreaterEqual(controls.top(), picture.bottom())
                self.assertLess(controls.bottom(), height - 14)
                self.assertTrue(self.find("playbackTitle").width() > 100, (width, height))
                self.assertEqual(self.words("playbackTitle"), "Last one standing")
                self.assertEqual(self.words("playbackState"), "Dave  ·  Clipped by Bob")
                self.assertEqual(self.words("clipTime"), "0:02 / 0:30")
                self.press(Qt.Key_Escape)
                self.is_gone()

        self.run_in("Desktop", check)

    def test_only_the_person_makes_it_full_screen_and_escape_leads_back(self):
        def check():
            self.assertEqual(self.focus(), "composer")
            self.play()
            sink = self.player.sink
            self.assertEqual(self.focus(), "playbackSurface")
            self.press(Qt.Key_F)
            self.is_full()
            self.press(Qt.Key_Escape)
            self.is_card()
            self.click("playbackResize")
            self.is_full()
            self.assertEqual(self.focus(), "playbackSurface", "A click leaves the keyboard with the clip")
            self.press(Qt.Key_Space)
            self.assertFalse(self.reel.playing)
            # Plasma has a key of its own for this.
            self.win.showNormal()
            self.is_card()
            self.press(Qt.Key_F)
            self.is_full()
            self.press(Qt.Key_Close)
            self.is_gone()
            self.assertEqual(self.focus(), "composer")
            self.play()
            self.assertIsNot(self.player.sink, None)
            self.assertIs(self.player.sink, sink)
            self.is_card()

        self.run_in("Desktop", check)

    def test_a_maximized_window_and_a_full_one_stay_what_they_were(self):
        def check():
            for show, state in (
                (self.win.showMaximized, QQuickWindow.Maximized),
                (self.win.showFullScreen, QQuickWindow.FullScreen),
            ):
                show()
                self.drawn()
                self.play()
                self.assertTrue(self.qml("playback.card"))
                self.assertEqual(self.win.visibility(), state)
                self.press(Qt.Key_F)
                self.is_full()
                self.press(Qt.Key_Escape)
                self.assertTrue(self.qml("playback.card"))
                self.assertEqual(self.win.visibility(), state)
                self.press(Qt.Key_F, Qt.Key_Close)
                self.assertFalse(self.player.active)
                self.assertEqual(self.win.visibility(), state)

        self.run_in("Desktop", check)

    def test_a_click_beside_it_closes_it_and_presses_nothing_else(self):
        def check():
            here = self.client.channelId
            other = next(c["id"] for c in self.client.channels if c["id"] != here)
            row = self.box("channel-" + other).center().toPoint()
            row.setX(20)
            self.play()
            card = self.box("playbackPicture")
            self.assertFalse(card.contains(row))
            for name in ("playbackTitle", "playbackState", "clipTime"):
                self.click(name)
                self.is_card()
            self.assertTrue(self.reel.playing)
            QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, row)
            self.is_gone()
            self.assertEqual(self.client.channelId, here)
            self.assertFalse(self.qml("ui.showingPlugin || preferences.visible"))
            self.assertEqual(self.focus(), "composer")

        self.run_in("Desktop", check)

    def test_clicks_on_the_picture_pause_it_or_make_it_full_screen(self):
        def check():
            self.play()
            self.click("playbackPicture")
            self.assertFalse(self.reel.playing)
            self.click("playbackPicture")
            self.assertTrue(self.reel.playing)
            for after in (self.is_full, self.is_card):
                QTest.qWait(self.app.doubleClickInterval() + 20)
                middle = self.box("playbackPicture").center().toPoint()
                QTest.mouseDClick(self.win, Qt.LeftButton, Qt.NoModifier, middle)
                after()
                self.assertTrue(self.reel.playing, "It plays on")

        self.run_in("Desktop", check)

    def test_the_arrow_keys_reach_every_button_of_the_card_and_of_the_full_screen(self):
        def check():
            self.play()
            for names in (
                ["playbackPause", "playbackMute", "playbackResize", "playbackStop"],
                ["playbackPause", "playbackSeek", "playbackMute", "playbackResize", "playbackStop"],
            ):
                self.press(Qt.Key_Down)
                for name in names:
                    self.on(name)
                    self.press(Qt.Key_Down)
                self.assertEqual(self.focus(), "playbackSurface")
                self.press(Qt.Key_Down, Qt.Key_F)
                # The one with the keyboard may not be there any more.
                self.assertEqual(self.focus(), "playbackSurface")
            self.is_card()
            self.press(Qt.Key_Down, Qt.Key_Up, at="clipSeek")
            self.press(Qt.Key_Right)
            self.assertEqual(self.reel.position, 3000)

        self.run_in("Desktop", check)

    def test_a_video_in_the_chat_stays_in_the_window_too(self):
        def check():
            post = self.client.posts[-1]["id"]
            files = [dict(id="film", name="clip.mp4", mime_type="video/mp4", width=320, height=180)]
            self.client.raw[post]["metadata"] = {"files": files}
            self.client._render()
            self.settle(lambda: self.find("mediaTile-film") is not None)
            QTest.qWait(400)
            self.click("mediaTile-film")
            self.assertTrue(self.qml("chat.viewer.visible && chat.viewer.movie && chat.viewer.chrome"))
            self.assertEqual(self.win.visibility(), QQuickWindow.Windowed)
            self.press(Qt.Key_F)
            self.assertEqual(self.win.visibility(), QQuickWindow.FullScreen)
            self.press(Qt.Key_Escape)
            self.assertTrue(self.qml("chat.viewer.visible"))
            self.assertEqual(self.win.visibility(), QQuickWindow.Windowed)
            self.press(Qt.Key_F, Qt.Key_Close)
            self.assertFalse(self.qml("chat.viewer.visible"))
            self.assertEqual(self.win.visibility(), QQuickWindow.Windowed)

        self.run_in("Desktop", check)

    def test_a_stream_in_a_low_window_starts_in_the_bar(self):
        def check():
            self.player._open("Boss fight", handle="demo")
            self.drawn()
            self.assertTrue(self.qml("playback.visible && !playback.expanded && !playback.open"))
            self.assertEqual(self.win.visibility(), QQuickWindow.Windowed)
            self.click("playbackResize")
            self.is_full()
            self.press(Qt.Key_Escape)
            self.assertTrue(self.player.active and not self.qml("playback.expanded"))
            self.assertEqual(self.win.visibility(), QQuickWindow.Windowed)

        self.run_in("Desktop", check, size=(1000, 500))

    def test_a_tv_shows_it_full_screen_as_before(self):
        def check():
            self.win.showFullScreen()
            self.play()
            self.is_full()
            self.assertIsNone(self.find("playbackResize"))
            self.assertIsNone(self.find("clipSeek"))
            self.assertIn("Clipped by Bob", self.words("playbackTitle"))
            self.assertIn("0:02 / 0:30", self.words("playbackState"))
            self.press(Qt.Key_F)
            self.is_full()
            QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
            self.is_full()
            self.press(Qt.Key_Back)
            self.assertFalse(self.player.active or self.qml("playback.expanded"))
            self.assertEqual(self.win.visibility(), QQuickWindow.FullScreen)

        self.run_in("Bigscreen", check)


if __name__ == "__main__":
    unittest.main()
