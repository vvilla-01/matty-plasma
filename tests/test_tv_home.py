"""The TV home has depth: its menu leans after the focus, and the picture behind leans the other way."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QObject, QPointF, Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_emblem import WITH, Site

from matty.__main__ import _window
from matty.config import Config

STILL = "MATTY_TEST_STILL"


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(os.environ, HOME=self.home, XDG_CONFIG_HOME=self.home, XDG_CACHE_HOME=self.home)
        )

    def run_home(self, probe, size=(1280, 720)):
        def wrapped(win, client):
            win.showNormal()
            win.resize(*size)
            win.requestActivate()
            client.demo()
            self.win = win
            QTest.qWait(300)
            self.menu, self.emblem = (win.findChild(QObject, name) for name in ("homeMenu", "homeEmblem"))
            self.assertEqual(self.focus(), "homeResume")
            self.start = [QPointF(), QPointF()]
            self.settle()
            self.start = self.places()
            probe(win, client)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=wrapped), 0)

    def focus(self):
        return self.win.activeFocusItem().objectName()

    def places(self):
        """Where the menu and the picture are on the screen."""
        return [item.mapToScene(QPointF()) for item in (self.menu, self.emblem)]

    def lean(self):
        """How far both are from where they started."""
        return [now - start for now, start in zip(self.places(), self.start, strict=True)]

    def settle(self, check=lambda: True):
        """Wait until nothing moves any more."""
        until = time.monotonic() + 8
        last = None
        while (now := self.places()) != last or not check():
            self.assertLess(time.monotonic(), until, self.lean())
            last = now
            QTest.qWait(60)
        return self.lean()

    def press(self, *keys):
        for key in keys:
            QTest.keyClick(self.win, key)

    def qml(self, code):
        expression = QQmlExpression(QQmlEngine.contextForObject(self.win), self.win, code)
        value, _ = expression.evaluate()
        self.assertFalse(expression.hasError(), expression.error().toString())
        return value


class Home(Page):
    def test_the_menu_goes_with_the_focus_and_the_picture_against_it(self):
        def probe(win, client):
            self.press(Qt.Key_Down)
            before = self.settle()
            for name in ("homeDirect", "homeLive", "homeClips", "homeVoice"):
                self.press(Qt.Key_Right)
                self.assertEqual(self.focus(), name)
                menu, picture = now = self.settle()
                # Subtle, but not lost on a TV of 1920 pixels, where this is half as much again.
                self.assertGreaterEqual(menu.x() - before[0].x(), 2)
                self.assertLessEqual(picture.x() - before[1].x(), -5)
                self.assertLess(menu.x() - before[0].x(), 0.01 * win.width())
                for plane in now:
                    # Text is sharp only on whole pixels.
                    self.assertEqual((plane.x(), plane.y()), (round(plane.x()), round(plane.y())))
                before = now
            # All of the menu is still on the screen, with some room beside it.
            voice = win.findChild(QObject, "homeVoice")
            edge = voice.mapToScene(voice.boundingRect().bottomRight()).x()
            self.assertLess(edge, win.width() - 0.015 * win.width())
            self.press(*[Qt.Key_Left] * 4)
            self.assertEqual(self.focus(), "homeChannels")
            self.press(Qt.Key_Up)
            self.assertEqual(self.focus(), "homeResume")
            self.assertEqual(self.settle(), [QPointF(), QPointF()])

        self.run_home(probe)

    def test_up_and_down_lean_too(self):
        def probe(win, client):
            self.press(Qt.Key_Up)
            self.assertEqual(self.focus(), "homeServers")
            menu, picture = self.settle()
            self.assertLess(menu.y(), 0)
            self.assertGreater(picture.y(), 0)
            self.press(Qt.Key_Down, Qt.Key_Down, Qt.Key_Down)
            self.assertEqual(self.focus(), "homeRoom0")
            menu, picture = self.settle()
            self.assertGreater(menu.y(), 0)
            self.assertLess(picture.y(), 0)

        self.run_home(probe)

    def test_it_glides_after_the_focus_but_not_after_a_new_layout(self):
        def probe(win, client):
            if not self.qml("home.animated"):
                self.skipTest("This desktop has animations turned off")
            self.press(Qt.Key_Down, *[Qt.Key_Right] * 4)
            # The focus is there at once. The page follows it.
            self.assertEqual(self.focus(), "homeVoice")
            self.assertLess(self.lean()[0].x(), 3)
            self.assertGreater(self.settle(lambda: self.lean()[0].x() > 3)[0].x(), 10)
            seen = set()
            win.resize(1920, 1080)
            until = time.monotonic() + 0.6
            while time.monotonic() < until:
                seen.add(self.menu.mapToScene(QPointF()).x())
                QTest.qWait(5)
            self.assertGreater(max(seen), min(seen) + 10)
            self.assertLess(len(seen), 5)

        self.run_home(probe)

    def test_a_button_stays_under_the_mouse_that_presses_it(self):
        def probe(win, client):
            tile = win.findChild(QObject, "homeSettings")
            point = tile.mapToScene(tile.boundingRect().center()).toPoint()
            QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, point)
            self.assertEqual(self.focus(), "homeSettings")
            QTest.qWait(120)
            self.assertEqual(self.lean(), [QPointF(), QPointF()])
            # Let go elsewhere, so that nothing opens. The next key leads on from there.
            QTest.mouseMove(win, point + QPointF(0, 200).toPoint())
            QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, point + QPointF(0, 200).toPoint())
            self.press(Qt.Key_Right)
            self.assertEqual(self.focus(), "homeActivity")
            self.assertGreater(self.settle(lambda: self.lean()[0].x() > 0)[0].x(), 5)

        self.run_home(probe)

    def test_a_conversation_that_goes_away_brings_the_page_home(self):
        def probe(win, client):
            self.press(Qt.Key_Down, Qt.Key_Down, *[Qt.Key_Right] * 3)
            self.assertEqual(self.focus(), "homeRoom3")
            self.settle(lambda: self.lean()[0].x() > 5)
            # The page lets its list go while something else is open.
            self.qml("ui.resumeChat()")
            QTest.qWait(50)
            self.qml("ui.openHome()")
            QTest.qWait(300)
            self.assertEqual(self.focus(), "homeResume")
            self.assertEqual(self.settle(), [QPointF(), QPointF()])

        self.run_home(probe)

    def test_the_description_never_reaches_the_picture(self):
        def probe(win, client):
            words = win.findChild(QObject, "homeDescription")
            client.plugin.api = Site()
            client.plugin.emblem.heard(WITH)
            words.setProperty("text", "Everything in between. " * 20)
            self.press(Qt.Key_Down, *[Qt.Key_Right] * 4)
            self.settle(lambda: words.property("width") > 200)
            end = words.mapToScene(words.boundingRect().bottomRight()).x()
            self.assertLess(end, self.emblem.mapToScene(QPointF()).x())

        for size in ((1280, 720), (1024, 600), (2560, 1080)):
            with self.subTest(size):
                self.run_home(probe, size)

    def test_without_a_graphics_card_the_tiles_are_solid(self):
        def probe(win, client):
            self.assertFalse(self.qml("home.glass"))
            tile = win.findChild(QObject, "homeLive")
            self.assertEqual(tile.property("background").property("color").alphaF(), 1)

        self.run_home(probe)


class Still(Page):
    """KDE's libraries read their settings once for each process, so this has one of its own."""

    @unittest.skipUnless(os.environ.get(STILL), "Started by the test below")
    def test_nothing_leans(self):
        def probe(win, client):
            if self.qml("home.animated"):
                self.skipTest("This style does not follow the desktop's animation setting")
            self.press(Qt.Key_Down, *[Qt.Key_Right] * 4)
            self.assertEqual(self.focus(), "homeVoice")
            QTest.qWait(100)
            self.assertEqual(self.lean(), [QPointF(), QPointF()])

        (Path(self.home) / "kdeglobals").write_text("[KDE]\nAnimationDurationFactor=0\n")
        self.run_home(probe)


class Calm(unittest.TestCase):
    def test_the_page_stays_put_while_the_desktops_animations_are_off(self):
        paths = [
            str(Path(__file__).parents[1]),
            str(Path(__file__).parent),
            os.environ.get("PYTHONPATH", ""),
        ]
        env = {**os.environ, STILL: "1", "PYTHONPATH": os.pathsep.join(filter(None, paths))}
        run = subprocess.run(
            [sys.executable, __file__, "Still"], env=env, capture_output=True, text=True, timeout=120
        )
        self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == "__main__":
    unittest.main()
