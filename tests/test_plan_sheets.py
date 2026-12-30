"""The calendar of Up next, and the sheets for a plan and for work hours: by remote, keyboard and mouse."""

import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QLocale, QObject, QPoint, QPointF, Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config

OK = Qt.Key_Select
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
        try:
            self.settle(lambda: self.focus() == name, 1.5)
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

    def day(self, state, later=0):
        return next(
            i for i, day in enumerate(self.plugin.freeTimes.days) if i >= later and day["state"] == state
        )

    # The card.

    def test_a_remote_goes_through_the_calendar(self):
        def probe():
            times = self.plugin.freeTimes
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
            self.press(Qt.Key_Down, at="pluginCard0")
            self.press(Qt.Key_Down, at="pluginCard1")
            self.press(Qt.Key_Up, at="pluginCard0")
            self.press(Qt.Key_Up, at="planNew")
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
            self.press(Qt.Key_Down)
            self.go(index)
            self.press(OK, at=f"freeDay{index}")
            self.assertFalse(self.plugin.planning.shown)
            self.until(Qt.Key_Down, "pluginCard0")
            self.press(Qt.Key_Up)
            self.on(f"freeDay{self.plugin.freeTimes.chosen}")

        self.run_window(probe)

    def test_the_calendar_in_a_low_window(self):
        def probe():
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
            self.press(Qt.Key_Down)
            index = self.day("everyone")
            self.go(index)
            self.press(OK, at="planMovie")  # Below the title, which would open the keyboard.
            self.assertEqual(planning.start, times.line["start"])
            self.press(Qt.Key_Up, at="planTitle")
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
            self.press(Qt.Key_Right, OK)
            self.opened("planEditor", False)
            self.on(f"freeDay{index}")
            mine = next(i for i, plan in enumerate(self.plugin.plans) if plan["userId"] == self.client.myId)
            self.assertEqual(self.plugin.plans[mine]["title"], "Friday game night")
            self.assertEqual(self.plugin.plans[mine]["category"], "game")

            # OK on one's own plan changes it, and the remote comes back to it.
            self.until(Qt.Key_Down, f"pluginCard{mine}")
            self.press(OK, at="planMovie")
            self.assertEqual(planning.time, f"{hour - 6}:15")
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
            self.press(OK, at="planMovie")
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
            sheet = self.win.findChild(QObject, "planEditor")
            height = sheet.property("height")
            self.press(Qt.Key_Down, Qt.Key_Down, at="planBetter")
            self.press(OK, at="planTime")
            self.assertEqual(planning.start, better)
            self.settle(lambda: not times.asking and not self.find("planBetter"))
            self.assertAlmostEqual(sheet.property("height"), height, delta=1)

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

    # The hours.

    def test_a_remote_enters_hours(self):
        def probe():
            hours, times = self.plugin.workHours, self.plugin.freeTimes
            self.press(Qt.Key_Down)
            self.until(Qt.Key_Up, "freeTimesHours")
            self.assertEqual(self.find("freeTimesHours").property("text"), "Add your hours")
            self.press(OK, at="hoursZone")
            # Another zone, and back to this computer's.
            self.press(OK, at="zone0")
            self.press(Qt.Key_Down, Qt.Key_Down, OK, at="hoursZone")
            self.assertNotEqual(hours.zone, hours.here)
            self.press(Qt.Key_Down, at="hoursHere")
            self.press(OK, at="hoursZone")
            self.assertEqual(hours.zone, hours.here)
            # The days of a shift are one row, and its times the next.
            self.press(Qt.Key_Down)
            first = self.focus()
            self.assertTrue(first.startswith("shift0day"), first)
            self.press(*[Qt.Key_Left] * 7, at="shift0day1")
            self.press(OK)
            self.assertEqual(hours.shifts[0]["days"], [2, 3, 4, 5])
            self.press(*[Qt.Key_Right] * 7, at="shift0remove")
            self.press(*[Qt.Key_Left] * 7, Qt.Key_Down, at="shift0from")
            self.press(Qt.Key_Right, at="shift0to")
            self.press(OK, at="timePickerGrid")
            self.press(Qt.Key_Up, Qt.Key_Up, OK, OK, at="shift0to")
            self.assertEqual((hours.shifts[0]["to"], hours.shifts[0]["nextDay"]), ("05:00", True))
            self.press(Qt.Key_Down, at="hoursAdd")
            self.press(OK, at="shift1day1")
            self.shows("shift1to")
            self.assertFalse(hours.canSave)
            self.press(OK)
            self.assertTrue(hours.canSave)
            # A row that goes leaves the remote on the one before it, or on the way to add one.
            self.press(*[Qt.Key_Right] * 7, at="shift1remove")
            self.press(OK, at="shift0remove")
            self.until(Qt.Key_Down, "holidayAdd")
            self.press(OK, at="holiday0dates")
            self.shows("holiday0zone")
            self.press(Qt.Key_Down, at="holiday0free")
            self.press(Qt.Key_Right, OK, at="holiday0away")
            self.assertTrue(hours.off[0]["away"])
            self.press(Qt.Key_Right, at="holiday0zone")
            self.press(OK, at="zone0")  # The zone of the hours.
            self.press(Qt.Key_Down, Qt.Key_Down, OK, at="holiday0zone")
            self.assertTrue(hours.off[0]["zone"])
            self.press(Qt.Key_Up)
            self.press(*[Qt.Key_Left] * 3, at="holiday0dates")
            self.press(OK, at="dayPickerGrid")
            self.assertEqual(self.find("dayPickerStep").property("text"), "First day")
            self.press(Qt.Key_Right, OK, at="dayPickerGrid")
            self.assertEqual(self.find("dayPickerStep").property("text"), "Last day")
            self.press(Qt.Key_Down, OK, at="holiday0dates")
            first, last = (datetime.fromisoformat(hours.off[0][key]) for key in ("first", "last"))
            self.assertEqual(last - first, timedelta(days=7))
            self.press(Qt.Key_Right, at="holiday0remove")
            self.press(OK, at="holidayAdd")
            # Down past the form are the buttons of the sheet.
            self.press(Qt.Key_Down, Qt.Key_Right, OK)
            self.opened("hoursEditor", False)
            self.on("freeTimesHours")
            self.assertEqual(self.find("freeTimesHours").property("text"), "Your hours")
            self.assertTrue(times.mine)

            self.press(OK, at="hoursZone")
            self.assertFalse(hours.canSave)
            self.press(Qt.Key_Back)
            self.opened("hoursEditor", False)
            self.on("freeTimesHours")

        self.run_window(probe)

    def test_a_time_zone_is_searched_for(self):
        def probe():
            hours = self.plugin.workHours
            self.click("freeTimesHours")
            self.on("hoursZone")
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
            self.on("hoursZone")
            for _ in range(3):
                hours.addShift()
                hours.addHoliday()
            QTest.qWait(100)
            seen = set()
            for _ in range(80):
                self.press(Qt.Key_Tab)
                name = self.focus()
                if name in seen:
                    break
                if not name.startswith("hoursEditor"):
                    self.shows(name)
                seen.add(name)
            self.assertLessEqual({"shift3to", "holiday2zone", "holidayAdd"}, seen)

        self.run_window(probe, "Desktop", (700, 480))


if __name__ == "__main__":
    unittest.main()
