"""Plans that were posted in a chat: their cards on both, and on a television the page behind OK."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QEvent, QLocale, QObject, QPointF, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.plugin import BASE

OK = Qt.Key_Select
BACK = Qt.Key_Back
HOUR = 3_600_000
ART = Path(__file__).parents[1] / "data/icons/512.png"
MOVIE, GAME, PLAIN, GONE = (c * 16 for c in "abcd")
FIND = """
(function look(item) {
    if (item.objectName === "%s" && item.visible) return item
    for (const child of item.children) {
        const found = look(child)
        if (found) return found
    }
    return null
})(%s)
"""
WINDOW = "(function top(item) { return item.parent ? top(item.parent) : item })(ui.contentItem)"


def who(uid):
    return {"userId": uid, "who": uid.title()}


class PlanPosts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        before = QLocale()
        self.addCleanup(QLocale.setDefault, before)
        QLocale.setDefault(QLocale("en_GB"))
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))
        self.calls = []
        self.refusal = ""
        self.pictures = True
        now = int(time.time() * 1000)
        self.schedule = [
            who("mara")
            | dict(
                id=MOVIE,
                title="Movie night",
                startsAt=now + 3 * HOUR,
                category="movie",
                joined=[who("finn")],
            )
            | dict(
                media=dict(
                    ref="tmdb:movie:949",
                    kind="movie",
                    title="Heat",
                    year="1995",
                    overview="A thief plans one last robbery.",
                    facts="Crime · 2h 50m",
                    source="TMDB",
                )
            ),
            who("mara")
            | dict(id=GAME, title="Portal 2", startsAt=now - HOUR, category="game", joined=[who("leo")])
            | dict(
                media=dict(
                    ref="steam:620",
                    kind="game",
                    title="Portal 2",
                    year="2011",
                    overview="Puzzles with portals.",
                    source="Steam",
                )
            ),
            who("finn") | dict(id=PLAIN, title="Coffee", startsAt=now + 30 * HOUR, category="", joined=[]),
        ]

    def server(self, method, path, done, body=None, **_):
        route = path.removeprefix(BASE)
        self.calls.append((route, body))
        data, error, status = {}, "", 200
        if route.startswith("/media/image?"):
            if self.pictures:
                data = ART.read_bytes()
            else:
                data, error, status = None, "Not just now", 502
        elif route == "/access":
            data = dict(self.plugin._access)
        elif route == "/whep":
            return  # The stream is on its way for as long as the test takes.
        elif route == "/schedule/join":
            if self.refusal:
                data, error, status = None, self.refusal, 409
            else:
                plan = next(p for p in self.schedule if p["id"] == body["id"])
                rest = [p for p in plan["joined"] if p["userId"] != "leo"]
                plan["joined"] = rest + ([who("leo")] if body["join"] else [])
        elif route == "/streams":
            data = self.snapshot()
        else:
            data, error, status = None, "Not here", 404
        QTimer.singleShot(20, lambda: done(data, error, status, {}))

    def snapshot(self):
        streams = [dict(handle="h-mara", userId="mara", title="Mara", viewers=1, source="obs")]
        plans = [dict(p, joined=list(p["joined"])) for p in self.schedule]
        return dict(
            self.plugin._snapshot, schedule=plans, streams=streams, people={"mara": {"live": "h-mara"}}
        )

    def post(self, number, plan="", start=0, **more):
        ident = f"p{number}"
        self.client.raw[ident] = dict(
            id=ident,
            channel_id=self.client.channelId,
            user_id="mara",
            create_at=int(time.time() * 1000) - (60 - number) * 60_000,
            message="Who is in?",
            metadata={},
        )
        if plan:
            self.client.raw[ident] |= dict(
                type="custom_villanet_plan",
                message="A plan\nhttps://example.invalid/plug/plan/" + plan,
                props={"villanet_plan_id": plan, "villanet_plan_starts_at": start},
            )

    def run_window(self, probe, mode="Bigscreen", plans=(MOVIE, GAME, PLAIN, GONE), size=(1280, 720)):
        def start(win, client):
            self.win, self.client, self.plugin = win, client, client.plugin
            win.showNormal()
            win.resize(*size)
            win.requestActivate()
            client.demo()
            QTest.qWait(150)
            client.api.request = self.server
            client._demo = client.api.demo = self.plugin._preview = False
            client.api.my_id = client._myId = "leo"
            self.plugin._access.update(access="linked", configured=True, contract=4)
            self.plugin._snapshot = self.snapshot()
            client.raw = {}
            for number, plan in enumerate(plans):
                self.post(number, plan, int(time.time() * 1000) + HOUR)
            client._render()
            client.changed.emit()
            self.plugin.cardsChanged.emit()
            self.plugin._notify()
            QTest.qWait(300)
            self.list = win.findChild(QObject, "timeline")
            if mode == "Bigscreen":
                QTest.keyClick(win, OK)
                self.settle(lambda: self.focus() == "timeline")
            probe()

        self.assertEqual(_window(self.app, Config(), mode, probe=start), 0)

    # Tools.

    def settle(self, done, seconds=4):
        end = time.monotonic() + seconds
        while not done() and time.monotonic() < end:
            QTest.qWait(20)
        self.assertTrue(done(), (self.focus(), self.calls))

    def qml(self, code):
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), self.win, code)
        value = expr.evaluate()[0]
        self.assertFalse(expr.hasError(), expr.error().toString())
        return value

    def find(self, name, inside=WINDOW):
        return self.qml(FIND % (name, inside))

    def card(self, number, name="planCard"):
        """A part of the card of that post, which may be out of sight."""
        self.list.setProperty("currentIndex", number)
        self.settle(lambda: self.list.property("currentItem"))
        found = []

        def look(item):
            if item.objectName() == name and item.isVisible():
                found.append(item)
            for child in item.childItems():
                look(child)

        look(self.list.property("currentItem"))
        return found[0] if found else None

    def text(self, name, number=None):
        item = self.find(name) if number is None else self.card(number, name)
        return item.property("text") if item else None

    def focus(self):
        item = self.win.activeFocusItem()
        while item and not item.objectName():
            item = item.parentItem()
        return item.objectName() if item else ""

    def answer(self):
        """What the server says now has come in."""
        self.plugin._snapshot = self.snapshot()
        self.plugin.cardsChanged.emit()
        self.plugin._notify()
        QTest.qWait(30)

    def hold(self, key, seconds):
        """As a remote or a keyboard sends it: again and again after half a second."""
        self.app.sendEvent(self.win, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier))
        QTest.qWait(500)
        for _ in range(int((seconds - 0.5) / 0.04)):
            self.app.sendEvent(self.win, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, "", True))
            QTest.qWait(40)
        self.app.sendEvent(self.win, QKeyEvent(QEvent.KeyRelease, key, Qt.NoModifier))

    def streaming(self):
        """The stream fills the screen and has the remote, and one Back leaves it."""
        self.opened("playbackSurface")
        QTest.qWait(200)
        self.assertEqual(self.focus(), "playbackSurface")
        self.assertTrue(self.qml("playback.expanded"))
        self.press(BACK)
        self.settle(lambda: not self.qml("playback.expanded"))

    def press(self, *keys):
        for key in keys:
            QTest.keyClick(self.win, key)
            QTest.qWait(40)

    def click(self, item):
        at = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, at)

    def opened(self, name="tvPlanJoinButton"):
        self.settle(lambda: self.focus() == name)

    def joins(self):
        return [body for route, body in self.calls if route == "/schedule/join"]

    # The card.

    def test_the_card_on_a_desktop(self):
        def probe():
            self.assertEqual(self.text("planTitle", 0), "Movie night")
            self.assertRegex(self.text("planWhen", 0), r" · in 3 hours$")
            self.assertEqual(self.text("planPeople", 0), "Mara with Finn")
            self.assertFalse(self.card(0, "planWatch"))
            self.settle(lambda: self.card(0, "planPicture").property("loaded"))
            self.assertIn(("/media/image?ref=tmdb%3Amovie%3A949&size=backdrop", None), self.calls)
            self.assertTrue(self.card(0, "wayMark"))

            self.assertRegex(self.text("planWhen", 1), r" · live now$")
            self.assertTrue(self.card(1, "planLive"))
            self.assertEqual(self.text("planJoin", 1), "Leave")
            self.assertTrue(self.card(1, "planWatch"))

            self.assertRegex(self.text("planWhen", 2), r" · (tomorrow|in 2 days)$")
            self.assertEqual(self.text("planPeople", 2), "Finn")
            self.assertFalse(self.card(2, "planPicture"))

            self.assertEqual(self.text("planTitle", 3), "This plan was cancelled.")
            self.assertFalse(self.card(3, "planJoin") or self.card(3, "planPeople"))

            # It joins where it is, and opens the page of plans.
            self.card(0)
            self.qml("chat.focusMessages()")
            QTest.qWait(200)
            self.click(self.card(0, "planJoin"))
            self.settle(lambda: self.text("planJoin", 0) == "Leave")
            self.assertEqual(self.joins(), [{"id": MOVIE, "join": True}])
            self.assertEqual(self.text("planPeople", 0), "Mara with Finn and Leo")
            self.assertFalse(self.win.property("showingPlugin"))
            self.click(self.card(0, "planTitle"))
            self.settle(lambda: self.win.property("showingPlugin"))

        self.run_window(probe, "Desktop", size=(1280, 1000))

    def test_ones_own_plan_a_full_one_and_one_that_is_not_known_yet(self):
        self.schedule[0] |= who("leo")
        self.schedule[2]["full"] = True

        def probe():
            self.assertEqual(self.text("planStanding", 0), "Your plan")
            self.assertEqual(self.text("planStanding", 2), "Full")
            self.assertFalse(self.card(0, "planJoin") or self.card(2, "planJoin"))
            self.plugin._snapshot = {}
            self.plugin.cardsChanged.emit()
            self.plugin._notify()
            QTest.qWait(50)
            self.assertEqual(self.text("planTitle", 0), "Loading…")
            self.assertFalse(self.card(0, "planJoin") or self.card(0, "planStanding"))

            self.plugin._access.update(access="locked")
            self.plugin._notify()
            QTest.qWait(50)
            self.assertEqual(self.text("planTitle", 0), "Open Matty to view this plan")
            self.assertRegex(self.text("planWhen", 0), r"^\w+ \d+ \w+, \d\d:\d\d$")
            self.assertEqual(self.text("planUnlock", 0), "Open Matty")
            self.assertFalse(self.card(0, "planJoin") or self.card(0, "planPeople"))

        self.run_window(probe, "Desktop", size=(1280, 1000))

    def test_a_plan_that_ran_its_time_was_not_cancelled(self):
        def probe():
            # Three hours after its start the server takes it off the list.
            start = int(time.time() * 1000) - 3 * HOUR + 1000
            self.schedule[2]["startsAt"] = start
            self.post(20, PLAIN, start)
            self.answer()
            self.client._render()
            self.settle(lambda: self.list.property("count") == 2)
            self.assertRegex(self.text("planWhen", 1), r" · due now$")
            QTest.qWait(1100)
            del self.schedule[2]
            self.answer()
            self.assertEqual(self.text("planTitle", 1), "This stream has been and gone.")

        self.run_window(probe, "Desktop", plans=("",), size=(1280, 1000))

    # The page behind it on a television.

    def test_ok_opens_the_plan_and_back_returns_to_its_post(self):
        def probe():
            for _ in range(20):
                if self.list.property("okTarget") == "p0":
                    break
                self.press(Qt.Key_Up)
                QTest.qWait(80)
            self.press(OK)
            self.opened()
            self.assertEqual(self.text("tvPlanTitle"), "Movie night")
            self.assertEqual(self.text("tvPlanAbout"), "Heat")
            self.assertEqual(self.text("tvPlanKind"), "Movie · 1995 · Crime · 2h 50m")
            self.assertEqual(self.text("tvPlanOverview"), "A thief plans one last robbery.")
            self.assertEqual(self.text("tvPlanPeople"), "Mara with Finn")
            self.assertEqual(self.text("tvPlanSource"), "Data from TMDB")
            self.settle(lambda: self.find("tvPlanCover").property("loaded"))
            self.assertIn(("/media/image?ref=tmdb%3Amovie%3A949&size=cover", None), self.calls)
            # A post that comes in meanwhile does not take the place of this one.
            self.post(20)
            self.client._render()
            QTest.qWait(150)
            self.press(BACK)
            self.opened("timeline")
            self.assertEqual(self.list.property("okTarget"), "p0")
            card = self.card(0)
            at = card.mapToItem(self.list, QPointF(0, 0)).y()
            self.assertTrue(-1 <= at and at + card.height() <= self.list.height() + 1, at)

        self.run_window(probe, plans=(MOVIE, GAME, "", ""))

    def test_joining_and_leaving_with_the_remote(self):
        def probe():
            self.press(OK)
            self.opened()
            # A second OK in a hurry does not take it back.
            self.press(OK, OK)
            self.settle(lambda: self.text("tvPlanStanding") == "You’re in")
            self.press(OK)
            QTest.qWait(200)
            self.assertEqual(self.joins(), [{"id": MOVIE, "join": True}])
            self.assertEqual(self.text("tvPlanPeople"), "Mara with Finn and Leo")
            self.opened()
            QTest.qWait(700)
            self.press(OK)
            self.settle(lambda: not self.text("tvPlanStanding"))
            self.assertEqual(self.joins()[1:], [{"id": MOVIE, "join": False}])

            QTest.qWait(800)
            self.refusal = "This plan is full."
            self.press(OK)
            self.settle(lambda: self.text("tvPlanNews") == self.refusal)
            self.opened()
            QTest.qWait(800)
            before = len(self.joins())
            self.hold(OK, 1.5)
            self.assertEqual(len(self.joins()), before + 1)

        self.run_window(probe, plans=("", MOVIE))

    def test_the_way_between_the_buttons(self):
        def probe():
            self.press(OK)
            # One who is in already finds nothing under OK that would take them out.
            self.opened("tvPlanWatchButton")
            for key, name in (
                (Qt.Key_Left, "tvPlanWatch"),
                (Qt.Key_Down, "tvPlanWatch"),
                (Qt.Key_Right, "tvPlanJoin"),
                (Qt.Key_Right, "tvPlanPlans"),
                (Qt.Key_Right, "tvPlanPlans"),
                (Qt.Key_Up, "tvPlanClose"),
                (Qt.Key_Down, "tvPlanWatch"),
            ):
                self.press(key)
                self.assertEqual(self.focus(), name + "Button")
            self.press(Qt.Key_Up, OK)
            self.opened("timeline")
            self.press(OK)
            self.opened("tvPlanWatchButton")
            self.press(OK)
            self.streaming()
            self.assertTrue(self.win.property("showingPlugin"))
            self.assertEqual(self.plugin.section, 0)
            self.assertFalse(self.find("tvPlanTitle"))

        self.run_window(probe, plans=("", GAME))

    def test_watching_from_the_menu(self):
        def probe():
            self.hold(OK, 0.7)
            self.opened("sharedPostWatch")
            self.press(OK)
            self.streaming()

        self.run_window(probe, plans=("", GAME))

    def test_back_leads_to_the_plan_and_not_to_what_came_after_it(self):
        def probe():
            self.press(OK)
            self.opened()
            for number in range(20, 25):
                self.post(number)
                self.client.raw[f"p{number}"]["message"] = "A longer answer.\n" * 6
                self.client._render()
                QTest.qWait(50)
            self.press(BACK)
            self.opened("timeline")
            QTest.qWait(200)
            self.assertEqual(self.list.property("okTarget"), "p1")
            card = self.card(1)
            at = card.mapToItem(self.list, QPointF(0, 0)).y()
            self.assertTrue(-1 <= at and at + card.height() <= self.list.height() + 1, at)

        self.run_window(probe, plans=("", MOVIE))

    def test_back_where_the_post_was_deleted_meanwhile(self):
        def probe():
            self.press(OK)
            self.opened()
            del self.client.raw["p1"]
            self.client._render()
            QTest.qWait(50)
            self.press(BACK)
            self.opened("timeline")
            self.assertEqual(self.list.property("currentIndex"), 0)
            # It was the latest one, so the chat still goes along with what comes in.
            self.post(20)
            self.client._render()
            self.settle(lambda: self.list.property("currentIndex") == 1)

        self.run_window(probe, plans=("", MOVIE))

    def test_a_mouse_opens_it_and_back_leads_there_too(self):
        def probe():
            self.assertEqual(self.list.property("okTarget"), "p1")
            card = self.qml(FIND % ("planCard", WINDOW))
            self.click(card)
            self.opened()
            self.press(BACK)
            self.opened("timeline")
            self.assertEqual(self.list.property("okTarget"), "p0")

        self.run_window(probe, plans=(PLAIN, ""))

    def test_a_held_ok_signs_up_once(self):
        def probe():
            for key in (OK, Qt.Key_Return):
                self.press(OK)
                self.opened()
                before = len(self.joins())
                self.hold(key, 2)
                self.assertEqual(self.joins()[before:], [{"id": MOVIE, "join": True}])
                self.assertEqual(self.text("tvPlanStanding"), "You’re in")
                self.press(BACK)
                self.opened("timeline")
                self.schedule[0]["joined"].pop()
                self.answer()

        self.run_window(probe, plans=("", MOVIE))

    def test_join_is_selected_once_the_plan_is_known(self):
        def probe():
            self.plugin._snapshot = {}
            self.plugin.cardsChanged.emit()
            self.press(OK)
            self.opened("tvPlanPlansButton")
            self.assertEqual(self.text("tvPlanTitle"), "Loading…")
            self.answer()
            self.opened()
            self.assertEqual(self.text("tvPlanTitle"), "Movie night")
            # Whoever went on to another button meanwhile stays there.
            self.plugin._snapshot = {}
            self.plugin.cardsChanged.emit()
            self.opened("tvPlanPlansButton")
            self.press(Qt.Key_Up)
            self.opened("tvPlanCloseButton")
            self.answer()
            QTest.qWait(100)
            self.assertEqual(self.focus(), "tvPlanCloseButton")

        self.run_window(probe, plans=("", MOVIE))

    def test_the_page_makes_way_once_the_plugin_is_locked(self):
        def probe():
            self.press(OK)
            self.opened()
            self.plugin._access.update(access="locked")
            self.plugin._drop()
            self.plugin._notify()
            self.opened("timeline")
            self.assertEqual(self.list.property("okTarget"), "p1")
            self.assertEqual(self.text("planTitle", 1), "Open Matty to view this plan")

        self.run_window(probe, plans=("", MOVIE))

    def test_pictures_that_failed_are_asked_for_again(self):
        self.pictures = False

        def probe():
            self.settle(lambda: any("backdrop" in route for route, _ in self.calls))
            QTest.qWait(100)
            self.assertFalse(self.card(1, "planPicture").property("loaded"))
            self.pictures = True
            self.press(OK)
            self.opened()
            self.settle(lambda: self.find("tvPlanCover").property("loaded"))
            self.settle(lambda: self.find("tvPlanBackdrop").property("loaded"))

        self.run_window(probe, plans=("", MOVIE))

    def test_a_plan_that_is_cancelled_while_it_is_open(self):
        def probe():
            self.press(OK)
            self.opened()
            del self.schedule[0]
            self.plugin._snapshot = self.snapshot()
            self.plugin.cardsChanged.emit()
            self.plugin._notify()
            self.opened("tvPlanPlansButton")
            self.assertEqual(self.text("tvPlanTitle"), "Movie night")
            self.assertEqual(self.text("tvPlanWhen"), "This plan was cancelled.")
            self.press(OK)
            self.settle(lambda: self.win.property("showingPlugin"))

        self.run_window(probe, plans=("", MOVIE))

    def test_the_menu_is_behind_a_long_ok_and_behind_one_that_is_over(self):
        def probe():
            QTest.keyPress(self.win, OK)
            QTest.qWait(700)
            QTest.keyRelease(self.win, OK)
            self.opened("sharedPostOpen")
            self.press(OK)
            self.opened()
            self.press(BACK)
            self.opened("timeline")
            self.assertEqual(self.list.property("okTarget"), "p1")
            self.press(Qt.Key_Up)
            self.settle(lambda: self.list.property("okTarget") == "p0")
            self.press(OK)
            menu = self.win.findChild(QObject, "messageActions")
            self.settle(lambda: menu.property("opened"))
            self.assertFalse(self.find("tvPlanTitle") or self.find("sharedPostOpen"))

        self.run_window(probe, plans=(GONE, PLAIN))

    def test_the_page_goes_with_its_chat(self):
        def probe():
            self.press(OK)
            self.opened()
            other = next(c["id"] for c in self.client.channels if c["id"] != self.client.channelId)
            with patch.object(self.client, "load_posts", create=True):
                self.client._channelId = other
                self.client.navigation.emit()
            self.settle(lambda: not self.find("tvPlanTitle"))

        self.run_window(probe, plans=("", MOVIE))


if __name__ == "__main__":
    unittest.main()
