"""The calendar of Up next, and the sheets for a plan and for free times: by remote, keyboard and mouse."""

import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QLocale, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QAccessible
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config

OK = Qt.Key_Select
# Nine to five, as an older app saved it.
NINE_TO_FIVE = [{"days": [1, 2, 3, 4, 5], "from": "09:00", "to": "17:00"}]
FIND = """
(function look(item) {
    if (item.objectName === "%s" && item.visible) return item
    for (const child of item.children) {
        const found = look(child)
        if (found) return found
    }
    return null
})((function top(item) { return item.parent ? top(item.parent) : item })(ui.contentItem))
"""


class Sheets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        before = QLocale()
        self.addCleanup(QLocale.setDefault, before)
        QLocale.setDefault(QLocale("en_GB"))
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))

    def run_window(self, probe, mode="Bigscreen", size=(1280, 720)):
        def start(win, client):
            self.win, self.client, self.plugin = win, client, client.plugin
            win.showNormal()
            win.resize(*size)
            win.requestActivate()
            client.demo()
            QTest.qWait(150)
            self.qml("ui.showPlugin()", win)
            self.settle(lambda: self.find("pluginTab2"))
            self.plugin.selectSection(2)
            self.client_plans = self.plugin.plans
            self.settle(lambda: self.find("freeDay0") and self.find("pluginCards").height() > 150)
            QTest.qWait(100)
            self.qml("pluginPanel.firstFocus()", win)
            self.on("pluginTab2")
            probe()

        self.assertEqual(_window(self.app, Config(), mode, probe=start), 0)

    # Tools.

    def settle(self, done, seconds=4):
        end = time.monotonic() + seconds
        while not done() and time.monotonic() < end:
            QTest.qWait(20)
        self.assertTrue(done())

    def find(self, name):
        """The item on screen with this name. Asked in QML, so that Python keeps no part of what comes and goes."""
        return self.qml(FIND % name, self.win)

    def qml(self, code, item):
        expr = QQmlExpression(QQmlEngine.contextForObject(item), item, code)
        value = expr.evaluate()[0]
        self.assertFalse(expr.hasError(), expr.error().toString())
        return value

    def focus(self):
        item = self.win.activeFocusItem()
        while item and not item.objectName():
            item = item.parentItem()
        return item.objectName() if item else ""

    def on(self, name):
        def there():
            # For a moment after a sheet closes it can be on the calendar's old place, which is hidden by then.
            return self.focus() == name and self.win.activeFocusItem().isVisible()

        try:
            self.settle(there, 1.5)
        except AssertionError:
            self.fail(f"Expected focus on {name}, and it is on {self.focus()}")
        self.shows(name)

    def shows(self, name):
        """All of an item is inside the window, and inside the list or page that scrolls it."""
        item = self.find(name)
        box = item.mapRectToScene(item.boundingRect())
        part = item
        while part:
            if part is self.win.contentItem() or part.property("clip"):
                around = part.mapRectToScene(part.boundingRect()).adjusted(-1, -1, 1, 1)
                self.assertTrue(around.contains(box), f"{name} at {box} is cut off by {around}")
            part = part.parentItem()

    def press(self, *keys, at=None):
        for key in keys:
            QTest.keyClick(self.win, key)
            QTest.qWait(30)
        if at:
            self.on(at)

    def type(self, text):
        for letter in text:
            QTest.keyClick(self.win, letter)
        QTest.qWait(30)

    def until(self, key, name):
        for _ in range(20):
            if self.focus() == name:
                return
            self.press(key)
        self.fail(f"Never came to {name}, and is on {self.focus()}")

    def click(self, name):
        item = self.find(name)
        self.assertIsNotNone(item, name)
        self.shows(name)
        point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, point)
        QTest.qWait(50)

    def opened(self, name, open_=True):
        self.settle(
            lambda: self.win.findChild(QObject, name).property("opened" if open_ else "visible") is open_
        )

    def go(self, index):
        """Along the calendar with the arrow keys."""
        times = self.plugin.freeTimes
        while times.chosen != index:
            before = times.chosen
            self.press(Qt.Key_Right if index > before else Qt.Key_Left)
            self.assertEqual(abs(times.chosen - before), 1)
        self.on(f"freeDay{index}")

    def calendar(self):
        """Down to the calendar, past the plans on TV."""
        self.until(Qt.Key_Down, f"freeDay{self.plugin.freeTimes.chosen}")

    def snapshot(self, **changes):
        self.plugin._snapshot = self.plugin._snapshot | changes
        self.plugin.cardsChanged.emit()
        QTest.qWait(100)

    def day(self, state, later=0):
        return next(
            i for i, day in enumerate(self.plugin.freeTimes.days) if i >= later and day["state"] == state
        )

    def counted(self, shifts=NINE_TO_FIVE, off=(), zone="UTC"):
        """The reader has said when they are free, some time before."""
        self.plugin.sample.hours("PUT", {"zone": zone, "shifts": list(shifts), "off": list(off)})
        self.plugin.freeTimes.read()
        QTest.qWait(100)

    def words(self, name):
        item = self.find(name)
        return item.property("text") if item else None

    # The card.

    def test_a_remote_is_asked_above_the_plans_while_the_reader_is_not_counted(self):
        def probe():
            times = self.plugin.freeTimes
            self.assertEqual(self.words("freeTimesAsks"), "You’re not counted yet.")
            self.press(Qt.Key_Down, at="freeTimesHours")
            self.assertEqual(self.words("freeTimesHours"), "Add your free times")
            self.press(Qt.Key_Down, at="planNew")
            self.press(Qt.Key_Down, at="pluginCard0")
            self.press(Qt.Key_Down, at="pluginCard1")
            self.press(Qt.Key_Down, at=f"freeDay{times.chosen}")
            self.shows("freeTimesPlan")  # All of the card, and not only the day.
            self.press(Qt.Key_Up, at="pluginCard1")
            self.press(Qt.Key_Up, at="pluginCard0")
            self.press(Qt.Key_Up, at="planNew")
            self.press(Qt.Key_Up, at="freeTimesHours")
            self.press(Qt.Key_Up, at="pluginTab2")
            # Without a plan the calendar is there with the question.
            self.snapshot(schedule=[])
            self.press(Qt.Key_Down, at="freeTimesHours")
            self.press(Qt.Key_Down, at=f"freeDay{times.chosen}")
            self.shows("freeTimesKey")
            self.press(Qt.Key_Up)
            self.until(Qt.Key_Up, "freeTimesHours")
            self.press(Qt.Key_Up, at="pluginTab2")
            # And without a calendar there is the question alone.
            with patch.object(self.plugin.sample, "times", lambda _: {"people": [], "days": times_none()}):
                self.snapshot(schedule=self.client_plans)
                times.read()
                QTest.qWait(100)
            self.assertEqual(self.words("freeTimesAsks"), "Nobody has added their free times yet.")
            self.press(Qt.Key_Down, at="freeTimesHours")
            self.press(Qt.Key_Down, Qt.Key_Down, Qt.Key_Down, at="pluginCard1")
            self.press(Qt.Key_Down, at="pluginCard1")
            self.assertFalse(self.find("freeDay0"))

        def times_none():
            return [{"date": f"2026-01-{day:02}", "best": None} for day in range(5, 19)]

        self.run_window(probe)

    def test_a_remote_goes_through_the_plans_and_then_the_calendar(self):
        def probe():
            self.counted()
            times = self.plugin.freeTimes
            for name in ("planNew", "planJoin0", "planJoin1"):
                self.shows(name)
            self.press(Qt.Key_Down, at="planNew")
            self.press(Qt.Key_Down, at="pluginCard0")
            self.press(Qt.Key_Down, at="pluginCard1")
            self.press(Qt.Key_Down, at=f"freeDay{times.chosen}")
            self.shows("freeTimes")
            self.go(self.day("some", 7))
            self.press(Qt.Key_Down, at="freeTimesPlan")
            self.press(Qt.Key_Down, at="freeTimesPlan")
            # News of the plans leaves the remote and the page where they are.
            scroll = self.find("pluginCards").property("contentY")
            self.snapshot(schedule=[dict(plan, who="Leo Park") for plan in self.plugin.plans])
            self.on("freeTimesPlan")
            self.assertAlmostEqual(self.find("pluginCards").property("contentY"), scroll, delta=1)
            self.press(Qt.Key_Up, at=f"freeDay{times.chosen}")
            self.press(Qt.Key_Up, Qt.Key_Up, at="freeTimesHours")
            self.press(Qt.Key_Up, at="pluginCard1")
            self.press(Qt.Key_Up, at="pluginCard0")
            self.press(Qt.Key_Up, at="planNew")
            self.press(Qt.Key_Up, at="pluginTab2")

        self.run_window(probe)

    def test_the_calendar_moves_with_the_first_plan_and_the_remote_with_it(self):
        def probe():
            self.counted()
            times, plans = self.plugin.freeTimes, self.plugin.plans
            self.snapshot(schedule=[])
            self.press(Qt.Key_Down, at=f"freeDay{times.chosen}")
            self.go(9)
            self.snapshot(schedule=plans)
            self.on("freeDay9")
            self.press(Qt.Key_Up, Qt.Key_Up, Qt.Key_Up, at="pluginCard1")
            self.press(Qt.Key_Down, at="freeDay2")
            self.snapshot(schedule=[])
            self.on("freeDay2")
            self.press(Qt.Key_Up, Qt.Key_Up, at="pluginTab2")
            # A plan of one's own does the same.
            self.press(Qt.Key_Down)
            self.go(self.day("everyone"))
            day = self.focus()
            self.press(OK, at="planTitle")
            self.find("planTitle").setProperty("text", "Heat")
            self.qml("submitted()", self.win.findChild(QObject, "planEditor"))
            self.opened("planEditor", False)
            self.on(day)
            self.until(Qt.Key_Up, "pluginCard0")

        self.run_window(probe)

    def test_a_remote_finds_the_calendar_that_moved_behind_a_sheet(self):
        def probe():
            self.counted()
            times, plans = self.plugin.freeTimes, self.plugin.plans
            self.calendar()
            for schedule in ([], plans):
                self.until(Qt.Key_Up, "freeTimesHours")
                self.press(OK, at="week1part0")
                self.snapshot(schedule=schedule)
                self.press(Qt.Key_Back, at=f"freeDay{times.chosen}")

        self.run_window(probe)

    def test_a_remote_stays_with_free_times_that_change_on_another_device(self):
        def probe():
            times, sample = self.plugin.freeTimes, self.plugin.sample

            def nobody():
                with patch.object(sample, "PEOPLE", {}):
                    sample.hours("DELETE", None)
                    times.read()
                    QTest.qWait(100)

            self.press(Qt.Key_Down, at="freeTimesHours")
            self.counted()
            self.on(f"freeDay{times.chosen}")
            self.shows("freeTimes")  # All of the card, down to its last line.
            index = times.chosen
            self.press(Qt.Key_Right, at=f"freeDay{index + 1}")
            # Nobody is left who added any, so there is only the question.
            nobody()
            self.on("freeTimesHours")
            self.assertEqual(self.words("freeTimesHours"), "Add your free times")
            # While nothing is planned the calendar is above, and goes as well.
            self.counted()
            self.snapshot(schedule=[])
            self.on(f"freeDay{times.chosen}")
            nobody()
            self.on("freeTimesHours")
            # And without any of it the way to plan a stream is what is left.
            times.clear()
            self.on("planNew")

        self.run_window(probe)

    def test_a_keyboard_stays_with_free_times_that_change_on_another_device(self):
        def probe():
            times = self.plugin.freeTimes
            self.press(Qt.Key_Down, Qt.Key_Down, at=f"freeDay{times.chosen}")
            with patch.object(self.plugin.sample, "PEOPLE", {}):
                times.read()
                QTest.qWait(100)
            self.on("freeTimesHours")

        self.run_window(probe, "Desktop", (900, 440))

    def test_a_remote_goes_through_the_calendar_while_nothing_is_planned(self):
        def probe():
            self.counted()
            times = self.plugin.freeTimes
            self.snapshot(schedule=[])
            self.press(Qt.Key_Down, at=f"freeDay{times.chosen}")
            self.go(6)
            self.press(Qt.Key_Right, at="freeDay7")
            self.press(Qt.Key_Up, at="freeDay0")
            self.press(Qt.Key_Down, at="freeDay7")
            self.go(13)
            self.press(Qt.Key_Right, at="freeDay13")
            # Down from a day with no good time passes the button that cannot plan it.
            self.go(self.day("none", 7))
            self.press(Qt.Key_Down, at="planNew")
            self.press(Qt.Key_Up)
            self.on(f"freeDay{times.chosen}")
            self.go(self.day("some", 7))
            self.press(Qt.Key_Down, at="freeTimesPlan")
            self.press(Qt.Key_Down, at="planNew")
            self.press(Qt.Key_Up, at="freeTimesPlan")
            self.press(Qt.Key_Up, at=f"freeDay{times.chosen}")
            self.press(Qt.Key_Up, Qt.Key_Up, at="freeTimesHours")
            self.press(Qt.Key_Up, at="pluginTab2")

        self.run_window(probe)

    def test_a_member_who_may_only_join_finds_no_way_to_plan(self):
        def probe():
            self.plugin._access = dict(self.plugin._access, access="letIn", can=["watch", "join"])
            self.plugin.changed.emit()
            self.plugin.cardsChanged.emit()
            QTest.qWait(100)
            self.assertFalse(self.find("planNew") or self.find("freeTimesPlan"))
            index = self.day("everyone")
            self.press(Qt.Key_Down, at="freeTimesHours")
            self.press(Qt.Key_Down, at="pluginCard0")
            self.calendar()
            self.go(index)
            self.press(OK, at=f"freeDay{index}")
            self.assertFalse(self.plugin.planning.shown)
            self.until(Qt.Key_Up, "pluginCard1")
            self.press(Qt.Key_Down)
            self.on(f"freeDay{self.plugin.freeTimes.chosen}")

        self.run_window(probe)

    def test_the_calendar_in_a_low_window(self):
        def probe():
            self.counted()
            times = self.plugin.freeTimes
            self.press(Qt.Key_Down, at=f"freeDay{times.chosen}")
            self.go(self.day("everyone", 7))
            self.press(Qt.Key_Down, at="freeTimesPlan")
            self.press(Qt.Key_Down, at="planNew")
            self.press(Qt.Key_Down, at="pluginCard0")
            self.press(Qt.Key_Up, at="planNew")
            self.press(Qt.Key_Up, at="freeTimesPlan")
            self.press(Qt.Key_Up, Qt.Key_Up, Qt.Key_Up, at="freeTimesHours")

        self.run_window(probe, "Desktop", (900, 440))

    def test_a_mouse_chooses_a_day_and_the_button_plans_it(self):
        def probe():
            times, planning = self.plugin.freeTimes, self.plugin.planning
            index = self.day("some")
            self.click(f"freeDay{index}")
            self.assertEqual(times.chosen, index)
            self.assertFalse(planning.shown)
            self.assertIn("All but ", self.find("freeTimesWho").property("text"))
            self.click("freeTimesPlan")
            self.opened("planEditor")
            self.assertEqual(planning.start, times.line["start"])
            self.on("planTitle")
            self.assertFalse(self.qml("canSubmit", self.win.findChild(QObject, "planEditor")))

        self.run_window(probe, "Desktop", (1180, 860))

    # A plan.

    def test_a_remote_plans_a_stream_and_changes_it(self):
        def probe():
            times, planning = self.plugin.freeTimes, self.plugin.planning
            self.calendar()
            index = self.day("everyone")
            self.go(index)
            self.press(OK, at="planTitle")
            self.assertEqual(planning.start, times.line["start"])
            self.press(Qt.Key_Up, at="pageCloseButton")
            self.press(Qt.Key_Down, at="planTitle")
            self.find("planTitle").setProperty("text", "Friday game night")
            self.press(Qt.Key_Down, at="planMovie")
            self.press(Qt.Key_Right, at="planGame")
            self.press(OK, Qt.Key_Down, Qt.Key_Left, at="planDay")
            before = datetime.fromisoformat(planning.day)
            self.press(OK, at="dayPickerGrid")
            self.press(Qt.Key_Down, OK, at="planDay")
            self.assertEqual(datetime.fromisoformat(planning.day), before + timedelta(days=7))
            # Back leaves the picker with nothing changed, and the sheet open.
            self.press(OK, at="dayPickerGrid")
            self.press(Qt.Key_Right, Qt.Key_Back, at="planDay")
            self.assertEqual(datetime.fromisoformat(planning.day), before + timedelta(days=7))
            self.press(Qt.Key_Right, at="planTime")
            hour = int(planning.time[:2])
            self.press(OK, at="timePickerGrid")
            self.press(Qt.Key_Up, Qt.Key_Back, at="planTime")
            self.assertEqual(planning.time, f"{hour}:00")
            self.press(OK, at="timePickerGrid")
            self.press(Qt.Key_Up, OK, at="timePickerGrid")  # Six hours earlier.
            self.press(Qt.Key_Right, Qt.Key_Right, Qt.Key_Right, OK, at="planTime")
            self.assertEqual(planning.time, f"{hour - 6}:15")
            self.assertTrue(planning.shown)
            self.settle(lambda: not times.asking)
            self.press(Qt.Key_Down)
            if self.focus() == "planBetter":
                self.press(Qt.Key_Down)
            self.on("pageSubmit")
            self.press(OK)
            self.opened("planEditor", False)
            self.on(f"freeDay{index}")
            mine = next(i for i, plan in enumerate(self.plugin.plans) if plan["userId"] == self.client.myId)
            self.assertEqual(self.plugin.plans[mine]["title"], "Friday game night")
            self.assertEqual(self.plugin.plans[mine]["category"], "game")

            # OK on one's own plan changes it, and the remote comes back to it.
            self.until(Qt.Key_Up, f"pluginCard{mine}")
            self.press(OK, at="planTitle")
            self.assertEqual(planning.time, f"{hour - 6}:15")
            self.press(Qt.Key_Down, at="planMovie")
            self.press(OK)
            self.assertEqual(self.qml("category", self.win.findChild(QObject, "planEditor")), "movie")
            self.settle(lambda: not times.asking)
            self.qml("submitted()", self.win.findChild(QObject, "planEditor"))
            self.opened("planEditor", False)
            self.on(f"pluginCard{mine}")
            self.assertEqual(self.plugin.plans[mine]["category"], "movie")

        self.run_window(probe)

    def test_a_better_time_is_one_press_away(self):
        def probe():
            times, planning = self.plugin.freeTimes, self.plugin.planning
            self.until(Qt.Key_Down, "planNew")
            self.press(OK, at="planTitle")
            day = datetime.now().replace(hour=14, minute=0, second=0, microsecond=0) + timedelta(days=2)
            while day.weekday() > 4:
                day += timedelta(days=1)
            planning.take(day.timestamp() * 1000)
            self.settle(lambda: self.find("planBetter"))
            self.assertIn(
                "Mara Chen and Sofia Vale aren’t free then", self.find("planAsked").property("text")
            )
            better = times.better["start"]
            QTest.qWait(100)
            self.press(*[Qt.Key_Down] * 3, at="planBetter")
            self.press(OK, at="planTime")
            self.assertEqual(planning.start, better)
            self.settle(lambda: not times.asking and not self.find("planBetter"))
            # Without a title there is nothing to save.
            self.press(Qt.Key_Down, at="planTime")

        self.run_window(probe)

    def test_a_keyboard_types_a_time(self):
        def probe():
            planning = self.plugin.planning
            self.click("planNew")
            self.on("planTitle")
            self.type("Chess")
            self.click("planTime")
            self.on("timePickerGrid")
            self.type("1937")
            self.assertEqual(self.find("timePickerValue").property("text"), "19:37")
            self.press(Qt.Key_Return, at="planTime")
            self.assertEqual(planning.time, "19:37")
            self.press(Qt.Key_Space, at="timePickerGrid")
            self.type("930")
            self.press(Qt.Key_Escape, at="planTime")
            self.assertEqual(planning.time, "19:37")
            self.press(Qt.Key_Space, at="timePickerGrid")
            self.type("930")
            self.press(Qt.Key_Return, at="planTime")
            self.assertEqual(planning.time, "09:30")
            self.press(Qt.Key_Space, at="timePickerGrid")
            self.type("1907")
            self.press(Qt.Key_Space, at="planTime")
            self.assertEqual(planning.time, "19:07")
            # The mouse chooses an hour, then the minutes.
            self.click("planTime")
            self.on("timePickerGrid")
            self.click("timeChoice21")
            self.click("timeChoice33")
            self.assertEqual(planning.time, "21:45")
            self.settle(lambda: not self.find("timePickerGrid"))
            # A press beside the picker keeps what was set.
            self.click("planTime")
            self.on("timePickerGrid")
            self.click("timeChoice20")
            QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
            self.settle(lambda: planning.time == "20:45")
            self.settle(lambda: not self.find("timePickerGrid"))
            self.assertTrue(planning.shown)
            self.press(Qt.Key_Escape)
            self.opened("planEditor", False)

        self.run_window(probe, "Desktop", (1180, 860))

    def test_a_looked_up_title_is_let_go(self):
        def probe():
            media = {"ref": "tmdb:movie:949", "title": "Heat", "year": "1995"}
            start = (time.time() + 86400) * 1000
            plan = {"id": "p", "title": "Movie night: Heat", "category": "movie", "startsAt": start}
            self.snapshot(schedule=[plan | {"userId": self.client.myId, "joined": [], "media": media}])
            self.click("planChange0")
            self.on("planTitle")
            self.assertEqual(self.find("planLinked").property("text"), "Heat · 1995")
            self.click("planGame")
            self.assertFalse(self.find("planLinked"))
            self.click("planMovie")
            self.click("planUnlink")
            self.on("planTitle")
            self.assertFalse(self.find("planLinked"))
            self.assertEqual(self.find("planTitle").property("text"), "Movie night: Heat")

        self.run_window(probe, "Desktop", (1180, 860))

    def test_long_names_stay_inside(self):
        def probe():
            times, planning = self.plugin.freeTimes, self.plugin.planning
            long = {"mara": "Alexandra Nguyen-Featherstonehaugh", "sofia": "Christopher Okafor-Montgomery"}
            with patch.object(self.plugin.sample, "PEOPLE", self.plugin.sample.PEOPLE | long):
                self.plugin.sample.OUT = ((), ("mara", "sofia"), (), ("mara",), (), (), ())
                times.read()
                QTest.qWait(100)
                self.click(f"freeDay{self.day('some')}")
                self.shows("freeTimesWho")
                self.click("planNew")
                self.on("planTitle")
                day = datetime.now().replace(hour=14, minute=0, second=0, microsecond=0) + timedelta(days=2)
                while day.weekday() != 2:
                    day += timedelta(days=1)
                with patch.object(times, "_send", lambda _, done: done(better, "")):
                    better = self.plugin.sample.times({"at": day.timestamp() * 1000})
                    better["asked"]["better"] = better["asked"] | {"out": list(long)}
                    planning.take(day.timestamp() * 1000)
                    self.settle(lambda: self.find("planBetter"))
                QTest.qWait(50)
                button = self.find("planBetter")
                label = next(
                    item
                    for item in button.findChildren(QObject)
                    if item.property("truncated") is not None
                    and item.property("text") == button.property("text")
                )
                self.assertTrue(label.property("truncated"))
                box = label.mapRectToItem(button, label.boundingRect())
                self.assertTrue(button.boundingRect().contains(box))

        self.run_window(probe, "Desktop", (420, 720))

    # The free times.

    def states(self):
        """The week as it is on screen: a letter for each part, Monday's morning first."""
        letters = {(True, False): "x", (False, False): ".", (False, True): "~"}
        return " ".join(
            "".join(letters[self.said(f"week{day}part{part}")[1:]] for part in range(3))
            for day in (1, 2, 3, 4, 5, 6, 0)
        )

    def ringed(self, name):
        """Whether a control shows that the keys are on it."""
        self.on(name)
        return self.find(name).property("visualFocus")

    def beside(self):
        """From the week to the first of what is beside it."""
        self.press(*[Qt.Key_Right] * 3)
        self.assertNotIn("week", self.focus())
        self.until(Qt.Key_Up, "hoursExact")

    def said(self, name):
        """What a screen reader says of a control, and whether it is checked or partly."""
        face = QAccessible.queryAccessibleInterface(self.find(name))
        state = face.state()
        return face.text(QAccessible.Name), bool(state.checked), bool(state.checkStateMixed)

    def test_a_remote_walks_the_week_and_saves_it(self):
        def probe():
            hours, times = self.plugin.workHours, self.plugin.freeTimes
            self.press(Qt.Key_Down, OK, at="week1part0")
            self.assertEqual(self.states(), "... ... ... ... ... ... ...")
            self.assertEqual(self.words("pageNote"), "Pick at least one time you’re free.")
            for name in (
                "weekPart0",
                "week0part2",
                "hoursExact",
                "holidayAdd",
                "hoursZone",
                "pageSubmit",
                "pageCloseButton",
            ):
                self.shows(name)  # All of it is on screen, with nothing to scroll.
            self.press(Qt.Key_Right, Qt.Key_Right, at="week1part2")
            for _ in range(2):
                self.press(OK, Qt.Key_Down, Qt.Key_Down)
            self.press(OK, at="week5part2")
            self.assertEqual(self.states(), "..x ... ..x ... ..x ... ...")
            self.assertFalse(self.words("pageNote"))
            # The names of the parts are over them, and those of the days before them.
            self.press(*[Qt.Key_Up] * 5, at="weekPart2")
            self.press(Qt.Key_Up, at="pageSubmit")
            self.press(Qt.Key_Down, at="weekPart2")
            self.press(Qt.Key_Left, Qt.Key_Left, at="weekPart0")
            self.press(OK)
            self.assertEqual(self.states(), "x.x x.. x.x x.. x.x x.. x..")
            self.press(OK, Qt.Key_Down, at="week1part0")
            self.assertEqual(self.states(), "..x ... ..x ... ..x ... ...")
            self.press(Qt.Key_Left, at="weekDay1")
            self.press(*[Qt.Key_Down] * 5, at="weekDay6")
            self.press(OK)
            self.assertEqual(self.states(), "..x ... ..x ... ..x xxx ...")
            self.press(Qt.Key_Right, OK, at="week6part0")
            self.assertEqual(self.states(), "..x ... ..x ... ..x .xx ...")
            # Beside the week is what most have no use for, and beyond both ends of it the button that saves.
            self.press(Qt.Key_Right, Qt.Key_Right, Qt.Key_Right)
            self.assertIn(self.focus(), ("hoursExact", "holidayAdd", "hoursZone"))
            self.press(Qt.Key_Left)
            self.assertRegex(self.focus(), r"week\dpart2")
            self.until(Qt.Key_Down, "week0part2")
            self.press(Qt.Key_Down, at="pageSubmit")
            self.press(Qt.Key_Left, Qt.Key_Up, at="pageSubmit")
            self.press(Qt.Key_Right, Qt.Key_Right, at="pageCloseButton")
            self.press(Qt.Key_Down, at="week0part2")
            self.press(Qt.Key_Down, at="pageSubmit")
            self.press(OK)
            self.opened("hoursEditor", False)
            self.assertFalse(hours.shown)
            # They are counted, and it says so beside the calendar.
            self.on(f"freeDay{times.chosen}")
            self.assertTrue(times.mine)
            self.assertEqual(self.words("freeTimesAsks"), "Saved. You’re counted now.")
            self.shows("freeTimesAsks")
            self.until(Qt.Key_Up, "freeTimesHours")
            self.assertEqual(self.words("freeTimesHours"), "Your free times")

            # The next time the week is as they left it, and there is nothing to save.
            self.press(OK, at="week1part0")
            self.assertEqual(self.states(), "..x ... ..x ... ..x .xx ...")
            self.assertFalse(hours.canSave)
            self.press(Qt.Key_Back)
            self.opened("hoursEditor", False)
            self.on("freeTimesHours")
            self.assertFalse(self.find("freeTimesAsks"))

        self.run_window(probe)

    def test_a_remote_reaches_the_way_out_before_anything_is_chosen(self):
        def probe():
            self.press(Qt.Key_Down, OK, at="week1part0")
            # There is nothing to save, so the last row is the end.
            self.press(*[Qt.Key_Down] * 7, at="week0part0")
            self.press(*[Qt.Key_Up] * 8, at="pageCloseButton")
            self.press(Qt.Key_Left, at="pageCloseButton")
            self.press(Qt.Key_Down, at="weekPart0")
            self.press(OK, Qt.Key_Up, at="pageSubmit")
            self.press(Qt.Key_Right, at="pageCloseButton")
            # Taken back, there is only the way out again.
            self.press(Qt.Key_Down, OK, Qt.Key_Up, at="pageCloseButton")
            self.press(OK)
            self.opened("hoursEditor", False)
            self.on("freeTimesHours")

        self.run_window(probe)

    def test_a_remote_sets_exact_times(self):
        def probe():
            hours = self.plugin.workHours
            self.press(Qt.Key_Down, OK, at="week1part0")
            self.beside()
            self.assertEqual(self.words("hoursExact"), "Set exact times")
            self.press(OK, at="hoursExact")
            self.assertEqual(self.words("hoursExact"), "Back to the week")
            self.assertFalse(self.find("week1part0"))
            self.assertEqual(self.words("pageNote"), "Choose at least one day for each of your times.")
            self.assertFalse(self.find("times0remove"))  # Not the only one there is.
            self.press(Qt.Key_Left)
            self.press(*[Qt.Key_Left] * 7, at="times0day1")
            self.assertEqual(self.said("times0day1"), ("Monday", False, False))
            self.press(OK, *[Qt.Key_Right] * 5, OK, at="times0day6")
            self.assertEqual(hours.times[0]["days"], [1, 6])
            self.assertEqual(self.said("times0day6"), ("Saturday", True, False))
            self.press(*[Qt.Key_Left] * 6, Qt.Key_Down, at="times0from")
            self.press(Qt.Key_Right, at="times0to")
            self.assertEqual(self.words("times0next"), "")
            self.press(OK, at="timePickerGrid")
            self.press(*[Qt.Key_Up] * 3, *[Qt.Key_Left] * 4, OK, OK, at="times0to")
            self.assertEqual((hours.times[0]["to"], hours.times[0]["nextDay"]), ("01:00", True))
            self.assertEqual(self.words("times0next"), "next day")
            self.press(Qt.Key_Down, at="timesAdd")
            self.press(OK, at="times1day1")
            self.shows("times1to")
            self.assertFalse(hours.canSave)
            self.press(OK)
            self.assertTrue(hours.canSave)
            # A row that goes leaves the remote on the one before it.
            self.press(*[Qt.Key_Right] * 6, at="times1day0")
            self.press(Qt.Key_Down, at="times1to")
            self.press(Qt.Key_Right, at="times1remove")
            self.press(OK)
            self.assertEqual(len(hours.times), 1)
            self.assertRegex(self.focus(), "times0")
            self.shows(self.focus())
            self.until(Qt.Key_Down, "pageSubmit")
            self.press(Qt.Key_Down)
            self.assertRegex(self.focus(), "timesAdd|times0")
            # The week has as much of it filled.
            self.beside()
            self.press(OK, at="hoursExact")
            self.assertEqual(self.states(), "..~ ... ... ... ... ..~ ...")
            self.assertEqual(self.words("week1part2"), "until 01:00")
            self.assertEqual(self.said("week1part2"), ("Monday evening, until 01:00", False, True))

        self.run_window(probe)

    def test_a_remote_adds_holidays_and_takes_them_away(self):
        def probe():
            hours = self.plugin.workHours
            self.counted()
            self.calendar()
            self.until(Qt.Key_Up, "freeTimesHours")
            self.press(OK, at="week1part0")
            self.beside()
            self.press(Qt.Key_Down, at="holidayAdd")
            self.press(OK, at="holiday0dates")
            self.shows("holiday0free")
            self.assertTrue(hours.off[0]["away"])
            self.assertFalse(self.find("holiday0zone"))
            self.press(Qt.Key_Down, at="holiday0away")
            self.assertTrue(self.said("holiday0away")[1])
            self.press(Qt.Key_Right, OK, at="holiday0free")
            self.assertFalse(hours.off[0]["away"])
            self.press(Qt.Key_Down, at="holiday0zone")
            self.press(OK, at="zone0")  # The zone of the free times.
            self.press(Qt.Key_Down, Qt.Key_Down, OK, at="holiday0zone")
            zone = hours.off[0]["zone"]
            self.assertTrue(zone)
            # Away has no time zone, and Free has the one it had.
            self.press(Qt.Key_Up, at="holiday0away")
            self.press(OK)
            self.assertFalse(self.find("holiday0zone"))
            self.press(Qt.Key_Right, OK, Qt.Key_Down, at="holiday0zone")
            self.assertEqual(hours.off[0]["zone"], zone)
            self.press(Qt.Key_Up, Qt.Key_Up, at="holiday0dates")
            self.press(OK, at="dayPickerGrid")
            self.assertEqual(self.words("dayPickerStep"), "First day")
            self.press(Qt.Key_Right, OK, at="dayPickerGrid")
            self.assertEqual(self.words("dayPickerStep"), "Last day")
            self.press(Qt.Key_Down, OK, at="holiday0dates")
            first, last = (datetime.fromisoformat(hours.off[0][key]) for key in ("first", "last"))
            self.assertEqual(last - first, timedelta(days=7))
            # One that goes leaves the remote on the next, and the last one on the way to add one.
            self.until(Qt.Key_Down, "holidayAdd")
            self.press(OK, at="holiday1dates")
            self.press(Qt.Key_Right, at="holiday1remove")
            self.press(OK, at="holiday0remove")
            self.press(OK, at="holidayAdd")
            self.assertEqual(hours.off, [])
            # Down past the form is the button that saves.
            self.press(OK, at="holiday0dates")
            self.until(Qt.Key_Down, "pageSubmit")
            self.press(OK)
            self.opened("hoursEditor", False)
            self.on("freeTimesHours")
            self.assertFalse(self.find("freeTimesAsks"))  # They were counted before.

        self.run_window(probe)

    def test_a_remote_changes_the_time_zone(self):
        def probe():
            hours = self.plugin.workHours
            self.press(Qt.Key_Down, OK, at="week1part0")
            self.beside()
            self.press(Qt.Key_Down, Qt.Key_Down, at="hoursZone")
            # The last word stays with the time.
            self.assertRegex(self.words("hoursZoneNow"), "^In .+ time, \\d\\d:\\d\\d\u00a0now$")
            self.press(OK, at="zone0")
            self.press(Qt.Key_Down, Qt.Key_Down, OK, at="hoursZone")
            self.assertNotEqual(hours.zone, hours.here)
            self.shows("hoursElsewhere")
            self.assertRegex(
                self.words("hoursElsewhere"), "^These are .+ times, and this device is in .+\\.$"
            )
            self.until(Qt.Key_Up, "hoursHere")
            # The button goes with what it says, and the remote to where the zone is.
            self.press(OK, at="hoursZone")
            self.assertEqual(hours.zone, hours.here)
            self.assertFalse(self.find("hoursElsewhere"))

        self.run_window(probe)

    def test_a_remote_removes_the_free_times(self):
        def probe():
            times = self.plugin.freeTimes
            self.counted()
            self.calendar()
            self.until(Qt.Key_Up, "freeTimesHours")
            # They are removed after a question, which stands on Cancel.
            self.press(OK, at="week1part0")
            self.beside()
            self.until(Qt.Key_Down, "hoursRemove")
            self.press(OK)
            self.opened("hoursQuestion")
            self.press(OK)
            self.opened("hoursQuestion", False)
            self.on("hoursRemove")
            self.press(OK)
            self.opened("hoursQuestion")
            self.press(Qt.Key_Right, OK)
            self.opened("hoursEditor", False)
            self.on(f"freeDay{times.chosen}")
            self.assertFalse(times.mine)
            self.until(Qt.Key_Up, "freeTimesHours")
            self.assertEqual(self.words("freeTimesHours"), "Add your free times")
            self.press(OK, at="week1part0")
            self.assertEqual(self.states(), "... ... ... ... ... ... ...")

        self.run_window(probe)

    def test_what_an_older_app_saved_shows_as_a_week(self):
        def probe():
            night = {"days": [6], "from": "22:00", "to": "06:00"}
            self.counted([*NINE_TO_FIVE, night], zone="America/New_York")
            self.calendar()
            self.until(Qt.Key_Up, "freeTimesHours")
            self.press(OK, at="week1part0")
            self.assertEqual(self.states(), "~~x ~~x ~~x ~~x ~~x xx~ xxx")
            self.assertEqual(
                [self.words(f"week1part{part}") for part in range(3)], ["until 09:00", "from 17:00", "Free"]
            )
            self.assertEqual(self.said("week1part0"), ("Monday morning, until 09:00", False, True))
            self.assertEqual(self.said("week1part2"), ("Monday evening", True, False))
            self.assertEqual(self.said("weekDay1"), ("All of Monday", False, True))
            self.assertEqual(self.said("weekDay0"), ("All of Sunday", True, False))
            self.assertEqual(self.said("weekPart2"), ("Every evening, from 18:00", False, True))
            # A part of a part becomes all of it, and then none.
            self.press(OK)
            self.assertEqual(self.states(), "x~x ~~x ~~x ~~x ~~x xx~ xxx")
            self.press(OK)
            self.assertEqual(self.states(), ".~x ~~x ~~x ~~x ~~x xx~ xxx")

        self.run_window(probe)

    def test_a_mouse_chooses_the_free_times(self):
        def probe():
            hours, times = self.plugin.workHours, self.plugin.freeTimes
            self.assertEqual(self.words("freeTimesAsks"), "You’re not counted yet.")
            self.assertEqual(self.words("freeTimesHours"), "Add your free times")
            self.click("freeTimesHours")
            self.opened("hoursEditor")
            self.assertFalse(self.ringed("week1part0"))  # It would look as if it were chosen.
            self.assertEqual(self.words("sheetHint"), "Pick at least one time you’re free.")
            self.press(Qt.Key_Right)
            self.assertTrue(self.ringed("week1part1"))
            self.click("weekPart2")
            self.click("weekDay0")
            self.click("week2part2")
            self.assertEqual(self.states(), "..x ... ..x ..x ..x ..x xxx")
            self.click("sheetSubmitButton")
            self.opened("hoursEditor", False)
            self.assertFalse(hours.shown)
            self.assertTrue(times.mine)
            self.assertEqual(self.words("freeTimesAsks"), "Saved. You’re counted now.")
            self.assertEqual(self.words("freeTimesHours"), "Your free times")
            # That is said once.
            self.plugin.selectSection(1)
            self.plugin.selectSection(2)
            self.settle(lambda: self.find("freeDay0"))
            self.assertFalse(self.find("freeTimesAsks"))

        self.run_window(probe, "Desktop", (1180, 860))

    def test_a_keyboard_chooses_the_free_times(self):
        def probe():
            hours = self.plugin.workHours
            self.press(Qt.Key_Down, at="freeTimesHours")
            # The keys show where they are, the next time as well.
            for _ in range(2):
                self.press(Qt.Key_Return)
                self.opened("hoursEditor")
                self.assertTrue(self.ringed("week1part0"))
                self.press(Qt.Key_Escape)
                self.opened("hoursEditor", False)
                self.on("freeTimesHours")
            self.press(Qt.Key_Return)
            self.opened("hoursEditor")
            self.on("week1part0")
            self.press(Qt.Key_Space, Qt.Key_Down, Qt.Key_Return, at="week2part0")
            self.assertEqual(self.states(), "x.. x.. ... ... ... ... ...")
            # The week is one stop for Tab, which comes back to where the arrows were.
            self.press(Qt.Key_Tab, at="hoursExact")
            self.press(Qt.Key_Backtab, at="week2part0")
            self.press(*[Qt.Key_Tab] * 3, at="hoursZone")
            self.press(Qt.Key_Tab, Qt.Key_Tab, at="sheetSubmitButton")
            self.press(Qt.Key_Return)
            self.opened("hoursEditor", False)
            self.assertFalse(hours.shown)
            self.on("freeTimesHours")
            self.assertEqual(self.words("freeTimesHours"), "Your free times")

        self.run_window(probe, "Desktop", (1180, 860))

    def test_back_asks_before_edits_are_lost(self):
        def probe():
            hours = self.plugin.workHours
            self.press(Qt.Key_Down, OK, at="week1part0")
            self.press(Qt.Key_Down, Qt.Key_Right, OK, Qt.Key_Back)
            self.opened("hoursLeave")
            self.press(Qt.Key_Back)
            self.opened("hoursEditor")
            self.on("week2part1")  # Where they were.
            self.assertEqual(self.states(), "... .x. ... ... ... ... ...")
            self.press(Qt.Key_Back)
            self.opened("hoursLeave")
            self.press(Qt.Key_Right, OK)
            self.opened("hoursLeave", False)
            self.opened("hoursEditor", False)
            self.on("freeTimesHours")
            self.assertFalse(hours.shown)
            # Nothing is asked where nothing was changed.
            self.press(OK, at="week1part0")
            self.press(OK, OK, Qt.Key_Back)
            self.opened("hoursEditor", False)
            self.assertFalse(hours.shown)

        self.run_window(probe)

    # Different times on every day of the week, which are more rows than fit.
    EVERY_DAY = tuple({"days": [day], "from": "02:00", "to": f"{13 + day}:30"} for day in range(7))

    def test_back_from_the_question_shows_where_they_were_in_a_long_form(self):
        def probe():
            hours = self.plugin.workHours
            self.counted(self.EVERY_DAY)
            self.calendar()
            self.until(Qt.Key_Up, "freeTimesHours")
            self.press(OK, at="week1part0")
            hours.setExact(True)
            QTest.qWait(100)
            self.beside()
            self.press(Qt.Key_Left, *[Qt.Key_Down] * 11)
            name = self.focus()
            self.assertRegex(name, "times5(from|to)")
            hours.setTime(5, "to", "23:00")
            self.press(Qt.Key_Back)
            self.opened("hoursLeave")
            self.press(Qt.Key_Back)
            self.opened("hoursEditor")
            self.on(name)
            # What the server said about a save takes room from the week too.
            self.beside()
            self.press(OK, *[Qt.Key_Left] * 3)
            self.until(Qt.Key_Down, "week0part0")
            self.press(OK)
            with patch.object(hours, "_send", lambda *_: _[-1](None, "No.")):
                hours.save()
            hours.changed.emit()
            self.press(Qt.Key_Back)
            self.opened("hoursLeave")
            self.press(Qt.Key_Back)
            self.opened("hoursEditor")
            self.assertEqual(self.words("pageReason"), "No.")
            self.on("week0part0")

        self.run_window(probe)

    def test_exact_times_begin_with_the_first_of_them(self):
        def probe():
            self.counted(self.EVERY_DAY)
            sheet = self.win.findChild(QObject, "hoursEditor")
            for key, ring in ((None, False), (Qt.Key_Return, True)):
                with self.subTest(ring=ring):
                    self.click("freeTimesHours")
                    self.on("week1part0")
                    if key:
                        self.press(Qt.Key_Tab, at="hoursExact")
                        self.press(key)
                    else:
                        self.click("hoursExact")
                    self.assertEqual(self.ringed("times0day1"), ring)
                    QTest.qWait(100)
                    self.assertEqual(self.qml("flick.contentY", sheet), 0)
                    self.shows("times0to")
                    self.assertFalse(self.qml("flick.contentHeight <= flick.height", sheet))
                    self.press(Qt.Key_Escape)
                    self.opened("hoursEditor", False)

        self.run_window(probe, "Desktop", (1000, 700))

    def test_the_sheets_go_with_the_server(self):
        def probe():
            def closed():
                popups = ("hoursEditor", "hoursLeave", "hoursQuestion", "planEditor")
                popups += ("zonePicker", "timePicker", "dayPicker")
                return not any(
                    item.property("visible")
                    for name in popups
                    for item in self.win.findChildren(QObject, name)
                )

            hours, planning = self.plugin.workHours, self.plugin.planning
            sheet = self.win.findChild(QObject, "hoursEditor")
            for opener, change in (
                ("hoursZone", lambda: None),
                ("times0to", lambda: self.click("timeChoice20")),
                ("holiday0dates", lambda: None),
            ):
                with self.subTest(opener):
                    self.click("freeTimesHours")
                    self.on("week1part0")
                    hours.setExact(opener == "times0to")
                    hours.addHoliday()
                    QTest.qWait(50)
                    self.click(opener)
                    change()
                    hours.clear()  # As when the server is switched, or access is lost.
                    self.assertTrue(closed())
            self.click("freeTimesHours")
            self.on("week1part0")
            hours.addHoliday()
            self.press(Qt.Key_Escape)
            self.opened("hoursLeave")
            self.qml("dismiss()", sheet)
            self.assertTrue(closed())
            self.assertFalse(hours.shown)
            self.click("planNew")
            self.on("planTitle")
            self.click("planTime")
            self.click("timeChoice20")
            planning.clear()
            self.assertTrue(closed())

        self.run_window(probe, "Desktop", (1180, 860))

    def test_a_time_zone_is_searched_for(self):
        def probe():
            hours = self.plugin.workHours
            self.click("freeTimesHours")
            self.on("week1part0")
            self.click("hoursZone")
            self.on("zoneSearch")
            zones = self.find("zoneList")
            self.assertGreater(zones.property("count"), 300)
            self.type("toky")
            self.assertEqual(zones.property("count"), 1)
            self.press(Qt.Key_Return, at="hoursZone")
            self.assertEqual(hours.zone, "Asia/Tokyo")
            self.click("hoursZone")
            self.type("nowhere at all")
            self.assertEqual(zones.property("count"), 0)
            self.press(Qt.Key_Return, Qt.Key_Escape, at="hoursZone")
            self.assertEqual(hours.zone, "Asia/Tokyo")
            self.click("hoursHere")
            self.assertEqual(hours.zone, hours.here)

        self.run_window(probe, "Desktop", (1180, 860))

    def test_a_small_window_scrolls_the_form(self):
        def probe():
            hours = self.plugin.workHours
            self.click("freeTimesHours")
            self.on("week1part0")
            hours.setExact(True)
            for index in range(3):
                hours.addTimes()
                hours.addHoliday()
                hours.setAway(index, False)
            QTest.qWait(100)
            self.shows("sheetHint")
            self.assertEqual(self.words("sheetHint"), "Choose at least one day for each of your times.")
            seen = set()
            for _ in range(80):
                self.press(Qt.Key_Tab)
                name = self.focus()
                if name in seen:
                    break
                if not name.startswith("hoursEditor"):
                    self.shows(name)
                seen.add(name)
            self.assertLessEqual(
                {"times3to", "holiday2zone", "holidayAdd", "hoursZone", "sheetDismissButton"}, seen
            )

        self.run_window(probe, "Desktop", (700, 480))

    def test_a_small_window_scrolls_the_week(self):
        def probe():
            self.click("freeTimesHours")
            self.on("week1part0")
            for day in (2, 3, 4, 5, 6, 0):
                self.press(Qt.Key_Down, at=f"week{day}part0")
            for _ in range(7):
                self.press(Qt.Key_Up)
            self.on("weekPart0")
            self.press(Qt.Key_Right, Qt.Key_Right, at="weekPart2")

        self.run_window(probe, "Desktop", (700, 480))


if __name__ == "__main__":
    unittest.main()
