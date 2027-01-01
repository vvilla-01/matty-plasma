"""Connected accounts in Matty's window: the ways in, by mouse, keyboard and remote."""

import os
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import quote

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.linked_accounts import SCHEME, deliver
from matty.plugin import BASE

if __package__:
    from .on_screen import OnScreen
    from .test_plugin import fixture
else:
    from on_screen import OnScreen
    from test_plugin import fixture

OK, SPACE, TAB, DOWN, UP = Qt.Key_Select, Qt.Key_Space, Qt.Key_Tab, Qt.Key_Down, Qt.Key_Up
SITE = "https://local.invalid"
STATE = "0123456789abcdef" * 4
NAMES = {"twitch": "mara_live", "steam": "Mara"}


class ConnectedAccounts(OnScreen, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))
        self.sent, self.opened = [], []
        self.version = "4.16.0"
        self.accounts = fixture("accounts")
        self.me = {
            "twitch": {"available": True},
            "steam": {"available": True},
            "hytale": {"available": True, "connected": True, "name": "Marrow_Moss"},
        }

    def request(self, method, path, done, body=None, **_):
        path = path.removeprefix(BASE)
        service = path.split("/")[1]
        reads = {
            "/access": dict(fixture("access"), access="linked", version=self.version),
            "/streams": fixture("snapshot"),
            "/accounts": self.accounts,
            "/me?key=no": self.me,
        }
        if method != "GET":
            self.sent.append((method, path))
        if method == "GET":
            data = reads.get(path)
            done(data, "" if data else "HTTP 404", 200 if data else 404, {})
        elif path.endswith("/app-connect"):
            back = f"{SITE}{BASE}/{service}/callback"
            if service == "steam":
                back = quote(f"{back}?state={STATE}", safe="")
                url = f"https://steamcommunity.com/openid/login?openid.return_to={back}"
            else:
                url = f"https://id.twitch.tv/oauth2/authorize?redirect_uri={quote(back, safe='')}&state={STATE}"
            done({"url": url, "returnTo": SCHEME}, "", 200, {})
        elif path.endswith("/app-finish"):
            name = NAMES[service]
            self.me[service] = {"available": True, "connected": True, "name": name, "login": name}
            done({"ok": True}, "", 200, {})
        else:
            self.me[service] = {"available": True}
            done({"ok": True}, "", 200, {})

    def run_window(self, probe, mode="Desktop", size=(1100, 800), **settings):
        def start(win, client):
            self.win, self.client, self.plugin = win, client, client.plugin
            win.showNormal()
            win.resize(*size)
            win.requestActivate()
            client.demo()
            client.api.request = self.request
            client._demo = client.api.demo = False
            client.api.base = client._site = SITE
            client.api.token, client.api.my_id = "example", "demo"
            client.panels = lambda: [(self.plugin, True)]
            self.plugin._preview = False
            self.plugin.start()
            client.changed.emit()
            self.settle(lambda: self.plugin.accountsOffered or self.version == "off")
            probe()

        config = Config()
        config.settings.update(settings)
        with patch(
            "matty.client.QDesktopServices.openUrl", side_effect=lambda url: self.opened.append(url) or True
        ):
            self.assertEqual(_window(self.app, config, mode, probe=start), 0)

    def browser_returns(self, state=STATE, service="steam"):
        """What the browser starts at the end, handed to the Matty that runs."""
        page = quote(f"{SITE}{BASE}/{service}/callback", safe="")
        took = deliver(self.client, f"{SCHEME}:/{service}?from={page}&state={state}&code=x")
        QTest.qWait(80)
        return took

    def profile(self):
        self.qml("ui.profile(client.me)")
        self.settle(lambda: self.find("profileAccounts"))
        QTest.qWait(300)

    def test_from_your_profile_with_a_mouse(self):
        def probe():
            self.profile()
            self.click("profileAccounts")
            self.settle(lambda: self.find("accountConnect-steam"))
            QTest.qWait(300)
            for name in ("accountConnect-twitch", "accountConnect-steam", "accountDisconnect-hytale"):
                self.shows(name)
            self.assertEqual(self.words("accountAbout-hytale"), "Marrow_Moss")
            self.assertIsNone(self.find("accountsNote"))
            self.assertIsNone(self.find("accountsWebsite"))
            self.click("accountConnect-steam")
            self.assertEqual([url.host() for url in self.opened], ["steamcommunity.com"])
            self.assertEqual(self.words("accountAbout-steam"), "Finish in your browser")
            self.click("accountAgain-steam")
            self.assertEqual(len(self.opened), 2)
            self.assertTrue(self.browser_returns())
            self.assertEqual(self.words("accountsTold"), "Steam is connected as Mara.")
            self.assertEqual(self.words("accountAbout-steam"), "Mara")
            self.assertEqual(self.sent, [("POST", "/steam/app-connect"), ("POST", "/steam/app-finish")])

        self.run_window(probe)

    def test_from_the_panel_with_a_keyboard(self):
        def probe():
            self.qml("ui.showPlugin()")
            self.settle(lambda: self.find("panelAccounts"))
            QTest.qWait(150)
            self.click("panelAccounts")
            self.settle(lambda: self.find("accountConnect-steam"))
            QTest.qWait(300)
            self.until(TAB, "accountConnect-steam")
            # The focus stays in the row while its button makes way for another.
            self.press(SPACE, at="accountAgain-steam")
            self.press(TAB, at="accountCancel-steam")
            self.press(SPACE, at="accountConnect-steam")
            self.assertFalse(self.browser_returns())
            self.press(SPACE, at="accountAgain-steam")
            self.assertTrue(self.browser_returns())
            self.on("accountDisconnect-steam")
            self.press(DOWN, at="accountDisconnect-hytale")
            self.press(UP, at="accountDisconnect-steam")
            self.press(SPACE)
            self.settle(lambda: self.find("accountWarning"))
            self.assertIn("Mara", self.words("accountWarning"))
            QTest.qWait(300)
            self.press(Qt.Key_Escape)
            self.on("accountDisconnect-steam")
            self.assertNotIn(("DELETE", "/steam/link"), self.sent)
            self.press(SPACE)
            QTest.qWait(300)
            self.press(TAB, SPACE)
            self.on("accountConnect-steam")
            self.assertEqual(self.sent[-1], ("DELETE", "/steam/link"))
            self.press(Qt.Key_Escape)
            self.on("panelAccounts")

        self.run_window(probe)

    def test_it_comes_back_to_a_page_that_was_closed(self):
        def probe():
            self.qml("ui.connectedAccounts()")
            QTest.qWait(300)
            self.click("accountConnect-steam")
            self.press(Qt.Key_Escape)
            self.settle(lambda: not self.find("account-steam"))
            self.assertFalse(self.browser_returns("f" * 64))
            self.assertIsNone(self.find("account-steam"))
            self.assertTrue(self.browser_returns())
            self.settle(lambda: self.words("accountsTold") == "Steam is connected as Mara.")
            # As it closes.
            QTest.qWait(300)
            self.click("accountConnect-twitch")
            self.press(Qt.Key_Escape)
            self.assertTrue(self.browser_returns(service="twitch"))
            QTest.qWait(500)
            self.assertEqual(self.words("accountsTold"), "Twitch is connected as mara_live.")
            # It goes with the session, and so does what was connected.
            self.client.disconnectServer()
            self.settle(lambda: not self.find("accountsTold"))

        self.run_window(probe)

    def test_a_television_shows_them(self):
        def probe():
            self.profile()
            self.until(DOWN, "profileAccounts")
            self.press(OK)
            self.settle(lambda: self.find("accountDisconnect-hytale"))
            QTest.qWait(300)
            self.assertIsNone(self.find("accountConnect-steam"))
            self.assertIn("computer or a phone", self.words("accountsNote"))
            self.on("accountDisconnect-hytale")
            # It fills the screen, and its way out is at the top.
            self.assertEqual(self.win.findChild(QObject, "connectedAccounts").property("width"), 1920)
            self.press(DOWN, at="accountDisconnect-hytale")
            self.press(UP, UP, at="pageCloseButton")
            self.press(DOWN, at="accountDisconnect-hytale")
            self.press(OK)
            self.settle(lambda: self.find("accountWarning"))
            QTest.qWait(300)
            self.press(Qt.Key_Right, OK)
            # Nothing is left to press but the way out.
            self.settle(lambda: self.words("accountAbout-hytale") == "Not connected")
            QTest.qWait(300)
            self.press(OK)
            self.settle(lambda: not self.find("accountAbout-hytale"))
            self.assertEqual((self.sent, self.opened), ([("DELETE", "/hytale/link")], []))
            self.qml("ui.showPlugin()")
            QTest.qWait(200)
            self.assertIsNone(self.find("panelAccounts"))

        self.run_window(probe, "Bigscreen", (1920, 1080))

    def test_where_it_cannot_come_back_from(self):
        """An older server, and links that open in another qube."""

        def probe():
            self.qml("ui.connectedAccounts()")
            QTest.qWait(300)
            self.assertIsNone(self.find("accountConnect-steam"))
            self.assertIsNone(self.find("accountsIntro"))
            self.assertEqual(self.words("accountAbout-steam"), "Not connected")
            self.assertIn("server’s website", self.words("accountsNote"))
            with patch.object(self.client.qubes, "open_url", side_effect=self.opened.append):
                self.click("accountsWebsite")
            self.assertEqual([url.toString() for url in self.opened], [SITE])
            self.opened.clear()
            # Nothing is left to press in its row, and nobody presses what they cannot see.
            self.until(TAB, "accountDisconnect-hytale")
            self.press(SPACE)
            self.settle(lambda: self.find("accountWarning"))
            QTest.qWait(300)
            # A press beside the question closes neither of the two.
            QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(8, 300))
            QTest.qWait(300)
            self.assertTrue(self.find("accountWarning") and self.find("accountsNote"))
            self.press(TAB, SPACE)
            self.settle(lambda: self.words("accountAbout-hytale") == "Not connected")
            QTest.qWait(300)
            self.on("sheetCross")
            QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(8, 300))
            self.settle(lambda: not self.find("accountsNote"))
            self.me["hytale"] = {"available": True, "connected": True, "name": "Marrow_Moss"}

        for version, settings in (("4.15.0", {}), ("4.16.0", {"disposableLinks": True})):
            with self.subTest(version=version):
                self.version = version
                self.run_window(probe, **settings)

    def test_an_account_that_somebody_else_connected(self):
        def probe():
            self.qml("ui.connectedAccounts()")
            QTest.qWait(300)
            self.shows("accountLost-twitch")
            self.click("accountSeen-twitch")
            self.settle(lambda: not self.find("accountLost-twitch"))
            self.assertEqual(self.sent, [("POST", "/twitch/notice")])

        self.me["twitch"]["lost"] = {"login": "mara_live"}
        self.run_window(probe, size=(420, 640))

    def test_a_server_without_any_of_them(self):
        def probe():
            self.settle(lambda: self.plugin.enabled)
            QTest.qWait(200)
            self.qml("ui.profile(client.me)")
            self.qml("ui.showPlugin()")
            QTest.qWait(400)
            self.assertIsNone(self.find("profileAccounts"))
            self.assertIsNone(self.find("panelAccounts"))

        self.version = "off"
        self.accounts = {"steam": {"on": False}}
        self.run_window(probe)


if __name__ == "__main__":
    unittest.main()
