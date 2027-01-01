"""Channel discovery and the recipient picker, without a network or a wallet."""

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


class Directory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def prepare(self, win, client, mode):
        self.win = win
        win.showNormal()
        win.resize(960, 540)
        win.requestActivate()
        client.demo()
        QTest.qWait(260)
        self.qml(f'ui.search("{mode}")')
        QTest.qWait(250)

    def qml(self, code):
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), self.win, code)
        value, _ = expr.evaluate()
        self.assertFalse(expr.hasError(), expr.error().toString())
        return value

    def press(self, *keys):
        for key in keys:
            QTest.keyClick(self.win, key)
            QTest.qWait(220 if key == Qt.Key_Select else 65)

    def test_remote_select_across_searches_remove_and_message(self):
        def probe(win, client):
            self.prepare(win, client, "people")
            down, up, ok = Qt.Key_Down, Qt.Key_Up, Qt.Key_Select
            self.press(down, ok, down, ok)
            self.assertEqual(self.qml('finder.recipients.join(",")'), "mara")
            client.search("people", "Finn")
            QTest.qWait(120)
            self.press(ok)
            self.assertEqual(self.qml('finder.recipients.join(",")'), "mara,finn")
            self.press(up, up, Qt.Key_Left)
            self.assertEqual(win.activeFocusItem().objectName(), "removeRecipient-mara")
            self.press(ok, down, ok)
            self.assertEqual(client.channelId, "dmfinn")
            self.assertFalse(self.qml("finder.visible"))
            self.assertEqual(self.qml("finder.selected.length"), 0)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_remote_private_channel_purpose_and_retry(self):
        def probe(win, client):
            self.prepare(win, client, "channels")
            down, ok = Qt.Key_Down, Qt.Key_Select
            self.assertTrue(all(c["type"] == "O" for c in client.results))
            self.press(down, ok)
            name, purpose = (
                win.findChild(QObject, key) for key in ("channelDisplayName", "channelPurpose")
            )
            self.assertTrue(name.hasActiveFocus())
            self.assertFalse(win.findChild(QObject, "pageSubmit").isEnabled())
            name.setProperty("text", "lounge")
            purpose.setProperty("text", "  Weekly tournaments  ")
            self.press(down, down, ok, down, ok)
            self.assertTrue(self.qml("!!finder.issue"))
            self.assertTrue(name.hasActiveFocus())
            self.assertEqual(purpose.property("text"), "  Weekly tournaments  ")
            name.setProperty("text", "  Game night ")
            self.press(down, down, down, ok)
            self.assertFalse(self.qml("finder.visible"))
            self.assertEqual(client.channel["type"], "P")
            self.assertEqual(client.channel["display_name"], "Game night")
            client.search("channels", "TOURNAMENT")
            self.assertEqual([c["name"] for c in client.results], ["game-night"])

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_desktop_creation_cancelled_on_switch(self):
        def probe(win, client):
            self.prepare(win, client, "channels")

            def click(name, button=None):
                button = button or win.findChild(QObject, name)
                point = button.mapToScene(button.boundingRect().center())
                QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, point.toPoint())
                QTest.qWait(250)

            click("newChannelButton")
            win.findChild(QObject, "channelDisplayName").setProperty("text", "散歩")
            field = win.findChild(QObject, "channelPurpose")
            field.setProperty("text", "  Walking  ")
            with patch.object(client, "_demo", False), patch.object(client, "req") as send:
                sheet = win.findChild(QObject, "createChannel")
                self.assertLess(sheet.property("width"), win.width())
                click("Create", sheet.property("ahead"))
                method, endpoint, reply, body = send.call_args.args
                self.assertEqual((method, endpoint), ("POST", "/channels"))
                self.assertEqual((body["purpose"], body["display_name"]), ("Walking", "散歩"))
                self.assertRegex(body["name"], r"^channel-[a-f0-9]+$")
                self.qml("finder.clearSession()")
                self.assertFalse(self.qml("finder.visible"))
                self.assertEqual(field.property("text"), "")
                reply(dict(body, id="walk"), "")
                self.assertEqual(client.channelId, "lounge")

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)

    def test_directory_filtering_presence_and_group_payload(self):
        def probe(win, client):
            client.demo()
            with patch.object(client, "_demo", False), patch.object(client, "req") as send:
                client.search("people", "")
                send.call_args.args[2](
                    [{"id": "mara", "username": "mara"}, {"id": "gone", "delete_at": 1}], ""
                )
                self.assertEqual([person["id"] for person in client.results], ["mara"])
                _, path, presence, ids = send.call_args.args
                self.assertEqual((path, ids), ("/users/status/ids", ["mara"]))
                presence([{"user_id": "mara", "status": "away"}], "")
                self.assertEqual(client.resultPresence("mara"), "away")
                client.search("people", "mara")
                send.call_args.args[2]([{"id": "mara", "username": "mara"}], "")
                presence = send.call_args.args[2]
                client.search("channels", "")
                presence([{"user_id": "mara", "status": "dnd"}], "")
                self.assertEqual(client.resultPresence("mara"), "away")
                send.call_args.args[2](
                    [
                        dict(id="c", type="O", display_name="zebra"),
                        dict(id="a", type="O", display_name="Apple"),
                        dict(id="b", type="O", display_name="Removed", delete_at=10),
                        dict(id="d", type="O", display_name="Other", team_id="elsewhere"),
                        dict(id="e/../test", type="O", display_name="Bad ID"),
                    ],
                    "",
                )
                self.assertEqual([c["id"] for c in client.results], ["a", "c"])
                client.result("channels", "a")
                _, path, reply, member = send.call_args.args
                self.assertEqual((path, member), ("/channels/a/members", {"user_id": "leo"}))
                client.cancelFinder()
                reply({}, "")
                self.assertEqual(client.channelId, "lounge")
                client.group(["leo", "mara", "finn", "mara"])
                _, path, _, members = send.call_args.args
                self.assertEqual((path, members), ("/channels/group", ["leo", "mara", "finn"]))

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)
