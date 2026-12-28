"""The desktop lists of direct messages and members, the settings window and the tray icon."""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QAccessible, QImage
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from matty import conversations as conv
from matty.__main__ import _window
from matty.config import Config


def direct(cid, stamp, kind="D", **fields):
    return dict(id=cid, type=kind, name=cid, display_name=cid, last_post_at=stamp, **fields)


class Order(unittest.TestCase):
    def test_latest_first_with_favorites_leading_and_channels_left_out(self):
        channels = [
            direct("old", 1),
            direct("town", 99, "O"),
            direct("group", 5, "G"),
            direct("new", 9),
            direct("private", 98, "P"),
            direct("never", None),
            direct("starred", 3),
        ]
        groups = [
            dict(id="a", type="custom", channel_ids=["new"]),
            dict(id="b", type="favorites", channel_ids=["starred", "town", "gone", {}, None]),
        ]
        rows = conv.direct_rows(channels, groups)
        self.assertEqual([r["id"] for r in rows], ["starred", "new", "group", "old", "never"])
        self.assertEqual([r["favorite"] for r in rows], [True, False, False, False, False])
        self.assertNotIn("favorite", channels[0])
        self.assertEqual([r["id"] for r in conv.direct_rows(channels, [])][:2], ["new", "group"])


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))

    def run_window(self, probe, mode="Desktop"):
        def start(win, client):
            self.win, self.client = win, client
            win.showNormal()
            win.resize(1280, 800)
            win.requestActivate()
            client.demo()
            QTest.qWait(260)
            probe()

        self.assertEqual(_window(self.app, Config(), mode, probe=start), 0)

    def qml(self, code, item=None):
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), item or self.win, code)
        value = expr.evaluate()[0]
        self.assertFalse(expr.hasError(), expr.error().toString())
        return value

    def find(self, name, item=None):
        item = item or self.win.contentItem()
        if item.objectName() == name:
            return item
        return next((found for child in item.childItems() if (found := self.find(name, child))), None)

    def click(self, name):
        item = self.find(name)
        self.assertIsNotNone(item, name)
        self.assertTrue(item.isVisible(), name)
        place = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, place)
        QTest.qWait(120)

    def type(self, text):
        for letter in text:
            QTest.keyClick(self.win, letter)

    def said(self, name):
        return QAccessible.queryAccessibleInterface(self.find(name)).text(QAccessible.Name)

    def state(self):
        return self.qml("sidebar.inbox"), self.client.channelId

    def title(self):
        return self.find("sidebarTitle").property("text")

    def test_button_swaps_the_list_and_a_team_swaps_it_back(self):
        def probe():
            client = self.client
            self.assertEqual(self.state(), (False, "lounge"))
            self.assertTrue(self.find("team-north").property("chosen"))
            self.click("directMessages")
            self.assertEqual(self.state(), (True, "lounge"))  # The open chat stays.
            self.assertEqual(self.title(), "Direct messages")
            self.assertFalse(self.qml("finder.visible"))
            self.assertTrue(self.find("directMessages").property("selected"))
            self.assertFalse(self.find("team-north").property("chosen"))
            self.assertFalse(self.find("sidebarSearch").isVisible())
            self.click("team-north")
            self.assertEqual(self.state(), (False, "lounge"))
            self.assertEqual(self.title(), "Northstar")

            # A conversation is read next to the list. The team opens at its own last channel.
            self.click("channel-announcements")
            self.click("directMessages")
            self.click("direct-dmmara")
            self.assertEqual(self.state(), (True, "dmmara"))
            self.click("team-north")
            self.assertEqual(self.state(), (False, "announcements"))

            # Another way into a channel, such as a link or an alert, brings its team along.
            self.click("directMessages")
            self.click("direct-dmfinn")
            client.selectChannel("gaming")
            QTest.qWait(60)
            self.assertEqual(self.state(), (False, "gaming"))
            self.click("directMessages")
            client.selectTeam("lab")
            QTest.qWait(60)
            self.assertFalse(self.qml("sidebar.inbox"))

            # A narrow window shows either the lists or the chat. It stays with the lists.
            self.win.resize(700, 800)
            QTest.qWait(120)
            self.assertTrue(self.qml("ui.narrow"))
            self.qml("ui.back()")
            self.click("directMessages")
            self.click("direct-dmmara")
            self.assertFalse(self.find("directList").isVisible())
            self.qml("ui.back()")
            QTest.qWait(120)
            self.assertTrue(self.find("directList").isVisible())
            self.click("team-" + client.teamId)
            self.assertEqual(self.state(), (False, "dmmara"))
            self.assertTrue(self.find("sidebarSearch").isVisible())

            self.click("directMessages")
            client.disconnectServer()
            QTest.qWait(60)
            self.assertFalse(self.qml("sidebar.inbox"))

        self.run_window(probe)

    def test_rows_show_who_is_there_and_what_waits(self):
        def probe():
            client = self.client
            now = 1700000000000
            for index, channel in enumerate(c for c in client._channels if conv.is_direct(c)):
                channel["last_post_at"] = now + index
            waiting = dict(unread=True, unreadCount=2)
            client._channels += [
                direct("raid", now + 90, "G", **waiting) | dict(display_name="finn, leo, <b>zara</b>"),
                direct("dmnoah", now + 80, peer="noah", muted=True, **waiting),
            ]
            next(c for c in client._channels if c["id"] == "dmsofia").update(waiting)
            client._label_channels()
            self.click("directMessages")
            rows = self.find("directList")
            keys = self.qml("keys", rows.parentItem())
            keys = keys.toVariant() if hasattr(keys, "toVariant") else keys
            self.assertEqual(keys, ["raid", "dmnoah", "dmsofia", "dmfinn", "dmmara"])

            def said(cid):
                return self.said("direct-" + cid)

            self.assertEqual(said("raid"), "finn, leo, <b>zara</b>, 3 members, Unread")
            self.assertEqual(said("dmnoah"), "Noah Reed, Do not disturb, Muted")
            self.assertEqual(said("dmsofia"), "Sofia Vale, Away, ☕ Coffee break, 1 unread")
            self.assertEqual(said("dmmara"), "Mara Chen, Online, Streaming Hades II")
            group = self.find("directName", self.find("direct-raid"))
            self.assertEqual(self.qml("textFormat", group), int(Qt.TextFormat.PlainText.value))
            self.assertFalse(self.find("directCount", self.find("direct-raid")).isVisible())
            self.assertTrue(self.find("directCount", self.find("direct-dmsofia")).isVisible())

            # News about one person must not rebuild the list.
            kept = self.find("direct-dmsofia")
            client.receive("status_change", {"user_id": "sofia", "status": "online"})
            QTest.qWait(60)
            self.assertIs(self.find("direct-dmsofia"), kept)
            self.assertIn("Online", said("dmsofia"))

            # A new message takes its conversation to the top, also when we wrote it.
            for stamp, author, cid in ((now + 1000, "mara", "dmmara"), (now + 2000, "leo", "dmfinn")):
                post = dict(id="post" + author, channel_id=cid, user_id=author, message="Hi")
                client.receive("posted", {"post": dict(post, create_at=stamp)})
                QTest.qWait(60)
                self.assertEqual(self.qml("keys[0]", rows.parentItem()), cid)

            field = self.find("directFilter")
            self.click("directFilter")
            self.type("ZaRa")
            QTest.qWait(60)
            self.assertEqual(rows.property("count"), 1)
            QTest.keyClick(self.win, Qt.Key_Return)
            QTest.qWait(60)
            self.assertEqual(client.channelId, "raid")
            self.click("directFilter")
            self.type("nobody")
            QTest.qWait(60)
            self.assertTrue(self.find("directEmpty").isVisible())
            QTest.keyClick(self.win, Qt.Key_Escape)
            QTest.qWait(60)
            self.assertEqual((field.property("text"), rows.property("count")), ("", 5))

            # Arrow keys pass over the group headings.
            client._categories = [dict(id="f", type="favorites", channel_ids=["dmnoah"])]
            client.navigation.emit()
            QTest.qWait(60)
            self.assertEqual(rows.property("count"), 7)
            field.forceActiveFocus()
            client.selectChannel("dmnoah")
            QTest.qWait(60)
            field.forceActiveFocus()
            for key in (Qt.Key_Down, Qt.Key_Down, Qt.Key_Return):
                QTest.keyClick(self.win, key)
            QTest.qWait(60)
            self.assertEqual(client.channelId, "dmfinn")

        self.run_window(probe)

    def test_a_long_list_keeps_its_place(self):
        def probe():
            client = self.client
            client._channels += [direct(f"chat{i}", 10000 - i) for i in range(60)]
            client.navigation.emit()
            self.click("directMessages")
            rows = self.find("directList")
            rows.setProperty("contentY", 900)
            client._channels.append(direct("latest", 20000))
            client.navigation.emit()
            QTest.qWait(80)
            self.assertEqual(rows.property("contentY"), 900)
            self.assertEqual(self.qml("keys[0]", rows.parentItem()), "latest")

        self.run_window(probe)

    def test_member_rows_carry_awards_that_fit(self):
        def probe():
            client = self.client
            awards = [dict(kind="month", rank=1 + i % 3, label=f"Award {i}") for i in range(4)]
            client.plugin._snapshot["people"]["finn"]["awards"] = awards
            client.users["finn"]["last_name"] = "R" * 80
            client.plugin._people_updated()
            client._people()
            QTest.qWait(200)
            row = self.find("channelMember-mara")
            badges = self.find("memberAwards", row)
            self.assertEqual(badges.property("shown"), 3)
            for index in range(3):
                art = self.find("awardArtwork", self.find(f"awardBadge-{index}", row))
                self.assertFalse(QImage(art.property("source").toLocalFile()).isNull())
            self.assertEqual(self.find("awardBadge-2", row).property("studs"), 2)
            self.assertEqual(
                self.said("channelMember-mara"),
                "Mara Chen, Level 12, Top Snooper, 1st for airtime, all time, Streamed 500 hours, "
                "Online, Streaming Hades II, In voice",
            )
            # The name keeps its room. The awards after it are drawn whole or not at all.
            row = self.find("channelMember-finn")
            name, badges = self.find("memberName", row), self.find("memberAwards", row)
            self.assertGreaterEqual(name.width(), 96)
            self.assertIn(badges.property("shown"), (1, 2, 3))
            edge = badges.mapToItem(name.parentItem(), QPointF(badges.width(), 0)).x()
            self.assertLessEqual(edge, name.parentItem().width() + 1)
            self.assertIn("Award 3", self.said("channelMember-finn"))
            plain = self.find("channelMember-noah")
            self.assertFalse(self.find("memberAwards", plain).isVisible())

        self.run_window(probe)

    def test_settings_close_on_a_click_beside_them(self):
        def probe():
            def at(x, y):
                QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
                QTest.qWait(400)
                return self.qml("preferences.visible")

            self.qml("ui.settings()")
            QTest.qWait(400)
            self.assertTrue(self.qml("preferences.opened"))
            self.assertTrue(at(640, 100))
            row = self.find("channel-announcements")
            place = row.mapToScene(QPointF(40, row.height() / 2)).toPoint()
            self.assertFalse(at(place.x(), place.y()))
            self.assertEqual(self.client.channelId, "lounge")

        self.run_window(probe)

    def test_bigscreen_keeps_its_inbox_and_full_page_settings(self):
        def probe():
            self.qml("sidebar.showDirect()")
            QTest.qWait(200)
            self.assertFalse(self.qml("sidebar.inbox"))
            self.assertTrue(self.qml("finder.visible && finder.mode==='direct'"))
            self.qml("finder.close()")
            self.qml("ui.settings()")
            QTest.qWait(300)
            QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(2, 2))
            QTest.qWait(300)
            self.assertTrue(self.qml("preferences.visible"))

        self.run_window(probe, "Bigscreen")

    def tray(self, mode):
        """Whether the icon shows and closing hides, for the setting off, on and off again."""
        seen = []

        def probe(win, client):
            icon = self.app.findChildren(QSystemTrayIcon)[-1]
            with patch.object(type(client), "accounts", [Mock()]):
                for keep in (False, True, False):
                    client.setting("stayOpen", keep)
                    seen.append((icon.isVisible(), win.property("canHide")))

        with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=True):
            self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)
        return seen

    def test_tray_icon_only_while_closing_keeps_matty_there(self):
        self.assertEqual(self.tray("Desktop"), [(False, False), (True, True), (False, False)])
        self.assertEqual(self.tray("Bigscreen"), [(False, False)] * 3)


if __name__ == "__main__":
    unittest.main()
