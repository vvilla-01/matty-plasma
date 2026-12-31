"""When everybody is free: the words every client says, and when the server is asked."""

import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from PySide6.QtCore import QLocale
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty import free_times
from matty.free_times import (
    REST,
    about,
    asked_line,
    asked_words,
    better_chip,
    cell,
    chosen_day,
    clock_words,
    counting,
    free_words,
    holiday_words,
    names,
    note,
    read,
    short_days,
    state,
)
from matty.plugin import CLIPS, PLANS, Plugin

if __package__:
    from .test_plugin import Site, fixture
else:
    from test_plugin import Site, fixture

CHICAGO = ZoneInfo("America/Chicago")
CREW = {"b": "Bob", "c": "Carol", "e": "Erin", "d": "Dave", "f": "Finn", "me": "Sam"}
EVENING = int(datetime(2026, 1, 2, 20, tzinfo=timezone.utc).timestamp() * 1000)
BRITISH = QLocale("en_GB")


class Words(unittest.TestCase):
    def setUp(self):
        before = QLocale()
        self.addCleanup(QLocale.setDefault, before)
        QLocale.setDefault(BRITISH)

    def test_who_is_free(self):
        for out, words in (
            ([], "Everyone’s free"),
            (["b"], "All but Bob"),
            (["me"], "All but you"),
            (["b", "e"], "All but Bob and Erin"),
            (["me", "b"], "All but Bob and you"),
            (["b", "c", "e"], "3 of 6 free"),
        ):
            with self.subTest(out):
                self.assertEqual(free_words(out, CREW, "me"), words)

    def test_who_is_free_at_a_time_somebody_chooses(self):
        for out, words in (
            ([], "Everyone’s free then"),
            (["b"], "Bob isn’t free then"),
            (["me"], "You aren’t free then"),
            (["me", "b"], "Bob and you aren’t free then"),
            (["c", "b"], "Carol and Bob aren’t free then"),
            (["b", "c", "e"], "3 of 6 aren’t free then"),
            (list(CREW), "Nobody’s free then"),
        ):
            with self.subTest(out):
                self.assertEqual(asked_words(out, CREW, "me"), words)
        self.assertEqual(asked_words(["b", "me"], {"b": "Bob", "me": "Sam"}, "me"), "Nobody’s free then")

    def test_who_is_on_holiday(self):
        for away, words in (
            ([], ""),
            (["b"], "Bob is on holiday"),
            (["me"], "You’re on holiday"),
            (["b", "e"], "Bob and Erin are on holiday"),
            (["me", "b"], "Bob and you are on holiday"),
            (["b", "c", "e"], "3 people are on holiday"),
        ):
            with self.subTest(away):
                self.assertEqual(holiday_words(away, CREW, "me"), words)

    def test_the_reader_comes_last_and_nobody_is_left_out(self):
        self.assertEqual(names(["me", "e", "b"], CREW, "me"), ["Erin", "Bob", "you"])
        self.assertEqual(names(["gone"], CREW, "me"), ["Somebody"])

    def test_clocks_are_grouped_by_what_they_read(self):
        def words(*clocks):
            return clock_words(EVENING, clocks, CREW, "me", timezone.utc)

        self.assertEqual(words(), [])
        self.assertEqual(
            words(("b", 60), ("e", -300), ("c", 60)), ["15:00 for Erin", "21:00 for Bob and Carol"]
        )
        # The day after, and the day before.
        self.assertEqual(words(("b", 540), ("e", -1260)), ["23:00 Thu for Erin", "05:00 Sat for Bob"])
        self.assertEqual(words(("me", 330)), ["01:30 Sat for you"])
        self.assertEqual(
            words(("b", 60), ("c", 120), ("d", 180), ("e", 240), ("f", 300)),
            ["21:00 for Bob", "22:00 for Carol", "23:00 for Dave", "and 2 more"],
        )
        self.assertEqual(words(("b", 60), ("c", 60), ("e", 60)), ["21:00 for 3 people"])

    def test_the_quiet_line_has_the_holidays_first(self):
        time = {"start": EVENING, "holiday": ["b"], "clocks": [("e", -300)]}
        self.assertEqual(about(time, CREW, "me", timezone.utc), "Bob is on holiday · 15:00 for Erin")

    def test_a_holiday_that_is_all_there_is_to_say_is_said_once(self):
        for out, holiday, words in (
            (["b"], ["b"], "Bob is on holiday then"),
            (["me"], ["me"], "You’re on holiday then"),
            (["b", "me"], ["b", "me"], "Bob and you are on holiday then"),
            (["b", "e"], ["b"], "Bob and Erin aren’t free then · Bob is on holiday"),
            (["b", "c", "e"], ["b", "c", "e"], "3 of 6 aren’t free then · 3 people are on holiday"),
        ):
            with self.subTest(words):
                asked = {"start": EVENING, "out": out, "holiday": holiday, "clocks": [("d", 60)]}
                line = asked_line(asked, CREW, "me", timezone.utc)
                self.assertEqual(line, f"{words} · 21:00 for Dave")
        two = {"b": "Bob", "me": "Sam"}
        asked = {"start": EVENING, "out": ["b", "me"], "holiday": ["b", "me"], "clocks": []}
        self.assertEqual(
            asked_line(asked, two, "me", timezone.utc),
            "Nobody’s free then · Bob and you are on holiday",
        )

    def test_one_sentence_while_there_is_no_calendar(self):
        day, none = {"best": {"start": EVENING}}, {"best": None}
        for people, days, words in (
            ({}, [none], "Nobody has added their free times yet."),
            ({"me": "Sam"}, [none], "Only you have added your free times so far."),
            ({"b": "Bob"}, [none], "Only Bob has added free times so far."),
            ({"b": "Bob", "me": "Sam"}, [none], "No time in the next two weeks suits enough people."),
            ({"b": "Bob", "me": "Sam"}, [none, day], ""),
        ):
            with self.subTest(words):
                self.assertEqual(note(people, days, "me"), words)

    def test_who_everyone_is(self):
        day, none = {"best": {"start": EVENING}}, {"best": None}
        two, three = {"b": "Bob", "me": "Sam"}, {"me": "Sam", "b": "Bob", "c": "Carol"}
        for people, days, me, words in (
            ({}, [none], "me", ""),
            ({"b": "Bob"}, [none], "me", ""),
            (two, [none, day], "me", "The best time each day for Bob and you"),
            (two, [day], "", "The best time each day for Bob and Sam"),
            (three, [day], "me", "The best time each day for Bob, Carol and you"),
            (CREW, [day], "me", "The best time each day for 6 people"),
            (two, [none], "me", "Added so far: Bob and you"),
            (CREW, [none], "me", "Added so far: 6 people"),
        ):
            with self.subTest(words):
                self.assertEqual(counting(people, days, me), words)

    def test_the_answer_of_the_contract(self):
        data = read(fixture("free-times"))
        people, days = data["people"], data["days"]
        said = (people, "uid-dave", CHICAGO)
        self.assertEqual(list(people.values()), ["Bob", "Carol", "Dave"])
        self.assertEqual((len(days), data["pick"]), (14, date(2026, 10, 5)))
        self.assertEqual([state(day["best"]) for day in days[:3]], ["everyone", "everyone", "some"])
        self.assertEqual(
            cell(days[0], *said),
            {
                "date": "2026-10-05",
                "day": "5",
                "state": "everyone",
                "time": "17:30",
                "spoken": "Monday 5 October, 17:30, everyone’s free",
            },
        )
        self.assertEqual(cell(days[2], *said)["spoken"], "Wednesday 7 October, 22:00, all but Bob")
        self.assertEqual(
            chosen_day(days[2], *said),
            {
                "when": "Wed 7 Oct, 22:00",
                "who": "All but Bob",
                "stretch": "22:00 to 00:00",
                "about": "23:00 for Carol · 04:00 Thu for Bob",
                "start": 1791428400000,
            },
        )
        self.assertEqual(chosen_day(days[12], *said)["about"], "Carol is on holiday · 23:00 for Bob")
        self.assertEqual(
            asked_line(data["asked"], *said),
            "Bob and Carol aren’t free then · 21:00 for Carol · 02:00 Thu for Bob",
        )
        chip = better_chip(data["asked"]["better"], *said, date(2026, 10, 1))
        self.assertEqual(chip, {"text": "Tue 18:30 · Everyone’s free", "start": 1791329400000})
        chip = better_chip(data["asked"]["better"], *said, date(2026, 10, 6))
        self.assertEqual(chip["text"], "Today 18:30 · Everyone’s free")
        chip = better_chip(data["asked"]["better"], *said, date(2026, 10, 5))
        self.assertEqual(chip["text"], "Tomorrow 18:30 · Everyone’s free")

    def test_a_day_without_a_good_time(self):
        day = {"date": date(2026, 1, 2), "best": None}
        self.assertEqual(state(None), "none")
        self.assertEqual(cell(day, CREW, "me", CHICAGO)["spoken"], "Friday 2 January, no good time")
        self.assertEqual(cell(day, CREW, "me", CHICAGO)["time"], "")
        said = chosen_day(day, CREW, "me", CHICAGO)
        self.assertEqual((said["when"], said["who"], said["start"]), ("Fri 2 Jan", "No good time", 0))

    def test_the_readers_own_clock(self):
        QLocale.setDefault(QLocale("en_US"))
        day = read(fixture("free-times"))["days"][0]
        self.assertEqual(cell(day, {}, "", CHICAGO)["time"].replace("\u202f", " "), "5:30 PM")

    def test_the_names_of_the_days_fit_over_their_columns(self):
        for locale, first in (("en_GB", "Sun"), ("de_DE", "So"), ("fr_FR", "dim.")):
            QLocale.setDefault(QLocale(locale))
            self.assertEqual(short_days()[0], first)
        # Where a short name is the whole word, its first letters do, or one letter in another script.
        whole = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"]
        greek = ["Κυριακή", "Δευτέρα", "Τρίτη", "Τετάρτη", "Πέμπτη", "Παρασκευή", "Σάββατο"]
        for long, shown in (
            (whole, ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"]),
            (greek, [name[0] for name in greek]),
            (["same day " + name[0] for name in whole], [name[0] for name in whole]),
        ):
            with patch.object(free_times, "QLocale") as locale:
                locale().standaloneDayName = lambda day, form, long=long, locale=locale: (
                    long[day % 7][-1 if long[0].startswith("same") else 0]
                    if form is locale.NarrowFormat
                    else long[day % 7]
                )
                self.assertEqual(short_days(), shown)

    def test_too_few_people_and_odd_answers_say_nothing(self):
        data = read(fixture("free-times"))
        one = {"uid-bob": "Bob"}
        self.assertEqual(asked_line(data["asked"], one, "", CHICAGO), "")
        self.assertEqual(better_chip(data["asked"]["better"], one, "", CHICAGO, date.today()), {})
        for odd in (None, [], {}, {"people": {}, "days": []}, {"people": [], "days": None}):
            self.assertIsNone(read(odd))
        odd = read(
            {
                "people": [{"userId": "b"}, {"who": "Nobody"}, 7],
                "days": [
                    {"date": "tomorrow", "best": {"start": 1}},
                    {"date": "2026-01-02", "best": {"start": "soon"}},
                    {
                        "date": "2026-01-03",
                        "best": {"start": EVENING, "clocks": [{"userId": "b", "offset": 9e9}]},
                    },
                ],
                "pick": "2026-02-30",
                "asked": {"start": -5},
            }
        )
        self.assertEqual(odd["people"], {"b": "Somebody"})
        self.assertEqual([state(day["best"]) for day in odd["days"]], ["none", "everyone"])
        self.assertEqual((odd["days"][1]["best"]["clocks"], odd["pick"], odd["asked"]), ([], None, None))

    def test_no_more_people_than_a_server_counts(self):
        crowd = [f"u{i}" for i in range(50000)]
        best = {
            "start": EVENING,
            "out": crowd,
            "holiday": crowd[::-1] + crowd,
            "clocks": [{"userId": uid, "offset": 60} for uid in crowd],
        }
        (day,) = read({"people": [], "days": [{"date": "2026-01-02", "best": best}]})["days"]
        self.assertEqual([len(day["best"][key]) for key in ("out", "holiday", "clocks")], [100, 0, 100])


class Asking(unittest.TestCase):
    """The card and the line under the time of a plan, over a server's answers."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        before = QLocale()
        self.addCleanup(QLocale.setDefault, before)
        QLocale.setDefault(BRITISH)
        self.enterContext(patch.object(free_times, "device_zone", lambda: "America/Chicago"))
        self.api = Site()
        self.p = Plugin(self.api)
        self.times = self.p.freeTimes
        self.addCleanup(self.p.reset)

    def start(self, version="0", section=PLANS, **access):
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), **({"access": "linked"} | access)))
        self.snapshot = fixture("snapshot")
        if version is None:
            del self.snapshot["freeTimes"]
        else:
            self.snapshot["freeTimes"] = {"version": version}
        self.api.resolve("/streams", self.snapshot, etag='"s"')
        self.api.calls.clear()
        self.p.panelVisible(True)
        self.p.selectSection(section)

    def asked(self):
        return [call[1] for call in self.api.calls if call[1].startswith("/free-times")]

    def answer(self, data=None, error=""):
        path = self.asked()[0]
        self.api.resolve(
            path, None if error else data or fixture("free-times"), error, 500 if error else 200
        )
        return {key: value[0] for key, value in parse_qs(urlsplit(path).query).items()}

    def moved(self, **changes):
        self.p._update(self.snapshot | changes)

    def test_plans_reads_them_in_the_zone_of_this_computer(self):
        self.start()
        self.assertFalse(self.times.shown)  # Nothing at all before the first answer.
        self.assertEqual(self.answer(), {"zone": "America/Chicago"})
        self.assertTrue(self.times.shown)
        self.assertEqual((self.times.chosen, self.times.note), (0, ""))
        self.assertEqual(len(self.times.days), 14)
        self.assertEqual(list(self.times.weekdays), ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
        self.assertEqual(self.times.line["who"], "Everyone’s free")
        self.assertEqual(self.times.counting, "The best time each day for Bob, Carol and Dave")

    def among(self, *people, best=True):
        """An answer that counts only these."""
        data = fixture("free-times")
        data["people"] = [{"userId": uid, "who": who} for uid, who in people]
        if not best:
            data["days"] = [day | {"best": None} for day in data["days"]]
        return data

    def test_a_reader_who_is_not_counted_is_asked(self):
        bob, carol, me = ("uid-bob", "Bob"), ("uid-carol", "Carol"), ("u-bob", "Sam")
        self.assertEqual(self.api.my_id, me[0])
        self.start()
        self.assertEqual(
            (self.times.asks, self.times.calendar), ("", False)
        )  # Not before the first answer.
        for i, (people, best, asks, instead, calendar) in enumerate(
            (
                ([bob, carol], True, "You’re not counted yet.", "", True),
                (
                    [bob, carol],
                    False,
                    "You’re not counted yet.",
                    "No time in the next two weeks suits enough people.",
                    False,
                ),
                ([], False, "Nobody has added their free times yet.", "", False),
                ([bob], False, "Only Bob has added free times so far.", "", False),
                ([me], False, "", "Only you have added your free times so far.", False),
                ([bob, me], True, "", "", True),
            )
        ):
            with self.subTest(asks=asks, instead=instead):
                self.answer(self.among(*people, best=best))
                self.assertEqual(
                    (self.times.asks, self.times.note, self.times.calendar), (asks, instead, calendar)
                )
                self.assertEqual(self.times.mine, me in people)
                self.moved(freeTimes={"version": f"v{i}"})

    def test_whoever_was_just_counted_is_told_until_they_leave(self):
        self.start()
        self.answer()
        self.assertEqual(self.times.asks, "You’re not counted yet.")
        self.times.heard_hours(True, first=True)
        self.assertEqual((self.times.asks, self.times.thanks), ("", "Saved. You’re counted now."))
        self.p.selectSection(PLANS)
        self.assertTrue(self.times.thanks)  # That is this page.
        self.p.selectSection(CLIPS)
        self.assertEqual(self.times.thanks, "")
        self.times.heard_hours(True, first=True)
        self.p.panelVisible(False)
        self.assertEqual(self.times.thanks, "")
        # Nothing is left to say to somebody who takes it all back.
        self.times.heard_hours(True, first=True)
        self.times.heard_hours(False)
        self.assertEqual((self.times.asks, self.times.thanks), ("You’re not counted yet.", ""))

    def test_who_has_added_theirs_waits_for_an_answer_that_counts_the_reader(self):
        bob, carol, me = ("uid-bob", "Bob"), ("uid-carol", "Carol"), ("u-bob", "Sam")
        never = "No time in the next two weeks suits enough people."
        self.start()

        def said():
            return self.times.note, self.times.counting

        for people, asks, then in (
            (
                [],
                "Nobody has added their free times yet.",
                ("Only you have added your free times so far.", ""),
            ),
            ([bob], "Only Bob has added free times so far.", (never, "Added so far: Bob and you")),
            ([bob, carol], "You’re not counted yet.", (never, "Added so far: Bob, Carol and you")),
        ):
            with self.subTest(asks):
                self.times.clear()
                self.times.read()
                self.answer(self.among(*people, best=False))
                self.assertEqual(self.times.asks, asks)
                self.times.heard_hours(True, first=True)
                self.times.read()
                self.assertEqual((self.times.thanks, self.times.asks), ("Saved. You’re counted now.", ""))
                self.assertEqual(said(), ("", ""))
                self.answer(error="Not now")
                self.assertEqual(said(), ("", ""))
                self.times.read()
                self.answer(self.among(*people, me, best=False))
                self.assertEqual(said(), then)
                # And the other way round, once they are taken back.
                self.times.heard_hours(False)
                self.assertEqual((self.times.asks, *said()), (asks, "", ""))
        # A calendar is still right of those it was made for.
        self.times.clear()
        self.times.read()
        self.answer(self.among(bob, carol))
        self.times.heard_hours(True, first=True)
        self.assertEqual(said(), ("", "The best time each day for Bob and Carol"))

    def test_the_other_pages_do_not(self):
        self.start(section=CLIPS)
        self.moved(freeTimes={"version": "1"})
        self.assertEqual(self.asked(), [])

    def test_an_older_plugin_has_none(self):
        self.start(version=None)
        self.assertEqual(self.asked(), [])
        self.assertFalse(self.times.shown)

    def test_a_member_who_may_join_sees_them_but_does_not_plan(self):
        self.start(access="letIn", can=["watch", "join"])
        self.answer()
        self.assertTrue(self.times.shown)
        self.assertFalse(self.p.canPlan)

    def test_a_member_let_in_to_watch_sees_none(self):
        self.start(access="letIn", can=["watch"])
        self.assertEqual(self.asked(), [])
        self.times.read()
        self.times.ask(EVENING, "")
        self.assertEqual(self.asked(), [])
        self.assertFalse(self.times.shown or self.times.asking)

    def test_they_are_read_again_when_hours_or_plans_move(self):
        self.start()
        self.answer()
        self.moved()
        self.assertEqual(self.asked(), [])
        self.moved(freeTimes={"version": "9f"})
        self.assertEqual(len(self.asked()), 1)
        # Another move while that is on its way asks once more, and only after it.
        self.moved(freeTimes={"version": "a0"})
        self.assertEqual(len(self.asked()), 1)
        self.answer()
        self.assertEqual(len(self.asked()), 1)
        self.answer()
        self.moved(freeTimes={"version": "a0"}, schedule=[])
        self.assertEqual(len(self.asked()), 1)

    def test_a_failed_read_leaves_what_is_there(self):
        self.start()
        self.answer(error="The server is busy.")
        self.assertFalse(self.times.shown)
        self.moved(freeTimes={"version": "1"})
        self.answer()
        self.moved(freeTimes={"version": "2"})
        self.answer(error="The server is busy.")
        self.assertTrue(self.times.shown)
        self.assertEqual(self.times.line["who"], "Everyone’s free")

    def test_a_failed_read_is_tried_again_while_the_page_is_open(self):
        self.start()
        self.answer(error="The server is busy.")
        self.times.tick()
        self.answer(error="The server is busy.")
        self.times.tick()
        self.answer()
        self.assertTrue(self.times.shown)
        self.times.tick()
        self.assertEqual(self.asked(), [])
        self.moved(freeTimes={"version": "1"})
        self.answer(error="The server is busy.")
        self.times.tick()
        self.assertEqual(len(self.asked()), 1)

    def test_a_chosen_day_stays_while_it_is_there(self):
        self.start()
        self.answer()
        self.times.choose(2)
        self.assertEqual(self.times.line["when"], "Wed 7 Oct, 22:00")
        self.moved(freeTimes={"version": "1"})
        later = fixture("free-times")
        later["days"] = later["days"][1:]
        self.answer(later)
        self.assertEqual((self.times.chosen, self.times.line["when"]), (1, "Wed 7 Oct, 22:00"))
        self.moved(freeTimes={"version": "2"})
        later["days"], later["pick"] = later["days"][2:], "2026-10-09"
        self.answer(later)
        self.assertEqual(self.times.line["when"], "Fri 9 Oct, 17:30")
        self.times.choose(99)
        self.assertEqual(self.times.chosen, 1)

    def test_an_open_page_asks_again_when_a_day_or_the_first_time_is_over(self):
        self.start()
        now = datetime(2026, 10, 5, 12, tzinfo=CHICAGO)
        with patch.object(free_times.time, "time", lambda: now.timestamp()):
            self.moved(freeTimes={"version": "1"})
            self.answer()
            self.answer()
            self.times.tick()
            now += timedelta(hours=1)
            self.times.tick()
            self.assertEqual(self.asked(), [])
            now += timedelta(hours=5)
            self.times.tick()
            self.assertEqual(len(self.asked()), 1)

    def test_a_time_is_asked_about_once_it_rests(self):
        self.start()
        self.answer()
        data = fixture("free-times")
        start = data["asked"]["start"]
        self.times.ask(start - 3600000, "")
        self.times.ask(start, "00000000000000d4")
        self.assertTrue(self.times.asking)
        self.assertEqual(self.asked(), [])
        QTest.qWait(REST + 80)
        self.assertEqual(len(self.asked()), 1)
        question = self.answer()
        self.assertEqual(
            question, {"zone": "America/Chicago", "at": str(start), "plan": "00000000000000d4"}
        )
        self.assertFalse(self.times.asking)
        self.assertTrue(self.times.askedLine.startswith("Bob and Carol aren’t free then"))
        self.assertEqual(self.times.better["start"], data["asked"]["better"]["start"])
        self.times.stopAsking()
        self.assertEqual((self.times.askedLine, self.times.better), ("", {}))

    def test_a_chosen_time_is_asked_about_again_when_hours_or_plans_move(self):
        self.start()
        self.answer()
        data = fixture("free-times")
        self.times.ask(data["asked"]["start"], "")
        self.moved(freeTimes={"version": "1"})
        self.assertEqual(self.answer(), {"zone": "America/Chicago"})
        self.assertEqual(self.asked(), [])  # It has not rested yet.
        QTest.qWait(REST + 80)
        self.answer()
        self.moved(freeTimes={"version": "2"})
        self.assertFalse(self.times.asking)
        self.answer()
        data["asked"]["out"] = []
        self.assertEqual(self.answer(data)["at"], str(data["asked"]["start"]))
        self.assertTrue(self.times.askedLine.startswith("Everyone’s free then"))
        # What is there stays when that fails.
        self.moved(freeTimes={"version": "3"})
        self.answer(error="The server is busy.")
        self.answer(error="The server is busy.")
        self.assertTrue(self.times.askedLine.startswith("Everyone’s free then"))
        self.times.stopAsking()
        self.moved(freeTimes={"version": "4"})
        self.assertNotIn("at=", "".join(self.asked()))

    def test_an_answer_for_a_time_no_longer_chosen_is_dropped(self):
        self.start()
        self.answer()
        self.times.ask(EVENING, "")
        QTest.qWait(REST + 80)
        self.times.ask(EVENING + 60000, "")
        self.answer()
        self.assertEqual(self.times.askedLine, "")
        self.assertTrue(self.times.asking)
        QTest.qWait(REST + 80)
        self.answer(error="The server is busy.")
        self.assertEqual((self.times.askedLine, self.times.asking), ("", False))

    def test_signing_out_forgets_everything(self):
        self.start()
        self.answer()
        self.times.ask(EVENING, "")
        self.p.reset()
        self.assertFalse(self.times.shown or self.times.asking)
        QTest.qWait(REST + 80)
        self.assertEqual(self.asked(), [])
        self.assertEqual((self.times.days, self.times.line), ([], {}))


if __name__ == "__main__":
    unittest.main()
