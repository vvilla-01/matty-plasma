"""Matty Plugin's settings page: what is shown, what is sent and what is kept back."""

import copy
import json
import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject, Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_plugin import fixture

from matty.__main__ import _window
from matty.config import Config
from matty.extra_admin import Admin
from matty.plugin_settings import BASE, PATH, parse


class Requests:
    def __init__(self, admin):
        self.calls = []
        admin._request = lambda method, path, done, body=None, **_: self.calls.append(
            (method, path, body, done)
        )

    def answer(self, method, data, error="", status=200, where=PATH):
        sent, path, body, done = self.calls.pop(0)
        assert (sent, path) == (method, where), (sent, path)
        done(data, error, status, {})
        return body


def form(**changes):
    data = copy.deepcopy(fixture("admin-settings-form"))
    for section in data["sections"]:
        for item in section["settings"]:
            if item["key"] in changes:
                item["value"] = changes[item["key"]]
    if changes:
        data["revision"] = "f" * 32
    return data


class PluginSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.admin = Admin(Mock(my_id="me", token="example", base="https://local.invalid", demo=False))
        self.admin._is_admin = True
        self.page = self.admin.pluginSettings
        self.requests = Requests(self.admin)
        self.notices = []
        self.admin.notice.connect(self.notices.append)

    def load(self):
        self.page.open()
        self.requests.answer("GET", form())

    def item(self, key):
        return self.page._find(key)

    def test_reads_every_kind_of_setting_and_no_password(self):
        self.load()
        self.assertEqual([s["key"] for s in self.page.sections], ["origin", "access", "appcheck", "ntfy"])
        self.page.show("origin")
        self.assertEqual(self.item("PollIntervalSeconds")["value"], "10")
        secret = self.item("BasicAuthPassword")
        self.assertTrue(secret["secret"] and secret["saved"])
        self.assertEqual(secret["value"], "")
        self.assertNotIn("**", json.dumps(self.page.items))
        self.page.show("access")
        self.assertEqual(self.page.info["section"]["console"], ["Let in without a token"])

    def test_a_password_the_server_should_not_send_is_dropped(self):
        data = form(BasicAuthPassword="leaked")
        self.assertNotIn("leaked", json.dumps(parse(data)[1]))

    def test_unknown_types_and_other_shapes(self):
        data = form(PollIntervalSeconds="ten")
        data["sections"][0]["settings"][0]["type"] = "colour wheel"
        self.assertEqual([i["key"] for i in parse(data)[1][0]["items"]], ["BasicAuthPassword"])
        for bad in (None, [], {}, {"revision": "x"}, {"revision": "x", "sections": [1]}):
            self.page.open()
            self.requests.answer("GET", bad)
            self.assertIn("cannot read", self.page.info["error"])

    def test_only_an_administrator_asks(self):
        self.admin._is_admin = False
        self.page.open()
        self.assertEqual(self.requests.calls, [])

    def test_an_older_plugin(self):
        self.page.open()
        self.requests.answer("GET", {}, "Not found.", 404)
        self.assertIn("4.10", self.page.info["error"])
        self.assertEqual(self.page.sections, [])

    def test_sends_only_what_was_edited(self):
        self.load()
        self.page.edit("PollIntervalSeconds", "30")
        self.page.edit("LetEverybodyIn", True)
        self.page.edit("BroadcastBoxURL", "http://other")
        self.page.edit("BroadcastBoxURL", "http://192.168.1.20:8080")  # back to what it was
        self.page.edit("NoSuchSetting", "x")
        self.assertEqual(self.page.count, 2)
        self.page.save(False)
        self.page.edit("LetEverybodyIn", False)  # not while saving
        self.page.save(False)
        self.assertEqual(len(self.requests.calls), 1)
        answer = {
            "ok": True,
            "form": form(PollIntervalSeconds=20, LetEverybodyIn=True),
            "adjusted": ["Refresh interval (seconds)"],
        }
        body = self.requests.answer("PUT", answer)
        self.assertEqual(
            body,
            {
                "revision": form()["revision"],
                "changes": {"PollIntervalSeconds": 30, "LetEverybodyIn": True},
                "confirm": False,
            },
        )
        self.assertEqual(self.page.count, 0)
        self.assertEqual(self.item("PollIntervalSeconds")["value"], "20")
        self.assertIn("Refresh interval", self.notices[0])

    def test_passwords_are_replaced_removed_or_left_alone(self):
        self.load()
        self.page.edit("BasicAuthPassword", "new")
        self.page.edit("BasicAuthPassword", "")
        self.assertEqual(self.page.count, 0)
        self.page.forget("BasicAuthPassword")
        self.page.save(False)
        self.assertEqual(
            self.requests.answer("PUT", {"form": form()})["changes"], {"BasicAuthPassword": ""}
        )
        self.page.edit("BasicAuthPassword", "new")
        self.page.discard()
        self.assertEqual((self.page.count, self.page.sections), (0, []))

    def test_values_that_cannot_be_saved(self):
        self.load()
        for key, value in (
            ("PollIntervalSeconds", ""),
            ("PollIntervalSeconds", "1.5"),
            ("MinimumAppVersion", " "),
            ("MinimumAppVersion", "newest"),
        ):
            self.page.edit(key, value)
            self.assertIn(key, self.page.problems)
            self.page.save(False)
            self.assertEqual(self.requests.calls, [])
            self.page.edit(key, "15" if key == "PollIntervalSeconds" else "latest")
            self.assertEqual(self.page.problems, {})

    def test_a_lockout_is_saved_only_once_confirmed(self):
        self.load()
        self.page.edit("AppCheck", "require")
        self.page.save(True)
        self.assertEqual(self.requests.calls, [], "nothing to confirm yet")
        self.page.save(False)
        self.requests.answer("PUT", fixture("refusal-settings-confirm"), "Confirm.", 409)
        self.assertEqual(len(self.page.info["warnings"]), 1)
        self.assertEqual(self.page.count, 1)
        self.page.dismissWarnings()
        self.page.save(True)
        self.assertEqual(self.requests.calls, [])
        self.page.save(False)
        self.requests.answer("PUT", fixture("refusal-settings-confirm"), "Confirm.", 409)
        self.page.save(True)
        self.assertTrue(self.requests.answer("PUT", {"form": form(AppCheck="require")})["confirm"])
        self.assertEqual(self.page.info["warnings"], [])

    def press_test(self, data=None, error="", status=200):
        """Press the ntfy section's button, answer it, and return what was sent."""
        self.page.test("NtfyTest")
        return self.requests.answer("POST", data, error, status, BASE + "/admin/ntfy/test")

    def test_a_test_sends_what_the_section_shows_and_saves_nothing(self):
        self.load()
        self.page.show("ntfy")
        self.assertEqual(self.press_test(fixture("admin-ntfy-test")), {"changes": {}})
        test = self.page.info["test"]
        self.assertEqual((test["key"], test["running"]), ("NtfyTest", False))
        self.assertTrue(test["done"].startswith("ntfy has taken the test for Server."))
        self.assertTrue(test["failed"].startswith("Members: "))
        self.page.edit("LetEverybodyIn", True)  # of another section
        self.page.edit("NtfyServer", "https://ntfy.example.org")
        self.assertEqual(self.page.info["test"], {}, "it was about another address")
        self.assertEqual(
            self.press_test({"done": "It arrived."}),
            {"changes": {"NtfyServer": "https://ntfy.example.org"}},
        )
        self.assertEqual(self.page.info["test"]["done"], "It arrived.")
        self.assertEqual(self.page.count, 2, "still to be saved")
        self.page.edit("NtfyTest", "x")
        self.assertEqual(self.page.count, 2, "it is no setting")

    def test_a_test_says_why_it_was_refused(self):
        self.load()
        self.page.show("ntfy")
        self.press_test({"code": "conflict"}, "Enter the address of the ntfy server.", 409)
        self.assertEqual(self.page.info["test"]["failed"], "Enter the address of the ntfy server.")
        self.assertEqual(self.page.info["error"], "")
        for nothing in ({}, None, [], {"done": 1}):
            self.press_test(nothing)
            self.assertIn("did not say", self.page.info["test"]["failed"])
            self.assertFalse(self.page.info["test"]["running"])

    def test_one_test_at_a_time_and_none_of_what_cannot_be_sent(self):
        self.load()
        self.page.test("NtfyTest")
        self.assertEqual(self.requests.calls, [], "its section is not open")
        self.page.show("ntfy")
        self.page.test("NtfyServer")
        self.page.test("Gone")
        self.assertEqual(self.requests.calls, [], "neither is a test")
        self.page.test("NtfyTest")
        self.assertTrue(self.page.info["test"]["running"])
        self.page.test("NtfyTest")
        self.assertEqual(len(self.requests.calls), 1)
        # An answer that comes after a change is not about what stands there now.
        self.page.edit("NtfyServer", "https://ntfy.example.org")
        self.requests.answer("POST", {"done": "It arrived."}, where=BASE + "/admin/ntfy/test")
        self.assertEqual(self.page.info["test"], {})
        self.page._problems = {"NtfyServer": "No."}
        self.assertFalse(self.page.testable)
        self.page.test("NtfyTest")
        self.page._problems = {"PollIntervalSeconds": "Enter a whole number."}
        self.assertTrue(self.page.testable, "that is another section's")
        self.page._problems = {}
        self.page.save(False)
        self.assertFalse(self.page.testable)
        self.page.test("NtfyTest")
        self.assertEqual([call[0] for call in self.requests.calls], ["PUT"])

    def test_a_test_goes_only_to_a_route_of_the_plugin(self):
        data = form()
        test = next(i for s in data["sections"] for i in s["settings"] if i["type"] == "test")
        self.assertEqual(parse(data)[1][3]["items"][-1]["route"], "/admin/ntfy/test")
        for odd in ("", None, 1, "/admin", "/admin/", "/me/link", "admin/ntfy/test", "/admin/../me/link",
                    "/admin/%2e%2e/me", "/admin/ntfy/test?x=1", "/admin//test", "/admin/ntfy/test\n",
                    "https://elsewhere.example/admin/test"):  # fmt: skip
            test["route"] = odd
            self.assertNotIn("NtfyTest", [i["key"] for i in parse(data)[1][3]["items"]], odd)

    def test_a_change_made_elsewhere_keeps_these_edits(self):
        self.load()
        self.page.edit("PollIntervalSeconds", "30")
        self.page.edit("LetEverybodyIn", True)
        self.page.save(False)
        self.requests.answer("PUT", {"code": "conflict"}, "Changed.", 409)
        self.requests.answer("GET", form(LetEverybodyIn=True))
        self.assertIn("somewhere else", self.page.info["error"])
        self.assertEqual(self.page.count, 1, "the other edit is already so")
        self.page.save(False)
        body = self.requests.answer("PUT", {"form": form()})
        self.assertEqual((body["revision"], body["changes"]), ("f" * 32, {"PollIntervalSeconds": 30}))

    def test_the_server_names_a_bad_value(self):
        self.load()
        self.page.edit("BroadcastBoxURL", "x")
        self.page.save(False)
        self.requests.answer("PUT", {"code": "bad_setting", "setting": "BroadcastBoxURL"}, "No.", 400)
        self.assertEqual(self.page.problems, {"BroadcastBoxURL": "No."})
        self.page.edit("BroadcastBoxURL", "y")
        self.assertEqual(self.page.problems, {})

    def test_an_app_refusal_or_account_switch_clears_the_page(self):
        self.load()
        self.page.edit("BasicAuthPassword", "new")
        self.admin._watched_plugin = Mock(appBlocked=True, error="Refused.")
        self.admin._update_blocked()
        self.assertEqual((self.page.sections, self.page.count), ([], 0))
        self.assertEqual(self.page.info["error"], "Refused.")
        self.load()
        self.admin._reset_admin()
        self.assertEqual((self.page.sections, self.page.info["error"]), ([], ""))

    def on(self, name, code):
        """Run code on the visible item of that name. PySide cannot wrap every Bigscreen control."""
        walk = (
            "(function() { function find(i) { if (i.objectName === %s && i.visible) return i;"
            " for (const c of i.children) { const f = find(c); if (f) return f } return null }"
            " const item = find(this.contentItem.parent); if (!item) throw Error('No ' + %s); return %s }).call(this)"
        ) % (json.dumps(name), json.dumps(name), code)
        expression = QQmlExpression(QQmlEngine.contextForObject(self.win), self.sheet, walk)
        value, _ = expression.evaluate()
        self.assertFalse(expression.hasError(), expression.error().toString())
        return value

    def focus(self, name):
        self.on(name, f"item.forceActiveFocus({Qt.TabFocusReason.value})")
        QTest.qWait(60)

    def focused(self, name):
        return self.on(name, "item.activeFocus")

    def page_flow(self, mode):
        def probe(win, client):
            client.demo()
            extras = QQmlEngine.contextForObject(win).contextProperty("extras")
            extras._is_admin = True
            requests, page = Requests(extras), extras.pluginSettings
            sheet, warning, leave = (
                win.findChild(QObject, name)
                for name in ("pluginSettings", "pluginSettingsWarning", "pluginSettingsLeave")
            )

            self.win, self.sheet = win, sheet

            def press(name):
                self.focus(name)
                self.on(name, "item.click()")
                QTest.qWait(200)

            # On a television the way back is at the left, and Back is the same.
            back = "pluginSettingsAll" if mode == "Bigscreen" else "pluginSettingsBackButton"
            page.open()
            requests.answer("GET", form())
            QTest.qWait(300)
            self.assertTrue(sheet.property("visible"))
            press("pluginSection-origin")
            self.focus("pluginText-PollIntervalSeconds")
            QTest.keyClick(win, Qt.Key_A, Qt.ControlModifier)
            for digit in (Qt.Key_4, Qt.Key_5):
                QTest.keyClick(win, digit)
            self.assertTrue(self.focused("pluginText-PollIntervalSeconds"), "typing keeps its field")
            press("pluginForget-BasicAuthPasswordButton")
            self.assertEqual(page._drafts, {"PollIntervalSeconds": "45", "BasicAuthPassword": ""})
            press("pluginForget-BasicAuthPasswordButton")
            self.assertEqual(page._drafts, {"PollIntervalSeconds": "45"})

            press(back)
            press("pluginSection-access")
            press("pluginSwitch-LetEverybodyIn")
            self.assertEqual(page._drafts, {"PollIntervalSeconds": "45", "LetEverybodyIn": True})
            press(back)
            press("pluginSection-origin")
            self.assertEqual(self.on("pluginText-PollIntervalSeconds", "item.text"), "45")

            if mode == "Bigscreen":
                # The remote opens a list with OK and never needs a pointer.
                press(back)
                press("pluginSection-appcheck")
                name = "pluginChoice-AppCheck"
                self.focus(name)
                for key in (Qt.Key_Select, Qt.Key_Down, Qt.Key_Select):
                    QTest.keyClick(win, key)
                    QTest.qWait(60)
                self.assertEqual(page._drafts["AppCheck"], "off")
                for key in (Qt.Key_Select, Qt.Key_Up, Qt.Key_Select):
                    QTest.keyClick(win, key)
                    QTest.qWait(60)
                self.assertNotIn("AppCheck", page._drafts)
                QTest.keyClick(win, Qt.Key_Down)
                self.assertFalse(self.focused(name))

            # What is entered is tried out with one press, and how that went stands under the button.
            press(back)
            press("pluginSection-ntfy")
            # On a page too low for all of it, the answer is still in view.
            size = win.size()
            win.resize(size.width(), 420)
            QTest.qWait(200)
            press("pluginTest-NtfyTestButton")
            self.assertEqual(self.on("pluginTest-NtfyTestButton", "item.text"), "Testing…")
            body = requests.answer("POST", fixture("admin-ntfy-test"), where=BASE + "/admin/ntfy/test")
            self.assertEqual(body, {"changes": {}})
            QTest.qWait(100)
            self.assertEqual(self.on("pluginTest-NtfyTestButton", "item.text"), "Test these settings")
            self.assertTrue(self.focused("pluginTest-NtfyTestButton"))
            for name, words in (("Done", "ntfy has taken the test"), ("Failed", "Members: ")):
                self.assertIn(words, self.on(f"pluginTest{name}-NtfyTest", "item.text"))
                below = "item.mapToItem(this.contentItem, 0, item.height).y - this.contentItem.height"
                self.assertLessEqual(self.on(f"pluginTest{name}-NtfyTest", below), 0, f"{name} is in view")
            win.resize(size)
            QTest.qWait(200)

            # Leaving with edits asks, and going back finds them.
            sheet.close()
            QTest.qWait(400)
            self.assertTrue(leave.property("visible"))
            leave.reject()
            QTest.qWait(400)
            self.assertTrue(sheet.property("visible"))
            self.assertEqual(page.count, 2)

            sheet.submitted.emit()
            requests.answer("PUT", fixture("refusal-settings-confirm"), "Confirm.", 409)
            QTest.qWait(300)
            self.assertTrue(warning.property("visible"))
            warning.submitted.emit()
            QTest.qWait(300)
            self.assertFalse(warning.property("visible"))
            self.assertTrue(requests.answer("PUT", {"form": form(LetEverybodyIn=True)})["confirm"])
            QTest.qWait(100)
            self.assertEqual(page.count, 0)
            # A remote stays where it was.
            self.assertTrue(self.focused("pluginTest-NtfyTestButton" if mode == "Bigscreen" else back))

            # Switching account closes everything, edits and all.
            page.edit("PollIntervalSeconds", "50")
            extras.reset()
            QTest.qWait(400)
            self.assertFalse(sheet.property("visible") or leave.property("visible"))
            self.assertEqual(page.count, 0)

        self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)

    def test_page_on_desktop(self):
        self.page_flow("Desktop")

    def test_page_on_bigscreen(self):
        self.page_flow("Bigscreen")


if __name__ == "__main__":
    unittest.main()
