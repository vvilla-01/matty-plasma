"""The menu of a right click in a conversation: its place, and the link below the pointer."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject, QPointF, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.client import PLAYERS
from matty.config import Config

SENT = "https://example.org/hand/book?a=1&b=2#part"
VIDEO = "https://youtu.be/dQw4w9WgXcQ?si=AbCdEf123"


class LinkMenu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def run_window(self, check):
        def probe(win, client):
            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            QTest.qWait(240)
            self.win, self.client = win, client
            self.view = win.findChild(QObject, "timeline")
            self.menu = win.findChild(QObject, "messageActions")
            check()

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)

    def qml(self, code, item=None):
        item = item or self.view
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), item, code)
        value, _ = expr.evaluate()
        self.assertFalse(expr.hasError(), expr.error().toString())
        return value

    def write(self, **fields):
        self.client.raw[self.client.posts[-1]["id"]].update(fields)
        self.client._render()
        QTest.qWait(200)

    def find(self, test):
        """The place of the first item of the last message for which the test holds."""
        return self.qml(
            """(function find(item) {
                if (%s) return item.mapToItem(null,0,0,item.width,item.height)
                for (const child of item.children) {
                    const hit=child.visible && find(child)
                    if (hit) return hit
                }
                return null
            })(this.itemAtIndex(this.count-1))"""
            % test
        )

    def ask(self, point):
        QTest.mouseClick(self.win, Qt.RightButton, Qt.NoModifier, QPointF(point).toPoint())
        QTest.qWait(250)
        self.assertTrue(self.menu.property("visible"))

    def assertBeside(self, point):
        """The menu starts at the pointer. Near the lower edge it moves up only as far as it must."""
        x, y = self.menu.property("x"), self.menu.property("y")
        self.assertLess(abs(x - point.x()), 5)
        lowest = self.win.height() - self.menu.property("height")
        self.assertLess(abs(y - min(point.y(), lowest)), 15)

    def entry(self, name):
        return self.win.findChild(QObject, name)

    def shut(self):
        QTest.keyClick(self.win, Qt.Key_Escape)
        QTest.qWait(250)
        self.assertFalse(self.menu.property("visible"))

    def test_opens_at_the_pointer_and_copies_the_link_that_was_sent(self):
        def check():
            board = QGuiApplication.clipboard()
            self.write(message=f"[handbook]({SENT}) for you")
            text = self.find('item.objectName.startsWith("postText-")')
            link = QPointF(text.x() + 12, text.y() + text.height() / 2)
            self.ask(link)
            self.assertBeside(link)
            for name in ("openTargetLink", "copyTargetLink"):
                self.assertTrue(self.entry(name).property("visible"), name)
            self.entry("copyTargetLink").triggered.emit()
            self.assertEqual(board.text(), SENT)
            with patch.object(self.client, "openLink") as opened:
                self.entry("openTargetLink").triggered.emit()
                opened.assert_called_once_with(SENT, direct_player=True, aside=False)
            self.shut()

            # Beside the text there is no link, and the entries take no room.
            room = self.menu.property("implicitHeight")
            blank = QPointF(text.x() + 420, link.y())
            self.ask(blank)
            self.assertBeside(blank)
            for name in ("openTargetLink", "copyTargetLink"):
                self.assertFalse(self.entry(name).property("visible"), name)
            self.assertLess(self.menu.property("implicitHeight"), room)
            self.assertIn("message", self.entry("copyMessageLink").property("text"))
            self.shut()

        self.run_window(check)

    def test_card_and_attachment_give_the_address_as_sent(self):
        def check():
            board = QGuiApplication.clipboard()
            embed = dict(type="opengraph", url=VIDEO, data=dict(title="A song", url=VIDEO))
            self.write(message=VIDEO, metadata=dict(embeds=[embed]))
            card = self.find("item.sentLink && item.card")
            self.ask(card.center())
            self.entry("copyTargetLink").triggered.emit()
            self.assertEqual(board.text(), VIDEO)
            self.shut()

            art = "https://example.org/art.png?size=2"
            self.write(message="", metadata={}, props=dict(attachments=[dict(text="Look", image_url=art)]))
            button = self.find(f'item.sentLink==="{art}"')
            self.ask(button.center())
            self.entry("copyTargetLink").triggered.emit()
            self.assertEqual(board.text(), art)
            self.shut()

        self.run_window(check)

    def entries(self):
        """What the menu says, from the top."""
        return self.qml(
            """(function() {
                const names=[]
                for (let i=0; i<this.count; ++i)
                    if (this.itemAt(i).visible && this.itemAt(i).text) names.push(this.itemAt(i).text)
                return names
            }).call(this).join("|")""",
            self.menu,
        ).split("|")

    def offered(self):
        return [text for text in self.entries() if text.startswith("Open in ")]

    def pick(self, text):
        code = """(function() {
            for (let i=0; i<this.count; ++i)
                if (this.itemAt(i).visible && this.itemAt(i).text==="%s") return this.itemAt(i).click()
        }).call(this)"""
        self.qml(code % text, self.menu)
        QTest.qWait(250)
        self.assertFalse(self.menu.property("visible"))

    def test_offers_the_other_apps_for_a_video(self):
        def check():
            client = self.client
            self.enterContext(patch.object(client, "_demo", False))
            for player in PLAYERS.values():
                self.enterContext(patch.object(player, "available", return_value=True))
                self.enterContext(patch.object(player, "checking", return_value=False))
            client.config.settings["disposableLinks"] = False
            client._player_status.update(VacuumTube="missing", OpenTubeX="installed", FreeTube="installed")
            client.playersChanged.emit()
            self.write(message=f"[a song]({VIDEO}) and [a book]({SENT})")
            text = self.find('item.objectName.startsWith("postText-")')
            link = QPointF(text.x() + 12, text.y() + text.height() / 2)
            apps = ["Open in FreeTube", "Open in the browser"]
            # On the link itself, and anywhere else on its message.
            self.ask(link)
            self.assertBeside(link)
            self.assertEqual(self.entries()[:4], ["Open link", *apps, "Copy link"])
            self.shut()
            self.ask(QPointF(text.x() + 420, link.y()))
            entries = self.entries()
            self.assertEqual(self.offered(), apps)
            self.assertEqual(entries.index(apps[0]), entries.index("Links and hashtags") + 1)
            with patch.object(client, "launch") as launch:
                self.pick(apps[0])
                launch.assert_called_once_with(VIDEO, "FreeTube")

            # The browser asks first, with the address.
            self.ask(link)
            self.pick(apps[1])
            question = self.win.findChild(QObject, "confirmLink")
            self.assertTrue(question.property("visible"))
            self.assertEqual(question.property("title"), "Open in the browser?")
            self.assertEqual(question.property("message"), VIDEO)
            with patch.object(client, "launch") as launch:
                question.accept()
                launch.assert_called_once_with(VIDEO, "Browser")
            QTest.qWait(250)

            # Another link, and a message with two videos, have nothing to offer.
            self.write(message=f"[a book]({SENT})")
            self.ask(link)
            self.assertEqual(self.offered(), [])
            self.shut()
            self.write(message=f"[a song]({VIDEO}) and [one more](https://rumble.com/v6abc1.html)")
            self.ask(QPointF(text.x() + 420, link.y()))
            self.assertEqual(self.offered(), [])
            self.shut()
            self.ask(link)
            self.assertEqual(self.offered(), apps)
            self.shut()

            # The same link again, after another choice in Settings.
            client.setting("youTubeApp", "FreeTube")
            self.ask(link)
            self.assertEqual(self.offered(), ["Open in OpenTubeX", apps[1]])
            self.shut()

        self.run_window(check)

    def test_settings_show_the_app_that_was_chosen(self):
        def check():
            client = self.client
            self.enterContext(patch.object(client, "_demo", False))
            there = set()
            for name, player in PLAYERS.items():

                def available(done=None, *, refresh=False, name=name):
                    if done:
                        done()
                    return name in there

                self.enterContext(patch.object(player, "available", side_effect=available))
            client.config.settings["disposableLinks"] = False
            choice = self.win.findChild(QObject, "choice_youTubeApp")
            client.setting("youTubeApp", "OpenTubeX")
            for apps, app in (
                ("OpenTubeX FreeTube", "OpenTubeX"),
                ("VacuumTube OpenTubeX FreeTube", "OpenTubeX"),
                ("VacuumTube", "OpenTubeX"),
                ("VacuumTube", "Browser"),
                ("OpenTubeX", "Browser"),
                ("OpenTubeX", "Automatic"),
            ):
                there.clear()
                there.update(apps.split())
                client.checkPlayers()
                client.setting("youTubeApp", app)
                QTest.qWait(50)
                self.assertEqual(choice.property("displayText"), app, apps)

            # The switch of OpenTubeX is there with the app. Off, it stays: an older version of
            # Matty can't read the settings then.
            self.qml("settings()", self.win)
            self.qml("preferences.turnTo(4)", self.win)
            switch = self.win.findChild(QObject, "option_useOpenTubeX")
            for apps, on, shown in (
                ("OpenTubeX", True, True),
                ("", True, False),
                ("OpenTubeX", False, True),
                ("", False, True),
                ("", True, False),
            ):
                there.clear()
                there.update(apps.split())
                client.checkPlayers()
                client.setting("useOpenTubeX", on)
                QTest.qWait(50)
                self.assertEqual(switch.property("visible"), shown, (apps, on))

        self.run_window(check)

    def test_copies_only_links(self):
        def check():
            board = QGuiApplication.clipboard()
            board.setText("mine")
            for bad in ("", "javascript:alert(1)", "file:///etc/passwd", "matty:@finn", "text"):
                self.client.copyLink(bad)
                self.assertEqual(board.text(), "mine", bad)

        self.run_window(check)


if __name__ == "__main__":
    unittest.main()
