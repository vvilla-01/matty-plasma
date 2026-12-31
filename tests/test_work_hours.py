"""When the reader is free and on holiday: the form, and what goes to the server."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import available_timezones

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication

from matty import work_hours
from matty.free_times import zone_info
from matty.free_week import NEVER
from matty.plugin import PLANS, Plugin
from matty.work_hours import (
    NO_DAY,
    NO_TIME,
    RENAMED,
    TOO_MANY,
    begin,
    body,
    differs,
    find,
    needs,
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

    def test_times_that_end_on_the_day_after(self):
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
        form = begin(self.saved, "UTC")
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

    def test_the_same_week_written_in_another_way_is_no_change(self):
        form = begin(self.saved, "UTC")
        form["shifts"] = [
            {"days": [6], "from": "22:00", "to": "00:00"},
            {"days": [0], "from": "00:00", "to": "06:00"},
            {"days": [5, 4, 3], "from": "09:00", "to": "17:00"},
            {"days": [1, 2], "from": "09:00", "to": "17:00"},
        ]
        self.assertFalse(differs(form, self.saved))

    def test_it_begins_with_what_is_saved_or_with_nothing_chosen(self):
        form = begin(self.saved, "Europe/London")
        self.assertEqual((form["zone"], form["shifts"]), ("America/Chicago", self.saved["shifts"]))
        form["shifts"].clear()
        self.assertTrue(self.saved["shifts"])
        fresh = begin(tidy(fixture("hours-none")), "Europe/London")
        self.assertEqual((fresh["zone"], fresh["shifts"]), ("Europe/London", NEVER))
        fresh["shifts"][0]["days"].clear()  # The next form begins with nothing chosen all the same.
        self.assertEqual(len(NEVER[0]["days"]), 7)

    def test_what_a_save_waits_for(self):
        form = {"shifts": NEVER, "exact": None}
        self.assertEqual(needs(form), NO_TIME)
        self.assertEqual(needs({"shifts": [], "exact": None}), "")
        row = {"days": [], "from": "18:00", "to": "23:00"}
        self.assertEqual(needs({"shifts": [], "exact": [row | {"days": [1]}, row]}), NO_DAY)
        self.assertEqual(needs({"shifts": NEVER, "exact": [row]}), NO_DAY)
        many = [{"days": [1], "from": "09:00", "to": f"10:{i:02}"} for i in range(15)]
        self.assertEqual(needs({"shifts": many, "exact": None}), TOO_MANY)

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

    def press(self, *parts):
        for day, part in parts:
            self.hours.pressPart(day, part)

    def test_the_first_time_nothing_is_chosen(self):
        self.show("hours-none")
        self.assertEqual(self.log, ["opened"])
        self.assertFalse(self.hours.entered)
        self.assertEqual((self.hours.zone, self.hours.here), ("Europe/London", "Europe/London"))
        self.assertEqual({cell["state"] for row in self.hours.cells for cell in row}, {"none"})
        self.assertEqual((self.hours.exact, self.hours.times, self.hours.off), (False, [], []))
        self.assertEqual(self.hours.missing, NO_TIME)
        self.assertFalse(self.hours.canSave)
        self.hours.save()
        self.assertFalse(self.hours.busy)
        self.assertFalse(self.p.freeTimes.mine)

    def test_three_evenings_are_enough(self):
        self.show("hours-none")
        self.press((1, 2), (3, 2), (5, 2))
        self.assertEqual((self.hours.missing, self.hours.canSave), ("", True))
        self.hours.save()
        method, _, sent, *_ = self.api.resolve("/me/hours", {})
        case = next(case for case in fixture("free-weeks")["presses"] if "three evenings" in case["what"])
        self.assertEqual(method, "PUT")
        self.assertEqual(sent, {"zone": "Europe/London", "shifts": case["saved"], "off": []})
        self.assertEqual(self.log, ["opened", "closed"])
        self.assertTrue(self.p.freeTimes.mine)
        self.assertEqual(self.p.freeTimes.thanks, "Saved. You’re counted now.")

    def test_a_later_save_thanks_nobody(self):
        self.show()
        self.press((1, 0))
        self.hours.save()
        self.api.resolve("/me/hours", {})
        self.assertEqual((self.log, self.p.freeTimes.thanks), (["opened", "closed"], ""))

    def test_saving_what_was_changed(self):
        self.show()
        self.assertTrue(self.hours.entered and self.p.freeTimes.mine)
        self.assertFalse(self.hours.canSave)
        self.press((1, 0), (6, 2))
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
        self.assertEqual(
            sent["shifts"],
            [
                {"days": [1], "from": "12:00", "to": "17:00"},
                {"days": [2, 3, 4, 5], "from": "09:00", "to": "17:00"},
                {"days": [0], "from": "02:00", "to": "06:00"},  # What the night says is left alone.
            ],
        )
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

    def test_exact_times(self):
        self.show("hours-none")
        self.hours.setExact(True)
        self.assertTrue(self.hours.exact)
        (row,) = self.hours.times
        self.assertEqual((row["days"], row["fromText"], row["toText"]), ([], "18:00", "23:00"))
        self.assertEqual(self.hours.missing, NO_DAY)
        self.hours.removeTimes(0)  # There is always one.
        self.assertEqual(len(self.hours.times), 1)
        self.hours.toggleDay(0, 6)
        self.hours.toggleDay(0, 5)
        self.assertEqual((self.hours.times[0]["days"], self.hours.missing), ([5, 6], ""))
        self.assertFalse(self.hours.times[0]["nextDay"])
        self.hours.setTime(0, "to", "01:30")
        self.assertTrue(self.hours.times[0]["nextDay"])
        self.hours.addTimes()
        self.assertEqual((len(self.hours.times), self.hours.missing), (2, NO_DAY))
        self.hours.toggleDay(1, 0)
        self.hours.setTime(1, "from", "09:15")
        self.hours.setTime(1, "to", "12:00")
        self.assertTrue(self.hours.canSave)
        # The week shows the same.
        saturday, sunday = self.hours.cells[5:]
        self.assertEqual([cell["words"] for cell in saturday], ["", "", "until 01:30"])
        self.assertEqual([cell["words"] for cell in sunday], ["from 09:15", "", ""])
        self.hours.setExact(False)
        self.assertEqual((self.hours.exact, self.hours.times), (False, []))
        self.assertTrue(self.hours.canSave)
        self.hours.setExact(True)
        self.assertEqual(
            [(row["days"], row["from"], row["to"]) for row in self.hours.times],
            [([5, 6], "18:00", "01:30"), ([0], "09:15", "12:00")],
        )
        self.hours.removeTimes(1)
        self.hours.save()
        _, _, sent, *_ = self.api.resolve("/me/hours", {})
        self.assertEqual(
            sent["shifts"],
            [
                {"days": [0, 1, 2, 3, 4], "from": "02:00", "to": "02:00"},
                {"days": [5, 6], "from": "02:00", "to": "18:00"},
                {"days": [0, 6], "from": "01:30", "to": "02:00"},
            ],
        )

    def test_times_that_only_want_a_day_are_a_change(self):
        self.show("hours-none")
        self.hours.setExact(True)
        self.hours.addTimes()
        self.assertFalse(self.hours.edited)  # A new row says nothing yet.
        self.hours.setTime(1, "from", "19:00")
        self.assertTrue(self.hours.edited)
        self.assertFalse(self.hours.canSave)
        self.hours.removeTimes(1)
        self.assertFalse(self.hours.edited)

    def test_a_refusal_shows_the_servers_sentence_and_keeps_the_form(self):
        self.show()
        self.press((0, 0))
        self.hours.setExact(True)
        rows = len(self.hours.times)
        self.hours.save()
        refusal = fixture("refusal-hours-days")
        self.api.resolve("/me/hours", refusal, refusal["error"], 400)
        self.assertEqual(self.hours.problem, refusal["error"])
        self.assertEqual((self.hours.exact, len(self.hours.times)), (True, rows))
        self.assertTrue(self.hours.canSave)
        self.assertEqual((self.log, self.reads(), self.p.freeTimes.thanks), (["opened"], [], ""))
        self.press((0, 0))
        self.assertEqual(self.hours.problem, "")

    def test_no_fixed_hours_from_an_older_app(self):
        self.hours.show()
        self.api.resolve("/me/hours", {"set": True, "zone": "Europe/London", "shifts": [], "off": []})
        self.assertEqual({cell["state"] for row in self.hours.cells for cell in row}, {"all"})
        self.assertEqual((self.hours.missing, self.hours.canSave), ("", False))
        self.press((-1, 0), (-1, 0))
        self.assertFalse(self.hours.edited)
        self.press((-1, 0))
        self.assertTrue(self.hours.canSave)

    def test_more_times_than_the_server_takes(self):
        self.show("hours-none")
        self.hours.setExact(True)
        for i in range(8):
            if i:
                self.hours.addTimes()
            self.hours.toggleDay(i, i % 7)
            self.hours.setTime(i, "from", f"{8 + i:02}:10")
            self.hours.setTime(i, "to", f"{8 + i:02}:50")
        self.assertEqual(self.hours.missing, TOO_MANY)
        self.assertFalse(self.hours.canSave)
        self.hours.removeTimes(7)
        self.assertTrue(self.hours.canSave)

    def test_removing_them(self):
        self.show()
        self.hours.remove()
        method, _, sent, *_ = self.api.resolve("/me/hours", {})
        self.assertEqual((method, sent), ("DELETE", None))
        self.assertEqual((self.log, len(self.reads())), (["opened", "closed"], 1))
        self.assertFalse(self.p.freeTimes.mine)

    def test_removing_them_leaves_nothing_to_lose(self):
        self.show()
        self.hours.setExact(True)
        self.hours.addTimes()
        self.hours.setTime(len(self.hours.times) - 1, "from", "19:00")
        self.assertTrue(self.hours.edited)
        self.hours.remove()
        self.api.resolve("/me/hours", {})
        self.assertEqual(self.log, ["opened", "closed"])
        self.assertFalse(self.hours.edited)  # Or the sheet would ask whether to discard it.

    def test_a_new_holiday_is_tomorrow_where_the_reader_is(self):
        self.show()
        self.hours.setZone("Pacific/Kiritimati")
        self.hours.addHoliday()
        tomorrow = (datetime.now(zone_info("Pacific/Kiritimati")) + timedelta(days=1)).date().isoformat()
        row = self.hours.off[3]
        self.assertEqual((row["first"], row["last"], row["away"]), (tomorrow, tomorrow, True))
        self.hours.setDates(3, "2026-05-09", "2026-05-02")
        self.assertEqual(self.hours.off[3]["text"], "2 May – 9 May")
        self.hours.removeHoliday(3)
        self.assertEqual(len(self.hours.off), 3)

    def test_as_many_rows_as_the_server_takes(self):
        self.show("hours-none")
        self.hours.addTimes()
        self.assertEqual(self.hours.times, [])  # The week is what shows.
        self.hours.setExact(True)
        for _ in range(30):
            self.hours.addTimes()
            self.hours.addHoliday()
        self.assertEqual((len(self.hours.times), len(self.hours.off)), (14, 20))
        self.assertFalse(self.hours.roomForTimes or self.hours.roomForHoliday)

    def test_what_cannot_be_read_is_not_saved_over(self):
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
        self.assertFalse(self.hours.edited)
        self.press((6, 0))
        self.assertTrue(self.hours.edited)
        self.press((6, 0))
        self.assertFalse(self.hours.edited)
        self.press((6, 0))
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
        self.assertEqual((self.hours.times, self.hours.off), ([], []))

    def test_an_answer_after_the_sheet_is_closed_is_dropped(self):
        self.hours.show()
        self.hours.hide()
        self.api.resolve("/me/hours", fixture("hours"))
        self.assertFalse(self.hours.shown)
        self.assertEqual((self.log, self.hours.times), ([], []))


if __name__ == "__main__":
    unittest.main()
