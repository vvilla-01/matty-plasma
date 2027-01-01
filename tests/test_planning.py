"""Planning a stream, and changing one's own plan."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication

from matty import free_times
from matty.my_stream import SECRET
from matty.planning import away, company, looked_up, posted, sentence, usual_start
from matty.plugin import PLANS, Plugin

if __package__:
    from .test_plugin import Site, fixture
else:
    from test_plugin import Site, fixture

PLAN = "00000000000000d4"
SOON = datetime.now().replace(minute=30, second=0, microsecond=0) + timedelta(days=2)


def ms(moment):
    return int(moment.timestamp() * 1000)


class Sheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        before = QLocale()
        self.addCleanup(QLocale.setDefault, before)
        QLocale.setDefault(QLocale("en_GB"))
        self.enterContext(patch.object(free_times, "device_zone", lambda: "Europe/London"))
        self.api = Site()
        self.p = Plugin(self.api)
        self.addCleanup(self.p.reset)
        self.plan = self.p.planning
        self.saves = []
        self.plan.saved.connect(lambda: self.saves.append(1))

    def start(self, me="u-dave", **changes):
        self.api.my_id = me
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), **({"access": "linked"} | changes)))
        snapshot = fixture("snapshot")
        snapshot["schedule"][0] |= {
            "startsAt": ms(SOON),
            "media": {"ref": "igdb:113112", "kind": "game", "title": "Arma 3"},
        }
        self.api.resolve("/streams", snapshot, etag='"s"')
        self.p.panelVisible(True)
        self.p.selectSection(PLANS)
        self.api.calls.clear()

    def sent(self, path):
        method, _, body, *_ = self.api.resolve(path, {})
        self.assertEqual(method, "POST")
        return body

    def test_this_evening_or_the_next(self):
        evening = datetime(2026, 1, 2, 20)
        for now, start in (
            (datetime(2026, 1, 2, 9, 12), evening),
            (datetime(2026, 1, 2, 19, 30), evening),
            (datetime(2026, 1, 2, 19, 31), evening + timedelta(days=1)),
            (datetime(2026, 1, 2, 23), evening + timedelta(days=1)),
        ):
            self.assertEqual(usual_start(now), start)

    def test_the_servers_words_become_a_sentence(self):
        self.assertEqual(sentence("that is too far ahead"), "That is too far ahead.")
        self.assertEqual(sentence("Try again shortly."), "Try again shortly.")
        self.assertEqual((sentence(""), sentence(None)), ("", ""))

    def test_a_new_plan(self):
        self.start()
        self.plan.new(ms(SOON))
        self.assertTrue(self.plan.shown)
        self.assertEqual((self.plan.ident, self.plan.title, self.plan.category), ("", "", ""))
        self.assertEqual(self.plan.time, SOON.strftime("%H:%M"))
        self.plan.setTime("21:15")
        self.plan.setDay((SOON + timedelta(days=1)).date().isoformat())
        self.assertEqual(self.plan.timeText, "21:15")
        self.plan.save("  Arma   co-op ", "game")
        self.assertTrue(self.plan.busy)
        self.plan.save("Again", "")
        start = (SOON + timedelta(days=1)).replace(hour=21, minute=15)
        self.assertEqual(
            self.sent("/schedule"), {"title": "Arma co-op", "category": "game", "startsAt": ms(start)}
        )
        self.assertEqual(self.saves, [1])
        self.assertIn("/streams", [call[1] for call in self.api.calls])

    def test_a_time_beyond_the_sheet_is_not_sent(self):
        self.start()
        self.plan.new(0)
        self.assertGreater(self.plan.start, ms(datetime.now()))
        for title, day, problem in (
            ("", SOON, "Say what you are streaming."),
            ("x" * 81, SOON, "A title can have 80 characters."),
            ("0f8fad5b-d9cb-469f-a165-70867728950e", SOON, SECRET),
            ("Arma", datetime.now() - timedelta(days=1), "Pick a time in the future."),
        ):
            self.plan.setDay(day.date().isoformat())
            self.plan.save(title, "")
            self.assertEqual(self.plan.problem, problem)
        self.assertEqual([call[1] for call in self.api.calls if "schedule" in call[1]], [])

    def test_changing_ones_own_plan(self):
        self.start()
        self.plan.change(PLAN)
        self.assertEqual(
            (self.plan.ident, self.plan.title, self.plan.category), (PLAN, "Arma co-op", "game")
        )
        self.assertEqual(self.plan.start, ms(SOON))
        self.plan.setTime("22:00")
        self.plan.save("Arma co-op", "game")
        self.assertEqual(
            self.sent("/schedule/edit"),
            {
                "id": PLAN,
                "title": "Arma co-op",
                "category": "game",
                "startsAt": ms(SOON.replace(hour=22, minute=0)),
                "media": "igdb:113112",
            },
        )

    def test_a_plan_that_has_started_keeps_its_time(self):
        self.start()
        started = ms(datetime.now()) - 61234
        self.p._snapshot["schedule"][0]["startsAt"] = started
        self.plan.change(PLAN)
        self.plan.save("Arma co-op, part two", "game")
        self.assertEqual(self.sent("/schedule/edit")["startsAt"], started)
        self.plan.change(PLAN)
        self.plan.take(started - 60000)
        self.plan.save("Arma co-op", "game")
        self.assertEqual(self.plan.problem, "Pick a time in the future.")

    def test_a_looked_up_title_stays_with_its_kind_until_it_is_let_go(self):
        self.start()
        for title, category, kept in (
            ("Game night: Arma", "game", "igdb:113112"),
            ("Arma co-op", "movie", None),
            ("Arma co-op", "", None),
        ):
            self.plan.change(PLAN)
            self.assertEqual(self.plan.linked, "Arma 3")
            self.plan.save(title, category)
            self.assertEqual(self.sent("/schedule/edit").get("media"), kept)
        self.plan.change(PLAN)
        self.plan.unlink()
        self.assertEqual((self.plan.linked, self.plan.title), ("", "Arma co-op"))
        self.plan.save("Arma co-op", "game")
        self.assertNotIn("media", self.sent("/schedule/edit"))

    def test_how_a_looked_up_title_is_named(self):
        media = {"ref": "tmdb:movie:949", "title": "Heat", "year": "1995"}
        for plan, named in (
            ({"title": "Movie night", "media": media}, ("tmdb:movie:949", "Heat · 1995")),
            ({"title": "Movie night", "media": {"ref": "tmdb:tv:1"}}, ("tmdb:tv:1", "Movie night")),
            ({"title": "Movie night", "media": media | {"ref": "../../me"}}, ("", "")),
            ({"title": "Movie night"}, ("", "")),
        ):
            self.assertEqual(looked_up(plan), named)

    def test_only_ones_own_plan_can_be_changed(self):
        self.start(me="u-bob")
        self.plan.change(PLAN)
        self.assertFalse(self.plan.shown)

    def test_a_member_who_is_not_linked_cannot_plan(self):
        self.start(access="letIn", can=["watch", "join"])
        self.plan.new(0)
        self.assertFalse(self.plan.shown or self.p.canPlan)

    def test_a_refusal_stays_in_the_sheet(self):
        self.start()
        self.plan.new(ms(SOON))
        self.plan.save("Arma", "")
        self.api.resolve("/schedule", None, "you already have three planned; remove one first", 400)
        self.assertEqual(self.plan.problem, "You already have three planned; remove one first.")
        self.assertTrue(self.plan.shown)
        self.assertFalse(self.plan.busy or self.saves)
        self.plan.setTime("22:00")
        self.assertEqual(self.plan.problem, "")

    def test_an_answer_after_the_sheet_is_closed_is_dropped(self):
        self.start()
        self.plan.new(ms(SOON))
        self.plan.save("Arma", "")
        self.plan.hide()
        self.api.resolve("/schedule", {})
        self.assertEqual(self.saves, [])

    def test_the_free_times_are_asked_about_the_plan_that_moves(self):
        self.start()
        with patch.object(self.p.freeTimes, "_rest") as rest:
            self.plan.change(PLAN)
            self.plan.take(ms(SOON) + 3600000)
            self.assertEqual(self.p.freeTimes._wanted, (ms(SOON) + 3600000, PLAN))
            self.assertEqual(rest.start.call_count, 2)
            self.plan.hide()
        self.assertFalse(self.p.freeTimes.asking)


LONDON = ZoneInfo("Europe/London")
NOON = int(datetime(2027, 1, 1, 12, tzinfo=LONDON).timestamp() * 1000)
MINUTE = 60_000
HOUR = 60 * MINUTE
DAY = 24 * HOUR


class Posted(unittest.TestCase):
    """What the card of a plan says in a chat. Android's PlanLogicTest has the same cases."""

    def setUp(self):
        before = QLocale()
        self.addCleanup(QLocale.setDefault, before)
        QLocale.setDefault(QLocale("en_GB"))

    def card(self, start, snapshot, me="u-me"):
        return posted(PLAN, start, snapshot, me, NOON, LONDON)

    def plan(self, start, host="u-dave", joined=(), **more):
        people = [{"userId": uid, "who": uid[2:].title()} for uid in joined]
        return {
            "id": PLAN,
            "title": "Arma",
            "startsAt": start,
            "userId": host,
            "who": "Dave",
            "joined": people,
        } | more

    def snapshot(self, *plans, live=()):
        return {"schedule": list(plans), "people": {uid: {"live": "h-" + uid} for uid in live}}

    def test_a_date_says_how_far_off_it_is(self):
        for start, words in (
            (-HOUR, "due now"),
            (20_000, "due now"),
            (40 * MINUTE, "in 40 min"),
            (HOUR, "in 1 hour"),
            (11 * HOUR, "in 11 hours"),
            # After midnight, and still soon enough to be counted in hours.
            (12 * HOUR + 30 * MINUTE, "tomorrow"),
            (33 * HOUR, "tomorrow"),
            (2 * DAY + 13 * HOUR, "in 3 days"),
        ):
            with self.subTest(words):
                self.assertEqual(away(NOON + start, NOON, LONDON), words)
        late = NOON + 11 * HOUR
        self.assertEqual(away(late + 239 * MINUTE, late, LONDON), "in 4 hours")
        self.assertEqual(away(late + 240 * MINUTE, late, LONDON), "tomorrow")

    def test_who_is_in_beside_the_host(self):
        people = ["Bob", "Erin", "Cat", "Dan"]
        self.assertEqual(company([]), "")
        self.assertEqual(company(people[:1]), "with Bob")
        self.assertEqual(company(people[:2]), "with Bob and Erin")
        self.assertEqual(company(people), "with Bob and 3 others")
        self.assertEqual(company(people, 4), "with Bob, Erin, Cat and Dan")
        self.assertEqual(company([*people, "Eve"], 4), "with Bob, Erin, Cat and 2 others")

    def test_a_posted_plan_says_how_it_stands(self):
        self.assertEqual(self.card(NOON, {})["state"], "waiting")
        self.assertEqual(self.card(NOON, {})["say"], "Loading…")
        # The start as it now is, not as the post has it.
        upcoming = self.card(NOON - 5 * DAY, self.snapshot(self.plan(NOON + HOUR), live=["u-dave"]))
        self.assertEqual(upcoming["state"], "upcoming")
        self.assertEqual(upcoming["line"], "Fri 1 Jan, 13:00 · in 1 hour")
        self.assertFalse(upcoming["watch"], "On the air tonight says nothing of tomorrow's.")
        self.assertEqual(self.card(NOON, self.snapshot(self.plan(NOON - 1)))["state"], "due")
        live = self.card(NOON, self.snapshot(self.plan(NOON), live=["u-dave"]))
        self.assertEqual(live["state"], "live")
        self.assertEqual(live["watch"], {"handle": "h-u-dave", "name": "Dave"})
        self.assertEqual(live["line"], "Fri 1 Jan, 12:00 · live now")
        # Off the list: past its three hours it has been, before that somebody took it down.
        gone = self.card(NOON - 3 * HOUR, self.snapshot())
        self.assertEqual(gone, {"state": "ended", "say": "This stream has been and gone."})
        gone = self.card(NOON - 3 * HOUR + 1, self.snapshot())
        self.assertEqual(gone, {"state": "cancelled", "say": "This plan was cancelled."})

    def test_the_hosts_stream_comes_first_then_whoever_is_in_and_on(self):
        plan = self.plan(NOON, joined=["u-quiet", "u-bob", "u-cat"])
        self.assertEqual(
            self.card(NOON, self.snapshot(plan, live=["u-dave", "u-bob"]))["watch"]["name"], "Dave"
        )
        self.assertEqual(
            self.card(NOON, self.snapshot(plan, live=["u-cat", "u-bob"]))["watch"]["name"], "Bob"
        )
        self.assertFalse(self.card(NOON, self.snapshot(self.plan(NOON, host=""), live=[""]))["watch"])

    def test_whose_plan_it_is_and_who_is_in(self):
        snapshot = self.snapshot(self.plan(NOON, joined=["u-bob"], full=True))
        seen = {me: self.card(NOON, snapshot, me) for me in ("u-dave", "u-bob", "u-me", "")}
        self.assertEqual(
            {me: (s["mine"], s["attending"]) for me, s in seen.items()},
            {"u-dave": (True, False), "u-bob": (False, True), "u-me": (False, False), "": (False, False)},
        )
        self.assertTrue(seen["u-me"]["full"])
        self.assertEqual(
            seen["u-me"]["people"], [{"id": "u-dave", "name": "Dave"}, {"id": "u-bob", "name": "Bob"}]
        )

    def test_what_was_looked_up_is_told(self):
        media = dict(
            ref="tmdb:movie:949",
            kind="movie",
            title="Heat",
            year="1995",
            overview="A thief\nand a cop.",
            facts="Crime · 2h 50m",
            source="TMDB",
            link="",
        )
        told = self.card(
            NOON, self.snapshot(self.plan(NOON, title="Movie night", category="movie", media=media))
        )
        self.assertEqual(
            {key: told[key] for key in ("ref", "category", "kind", "about", "facts", "overview", "source")},
            dict(
                ref="tmdb:movie:949",
                category="movie",
                kind="Movie · 1995",
                about="Heat",
                facts="Crime · 2h 50m",
                overview="A thief and a cop.",
                source="TMDB",
            ),
        )
        # Nothing is said twice.
        self.assertFalse(
            self.card(NOON, self.snapshot(self.plan(NOON, title="heat", media=media)))["about"]
        )
        plain = self.card(NOON, self.snapshot(self.plan(NOON, category="game")))
        self.assertEqual((plain["ref"], plain["kind"], plain["overview"]), ("", "Game", ""))

    def test_strange_answers_are_no_trouble(self):
        for plan in (
            None,
            "x",
            {},
            {"id": PLAN},
            {"id": PLAN, "startsAt": "soon"},
            {"id": PLAN, "startsAt": 1e30},
        ):
            with self.subTest(plan):
                self.assertEqual(self.card(NOON, {"schedule": [plan], "people": []})["state"], "cancelled")
        for schedule in (None, 5, {}):
            self.assertEqual(self.card(NOON, {"schedule": schedule, "x": 1})["state"], "cancelled")
        odd = self.plan(NOON, title=None, category=[], joined="x", who=7, media=[], full="yes")
        told = self.card(NOON, {"schedule": [odd], "people": {"u-dave": {"live": 5}}})
        self.assertEqual(
            (told["title"], told["category"], told["full"], told["watch"]), ("Untitled", "", False, {})
        )
        odd = self.plan(NOON, media={"ref": "../etc", "kind": ["movie"], "title": 5, "overview": {}})
        told = self.card(NOON, {"schedule": [odd], "people": None})
        self.assertEqual((told["ref"], told["kind"], told["overview"]), ("", "", ""))


if __name__ == "__main__":
    unittest.main()
