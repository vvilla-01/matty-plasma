"""Long lists, words and blocks of code in the window. None of these tests looks at the time."""

import json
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
from matty.formatting import LANGUAGES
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

    def newest(self, test, **fields):
        """Post a message with these fields. The item in its row for which the test is true."""
        post = dict(id="long", channel_id=self.client.channelId, user_id="finn", root_id="", message="")
        post.update(create_at=self.client.posts[-1]["create_at"] + 1, props={})
        self.client.updatePost(post | fields)
        QTest.qWait(150)
        find = """(function find(item) {
            if (item.visible && %s) return item
            for (const child of item.children) { const hit=find(child); if (hit) return hit }
            return null
        })(this.itemAtIndex(this.count-1))"""
        item = self.qml(find % test, self.win.findChild(QObject, "timeline"))
        self.assertIsNotNone(item, test)
        return item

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

    def test_the_code_of_a_message_has_colors_up_to_a_length(self):
        def check():
            known = self.qml("""Qt.createQmlObject('import QtQml; import org.kde.syntaxhighlighting as H;
                QtObject { function name(of) { return H.Repository.definitionForName(of).name } }', ui)""")
            for name in {*LANGUAGES.values()}:
                self.assertEqual(self.qml(f"this.name({name!r})", known), name)
            blocks = ["a = 1  # one\n" * lines for lines in (200, 190, 80)]
            text = "".join(f"```py\n{code}```\n" for code in blocks)
            for code, colored in zip(blocks, (True, False, True)):
                item = self.newest(f"item.text==={json.dumps(code.strip())}", message=text)
                # In PySide the text goes with the last name for the object that holds it.
                holder = item.property("textDocument")
                doc = holder.textDocument()
                colors = {
                    part.format.foreground().color().name() for part in doc.begin().layout().formats()
                }
                self.assertIs(len(colors) > 1, colored)

        self.run_window(check)

    def test_a_text_without_a_width_is_one_line(self):
        def check():
            word = "a" * 300
            for test, fields in (
                ('item.objectName==="postText-long"', dict(message=word)),
                (f'item.text==="{word}"', dict(message=f"```\n{word}\n```")),
                (f'item.html?.includes("{word}")', dict(props=dict(attachments=[dict(text=word)]))),
                (f'item.text==="{word}"', dict(props=dict(attachments=[dict(title=word)]))),
            ):
                item = self.newest(test, **fields)
                width = item.property("width")
                lines = item.property("contentHeight")
                item.setProperty("width", 0)
                line = item.property("contentHeight")
                self.assertLess(line, 60)
                self.assertGreater(lines, 1.5 * line)
                item.setProperty("width", width)
                self.assertEqual(item.property("contentHeight"), lines)

        self.run_window(check)
