"""A compositor can enter with a parked pointer even on a remote-only TV."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF, Qt
from PySide6.QtGui import QEnterEvent, QMouseEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config


def center(item):
    return item.mapToScene(item.boundingRect().center())


def enter(win, pos):
    QCoreApplication.sendEvent(win, QEnterEvent(pos, pos, win.mapToGlobal(pos)))


def move(win, pos):
    # QTest.mouseMove coalesces repeated positions unlike compositor events.
    event = QMouseEvent(
        QEvent.MouseMove, pos, win.mapToGlobal(pos), Qt.NoButton, Qt.NoButton, Qt.NoModifier
    )
    QCoreApplication.sendEvent(win, event)


class TvPointerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home))

    def test_stationary_pointer_and_mode_switch(self):
        def probe(win, client):
            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            QTest.qWait(260)
            live = win.findChild(QObject, "homeLive")
            point = center(live)
            enter(win, point)
            move(win, point + QPointF(1, 0))
            QTest.qWait(80)
            self.assertFalse(live.property("lit"))
            self.assertEqual(win.activeFocusItem().objectName(), "homeResume")
            move(win, point + QPointF(12, 0))
            QTest.qWait(80)
            self.assertTrue(live.property("hovered"))
            QTest.keyClick(win, Qt.Key_Down)
            win.resize(1240, 705)
            QTest.qWait(100)
            win.resize(1280, 720)
            QTest.qWait(100)
            self.assertFalse(live.property("lit"))
            self.assertEqual(win.activeFocusItem().objectName(), "homeChannels")

            # Switch without relaunching. Desktop controls still respond to
            # pointer entry and keep their hover while typing.
            client.setting("mode", "Desktop")
            QTest.qWait(200)
            settings = win.findChild(QObject, "sidebarSearch")
            self.assertTrue(settings.isVisible())
            settings.setProperty("hoverEnabled", True)
            point = center(settings)
            enter(win, point)
            move(win, point)
            QTest.qWait(80)
            self.assertTrue(settings.property("hovered"))
            QTest.keyClick(win, Qt.Key_Shift)
            self.assertTrue(settings.property("hovered"))
            client.setting("mode", "Bigscreen")
            QTest.qWait(160)
            self.assertFalse(settings.property("hovered"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_clip_tooltip_and_mouse_idle(self):
        def probe(win, client):
            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            QTest.qWait(260)
            clips = center(win.findChild(QObject, "homeClips"))
            enter(win, clips)
            QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, clips.toPoint())
            QTest.qWait(200)
            self.assertEqual(client.plugin.section, 1)
            cards = win.findChild(QObject, "pluginCards")
            expr = QQmlExpression(QQmlEngine.contextForObject(win), cards, "this.itemAtIndex(0)")
            tile, _ = expr.evaluate()
            save = tile.findChild(QObject, "clipSave0")
            # Expose the real control in the offline demo, including on Qt
            # styles that disable hover by default.
            save.setVisible(True)
            save.setProperty("hoverEnabled", True)
            tip = QQmlExpression(QQmlEngine.contextForObject(save), save, "QQC.ToolTip.visible")
            QTest.qWait(100)
            point = center(save)
            move(win, point)
            QTest.qWait(550)
            self.assertTrue(tip.evaluate()[0], tip.error().toString())
            QTest.keyClick(win, Qt.Key_Down)
            move(win, point)
            QTest.qWait(550)
            self.assertFalse(save.property("hovered"))
            self.assertFalse(tip.evaluate()[0])

            # Navigation also cancels a tooltip whose delay is still running.
            move(win, point - QPointF(9, 0))
            QTest.qWait(90)
            self.assertTrue(save.property("hovered"))
            QTest.keyClick(win, Qt.Key_Up)
            QTest.qWait(550)
            self.assertFalse(save.property("hovered"))
            self.assertFalse(tip.evaluate()[0])

            # With no remote key the hidden pointer still becomes idle, even
            # when the compositor reports that same position again.
            point += QPointF(9, 0)
            move(win, point)
            QTest.qWait(600)
            self.assertTrue(tip.evaluate()[0])
            for _ in range(5):
                move(win, point)
                QTest.qWait(460)
            self.assertFalse(save.property("hovered"))
            self.assertFalse(tip.evaluate()[0])

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_hover_does_not_steal_emoji_popup_selection(self):
        def probe(win, client):
            win.requestActivate()
            client.demo()
            client._got_emoji([dict(name="otter", id="first"), dict(name="acorn", id="second")], "")
            QTest.qWait(240)
            QTest.keyClick(win, Qt.Key_Select)
            QTest.qWait(180)
            QTest.keyClick(win, Qt.Key_E, Qt.ControlModifier)
            QTest.qWait(250)
            grid = win.findChild(QObject, "chatExpressions").findChild(QObject, "expressionGrid")
            self.assertTrue(grid.hasActiveFocus())
            expr = QQmlExpression(QQmlEngine.contextForObject(win), grid, "this.itemAtIndex(1)")
            second, _ = expr.evaluate()
            point = center(second)
            enter(win, point)
            move(win, point)
            QTest.qWait(60)
            self.assertEqual(grid.property("currentIndex"), 0)
            move(win, point + QPointF(7, 0))
            QTest.qWait(60)
            self.assertEqual(grid.property("currentIndex"), 1)
            QTest.keyClick(win, Qt.Key_Left)
            move(win, point + QPointF(7, 0))
            QTest.qWait(90)
            self.assertEqual(grid.property("currentIndex"), 0)
            QTest.keyClick(win, Qt.Key_Select)
            self.assertEqual(client.currentDraft(), ":otter:")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
