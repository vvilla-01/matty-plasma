"""Chat formatting and the real desktop and D-pad link paths, offline."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject, Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.formatting import decorate

PATH = "/team_one/pl/" + "a" * 26


def render(message):
    return decorate({"id": "p", "message": message}, {}, set(), custom={"otter": "one"})


class MessageLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def test_jumbo_native_and_mixed_emoji_only(self):
        for text in ("😀", "👩🏿‍💻", "1️⃣", "🏳️‍🌈", "🇪🇸 🇵🇱", "👍🏽:otter: :rocket:", ":otter:" * 5):
            item = render(text)
            self.assertTrue(item["largeEmoji"], text)
            self.assertEqual(item["message"], text)
        for text in ("", " ", "🇫", "3", "😀!", "#", ":not_known:", "hello 🎮", "😀" * 33):
            self.assertFalse(render(text)["largeEmoji"], text)

    def test_hashtags_mentions_and_punctuation(self):
        item = render("@Leo. @here @ALL @channel ~gaming. #日本語 #try-this. #日本語")
        self.assertEqual(item["mentionNames"], ["@all", "@channel", "@here", "@leo"])
        self.assertEqual(item["links"], ["matty:@Leo", "matty:~gaming", "matty:#日本語", "matty:#try-this"])
        self.assertNotIn("matty:#", render("#42 #hi ###heading text#ignore #123word \\#escape")["body"])
        item = render("`@Leo #test` [@leo](https://site.test/#private) user@leo.test\n```\n#inside\n```")
        self.assertFalse(item["mentionNames"])
        self.assertEqual(item["links"], ["https://site.test/#private"])

    def test_permalink_boundaries_and_safe_destinations(self):
        url = "https://site.test" + PATH + "?a=2&b=3"
        self.assertEqual(render(f"({PATH}) {url} [again]({PATH})")["links"], [PATH, url])
        for bad in (PATH + "/more", PATH + "?x", PATH + "#fragment", "/" + PATH, PATH + "a", PATH[:-1]):
            self.assertFalse(render(bad)["links"], bad)
        text = f"`{PATH}` [{PATH}](https://actual.test) [private](file:///tmp/x) [bad](javascript:test)"
        self.assertEqual(render(text)["links"], ["https://actual.test"])
        # A title is written between the address and the text.
        text = f'[one](https://actual.test "One") [again]({PATH} "Two") [bad](javascript:test "Three")'
        self.assertEqual(render(text)["links"], ["https://actual.test", PATH])
        text = "[chan](/team/channels/off-topic) [dm](/team/messages/@joe)"
        self.assertEqual(render(text)["links"], ["/team/channels/off-topic", "/team/messages/@joe"])
        self.assertEqual(len(render(" ".join("#tag" + str(i) for i in range(100)))["links"]), 64)

    def test_desktop_tap_search_and_block_query_injection(self):
        def probe(win, client):
            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            QTest.qWait(240)
            key = client.posts[-1]["id"]
            client.raw[key]["message"] = "#Café"
            client._render()
            QTest.qWait(180)
            calls = []
            client.searchHashtag.connect(calls.append)
            client.linkRequest.connect(calls.append)
            for url in (
                "matty:#two%20words",
                "matty:#test%0Afrom:user",
                "matty:#abc/def",
                "matty:@channel",
            ):
                client.openLink(url)
            self.assertFalse(calls)
            view = win.findChild(QObject, "timeline")
            expr = QQmlExpression(
                QQmlEngine.contextForObject(win),
                view,
                """(function find(item) {
                    if (item.objectName.startsWith("postText-")) return item.mapToItem(null,8,item.height/2)
                    for (const child of item.children) {
                        const hit=find(child)
                        if (hit) return hit
                    }
                    return null
                })(this.itemAtIndex(this.count-1))""",
            )
            point, _ = expr.evaluate()
            self.assertFalse(expr.hasError(), expr.error().toString())
            QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, point.toPoint())
            QTest.qWait(200)
            self.assertEqual(calls, ["#Café"])
            self.assertEqual(win.findChild(QObject, "finderQuery").property("text"), "#Café")

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)

    def test_remote_select_copy_search_and_edit(self):
        def probe(win, client):
            win.showNormal()
            win.resize(960, 540)
            win.requestActivate()
            client.demo()
            QTest.qWait(220)

            def press(*keys):
                for key in keys:
                    post = key == Qt.Key_Select and win.findChild(QObject, "timeline").hasActiveFocus()
                    QTest.keyClick(win, key)
                    QTest.qWait(550 if post else 260 if key in (Qt.Key_Select, Qt.Key_Escape) else 60)

            press(Qt.Key_Select)
            key = client.posts[-1]["id"]
            view = win.findChild(QObject, "timeline")

            def change(text, author="finn"):
                client.raw[key].update(message=text, user_id=author)
                client._render()
                QTest.qWait(110)
                expr = QQmlExpression(QQmlEngine.contextForObject(win), view, "this.currentItem.mentionsMe")
                value, _ = expr.evaluate()
                self.assertFalse(expr.hasError())
                return value

            self.assertFalse(change("@leonard here"))
            self.assertFalse(change("@leo", "leo"))
            self.assertTrue(change("@channel"))
            self.assertTrue(change("@LEO. #try-me #日本語 " + PATH))
            sheet = win.findChild(QObject, "messageLinks")

            def hold_actions():
                QTest.keyPress(win, Qt.Key_Select)
                QTest.qWait(820)
                QTest.keyRelease(win, Qt.Key_Select)
                press(Qt.Key_Down, Qt.Key_Down, Qt.Key_Select)

            hold_actions()
            self.assertTrue(sheet.property("visible"))
            with patch("matty.client.QGuiApplication.clipboard") as clipboard:
                press(Qt.Key_Down, Qt.Key_Down, Qt.Key_Right)
                clipboard.return_value.setText.assert_called_once_with("#日本語")
                client.copyDestination(key, "https://changed.test")
                self.assertEqual(clipboard.return_value.setText.call_count, 1)
            press(Qt.Key_Select)
            self.assertEqual(win.activeFocusItem().objectName(), "finderQuery")
            self.assertEqual(win.activeFocusItem().property("text"), "#日本語")
            press(Qt.Key_Escape)
            hold_actions()
            self.assertTrue(sheet.property("visible"))
            change("removed the links")
            QTest.qWait(230)
            self.assertFalse(sheet.property("visible"))
            self.assertTrue(view.hasActiveFocus())

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
