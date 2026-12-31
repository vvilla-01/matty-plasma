"""Long lists, words and blocks of code in the window. None of these tests looks at the time."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.conversations import grouped_channels
from matty.plugin import CLIPS


class Counted(list):
    """A list that knows how often it was read."""

    def __init__(self, rows):
        super().__init__(rows)
        self.reads = 0

    def __iter__(self):
        self.reads += 1
        return super().__iter__()


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def run_window(self, check):
        def probe(win, client):
            self.win, self.client = win, client
            win.showNormal()
            win.resize(1200, 800)
            client.demo()
            QTest.qWait(200)
            check()

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)

    def qml(self, code, item=None):
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), item or self.win, code)
        value, _ = expr.evaluate()
        self.assertFalse(expr.hasError(), expr.error().toString())
        return value

    def test_the_channels_are_read_once(self):
        def check():
            client = self.client
            row = client._channels[0]
            client._channels = [*client._channels, *(dict(row, id=f"more{n}") for n in range(40))]
            with patch("matty.client.conv.grouped_channels", wraps=grouped_channels) as read:
                client.navigation.emit()
                self.assertEqual(read.call_count, 1)
                rows = [row.get("id") for row in client.sidebarRows]
                self.assertGreater(len(rows), 40)
                shown = self.qml(
                    "sidebar.conversations.map(row=>row.type==='V' ? 'room' : row.id)"
                ).toVariant()
                self.assertEqual(shown, [*rows, *["room"] * self.qml("sidebar.rooms.length")])
                self.assertIn("room", shown)
                # What else changes about the plugin does not concern the channels.
                read.reset_mock()
                client.plugin.changed.emit()
                self.assertEqual(read.call_count, 0)

        self.run_window(check)

    def test_the_clips_with_the_most_votes_come_first(self):
        def check():
            plugin = self.client.plugin
            votes = [3, 0, 7, 3, *[1] * 40]
            clip = plugin._clips[0]
            rows = plugin._clips = Counted(dict(clip, id=f"c{n}", upvotes=v) for n, v in enumerate(votes))
            self.qml("ui.showPlugin()")
            plugin.selectSection(CLIPS)
            QTest.qWait(100)
            order = self.win.findChild(QObject, "pluginOrder")
            cards = self.win.findChild(QObject, "pluginCards")
            order.setProperty("currentIndex", 1)
            shown = self.qml("this.rows.map(clip=>clip.upvotes)", cards).toVariant()
            self.assertEqual(shown, sorted(votes, reverse=True))
            rows.reads = 0
            plugin.cardsChanged.emit()
            self.assertEqual(rows.reads, 1)
            order.setProperty("currentIndex", 0)
            self.assertEqual(self.qml("this.rows[0].id", cards), "c0")

        self.run_window(check)
