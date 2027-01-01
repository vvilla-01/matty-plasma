import os
import tempfile
import time
import unittest
from datetime import datetime
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QBuffer, QIODevice, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.extras import custom_status
from matty.files import desktop_files
from matty.looks import rank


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

    def press(self, *keys):
        for key in keys:
            QTest.keyClick(self.win, key)
            QTest.qWait(60)

    def click(self, item, spot=None):
        spot = spot or QPointF(item.property("width") / 2, item.property("height") / 2)
        QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, item.mapToScene(spot).toPoint())
        QTest.qWait(350)

    def test_awards_are_squares_and_the_chosen_one_says_what_it_is_for(self):
        def probe():
            months = {
                "title": "Monthly champion",
                "kind": "months",
                "gold": ["2026-11", "2026-10", "2026-08"],
            }
            rows = [{"title": f"Award {i}", "kind": "other", "id": f"a{i}", "rank": 1} for i in range(6)]
            self.plugin._boards = {
                "people": {"mara": {"rows": [*rows, months]}, "finn": {"rows": rows[:1]}},
                "fansOn": True,
                "fans": [{"streamerId": "mara", "fanId": "finn", "fan": "Finn", "hours": 41}],
            }
            self.show()
            ranks = self.child("profileRanks")

            def squares(code):
                return [
                    self.qml(f"this.rows.itemAt({i}).{code}", ranks)
                    for i in range(self.qml("this.rows.count", ranks))
                ]

            def words():
                return self.qml("this.about.award.title + ', ' + this.about.award.detail", ranks)

            # Six awards, three months won and the fan. How many that makes isn't said.
            self.assertEqual(len(squares("index")), 8)
            self.assertEqual(squares("width"), squares("height"))
            across = ranks.property("across")
            self.assertGreaterEqual(across, 4)
            self.assertLessEqual(squares("x")[across - 1] + squares("width")[0], ranks.property("width"))
            self.assertEqual(squares("y")[across], squares("y")[-1])
            self.assertEqual(squares("award.count"), [1] * 6 + [3, 1])
            self.assertEqual(squares("picked").index(True), 0)
            for i, said in (
                (6, "Monthly champion, Nov\u00a02026, Oct\u00a02026, Aug\u00a02026"),
                (7, "Biggest fan, Finn · 41 hours"),
            ):
                self.qml(f"this.rows.itemAt({i}).click()", ranks)
                self.assertEqual(squares("picked").index(True), i)
                self.assertEqual(words(), said)
            # The next profile starts at its first award, and a single one is there with its words.
            self.show("finn")
            self.assertEqual(ranks.property("current"), 0)
            self.assertEqual(squares("picked"), [False])
            self.assertGreater(self.qml("this.about.x", ranks), squares("width")[0])

        self.run_window(probe)

    def test_the_keyboard_keeps_its_award_and_sees_what_it_is_for(self):
        def probe():
            rows = [{"title": f"Award {i}", "kind": "other", "id": f"a{i}", "rank": 1} for i in range(14)]

            def held(rows):
                self.plugin._boards = {"people": {"mara": {"rows": rows}}}
                self.plugin._notify()
                QTest.qWait(80)
                return self.win.activeFocusItem().objectName(), ranks.property("chosen")

            self.win.resize(1000, 560)
            self.plugin._boards = {"people": {"mara": {"rows": rows}}}
            self.show()
            ranks, words = self.child("profileRanks"), self.child("awardWords")
            view = self.child("profileSheet").property("contentItem")
            self.assertGreater(words.mapToItem(view, QPointF()).y(), view.height())
            self.qml("this.rows.itemAt(0).forceActiveFocus()", ranks)
            for key, i in ((Qt.Key_Tab, 1), (Qt.Key_Right, 2), (Qt.Key_Left, 1), (Qt.Key_Space, 1)):
                QTest.keyClick(self.win, key)
                QTest.qWait(60)
                square = self.win.activeFocusItem()
                self.assertEqual(
                    (square.objectName(), square.property("checked")), (f"profileAward-{i}", True)
                )
                bottom = words.mapToItem(view, QPointF()).y() + words.height()
                self.assertLessEqual(bottom, view.height())
            # The award keeps the focus wherever it goes, and the first one gets it when it is gone.
            self.assertEqual(held(rows[1:]), ("profileAward-0", "a1"))
            self.assertEqual(held(rows), ("profileAward-1", "a1"))
            self.assertEqual(held(rows[:3]), ("profileAward-1", "a1"))
            self.assertEqual(held(rows[4:]), ("profileAward-0", "a4"))
            self.assertEqual(held(rows), ("profileAward-4", "a4"))
            # Somebody who clicked one and scrolled on stays where they are.
            flick = view.property("contentItem")
            flick.setProperty("contentY", 200)
            QTest.qWait(40)
            spot = self.qml("(p => p.x + ',' + p.y)(this.rows.itemAt(1).mapToItem(null, 20, 20))", ranks)
            QTest.mouseClick(
                self.win, Qt.LeftButton, Qt.NoModifier, QPoint(*(int(float(n)) for n in spot.split(",")))
            )
            QTest.qWait(250)
            self.assertEqual(ranks.property("chosen"), "a1")
            bottom = words.mapToItem(view, QPointF()).y() + words.height()
            self.assertLessEqual(bottom, view.height())
            flick.setProperty("contentY", 0)
            held(rows[1:])
            self.assertEqual((ranks.property("chosen"), ranks.property("current")), ("a1", 0))
            held(rows * 2)
            self.assertEqual(flick.property("contentY"), 0)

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
                self.assertEqual(
                    person(self.plugin, self.client.myId) | banner, person(self.plugin, self.client.myId)
                )
                self.assertEqual(choices(), "SetBanner AdjustBanner RemoveBanner")
            self.plugin._notify()
            self.assertEqual(choices(), "SetBanner")
            # A menu of one entry, whole, and it is the entry that was meant.
            menu = self.child("profileBannerActions")
            self.click(self.child("profileBannerMenu"))
            self.assertTrue(menu.property("visible"))
            self.assertEqual(menu.property("count"), 1)
            self.assertEqual(self.qml("this.itemAt(0).objectName", menu), "profileSetBanner")
            self.assertEqual(self.qml("this.itemAt(0).text", menu), "Choose a banner")
            self.assertTrue(self.qml("this.height >= this.itemAt(0).height", menu))
            QTest.keyClick(self.win, Qt.Key_Escape)
            QTest.qWait(200)
            self.assertFalse(menu.property("visible"))
            self.assertTrue(self.shown("profileSheet"))
            # A click that puts the menu away doesn't put the profile away as well.
            self.click(self.child("profileBannerMenu"))
            self.assertTrue(menu.property("visible"))
            QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(6, 400))
            QTest.qWait(300)
            self.assertFalse(menu.property("visible"))
            self.assertTrue(self.shown("profileSheet"))
            # Nor does one while the desktop's own dialog asks for a file.
            with patch.object(desktop_files, "dialogs", 1):
                self.client.choosingChanged.emit()
                QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(6, 400))
                QTest.qWait(300)
                self.assertTrue(self.shown("profileSheet"))
            self.client.choosingChanged.emit()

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

    def test_the_services_stand_beside_the_handle(self):
        def probe():
            page = "https://steamcommunity.com/profiles/12345678901234567"
            account = {
                "steam": {"name": "maramoon", "state": "online", "url": page},
                "twitch": {"login": "mara_tv", "name": "Mara_TV"},
                "hytale": {"name": "<b>Mara</b>"},
            }
            on = {name: {"on": True} for name in account}

            def icons(**services):
                self.plugin._accounts = {**on, **services, "people": {"mara": account}}
                self.plugin._notify()
                QTest.qWait(60)
                return [name for name in account if self.shown("profileLink-" + name)]

            self.show("zara")
            self.assertFalse(self.shown("profileLinks"))
            self.plugin._snapshot["people"]["mara"] = {}
            self.show()
            self.assertEqual(icons(), ["steam", "twitch", "hytale"])
            self.assertEqual(self.child("profileHandle").property("text"), "@mara")
            # Right after the handle, on its line.
            body = self.child("profileBody")
            handle, links = (self.child(name) for name in ("profileHandle", "profileLinks"))
            end = handle.mapToItem(body, QPointF(handle.property("width"), handle.property("height") / 2))
            start = links.mapToItem(body, QPointF(0, links.property("height") / 2))
            self.assertAlmostEqual(end.y(), start.y(), delta=1)
            self.assertTrue(0 <= start.x() - end.x() <= 6, (end, start))
            self.assertFalse(self.shown("profileNow"))
            says = {name: self.child("profileLink-" + name).property("says") for name in account}
            self.assertEqual(
                says,
                {
                    "steam": "maramoon\nOnline on Steam",
                    "twitch": "Mara_TV\nTwitch channel",
                    "hytale": "<b>Mara</b>\nHytale username, click to copy",
                },
            )
            self.assertEqual(
                [link["url"] for link in self.plugin.person("mara")["links"]],
                [page, "https://www.twitch.tv/mara_tv", ""],
            )
            QApplication.clipboard().clear()
            self.click(self.child("profileLink-hytale"))
            self.assertEqual(QApplication.clipboard().text(), "<b>Mara</b>")
            self.assertTrue(self.shown("profileSheet"))
            # A service that is off, and one nobody says anything about.
            self.assertEqual(icons(twitch={}), ["steam", "hytale"])
            account["steam"] = {}
            account["hytale"] = {"name": " "}
            self.assertEqual(icons(), ["twitch"])
            account["twitch"] = {"login": "../x"}
            self.assertEqual(icons(), [])
            self.assertFalse(self.shown("profileLinks"))

        self.run_window(probe)

    def test_the_level_is_small_and_says_the_rest_when_asked(self):
        def probe():
            self.show()
            level, name = self.child("profileLevel"), self.child("profileName")
            levels = self.plugin._people.pop("levels")
            self.plugin._rank = {}
            self.plugin._people_updated()
            QTest.qWait(60)
            self.assertFalse(level.property("visible"))
            wide = name.parentItem().width()
            # From everybody's list at once, and the rest when it has been read.
            self.plugin._people["levels"] = levels
            self.plugin._people_updated()
            QTest.qWait(60)
            self.assertEqual(level.property("says"), "Level 12")
            card = {"level": 7, "levelXP": 125, "nextXP": 295, "rank": 4, "messages": 1}
            self.plugin._rank = {"mara": rank(card)}
            self.plugin._people_updated()
            QTest.qWait(60)
            self.assertTrue(level.property("visible"))
            body = self.child("profileBody")
            spot = level.mapToItem(body, QPointF(0, 0))
            self.assertLess(level.width(), body.width() / 4)
            self.assertLess(name.parentItem().width(), wide)
            # Beside the name, no lower than what stands under it needs.
            self.assertAlmostEqual(spot.y(), name.mapToItem(body, QPointF(0, 0)).y(), delta=1)
            says = "Level 7\n125 of 295 XP to level 8\nRank 4 · 1 message"
            self.assertEqual(level.property("says"), says)
            # With a finger, which can't point at it.
            self.assertFalse(level.property("telling"))
            self.qml("this.click()", level)
            self.assertTrue(level.property("telling"))
            self.qml("this.click()", level)
            self.assertFalse(level.property("telling"))
            # A mouse says it by being there, and a click changes nothing about that.
            QTest.mouseMove(self.win, level.mapToScene(QPointF(9, 9)).toPoint())
            self.click(level)
            self.assertTrue(level.property("hovered") and level.property("telling"))
            QTest.mouseMove(self.win, name.mapToScene(QPointF(3, 3)).toPoint())
            QTest.qWait(60)
            self.assertFalse(level.property("telling"))
            # Somebody without any messages yet.
            self.plugin._rank = {"mara": rank({"level": 0, "levelXP": 0, "nextXP": 100})}
            self.plugin._people_updated()
            QTest.qWait(60)
            self.assertEqual(level.property("says"), "Level 0\n0 of 100 XP to level 1\nNot ranked yet")

        self.run_window(probe)

    def test_a_stream_shows_its_picture(self):
        def probe():
            pictures = {}
            shown = lambda plugin, path, **kind: pictures.get(path, "")  # noqa: E731

            def picture(color):
                image = QImage(32, 18, QImage.Format_RGB32)
                image.fill(QColor(color))
                data = QBuffer()
                data.open(QIODevice.WriteOnly)
                image.save(data, "PNG")
                return "data:image/png;base64," + bytes(data.data().toBase64()).decode()

            def told(**stream):
                self.plugin._snapshot["people"]["mara"] = {"live": "a"}
                self.plugin._snapshot["streams"] = [{"handle": "a", "userId": "mara", **stream}]
                self.plugin._notify()
                QTest.qWait(60)
                card = self.child("profileLive")
                still = self.child("profileLivePicture")
                self.assertEqual(self.shown("profilePictureMark"), still.isVisible())
                return still.isVisible(), round(card.height())

            def came(address, picture):
                # From the server and out of the decoder, or not at all.
                pictures[address] = picture
                self.plugin._cache[address] = picture
                self.plugin.imagesChanged.emit()
                QTest.qWait(60)

            def source():
                return self.qml("this.held", self.child("profileLivePicture"))

            with patch.object(type(self.plugin), "_shown", shown):
                self.show()
                bare, low = told()
                self.assertFalse(bare)
                # Its room is kept from the start, and given back if it doesn't come.
                pictured, high = told(stillVersion="0")
                self.assertTrue(pictured)
                self.assertFalse(source())
                came("/stills?handle=a&v=0", "")
                self.assertEqual(told(stillVersion="0"), (False, low))
                self.assertEqual(told(stillVersion="1"), (True, high))
                came("/stills?handle=a&v=1", picture("#204080"))
                self.assertEqual(told(stillVersion="1"), (True, high))
                first = source()
                self.assertTrue(first)
                still = self.child("profileLivePicture")
                self.assertAlmostEqual(still.width() * 9 / 16, still.height(), delta=1)
                self.assertAlmostEqual(high - low, still.height(), delta=3)
                # The last one stays until the next is in, and when that one fails.
                self.assertEqual(told(stillVersion="2"), (True, high))
                came("/stills?handle=a&v=2", "")
                self.assertEqual(told(stillVersion="2"), (True, high))
                self.assertEqual(source(), first)
                came("/stills?handle=a&v=3", picture("#802040"))
                self.assertEqual(told(stillVersion="3"), (True, high))
                self.assertNotEqual(source(), first)
                # Without pictures on the server it goes.
                self.assertEqual(told(), (False, low))
                self.assertTrue(told(stillVersion="1")[0])
                twitch = {"source": "twitch", "twitchLogin": "mara", "stillVersion": "1"}
                self.assertFalse(told(**twitch)[0])
                self.assertTrue(told(**twitch, previewVersion="7")[0])
                self.plugin._snapshot["people"]["finn"] = {"live": "b"}
                # Another person's stream never shows it.
                self.plugin._snapshot["streams"].append({"handle": "b", "stillVersion": "1"})
                self.show("finn")
                self.assertTrue(self.shown("profileLive"))
                self.assertFalse(source())
                # A click on it watches.
                self.show()
                told(stillVersion="1")
                self.click(self.child("profileLivePicture"))
                self.assertFalse(self.shown("profileSheet"))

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
                item for item in self.win.findChildren(QObject, "sheetClose") if item.property("visible")
            )
            self.click(close)
            self.assertFalse(self.shown("profileSheet"))
            # Your own status opens from its bubble, over the profile, which stays.
            self.show(self.client.myId)
            self.assertTrue(self.shown("profileStatus"))
            self.assertEqual(self.child("profileCustomStatus").property("text"), "Set a status")
            self.click(self.child("profileStatus"))
            self.assertTrue(self.shown("statusSheet"))
            # What is over the profile isn't beside it.
            self.click(self.child("statusEmojiName"))
            QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(6, 400))
            QTest.qWait(300)
            self.assertTrue(self.shown("statusSheet"))
            self.assertTrue(self.shown("profileSheet"))
            QTest.keyClick(self.win, Qt.Key_Escape)
            QTest.qWait(400)
            self.assertFalse(self.shown("statusSheet"))
            self.assertTrue(self.shown("profileSheet"))

        self.run_window(probe)

    def test_a_status_ends_when_it_was_asked_to(self):
        # What Mattermost takes, next to an end that is still to come. No word at all is a status that stays.
        words = ["30 minutes", "1 hour", "4 hours", "Today", "This week", "Never"]
        taken = ["thirty_minutes", "one_hour", "four_hours", "today", "this_week", ""]

        def sent():
            self.qml(
                "extras.setStatus('dat_boyo', 'Dat boyo..', extraUI.durations[this.currentIndex])", self.box
            )
            call = self.client.api.request.call_args
            self.assertEqual(call.args[:2], ("PUT", "/api/v4/users/me/status/custom"))
            self.client.extras._set(saving=False)
            body = call.args[3]
            self.assertEqual((body["emoji"], body["text"]), ("dat_boyo", "Dat boyo.."))
            end = body.get("expires_at")
            if end:
                self.assertGreater(datetime.fromisoformat(end).timestamp(), time.time() - 1)
            return body["duration"], bool(end)

        def opened(status):
            self.client.extras._set(custom=custom_status({"props": {"customStatus": status}}))
            self.qml("extraUI.editStatus()")
            QTest.qWait(300)
            return self.box.property("currentText")

        def common(bigscreen):
            self.box = self.child("statusExpiry")
            self.show(self.client.myId)
            self.assertEqual(opened(None), "Today")
            self.assertTrue(self.box.property("visible"))
            for said, word in zip(words, taken):
                self.assertEqual(opened({"text": "Away", "duration": word}), said)
            # One with a date of its own, from the web.
            self.assertEqual(opened({"text": "Away", "duration": "date_and_time"}), "Today")

        def desktop():
            common(False)
            for i, word in enumerate(taken):
                self.box.setProperty("currentIndex", i)
                self.assertEqual(sent(), (word, bool(word)))

        def remote():
            common(True)
            self.box.forceActiveFocus()
            at = 3
            # OK opens the list, and OK again takes what Up and Down came to.
            for i in (4, 5, 0, 1, 2, 3):
                ok = Qt.Key_Select if i % 2 else Qt.Key_Return
                self.press(ok)
                self.assertTrue(self.box.property("open"))
                self.press(*[Qt.Key_Down if i > at else Qt.Key_Up] * abs(i - at), ok)
                self.assertFalse(self.box.property("open"))
                self.assertEqual(
                    (self.box.property("currentText"), self.box.hasActiveFocus()), (words[i], True)
                )
                self.assertEqual(sent(), (taken[i], bool(taken[i])))
                at = i
            # Back leaves the list and not the page.
            self.press(ok, Qt.Key_Up, Qt.Key_Back)
            self.assertEqual(
                (self.box.property("currentText"), self.box.hasActiveFocus()), (words[3], True)
            )

        self.run_window(desktop)
        self.run_window(remote, "Bigscreen")

    def test_the_remote_reaches_what_is_under_the_last_action(self):
        def probe():
            win = self.win
            win.resize(1920, 1080)
            self.role("system_user system_admin")
            self.plugin._boards = {"people": {}}
            card = {"level": 7, "levelXP": 125, "nextXP": 295, "rank": 4, "messages": 1}
            self.plugin._rank = {uid: rank(card) for uid in ("mara", self.client.myId)}

            def on(uid):
                self.plugin._snapshot["people"][uid] = {"live": "a", "voice": {"muted": True}}
                self.plugin._accounts = {
                    "steam": {"on": True},
                    "hytale": {"on": True},
                    "people": {
                        uid: {
                            "activity": {"kind": "playing", "title": "Hades II"},
                            "steam": {"name": "leop", "state": "online"},
                            "hytale": {"name": "LeoP"},
                        }
                    },
                }
                self.show(uid)
                self.plugin._rank = {uid: rank(card)}
                self.plugin._people_updated()
                QTest.qWait(200)

            def seen(name):
                sheet = self.child("profileSheet")
                area = "this.flick"
                top, view = (self.qml(f"{area}.{part}", sheet) for part in ("contentY", "height"))
                body = self.child("profileBody")
                item = self.child(name)
                y = item.mapToItem(body, QPointF(0, 0)).y()
                return y >= top - 1 and y + item.property("height") <= top + view + 1

            def stops(key):
                names = []
                while len(names) < 20:
                    QTest.keyClick(win, key)
                    QTest.qWait(30)
                    names.append(win.activeFocusItem().objectName())
                    if names[-1] == "profileClose":
                        return names
                self.fail(f"the remote went round: {names}")

            on("mara")
            self.assertEqual(win.activeFocusItem().objectName(), "profileMessage")
            self.assertTrue(self.shown("profileNow"))
            stops(Qt.Key_Down)
            for name in ("profileLive", "profileNow"):
                self.assertTrue(seen(name), name)
            # A button that goes doesn't keep the remote.
            menu = self.child("profileBannerMenu")
            self.assertTrue(menu.property("visible"))
            menu.forceActiveFocus(Qt.TabFocusReason)
            self.plugin._people["looks"]["people"].pop("mara", None)
            self.plugin._people_updated()
            QTest.qWait(60)
            self.assertFalse(menu.property("visible"))
            self.assertEqual(win.activeFocusItem().objectName(), "profileClose")
            # Up past the first stop shows the top again.
            stops(Qt.Key_Up)
            self.assertTrue(seen("profileHeader"))
            self.assertTrue(self.shown("profileSheet"))

            # On your own the remote goes down the page as it is drawn.
            on(self.client.myId)
            names = stops(Qt.Key_Down)
            body = self.child("profileBody")
            tops = [self.child(name).mapToItem(body, QPointF(0, 0)).y() for name in names[:-1]]
            self.assertEqual(tops, sorted(tops), names)
            self.assertIn("profilePresence", names)
            self.assertIn("profileLink-steam", names)
            self.assertLess(names.index("profileLink-steam"), names.index("profilePresence"))
            self.assertTrue(seen("profileNow"))
            # The services and the level stand on one line, and what is reached says what it is.
            steam = self.child("profileLink-steam")
            steam.forceActiveFocus(Qt.TabFocusReason)
            for name, says in (
                ("profileLink-hytale", "LeoP\nHytale username"),
                ("profileLevel", "Level 7\n125 of 295 XP to level 8\nRank 4 · 1 message"),
            ):
                QTest.keyClick(win, Qt.Key_Right)
                QTest.qWait(250)
                item = win.activeFocusItem()
                self.assertEqual(item.objectName(), name)
                self.assertEqual(item.property("says"), says)
                self.assertTrue(item.property("telling"))

        self.run_window(probe, "Bigscreen")


if __name__ == "__main__":
    unittest.main()
