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
from matty.burn_in import DIMMED, RESTING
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
            self.assertEqual(win.activeFocusItem().objectName(), "activity-unread")
            self.assertEqual([row["mentions"] for row in client.unreadRows], [2, 0])
            press(right, ok)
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
            press(ok, right, ok, down, down)
            self.assertEqual(win.activeFocusItem().objectName(), "finderResult-lounge4")
            press(ok)
            self.assertEqual((client.channelId, client.rootId), ("lounge", "lounge2"))
            self.assertTrue(win.findChild(QObject, "timeline").hasActiveFocus())

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_guide_twice_opens_unread_and_ok_goes_to_the_selected_chat(self):
        def probe(win, client):
            self.prepare(win, client)
            for key in (Qt.Key_Guide, Qt.Key_Guide):
                QTest.keyClick(win, key)
                QTest.qWait(260)
            self.assertEqual(win.activeFocusItem().objectName(), "activity-unread")
            QTest.keyClick(win, Qt.Key_Down)
            QTest.qWait(160)
            self.assertEqual(win.activeFocusItem().objectName(), "finderResult-demo:gaming:")
            # A live update reprioritizes the other row without changing
            # which conversation OK will open.
            music = next(channel for channel in client.channels if channel["id"] == "music")
            music.update(mentions=1, last_post_at=2000000000000)
            client.navigation.emit()
            QTest.qWait(240)
            self.assertEqual(win.activeFocusItem().objectName(), "finderResult-demo:gaming:")
            QTest.keyClick(win, Qt.Key_Select)
            QTest.qWait(360)
            self.assertEqual(client.channelId, "gaming")
            self.assertTrue(win.findChild(QObject, "timeline").hasActiveFocus())

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_banner_respects_previews_keeps_focus_and_clears_on_read(self):
        def probe(win, client):
            self.prepare(win, client)
            ctx = QQmlEngine.contextForObject(win)

            def qml(code):
                expr = QQmlExpression(ctx, win, code)
                result = expr.evaluate()[0]
                self.assertFalse(expr.hasError(), expr.error().toString())
                return result

            qml("ui.settings()")
            QTest.qWait(240)
            focus = win.activeFocusItem()
            key = client.unreadRows[0]["id"]
            client.unreadArrived.emit(key, True)
            QTest.qWait(270)
            banner = win.findChild(QObject, "unreadNotice")
            self.assertTrue(banner.property("visible"))
            self.assertTrue(banner.property("tagged"))
            location = win.findChild(QObject, "unreadNoticeLocation")
            self.assertNotIn("gaming", location.property("text"))
            self.assertEqual(win.activeFocusItem(), focus)
            client.setting("previews", True)
            QTest.qWait(100)
            self.assertIn("gaming", location.property("text"))
            client.unreadArrived.emit(client.unreadRows[1]["id"], False)
            self.assertEqual(banner.property("rowId"), key)
            next(c for c in client.channels if c["id"] == "gaming").update(unread=False, mentions=0)
            client.navigation.emit()
            QTest.qWait(280)
            self.assertFalse(banner.property("visible"))
            self.assertEqual(win.activeFocusItem(), focus)
            client.setting("activityBanners", False)
            next(c for c in client.channels if c["id"] == "music").update(mentions=1)
            client.navigation.emit()
            QTest.qWait(120)
            client.unreadArrived.emit(client.unreadRows[0]["id"], True)
            QTest.qWait(240)
            self.assertFalse(banner.property("visible"))
            self.assertEqual(client.unreadMentions, 1)
            self.assertIn("1 unread", win.title())

        cfg = Config()
        cfg.settings.update(previews=False, notifications=True, navigationSounds=False)
        self.assertEqual(_window(self.app, cfg, "Bigscreen", probe=probe), 0)

    def banners(self, mode, steps):
        """Send messages while a chat is being read. Each step names what shows afterwards, or runs QML."""

        def probe(win, client):
            def qml(code):
                expr = QQmlExpression(QQmlEngine.contextForObject(win), win, code)
                expr.evaluate()
                QTest.qWait(300)
                self.assertFalse(expr.hasError(), expr.error().toString())

            self.prepare(win, client)
            qml("ui.resumeChat()")
            for row in client.channels:
                if row["id"] in ("gaming", "music"):
                    row.update(unread=True, mentions=0)
            direct = next(row for row in client.channels if row["type"] == "D")
            direct.update(unread=True, mentions=1)
            client.navigation.emit()
            QTest.qWait(120)
            banner = win.findChild(QObject, "unreadNotice")
            title = win.findChild(QObject, "unreadNoticeTitle")
            rows = {"direct": direct["id"], "gaming": "gaming", "music": "music"}
            keys = {
                k: next(r["id"] for r in client.unreadRows if f":{v}:" in r["id"]) for k, v in rows.items()
            }
            for step in steps:
                if isinstance(step, str):
                    qml(step)
                    continue
                setting, row, mention, shown = step
                with self.subTest(mode, setting=setting, row=row, mention=mention):
                    client.setting("messageSounds", setting)
                    client.unreadArrived.emit(keys[row], mention)
                    QTest.qWait(200)
                    now = title.property("text") if banner.property("visible") else ""
                    at = next(k for k, v in keys.items() if v == banner.property("rowId")) if now else ""
                    self.assertEqual((now, at), shown)

        cfg = Config()
        cfg.settings.update(notifications=True, navigationSounds=False)
        self.assertEqual(_window(self.app, cfg, mode, probe=probe), 0)

    def test_on_a_television_each_message_that_is_heard_shows(self):
        self.banners(
            "Bigscreen",
            (
                ("Mentions", "music", False, ("", "")),
                ("All", "music", False, ("New message", "music")),
                # Without a pause, and the latest one counts.
                ("All", "gaming", False, ("New message", "gaming")),
                ("All", "music", True, ("You were mentioned", "music")),
                ("All", "gaming", False, ("You were mentioned", "music")),
                # Every direct message counts as a mention.
                ("All", "direct", True, ("New direct message", "direct")),
                ("All", "music", False, ("New direct message", "direct")),
            ),
        )

    def test_on_a_television_a_picture_is_only_covered_by_what_is_for_the_reader(self):
        self.banners(
            "Bigscreen",
            (
                'chat.viewer.present([{id:"file1",name:"a.png",mime:"image/png",kind:"image"}],0)',
                ("All", "music", False, ("", "")),
                ("All", "music", True, ("You were mentioned", "music")),
                # Each of them is heard, so the first one does not hold up the second.
                ("All", "direct", True, ("New direct message", "direct")),
                ("Mentions", "gaming", True, ("You were mentioned", "gaming")),
                ("Off", "direct", True, ("You were mentioned", "gaming")),
            ),
        )

    def test_a_banner_waits_behind_the_clock_of_a_resting_screen(self):
        def probe(win, client):
            self.prepare(win, client)
            client.setting("theme", "OLED")
            guard = QQmlEngine.contextForObject(win).contextProperty("burnIn")
            banner, life = (
                win.findChild(QObject, "unreadNotice"),
                win.findChild(QObject, "unreadNoticeTime"),
            )
            for stage in (DIMMED, RESTING):
                guard._enter(stage)
            self.assertTrue(win.property("resting"))
            client.unreadArrived.emit(client.unreadRows[0]["id"], True)
            life.setProperty("interval", 100)
            QTest.qWait(400)
            self.assertTrue(life.property("running"))
            guard.wake()
            QTest.qWait(50)
            self.assertTrue(banner.property("visible"))
            self.assertEqual(banner.property("rowId"), client.unreadRows[0]["id"])
            QTest.qWait(400)
            self.assertFalse(life.property("running") or banner.property("visible"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_on_a_desktop_other_chats_do_not_interrupt_reading(self):
        self.banners(
            "Desktop",
            (
                ("All", "music", False, ("", "")),
                ("All", "gaming", True, ("You were mentioned", "gaming")),
                ("All", "direct", True, ("You were mentioned", "gaming")),
            ),
        )

    def test_desktop_unread_keyboard_shortcut(self):
        def probe(win, client):
            self.prepare(win, client)
            QTest.keyClick(win, Qt.Key_U, Qt.ControlModifier)
            QTest.qWait(240)
            self.assertEqual(win.activeFocusItem().objectName(), "activity-unread")
            QTest.keyClick(win, Qt.Key_Down)
            QTest.keyClick(win, Qt.Key_Return)
            QTest.qWait(300)
            self.assertEqual(client.channelId, "gaming")

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)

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
