"""Explore personal activity on Bigscreen and desktop without sending requests."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject, Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config


class Activity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def prepare(self, win, client):
        win.showNormal()
        win.resize(960, 540)
        win.requestActivate()
        client.demo()
        client._demoPosts["lounge"][3]["message"] = "@leo " + "Will you join us for the game? " * 4
        client._demoPosts["studio-chat"][0]["message"] = "@leo different team"
        client.flagged.add("lounge1")
        QTest.qWait(260)

    def check_rows(self, win, client):
        self.assertEqual([p["id"] for p in client.results], ["lounge8", "lounge4"])
        view = win.findChild(QObject, "finderResults")
        expr = QQmlExpression(
            QQmlEngine.contextForObject(win),
            view,
            """this.itemAtIndex(0).author==="Mara Chen" && this.itemAtIndex(0).channel==="# lounge"
               && [0,1].every(i=>this.itemAtIndex(i).height>=this.itemAtIndex(i).contentItem.implicitHeight)
               && this.itemAtIndex(1).y>=this.itemAtIndex(0).height""",
        )
        ok, _ = expr.evaluate()
        self.assertFalse(expr.hasError(), expr.error().toString())
        self.assertTrue(ok)

    def test_activity_from_home_with_only_the_remote(self):
        def probe(win, client):
            self.prepare(win, client)
            up, down, left, right, ok, back = (
                Qt.Key_Up,
                Qt.Key_Down,
                Qt.Key_Left,
                Qt.Key_Right,
                Qt.Key_Select,
                Qt.Key_Back,
            )

            def press(*keys):
                for key in keys:
                    QTest.keyClick(win, key)
                    QTest.qWait(270 if key in (ok, back) else 60)

            press(up, right, right, right, ok)
            self.assertEqual(win.activeFocusItem().objectName(), "activity-mentions")
            self.check_rows(win, client)
            press(right, ok, down)
            self.assertEqual(win.activeFocusItem().objectName(), "unreadThreadsOnly")
            self.assertEqual([p["id"] for p in client.results], ["lounge2"])
            press(ok)
            self.assertFalse(client.results)
            press(up, right, ok)
            self.assertEqual([p["id"] for p in client.results], ["lounge1"])
            press(left, left, ok)
            self.check_rows(win, client)
            press(back)
            self.assertEqual(win.activeFocusItem().objectName(), "homeActivity")
            press(ok, down, down)
            self.assertEqual(win.activeFocusItem().objectName(), "finderResult-lounge4")
            press(ok)
            self.assertEqual((client.channelId, client.rootId), ("lounge", "lounge2"))
            self.assertTrue(win.findChild(QObject, "timeline").hasActiveFocus())

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_desktop_sidebar_and_tab_click(self):
        def probe(win, client):
            self.prepare(win, client)

            def click(name):
                item = win.findChild(QObject, name)
                point = item.mapToScene(item.boundingRect().center())
                QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, point.toPoint())
                QTest.qWait(260)

            click("sidebarMentions")
            self.check_rows(win, client)
            click("activity-saved")
            self.assertEqual([p["id"] for p in client.results], ["lounge1"])

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)
