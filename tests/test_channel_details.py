"""Conversation details and scoped search in the local Qt demo."""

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


class ChannelDetails(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def inspect(self, win, client):
        self.win = win
        win.showNormal()
        win.resize(960, 540)
        win.requestActivate()
        client.navigation.emit()
        QTest.qWait(260)
        self.details = win.findChild(QObject, "channelInfo")
        expr = QQmlExpression(QQmlEngine.contextForObject(win), self.details, "this.inspect()")
        expr.evaluate()
        self.assertFalse(expr.hasError(), expr.error().toString())
        QTest.qWait(260)

    def press(self, *keys):
        for key in keys:
            QTest.keyClick(self.win, key)
            QTest.qWait(230 if key in (Qt.Key_Select, Qt.Key_Back) else 70)

    def test_remote_read_copy_follow_and_cancel_leave(self):
        def probe(win, client):
            client.demo()
            client._channel.update(
                purpose="Ask @mara about #game-night.",
                header="The first round starts at eight. " * 28,
            )
            self.inspect(win, client)
            self.assertEqual(win.activeFocusItem().objectName(), "channelMute")
            down, up, ok = Qt.Key_Down, Qt.Key_Up, Qt.Key_Select
            self.press(up, down)
            description = win.findChild(QObject, "channelDescription")
            self.assertTrue(description.hasActiveFocus())
            self.assertGreater(description.property("contentY"), 0)
            self.press(up, up)
            self.assertEqual(win.activeFocusItem().objectName(), "channelClose")
            self.press(up, ok)
            self.assertEqual(win.activeFocusItem().objectName(), "channelStay")
            self.press(ok, Qt.Key_Left, ok)
            self.assertTrue(win.findChild(QObject, "channelLinks").property("visible"))
            with patch("matty.client.QGuiApplication.clipboard") as clipboard:
                self.press(down, Qt.Key_Right)
                clipboard.return_value.setText.assert_called_once_with("#game-night")
                client.copyChannelDestination("gaming", "matty:#game-night")
                client.copyChannelDestination("lounge", "https://not-in-channel.example")
                self.assertEqual(clipboard.return_value.setText.call_count, 1)
            self.press(ok)
            self.assertEqual(client.channelId, "lounge")
            self.assertFalse(self.details.property("visible"))
            self.assertEqual(win.activeFocusItem().objectName(), "finderQuery")
            self.assertEqual(win.activeFocusItem().property("text"), "#game-night")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_desktop_direct_search_and_channel_switch(self):
        def probe(win, client):
            client.demo()
            client.direct("mara")
            self.inspect(win, client)
            self.assertEqual(client.channelInfo["member_count"], 2)
            self.assertTrue(self.details.property("profile"))
            self.assertFalse(win.findChild(QObject, "channelLeave").isVisible())
            button = win.findChild(QObject, "channelSearch")
            point = button.mapToScene(button.boundingRect().center())
            QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, point.toPoint())
            QTest.qWait(250)
            query = win.findChild(QObject, "finderQuery")
            self.assertTrue(query.hasActiveFocus())
            self.assertEqual(query.property("text"), "")
            client._demoPosts["dmmara"] = [dict(id="dm1", channel_id="dmmara", message="Game time")]
            client._demoPosts["lounge"][0]["message"] = "Game time"
            query.setProperty("text", "game")
            self.press(Qt.Key_Return)
            self.assertEqual([p["id"] for p in client.results], ["dm1"])
            client.selectChannel("gaming")
            self.assertFalse(query.isVisible())
            self.assertEqual(query.property("text"), "")

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)

    def test_group_scope_and_late_responses(self):
        def probe(win, client):
            client.demo()
            client.group(["mara", "finn"])
            cid = client.channelId
            client.inspectChannel()
            self.assertEqual(client.channelInfo["member_count"], 3)
            with patch.object(client, "_demo", False), patch.object(client, "req") as send:
                client.search("channelSearch", " ")
                with patch.dict(client._channel, name="unsafe in:elsewhere"):
                    client.search("channelSearch", "plan")
                    self.assertTrue(client.searchError)
                send.assert_not_called()
                client.search("channelSearch", "plan in:elsewhere")
                method, endpoint, reply, body = send.call_args.args
                self.assertEqual((method, endpoint), ("POST", "/teams/north/posts/search"))
                self.assertEqual(body["terms"], "in:group plan in:elsewhere")
                posts = {
                    "group1": dict(id="group1", channel_id=cid),
                    "other": dict(id="other", channel_id="lounge"),
                }
                reply({"posts": posts}, "")
                self.assertEqual([p["id"] for p in client.results], ["group1"])
                client.inspectChannel()
                stale = send.call_args.args[2]
                client.inspectChannel()
                send.call_args.args[2](
                    {"channel_id": cid, "member_count": 8, "guest_count": 1, "pinnedpost_count": 3}, ""
                )
                stale({"channel_id": cid, "member_count": 7}, "")
                self.assertEqual(
                    client.channelInfo, {"member_count": 8, "guest_count": 1, "pinnedpost_count": 3}
                )
                client.search("channelSearch", "draft")
                late = send.call_args.args[2]
            client.selectChannel("lounge")
            client.selectChannel(cid)
            late({"posts": posts}, "")
            self.assertEqual(client.results, [])

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)

    def test_removed_destinations_close_the_remote_picker(self):
        def probe(win, client):
            client.demo()
            client._channel.update(
                purpose="[Original](https://one.example/path)",
                header="[Not a destination](file:///etc/hosts) @all",
            )
            self.assertEqual(client.channelSections("lounge")["links"], ["https://one.example/path"])
            self.inspect(win, client)
            self.press(Qt.Key_Down, Qt.Key_Down, Qt.Key_Select)
            sheet = win.findChild(QObject, "channelLinks")
            self.assertTrue(sheet.property("visible"))
            client._channel.update(purpose="No link")
            client.navigation.emit()
            QTest.qWait(250)
            self.assertFalse(sheet.property("visible"))
            self.assertFalse(win.findChild(QObject, "channelShowLinks").isVisible())
            with patch("matty.client.QGuiApplication.clipboard") as clipboard:
                client.copyChannelDestination("lounge", "https://one.example/path")
                clipboard.assert_not_called()
            client.selectChannel("gaming")
            self.assertFalse(self.details.property("visible"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
