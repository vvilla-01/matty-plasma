"""The reader's own work hours and holidays: the form, and what goes to the server."""

import unittest
from copy import deepcopy
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import available_timezones

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication

from matty import work_hours
from matty.free_times import zone_info
from matty.plugin import PLANS, Plugin
from matty.work_hours import (
    NO_DAY,
    RENAMED,
    another,
    body,
    complete,
    differs,
    find,
    next_day,
    place,
    say_days,
    tidy,
    week,
    zones,
)

if __package__:
    from .test_plugin import Site, fixture
else:
    from test_plugin import Site, fixture


class Form(unittest.TestCase):
    def setUp(self):
        before = QLocale()
        self.addCleanup(QLocale.setDefault, before)
        QLocale.setDefault(QLocale("en_GB"))
        self.saved = tidy(fixture("hours"))

    def test_the_week_begins_where_the_reader_begins_it(self):
        self.assertEqual(week(), [1, 2, 3, 4, 5, 6, 0])
        self.assertEqual(week(7), [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(week(6), [6, 0, 1, 2, 3, 4, 5])
        QLocale.setDefault(QLocale("en_US"))
        self.assertEqual(week()[0], 0)

    def test_zones_in_plain_words(self):
        for zone, words in (
            ("America/New_York", ("New York", "America")),
            ("America/Argentina/Buenos_Aires", ("Buenos Aires", "America/Argentina")),
            ("Asia/Tokyo", ("Tokyo", "Asia")),
            ("UTC", ("UTC", "")),
        ):
            self.assertEqual(place(zone), words)

    def test_zones_to_choose_from(self):
        every = zones()
        self.assertIn("Europe/London", every)
        self.assertIn("UTC", every)
        self.assertGreater(len(every), 300)
        self.assertLessEqual(set(every), available_timezones())
        self.assertFalse([zone for zone in every if zone.startswith("Etc/") or zone == "EST5EDT"])
        self.assertEqual(every, sorted(every, key=lambda zone: (place(zone)[0].casefold(), zone)))

    def test_zones_are_found_by_any_of_their_words(self):
        self.assertEqual(find("new york", "Europe/London"), ["America/New_York"])
        self.assertEqual(find("york america"), ["America/New_York"])
        self.assertEqual(find("AMERICA/NEW_YORK"), ["America/New_York"])
        self.assertEqual(find("nowhere at all"), [])
        # This computer's and the chosen one stand first, and once.
        every = find("", "Europe/London", "Asia/Tokyo")
        self.assertEqual(every[:2], ["Europe/London", "Asia/Tokyo"])
        self.assertEqual(len(every), len(set(every)))
        self.assertEqual(find("", "UTC", "UTC")[0], "UTC")
        # A name that a place had once still finds it.
        if zone_info("Asia/Calcutta"):
            self.assertIn("Asia/Calcutta", find("calcutta"))
        self.assertEqual(find("São Paulo"), ["America/Sao_Paulo"])

    def test_a_place_goes_by_the_name_it_has_now(self):
        self.assertLessEqual(set(RENAMED.values()), available_timezones())
        old = fixture("hours")
        old["zone"], old["off"][2]["zone"] = "Asia/Calcutta", "Europe/Kiev"
        form = tidy(old)
        self.assertEqual((form["zone"], form["off"][2]["zone"]), ("Asia/Kolkata", "Europe/Kyiv"))

    def test_a_shift_that_ends_on_the_day_after(self):
        for start, end, after in (
            ("09:00", "17:00", False),
            ("22:00", "06:00", True),
            ("08:00", "08:00", True),
        ):
            self.assertEqual(next_day({"from": start, "to": end}), after)

    def test_what_the_server_keeps(self):
        self.assertTrue(self.saved["set"])
        self.assertEqual(self.saved["zone"], "America/Chicago")
        self.assertEqual(self.saved["shifts"][1], {"days": [6], "from": "22:00", "to": "06:00"})
        self.assertEqual([row["zone"] for row in self.saved["off"]], ["", "", "Asia/Tokyo"])
        self.assertEqual(tidy(fixture("hours-none")), {"set": False, "zone": "", "shifts": [], "off": []})
        for odd in (None, [], {}, {"shifts": {}, "off": []}):
            self.assertIsNone(tidy(odd))
        odd = tidy(
            {
                "set": 1,
                "zone": "Moon/Base",
                "shifts": [
                    {"days": [9, 1, "2", True, 1], "from": "09:00", "to": "17:00"},
                    {"from": "25:00", "to": "1"},
                ],
                "off": [
                    {"first": "2026-01-05", "last": "2026-01-02"},
                    {"first": "2026-01-05", "last": "2026-01-06", "away": "yes", "zone": 7},
                ],
            }
        )
        self.assertEqual((odd["set"], odd["zone"]), (False, ""))
        self.assertEqual(odd["shifts"], [{"days": [1], "from": "09:00", "to": "17:00"}])
        self.assertEqual(
            odd["off"], [{"first": "2026-01-05", "last": "2026-01-06", "away": False, "zone": ""}]
        )

    def test_what_is_sent_is_what_the_contract_shows(self):
        sent = fixture("hours")
        del sent["set"], sent["savedAt"]
        self.assertEqual(body(self.saved), sent)

    def test_only_a_change_can_be_saved(self):
        form = deepcopy(self.saved)
        self.assertFalse(differs(form, self.saved))
        form["off"].reverse()  # The server puts them in order.
        form["off"][2]["zone"] = "America/Chicago"  # And this is where the hours are.
        form["off"][1]["zone"] = "Asia/Tokyo"  # Away has none.
        self.assertFalse(differs(form, self.saved))
        form["off"][1]["away"] = False
        self.assertTrue(differs(form, self.saved))
        form["off"][1]["away"] = True
        form["shifts"][0]["to"] = "17:30"
        self.assertTrue(differs(form, self.saved))
        fresh = tidy(fixture("hours-none"))
        self.assertTrue(differs(deepcopy(fresh), fresh))

    def test_every_shift_needs_a_day(self):
        self.assertTrue(complete(self.saved))
        self.saved["shifts"][1]["days"] = []
        self.assertFalse(complete(self.saved))
        self.assertTrue(complete({"zone": "UTC", "shifts": [], "off": []}))
        self.assertFalse(complete({"zone": "", "shifts": [], "off": []}))

    def test_other_hours_are_for_the_days_without_any(self):
        usual = another([])
        self.assertEqual(usual, {"days": [1, 2, 3, 4, 5], "from": "09:00", "to": "17:00"})
        rest = another([usual])
        self.assertEqual(rest, {"days": [0, 6], "from": "09:00", "to": "17:00"})
        self.assertEqual(another([usual, rest])["days"], [])
        usual["days"].append(6)  # The next form begins with the usual week all the same.
        self.assertEqual(another([])["days"], [1, 2, 3, 4, 5])

    def test_the_days_of_a_holiday(self):
        self.assertEqual(say_days("2026-12-24", "2027-01-02"), "24 Dec – 2 Jan")
        self.assertEqual(say_days("2026-12-24", "2026-12-24"), "24 Dec")


class Editor(unittest.TestCase):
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
        self.log = []
        self.hours.opened.connect(lambda: self.log.append("opened"))
        self.hours.closed.connect(lambda: self.log.append("closed"))
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), access="linked"))
        self.api.resolve("/streams", fixture("snapshot"), etag='"s"')
        self.api.calls.clear()
        self.p.panelVisible(True)
        self.p.selectSection(PLANS)
        self.times()

    def times(self):
        path = next(call[1] for call in self.api.calls if call[1].startswith("/free-times"))
        self.api.resolve(path, fixture("free-times"))

    def reads(self):
        return [call[1] for call in self.api.calls if call[1].startswith("/free-times")]

    def show(self, name="hours"):
        self.hours.show()
        self.assertTrue(self.hours.shown and self.hours.loading)
        self.api.resolve("/me/hours", fixture(name))

    def test_the_first_time_has_the_usual_week(self):
        self.show("hours-none")
        self.assertEqual(self.log, ["opened"])
        self.assertFalse(self.hours.entered)
        self.assertEqual((self.hours.zone, self.hours.here), ("Europe/London", "Europe/London"))
        (shift,) = self.hours.shifts
        self.assertEqual(
            (shift["days"], shift["fromText"], shift["toText"]), ([1, 2, 3, 4, 5], "09:00", "17:00")
        )
        self.assertEqual(self.hours.off, [])
        self.assertTrue(self.hours.canSave)
        self.assertFalse(self.p.freeTimes.mine)

    def test_saving_changed_hours(self):
        self.show()
        self.assertTrue(self.hours.entered and self.p.freeTimes.mine)
        self.assertFalse(self.hours.canSave)
        self.assertTrue(self.hours.shifts[1]["nextDay"])
        self.hours.setTime(1, "to", "23:30")
        self.assertFalse(self.hours.shifts[1]["nextDay"])
        self.hours.toggleDay(1, 0)
        self.hours.toggleDay(1, 6)
        self.assertEqual(self.hours.shifts[1]["days"], [0])
        self.hours.setHolidayZone(2, "America/Chicago")
        self.assertEqual(self.hours.off[2]["zone"], "")
        self.hours.setHolidayZone(0, "Europe/London")
        self.hours.setAway(0, True)
        self.assertEqual(self.hours.off[0]["zone"], "Europe/London")  # For when it is Free again.
        self.assertTrue(self.hours.canSave)
        self.hours.save()
        self.assertTrue(self.hours.busy)
        self.hours.save()
        method, _, sent, *_ = self.api.resolve("/me/hours", fixture("hours"))
        self.assertEqual(method, "PUT")
        self.assertEqual(sent["shifts"][1], {"days": [0], "from": "22:00", "to": "23:30"})
        self.assertEqual(
            sent["off"],
            [
                {"first": "2026-10-12", "last": "2026-10-14", "away": True},
                {"first": "2026-12-24", "last": "2027-01-02", "away": True},
                {"first": "2027-02-12", "last": "2027-02-21", "away": False},
            ],
        )
        self.assertEqual(self.log, ["opened", "closed"])
        self.assertEqual(len(self.reads()), 1)

    def test_a_refusal_shows_the_servers_sentence_and_keeps_the_form(self):
        self.show()
        self.hours.addShift()
        self.assertEqual(self.hours.shifts[2]["days"], [0])
        self.assertTrue(self.hours.canSave)
        self.hours.toggleDay(2, 0)
        refusal = fixture("refusal-hours-days")
        self.assertEqual((self.hours.missing, NO_DAY), (refusal["error"], refusal["error"]))
        self.assertFalse(self.hours.canSave)
        self.hours.save()
        self.assertFalse(self.hours.busy)
        self.hours.toggleDay(2, 3)
        self.assertEqual(self.hours.missing, "")
        self.hours.save()
        self.api.resolve("/me/hours", refusal, refusal["error"], 400)
        self.assertEqual(self.hours.problem, refusal["error"])
        self.assertEqual(len(self.hours.shifts), 3)
        self.assertEqual((self.log, self.reads()), (["opened"], []))
        self.hours.removeShift(2)
        self.assertEqual(self.hours.problem, "")

    def test_no_fixed_hours(self):
        self.show("hours-none")
        self.hours.removeShift(0)
        self.assertTrue(self.hours.canSave)
        self.hours.addShift()
        self.assertEqual(self.hours.shifts[0]["days"], [1, 2, 3, 4, 5])
        self.hours.removeShift(0)
        self.hours.save()
        _, _, sent, *_ = self.api.resolve("/me/hours", {})
        self.assertEqual(sent, {"zone": "Europe/London", "shifts": [], "off": []})
        self.assertTrue(self.p.freeTimes.mine)

    def test_removing_the_hours(self):
        self.show()
        self.hours.remove()
        method, _, sent, *_ = self.api.resolve("/me/hours", {})
        self.assertEqual((method, sent), ("DELETE", None))
        self.assertEqual((self.log, len(self.reads())), (["opened", "closed"], 1))
        self.assertFalse(self.p.freeTimes.mine)

    def test_a_new_holiday_is_tomorrow_where_the_reader_works(self):
        self.show()
        self.hours.setZone("Pacific/Kiritimati")
        self.hours.addHoliday()
        tomorrow = (datetime.now(zone_info("Pacific/Kiritimati")) + timedelta(days=1)).date().isoformat()
        row = self.hours.off[3]
        self.assertEqual((row["first"], row["last"], row["away"]), (tomorrow, tomorrow, False))
        self.hours.setDates(3, "2026-05-09", "2026-05-02")
        self.assertEqual(self.hours.off[3]["text"], "2 May – 9 May")
        self.hours.removeHoliday(3)
        self.assertEqual(len(self.hours.off), 3)

    def test_as_many_rows_as_the_server_takes(self):
        self.show("hours-none")
        for _ in range(30):
            self.hours.addShift()
            self.hours.addHoliday()
        self.assertEqual((len(self.hours.shifts), len(self.hours.off)), (14, 20))
        self.assertFalse(self.hours.roomForShift or self.hours.roomForHoliday)

    def test_hours_that_cannot_be_read_are_not_saved_over(self):
        self.hours.show()
        self.api.resolve("/me/hours", None, "The server is busy.", 503)
        self.assertEqual(self.hours.problem, "The server is busy.")
        self.assertFalse(self.hours.canSave)
        self.assertEqual(self.log, [])
        self.hours.show()
        self.api.resolve("/me/hours", {"hours": 7})
        self.assertIn("could not be read", self.hours.problem)

    def test_what_closing_would_lose(self):
        self.show("hours-none")
        self.assertFalse(self.hours.edited)  # The usual week is not theirs yet.
        self.hours.toggleDay(0, 6)
        self.assertTrue(self.hours.edited)
        self.hours.toggleDay(0, 6)
        self.assertFalse(self.hours.edited)
        self.hours.addHoliday()
        self.hours.save()
        self.assertTrue(self.hours.edited)
        self.hours.closed.connect(lambda: self.log.append(self.hours.edited))
        self.api.resolve("/me/hours", fixture("hours"))
        self.assertEqual(self.log, ["opened", "closed", False])

    def test_a_form_that_is_gone_takes_no_more_changes(self):
        self.show()
        self.hours.hide()
        self.hours.setTime(0, "from", "10:00")
        self.hours.setDates(0, "2026-05-02", "2026-05-09")
        self.hours.setHolidayZone(0, "Asia/Tokyo")
        self.assertEqual((self.hours.shifts, self.hours.off), ([], []))

    def test_an_answer_after_the_sheet_is_closed_is_dropped(self):
        self.hours.show()
        self.hours.hide()
        self.api.resolve("/me/hours", fixture("hours"))
        self.assertFalse(self.hours.shown)
        self.assertEqual((self.log, self.hours.shifts), ([], []))


if __name__ == "__main__":
    unittest.main()
