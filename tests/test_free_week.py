"""The week somebody is usually free in, over every case that the server and the other clients are tested with."""

import unittest
from unittest.mock import patch

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication

from matty import work_hours
from matty.free_week import (
    DAYS,
    NEVER,
    PARTS,
    cell_of,
    ever_free,
    minute_of,
    press,
    shifts_of,
    time_of,
    times_of,
    week_of,
    week_of_times,
)
from matty.plugin import PLANS, Plugin
from matty.work_hours import cell_words, part_times

if __package__:
    from .test_plugin import Site, fixture
else:
    from test_plugin import Site, fixture

CASES = fixture("free-weeks")
EVENINGS = [{"days": [0, 1, 2, 3, 4, 5, 6], "from": "02:00", "to": "18:00"}]


def said(cell):
    """A part of a day in the words of the fixture."""
    return cell["state"] if cell["state"] != "some" else cell_words(cell).lower()


class Rules(unittest.TestCase):
    def setUp(self):
        before = QLocale()
        self.addCleanup(QLocale.setDefault, before)
        QLocale.setDefault(QLocale("en_GB"))

    def test_the_parts_of_a_day(self):
        self.assertEqual(list(PARTS), list(CASES["parts"]))
        for part, times in CASES["parts"].items():
            start, end = PARTS[part]
            self.assertEqual({"from": time_of(start), "to": time_of(end)}, times)
        self.assertEqual([part_times(part) for part in PARTS], ["6:00–12:00", "12:00–18:00", "from 18:00"])

    def test_what_is_saved_shows_as_a_week_and_as_times(self):
        for case in CASES["weeks"]:
            with self.subTest(case["what"]):
                week = week_of(case["shifts"])
                shown = {str(day): [said(cell_of(week, day, part)) for part in PARTS] for day in DAYS}
                self.assertEqual(shown, case["week"])
                self.assertEqual(times_of(week), case["times"])

    def test_a_week_is_saved_as_when_they_are_not_free(self):
        for case in CASES["weeks"]:
            with self.subTest(case["what"]):
                self.assertEqual(shifts_of(week_of(case["shifts"])), case["saved"])
                # And that is the same week.
                self.assertEqual(week_of(case["saved"]), week_of(case["shifts"]))

    def test_a_press(self):
        for case in CASES["presses"]:
            with self.subTest(case["what"]):
                week = week_of(case["shifts"])
                for cells in case["presses"]:
                    week = press(week, cells)
                self.assertEqual(shifts_of(week), case["saved"])

    def test_exact_times_and_back(self):
        for case in CASES["weeks"]:
            with self.subTest(case["what"]):
                again = times_of(week_of_times(case["times"]))
                self.assertEqual(again, case["times"])
                # They have an end, so what they are not free for is kept too.
                shown, week = week_of(case["shifts"]), week_of_times(case["times"])
                for day in DAYS:
                    for part in PARTS:
                        self.assertEqual(cell_of(week, day, part), cell_of(shown, day, part))

    def test_whoever_has_said_nothing_is_free_at_no_time(self):
        self.assertEqual(NEVER, CASES["weeks"][0]["shifts"])
        self.assertFalse(ever_free(week_of(NEVER)))
        self.assertTrue(ever_free(week_of([])))
        # The hours that nobody was asked about are no answer.
        night = [{"days": [1], "from": "02:00", "to": "05:00"}]
        self.assertFalse(ever_free(week_of_times(night)))

    def test_how_much_of_a_part_is_free(self):
        week = week_of_times(
            [
                {"days": [1], "from": "06:00", "to": "09:00"},
                {"days": [1], "from": "13:00", "to": "14:30"},
                {"days": [6], "from": "22:00", "to": "02:00"},
            ]
        )
        self.assertEqual(cell_of(week, 1, "morning")["spans"], [[0, 0.5]])
        self.assertEqual(cell_of(week, 1, "afternoon")["spans"], [[1 / 6, 2.5 / 6]])
        self.assertEqual(cell_of(week, 1, "evening")["spans"], [])
        # Saturday's evening goes on where the week begins again.
        self.assertEqual(
            cell_of(week, 6, "evening"),
            {"state": "some", "spans": [[0.5, 1]], "until": "", "since": "22:00"},
        )

    def test_minutes(self):
        self.assertEqual((minute_of("02:05"), time_of(125), time_of(24 * 60 + 5)), (125, "02:05", "00:05"))

    def test_the_words_follow_the_readers_clock(self):
        QLocale.setDefault(QLocale("en_US"))
        words = [part_times(part).replace("\u202f", " ") for part in PARTS]
        self.assertEqual(words, ["6:00 AM–12:00 PM", "12:00 PM–6:00 PM", "from 6:00 PM"])
        cell = cell_of(week_of([{"days": [1], "from": "09:00", "to": "12:00"}]), 1, "morning")
        self.assertEqual(cell_words(cell).replace("\u202f", " "), "until 9:00 AM")


class Sheet(unittest.TestCase):
    """The same cases through what the sheet shows, does and sends."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        before = QLocale()
        self.addCleanup(QLocale.setDefault, before)
        QLocale.setDefault(QLocale("en_GB"))
        self.enterContext(patch.object(work_hours, "device_zone", lambda: "Europe/London"))
        self.api = Site()
        self.p = Plugin(self.api)
        self.addCleanup(self.p.reset)
        self.hours = self.p.workHours
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), access="linked"))
        self.api.resolve("/streams", fixture("snapshot"), etag='"s"')
        self.p.panelVisible(True)
        self.p.selectSection(PLANS)
        path = next(call[1] for call in self.api.calls if call[1].startswith("/free-times"))
        self.api.resolve(path, fixture("free-times"))

    def show(self, shifts):
        self.hours.show()
        self.api.resolve("/me/hours", {"set": True, "zone": "Europe/London", "shifts": shifts, "off": []})

    def sent(self):
        self.hours.save()
        method, _, sent, *_ = self.api.resolve("/me/hours", {})
        self.assertEqual(method, "PUT")
        return sent["shifts"]

    def test_every_week(self):
        for case in CASES["weeks"]:
            with self.subTest(case["what"]):
                self.show(case["shifts"])
                shown = {}
                for day, cells in zip(self.hours.week, self.hours.cells, strict=True):
                    shown[str(day["day"])] = [
                        cell["words"].lower() if cell["state"] == "some" else cell["state"]
                        for cell in cells
                    ]
                    for cell, part in zip(cells, PARTS, strict=True):
                        words = {"all": "Free", "none": ""}.get(cell["state"], cell["words"])
                        self.assertEqual(cell["words"], words)
                        self.assertTrue(cell["spoken"].startswith(f"{day['name']} {part}"))
                self.assertEqual(shown, case["week"])
                self.assertFalse(self.hours.edited)
                self.hours.setExact(True)
                rows = [{key: row[key] for key in ("days", "from", "to")} for row in self.hours.times]
                self.assertEqual(rows, case["times"] or [{"days": [], "from": "18:00", "to": "23:00"}])
                self.assertFalse(self.hours.edited)  # Looking at them changes nothing.
                self.hours.hide()

    def test_every_press(self):
        for case in CASES["presses"]:
            with self.subTest(case["what"]):
                self.show(case["shifts"])
                for cells in case["presses"]:
                    days, parts = {day for day, _ in cells}, {part for _, part in cells}
                    self.assertEqual(len(cells), len(days) * len(parts))
                    self.hours.pressPart(
                        -1 if len(days) == 7 else days.pop(),
                        -1 if len(parts) == 3 else list(PARTS).index(parts.pop()),
                    )
                week = week_of(self.hours._form["shifts"])
                if self.hours.canSave:
                    self.assertEqual(self.sent(), case["saved"])
                else:  # It ends at no time, or where it began.
                    self.assertEqual(shifts_of(week), case["saved"])
                    self.assertTrue(not ever_free(week) or not self.hours.edited)
                self.hours.hide()

    def test_what_a_screen_reader_says_of_a_part(self):
        self.show(
            [{"days": [1], "from": "09:00", "to": "17:00"}, {"days": [2], "from": "13:00", "to": "14:00"}]
        )
        monday, tuesday = self.hours.cells[:2]
        self.assertEqual(
            [cell["spoken"] for cell in monday],
            ["Monday morning, until 09:00", "Monday afternoon, from 17:00", "Monday evening"],
        )
        self.assertEqual(tuesday[1]["spoken"], "Tuesday afternoon, Partly")
        self.assertEqual(
            [part["spoken"] for part in self.hours.parts],
            ["Every morning, 6:00–12:00", "Every afternoon, 12:00–18:00", "Every evening, from 18:00"],
        )

    def test_the_week_is_in_the_readers_order(self):
        QLocale.setDefault(QLocale("en_US"))
        self.show(EVENINGS)
        self.assertEqual([day["short"] for day in self.hours.week][:2], ["Sun", "Mon"])
        self.hours.pressPart(0, 0)
        self.assertEqual([cell["state"] for cell in self.hours.cells[0]], ["all", "none", "all"])


if __name__ == "__main__":
    unittest.main()
