"""Who is watching a stream: what is made of the server's answer, and going through it with a remote."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from on_screen import FIND, OnScreen
from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QVideoFrame
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.audience import audience
from matty.config import Config

NAMES = {
    "finn": "Finn Ross",
    "noah": "Noah Reed",
    "zara": "Zara Khan",
    "leo": "Leo Park",
    "sofia": "Sofia Vale",
}
OK, UP, DOWN, LEFT, RIGHT, BACK = (
    Qt.Key_Select,
    Qt.Key_Up,
    Qt.Key_Down,
    Qt.Key_Left,
    Qt.Key_Right,
    Qt.Key_Back,
)


def crowd(*ids, others=0, viewers=None):
    return {
        "viewers": len(ids) + others if viewers is None else viewers,
        "watchers": [{"userId": uid, "who": NAMES[uid]} for uid in ids],
        "others": others,
    }


class Counting(unittest.TestCase):
    def test_people_count_and_not_their_players(self):
        told = audience(crowd("finn", "noah", others=2, viewers=9))
        self.assertEqual((told["count"], told["more"]), (4, 2))
        self.assertEqual([p["name"] for p in told["people"]], ["Finn Ross", "Noah Reed"])

    def test_without_names_it_is_the_number_of_players(self):
        for stream in ({"viewers": 5}, {"viewers": 5, "watchers": [], "others": 5}):
            told = audience(stream, "leo")
            self.assertEqual(told, {"count": 5, "people": [], "more": 0, "lines": [], "rest": ""})

    def test_nobody(self):
        self.assertEqual(audience({})["count"], 0)
        self.assertEqual(audience(crowd("finn", viewers=0))["people"], [])

    def test_twitch_knows_its_viewers_and_matty_does_not(self):
        told = audience(dict(crowd("finn", viewers=300), source="twitch"))
        self.assertEqual((told["count"], told["people"]), (300, []))

    def test_the_reader_comes_first_and_the_rest_as_they_came(self):
        told = audience(crowd("finn", "noah", "leo", "zara"), "leo")
        self.assertEqual([p["id"] for p in told["people"]], ["leo", "finn", "noah", "zara"])
        self.assertEqual([p["me"] for p in told["people"]], [True, False, False, False])

    def test_ever_fewer_words(self):
        for stream, lines in (
            (crowd("leo"), ["Only you"]),
            (crowd("leo", others=1), ["You and 1 more"]),
            (crowd("finn"), ["Finn Ross"]),
            (crowd("finn", "noah"), ["Finn Ross and Noah Reed", "Finn Ross and 1 more"]),
            (
                crowd("finn", "noah", "zara", "leo", "sofia", others=3),
                ["You, Finn Ross, Noah Reed and 5 more", "You, Finn Ross and 6 more", "You and 7 more"],
            ),
        ):
            with self.subTest(lines[0]):
                told = audience(stream, "leo")
                self.assertEqual(told["lines"], lines)
                self.assertTrue(lines[-1].endswith(told["rest"]))
                self.assertEqual(bool(told["rest"]), "more" in lines[-1])

    def test_nobody_is_the_reader_by_their_name(self):
        named = {"viewers": 1, "watchers": [{"userId": "finn", "who": "You"}]}
        self.assertEqual(audience(named, "leo")["lines"], ["You"])
        self.assertEqual(audience(named, "finn")["lines"], ["Only you"])
        named["watchers"][0]["who"] = "\u202eFinn\n\n Ross"
        self.assertEqual(audience(named, "leo")["lines"], ["Finn Ross"])

    def test_a_strange_answer_is_no_trouble(self):
        for strange in (None, "x", 4, True, [None, 3, "x", {}, {"userId": "a"}, {"userId": 3, "who": "A"}]):
            with self.subTest(strange):
                told = audience({"viewers": 2, "watchers": strange, "others": strange})
                self.assertEqual((told["count"], told["people"]), (2, []))
        for strange in (None, "2", 2.5, -4, True, []):
            with self.subTest(strange):
                self.assertEqual(audience({"viewers": strange})["count"], 0)
        twice = [
            {"userId": "a", "who": " A \n B "},
            {"userId": "a", "who": "C"},
            {"userId": "b", "who": "  "},
        ]
        told = audience({"viewers": 3, "watchers": twice})
        self.assertEqual([p["name"] for p in told["people"]], ["A B"])


class ByRemote(OnScreen, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def run_in(self, mode, check):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(os.environ, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home, HOME=home),
        )

        def probe(win, client):
            self.win, self.client, self.plugin = win, client, client.plugin
            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            QTest.qWait(250)
            self.mara, self.sofia = (dict(s) for s in self.plugin._snapshot["streams"][:2])
            self.watching("finn", "leo", "noah", others=2)
            check()

        self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)

    def watching(self, *ids, **more):
        """What the server says from now on of Mara's stream."""
        for key in ("viewers", "watchers", "others"):
            self.mara.pop(key, None)
        self.mara.update(crowd(*ids, **more))
        self.streams(self.mara, self.sofia)

    def streams(self, *rows):
        self.plugin._update(dict(self.plugin._snapshot, streams=[dict(row) for row in rows]))
        self.plugin._notify()
        QTest.qWait(80)

    def open_panel(self):
        self.qml("ui.showPlugin()")
        self.settle(lambda: self.find("streamWatchers0"))
        self.press(DOWN, at="pluginCard0")

    def play(self):
        player = self.plugin.player
        player._open("Mara Chen", handle=self.mara["handle"])
        QTest.qWait(80)
        picture = QImage(1280, 720, QImage.Format_RGB32)
        picture.fill(Qt.darkGreen)
        player.sink.setVideoFrame(QVideoFrame(picture))
        player._ready = True
        player.changed.emit()
        self.settle(lambda: self.find("playbackWatchers"))

    def gone(self):
        self.settle(lambda: not self.qml("extraUI.watchersOpen"))

    def open_profile(self):
        """From the list, of the second one in it."""
        self.press(OK, at="watcher-leo")
        self.press(DOWN, at="watcher-finn")
        self.press(OK)
        self.settle(lambda: self.focus().startswith("profile"))

    def still_on_the_profile(self):
        QTest.qWait(400)
        self.assertTrue(self.focus().startswith("profile"), self.focus())

    def faces(self, name):
        """How many are made, seen or not."""
        button = self.qml(FIND.replace("&& item.visible", "") % name)
        faces = button.findChild(QObject, "watcherFaces") if button else None
        return sum(child.property("person") is not None for child in faces.childItems()) if faces else 0

    def test_from_a_card_to_everybody_to_a_profile_and_back(self):
        def check():
            self.open_panel()
            self.assertEqual(self.words("streamWatchers0"), "You, Finn Ross, Noah Reed and 2 more")
            self.press(RIGHT, at="streamWatchers0")
            self.press(OK, at="watcher-leo")
            self.assertEqual(self.words("watcherCount"), "5 watching")
            self.assertEqual(self.words("watchersUnnamed"), "and 2 more people")
            self.press(DOWN, at="watcher-finn")
            self.press(OK)
            self.settle(lambda: self.focus().startswith("profile"))
            self.press(BACK, at="watcher-finn")
            self.press(DOWN, at="watcher-noah")
            self.press(DOWN, at="watcher-noah")
            self.press(BACK, at="streamWatchers0")
            self.assertTrue(self.qml("pluginPanel.visible"))
            self.press(LEFT, at="pluginCard0")

        self.run_in("Bigscreen", check)

    def test_the_remote_stays_where_it_is_while_people_come_and_go(self):
        def check():
            self.open_panel()
            self.press(RIGHT, at="streamWatchers0")
            self.watching("finn", "zara")
            self.on("streamWatchers0")
            self.assertEqual(self.words("streamWatchers0"), "Finn Ross and Zara Khan")
            self.press(OK, at="watcher-finn")
            self.press(DOWN, at="watcher-zara")
            self.watching("noah", "sofia", "zara", others=1)
            self.on("watcher-zara")
            self.assertEqual(self.words("watcherCount"), "4 watching")
            self.assertEqual(self.words("watchersUnnamed"), "and 1 more person")
            self.watching("noah", "sofia")
            self.on("watcher-sofia")
            self.assertIsNone(self.find("watchersUnnamed"))
            self.press(BACK, at="streamWatchers0")
            # An admin has switched the names off.
            self.press(OK, at="watcher-noah")
            self.streams(dict(self.mara, watchers=None, others=None, viewers=6), self.sofia)
            self.gone()
            self.on("pluginCard0")
            self.assertIsNone(self.find("streamWatchers0"))
            self.press(DOWN, at="pluginCard1")
            self.press(RIGHT, at="streamWatchers1")
            # The stream ends under the list of who watches it.
            self.press(OK, at="watcher-noah")
            self.streams(dict(self.mara, watchers=None, others=None, viewers=6))
            self.gone()
            self.on("pluginTab0")

        self.run_in("Bigscreen", check)

    def test_two_answers_at_once(self):
        def check():
            self.open_panel()
            self.press(RIGHT, at="streamWatchers0")
            for viewers in (6, 7):
                rows = [dict(self.mara, viewers=viewers), dict(self.sofia)]
                self.plugin._update(dict(self.plugin._snapshot, streams=rows))
            QTest.qWait(80)
            self.on("streamWatchers0")
            self.press(LEFT, at="pluginCard0")
            self.watching("noah", "leo")
            self.on("pluginCard0")

        self.run_in("Bigscreen", check)

    def test_a_profile_from_the_list_keeps_the_remote(self):
        def check():
            self.open_panel()
            self.press(RIGHT, at="streamWatchers0")
            idle = self.win.findChild(QObject, "watcherListIdle")
            idle.setProperty("interval", 200)
            self.open_profile()
            self.still_on_the_profile()
            self.press(BACK, at="watcher-finn")
            self.press(UP, at="watcher-leo")
            QTest.qWait(400)
            self.on("watcher-leo")
            idle.setProperty("interval", 15000)
            self.press(BACK, at="streamWatchers0")
            # Nobody is named any more.
            self.open_profile()
            self.watching(viewers=4)
            self.still_on_the_profile()
            self.press(BACK)
            self.gone()
            self.on("pluginCard0")
            # The stream ends.
            self.watching("finn", "leo")
            self.press(RIGHT, at="streamWatchers0")
            self.open_profile()
            self.streams(self.sofia)
            self.still_on_the_profile()
            self.press(BACK)
            self.gone()
            self.on("pluginTab0")

        self.run_in("Bigscreen", check)

    def test_a_stream_that_ends_behind_a_profile(self):
        def check():
            self.open_panel()
            self.play()
            self.press(LEFT, at="playbackMute")
            self.press(LEFT, at="playbackWatchers")
            self.assertTrue(self.qml("burnIn.busy"))
            self.open_profile()
            self.assertFalse(
                self.qml("burnIn.busy"), "What stands still over a stream is dimmed like a page"
            )
            self.streams(self.sofia)
            self.plugin.player.stop()
            self.settle(lambda: not self.qml("playback.expanded"))
            self.still_on_the_profile()
            self.press(BACK)
            self.gone()
            self.on("pluginTab0")

        self.run_in("Bigscreen", check)

    def test_the_page_changes_under_the_list(self):
        def check():
            self.open_panel()
            self.press(RIGHT, at="streamWatchers0")
            self.press(OK, at="watcher-leo")
            self.plugin.selectSection(1)
            self.press(BACK)
            self.gone()
            self.on("pluginTab1")
            self.press(LEFT, at="pluginTab0")
            self.press(DOWN, at="pluginCard0")
            self.press(RIGHT, at="streamWatchers0")
            self.press(OK, at="watcher-leo")
            self.qml("ui.openHome()")
            self.press(BACK)
            self.gone()
            self.on("homeResume")

        self.run_in("Bigscreen", check)

    def test_from_the_bar_of_a_stream(self):
        def check():
            self.play()
            self.press(BACK)
            self.settle(lambda: not self.qml("playback.expanded"))
            self.qml("playback.focusControls()")
            self.until(LEFT, "playbackWatchers")
            self.open_profile()
            self.press(BACK, at="watcher-finn")
            self.press(BACK, at="playbackWatchers")
            self.press(OK, at="watcher-leo")
            self.watching(viewers=4)
            self.gone()
            self.on("playbackMute")
            # From here the way leads to the chat, although the TV home is open behind it.
            self.assertTrue(self.qml("home.visible"))
            self.watching("finn", "leo")
            self.press(LEFT, at="playbackWatchers")
            self.open_profile()
            self.until(RIGHT, "profileMention")
            self.press(OK)
            QTest.qWait(400)
            self.on("composer")
            self.press(BACK)
            self.assertTrue(self.qml("chat.visible && chat.activeFocus"))

        self.run_in("Bigscreen", check)

    def test_watching_somebody_who_watches(self):
        """Watch in a profile fills the screen with that stream, and the remote is on it, wherever it came from."""

        def check():
            self.plugin.player.watch = lambda title, handle: self.plugin.player._open(title, handle=handle)
            self.client._demo = self.plugin._preview = False
            self.client.changed.emit()
            self.watching("sofia", "leo")

            def watch(page):
                self.settle(lambda: self.focus().startswith("profile"))
                self.until(DOWN, "watchProfile")
                self.press(OK)
                QTest.qWait(400)
                self.assertTrue(self.qml("playback.expanded"))
                self.assertEqual(self.plugin.player.handle, self.sofia["handle"])
                self.assertEqual(self.focus(), "playbackSurface")
                self.press(BACK)
                self.settle(lambda: not self.qml("playback.expanded"))
                self.on(page)

            for start in ("ui.openHome()", "ui.resumeChat()"):
                self.qml(start)
                self.play()
                self.press(LEFT, at="playbackMute")
                self.press(LEFT, at="playbackWatchers")
                self.press(OK, at="watcher-leo")
                self.press(DOWN, at="watcher-sofia")
                self.press(OK)
                watch("pluginTab0")
            self.press(DOWN, at="pluginCard0")
            self.press(RIGHT, at="streamWatchers0")
            self.press(OK, at="watcher-leo")
            self.press(DOWN, at="watcher-sofia")
            self.press(OK)
            watch("streamWatchers0")
            self.qml("ui.resumeChat(); ui.profile({id: 'sofia', username: 'sofia'})")
            watch("pluginTab0")

        self.run_in("Bigscreen", check)

    def test_a_message_that_the_server_refuses(self):
        def check():
            self.open_panel()
            self.play()
            self.press(LEFT, at="playbackMute")
            self.press(LEFT, at="playbackWatchers")
            self.open_profile()
            self.qml("extraUI.returnToChat()")  # All that Message does before the server has answered.
            QTest.qWait(400)
            self.on("pluginCard0")
            self.assertFalse(self.qml("playback.expanded"))

        self.run_in("Bigscreen", check)

    def test_names_and_faces_are_only_there_while_they_show(self):
        def check():
            self.assertEqual(self.faces("streamWatchers0"), 0)
            self.open_panel()
            self.assertEqual(self.faces("streamWatchers0"), 3)
            self.press(RIGHT, at="streamWatchers0")
            self.press(OK, at="watcher-leo")
            self.press(BACK, at="streamWatchers0")
            self.gone()
            roster = self.win.findChild(QObject, "watcherRows")
            self.assertEqual(roster.property("count"), 0)
            self.play()
            self.assertEqual(self.faces("playbackWatchers"), 3)
            self.assertEqual(self.faces("streamWatchers0"), 0, "The player is in front of them")
            # Another server would be asked for these pictures, and learn who is watching.
            self.qml("playback.awayFromOwner = true")
            self.assertIsNone(self.find("playbackWatchers"))
            self.assertEqual(self.faces("playbackWatchers"), 0)

        self.run_in("Bigscreen", check)

    def test_a_long_name_leaves_room_for_the_number(self):
        def check():
            with patch.dict(NAMES, finn="Maximiliane von Hohenstein-Wittelsbach zu Something"):
                self.watching("finn", "noah", others=4)
            self.play()
            self.assertRegex(self.words("playbackWatchers"), "^Maxi.*… and 5 more$")

        self.run_in("Bigscreen", check)

    def test_over_the_stream(self):
        def check():
            self.qml("chat.enter()")
            self.play()
            self.assertRegex(self.words("playbackWatchers"), "^You(, Finn Ross)? and [34] more$")
            self.assertIn("5 watching", self.words("playbackState"))
            self.press(LEFT, at="playbackMute")
            self.press(LEFT, at="playbackWatchers")
            self.press(OK, at="watcher-leo")
            roster, bar = self.box("watcherRows"), self.box("playbackWatchers")
            self.assertGreater(roster.left(), self.win.width() / 2, "It stands at the side")
            self.assertLess(roster.bottom(), bar.top())
            self.assertFalse(self.qml("playback.canHide"), "The controls stay while it is open")
            self.press(DOWN, OK)
            self.settle(lambda: self.focus().startswith("profile"))
            self.press(BACK, at="watcher-finn")
            self.press(BACK, at="playbackWatchers")
            self.assertTrue(self.qml("playback.expanded && playback.canHide"))
            # Left alone, it goes by itself.
            self.press(OK, at="watcher-leo")
            idle = self.win.findChild(QObject, "watcherListIdle")
            self.assertTrue(idle.property("running"))
            idle.setProperty("interval", 300)
            self.gone()
            self.on("playbackWatchers")
            # Nobody can be named any more, and OK must not meet a button that is gone.
            idle.setProperty("interval", 15000)
            self.press(OK, at="watcher-leo")
            self.watching(viewers=4)
            self.gone()
            self.on("playbackMute")
            self.assertIsNone(self.find("playbackWatchers"))
            self.assertIn("4 watching", self.words("playbackState"))

        self.run_in("Bigscreen", check)

    def test_writing_to_somebody_leads_to_the_chat_with_the_stream_in_its_bar(self):
        def check():
            self.qml("chat.enter()")
            self.play()
            self.press(LEFT, at="playbackMute")
            self.press(LEFT, at="playbackWatchers")
            self.press(OK, at="watcher-leo")
            self.press(DOWN, OK)
            self.settle(lambda: self.find("profileMention"))
            self.until(RIGHT, "profileMention")
            self.press(OK)
            self.on("composer")
            self.assertFalse(self.qml("playback.expanded || extraUI.watchersOpen"))
            self.assertTrue(self.plugin.player.active)
            self.assertIn("@", self.words("composer"))

        self.run_in("Bigscreen", check)

    def test_the_desktop_only_has_the_number(self):
        def check():
            self.qml("ui.showPlugin()")
            self.settle(lambda: self.find("pluginCard0"))
            self.assertIsNone(self.find("streamWatchers0"))
            self.player = self.plugin.player
            self.player._open("Mara Chen", handle=self.mara["handle"])
            QTest.qWait(80)
            self.assertIsNone(self.find("playbackWatchers"))
            self.assertNotIn("watching", self.words("playbackState"))
            self.assertEqual(self.faces("streamWatchers0") + self.faces("playbackWatchers"), 0)

        self.run_in("Desktop", check)


if __name__ == "__main__":
    unittest.main()
