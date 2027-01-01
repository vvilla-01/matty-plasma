"""Everybody's streams for an admin: taking one over that was set up by hand, and another bearer token."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.extra_admin import Admin
from matty.stream_people import person, taken
from matty.streaming_blocks import PATH

if __package__:
    from .on_screen import OnScreen
else:
    from on_screen import OnScreen

OK = Qt.Key_Select
FIXTURES = Path(__file__).parent / "fixtures/plugin"
WATTS = "It is one of the 24/7 stream keys, so its token stays as it is."
SAID = """
(function all(item) {
    let words = ["sheetNote", "sheetHint", "pageNote", "pageHint", "pageReason"].includes(item.objectName) && item.visible ? [item.text] : []
    for (const child of item.children) words = words.concat(all(child))
    return words
})((function top(item) { return item.parent ? top(item.parent) : item })(ui.contentItem)).join("|")
"""
LONG = "Matty looks after @{}’s stream now. Nothing changes in their OBS."


def uid(name):
    return name.ljust(26, "0")


def entry(name, *, made=False, take=False, why="", ends="", state="active"):
    return dict(
        userId=uid(name),
        username=name,
        name=name.capitalize(),
        state=state,
        streamKey=f"tv-{name}",
        made=made,
        canTake=take,
        canReset=made,
        why=why,
        ends=ends,
    )


def everybody():
    return [
        entry("chief", why=WATTS),
        entry("dan", take=True),
        entry("dave", made=True),
        entry("grace", take=True),
    ]


def answer(people, blocked=()):
    return {"on": True, "made": 1, "blocked": list(blocked), "people": people}


class Words(unittest.TestCase):
    def test_the_answer_of_the_server(self):
        people = json.loads((FIXTURES / "admin-publish-keys.json").read_text())["people"]
        rows = [person(one | {"userId": uid(one["username"])}) for one in people]
        self.assertEqual(
            [(r["username"], r["stream"], r["made"], r["canTake"], r["canReset"]) for r in rows],
            [
                ("bob", "tv-gone", False, True, False),
                ("boss", "tv-boss-two", False, True, False),
                ("chief", "tv-allday", False, False, False),
                ("dan", "tv-dan", False, True, False),
                ("dave", "tv-dave", True, False, True),
            ],
        )
        self.assertEqual([r["why"] for r in rows], ["", "", WATTS, "", ""])
        self.assertEqual([r["ends"] for r in rows], ["", "tv-boss", "", "", ""])

    def test_what_is_no_stream(self):
        for odd in (None, [], {}, {"userId": "x&y"}, {"userId": uid("dan")}, {"streamKey": "tv-dan"}):
            with self.subTest(odd):
                self.assertIsNone(person(odd))
        # A button is there only for a plain yes.
        odd = person(
            {"userId": uid("dan"), "streamKey": "tv-dan", "canTake": "no", "canReset": 1, "state": 5}
        )
        self.assertEqual((odd["canTake"], odd["canReset"], odd["state"]), (False, False, ""))

    def test_what_taking_over_came_to(self):
        fixture = json.loads((FIXTURES / "admin-publish-keys-taken.json").read_text())
        reason = fixture["failed"][0]["error"]
        dan = person(entry("dan", take=True))
        self.assertEqual(
            taken(fixture, None, "Matty"),
            ("Matty took over 1 stream. Nothing changes in anybody’s OBS.", f"@bob: {reason}"),
        )
        self.assertEqual(
            taken({"taken": 2, "failed": []}, None, "TV"),
            ("TV took over 2 streams. Nothing changes in anybody’s OBS.", ""),
        )
        self.assertEqual(taken({"taken": 1, "failed": []}, dan, "Matty"), (LONG.format("dan"), ""))
        self.assertEqual(taken(fixture | {"taken": 0}, dan, "Matty"), ("", reason))
        self.assertEqual(
            taken({"taken": 1}, person(entry("dan", take=True, ends="dan-x7k2m")), "Matty"),
            ("Matty looks after @dan’s stream now. Their other one, dan-x7k2m, no longer works.", ""),
        )
        self.assertEqual(
            taken({"taken": "7", "failed": 3}, None, "Matty"), ("There was no stream to take over.", "")
        )


class List(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Mock(my_id="me", token="example", base="https://local.invalid", demo=False)
        self.admin = Admin(self.api)
        self.people = self.admin.streamPeople
        self.admin.streamingBlocks.load()
        self.resolve(answer(everybody()))
        self.api.request.reset_mock()

    def sent(self):
        return [(*call.args[:2], call.args[3]) for call in self.api.request.call_args_list]

    def resolve(self, data, error="", status=200):
        self.api.request.call_args.args[2](data, error, status, {})

    def said(self):
        return self.people.note, self.people.error, self.people.busy

    def test_an_older_plugin_shows_nobody(self):
        self.assertEqual((len(self.people.people), self.people.takeable), (4, 2))
        self.admin.streamingBlocks.load()
        self.resolve({"on": True, "made": 0, "blocked": []})
        self.assertEqual((self.people.people, self.people.takeable), ([], 0))

    def test_taking_one_over(self):
        self.people.takeOver(uid("dave"), "Matty")  # Looked after already.
        self.people.takeOver(uid("chief"), "Matty")  # Round the clock.
        self.people.takeOver("somebody-else", "Matty")
        self.assertEqual(self.sent(), [])
        self.people.takeOver(uid("dan"), "Matty")
        self.people.takeOver(uid("grace"), "Matty")  # One at a time.
        self.people.resetToken(uid("dave"), "Matty")
        self.assertEqual(self.sent(), [("POST", f"{PATH}/take-over", {"userId": uid("dan")})])
        self.assertEqual(self.said(), ("", "", True))
        self.resolve({"ok": True, "taken": 1, "failed": []})
        self.assertEqual(self.said(), ("", "", True))  # Not before the list says so too.
        self.assertEqual(self.sent()[1:], [("GET", PATH, None)])
        people = everybody()
        people[1] = entry("dan", made=True)
        self.resolve(answer(people))
        self.assertEqual(self.said(), (LONG.format("dan"), "", False))
        self.assertEqual(self.people.takeable, 1)

    def test_taking_everybody_over(self):
        self.people.takeOver("", "Matty")
        self.assertEqual(self.sent(), [("POST", f"{PATH}/take-over", {"all": True})])
        self.resolve({"ok": True, "taken": 1, "failed": [{"username": "grace", "error": "It is gone."}]})
        self.resolve(None, "HTTP 502", 502)
        # What was there stays where the list can't be read again.
        self.assertEqual(len(self.people.people), 4)
        note = "Matty took over 1 stream. Nothing changes in anybody’s OBS."
        self.assertEqual(self.said(), (note, "@grace: It is gone.", False))

    def test_another_token(self):
        self.people.resetToken(uid("dan"), "Matty")  # Set up by hand.
        self.people.resetToken("", "Matty")
        self.assertEqual(self.sent(), [])
        self.people.resetToken(uid("dave"), "Matty")
        self.assertEqual(self.sent(), [("POST", f"{PATH}/reset", {"userId": uid("dave")})])
        self.resolve({"ok": True, "told": True})
        self.resolve(answer(everybody()))
        words = "@dave has a new bearer token. Matty tells them to put it into OBS."
        self.assertEqual(self.said(), (words, "", False))
        self.people.resetToken(uid("dave"), "Matty")
        self.resolve({"ok": True, "told": False})
        self.resolve(answer(everybody()))
        self.assertIn("so Matty can’t tell them until they set up streaming again", self.people.note)
        self.people.resetToken(uid("dave"), "Matty")
        self.resolve({"code": "busy"}, "Try again in a moment.", 503)
        self.resolve(answer(everybody()))
        self.assertEqual(self.said(), ("", "Try again in a moment.", False))
        self.people.refresh()
        self.assertEqual(self.said(), ("", "", False))

    def test_who_loses_another_stream_is_not_taken_over_with_everybody(self):
        self.admin.streamingBlocks.load()
        self.resolve(answer([entry("dan", take=True, ends="dan-x7k2m"), entry("grace", take=True)]))
        self.assertEqual(self.people.takeable, 1)
        self.admin.streamingBlocks.load()
        self.resolve(answer([entry("dan", take=True, ends="dan-x7k2m")]))
        self.api.request.reset_mock()
        self.people.takeOver("", "Matty")
        self.assertEqual(self.sent(), [])
        self.people.takeOver(uid("dan"), "Matty")
        self.assertEqual(self.sent(), [("POST", f"{PATH}/take-over", {"userId": uid("dan")})])

    def test_what_was_said_is_a_notice_once_the_list_is_gone(self):
        notices = []
        self.admin.notice.connect(notices.append)
        self.people.resetToken(uid("dave"), "Matty")
        self.resolve({"code": "off"}, "Enter Broadcast Box’s admin token first.", 503)
        self.assertEqual(notices, [])
        self.resolve({"on": False, "made": 1, "blocked": [], "people": []})
        self.assertEqual(notices, ["Enter Broadcast Box’s admin token first."])
        self.assertFalse(self.people.busy)

    def test_another_account_ends_it(self):
        self.people.takeOver(uid("dan"), "Matty")
        self.admin._reset_admin()
        self.assertEqual((self.people.people, self.said()), ([], ("", "", False)))
        self.resolve({"ok": True, "taken": 1, "failed": []})
        self.assertEqual((len(self.sent()), self.said()), (1, ("", "", False)))


class Page(OnScreen, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def server(self, method, path, body):
        if path.endswith("/users/me"):
            return {"id": "me", "roles": "system_admin"}, ""
        if not path.startswith(PATH):
            return {}, "HTTP 404"
        if method == "POST":
            self.asked.append((path.removeprefix(PATH), body))
            if self.refusal:
                return {}, self.refusal
            if path.endswith("take-over"):
                chosen = [
                    i
                    for i, one in enumerate(self.people)
                    if one["canTake"] and body.get("userId") in (None, one["userId"])
                ]
                for i in chosen:
                    self.people[i] = entry(self.people[i]["username"], made=True)
                return {"ok": True, "taken": len(chosen), "failed": []}, ""
            return {"ok": True, "told": True}, ""
        return answer(self.people), ""

    def run_window(self, mode, people, probe, late=0):
        """[late]: how many ms the server takes. With none it answers before the question has faded."""
        self.people, self.asked, self.refusal, self.held = people, [], "", None

        def request(method, path, done, body=None, **_):
            data, error = self.server(method, path, body)

            def reply():
                done(data, error, 404 if error else 200, {})

            if method == "POST" and self.held is not None:
                self.held.append(reply)
            elif late and path.startswith(PATH):
                QTimer.singleShot(late, reply)
            else:
                reply()

        def start(win, client):
            self.win, self.client = win, client
            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            client.extras.api = Mock(my_id="me", token="t", base="b", demo=False, request=request)
            QTest.qWait(150)
            client.extras.openAdmin("")
            self.settle(lambda: self.find("pluginSettingsOpen"))
            QTest.qWait(250)
            probe()

        self.assertEqual(_window(self.app, Config(), mode, probe=start), 0)

    def ask(self, ok):
        """The question is open, and OK on its first button does nothing."""
        self.settle(lambda: self.find("streamQuestionReason"))
        QTest.qWait(250)
        self.assertEqual(self.asked, self.before)
        return self.words("streamQuestionReason")

    def shown(self, words):
        # The page below has a place for such words too.
        self.settle(lambda: words in self.qml(SAID))

    def flow(self, mode, forward, onward, ok, row, late=0):
        """[row]: what has the focus on somebody's row."""

        def probe():
            self.before = []
            self.until(forward, "streamPeopleOpenButton")
            self.press(ok)
            self.settle(lambda: self.find("takeAll"))
            QTest.qWait(250)
            self.until(forward, row("takeAll"))
            self.on(row("takeAll"))

            # Refused the first time, and nothing is lost by it.
            self.press(forward)
            self.until(forward, row("stream-dan"))
            self.on(row("stream-dan"))
            self.refusal = "Try again in a moment."
            self.press(ok)
            words = self.ask(ok)
            self.assertIn("@dan can look at it", words)
            self.assertIn("nothing changes in their OBS", words)
            self.press(ok)  # Cancel has the focus first.
            QTest.qWait(250)
            self.assertEqual(self.asked, [])
            self.on(row("stream-dan"))
            self.press(ok)
            self.ask(ok)
            self.press(onward, ok)
            self.shown("Try again in a moment.")
            self.settle(lambda: not self.find("streamQuestionReason"))
            self.assertEqual(self.asked, [("/take-over", {"userId": uid("dan")})])
            self.on(row("stream-dan"))

            self.refusal, self.before = "", list(self.asked)
            self.press(ok)
            self.ask(ok)
            self.press(onward, ok)
            self.shown(LONG.format("dan"))
            self.settle(lambda: not self.find("takeAll"))  # One is left, and has a button.
            # The row was made anew, and is still the same person's.
            self.on(row("stream-dan"))

            self.before = list(self.asked)
            self.press(ok)
            self.assertIn("the one in their OBS stops working", self.ask(ok))
            self.press(onward, ok)
            self.shown("@dan has a new bearer token. Matty tells them to put it into OBS.")
            self.assertEqual(self.asked[-1], ("/reset", {"userId": uid("dan")}))
            self.on(row("stream-dan"))

        self.run_window(mode, everybody(), probe, late)

    def test_by_remote(self):
        self.flow("Bigscreen", Qt.Key_Down, Qt.Key_Right, OK, lambda name: name)

    def test_by_remote_with_a_slow_server(self):
        self.flow("Bigscreen", Qt.Key_Down, Qt.Key_Right, OK, lambda name: name, late=120)

    def test_by_keyboard(self):
        self.flow("Desktop", Qt.Key_Tab, Qt.Key_Tab, Qt.Key_Space, lambda name: name + "Button")

    def test_everybody_at_once(self):
        for mode, forward, onward, ok in (
            ("Bigscreen", Qt.Key_Down, Qt.Key_Right, OK),
            ("Desktop", Qt.Key_Tab, Qt.Key_Tab, Qt.Key_Space),
        ):
            with self.subTest(mode):
                tail = "" if mode == "Bigscreen" else "Button"

                def probe(tail=tail, forward=forward, onward=onward, ok=ok):
                    self.before = []
                    self.until(forward, "streamPeopleOpenButton")
                    self.press(ok)
                    self.settle(lambda: self.find("takeAll"))
                    QTest.qWait(250)
                    self.until(forward, "takeAll" + tail)
                    self.press(ok)
                    self.assertIn("anybody’s OBS", self.ask(ok))
                    self.press(onward, ok)
                    self.shown("Matty took over 2 streams. Nothing changes in anybody’s OBS.")
                    self.assertEqual(self.asked, [("/take-over", {"all": True})])
                    # The button is gone, and the focus is on somebody.
                    self.settle(lambda: self.focus().startswith("stream-"))

                self.run_window(mode, everybody(), probe)

    def test_what_can_only_be_read(self):
        def probe():
            self.until(Qt.Key_Down, "streamPeopleOpenButton")
            self.press(OK)
            self.settle(lambda: self.find("stream-chief"))
            QTest.qWait(250)
            # A remote comes there to read it, and OK does nothing.
            self.until(Qt.Key_Down, "stream-chief")
            self.on("stream-chief")
            self.assertEqual(
                self.find("stream-chief").property("about"), f"tv-chief · Token set up by hand. {WATTS}"
            )
            self.press(OK)
            QTest.qWait(150)
            self.assertIsNone(self.find("streamQuestionReason"))

        self.run_window("Bigscreen", everybody(), probe)

    def test_a_long_list_by_remote(self):
        # Seven, as on a server whose admin gave them all out by hand, and more than fit twice.
        # Late, or after the question has faded, the row that was made anew is still in view.
        for count, late, stops in ((14, 0, (13,)), (14, 120, (6, 13)), (7, 120, (4, 6)), (7, 500, (4, 6))):
            for stop in stops:
                with self.subTest(count=count, late=late, stop=stop):
                    self.long_list("Bigscreen", count, late, stop)

    def test_a_long_list_by_mouse(self):
        for stop in (9, 13):
            with self.subTest(stop=stop):
                self.long_list("Desktop", 14, 120, stop)

    def long_list(self, mode, count, late, stop):
        who = f"person{stop:02}"
        desk = mode == "Desktop"
        row = f"stream-{who}Button" if desk else f"stream-{who}"

        def take():
            self.press(Qt.Key_Space if desk else OK)
            self.settle(lambda: self.find("streamQuestionReason"))
            QTest.qWait(250)
            self.press(*((Qt.Key_Tab, Qt.Key_Space) if desk else (Qt.Key_Right, OK)))

        def probe():
            forward = Qt.Key_Tab if desk else Qt.Key_Down
            self.settle(lambda: self.find("streamPeopleOpenButton"))
            QTest.qWait(100)
            self.until(forward, "streamPeopleOpenButton")
            self.press(Qt.Key_Space if desk else OK)
            self.settle(lambda: self.find("takeAll"))
            QTest.qWait(250)
            self.until(forward, "takeAllButton" if desk else "takeAll")
            self.until(forward, row)
            if desk:
                self.click(row)
                self.settle(lambda: self.find("streamQuestionReason"))
                QTest.qWait(250)
                self.press(Qt.Key_Tab, Qt.Key_Space)
            else:
                take()
            self.shown(LONG.format(who))
            QTest.qWait(300)
            self.on(row)
            # And what is said below takes nothing from it.
            take()
            self.shown(f"@{who} has a new bearer token. Matty tells them to put it into OBS.")
            QTest.qWait(300)
            self.on(row)

        self.run_window(mode, [entry(f"person{n:02}", take=True) for n in range(count)], probe, late)

    def test_another_stream_that_ends_is_named_first(self):
        def probe():
            self.until(Qt.Key_Down, "streamPeopleOpenButton")
            self.press(OK)
            self.settle(lambda: self.find("stream-dan"))
            QTest.qWait(250)
            self.assertIsNone(self.find("takeAll"))
            self.until(Qt.Key_Down, "stream-dan")
            self.assertEqual(
                self.find("stream-dan").property("about"),
                "tv-dan · Token set up by hand. Taking it over ends their other stream, dan-x7k2m.",
            )
            self.press(OK)
            self.settle(lambda: self.find("streamQuestionReason"))
            words = self.words("streamQuestionReason")
            self.assertIn("Their other stream, dan-x7k2m, ends: its token stops working.", words)
            self.assertNotIn("nothing changes", words)

        people = [entry("dan", take=True, ends="dan-x7k2m"), entry("grace", take=True)]
        self.run_window("Bigscreen", people, probe)

    def test_a_refusal_that_takes_the_list_with_it_is_still_said(self):
        for mode in ("Bigscreen", "Desktop"):
            with self.subTest(mode):

                def probe(tail="" if mode == "Bigscreen" else "Button"):
                    said = []
                    self.client.extras.notice.connect(said.append)
                    self.click("streamPeopleOpenButton")
                    self.settle(lambda: self.find("stream-dave" + tail))
                    QTest.qWait(250)
                    self.until(Qt.Key_Tab, "stream-dave" + tail)
                    self.click("stream-dave" + tail)
                    self.settle(lambda: self.find("streamQuestionReason"))
                    QTest.qWait(250)
                    self.refusal, self.people = "Enter Broadcast Box’s admin token first.", []
                    self.press(*((Qt.Key_Right, OK) if mode == "Bigscreen" else (Qt.Key_Tab, Qt.Key_Space)))
                    self.settle(lambda: said == [self.refusal])
                    self.settle(lambda: not self.find("stream-dave" + tail))

                self.run_window(mode, everybody(), probe, 120)

    def test_an_admin_who_left_the_page(self):
        def probe():
            self.held = []
            self.click("streamPeopleOpenButton")
            self.settle(lambda: self.find("stream-danButton"))
            QTest.qWait(250)
            self.click("stream-danButton")
            self.settle(lambda: self.find("streamQuestionReason"))
            QTest.qWait(250)
            self.press(Qt.Key_Tab, Qt.Key_Space)
            self.settle(lambda: len(self.held) == 1)
            self.client.extras.closeViews.emit()
            self.settle(lambda: not self.find("stream-dan"))
            self.held.pop()()
            QTest.qWait(100)
            self.assertIsNone(self.find("stream-danName"))

        self.run_window("Desktop", everybody(), probe)

    def test_nobody(self):
        self.run_window("Desktop", [], lambda: self.assertIsNone(self.find("streamPeopleOpen")))


if __name__ == "__main__":
    unittest.main()
