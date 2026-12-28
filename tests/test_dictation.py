"""One press of the dictation key, with a made-up microphone and recognizer."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QBuffer, QIODevice, QObject
from PySide6.QtMultimedia import QtAudio
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from matty.dictation import Dictation, Hush, spoken_names

RECOGNIZER = """
import json, os, sys, time
assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"
names = json.loads(sys.stdin.buffer.readline())
sound = sys.stdin.buffer.read()
time.sleep(len(sound) / 1000)
print(json.dumps({"final": " ".join([*names, str(len(sound))]) if any(sound) else ""}))
"""


class Names(unittest.TestCase):
    def test_people_and_rooms_as_single_words(self):
        client = Mock()
        client.channels = [
            {"display_name": "Movie Night 🎬"},
            {"display_name": "Lounge"},
            {"display_name": None},
            {},
        ]
        client.members = [
            {"username": "victor_v2", "nickname": "", "first_name": "Victor", "last_name": "O'Hara"},
            {"username": "zoé", "first_name": "Zoé"},
            {"username": "al", "nickname": "lounge"},
        ]
        self.assertEqual(spoken_names(client), ["Movie", "Night", "Lounge", "Victor", "Hara"])
        client.members = [{"username": "a" * 3 + chr(97 + i // 26) + chr(97 + i % 26)} for i in range(600)]
        self.assertEqual(len(spoken_names(client)), 400)


class Session(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "model.int8.onnx").touch()
        (root / "worker.py").write_text(RECOGNIZER)
        self.enterContext(patch("matty.dictation.MODEL", root))
        self.enterContext(patch("matty.dictation.find_spec"))
        self.enterContext(patch("matty.dictation._WORKER", root / "worker.py"))
        self.sound = QBuffer()
        self.sound.open(QIODevice.ReadWrite)
        self.mic = Mock()
        self.mic.start.return_value = self.sound
        self.mic.state.return_value = QtAudio.State.ActiveState
        self.enterContext(patch("matty.dictation.microphone", return_value=self.mic))
        self.owner = QObject()
        self.speech = Dictation(self.owner)
        self.speech.names = lambda: ["Finn"]
        self.speech.hush = self.hush = Mock()
        self.addCleanup(self.speech.close)
        self.commits, self.notices = QSignalSpy(self.speech.committed), QSignalSpy(self.speech.notice)

    def say(self, data):
        at = self.sound.pos()
        self.sound.seek(self.sound.size())
        self.sound.write(data)
        self.sound.seek(at)
        self.speech._capture()

    def test_the_last_word_after_the_key_is_released(self):
        self.speech.start()
        self.assertTrue(self.speech.listening and self.speech.capturing and self.speech.busy)
        self.assertFalse(self.speech.hearing)
        self.hush.assert_called_once_with(True)
        self.say(b"\x00\x10" * 100)
        self.assertTrue(self.speech.hearing)
        self.speech.finish()
        self.assertFalse(self.speech.listening)
        # Still open for a moment, and a second release changes nothing.
        self.assertTrue(self.speech.capturing)
        self.speech.finish()
        self.mic.stop.assert_not_called()
        self.say(b"\x00\x10" * 50)
        self.assertTrue(self.commits.wait(5000))
        self.mic.stop.assert_called_once_with()
        self.assertEqual(self.commits.at(0), ["Finn 300"])
        self.assertEqual([c.args for c in self.hush.call_args_list], [(True,), (False,)])
        self.assertFalse(self.speech.busy or self.speech.capturing or self.speech.hearing)

    def test_pressed_again_during_the_last_moment(self):
        self.speech.start()
        self.say(b"\x00\x10" * 100)
        self.speech.finish()
        self.speech.start()
        self.assertTrue(self.speech.listening)
        QTest.qWait(400)
        self.assertTrue(self.speech.listening)
        self.say(b"\x00\x10" * 50)
        self.speech.finish()
        self.assertTrue(self.commits.wait(5000))
        self.mic.start.assert_called_once_with()
        self.assertEqual(self.commits.at(0), ["Finn 300"])

    def test_pressed_again_while_the_text_is_finished(self):
        def press(size):
            self.speech.start()
            self.assertTrue(self.speech.listening)
            self.say(b"\x00\x10" * size)

        def release():
            self.speech.finish()
            self.speech._tail.stop()
            self.speech._finish()
            self.assertTrue(self.speech.busy)
            self.assertFalse(self.speech.capturing)

        press(400)
        release()
        press(50)
        self.assertTrue(self.commits.wait(5000))
        # The first text is there, and the second recording still runs.
        self.assertTrue(self.speech.listening)
        self.assertFalse(self.speech._deadline.isActive())
        self.say(b"\x00\x10" * 250)
        release()
        press(10)
        release()
        # The short one is ready first and waits for its turn.
        while self.speech.busy:
            self.assertTrue(self.commits.wait(5000))
        self.assertEqual([self.commits.at(n)[0] for n in range(3)], ["Finn 800", "Finn 600", "Finn 20"])
        self.assertFalse(self.speech._deadline.isActive())
        self.assertEqual(self.notices.count(), 0)

    def test_a_silent_microphone_is_named_as_the_reason(self):
        for data, words in ((bytes(200), "silent"), (b"", "silent"), (b"\x00\x10" + bytes(200), None)):
            with self.subTest(size=len(data)):
                self.speech.start()
                self.say(data)
                self.speech.finish()
                if words:
                    self.assertTrue(self.notices.wait(5000))
                    self.assertIn(words, self.notices.at(self.notices.count() - 1)[0])
                else:
                    self.assertTrue(self.commits.wait(5000))

    def test_cancel_during_the_last_moment(self):
        self.speech.start()
        self.speech.finish()
        self.speech.cancel()
        self.assertFalse(self.speech.capturing)
        self.hush.assert_called_with(False)
        QTest.qWait(400)
        self.assertEqual(self.commits.count() + self.notices.count(), 0)
        self.speech.start()
        self.assertTrue(self.speech.listening)

    def test_text_fits_the_draft_around_the_cursor(self):
        for before, text, after, result in (
            ("", "The film.", "", "The film."),
            ("ok", "The film.", "", " the film."),
            ("ok.", "The film.", "", " The film."),
            ("see you", "In the morning.", "!", " in the morning"),
            ("ask ", "Will Smith.", "at nine", "Will Smith "),
            ("and ", "We are there.", " at nine", "we are there"),
            ("Hi! ", "Really?", " Yes", "Really?"),
            ("First\n", "The second.", "", "The second."),
            ("Hello all\n\n", "We are live.", "", "We are live."),
            ("see ", "The film.", "\nregards", "the film."),
        ):
            with self.subTest(before=before, after=after):
                self.assertEqual(self.speech.fitted(before, text, after), result)

    def test_playback_is_silent_only_while_the_microphone_is_open(self):
        client = Mock()
        first = client.playback
        hush = Hush(client)
        hush(True)
        first.hush.assert_called_once_with(True)
        client.playback = Mock()
        hush(False)
        first.hush.assert_called_with(False)
        client.twitch.hush.assert_called_with(False)
        client.playback.hush.assert_not_called()
        hush(False)
        self.assertEqual(first.hush.call_count, 2)


if __name__ == "__main__":
    unittest.main()
