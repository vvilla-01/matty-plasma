"""Somebody's account as a system admin changes it, above all with nothing but a remote."""

import os
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.extra_admin import Admin, sign_in_words

MARA = "mara00000000000000000000aa"
FINN = "finn00000000000000000000aa"
UP, DOWN, LEFT, RIGHT = Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right
OK, BACK = Qt.Key_Select, Qt.Key_Escape


class Server:
    """As much of Mattermost as the page needs. It notes what was changed."""

    def __init__(self, **user):
        now = int(time.time() * 1000)
        self.user = dict(
            id=MARA,
            username="mara",
            first_name="Mara",
            last_name="Moreau",
            email="mara@example.com",
            roles="system_user",
            mfa_active=True,
            delete_at=0,
        )
        self.user.update(user)
        self.teams = [dict(id=f"team{i}", display_name=f"Team {i}") for i in range(12)]
        self.sessions = [
            dict(id="phone", last_activity_at=now, props=dict(os="Android", browser="Desktop App/Matty")),
            dict(
                id="tv", last_activity_at=now - 7200000, props=dict(os="Linux", browser="Desktop App/Matty")
            ),
            dict(id="pat", last_activity_at=now, props=dict(type="UserAccessToken")),
        ]
        self.sent = []
        self.refuse = ""  # What it says to every change.
        self.broken = ""  # What it says to a look at the account.
        self.unread = {}  # And to a look at one of its lists.
        self.held = None  # A list keeps the answers until they are let go.

    def __call__(self, method, path, done, body=None, **_):
        def answer():
            data, error = {}, ""
            changed = method != "GET" and (MARA in path or "/password/" in path)
            if changed:
                self.sent.append((method, path.removeprefix("/api/v4"), body))
            if changed and self.refuse:
                error = self.refuse
            elif method == "GET" and path.rpartition("/")[2] in self.unread:
                error = self.unread[path.rpartition("/")[2]]
            elif path.endswith("/users/me"):
                data = dict(id="demo", roles="system_user system_admin")
            elif path.endswith("/users/search"):
                data = [dict(self.user), dict(id=FINN, username="finn", delete_at=0)]
            elif path.endswith("/sessions/revoke"):
                self.sessions = [s for s in self.sessions if s["id"] != body["session_id"]]
            elif path.endswith("/revoke/all"):
                self.sessions = [s for s in self.sessions if s["id"] == "pat"]
            elif path.endswith("/active"):
                self.user["delete_at"] = 0 if body["active"] else 5
            elif path.endswith("/roles"):
                self.user["roles"] = body["roles"]
            elif path.endswith("/mfa"):
                self.user["mfa_active"] = False
            elif "/members/" in path:
                self.teams = [t for t in self.teams if f"/{t['id']}/" not in path]
            elif path.endswith("/teams"):
                data = list(self.teams)
            elif path.endswith("/sessions"):
                data = list(self.sessions)
            elif path.endswith(MARA):
                data, error = (None, self.broken) if self.broken else (dict(self.user), "")
            done(data, error, 500 if error else 200, {})

        if self.held is None:
            QTimer.singleShot(5, answer)
        else:
            self.held.append(answer)

    def let_go(self):
        waiting, self.held = self.held, []
        for answer in waiting:
            answer()


class ReadingAnAccount(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.admin = Admin(Mock(my_id="me", token="example", base="https://local.invalid", demo=False))
        self.admin._is_admin = True
        self.waiting = []
        self.notices = []
        self.admin.notice.connect(self.notices.append)
        self.admin._request = lambda method, path, done, body=None, **_: self.waiting.append(
            (method, path.rpartition("/")[2], done)
        )

    def answer(self, name, data, error=""):
        at = next(i for i, call in enumerate(self.waiting) if call[1] == name)
        self.waiting.pop(at)[2](data, error, 500 if error else 200, {})

    def user(self, **changes):
        return dict(dict(id=MARA, username="mara", roles="system_user", mfa_active=True), **changes)

    def load(self, uid=MARA):
        self.admin.manage(uid)
        self.answer(uid, self.user(id=uid))
        self.answer("teams", [dict(id="team1", display_name="One")])
        self.answer("sessions", [dict(id="phone", props=dict(os="Android"))])

    def test_nothing_read_is_not_the_same_as_nothing_there(self):
        self.admin.manage(MARA)
        self.assertIsNone(self.admin.adminInfo["teams"])
        self.answer(MARA, self.user())
        self.assertIsNone(self.admin.adminInfo["sessions"])
        self.answer("teams", None)
        self.answer("sessions", None, "Too slow")
        info = self.admin.adminInfo
        self.assertEqual((info["teams"], info["sessions"]), ([], None))
        self.assertEqual((info["error"], info["teamsError"], info["sessionsError"]), ("", "", "Too slow"))
        # And without the list nobody can be signed out from a guess.
        self.admin.applyAdmin(MARA, "revoke", "phone", "", False)
        self.assertEqual(self.waiting, [])

    def test_what_is_known_stays_while_it_is_read_again(self):
        self.load()
        self.admin.applyAdmin(MARA, "mfa", "", "", False)
        # The next account can wait until it is known what became of this one.
        self.admin.manage(FINN)
        self.assertEqual([call[1] for call in self.waiting], ["mfa"])
        self.answer("mfa", {})
        self.assertEqual(self.notices, ["Two-factor turned off."])
        info = self.admin.adminInfo
        self.assertTrue(info["refreshing"] and not info["saving"])
        self.assertTrue(info["user"]["mfa_active"] and info["sessions"] and info["teams"])
        # Nothing is changed on the strength of what may be old by now.
        self.admin.applyAdmin(MARA, "deactivate", "", "", False)
        self.assertEqual([call[1] for call in self.waiting], [MARA])
        self.answer(MARA, self.user(mfa_active=False))
        self.answer("teams", [])
        self.assertTrue(self.admin.adminInfo["refreshing"])
        self.answer("sessions", [])
        info = self.admin.adminInfo
        self.assertEqual((info["refreshing"], info["user"]["mfa_active"]), (False, False))
        self.assertEqual((info["teams"], info["sessions"]), ([], []))

    def test_another_account_may_be_opened_while_one_is_read_again(self):
        self.load()
        self.admin.applyAdmin(MARA, "mfa", "", "", False)
        self.answer("mfa", {})
        self.load(FINN)
        before = dict(self.admin.adminInfo)
        self.answer(MARA, self.user())
        self.assertEqual((self.admin.adminInfo, self.waiting), (before, []))
        self.assertEqual((before["user"]["id"], before["refreshing"]), (FINN, False))

    def test_a_password_that_was_set_is_done_with_though_nobody_was_signed_out(self):
        self.load()
        done = []
        self.admin.actionDone.connect(done.append)
        self.admin.applyAdmin(MARA, "password", "", "correct horse battery", True)
        self.answer("password", {})
        self.answer("all", None, "Too many requests.")
        info = self.admin.adminInfo
        self.assertEqual(info["error"], "Password changed. Sign-out failed. Too many requests.")
        self.assertEqual((done, self.notices, info["saving"]), (["password"], [], False))
        # Reading it again could only put another error in place of that one.
        self.assertEqual(self.waiting, [])

    def test_an_answer_that_is_no_list(self):
        self.admin.manage(MARA)
        self.answer(MARA, self.user())
        self.answer("teams", {"id": "team1"})
        self.answer("sessions", [None, "phone", {"id": "tv"}])
        self.assertEqual(self.admin.adminInfo["teams"], [])
        self.assertEqual([s["id"] for s in self.admin.adminInfo["sessions"]], ["tv"])

    def test_how_somebody_signs_in(self):
        for service, words in (
            ("", "Email and password"),
            (None, "Email and password"),
            ("gitlab", "GitLab"),
            ("new", "new"),
        ):
            self.assertEqual(sign_in_words(service), words)


class ManageAccount(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))
        self.server = Server()

    def run_window(self, probe, mode="Bigscreen", size=(1280, 720)):
        def start(win, client):
            self.win, self.client = win, client
            win.showNormal()
            win.resize(*size)
            win.requestActivate()
            client.demo()
            with patch.object(client.api, "request", self.server):
                client._demo = client.api.demo = False
                client.api.base = client._site = "https://example.invalid"
                client.api.token, client.api.my_id = "example", "demo"
                client._me.update(id="demo", roles="system_user system_admin")
                client.plugin._preview = False
                client.plugin._access.update(access="linked", configured=True, contract=4)
                client.changed.emit()
                client.userData.emit()
                QTest.qWait(150)
                probe()
                client.disconnectServer()

        self.assertEqual(_window(self.app, Config(), mode, probe=start), 0)

    def qml(self, code, item=None):
        expression = QQmlExpression(QQmlEngine.contextForObject(self.win), item or self.win, code)
        value, _ = expression.evaluate()
        self.assertFalse(expression.hasError(), expression.error().toString())
        return value

    def child(self, name):
        item = self.win.findChild(QObject, name)
        self.assertIsNotNone(item, name)
        return item

    def until(self, done, what=""):
        for _ in range(200):
            if done():
                return
            QTest.qWait(20)
        self.fail(f"{what or 'It'} did not happen. The remote is on {self.at()!r}.")

    def at(self):
        item = self.win.activeFocusItem()
        return item and (item.objectName() or item.property("text"))

    def press(self, *keys, to=None):
        for key in keys:
            QTest.keyClick(self.win, key)
            QTest.qWait(30)
        if to is not None:
            self.until(lambda: self.at() == to, f"Going to {to}")

    def profile(self):
        person = "{id:'%s',username:'mara',first_name:'Mara',last_name:'Moreau',status:'online'}" % MARA
        self.qml(f"ui.profile({person})")
        self.until(lambda: self.at() == "profileMessage", "The profile")
        self.press(RIGHT, RIGHT, to="profileManage")

    def manage(self):
        self.profile()
        self.press(OK, to="tvAccount-account")
        self.until(self.idle)

    def idle(self):
        info = self.client.extras.adminInfo
        busy = info.get("saving") or info.get("refreshing")
        return not busy and info["teams"] is not None and info["sessions"] is not None

    def confirm(self, verb):
        """OK on a row asks first, with Cancel in front."""
        self.press(OK, to="Cancel")
        self.press(RIGHT, to=verb)
        self.press(OK)
        self.until(lambda: self.at() and self.at().startswith("tvAccount"), "Closing the question")

    def finish(self):
        """Lets a slow server answer until it has nothing left to say."""
        while self.server.held:
            self.server.let_go()
            QTest.qWait(50)

    def approve(self, verb, then):
        """Then it is done, and the remote is on [then]."""
        before = len(self.server.sent)
        self.confirm(verb)
        self.until(lambda: len(self.server.sent) > before and self.idle(), verb)
        self.until(lambda: self.at() == then, f"Going to {then}")
        return self.server.sent[-1]

    def news(self):
        return self.child("tvAccountNews").property("text")

    def test_every_action_with_a_remote(self):
        def probe():
            self.manage()
            page = self.child("tvAccount")
            self.assertEqual((page.property("width"), page.property("height")), (1280, 720))
            self.press(RIGHT, to="tvAccountAdmin")
            sent = self.approve("Make admin", "tvAccountAdmin")
            self.assertEqual(sent, ("PUT", f"/users/{MARA}/roles", {"roles": "system_user system_admin"}))
            self.assertEqual(self.news(), "System admin added.")
            self.assertEqual(self.approve("Remove admin", "tvAccountAdmin")[2], {"roles": "system_user"})
            self.press(DOWN, to="tvAccountFactor")
            # The row is gone, and the one after it is no place to be left on.
            self.assertEqual(self.approve("Turn off", "tvAccountAdmin")[1], f"/users/{MARA}/mfa")
            self.press(DOWN, to="tvAccountActive")
            self.assertEqual(self.approve("Deactivate", "tvAccountActive")[2], {"active": False})
            self.assertEqual(self.child("tvAccountState").property("text"), "Deactivated")
            self.assertEqual(self.approve("Reactivate", "tvAccountActive")[2], {"active": True})

            self.press(LEFT, to="tvAccount-account")
            self.press(DOWN, to="tvAccount-password")
            self.press(RIGHT, to="tvAccountReset")
            self.assertEqual(
                self.approve("Send", "tvAccountReset"),
                ("POST", "/users/password/reset/send", {"email": "mara@example.com"}),
            )
            self.assertEqual(self.news(), "Reset email sent.")

            self.press(BACK, to="tvAccount-password")
            self.press(DOWN, to="tvAccount-devices")
            self.press(RIGHT, DOWN, to="tvAccountDevice0")
            sent = self.approve("Sign out", "tvAccountDevice0")
            self.assertEqual(sent[1:], (f"/users/{MARA}/sessions/revoke", {"session_id": "phone"}))
            # A token can be read here, and nothing else.
            self.press(DOWN, to="tvAccountDevice1")
            self.press(OK)
            QTest.qWait(300)
            self.assertEqual(self.at(), "tvAccountDevice1")
            self.press(UP, UP, to="tvAccountSignOut")
            self.assertEqual(
                self.approve("Sign out all", "tvAccountDevice0")[1], f"/users/{MARA}/sessions/revoke/all"
            )

            self.press(LEFT, to="tvAccount-devices")
            self.press(DOWN, to="tvAccount-teams")
            self.press(RIGHT, to="tvAccountTeam0")
            self.press(*[DOWN] * 11, to="tvAccountTeam11")
            sheet, last = self.child("tvAccountPage"), self.win.activeFocusItem()
            self.until(lambda: self.qml("this.mapToItem(null,0,0).y+this.height", last) <= 721)
            self.assertGreater(sheet.property("contentY"), 0)
            # The last of a list leaves the remote on the new last one.
            self.assertEqual(self.approve("Remove", "tvAccountTeam10")[1], f"/teams/team11/members/{MARA}")

            # Back: the sections, the profile, and then the page it was opened from.
            self.press(BACK, to="tvAccount-teams")
            self.press(BACK, to="profileManage")
            self.assertFalse(page.property("visible"))
            self.press(BACK)
            self.until(lambda: self.at() != "profileManage", "Closing the profile")

        self.run_window(probe)

    def test_a_password_with_a_remote(self):
        def probe():
            self.manage()
            field = self.child("tvAccountPassword")
            keyboard = self.child("tvKeyboard")
            self.press(DOWN, RIGHT, DOWN, to="tvAccountPassword")
            # Nothing to set yet.
            self.press(DOWN, DOWN, DOWN, to="tvAccountEverywhere")
            self.press(UP, UP, OK, to="tvKeyboardKeys")
            self.press(OK)
            self.assertEqual(len(field.property("text")), 1)
            self.assertTrue(keyboard.property("secret"))
            self.press(BACK, to="tvAccountPassword")

            self.press(DOWN, to="tvAccountGenerate")
            self.press(OK)
            made = field.property("text")
            self.assertGreaterEqual(len(made), 16)
            # What nobody could read, nobody could pass on.
            self.assertTrue(self.child("tvAccountShow").property("checked"))
            self.press(UP, OK, to="tvKeyboardKeys")
            self.assertFalse(keyboard.property("secret"))
            self.press(BACK, to="tvAccountPassword")
            self.press(DOWN, DOWN, to="tvAccountEverywhere")
            self.press(OK, DOWN, to="tvAccountSet")

            self.server.refuse = "Too weak"
            sent = self.approve("Set password", "tvAccountSet")
            self.assertEqual(sent, ("PUT", f"/users/{MARA}/password", {"new_password": made}))
            self.assertEqual(self.child("tvAccount").property("failure"), "Too weak")
            self.assertEqual(field.property("text"), made)

            self.server.refuse = ""
            before = len(self.server.sent)
            self.approve("Set password", "tvAccountEverywhere")
            self.assertEqual(
                [path for _, path, _ in self.server.sent[before:]],
                [f"/users/{MARA}/password", f"/users/{MARA}/sessions/revoke/all"],
            )
            self.assertEqual((field.property("text"), self.news()), ("", "Password set."))
            self.assertFalse(self.child("tvAccountShow").property("checked"))

            # One that was typed and never sent isn't there the next time.
            self.press(UP, OK)
            self.assertTrue(field.property("text"))
            self.press(BACK, BACK, to="profileManage")
            self.assertEqual(field.property("text"), "")

        self.run_window(probe)

    def test_only_what_can_be_done_is_offered(self):
        self.server = Server(auth_service="gitlab", roles="system_guest", mfa_active=False, delete_at=5)
        self.server.teams, self.server.sessions = [], []

        def probe():
            self.manage()
            self.press(RIGHT, to="tvAccountActive")
            self.assertEqual(self.child("tvAccountActive").property("text"), "Reactivate account")
            for name in ("tvAccountAdmin", "tvAccountFactor"):
                self.assertFalse(self.child(name).property("visible"))
            self.press(UP, to="tvAccountCloseButton")
            # Straight past the password, which GitLab has.
            self.press(DOWN, DOWN, to="tvAccount-devices")
            # Nowhere to go to the right.
            self.press(RIGHT, OK, to="tvAccount-devices")
            self.press(DOWN, RIGHT, to="tvAccount-teams")
            self.press(BACK, to="profileManage")

        self.run_window(probe)

    def test_an_account_that_cannot_be_read(self):
        self.server.broken = "No answer"

        def probe():
            self.profile()
            self.press(OK, to="tvAccountRetry")
            self.assertEqual(self.child("tvAccount").property("failure"), "No answer")
            self.press(OK, to="tvAccountRetry")
            self.server.broken = ""
            self.press(OK, to="tvAccount-account")
            self.assertEqual(self.child("tvAccount").property("failure"), "")
            self.assertEqual(self.child("tvAccountName").property("text"), "Mara Moreau")

            # The next time nothing is left of this one, and there are no sections to go back to.
            self.press(BACK, to="profileManage")
            self.server.broken = "No answer"
            self.press(OK, to="tvAccountRetry")
            self.press(LEFT, to="tvAccountRetry")
            self.press(UP, to="tvAccountCloseButton")
            self.press(LEFT, to="tvAccountCloseButton")
            self.press(DOWN, to="tvAccountRetry")
            self.press(BACK, to="profileManage")
            self.server.broken = ""
            self.press(OK, to="tvAccount-account")

        self.run_window(probe)

    def test_a_list_that_cannot_be_read(self):
        self.server.unread = dict(teams="No teams today", sessions="No devices today")

        def probe():
            self.profile()
            self.press(OK, to="tvAccount-account")
            info = self.client.extras
            self.until(lambda: info.adminInfo.get("teamsError") and info.adminInfo.get("sessionsError"))
            self.press(DOWN, DOWN, RIGHT, to="tvAccountSignOut")
            self.press(DOWN, to="tvAccountReadAgain")
            self.assertEqual(self.win.activeFocusItem().property("about"), "No devices today")
            self.assertEqual(self.child("tvAccount").property("failure"), "")
            self.server.unread = {}
            self.press(OK)
            self.until(self.idle)
            # The section is still there, with what was missing.
            self.press(to="tvAccountDevice0")
            self.press(LEFT, DOWN, RIGHT, to="tvAccountTeam0")

        self.run_window(probe)

    def test_a_slow_server(self):
        self.server.held = []

        def probe():
            info = self.client.extras
            field, page = self.child("tvAccountPassword"), self.child("tvAccount")
            self.finish()
            self.profile()
            self.press(OK)
            self.server.let_go()
            self.press(to="tvAccountCloseButton")
            # Only Close is there so far.
            for key in (DOWN, LEFT, UP, RIGHT):
                self.press(key, to="tvAccountCloseButton")
            self.finish()
            self.press(to="tvAccount-account")
            self.press(UP, LEFT, to="tvAccount-account")

            # Nobody leaves before it is known what became of a change.
            self.server.refuse = "Not today"
            self.press(RIGHT, DOWN, DOWN, to="tvAccountActive")
            self.confirm("Deactivate")
            self.press(BACK, to="tvAccount-account")
            self.press(BACK, UP, OK)
            QTest.qWait(300)
            self.assertTrue(info.adminInfo["saving"] and page.property("visible"))
            self.finish()
            self.assertEqual(page.property("failure"), "Not today")
            # It stands beside what was asked for, and nowhere else.
            self.press(DOWN, DOWN, to="tvAccount-password")
            self.assertEqual(page.property("failure"), "")
            self.press(RIGHT, OK, to="Cancel")
            self.assertEqual(page.property("failure"), "")
            self.press(OK, to="tvAccountReset")
            self.assertEqual(page.property("failure"), "")
            # Somewhere else by then, the remote gets a word of it.
            self.confirm("Send")
            self.press(LEFT, UP, to="tvAccount-account")
            self.finish()
            self.until(lambda: self.news() == "Password: Not today", "Telling about it")
            self.assertEqual(page.property("failure"), "")
            self.press(DOWN, to="tvAccount-password")
            self.assertEqual(page.property("failure"), "Not today")
            self.server.refuse = ""

            # Something typed while another change is under way stays.
            self.press(RIGHT, to="tvAccountReset")
            self.confirm("Send")
            self.press(DOWN, DOWN, to="tvAccountGenerate")
            self.press(OK)
            made = field.property("text")
            self.assertTrue(made and info.adminInfo["saving"])
            self.finish()
            self.assertEqual((self.news(), field.property("text")), ("Reset email sent.", made))

            # The one that is being set can't be swapped for another, and it leaves nothing behind.
            self.press(DOWN, DOWN, to="tvAccountSet")
            self.confirm("Set password")
            self.press(UP, UP, to="tvAccountGenerate")
            self.press(OK)
            self.assertEqual(field.property("text"), made)
            self.press(DOWN, DOWN, to="tvAccountSet")
            self.server.let_go()
            self.press(to="tvAccountEverywhere")
            self.assertTrue(info.adminInfo["refreshing"])
            self.assertEqual(self.news(), "Password set.")
            self.assertEqual((field.property("text"), field.property("canUndo")), ("", False))
            self.finish()

            # The same team keeps the remote when one before it goes.
            self.press(LEFT, DOWN, DOWN, RIGHT, to="tvAccountTeam0")
            self.confirm("Remove")
            self.press(DOWN, DOWN, to="tvAccountTeam2")
            self.finish()
            self.press(to="tvAccountTeam1")
            self.assertEqual(self.win.activeFocusItem().property("text"), "Team 2")

        self.run_window(probe)

    def test_the_last_one_asked_for_is_the_one_that_opens(self):
        self.server.held = []

        def probe():
            self.finish()
            ready = Mock()
            self.client.extras.adminReady.connect(ready)
            self.qml(f"extras.openAdmin('{FINN}')")
            self.qml(f"extras.openAdmin('{MARA}')")
            self.finish()
            ready.assert_called_once_with(MARA)
            self.assertEqual(self.client.extras.adminInfo["user"]["id"], MARA)

        self.run_window(probe)

    def test_leaving_the_profile_before_the_account_opens(self):
        self.server.held = []

        def probe():
            self.finish()
            self.profile()
            self.press(OK, BACK)
            self.until(lambda: self.at() != "profileManage", "Closing the profile")
            QTest.qWait(300)
            self.finish()
            QTest.qWait(100)
            self.assertFalse(self.child("tvAccount").property("visible"))

        self.run_window(probe)

    def test_a_held_back_goes_one_step(self):
        def probe():
            self.manage()
            self.press(RIGHT, to="tvAccountAdmin")
            self.press(BACK)
            for _ in range(12):
                self.app.sendEvent(self.win, QKeyEvent(QEvent.KeyPress, BACK, Qt.NoModifier, "", True))
                QTest.qWait(20)
            self.assertEqual(self.at(), "tvAccount-account")
            self.press(BACK, to="profileManage")

        self.run_window(probe)

    def test_a_held_ok_approves_nothing(self):
        def probe():
            self.manage()
            self.press(RIGHT, to="tvAccountAdmin")
            self.press(OK)
            for _ in range(15):
                self.app.sendEvent(self.win, QKeyEvent(QEvent.KeyPress, OK, Qt.NoModifier, "", True))
                QTest.qWait(30)
            self.assertEqual(self.server.sent, [])
            self.assertIn(self.at(), ("Cancel", "tvAccountAdmin"))

            # Nor do two quick ones, though the sheet remembers the button of the last time.
            self.until(lambda: self.at() in ("Cancel", "tvAccountAdmin"))
            if self.at() == "Cancel":
                self.press(OK, to="tvAccountAdmin")
            self.approve("Make admin", "tvAccountAdmin")
            for wait in (30, 90, 180):
                QTest.keyClick(self.win, OK)
                QTest.qWait(wait)
                QTest.keyClick(self.win, OK)
                QTest.qWait(400)
                if self.at() == "Cancel":
                    self.press(OK, to="tvAccountAdmin")
            self.assertEqual(len(self.server.sent), 1)

        self.run_window(probe)

    def test_from_server_admin_and_back(self):
        def probe():
            self.qml("extras.openAdmin('')")
            self.until(lambda: self.at() == "pluginSettingsOpenButton", "Server admin")
            for _ in range(6):
                self.at() == "adminQuery" or self.press(DOWN)
            self.assertEqual(self.at(), "adminQuery")
            for letter in "mara":
                QTest.keyClick(self.win, letter)
            self.until(lambda: self.client.extras.adminInfo["people"], "Finding people")
            QTest.qWait(50)
            self.press(DOWN, to="tvFound-mara")
            self.press(OK, to="tvAccount-account")
            self.until(self.idle)
            self.press(RIGHT, DOWN, DOWN, to="tvAccountActive")
            self.approve("Deactivate", "tvAccountActive")
            self.until(lambda: self.client.extras.adminInfo["people"], "Finding people again")
            # That made the rows anew, and the remote is still on the same person.
            self.press(BACK, BACK, to="tvFound-mara")
            self.assertIn("Deactivated", self.win.activeFocusItem().property("about"))
            self.press(DOWN, to="tvFound-finn")

            # Also when the change is known before the people are read again.
            self.press(UP, OK, to="tvAccount-account")
            self.until(self.idle)
            self.server.held = []
            self.press(RIGHT, DOWN, DOWN, to="tvAccountActive")
            self.confirm("Reactivate")
            self.server.let_go()
            self.press(BACK, BACK, to="tvFound-mara")
            self.finish()
            QTest.qWait(100)
            self.assertEqual(self.at(), "tvFound-mara")
            self.assertNotIn("Deactivated", self.win.activeFocusItem().property("about"))

            # Or when it has moved on to somebody else by then.
            self.press(OK)
            self.finish()
            self.press(RIGHT, DOWN, DOWN, to="tvAccountActive")
            self.confirm("Deactivate")
            self.server.let_go()
            self.press(BACK, BACK, to="tvFound-mara")
            self.press(DOWN, to="tvFound-finn")
            self.finish()
            QTest.qWait(100)
            self.assertEqual(self.at(), "tvFound-finn")

        self.run_window(probe)

    def test_the_desktop_keeps_its_dialog(self):
        def probe():
            self.qml(f"extras.openAdmin('{MARA}')")
            dialog, sheet = self.child("adminAccount"), self.child("adminApproval")
            self.until(lambda: dialog.property("opened") and self.idle())
            self.assertFalse(self.child("tvAccount").property("visible"))
            self.press(Qt.Key_Tab, to="Deactivate")
            self.press(Qt.Key_Space)
            self.until(lambda: sheet.property("opened"))
            self.assertEqual(
                (sheet.property("title"), sheet.property("primary")), ("Deactivate account?", "Deactivate")
            )
            self.assertEqual(self.at(), "Cancel")
            self.server.held = []
            self.press(Qt.Key_Tab, to="Deactivate")
            self.press(Qt.Key_Space)
            self.until(lambda: not sheet.property("visible"), "Closing the question")
            self.press(BACK)
            QTest.qWait(300)
            self.assertTrue(dialog.property("visible"))
            # Once it is done the dialog can go, though the account is still being read again.
            self.server.let_go()
            self.assertEqual(self.server.sent, [("PUT", f"/users/{MARA}/active", {"active": False})])
            self.press(BACK)
            self.until(lambda: not dialog.property("visible"), "Closing")
            self.assertTrue(self.client.extras.adminInfo["refreshing"])

        self.run_window(probe, "Desktop", (1100, 800))


if __name__ == "__main__":
    unittest.main()
