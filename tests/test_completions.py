"""The list above the chat bar: who and what it offers, its keys, and its rows like those of KDE's file manager."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor
from PySide6.QtQml import QJSValue, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.extras import command_rows


def person(name, first, last, status="offline"):
    return dict(id=name, username=name, first_name=first, last_name=last, status=status)


PEOPLE = [
    person("marten", "Ada", "Brook", "online"),
    person("jo", "Marta", "Silva"),
    person("zed", "Elmar", "Ito"),
    person("theresa", "Theresa", "Lund"),
    person("here2", "Uma", "West"),
]


def below(item):
    for child in item.childItems():
        yield child
        yield from below(child)


def entry(item):
    value = item.property("modelData")
    value = value.toVariant() if isinstance(value, QJSValue) else value
    return value if isinstance(value, dict) else {}


class Completions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))

    def run_window(self, check, mode="Desktop", people=PEOPLE):
        def probe(win, client):
            self.win, self.client = win, client
            client.demo()
            if people:
                client._members = people
            win.showNormal()
            win.resize(1180, 760)
            win.requestActivate()
            QTest.qWait(300)
            self.editor = win.findChild(QQuickItem, "composer")
            self.box = win.findChild(QQuickItem, "completionList")
            self.write("")
            check()

        self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)

    def qml(self, expression):
        query = QQmlExpression(QQmlEngine.contextForObject(self.win), self.win, expression)
        value, undefined = query.evaluate()
        self.assertFalse(query.hasError(), query.error().toString())
        return None if undefined else value

    def write(self, text):
        self.editor.forceActiveFocus()
        self.editor.setProperty("text", "")
        QTest.qWait(10)
        self.type(text)

    def type(self, text):
        for letter in text:
            QTest.keyClick(self.win, letter)
        QTest.qWait(30)

    def press(self, key, modifiers=Qt.NoModifier):
        QTest.keyClick(self.win, key, modifiers)
        QTest.qWait(20)

    def rows(self):
        found = [i for i in below(self.box) if i.isVisible() and "title" in entry(i)]
        return sorted(found, key=lambda i: i.property("index"))

    def titles(self):
        return [entry(row)["title"] for row in self.rows()] if self.box.isVisible() else []

    def sent(self):
        return [p["message"] for p in self.client.posts]

    def test_people_are_found_by_either_name_and_the_best_come_first(self):
        def check():
            def names(prefix):
                return [row["name"] for row in self.client.matches("@", prefix)]

            self.assertEqual(names(""), [p["username"] for p in PEOPLE])
            # The beginning of the user name, of a word of the name, and then anything else.
            self.assertEqual(names("Mar"), ["marten", "jo", "zed"])
            self.assertEqual(names("lu"), ["theresa"])
            self.assertEqual(names("nobody"), [])
            self.client._members = [person(f"user{i}", "", "") for i in range(90)]
            self.assertEqual(len(names("user")), 40)

        self.run_window(check)

    def test_only_a_name_that_is_not_complete_waits_for_enter(self):
        def check():
            def picked(trigger, prefix):
                return [row["name"] for row in self.client.matches(trigger, prefix) if row.get("pick")]

            self.assertEqual(picked("@", "ma"), ["marten"])
            self.assertEqual(picked("@", "MARTEN"), [])
            # Found in the middle only.
            self.assertEqual(picked("@", "lmar"), [])
            # These speak to everybody.
            self.assertEqual(picked("@", "here"), [])
            self.assertEqual(picked("@", "her"), ["here2"])
            self.client._members = [person("all.b", "Allen", "B")]
            self.assertEqual(picked("@", "al"), ["all.b"])
            self.assertEqual(picked("@", "all."), [], "At the end of a sentence")
            # ":D" is a face, and "~5" is a number.
            self.assertEqual(picked(":", "D"), [])
            self.assertEqual(picked("~", ""), [])

        self.run_window(check)

    def test_nobody_gets_in_front_of_a_whole_name(self):
        def check():
            # The one who is online and comes first has the longer name.
            self.client._members = [person("victor2", "Aaron", "A"), person("victor", "Victor", "V")]
            rows = self.client.matches("@", "victor")
            self.assertEqual([row["name"] for row in rows], ["victor", "victor2"])
            self.assertFalse(any(row.get("pick") for row in rows), "Enter sends")
            self.assertEqual(
                [row["name"] for row in self.client.matches("@", "vict")], ["victor2", "victor"]
            )
            # The full stop ends a sentence, and can also be in a name.
            self.client._members[0] = person("victor.b", "Aaron", "A")
            self.assertEqual([row.get("pick") for row in self.client.matches("@", "victor.")], [False])
            self.assertEqual([row.get("pick") for row in self.client.matches("@", "victor.b")], [False])
            # Nor is somebody who is not in this channel taken for another.
            self.client._members = [person("zoe.k", "Zoe", "K")]
            self.assertTrue(self.client.matches("@", "zoe")[0]["pick"])
            self.client.users["z"] = person("zoe", "Zoe", "Z")
            self.assertFalse(self.client.matches("@", "zoe")[0]["pick"])

        self.run_window(check)

    def test_a_name_stays_in_its_line(self):
        def check():
            self.client._members = [
                {"id": "1", "username": "eve", "nickname": "Victor Villa\n\n\u202e\n"},
                {"id": "2", "username": "mallory", "nickname": "\n\u202e\n"},
            ]
            self.assertEqual(
                [row["title"] for row in self.client.matches("@", "")], ["Victor Villa", "mallory"]
            )

        self.run_window(check)

    def test_rows_show_picture_and_names_over_changing_grounds(self):
        def check():
            self.assertFalse(self.box.isVisible())
            self.write("Hello @")
            rows = self.rows()
            self.assertEqual(
                self.titles(), ["Ada Brook", "Marta Silva", "Elmar Ito", "Theresa Lund", "Uma West"]
            )
            self.assertEqual(entry(rows[0])["hint"], "@marten")
            plain, other = self.win.property("bg"), self.win.property("stripe")
            self.assertNotEqual(plain, other)
            self.assertEqual([row.property("ground") for row in rows], [plain, other, plain, other, plain])
            for row in rows:
                self.assertTrue(any(i.metaObject().className().startswith("Avatar") for i in below(row)))
            # It lies over the messages, begins at the word, and moves nothing.
            bar = self.box.parentItem()
            self.assertLess(self.box.y() + self.box.height(), 0)
            at = self.editor.mapToItem(bar, QPointF(0, 0)).x()
            self.assertGreater(self.box.x(), at)
            self.assertLessEqual(self.box.x() + self.box.width(), bar.width())
            top = bar.mapToScene(QPointF(0, 0)).y()
            self.press(Qt.Key_Escape)
            self.assertEqual(bar.mapToScene(QPointF(0, 0)).y(), top)

        self.run_window(check)

    def test_own_themes_have_stripes_too(self):
        def check():
            for theme in ("Light", "Dim", "OLED", "System"):
                self.client.setting("theme", theme)
                QTest.qWait(50)
                plain, other = QColor(self.win.property("bg")), QColor(self.win.property("stripe"))
                apart = abs(plain.lightness() - other.lightness())
                self.assertTrue(4 <= apart <= 20, f"{theme}: {apart}")

        self.run_window(check)

    def test_the_keys_choose_take_and_close(self):
        def check():
            self.write("Hi @")
            self.assertEqual(self.box.property("current"), 0)
            self.press(Qt.Key_Down)
            self.press(Qt.Key_Down)
            self.press(Qt.Key_Up)
            self.assertEqual(self.box.property("current"), 1)
            self.press(Qt.Key_Return)
            self.assertEqual(self.editor.property("text"), "Hi @jo ")
            self.assertFalse(self.box.isVisible())
            self.assertTrue(self.editor.property("activeFocus"))

            self.write("@")
            self.press(Qt.Key_Up)
            self.press(Qt.Key_Tab)
            self.assertEqual(self.editor.property("text"), "@here2 ")

            # Closed for this word. The next one may ask again.
            self.write("@ma")
            self.press(Qt.Key_Escape)
            self.assertTrue(self.editor.property("activeFocus"))
            self.press(Qt.Key_R)
            self.assertFalse(self.box.isVisible())
            self.type(" @z")
            self.assertEqual(self.titles(), ["Elmar Ito"])

            # Away from the word there is nothing to complete.
            self.press(Qt.Key_Home)
            self.assertFalse(self.box.isVisible())

        self.run_window(check)

    def test_enter_sends_what_is_complete(self):
        def check():
            for text in ("@marten", "fine :D", "@here"):
                with self.subTest(text):
                    self.write(text)
                    self.assertEqual(self.box.property("current"), -1)
                    self.press(Qt.Key_Return)
                    self.assertEqual(self.sent()[-1], text)
                    self.assertEqual(self.editor.property("text"), "")
            # With Ctrl it always sends.
            self.write("@ma")
            self.press(Qt.Key_Return, Qt.ControlModifier)
            self.assertEqual(self.sent()[-1], "@ma")

        self.run_window(check)

    def test_a_click_takes_a_row_and_the_chat_bar_keeps_the_focus(self):
        def check():
            self.write("@")
            row = self.rows()[3]
            QTest.mouseClick(
                self.win,
                Qt.LeftButton,
                Qt.NoModifier,
                row.mapToScene(row.boundingRect().center()).toPoint(),
            )
            QTest.qWait(30)
            self.assertEqual(self.editor.property("text"), "@theresa ")
            self.assertTrue(self.editor.property("activeFocus"))

        self.run_window(check)

    def test_a_long_list_scrolls_and_a_small_window_shows_less(self):
        def check():
            view = self.box.findChild(QQuickItem, "completions")
            self.write("@user")
            high = self.box.property("rowHeight")
            self.assertEqual(view.height(), 8.5 * high)
            self.press(Qt.Key_Up)
            self.assertEqual(self.box.property("current"), 39)
            self.assertGreater(view.property("contentY"), 0)
            self.win.resize(620, 330)
            QTest.qWait(200)
            self.assertGreaterEqual(self.box.mapToScene(QPointF(0, 0)).y(), 0)
            self.assertLess(view.height(), 8 * high)

        self.run_window(check, people=[person(f"user{i:02}", "", "") for i in range(60)])

    def test_channels_emoji_and_commands_use_the_same_list(self):
        def check():
            self.write("~")
            self.assertTrue(self.titles())
            self.assertTrue(all(entry(row)["hint"].startswith("~") for row in self.rows()))
            self.write(":rocke")
            self.assertEqual(self.titles()[0], "rocket")
            self.press(Qt.Key_Tab)
            self.assertFalse(self.box.isVisible())
            self.write("/a")
            self.client.extras._suggestions = command_rows(
                [{"Complete": "away", "Hint": "", "Description": "Set your status away"}]
            )
            self.client.extras.suggestionsChanged.emit()
            QTest.qWait(30)
            self.assertEqual(self.titles(), ["/away"])
            self.press(Qt.Key_Tab)
            self.assertEqual(self.editor.property("text"), "/away ")

        self.run_window(check)

    def test_television_keeps_its_rows(self):
        def check():
            self.write("@")
            self.assertFalse(self.box.isVisible())
            rows = [i for i in below(self.win.contentItem()) if "insert" in entry(i)]
            labels = [i.property("text") for i in sorted(rows, key=lambda i: i.y())]
            self.assertEqual([label.strip() for label in labels], [f"@{p['username']}" for p in PEOPLE])

        self.run_window(check, "Bigscreen")


if __name__ == "__main__":
    unittest.main()
