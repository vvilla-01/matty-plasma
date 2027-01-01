"""The list of whom an admin unlinked, and how one of them may set up streaming again."""

import os
import unittest
from datetime import datetime
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.extra_admin import Admin
from matty.streaming_blocks import PATH, row

if __package__:
    from .on_screen import OnScreen
else:
    from on_screen import OnScreen

OK = Qt.Key_Select
DORA, NILS, GONE = (name.ljust(26, "0") for name in ("dora", "nils", "gone"))
AT = int(datetime(2026, 10, 5, 12).timestamp() * 1000)
DAY = datetime(2026, 10, 5).strftime("%x")
BLOCKED = [
    dict(userId=DORA, username="dora", name="Dora Lind", at=AT, byUsername="mara", state="active"),
    dict(userId=NILS, username="nils", at=AT, byUsername="mara", state="deactivated"),
    dict(userId=GONE, at=AT, state="gone"),
]


def answer(*blocked):
    return {"on": True, "made": 3, "blocked": list(blocked)}


class Rows(unittest.TestCase):
    def test_words(self):
        rows = [row(entry) for entry in BLOCKED]
        self.assertEqual([r["name"] for r in rows], ["Dora Lind", "", ""])
        self.assertEqual([r["state"] for r in rows], ["", "Deactivated", "Account deleted"])
        self.assertEqual(rows[0]["about"], f"unlinked by @mara, {DAY}")
        self.assertEqual(rows[2]["about"], f"unlinked, {DAY}")
        self.assertEqual(row({"userId": DORA})["about"], "unlinked")

    def test_what_is_no_person(self):
        for odd in (None, [], {}, {"userId": "x&y=1"}, {"userId": 7}, {"userId": "a" * 25}):
            with self.subTest(odd):
                self.assertIsNone(row(odd))
        self.assertEqual(row({"userId": DORA, "at": 10**30, "username": 7})["about"], "unlinked")


class List(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Mock(my_id="me", token="example", base="https://local.invalid", demo=False)
        self.admin = Admin(self.api)
        self.blocks = self.admin.streamingBlocks

    def sent(self):
        return [call.args[:2] for call in self.api.request.call_args_list]

    def resolve(self, data, error="", status=200):
        self.api.request.call_args.args[2](data, error, status, {})

    def ids(self):
        return [person["id"] for person in self.blocks.people]

    def load(self, *blocked):
        self.blocks.load()
        self.resolve(answer(*blocked))

    def test_opening_the_page_reads_it(self):
        self.admin.openAdmin("")
        self.assertNotIn(("GET", PATH), self.sent())
        self.resolve({"id": "me", "roles": "system_user system_admin"})
        self.assertIn(("GET", PATH), self.sent())

    def test_nobody_else_and_not_for_one_account(self):
        self.admin.openAdmin("")
        self.resolve({"id": "me", "roles": "system_user"})
        self.admin.openAdmin(DORA)
        self.resolve({"id": "me", "roles": "system_admin"})
        self.assertNotIn(("GET", PATH), self.sent())

    def test_an_older_plugin_or_a_failure_shows_nothing(self):
        for data, error, status in (
            (None, "HTTP 404", 404),
            ({}, "", 200),
            ([], "", 200),
            (None, "Off", 0),
        ):
            with self.subTest(status=status, data=data):
                self.blocks.load()
                self.resolve(data, error, status)
                self.assertEqual((self.blocks.people, self.blocks.error), ([], ""))

    def test_allowing_one_again(self):
        self.load(*BLOCKED)
        gone = []
        self.blocks.allowed.connect(lambda: gone.append(self.ids()))
        self.blocks.allow("somebody-else")
        self.blocks.allow(DORA)
        self.blocks.allow(NILS)  # One at a time.
        self.assertEqual(self.sent()[1:], [("DELETE", f"{PATH}?userId={DORA}")])
        self.assertEqual(self.ids(), [DORA, NILS, GONE])
        self.resolve({"ok": True, "allowed": True})
        self.assertEqual(gone, [[NILS, GONE]])

    def test_a_refusal_stays_beside_the_list(self):
        self.load(*BLOCKED)
        made_anew = []
        self.blocks.peopleChanged.connect(lambda: made_anew.append(1))
        self.blocks.allow(DORA)
        self.resolve({"code": "store"}, "Try again in a moment.", 503)
        self.assertEqual((len(self.ids()), self.blocks.error), (3, "Try again in a moment."))
        self.assertEqual(made_anew, [])  # The button keeps the focus.
        self.blocks.allow(DORA)
        self.assertEqual(self.blocks.error, "")

    def test_another_account_or_a_refused_app_clears_it(self):
        self.load(*BLOCKED)
        self.blocks.allow(DORA)
        self.admin._reset_admin()
        self.assertEqual(self.blocks.people, [])
        self.resolve({"ok": True, "allowed": True})
        self.load(*BLOCKED)
        self.admin._watched_plugin = Mock(appBlocked=True, error="This server needs a verified Matty.")
        self.assertTrue(self.admin._update_blocked())
        self.assertEqual(self.blocks.people, [])


class Page(OnScreen, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def run_window(self, mode, blocked, probe):
        self.blocked, self.refusal, self.held = list(blocked), "", None

        def request(method, path, done, body=None, **_):
            data, error = {}, ""
            if path.endswith("/users/me"):
                data = {"id": "me", "roles": "system_admin"}
            elif path == PATH:
                data = answer(*self.blocked)
            elif path.startswith(PATH) and self.held is not None:
                self.held.append(lambda: done({"ok": True, "allowed": True}, "", 200, {}))
                return
            elif path.startswith(PATH) and self.refusal:
                error = self.refusal
            elif not path.startswith(PATH):
                error = "HTTP 404"
            done(data, error, 404 if error else 200, {})

        def start(win, client):
            self.win = win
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

    def flow(self, mode, key, ok):
        def probe():
            self.assertEqual(self.words("streamingBlockName"), "Dora Lind · @dora")
            self.assertEqual(self.words("streamingBlockAbout"), f"unlinked by @mara, {DAY}")
            self.until(key, "allowStreamingButton")
            self.refusal = "Try again in a moment."
            self.press(ok)
            self.assertEqual(self.words("streamingBlocksError"), "Try again in a moment.")
            self.assertEqual(self.focus(), "allowStreamingButton")
            self.refusal = ""
            self.press(ok)
            self.settle(lambda: self.words("streamingBlockName") == "@nils · Deactivated")
            self.assertIsNone(self.find("streamingBlocksError"))
            self.settle(lambda: self.focus() == "allowStreamingButton")
            self.press(ok)
            self.settle(lambda: not self.find("streamingBlock"))
            self.settle(lambda: self.focus() == "pluginSettingsOpenButton")

        self.run_window(mode, BLOCKED[:2], probe)

    def test_by_remote(self):
        self.flow("Bigscreen", Qt.Key_Down, OK)

    def test_by_keyboard(self):
        self.flow("Desktop", Qt.Key_Tab, Qt.Key_Space)

    def test_by_mouse(self):
        def probe():
            self.click("allowStreamingButton")
            self.settle(lambda: not self.find("streamingBlock"))

        self.run_window("Desktop", BLOCKED[2:], probe)

    def test_an_admin_who_went_on_is_left_alone(self):
        def field():
            item = self.win.activeFocusItem()
            return item.property("text") if item.metaObject().className().startswith("EntryField") else None

        def probe():
            self.held = []
            self.until(Qt.Key_Tab, "allowStreamingButton")
            self.press(Qt.Key_Space)
            for _ in range(10):
                if field() is not None:
                    break
                self.press(Qt.Key_Tab)
            QTest.keyClick(self.win, "n")
            self.held.pop()()
            self.settle(lambda: self.words("streamingBlockName") == "@nils · Deactivated")
            QTest.qWait(60)
            QTest.keyClick(self.win, "i")
            QTest.keyClick(self.win, Qt.Key_Space)
            self.assertEqual((field(), self.held), ("ni ", []))

        self.run_window("Desktop", BLOCKED[:2], probe)

    def test_the_button_of_somebody_else_keeps_the_focus(self):
        def probe():
            self.held = []
            self.until(Qt.Key_Down, "allowStreamingButton")
            self.press(OK, Qt.Key_Down, Qt.Key_Down)
            self.held.pop()()
            QTest.qWait(80)
            # The last of three, which is the second now.
            allow = "allowStreamingButton"
            self.on(allow)
            self.assertGreater(
                self.win.activeFocusItem().mapToScene(QPointF()).y(), self.box(allow).bottom()
            )

        self.run_window("Bigscreen", BLOCKED, probe)

    def test_nobody(self):
        self.run_window("Desktop", (), lambda: self.assertIsNone(self.find("streamingBlock")))


if __name__ == "__main__":
    unittest.main()
