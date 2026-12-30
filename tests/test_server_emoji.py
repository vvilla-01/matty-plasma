"""Invoke the chat emoji button in the real offline application window."""

import os
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QBuffer, QCoreApplication, QEvent, QIODevice, QMetaObject, QObject, Qt
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.media import image_source


class ServerEmojiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def wait_picker(self, picker, opened):
        # Qt reports visible during both transitions. Focus is set onOpened.
        for _ in range(60):
            if picker.property("opened" if opened else "visible") == opened:
                return
            QTest.qWait(25)
        self.fail(f"{picker.objectName()} did not finish its transition (opening={opened})")

    def test_bigscreen_quick_insertion_and_full_picker(self):
        def probe(win, client):
            client.demo()
            client._got_emoji([dict(name="otter", id="first"), dict(name="acorn", id="second")], "")
            win.requestActivate()
            QTest.qWait(170)
            QTest.keyClick(win, Qt.Key_Select)
            QTest.qWait(180)
            editor = QQmlEngine.contextForObject(win).contextProperty("emojiEditor")
            button = win.findChild(QObject, "chat-emotes")
            self.assertTrue(button.property("visible"))
            button.forceActiveFocus(Qt.TabFocusReason)

            def press(key):
                if key == Qt.Key_Select:
                    QCoreApplication.postEvent(
                        win, QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0)
                    )
                elif key == Qt.Key_Close:
                    QCoreApplication.postEvent(win, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier))
                else:
                    QTest.keyClick(win, key)
                QTest.qWait(260)

            press(Qt.Key_Select)
            picker = win.findChild(QObject, "chatExpressions")
            self.wait_picker(picker, True)
            self.assertTrue(picker.property("quick"))
            self.assertTrue(picker.findChild(QObject, "expressionGrid").property("activeFocus"))
            press(Qt.Key_Select)
            press(Qt.Key_Right)
            press(Qt.Key_Select)
            self.assertEqual(client.currentDraft(), ":otter::acorn:")
            self.assertEqual(editor.message(), client.currentDraft())
            self.assertEqual(client.recentEmoji()[:2], ["acorn", "otter"])
            press(Qt.Key_Close)
            self.wait_picker(picker, False)
            self.assertFalse(picker.property("visible"))
            self.assertEqual(win.activeFocusItem(), button)
            press(Qt.Key_Select)
            self.wait_picker(picker, True)
            press(Qt.Key_Up)
            self.assertEqual(win.activeFocusItem().objectName(), "expressionQuery")
            press(Qt.Key_Down)
            press(Qt.Key_Left)
            self.assertTrue(picker.findChild(QObject, "expressionSections").property("activeFocus"))
            press(Qt.Key_Down)
            press(Qt.Key_Select)
            self.assertTrue(picker.property("visible"))
            self.assertFalse(picker.property("quick"))
            self.assertEqual(picker.property("section"), 0)
            self.assertTrue(picker.findChild(QObject, "expressionGrid").property("activeFocus"))
            press(Qt.Key_Close)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_repeat_custom_emoji_in_composer(self):
        def probe(win, client):
            client.demo()
            win.requestActivate()
            QTest.qWait(240)
            QTest.keyClick(win, Qt.Key_Select)
            QTest.qWait(240)
            ctx = QQmlEngine.contextForObject(win)
            editor = ctx.contextProperty("emojiEditor")
            media = ctx.contextProperty("media")
            field = win.findChild(QObject, "composer")
            picker = win.findChild(QObject, "chatExpressions")

            # A solid color lets us check the actual rendered glyph at each
            # cursor position. Document text and width alone hide this bug.
            mark = QImage(24, 24, QImage.Format_ARGB32)
            mark.fill(Qt.magenta)
            buf = QBuffer()
            self.assertTrue(buf.open(QIODevice.WriteOnly) and mark.save(buf, "PNG"))
            media.cache["emoji/marker/image"] = image_source(bytes(buf.data()))
            client._got_emoji([dict(name="partyblob", id="marker")], "")
            with (
                patch.object(client.api, "demo", False),
                patch.object(client.api, "request", return_value=None),
            ):
                QTest.keyClick(win, Qt.Key_E, Qt.ControlModifier)
                self.wait_picker(picker, True)
                for _ in range(4):
                    for edge in QEvent.KeyPress, QEvent.KeyRelease:
                        event = QKeyEvent(edge, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0)
                        QCoreApplication.sendEvent(win, event)
                    QTest.qWait(100)
                QTest.keyClick(win, Qt.Key_Back)
                self.wait_picker(picker, False)
                QTest.qWait(100)

            token = ":partyblob:"
            self.assertEqual(client.currentDraft(), token * 4)
            self.assertEqual(editor.message(), token * 4)
            self.assertEqual(field.property("length"), 4)
            frame = win.grabWindow()
            for i in range(4):
                a, b = field.positionToRectangle(i), field.positionToRectangle(i + 1)
                center = field.mapToScene((a.center() + b.center()) / 2)
                color = frame.pixelColor((center * win.devicePixelRatio()).toPoint())
                self.assertEqual(color, Qt.magenta, f"Missing glyph at {i}")

            field.forceActiveFocus(Qt.TabFocusReason)
            QTest.keyClick(win, Qt.Key_Clear)
            self.assertEqual(client.currentDraft(), token * 3)
            for digit in "4663":
                QTest.keyClick(win, Qt.Key(ord(digit)))
            QTest.keyClick(win, Qt.Key_Select)
            self.assertEqual(client.currentDraft(), token * 3 + "good ")
            QTest.keyClick(win, Qt.Key_Return)
            self.assertEqual(client.posts[-1]["message"], token * 3 + "good")
            self.assertEqual(client.currentDraft(), "")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_desktop_filter_and_channel_change(self):
        def probe(win, client):
            client.demo()
            win.requestActivate()
            QTest.qWait(200)
            picker = win.findChild(QObject, "chatExpressions")
            QTest.keyClick(win, Qt.Key_E, Qt.ControlModifier)
            self.wait_picker(picker, True)
            self.assertTrue(picker.property("visible"))
            self.assertFalse(picker.property("quick"))
            picker.close()
            self.wait_picker(picker, False)
            client._got_emoji([dict(name=f"acorn{i}", id=f"id{i}") for i in range(25)], "")
            QTest.keyClick(win, Qt.Key_E, Qt.ControlModifier)
            self.wait_picker(picker, True)
            self.assertTrue(picker.property("quick"))
            self.assertTrue(picker.findChild(QObject, "expressionQuery").hasActiveFocus())
            grid = picker.findChild(QObject, "expressionGrid")
            self.assertEqual(grid.property("count"), 25)
            for key in "ACORN22":
                QTest.keyClick(win, Qt.Key(ord(key)))
            QTest.qWait(65)
            self.assertEqual(grid.property("count"), 1)
            QTest.keyClick(win, Qt.Key_Return)
            QTest.qWait(75)
            self.assertEqual(client.currentDraft(), ":acorn22:")
            client.selectChannel("second")
            self.wait_picker(picker, False)
            self.assertFalse(picker.property("visible"))
            self.assertEqual(client.currentDraft(), "")

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)

    def test_remote_paging_search_and_late_custom_emoji(self):
        def probe(win, client):
            win.showNormal()
            win.resize(960, 540)
            client.demo()
            win.requestActivate()
            QTest.qWait(240)
            QTest.keyClick(win, Qt.Key_Select)
            QTest.qWait(220)
            picker = win.findChild(QObject, "chatExpressions")
            grid = picker.findChild(QObject, "expressionGrid")
            query = picker.findChild(QObject, "expressionQuery")
            sections = picker.findChild(QObject, "expressionSections")
            initial = client.channelId

            def native(scan, symbol, repeat=False):
                event = QKeyEvent(
                    QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, scan, symbol, 0, "", repeat
                )
                QCoreApplication.sendEvent(win, event)
                QTest.qWait(90)

            native(408, 0x1008FFA5)
            self.wait_picker(picker, True)
            self.assertTrue(grid.hasActiveFocus())
            self.assertEqual(picker.property("section"), 0)
            client._got_emoji(
                [dict(name="good", id="hello")] + [dict(name=f"star{i}", id=f"id{i}") for i in range(103)],
                "",
            )
            QTest.qWait(220)
            self.assertTrue(picker.property("quick"))
            self.assertEqual(picker.property("section"), 2)
            self.assertEqual(grid.property("count"), 104)
            self.assertTrue(grid.hasActiveFocus())
            native(411, 0x10081193)
            page = grid.property("pageRows") * grid.property("columns")
            self.assertEqual(grid.property("currentIndex"), page)
            self.assertEqual(client.channelId, initial)
            client._got_emoji([dict(name="late", id="new")], "")
            QTest.qWait(90)
            self.assertEqual(grid.property("currentIndex"), page)
            native(410, 0x10081192)
            self.assertEqual(grid.property("currentIndex"), 0)
            native(360, 0x10081160, True)
            self.assertEqual(client.currentDraft(), "")
            for digit in (4, 6, 6, 3):
                native(520 + digit, 0x10081200 + digit)
            self.assertTrue(query.hasActiveFocus())
            self.assertEqual(query.property("text"), "good")
            self.assertEqual(grid.property("count"), 1)
            QTest.keyClick(win, Qt.Key_Down)
            native(360, 0x10081160)
            self.assertEqual(client.currentDraft(), ":good:")
            QTest.keyClick(win, Qt.Key_Menu)
            self.assertTrue(sections.hasActiveFocus())
            QTest.keyClick(win, Qt.Key_Down)
            QTest.keyClick(win, Qt.Key_Right)
            QTest.qWait(210)
            self.assertEqual(picker.property("section"), 0)
            self.assertEqual(query.property("text"), "")
            self.assertTrue(grid.hasActiveFocus())
            QTest.keyClick(win, Qt.Key_Up)
            query.setProperty("text", "zzzzzunknown")
            QTest.qWait(90)
            self.assertEqual(grid.property("count"), 0)
            QTest.keyClick(win, Qt.Key_Down)
            self.assertTrue(sections.hasActiveFocus())
            native(182, 0x100810AE)
            self.wait_picker(picker, False)
            self.assertFalse(picker.property("visible"))
            self.assertEqual(client.currentDraft(), ":good:")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_why_there_are_no_gifs_is_shown(self):
        def probe(win, client):
            win.showNormal()
            win.resize(960, 540)
            client.demo()
            win.requestActivate()
            QTest.qWait(240)
            picker = win.findChild(QObject, "chatExpressions")
            media = QQmlEngine.contextForObject(win).contextProperty("media")
            why = "This server can't reach GIPHY."
            media.gifsFailed.emit(why)
            self.assertEqual(picker.property("loadError"), "")
            client._giphy = "key"
            client._preferences()
            QMetaObject.invokeMethod(picker, "open")
            self.wait_picker(picker, True)
            picker.setProperty("gifMode", True)
            picker.setProperty("loading", True)
            media.gifsFailed.emit(why)
            self.assertEqual(picker.property("loadError"), why)
            self.assertFalse(picker.property("loading"))
            QTest.qWait(60)
            shown = [
                item
                for item in picker.findChildren(QObject)
                if item.property("visible") and item.property("text") == why
            ]
            self.assertTrue(shown)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_tv_custom_reaction_and_server_favorite(self):
        def probe(win, client):
            client.demo()
            client._got_emoji([dict(name="otter", id="marker")], "")
            win.requestActivate()
            QTest.qWait(190)
            QTest.keyClick(win, Qt.Key_Select)
            QTest.qWait(200)
            picker = win.findChild(QObject, "chatExpressions")
            grid = picker.findChild(QObject, "expressionGrid")
            post_id = client.posts[-1]["id"]
            picker.pick(post_id)
            self.wait_picker(picker, True)
            self.assertEqual(picker.property("section"), 2)
            self.assertEqual(grid.property("count"), 1)
            self.assertTrue(grid.hasActiveFocus())
            self.assertFalse(picker.property("allowGifs"))
            with patch.object(client, "react") as react:
                QTest.keyClick(win, Qt.Key_Select)
                self.wait_picker(picker, False)
                react.assert_called_once_with(post_id, "otter")
            self.assertFalse(picker.property("visible"))
            self.assertEqual(client.currentDraft(), "")
            context = QQmlEngine.contextForObject(win)
            settings, _ = QQmlExpression(context, win, "preferences").evaluate()
            settings.open()
            self.wait_picker(settings, True)
            settings.selectSection(5, 1)
            button = win.findChild(QObject, "chooseReaction")
            button.forceActiveFocus(Qt.TabFocusReason)
            QTest.keyClick(win, Qt.Key_Select)
            favorite = win.findChild(QObject, "favoritePicker")
            self.wait_picker(favorite, True)
            self.assertEqual(favorite.property("section"), 2)
            self.assertTrue(favorite.property("serverAvailable"))
            self.assertTrue(favorite.findChild(QObject, "expressionGrid").hasActiveFocus())
            QTest.keyClick(win, Qt.Key_Select)
            self.wait_picker(favorite, False)
            self.assertTrue(button.hasActiveFocus())
            self.assertIn(":otter:", button.property("text"))
            self.assertEqual(client.favoriteReaction["image"], "marker")
            self.assertEqual(client.quickReactions()[0]["name"], "otter")
            self.assertEqual(client.recentEmoji(), [])
            self.assertFalse(client.config.account_favorites)
            self.assertEqual(client.settings["doubleTapReaction"], "heart")
            QTest.keyClick(win, Qt.Key_Back)
            self.wait_picker(settings, False)
            QTest.qWait(240)
            timeline = win.findChild(QObject, "timeline")
            timeline.setProperty("currentIndex", timeline.property("count") - 1)
            timeline.forceActiveFocus(Qt.TabFocusReason)
            self.assertEqual(timeline.property("okTarget"), post_id)
            with patch.object(client, "react") as react:
                QTest.keyClick(win, Qt.Key_Select)
                QTest.qWait(40)
                QTest.keyClick(win, Qt.Key_Select)
                react.assert_called_once_with(post_id, "otter")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
