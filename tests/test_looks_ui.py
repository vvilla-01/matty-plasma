"""Levels, looks and the desktop check as drawn, on desktop and Bigscreen, without a server."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QMetaObject, QObject
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty import looks
from matty.__main__ import _window
from matty.config import Config

PIXEL = "data:image/gif;base64,R0lGODlhAQABAIAAAP8AAAAAACwAAAAAAQABAAACAkQBADs="


class Drawn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def draw(self, mode):
        def probe(win, client):
            plugin = client.plugin

            def qml(code, item=win):
                expr = QQmlExpression(QQmlEngine.contextForObject(win), item, code)
                value, _ = expr.evaluate()
                self.assertFalse(expr.hasError(), expr.error().toString())
                return value

            def child(root, name):
                item = root.findChild(QObject, name)
                self.assertIsNotNone(item, name)
                return item

            def shot(name):
                if folder := os.environ.get("MATTY_TEST_SHOTS"):
                    win.grabWindow().save(f"{folder}/{mode}-{name}.png")

            win.showNormal()
            win.resize(1000, 700)
            client.demo()
            people = plugin._people["looks"]["people"]
            people["finn"] = {"nameOnDark": "#f2c14e", "nameOnLight": "#866500"}
            people["finn"].update(background="#1d2b4f", text="#ffffff", accentOnLight="#a45500")
            picture = {"v": "0" * 16, "type": "gif", "crop": [0, 0.4, 1, 0.1667]}
            people["sofia"] = {"nameOnDark": "#d2adff", "text": "#ffffff", "picture": picture}
            plugin._snapshot = dict(plugin._snapshot, looks={"version": "demo", "pictures": True})
            plugin._people_updated()
            QTest.qWait(200)

            qml("extraUI.members()")
            QTest.qWait(500)
            roster = child(win, "channelRoster")
            for uid, color in (("finn", "#f2c14e"), ("sofia", "#d2adff")):
                row = qml(
                    f"[...Array(this.count).keys()].map(i=>this.itemAtIndex(i)).find(r=>r.modelData.id==='{uid}')",
                    roster,
                )
                self.assertEqual(child(row, "memberName").property("color").name(), color)
                level = child(row, "memberLevel")
                self.assertTrue(level.property("visible"))
                self.assertEqual(level.property("color").name(), "#ffffff")
            shot("members")
            qml("extraUI.returnToChat()")

            qml("ui.profile(client.memberRows().find(u => u.id === 'finn'))")
            card = {"level": 7, "levelXP": 125, "nextXP": 295, "rank": 2, "messages": 40}
            plugin._rank = {"finn": looks.rank(card)}
            plugin._people_updated()
            QTest.qWait(400)
            level = child(win, "profileLevel")
            self.assertTrue(level.property("visible"))
            self.assertEqual(
                level.property("says"), "Level 7\n125 of 295 XP to level 8\nRank 2 · 40 messages"
            )
            self.assertLess(level.property("width"), child(win, "profileBody").property("width") / 4)
            shot("profile")
            qml("extraUI.returnToChat()")

            editor = child(win, "lookEditor")
            QMetaObject.invokeMethod(editor, "edit")
            QTest.qWait(300)
            field = child(editor, "lookName")
            self.assertTrue(editor.property("canSubmit"))
            field.setProperty("text", "#12")
            self.assertFalse(editor.property("canSubmit"))
            field.setProperty("text", "#123abc")
            self.assertTrue(editor.property("canSubmit"))
            shot("editor")
            QMetaObject.invokeMethod(editor, "reject")

            # The server moved the background to a shade that carries text. Edit the one chosen.
            background = child(editor, "lookBackground")
            for row, shown in (
                ({"background": "#163d79", "chosenBackground": "#1b4a92", "text": "#ffffff"}, "#1b4a92"),
                ({"background": "#1d2b4f", "text": "#ffffff"}, "#1d2b4f"),
            ):
                people[client.myId] = row
                plugin._people_updated()
                QMetaObject.invokeMethod(editor, "edit")
                self.assertEqual(background.property("text"), shown)
                QMetaObject.invokeMethod(editor, "reject")
            QTest.qWait(300)

            plugin._access = dict(
                contract=4,
                version="4.9.0",
                access="linked",
                configured=True,
                app=dict(
                    check="require", state="unverified", desktop="approved", reason="Not approved yet."
                ),
            )
            plugin._policy_status, plugin._fingerprint = "current", ":".join(["5E"] * 32)
            plugin._refusal = "app_unverified"
            plugin._notify()
            qml("ui.showVerification()")
            QTest.qWait(500)
            self.assertIn("Not approved yet.", child(win, "serverReason").property("text"))
            self.assertIn("5E:5E", child(win, "computerFingerprint").property("text"))
            self.assertTrue(child(win, "copyFingerprint").property("visible"))
            self.assertTrue(child(win, "proveComputer").property("visible"))
            shot("verification")

        with patch("matty.plugin.Plugin._picture", lambda *_, **__: PIXEL):
            self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)

    def test_desktop(self):
        self.draw("Desktop")

    def test_bigscreen(self):
        self.draw("Bigscreen")


if __name__ == "__main__":
    unittest.main()
