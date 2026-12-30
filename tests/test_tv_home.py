"""The TV home has depth: its menu stays still, and the picture behind leans away from the focus."""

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
HOME = (0, 0)  # The picture in its own place.
MENU = (
    "homeServers",
    "homeActivity",
    "homeDescription",
    "homeUnreadSummary",
    "homeResume",
    "homeChannels",
    "homeVoice",
)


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
            self.picture = win.findChild(QObject, "homePicture")
            self.until(lambda: self.focus() == "homeResume" and self.qml("home.width") == win.width())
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
        """How far the picture is from its place on the page, to a tenth of a pixel."""
        return self.tenths(self.picture.mapToItem(self.picture.parentItem(), QPointF()))

    def goal(self):
        """Where the focus wants it."""
        return self.tenths(self.qml("home.lean"))

    def tenths(self, point):
        return round(point.x(), 1), round(point.y(), 1)

    def there(self):
        return all(abs(now - goal) < 0.15 for now, goal in zip(self.lean(), self.goal(), strict=True))

    def settle(self):
        self.until(self.there)
        return self.goal()

    def menu(self):
        """Where its parts are on the page. The one with the focus grows around its middle."""
        page = self.qml("home")
        parts = (self.win.findChild(QObject, name) for name in MENU)
        return [self.tenths(part.mapToItem(page, part.boundingRect().center())) for part in parts]

    def press(self, *keys):
        for key in keys:
            QTest.keyClick(self.win, key)

    def qml(self, code):
        expression = QQmlExpression(QQmlEngine.contextForObject(self.win), self.win, code)
        value, _ = expression.evaluate()
        self.assertFalse(expression.hasError(), expression.error().toString())
        return value


class Home(Page):
    def test_the_picture_leans_away_from_the_focus_and_the_menu_stays_still(self):
        def probe(win, client):
            menu = self.menu()
            self.press(Qt.Key_Down)
            before = self.settle()
            for name in ("homeDirect", "homeLive", "homeClips", "homeVoice"):
                self.press(Qt.Key_Right)
                self.assertEqual(self.focus(), name)
                now = self.settle()
                # Very subtle, but not lost on a TV of 1920 pixels, where this is half as much again.
                self.assertLess(now[0] - before[0], -3)
                self.assertGreater(now[0] - before[0], -0.006 * win.width())
                self.assertEqual(self.menu(), menu)
                before = now
            self.press(*[Qt.Key_Left] * 4)
            self.assertEqual(self.focus(), "homeChannels")
            self.press(Qt.Key_Up)
            self.assertEqual(self.focus(), "homeResume")
            self.assertEqual(self.settle(), HOME)
            self.assertEqual(self.menu(), menu)

        self.run_home(probe)

    def test_it_leans_up_and_down_too(self):
        def probe(win, client):
            menu = self.menu()
            self.press(Qt.Key_Up)
            self.assertEqual(self.focus(), "homeServers")
            self.assertGreater(self.settle()[1], 2)
            self.press(Qt.Key_Down, Qt.Key_Down, Qt.Key_Down)
            self.assertEqual(self.focus(), "homeRoom0")
            self.assertLess(self.settle()[1], -2)
            self.assertEqual(self.menu(), menu)

        self.run_home(probe)

    def test_it_glides_after_the_focus_but_not_after_a_new_layout(self):
        def probe(win, client):
            if not self.qml("home.animated"):
                self.skipTest("This desktop has animations turned off")
            win.findChild(QObject, "homeVoice").forceActiveFocus(Qt.TabFocusReason)
            # The focus is there at once. The picture follows it.
            self.assertEqual(self.focus(), "homeVoice")
            self.assertEqual(self.lean(), HOME)
            before = self.settle()
            self.assertLess(before[0], -10)
            # A new size changes the goal several times. The picture is never on its way there.
            win.resize(1920, 1080)
            while self.goal()[0] > 1.4 * before[0]:
                self.assertTrue(self.there())
                QTest.qWait(5)
            self.assertTrue(self.there())

        self.run_home(probe)

    def test_the_picture_comes_home_when_a_tile_goes_away(self):
        def probe(win, client):
            self.press(Qt.Key_Down, Qt.Key_Down, *[Qt.Key_Right] * 3)
            self.assertEqual(self.focus(), "homeRoom3")
            self.assertLess(self.settle()[0], -5)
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
            self.assertLess(self.settle()[0], -5)
            client.plugin._access = {}
            client.plugin.changed.emit()
            self.until(lambda: self.focus() == "homeResume")
            self.assertEqual(self.settle(), HOME)

        self.run_home(probe)

    def test_the_remote_works_when_the_focus_comes_back_to_a_page_that_is_gone(self):
        def probe(win, client):
            resume = win.findChild(QObject, "homeResume")
            self.press(Qt.Key_Return)
            self.until(lambda: not self.qml("home.visible"))
            # A dialog that closes late gives the focus to what had it before.
            resume.forceActiveFocus()
            self.assertEqual(self.focus(), "homeResume")
            self.press(Qt.Key_Down)
            self.assertTrue(win.activeFocusItem().isVisible(), self.focus())
            self.qml("ui.openHome()")
            self.until(lambda: self.focus() == "homeResume" and self.qml("home.visible"))
            self.press(Qt.Key_Up)
            self.assertEqual(self.focus(), "homeServers")
            self.press(Qt.Key_Return)
            self.until(lambda: self.focus() == "mainActionButton")
            resume.forceActiveFocus()
            self.press(Qt.Key_Select)
            self.assertEqual(self.focus(), "mainActionButton")
            self.press(Qt.Key_Down)
            self.assertEqual(self.focus(), "demoButton")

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
            emblem = win.findChild(QObject, "homeEmblem")
            self.assertLess(end, emblem.mapToScene(QPointF()).x())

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
    def test_the_picture_stays_put_while_the_desktops_animations_are_off(self):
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
