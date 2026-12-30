"""The TV home has depth: its menu leans after the focus, and the picture behind leans the other way."""

import math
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
HOME = [(0, 0), (0, 0)]  # The menu and the picture in their own places.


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
            self.menu, self.emblem = (win.findChild(QObject, name) for name in ("homeMenu", "homeEmblem"))
            self.until(lambda: self.focus() == "homeResume" and self.menu.width() > size[0] / 2)
            self.assertEqual(self.settle(), HOME)
            probe(win, client)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=wrapped), 0)

    def until(self, check):
        end = time.monotonic() + 20
        while not check():
            self.assertLess(time.monotonic(), end)
            QTest.qWait(10)

    def focus(self):
        item = self.win.activeFocusItem()
        return item.objectName() if item else ""

    def lean(self):
        """How far the menu and the picture are from their places on the page."""
        moved = [item.mapToItem(item.parentItem(), QPointF()) - item.position() for item in self.planes()]
        return [(round(at.x(), 3), round(at.y(), 3)) for at in moved]

    def planes(self):
        return self.menu, self.emblem

    def goal(self):
        """Where the focus wants them. Text is sharp only on whole pixels."""
        way = self.qml("home.lean")
        return [
            tuple(math.floor(part * self.qml(depth) + 0.5) for part in (way.x(), way.y()))
            for depth in ("home.near", "home.far")
        ]

    def settle(self):
        self.until(lambda: self.lean() == self.goal())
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
                now = self.settle()
                menu, picture = (new[0] - old[0] for new, old in zip(now, before, strict=True))
                # Very subtle, but not lost on a TV of 1920 pixels, where this is half as much again.
                self.assertGreaterEqual(menu, 1)
                self.assertLess(menu, 0.0025 * win.width())
                self.assertLessEqual(picture, -3)
                self.assertGreater(picture, -0.006 * win.width())
                before = now
            # All of the menu is still on the screen, with some room beside it.
            voice = win.findChild(QObject, "homeVoice")
            edge = voice.mapToScene(voice.boundingRect().bottomRight()).x()
            self.assertLess(edge, win.width() - 0.015 * win.width())
            self.press(*[Qt.Key_Left] * 4)
            self.assertEqual(self.focus(), "homeChannels")
            self.press(Qt.Key_Up)
            self.assertEqual(self.focus(), "homeResume")
            self.assertEqual(self.settle(), HOME)

        self.run_home(probe)

    def test_up_and_down_lean_too(self):
        def probe(win, client):
            self.press(Qt.Key_Up)
            self.assertEqual(self.focus(), "homeServers")
            (_, menu), (_, picture) = self.settle()
            self.assertLess(menu, 0)
            self.assertGreater(picture, 0)
            self.press(Qt.Key_Down, Qt.Key_Down, Qt.Key_Down)
            self.assertEqual(self.focus(), "homeRoom0")
            (_, menu), (_, picture) = self.settle()
            self.assertGreater(menu, 0)
            self.assertLess(picture, 0)

        self.run_home(probe)

    def test_it_glides_after_the_focus_but_not_after_a_new_layout(self):
        def probe(win, client):
            if not self.qml("home.animated"):
                self.skipTest("This desktop has animations turned off")
            win.findChild(QObject, "homeVoice").forceActiveFocus(Qt.TabFocusReason)
            # The focus is there at once. The page follows it.
            self.assertEqual(self.focus(), "homeVoice")
            self.assertEqual(self.lean(), HOME)
            before = self.settle()
            self.assertGreater(before[0][0], 5)
            # A new size changes the goal several times. Nothing is ever on its way there.
            win.resize(1920, 1080)
            while self.menu.width() < 1700:
                self.assertEqual(self.lean(), self.goal())
                self.until(lambda: self.goal() != before or self.menu.width() > 1700)
            self.assertEqual(self.lean(), self.goal())
            self.assertGreater(self.lean()[0][0], before[0][0])

        self.run_home(probe)

    def test_a_button_stays_under_the_mouse_that_presses_it(self):
        def probe(win, client):
            tile = win.findChild(QObject, "homeSettings")
            point = tile.mapToScene(tile.boundingRect().center()).toPoint()
            QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, point)
            self.assertEqual(self.focus(), "homeSettings")
            self.assertEqual(self.goal(), HOME)
            self.assertEqual(self.lean(), HOME)
            # Let go elsewhere, so that nothing opens. The next key leads on from there.
            QTest.mouseMove(win, point + QPointF(0, 200).toPoint())
            QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, point + QPointF(0, 200).toPoint())
            self.press(Qt.Key_Right)
            self.assertEqual(self.focus(), "homeActivity")
            self.assertGreater(self.settle()[0][0], 2)

        self.run_home(probe)

    def test_the_page_comes_home_when_a_tile_goes_away(self):
        def probe(win, client):
            self.press(Qt.Key_Down, Qt.Key_Down, *[Qt.Key_Right] * 3)
            self.assertEqual(self.focus(), "homeRoom3")
            self.assertGreater(self.settle()[0][0], 2)
            # A narrow window has room for three.
            win.resize(680, 720)
            self.until(lambda: self.focus() == "homeResume")
            self.assertEqual(self.settle(), HOME)
            # One more leaves the focus where it is.
            self.press(Qt.Key_Down, Qt.Key_Down, Qt.Key_Right)
            self.assertEqual(self.focus(), "homeRoom1")
            win.resize(1280, 720)
            self.until(lambda: self.qml("home.others.length") == 4)
            self.assertEqual(self.focus(), "homeRoom1")
            self.press(Qt.Key_Right)
            self.assertEqual(self.focus(), "homeRoom2")
            # Matty Plugin is turned off on the server. The remote must still work.
            self.press(Qt.Key_Up)
            self.assertEqual(self.focus(), "homeLive")
            self.assertGreater(self.settle()[0][0], 2)
            client.plugin._access = {}
            client.plugin.changed.emit()
            self.until(lambda: self.focus() == "homeResume")
            self.assertEqual(self.settle(), HOME)

        self.run_home(probe)

    def test_a_conversation_opened_from_the_page_is_the_one_to_resume(self):
        def probe(win, client):
            self.press(Qt.Key_Down, Qt.Key_Down, Qt.Key_Right)
            self.assertEqual(self.focus(), "homeRoom1")
            self.press(Qt.Key_Return)
            self.until(lambda: not self.qml("home.visible"))
            self.qml("ui.openHome()")
            self.until(lambda: self.focus() == "homeResume")
            self.assertEqual(self.settle(), HOME)

        self.run_home(probe)

    def test_the_description_never_reaches_the_picture(self):
        def probe(win, client):
            words = win.findChild(QObject, "homeDescription")
            client.plugin.api = Site()
            client.plugin.emblem.heard(WITH)
            words.setProperty("text", "Everything in between. " * 20)
            self.press(Qt.Key_Down, *[Qt.Key_Right] * 4)
            self.until(lambda: words.property("width") > 200)
            self.settle()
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
            self.assertFalse(self.qml("home.animated"))
            self.press(Qt.Key_Down, *[Qt.Key_Right] * 4)
            self.assertEqual(self.focus(), "homeVoice")
            self.assertEqual(self.lean(), HOME)
            self.assertEqual(self.goal(), HOME)

        (Path(self.home) / "kdeglobals").write_text("[KDE]\nAnimationDurationFactor=0\n")
        self.run_home(probe)


class Calm(unittest.TestCase):
    def test_the_page_stays_put_while_the_desktops_animations_are_off(self):
        paths = [
            str(Path(__file__).parents[1]),
            str(Path(__file__).parent),
            os.environ.get("PYTHONPATH", ""),
        ]
        # Only this style follows the setting. The package requires it.
        style = {"QT_QUICK_CONTROLS_STYLE": "org.kde.desktop"}
        env = {**os.environ, **style, STILL: "1", "PYTHONPATH": os.pathsep.join(filter(None, paths))}
        run = subprocess.run(
            [sys.executable, __file__, "Still"], env=env, capture_output=True, text=True, timeout=120
        )
        self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == "__main__":
    unittest.main()
