"""Wheel, touchpad, scroll bars and the opening of chats in the desktop layout."""

import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QCoreApplication, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QWheelEvent
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config

QML = Path(__file__).resolve().parents[1] / "matty/qml"
VIEWS = re.compile(r"\b(?:ListView|GridView|TableView|TreeView|Flickable|ScrollView) *\{")
WHEELS = re.compile(r"\b(?:WheelScroll|TimelineScroll) *\{")
# Only the television layout opens these, and the picture viewer pans by hand.
OTHER = {"TvEmojiSections.qml", "TvMediaPicker.qml", "Gallery.qml"}
NESTED = b"""
import QtQuick
Flickable {
    id: page
    width: 300; height: 200; contentWidth: 300; contentHeight: 1000
    WheelScroll { view: page }
    ListView {
        id: list
        objectName: "inner"
        width: 300; height: 100; model: 5
        delegate: Item { width: 300; height: 40 }
        WheelScroll { view: list }
    }
}
"""


class Files(unittest.TestCase):
    def test_every_list_and_page_has_the_shared_wheel(self):
        for path in sorted(QML.glob("*.qml")):
            if path.name in OTHER or path.name == "TimelineScroll.qml":
                continue
            with self.subTest(path.name):
                text = path.read_text()
                self.assertEqual(len(VIEWS.findall(text)), len(WHEELS.findall(text)))


class Scrolling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))

    def run_window(self, probe, mode="Desktop"):
        def start(win, client):
            self.win, self.client = win, client
            win.showNormal()
            win.resize(1100, 640)
            win.requestActivate()
            client.demo()
            for channel in ("lounge", "gaming"):
                client._demoPosts[channel] = [
                    dict(
                        id=f"{channel}{i}",
                        channel_id=channel,
                        user_id="finn" if i % 2 else "mara",
                        create_at=1700000000000 + i * 60000,
                        root_id="",
                        message=f"{i} " + "Several words that wrap over a few lines. " * (1 + i % 4),
                    )
                    for i in range(60)
                ]
            client.selectChannel("lounge")
            self.settle(lambda: self.qml("messages.count===60 && !turn.moving && !chatMotion.running"))
            QTest.qWait(150)
            probe()

        self.assertEqual(_window(self.app, Config(), mode, probe=start), 0)

    def settle(self, done, seconds=4):
        end = time.monotonic() + seconds
        while not done() and time.monotonic() < end:
            QTest.qWait(20)
        self.assertTrue(done())

    def find(self, name, item=None):
        item = item or self.win.contentItem()
        if item.objectName() == name:
            return item
        return next((found for child in item.childItems() if (found := self.find(name, child))), None)

    def qml(self, code, item=None):
        item = item or self.find("timeline")
        expr = QQmlExpression(QQmlEngine.contextForObject(item), item, code)
        value = expr.evaluate()[0]
        self.assertFalse(expr.hasError(), expr.error().toString())
        return value

    def wheel(self, point, clicks, phase=Qt.NoScrollPhase, angle=120, pixels=15):
        """What Qt's Wayland plugin sends for each click of a plain mouse wheel."""
        for _ in range(abs(clicks)):
            sign = -1 if clicks > 0 else 1
            event = QWheelEvent(
                QPointF(point),
                QPointF(self.win.mapToGlobal(QPointF(point).toPoint())),
                QPoint(0, pixels * sign),
                QPoint(0, angle * sign),
                Qt.NoButton,
                Qt.NoModifier,
                phase,
                False,
            )
            event.setTimestamp(int(time.monotonic() * 1000))
            QCoreApplication.sendEvent(self.win, event)
            QTest.qWait(10)

    def drag(self, start, distance):
        start = start.toPoint()
        QTest.mousePress(self.win, Qt.LeftButton, Qt.NoModifier, start)
        for step in range(1, 9):
            QTest.mouseMove(self.win, start + QPoint(0, distance * step // 8))
            QTest.qWait(10)
        QTest.mouseRelease(self.win, Qt.LeftButton, Qt.NoModifier, start + QPoint(0, distance))
        QTest.qWait(100)

    def middle(self, item):
        return item.mapToScene(QPointF(item.width() / 2, item.height() / 2))

    def test_wheel_in_the_chat(self):
        def probe():
            timeline = self.find("timeline")
            point = self.middle(timeline)
            still = "!motion.running && !turn.moving"
            place = "itemAtIndex(count-1).mapToItem(messages,0,0).y"
            self.assertTrue(self.qml("atYEnd"))
            self.assertEqual(self.qml("motion.bar.opacity"), 0)

            # Three quick clicks add up to three times one click.
            step = self.qml("motion.wheelStep")
            self.assertAlmostEqual(step, self.qml("40*Qt.styleHints.wheelScrollLines*ui.scale"))
            start = self.qml(place)
            self.wheel(point, -3)
            self.assertTrue(self.qml("motion.lately"))
            self.settle(lambda: self.qml(still))
            self.assertAlmostEqual(self.qml(place) - start, 3 * step, delta=1.5)
            self.assertFalse(self.client.atEnd)

            # The end is the end, with nothing to spring back from.
            lowest = []
            timeline.contentYChanged.connect(lambda: lowest.append(self.qml(place)))
            self.wheel(point, 12)
            self.settle(lambda: self.qml(still))
            self.assertAlmostEqual(self.qml(place), start, delta=1.5)
            self.assertGreaterEqual(min(lowest), start - 1.5)
            self.assertTrue(self.client.atEnd)

            # A mouse is no finger.
            offset = timeline.property("contentY")
            self.drag(point, 160)
            self.assertEqual(timeline.property("contentY"), offset)
            self.settle(lambda: self.qml("motion.bar.opacity===0"))

        self.run_window(probe)

    def test_touchpad_in_the_chat(self):
        def probe():
            timeline = self.find("timeline")
            point = self.middle(timeline)
            place = "itemAtIndex(count-1).mapToItem(messages,0,0).y"
            start = self.qml(place)
            self.wheel(point, 1, Qt.ScrollBegin, 0, 0)
            self.wheel(point, -10, Qt.ScrollUpdate, 16, 8)
            self.assertAlmostEqual(self.qml(place) - start, 80 * self.qml("ui.scale"), delta=1.5)
            self.assertTrue(self.qml("motion.gesture"))
            self.wheel(point, 1, Qt.ScrollEnd, 0, 0)
            self.settle(lambda: self.qml("!motion.running"))
            self.assertGreaterEqual(self.qml(place) - start, 78 * self.qml("ui.scale"))

        self.run_window(probe)

    def test_wheel_inside_an_open_dialog(self):
        # The layer against burn-in lies over every dialog. Qt gives the wheel
        # to nobody if that layer counts as the item under the pointer.
        def probe():
            self.win.resize(1100, 420)  # Its longest page fits into a usual window.
            self.qml("ui.settings()")
            self.qml("preferences.turnTo(4)")
            QTest.qWait(300)
            behind = self.find("timeline").property("contentY")
            page = self.find("prefsView").property("contentItem")
            self.assertGreater(page.property("contentHeight"), page.height() + 200)
            start = page.property("contentY")
            self.wheel(self.middle(page), 2)
            step = self.qml("motion.wheelStep")
            self.settle(lambda: abs(page.property("contentY") - start - 2 * step) < 1.5)
            self.assertEqual(self.find("timeline").property("contentY"), behind)
            self.assertFalse(self.qml("ui.activeFocusItem===null"))

        self.run_window(probe)

    def test_inner_list_hands_over_at_its_end(self):
        def probe():
            context = QQmlEngine.contextForObject(self.find("timeline"))
            component = QQmlComponent(context.engine())
            component.setData(NESTED, QUrl.fromLocalFile(str(QML / "Nested.qml")))
            page = component.create(context)
            self.assertIsNotNone(page, component.errorString())
            page.setParentItem(self.win.contentItem())
            page.setZ(1000)
            QTest.qWait(50)
            inner = self.find("inner", page)
            point = page.mapToScene(QPointF(100, 50))
            self.wheel(point, 1)
            self.settle(lambda: inner.property("contentY") == 100)
            self.assertEqual(page.property("contentY"), 0)
            # More clicks of the same turn stay here, a new turn goes on outside.
            self.wheel(point, 2)
            self.assertEqual(page.property("contentY"), 0)
            QTest.qWait(350)
            self.wheel(point, 1)
            self.settle(lambda: page.property("contentY") > 90)
            self.assertEqual(inner.property("contentY"), 100)

        self.run_window(probe)

    def test_switching_chats_leaves_nothing_behind(self):
        def probe():
            for action in (
                lambda: self.client.selectChannel("gaming"),
                lambda: self.client.thread("gaming3"),
                lambda: self.client.thread(""),
                lambda: (self.client.selectChannel("lounge"), self.client.selectChannel("gaming")),
            ):
                action()
                self.settle(lambda: self.qml("!turn.moving && !turn.waiting && turn.shade===1"))
                self.assertTrue(self.qml("turn.offset===0 && !turn.enabled && !chatMotion.running"))
                self.assertTrue(self.client.atEnd)

        self.run_window(probe)

    def test_television_keeps_its_own_scrolling(self):
        def probe():
            self.assertIsNone(self.qml("motion.bar"))
            self.assertEqual(self.qml("messages.acceptedButtons"), Qt.LeftButton.value)
            self.assertFalse(self.qml("turn.able || turn.enabled"))
            self.assertEqual(self.qml("chatMotion.scene"), "lounge/")

        self.run_window(probe, "Bigscreen")


if __name__ == "__main__":
    unittest.main()
