"""Setting up streaming, and the bearer token on its page: by remote, keyboard and mouse."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject, QPoint, Qt, QTimer
from PySide6.QtGui import QAccessible, QClipboard, QGuiApplication
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.own_token import MARK
from matty.plugin import ACCOUNT, BASE, LIVE, PREFIX, Plugin

if __package__:
    from .on_screen import OnScreen
    from .test_plugin import fixture
else:
    from on_screen import OnScreen
    from test_plugin import fixture

OK = Qt.Key_Select
DOTS = "•" * 12
FIRST, SECOND = (f"{n * 8}-3d5f-4a86-b2e9-0f6d8a4c15e7" for n in "7b")
NEWS = (
    "You have a new bearer token. The old one no longer works, so put the new one into OBS. "
    "This happens when your password or your account changes, or when an admin resets it."
)
SENTENCES = {
    "letIn": "You will be able to watch only, until you set up streaming again or enter a bearer token.",
    "locked": "Matty locks for you until you set up streaming again or enter a bearer token.",
}


class Page(OnScreen, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))
        self.sent, self.held, self.me, self.refusal = [], None, {"alsoLetIn": True}, None
        self.replaced = False  # By the very request that asks for the token.
        self.lost = False  # The answer, on its way.
        self.down = False  # Nobody can say who the reader is.

    # A server in place of a real one.

    def request(self, method, path, done, body=None, **_):
        path = path.removeprefix(BASE)
        if path == "/access" and self.down:
            self.sent.append((method, path))
            QTimer.singleShot(60, lambda: done(None, "Connection timed out.", 0, {}))
            return
        if path in ("/access", "/streams"):
            data = dict(fixture(self.access), version="4.15.0", **self.more) if path == "/access" else {}
            done(data or fixture("snapshot"), "", 200, {})
            return
        if method != "GET" or path.startswith("/me"):
            self.sent.append((method, path))
        if not path.startswith("/me"):
            done(None, "HTTP 404", 404, {})
        elif self.held is not None:
            self.held.append(lambda: self.answer(path, done))
        else:
            self.answer(path, done)

    def answer(self, path, done):
        if self.refusal:
            done(self.refusal, self.refusal["error"], 403, {})
        elif self.lost:
            done(None, "Connection timed out.", 0, {})
        elif path == "/me?key=no":
            done(self.me, "", 200, {})
        else:
            replaced = path.endswith("/show") and (self.replaced or self.access == "access-token-replaced")
            if path == "/me/link":
                self.access, self.more = "access-whip", {"access": "linked"}
            else:
                self.access, self.more = "access-set-up", {}
            token = {"token": SECOND if path.endswith("/new") else FIRST}
            if replaced:
                token["replaced"] = True
            self.replaced = False
            done(token if path.count("/") == 3 else fixture("publish-key-set-up"), "", 200, {})

    def release(self):
        held, self.held = self.held, None
        for go in held:
            go()
        QTest.qWait(60)

    def run_window(self, probe, answer, mode="Bigscreen", size=(1280, 720), section=ACCOUNT, **more):
        """answer is the fixture about the reader's access, with more in it."""
        self.access, self.more = answer, more

        def start(win, client):
            self.win, self.client, self.plugin = win, client, client.plugin
            win.showNormal()
            win.resize(*size)
            win.requestActivate()
            client.demo()
            client.api.request = self.request
            client._demo = client.api.demo = False
            client.api.base = client._site = "https://local.invalid"
            client.api.token, client.api.my_id = "example", "demo"
            self.plugin._preview = False
            self.plugin.start()
            client.changed.emit()
            self.plugin.selectSection(section)
            self.qml("ui.showPlugin()")
            self.settle(lambda: self.find("pluginBack"))
            QTest.qWait(150)
            self.qml("pluginPanel.firstFocus()")
            QTest.qWait(60)
            probe()

        self.assertEqual(_window(self.app, Config(), mode, probe=start), 0)

    # What the page looks like.

    def hidden(self):
        self.assertEqual((self.words("ownTokenText"), self.words("showOwnToken")), (DOTS, "Show"))
        self.assertEqual(self.plugin.ownToken.token, "")

    def shown(self, token=FIRST):
        self.settle(lambda: self.words("ownTokenText") != DOTS)
        self.assertTrue(self.words("ownTokenText") == token)
        self.assertEqual(self.words("showOwnToken"), "Hide")
        self.shows("ownTokenText")
        line = self.find("ownTokenText")
        self.assertLessEqual(line.property("contentWidth"), line.width() + 1)

    def places(self):
        """Where everything of the token's part is, to see whether the page moved."""
        names = (
            "ownTokenBox",
            "showOwnToken",
            "copyOwnToken",
            "ownTokenHint",
            "newOwnToken",
            "unlinkAccount",
        )
        return [self.box(name) for name in names]

    # Getting in.

    def lock(self, mode, forward, ok):
        def probe():
            self.on("bearerToken")
            self.assertIsNone(self.find("setUpHint"))
            self.assertEqual(self.words("setUpStreaming"), "Set up streaming")
            self.press(forward, at="setUpStreaming")
            self.held = []
            self.press(ok)
            self.assertEqual(self.words("setUpStreaming"), "Setting up…")
            self.assertTrue(self.find("bearerToken").property("readOnly"))
            self.press(ok, at="setUpStreaming")
            # What the Refresh button does, which can still be pressed.
            self.plugin.refresh()
            QTest.qWait(60)
            self.assertEqual(self.words("setUpStreaming"), "Setting up…")
            self.on("setUpStreaming")
            self.assertEqual(self.sent, [("POST", "/me/publish-key")])
            self.release()
            self.on("showOwnToken")
            self.hidden()
            self.assertEqual(self.sent, [("POST", "/me/publish-key")])
            self.press(ok)
            self.shown()

        self.run_window(probe, "access-can-set-up", mode)

    def test_the_lock_by_remote(self):
        self.lock("Bigscreen", Qt.Key_Down, OK)

    def test_the_lock_by_keyboard(self):
        self.lock("Desktop", Qt.Key_Tab, Qt.Key_Space)

    def test_a_refusal_leaves_the_lock_as_it_was(self):
        def probe():
            self.refusal = {"error": "Broadcast Box did not answer.", "code": "unreachable"}
            self.until(Qt.Key_Down, "setUpStreaming")
            for meanwhile in (lambda: None, self.plugin.refresh):
                self.held = []
                self.press(OK, at="setUpStreaming")
                meanwhile()
                self.assertEqual(self.qml("alertLabel.text"), "")
                self.release()
                self.on("setUpStreaming")
                self.assertEqual(self.words("setUpStreaming"), "Set up streaming")
                self.assertEqual(self.qml("alertLabel.text"), "Broadcast Box did not answer.")
                self.qml("alertLabel.text = ''")

        self.run_window(probe, "access-can-set-up")

    def test_a_token_of_ones_own(self):
        def probe():
            for letter in "mine":
                QTest.keyClick(self.win, letter)
            self.refusal = {"error": "Broadcast Box does not know this token.", "code": "token"}
            self.held = []
            self.press(Qt.Key_Tab, Qt.Key_Space, at="linkAccount")
            self.assertFalse(self.find("setUpStreaming").property("enabled"))
            self.release()
            self.on("bearerToken")
            self.refusal = None
            for letter in "mine":
                QTest.keyClick(self.win, letter)
            self.press(Qt.Key_Return)
            self.settle(lambda: self.plugin.enabled)
            self.assertEqual(self.sent, [("POST", "/me/link")] * 2)
            self.assertIsNone(self.find("ownToken"))
            self.assertIn("with your bearer token", self.qml("plugin.streamAddress") and self.address())

        self.run_window(probe, "access-can-set-up", "Desktop")

    def address(self):
        self.plugin.selectSection(ACCOUNT)
        QTest.qWait(60)
        self.shows("unlinkAccount")
        self.assertIsNone(self.find("ownToken"))
        return self.words("streamAddressHint")

    def test_somebody_let_in(self):
        def probe():
            self.assertEqual(
                self.words("setUpHint"),
                "No bearer token yet? Matty can make one for you, for OBS or anything else that streams with WHIP.",
            )
            self.until(Qt.Key_Down, "setUpStreaming")
            self.press(OK, at="showOwnToken")

        self.run_window(probe, "access-can-set-up", access="letIn")

    def test_an_older_plugin(self):
        def probe():
            for name in ("setUpStreaming", "setUpHint", "ownToken", "tokenReplaced"):
                self.assertIsNone(self.find(name), name)

        self.run_window(probe, "access")
        self.run_window(probe, "access-whip", access="linked")

    # The token.

    def reading(self, mode, size, ok, seconds, least):
        def probe():
            self.on("showOwnToken")
            self.hidden()
            before = self.places()
            self.press(ok)
            self.shown()
            self.assertEqual(self.places(), before)
            self.assertEqual(self.plugin.ownToken._timer.interval(), seconds * 1000)
            self.assertGreaterEqual(self.find("ownTokenText").property("font").pixelSize(), least)
            self.press(ok, at="showOwnToken")
            self.hidden()
            self.press(ok)
            self.shown()
            self.plugin.ownToken._timer.timeout.emit()
            self.hidden()
            self.assertEqual(self.places(), before)

        self.run_window(probe, "access-set-up", mode, size)

    def test_on_a_television(self):
        # Large enough for a sofa.
        self.reading("Bigscreen", (1280, 720), OK, 60, 28)
        self.reading("Bigscreen", (1920, 1080), OK, 60, 42)

    def test_on_the_desktop(self):
        self.reading("Desktop", (1250, 830), Qt.Key_Space, 15, 15)
        self.reading("Desktop", (420, 760), Qt.Key_Space, 15, 12)

    def test_the_remote_goes_through_all_of_it(self):
        def probe():
            order = "copyOwnAddress showOwnToken copyOwnToken newOwnToken unlinkAccount pluginVerification".split()
            self.on("showOwnToken")
            for name in order[2:]:
                self.press(Qt.Key_Down, at=name)
            for name in order[-2::-1]:
                self.press(Qt.Key_Up, at=name)
            self.press(Qt.Key_Right, at="showOwnToken")

        self.run_window(probe, "access-set-up")

    def test_leaving_takes_it_away(self):
        def probe():
            for leave in (
                lambda: self.click("pluginTab0"),
                lambda: self.press(Qt.Key_Escape),
                self.win.showMinimized,
                self.win.hide,
            ):
                self.plugin.selectSection(ACCOUNT)
                self.qml("ui.showPlugin()")
                self.win.showNormal()
                QTest.qWait(80)
                self.click("showOwnToken")
                self.shown()
                leave()
                self.settle(lambda: not self.plugin.ownToken.token)
            self.win.showNormal()

        self.run_window(probe, "access-set-up", "Desktop")

    def test_each_account_knows_the_window_to_look_at(self):
        def probe():
            context = QQmlEngine.contextForObject(self.win).engine().rootContext()
            other = Plugin(self.client.api)
            self.assertTrue(self.plugin.ownToken._window is self.win)
            context.setContextProperty("plugin", other)
            self.assertTrue(other.ownToken._window is self.win)
            context.setContextProperty("plugin", self.plugin)

        self.run_window(probe, "access-set-up", "Desktop")

    def test_copy(self):
        def copied():
            data = QGuiApplication.clipboard().mimeData()
            found = data.text() == FIRST and data.data(MARK) == b"secret"
            QGuiApplication.clipboard().clear()
            return found

        def probe():
            self.click("copyOwnToken")
            self.assertTrue(copied())
            self.hidden()
            self.assertEqual(self.qml("alertLabel.text"), "Copied")
            # The usual keys as well, which would leave the mark out.
            self.click("showOwnToken")
            self.shown()
            self.find("ownTokenText").forceActiveFocus()
            QTest.keyClick(self.win, Qt.Key_A, Qt.ControlModifier)
            self.assertTrue(self.find("ownTokenText").property("selectedText") == FIRST)
            QTest.keyClick(self.win, Qt.Key_C, Qt.ControlModifier)
            self.assertTrue(copied())
            self.assertEqual([path for _, path in self.sent], ["/me/publish-key/show"] * 2)

        self.run_window(probe, "access-set-up", "Desktop")

    def test_what_the_mouse_selects_goes_nowhere(self):
        clipboard = QGuiApplication.clipboard()

        def drag():
            """Over a part of it."""
            box = self.box("ownTokenText")
            at = [QPoint(int(box.left() + x), int(box.center().y())) for x in range(30, 90, 10)]
            QTest.mousePress(self.win, Qt.LeftButton, Qt.NoModifier, at[0])
            for point in at:
                QTest.mouseMove(self.win, point)
                QTest.qWait(10)
            QTest.mouseRelease(self.win, Qt.LeftButton, Qt.NoModifier, at[-1])
            QTest.qWait(40)

        def probe():
            drag()
            self.assertEqual(self.find("ownTokenText").property("selectedText"), "")
            self.click("showOwnToken")
            self.shown()
            for select in (lambda: self.click("ownTokenText"), drag):
                self.click("copyOwnToken")
                self.find("ownTokenText").deselect()
                select()
                self.assertEqual(self.focus(), "ownTokenText")
                # All of it, as Ctrl+C copies it. A part would show that Qt has seen the mouse, and
                # Qt puts it where a middle click pastes it from.
                self.assertTrue(self.find("ownTokenText").property("selectedText") == FIRST)
                if clipboard.supportsSelection():
                    self.assertEqual(clipboard.text(QClipboard.Selection), "")
            self.plugin.ownToken._timer.timeout.emit()
            self.hidden()
            # The keys go on from here, and don't come back to what is only dots.
            self.press(Qt.Key_Down, at="showOwnToken")
            self.press(Qt.Key_Up, at="copyOwnAddress")

        self.run_window(probe, "access-set-up", "Desktop")

    def test_a_new_one(self):
        def probe():
            question = self.win.findChild(QObject, "newOwnTokenQuestion")
            self.press(OK)
            self.shown()
            self.until(Qt.Key_Down, "newOwnToken")
            self.press(OK)
            self.settle(lambda: question.property("opened"))
            self.assertEqual(question.property("title"), "Make a new token?")
            self.press(OK)  # Cancel comes first.
            self.settle(lambda: not question.property("visible"))
            self.on("newOwnToken")
            self.assertEqual(self.sent, [("POST", "/me/publish-key/show")])
            self.press(OK)
            self.settle(lambda: question.property("opened"))
            self.press(Qt.Key_Right, OK)
            self.settle(lambda: not question.property("visible"))
            self.on("showOwnToken")
            self.shown(SECOND)
            self.assertEqual(self.sent[1:], [("POST", "/me/publish-key/new")])

        self.run_window(probe, "access-set-up")

    def test_a_screen_reader_is_told_what_each_is(self):
        self.addCleanup(QAccessible.setActive, QAccessible.isActive())
        QAccessible.setActive(True)

        def named(name):
            return QAccessible.queryAccessibleInterface(self.find(name)).text(QAccessible.Name)

        def probe():
            self.assertEqual(named("ownTokenText"), "Bearer token, hidden")
            self.assertEqual(named("showOwnToken"), "Show bearer token")
            self.assertEqual(named("copyOwnToken"), "Copy bearer token")
            self.assertEqual(named("newOwnToken"), "Make a new bearer token")
            self.click("showOwnToken")
            self.shown()
            self.assertEqual(named("ownTokenText"), "Bearer token")
            self.assertEqual(named("showOwnToken"), "Hide bearer token")

        self.run_window(probe, "access-set-up", "Desktop")

    def test_trying_again_and_again_asks_for_nothing_else(self):
        """The button is away while the server is asked, and the same key pressed once more is for it."""
        for access in ("access-set-up", "access-can-set-up"):

            def probe():
                self.down = True
                self.plugin.refresh()
                self.settle(lambda: self.find("tryAgain"))
                QTest.qWait(100)  # Until it is where it stays.
                self.find("tryAgain").forceActiveFocus(Qt.TabFocusReason)
                self.on("tryAgain")
                self.sent.clear()
                for count in (1, 2, 3):
                    self.press(OK)
                    self.settle(lambda count=count: len(self.sent) == count and self.find("tryAgain"))
                    self.on("tryAgain")
                self.assertEqual(self.sent, [("GET", "/access")] * 3)
                # And once it was answered, on to what there is to do.
                self.down = False
                self.press(OK, at="showOwnToken" if access == "access-set-up" else "bearerToken")

            with self.subTest(access):
                self.run_window(probe, access)

    # Another one than before.

    def test_the_notice_leads_to_it_and_goes_with_it(self):
        def probe():
            self.on("pluginTab0")
            self.assertEqual(self.words("tokenReplaced"), NEWS)
            self.press(Qt.Key_Up, at="tokenReplaced")
            self.press(Qt.Key_Down, at="pluginTab0")
            self.press(Qt.Key_Up, Qt.Key_Up, at="pluginBack")
            self.press(Qt.Key_Down, at="tokenReplaced")
            self.assertEqual(self.sent, [])
            self.press(OK, at="showOwnToken")
            self.assertIsNone(self.find("tokenReplaced"))
            self.assertEqual(self.words("ownTokenReplaced"), NEWS)
            self.hidden()
            before = self.places()
            self.press(OK)
            self.shown()
            # The server knows that it was seen, and nothing moves under the reader's eyes.
            self.settle(lambda: self.access == "access-set-up")
            self.plugin._last_check -= 5
            self.plugin.refreshAccess()
            QTest.qWait(80)
            self.assertFalse(self.plugin.ownToken.replaced)
            self.press(OK)
            self.hidden()
            # Not before the page is left.
            self.assertEqual(self.words("ownTokenReplaced"), NEWS)
            self.assertEqual(self.places(), before)
            self.plugin.selectSection(LIVE)
            QTest.qWait(60)
            self.assertIsNone(self.find("tokenReplaced"))
            self.plugin.selectSection(ACCOUNT)
            QTest.qWait(60)
            self.shows("showOwnToken")
            self.assertIsNone(self.find("ownTokenReplaced"))

        self.run_window(probe, "access-token-replaced", section=LIVE)

    def test_the_token_itself_can_bring_the_news(self):
        def probe():
            self.assertIsNone(self.find("ownTokenReplaced"))
            before = self.places()[:3]
            self.replaced = True
            self.press(OK, at="showOwnToken")
            self.shown()
            self.assertEqual(self.words("ownTokenReplaced"), NEWS)
            # Neither the token nor its buttons move for it.
            self.assertEqual(self.places()[:3], before)
            self.press(OK)
            self.hidden()
            self.assertEqual(self.words("ownTokenReplaced"), NEWS)

        self.run_window(probe, "access-set-up")

    def test_what_came_after_the_page_was_left_is_said_at_the_top(self):
        made = NEWS.partition(" This happens")[0]
        unsure = "Your bearer token may have been replaced. Check that OBS has the one you have now."

        def probe():
            own = self.plugin.ownToken
            for ask, lost, words in (
                (own.show, False, NEWS),
                (own.renew, False, made),
                (own.renew, True, unsure),
            ):
                self.plugin.selectSection(ACCOUNT)
                QTest.qWait(60)
                self.held, self.replaced, self.lost = [], True, lost
                ask(60)
                self.plugin.selectSection(LIVE)
                QTest.qWait(60)
                self.assertIsNone(self.find("tokenReplaced"))
                self.release()
                self.lost = self.replaced = False
                self.assertEqual(self.words("tokenReplaced"), words)
                self.find("tokenReplaced").forceActiveFocus()
                self.press(OK, at="showOwnToken")
                self.assertEqual(self.words("ownTokenReplaced"), words)
                self.press(OK)
                self.shown()
                self.assertEqual(self.words("ownTokenReplaced"), words)
                self.plugin.selectSection(LIVE)
                QTest.qWait(60)
                self.assertIsNone(self.find("tokenReplaced"))

        self.run_window(probe, "access-set-up")

    # Unlinking.

    def test_the_question_before_unlinking(self):
        def probe():
            question = self.win.findChild(QObject, "unlinkQuestion")
            for after, me in (
                ("member", {"alsoMember": True}),
                ("letIn", {"alsoLetIn": True}),
                ("locked", {"alsoLetIn": False}),
            ):
                self.me = me
                self.until(Qt.Key_Down, "unlinkAccount")
                self.press(OK)
                self.settle(lambda: question.property("opened"))
                self.assertEqual(self.words("unlinkAfter"), SENTENCES.get(after))
                if after != "locked":
                    self.press(OK)  # Cancel
                    self.settle(lambda: not question.property("visible"))
                    self.on("unlinkAccount")
            self.sent.clear()
            self.press(Qt.Key_Right, OK)
            self.settle(lambda: not question.property("visible"))
            self.assertEqual(self.sent, [("DELETE", "/me/link")])

        self.run_window(probe, "access-set-up")

    def test_unlinked_from_elsewhere(self):
        def probe():
            self.on("showOwnToken")
            self.press(OK)
            self.shown()
            self.access = "access-can-set-up"
            self.plugin._last_check -= 5
            self.plugin.event(PREFIX + "me", {})
            self.on("bearerToken")
            self.assertEqual(self.plugin.ownToken.token, "")

        self.run_window(probe, "access-set-up")

    def test_a_question_goes_with_what_it_was_about(self):
        def probe():
            for button, name in (
                ("newOwnToken", "newOwnTokenQuestion"),
                ("unlinkAccount", "unlinkQuestion"),
            ):
                self.access = "access-set-up"
                self.plugin.refresh()
                self.on("showOwnToken")
                self.until(Qt.Key_Down, button)
                self.press(OK)
                question = self.win.findChild(QObject, name)
                self.settle(lambda: question.property("opened"))
                self.access = "access-can-set-up"
                self.plugin.refresh()
                self.settle(lambda: not question.property("visible"))
                self.on("bearerToken")

        self.run_window(probe, "access-set-up")


if __name__ == "__main__":
    unittest.main()
