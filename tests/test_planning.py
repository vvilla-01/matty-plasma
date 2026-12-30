"""Planning a stream, and changing one's own plan."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication

from matty import free_times
from matty.my_stream import SECRET
from matty.planning import keeps_title, sentence, usual_start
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

    def test_a_looked_up_title_stays_with_its_own_words(self):
        plan = {"title": "Arma co-op", "category": "game", "media": {"ref": "igdb:113112"}}
        self.assertEqual(keeps_title(plan, "Arma co-op", "game"), "igdb:113112")
        self.assertEqual(keeps_title(plan, "Chess", "game"), "")
        self.assertEqual(keeps_title(plan, "Arma co-op", "movie"), "")
        self.assertEqual(keeps_title({"title": "Chess"}, "Chess", ""), "")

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


if __name__ == "__main__":
    unittest.main()
