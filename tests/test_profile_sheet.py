import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject, QPoint, QPointF, Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config


class ProfileSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))

    def run_window(self, probe, mode="Desktop"):
        def start(win, client):
            self.win, self.client, self.plugin = win, client, client.plugin
            win.showNormal()
            win.resize(1100, 800)
            win.requestActivate()
            client.demo()
            with patch.object(client.api, "request"):
                client._demo = client.api.demo = False
                client.api.base = client._site = "https://example.invalid"
                client.api.token = "example"
                client.changed.emit()
                self.plugin._preview = False
                self.plugin._access.update(access="linked", configured=True, contract=4)
                QTest.qWait(150)
                probe()
                client.disconnectServer()

        self.assertEqual(_window(self.app, Config(), mode, probe=start), 0)

    def qml(self, code, item=None):
        expression = QQmlExpression(QQmlEngine.contextForObject(self.win), item or self.win, code)
        value, _ = expression.evaluate()
        self.assertFalse(expression.hasError(), expression.error().toString())
        return value

    def child(self, name):
        item = self.win.findChild(QObject, name)
        self.assertIsNotNone(item, name)
        return item

    def shown(self, name):
        return self.child(name).property("visible")

    def show(self, uid="mara"):
        self.qml(f"ui.profile({{id:'{uid}',username:'{uid}',first_name:'{uid}',status:'online'}})")
        QTest.qWait(400)

    def role(self, roles):
        self.client._me["roles"] = roles
        self.client.userData.emit()

    def click(self, item, spot=None):
        spot = spot or QPointF(item.property("width") / 2, item.property("height") / 2)
        QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, item.mapToScene(spot).toPoint())
        QTest.qWait(350)

    def test_a_few_awards_first_and_the_rest_on_request(self):
        def awards(*rows):
            self.plugin._boards = {"people": {"mara": {"rows": list(rows)}}}
            self.plugin._notify()
            QTest.qWait(60)
            ranks = self.child("profileRanks")
            return ranks.property("first"), ranks.property("total"), self.shown("profileMoreAwards")

        def plain(count):
            return [{"title": f"Award {i}", "kind": "other", "rank": 1} for i in range(count)]

        def coins(count):
            steps = [{"id": "streamed", "tier": 1, "name": f"Step {i}"} for i in range(count)]
            return {"title": "Achievements", "kind": "achievements", "steps": steps}

        def probe():
            self.plugin._snapshot["people"]["mara"] = {}
            self.show()
            self.assertEqual(awards(*plain(1)), (1, 1, False))
            self.assertEqual(awards(*plain(4)), (4, 4, False))
            self.assertEqual(awards(*plain(7)), (3, 7, True))
            # The heading of the achievements is never the last one shown. They count as one.
            self.assertEqual(awards(*plain(2), coins(5)), (2, 3, True))
            self.assertEqual(awards(coins(6)), (3, 1, True))
            self.assertEqual(self.child("profileMoreAwards").property("text"), "Show all")
            awards(*plain(7))
            self.assertEqual(self.child("profileMoreAwards").property("text"), "Show all 7")
            ranks = self.child("profileRanks")
            self.assertEqual(self.qml("this.rows.count", ranks), 3)
            self.child("profileMoreAwards").clicked.emit()
            QTest.qWait(60)
            self.assertEqual(self.qml("this.rows.count", ranks), 7)
            self.assertEqual(self.child("profileMoreAwards").property("text"), "Show fewer")
            # The next profile starts short again.
            self.show("finn")
            self.assertFalse(ranks.property("expanded"))

        self.run_window(probe)

    def test_the_button_on_a_banner_offers_what_the_reader_may_do(self):
        def choices():
            return self.child("profileBannerActions").property("choices")

        def probe():
            person = type(self.plugin).person
            banner = {"hasBanner": True, "bannerType": "image/gif"}
            looks = self.plugin._people["looks"]["people"]
            looks["mara"] = {"nameOnDark": "#f2c14e"}
            looks.pop("finn", None)
            self.role("system_user")
            self.show()
            self.assertFalse(self.shown("profileBannerMenu"))
            self.assertFalse(self.shown("profileManage"))
            self.role("system_user system_admin")
            QTest.qWait(60)
            self.assertTrue(self.shown("profileManage"))
            self.assertTrue(self.shown("profileBannerMenu"))
            self.assertEqual(choices(), "RemoveGuestLook")
            with patch.object(
                type(self.plugin), "_banner_row", lambda p: {"v": "0" * 16, "type": "image/gif"}
            ):
                self.plugin._notify()
                self.assertTrue(person(self.plugin, "mara")["hasBanner"])
                self.assertEqual(choices(), "RemoveBanner RemoveGuestLook")
                self.show("finn")
                self.assertEqual(choices(), "RemoveBanner")
                self.show(self.client.myId)
                self.assertFalse(self.shown("profileManage"))
                self.assertEqual(person(self.plugin, self.client.myId) | banner, person(self.plugin, self.client.myId))
                self.assertEqual(choices(), "SetBanner AdjustBanner RemoveBanner")
            self.plugin._notify()
            self.assertEqual(choices(), "SetBanner")
            # A menu of one entry, whole, and it is the entry that was meant.
            menu = self.child("profileBannerActions")
            self.click(self.child("profileBannerMenu"))
            self.assertTrue(menu.property("visible"))
            self.assertEqual(menu.property("count"), 1)
            QTest.keyClick(self.win, Qt.Key_Escape)
            QTest.qWait(200)
            self.assertTrue(self.shown("profileSheet"))

        self.run_window(probe)

    def test_a_game_is_said_once(self):
        def says(live=False, **account):
            self.plugin._snapshot["people"]["mara"] = {"live": "a"} if live else {}
            self.plugin._accounts = {"steam": {"on": True}, "people": {"mara": account}}
            self.plugin._notify()
            QTest.qWait(40)
            return [
                self.child(name).property("title")
                for name in ("profileVoice", "profileGame", "profileSteamGame")
                if self.shown(name)
            ]

        def probe():
            self.show()
            steam = {"inGame": True, "game": "Hades II", "name": "maramoon"}
            playing = {"kind": "playing", "title": "Hades II"}
            self.assertEqual(says(), [])
            self.assertFalse(self.shown("profileNow"))
            self.assertEqual(says(activity=playing), ["Hades II"])
            self.assertTrue(self.shown("profileNow"))
            self.assertEqual(says(activity=playing, steam=steam), ["Hades II"])
            self.assertEqual(says(activity={"kind": "playing"}, steam=steam), ["Hades II"])
            self.assertEqual(says(activity={"kind": "playing"}), ["In a game"])
            other = {"kind": "playing", "title": "Chess"}
            self.assertEqual(says(activity=other, steam=steam), ["Chess", "Hades II"])
            streaming = {"kind": "streaming", "title": "Hades II"}
            self.assertEqual(says(activity=streaming), ["Hades II"])
            self.assertEqual(says(live=True, activity=streaming), [])
            self.assertTrue(self.shown("profileLive"))
            self.assertIn("Streaming Hades II", self.child("profileLiveLine").property("text"))
            self.assertTrue(self.shown("watchProfile"))

        self.run_window(probe)

    def test_a_click_beside_it_closes_it_on_the_desktop(self):
        def probe():
            self.show()
            self.click(self.child("profileName"), QPointF(3, 3))
            self.assertTrue(self.shown("profileSheet"))
            QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(6, 400))
            QTest.qWait(400)
            self.assertFalse(self.shown("profileSheet"))
            self.show()
            close = next(
                item
                for item in self.win.findChildren(QObject, "sheetClose")
                if item.property("visible")
            )
            self.click(close)
            self.assertFalse(self.shown("profileSheet"))
            # Your own status opens from its bubble, over the profile, which stays.
            self.show(self.client.myId)
            self.assertTrue(self.shown("profileStatus"))
            self.assertEqual(self.child("profileCustomStatus").property("text"), "Set a status")
            self.click(self.child("profileStatus"))
            self.assertTrue(self.shown("statusSheet"))
            QTest.keyClick(self.win, Qt.Key_Escape)
            QTest.qWait(400)
            self.assertFalse(self.shown("statusSheet"))
            self.assertTrue(self.shown("profileSheet"))

        self.run_window(probe)


if __name__ == "__main__":
    unittest.main()
