"""Quick-reaction defaults in public templates and private signed-in accounts."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QObject, QPointF, Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config, validate
from matty.reactions import account_key, choices, update_pins

if __package__:
    from . import test_multiserver as servers
else:
    import test_multiserver as servers


class ReactionPins(unittest.TestCase):
    def test_reserved_slots_and_aliases(self):
        names = ["rocket", "", "+1"]
        self.assertEqual(update_pins(names, 1, "thumbsup"), ["rocket", "thumbsup"])
        self.assertEqual(update_pins(names, 2, ""), ["rocket"])
        self.assertEqual(names, ["rocket", "", "+1"])
        rows = choices(names, ["", "joy", "", "", "", "rocket"], "thumbsup", ["joy", "sparkles"], {})
        self.assertEqual([r["name"] for r in rows], ["sparkles", "joy", "+1", "heart", "fire", "rocket"])
        self.assertTrue(rows[1]["pinned"])
        self.assertTrue(rows[2]["inherited"])

    def test_portable_settings_and_invalid_defaults(self):
        settings = {"quickReactions": ["", "rocket", "wave"]}
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, XDG_CONFIG_HOME=temp):
            cfg = Config(template=True)
            cfg.load(validate({"settings": settings}))
            file = Path(temp) / "defaults.json"
            file.write_bytes(cfg.public())
            self.assertFalse(cfg.path.exists())
            self.assertEqual(Config(file, True).settings["quickReactions"], settings["quickReactions"])
        for bad in ([""] * 7, ["+1", "thumbsup"], ["@abc"], [False], [{}], "wave", [":heart:"]):
            with self.assertRaises(ValueError):
                validate({"settings": {"quickReactions": bad}})
        with self.assertRaises(ValueError):
            validate({"accountReactions": {account_key("server", "user"): ["heart"]}})
        for key, pins in (("bad", []), ("a" * 128, ["@../file"]), ("b" * 128, ["@a", "@a"])):
            with self.assertRaises(ValueError):
                validate({"accountReactions": {key: pins}}, private=True)

    def test_favorite_server_ids_are_private_and_validated(self):
        key = account_key("server", "user")
        with self.assertRaises(ValueError):
            validate({"accountFavorites": {key: "emoji1"}})
        for bad in ([], {"bad": "marker"}, {key: True}, {key: "../foo"}, {key: "x" * 129}, {key: ""}):
            with self.assertRaises(ValueError):
                validate({"accountFavorites": bad}, private=True)


class AccountPins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        servers.MultiServer.setUpClass()
        cls.app = QApplication.instance()

    setUp = servers.MultiServer.setUp
    tearDown = servers.MultiServer.tearDown
    make_client = servers.MultiServer.make_client
    until = servers.MultiServer.until
    ready = servers.MultiServer.ready

    def test_server_favorite_by_id_follows_rename_and_never_uses_another_account(self):
        servers.MultiServer.connect_both(self)
        c = self.client
        c._got_emoji([dict(name="serverwilma", id="custom1")], "")
        c.chooseFavorite("serverwilma", "custom1")
        c.chooseFavorite("other", "custom1")
        c.chooseFavorite("serverwilma", "replacement")
        key = account_key(c.site, c.myId)
        saved = Config()
        self.assertEqual(saved.account_favorites, {key: "custom1"})
        self.assertEqual(saved.settings["doubleTapReaction"], "heart")
        self.assertEqual(c.favoriteReaction["name"], "serverwilma")
        self.assertEqual(c.quickReactions()[0]["image"], "custom1")
        self.assertEqual(c.reactionDefaults(False)[0]["name"], "heart")
        self.assertEqual(c.recentEmoji(), [])
        exported = self.temp / "defaults.json"
        exported.write_bytes(saved.public())
        for marker in ("accountFavorites", "serverwilma", "custom1", key):
            self.assertNotIn(marker, exported.read_text())
        self.assertFalse(Config(exported, True).account_favorites)
        c.activateServer(self.server.url)
        self.ready(self.server)
        c._got_emoji([dict(name="unrelated", id="custom1")], "")
        self.assertEqual(c.favoriteReaction["name"], "heart")
        c.activateServer(self.other.url)
        self.ready(self.other)
        c._got_emoji([dict(name="serverwilma", id="replacement")], "")
        self.assertTrue(c.favoriteReaction["missing"])
        self.assertEqual(c.quickReactions()[0]["name"], "heart")
        pid = c.posts[-1]["id"]
        with patch.object(c, "react") as react:
            c.quickReact(pid)
            react.assert_not_called()
            c._got_emoji([dict(name="renamed", id="custom1")], "")
            c.quickReact(pid)
            react.assert_called_once_with(pid, "renamed")
        c.chooseFavorite("rocket", "")
        self.assertFalse(Config().account_favorites)
        self.assertEqual(c.favoriteReaction["name"], "rocket")
        c.chooseFavorite("renamed", "custom1")
        with patch("matty.client.Wallet"):
            c.removeServer(self.other.url)
        self.assertFalse(Config().account_favorites)

    def test_scoped_pins_export_restore_and_custom_replacement(self):
        servers.MultiServer.connect_both(self)
        c = self.client
        c.pinReaction(False, 1, "rocket")
        c._got_emoji([dict(name="teamotter", id="custom1")], "")
        c.pinReaction(True, 1, "teamotter")
        c.pinReaction(True, 3, "wave")
        for value in ("invalid/private", "@custom1"):
            c.pinReaction(True, 1, value)
        c.pinReaction(False, 1, "teamotter")
        self.assertEqual(c.quickReactions()[1]["image"], "custom1")
        self.assertEqual(c.quickReactions()[3]["name"], "wave")
        self.assertEqual(c.reactionDefaults(False)[1]["name"], "rocket")
        self.assertEqual(c.recentEmoji(), [])
        loaded = Config()
        key = account_key(c.site, c.myId)
        self.assertEqual(loaded.account_reactions, {key: ["", "@custom1", "", "wave"]})
        self.assertNotEqual(key, account_key(c.site, "other"))
        path = self.temp / "defaults.json"
        path.write_bytes(loaded.public())
        for marker in ("accountReactions", "custom1", "teamotter", "wave"):
            self.assertNotIn(marker, path.read_text())
        self.assertEqual(Config(path, True).settings["quickReactions"], ["", "rocket"])
        c.activateServer(self.server.url)
        self.ready(self.server)
        c._got_emoji([dict(name="othername", id="custom1")], "")
        self.assertEqual(c.quickReactions()[1]["name"], "rocket")
        self.assertFalse(any(r["pinned"] for r in c.quickReactions()))
        c.activateServer(self.other.url)
        self.ready(self.other)
        c._got_emoji([dict(name="teamotter", id="replacement")], "")
        self.assertTrue(c.quickReactions()[1]["missing"])
        self.assertEqual(c.quickReactions()[1]["name"], "rocket")
        c._got_emoji([dict(name="renamed", id="custom1")], "")
        self.assertEqual(c.quickReactions()[1]["name"], "renamed")
        c.pinReaction(True, 1, "")
        self.assertEqual(c.quickReactions()[1]["name"], "rocket")
        with patch("matty.client.Wallet"):
            c.removeServer(self.other.url)
        self.assertFalse(Config().account_reactions)


class ReactionEditor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def wait(self, popup, opened=True):
        for _ in range(60):
            if popup.property("opened" if opened else "visible") == opened:
                return
            QTest.qWait(25)
        self.fail(f"{popup.objectName()} did not finish its transition")

    def test_desktop_favorite_can_switch_from_server_to_builtin(self):
        def probe(win, client):
            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            client._got_emoji([dict(name="ticketbadge", id="badge")], "")
            QTest.qWait(170)
            settings, _ = QQmlExpression(QQmlEngine.contextForObject(win), win, "preferences").evaluate()
            settings.open()
            self.wait(settings)
            settings.turnTo(5)
            button = win.findChild(QObject, "chooseReaction")
            picker = win.findChild(QObject, "favoritePicker")
            button.click()
            self.wait(picker)
            self.assertEqual(picker.property("section"), 2)
            picker.choose(0)
            self.wait(picker, False)
            self.assertEqual(client.favoriteReaction["image"], "badge")
            self.assertIn(":ticketbadge:", button.property("text"))
            self.assertFalse(client.recentEmoji())
            settings.close()
            self.wait(settings, False)
            view = win.findChild(QObject, "timeline")
            view.positionViewAtEnd()
            QTest.qWait(240)
            row, _ = QQmlExpression(
                QQmlEngine.contextForObject(win), view, "this.itemAtIndex(this.count-1)"
            ).evaluate()
            point = row.mapToScene(QPointF(8, 12)).toPoint()
            with patch.object(client, "react") as react:
                QTest.mouseDClick(win, Qt.LeftButton, Qt.NoModifier, point)
                react.assert_called_once_with(client.posts[-1]["id"], "ticketbadge")
            settings.open()
            self.wait(settings)
            settings.turnTo(5)
            button.click()
            self.wait(picker)
            picker.selectSection(0)
            picker.findChild(QObject, "expressionQuery").setProperty("text", "rocket")
            QTest.qWait(150)
            picker.choose(0)
            self.wait(picker, False)
            self.assertEqual(client.favoriteReaction["name"], "rocket")
            self.assertFalse(client.favoriteReaction["image"])

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)

    def test_tv_custom_edit_pick_reaction_and_unpin_from_settings(self):
        def probe(win, client):
            def item(name):
                return win.findChild(QObject, name)

            def press(key):
                QTest.keyClick(win, key)
                QTest.qWait(130)

            def focus():
                return win.activeFocusItem().objectName()

            win.showNormal()
            win.resize(960, 540)
            win.requestActivate()
            client.demo()
            QTest.qWait(250)
            press(Qt.Key_Select)
            QTest.qWait(250)
            client._got_emoji([dict(name="ticketbadge", id="badge")], "")
            sheet = item("postReactions")
            row = item("reactionDefaults")
            picker = item("quickReactionPicker")
            post = client.posts[-1]["id"]
            sheet.show(post)
            self.wait(sheet)
            press(Qt.Key_Right)
            press(Qt.Key_Up)
            self.assertEqual(focus(), "editQuickReactions")
            press(Qt.Key_Select)
            self.wait(row)
            self.assertEqual(focus(), "reactionSlot1")
            press(Qt.Key_Select)
            self.wait(picker)
            self.assertEqual(picker.property("section"), 2)
            press(Qt.Key_Select)
            self.wait(picker, False)
            self.assertEqual(focus(), "reactionSlot1")
            self.assertEqual(client.quickReactions()[1]["name"], "ticketbadge")
            self.assertEqual(client.recentEmoji(), [])
            press(Qt.Key_Back)
            self.wait(row, False)
            self.assertEqual(focus(), "quickReaction1")
            press(Qt.Key_Menu)
            self.wait(row)
            self.assertEqual(focus(), "reactionSlot1")
            press(Qt.Key_Back)
            self.wait(row, False)
            self.assertEqual(focus(), "quickReaction1")
            with patch.object(client, "react") as react:
                press(Qt.Key_Select)
                self.wait(sheet, False)
                react.assert_called_once_with(post, "ticketbadge")

            settings, _ = QQmlExpression(QQmlEngine.contextForObject(win), win, "preferences").evaluate()
            settings.open()
            self.wait(settings)
            settings.selectSection(5, 1)
            item("chooseQuickReactions").forceActiveFocus(Qt.TabFocusReason)
            press(Qt.Key_Select)
            self.wait(row)
            self.assertEqual(focus(), "reactionSlot0")
            press(Qt.Key_Right)
            press(Qt.Key_Down)
            self.assertEqual(focus(), "unpinReaction")
            press(Qt.Key_Select)
            self.assertEqual(focus(), "reactionSlot1")
            self.assertEqual(client.quickReactions()[1]["name"], "+1")
            press(Qt.Key_Up)
            press(Qt.Key_Right)
            press(Qt.Key_Select)
            self.assertFalse(row.property("scoped"))
            press(Qt.Key_Select)
            self.wait(picker)
            self.assertFalse(picker.property("serverAvailable"))
            press(Qt.Key_Back)
            self.wait(picker, False)
            press(Qt.Key_Back)
            self.wait(row, False)
            self.assertEqual(focus(), "chooseQuickReactions")
            press(Qt.Key_Select)
            self.wait(row)
            press(Qt.Key_Select)
            self.wait(picker)
            client.disconnectServer()
            self.assertFalse(picker.property("visible"))
            self.assertFalse(row.property("visible"))
            self.assertFalse(client.config.account_reactions)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_desktop_filter_and_edit_from_reactions(self):
        def probe(win, client):
            def click(button):
                where = button.mapToScene(button.boundingRect().center())
                QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, where.toPoint())
                QTest.qWait(90)

            win.showNormal()
            win.resize(950, 680)
            client.demo()
            win.requestActivate()
            QTest.qWait(250)
            sheet = win.findChild(QObject, "postReactions")
            sheet.show(client.posts[-1]["id"])
            self.wait(sheet)
            click(win.findChild(QObject, "editQuickReactions"))
            row = win.findChild(QObject, "reactionDefaults")
            self.wait(row)
            click(win.findChild(QObject, "reactionsAllServers"))
            self.assertFalse(row.property("scoped"))
            row.focusSlot(4)
            self.assertEqual(win.activeFocusItem().objectName(), "reactionSlot4")
            click(win.activeFocusItem())
            picker = win.findChild(QObject, "quickReactionPicker")
            self.wait(picker)
            for letter in "ROCKET":
                QTest.keyClick(win, Qt.Key(ord(letter)))
            QTest.keyClick(win, Qt.Key_Return)
            self.wait(picker, False)
            self.assertEqual(client.quickReactions()[4]["name"], "rocket")
            click(win.findChild(QObject, "finishReactions"))
            self.wait(row, False)
            self.assertEqual(win.activeFocusItem().objectName(), "quickReaction4")
            self.assertEqual(client.currentDraft(), "")
            client.disconnectServer()
            self.assertFalse(sheet.property("visible"))

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)
