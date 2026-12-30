"""RC-6 keys delivered by Qt, including remapped regular keyboard events."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config, validate
from matty.extra_admin import PASSWORD_CLASSES, PASSWORD_EXTENDED, make_password
from matty.keypad import Keypad, translated
from matty.keypad_words import KEYS, TOPICS
from tools.build_keypad import conversation_counts
from tools.keypad_corpus import PARTITIONS, samples


def press(win, key, *, repeat=False):
    if isinstance(key, tuple):
        scan, symbol = key
        event = QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, scan, symbol, 0, "", repeat)
    else:
        text = key if isinstance(key, str) else ""
        event = QKeyEvent(QEvent.KeyPress, ord(key) if text else key, Qt.NoModifier, text, repeat)
    QCoreApplication.sendEvent(win, event)
    QTest.qWait(8)


def sequence(win, keys):
    for key in keys:
        press(win, key)


class RemoteInput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                HOME=str(self.home),
                XDG_CONFIG_HOME=str(self.home),
                XDG_CACHE_HOME=str(self.home),
            )
        )

    def test_dictionary_and_fallback(self):
        pad = Keypad()
        self.assertEqual(pad.words("43556")[0], "hello")
        self.assertEqual(pad.words("62889")[0], "matty")
        self.assertEqual(pad.words("4663")[:3], ["good", "home", "gone"])
        self.assertEqual(pad.words("96753")[0], "world")
        for value in ("", "1", "2" * 21, "98/8"):
            self.assertFalse(pad.words(value))
        self.assertEqual(pad.words("9" * 18), ["9" * 18])
        with patch.object(Path, "read_text", side_effect=FileNotFoundError):
            self.assertEqual(Keypad().words("222"), ["222"])

    def test_native_scan_and_symbol_normalization(self):
        for scan, symbol, key in [
            (360, 0, Qt.Key_Select),
            (0, 0x10081160, Qt.Key_Select),
            (182, 0, Qt.Key_Escape),
            (0, 0x10081200, Qt.Key_0),
            (529, 0, Qt.Key_9),
            (530, 0, Qt.Key_Asterisk),
            (0, 0x1008120B, Qt.Key_NumberSign),
            (410, 0, Qt.Key_ChannelUp),
            (0, 0x10081193, Qt.Key_ChannelDown),
            (0, 0x1008116A, Qt.Key_Guide),
            (0, 0x10081166, Qt.Key_Info),
            (0, 0x1008FFA5, Qt.Key_Yellow),
            (176, 0, Qt.Key_AudioRewind),
        ]:
            event = QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, scan, symbol, 0)
            self.assertEqual(translated(event), key)

    def test_inflected_words_completions_and_context(self):
        pad = Keypad()
        self.assertEqual(pad.words("8378464")[:2], ["testing", "vesting"])
        self.assertEqual(pad.words("83784")[:2], ["testi", "testing"])
        self.assertEqual(pad.words("837846")[0], "testin")
        for word in (
            "tried",
            "typing",
            "tested",
            "tests",
            "trying",
            "working",
            "chatting",
            "messaging",
            "streaming",
            "playing",
            "downloaded",
            "headphones",
            "joining",
            "uploading",
            "don't",
            "can't",
            "let's",
            "you're",
            "we'll",
        ):
            digits = word.translate(
                str.maketrans("abcdefghijklmnopqrstuvwxyz", "22233344455566677778889999", "'")
            )
            self.assertIn(word, pad.words(digits), word)
        self.assertEqual(pad.words("4663", "GOING")[0], "home")
        self.assertEqual(pad.words("4663", "sounds")[0], "good")
        self.assertEqual(pad.words("26", "i")[0], "am")
        self.assertEqual(pad.words("87", "join")[0], "us")
        self.assertEqual(pad.words("2665", "this")[0], "book")
        self.assertEqual(pad.words("2665")[0], "cool")

    def test_next_word_is_optional_and_clear_undoes_one_suggestion(self):
        def probe(win, c):
            field, pad = self.chat(win, c)
            sequence(win, "7330")
            self.assertEqual(c.currentDraft(), "see ")
            self.assertTrue(pad.property("offering"))
            press(win, "*")
            self.assertEqual(c.currentDraft(), "see you")
            sequence(win, "0*")
            self.assertEqual(c.currentDraft(), "see you later")
            press(win, "*")
            self.assertEqual(c.currentDraft(), "see you soon")
            press(win, Qt.Key_Left)
            self.assertEqual(c.currentDraft(), "see you later")
            press(win, Qt.Key_Backspace)
            self.assertEqual(c.currentDraft(), "see you ")
            sequence(win, "8378464")
            self.assertEqual(c.currentDraft(), "see you testing")
            self.assertTrue(field.hasActiveFocus())
            self.assertFalse(pad.property("offering"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_t9_accept_space_next_and_send(self):
        def probe(win, c):
            field, pad = self.chat(win, c)
            for ok in (Qt.Key_Right, Qt.Key_Select, Qt.Key_Return, (360, 0x10081160)):
                field.selectAll()
                sequence(win, "733")
                press(win, ok)
                self.assertEqual(c.currentDraft(), "see ")
                self.assertTrue(pad.property("offering") and field.hasActiveFocus())
                press(win, ok, repeat=True)
                self.assertTrue(field.hasActiveFocus())
                press(win, "*")
                press(win, ok)
                self.assertEqual(c.currentDraft(), "see you ")
                press(win, "*")
                self.assertEqual(c.currentDraft(), "see you later")
            press(win, Qt.Key_Return)
            self.assertEqual(c.currentDraft(), "see you later ")
            press(win, Qt.Key_Return)
            QTest.qWait(240)
            self.assertEqual(c.posts[-1]["message"], "see you later")
            self.assertFalse(c.currentDraft())

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_t9_zero_punctuation_undo_and_switching(self):
        def probe(win, c):
            field, pad = self.chat(win, c)
            sequence(win, "43556")
            press(win, Qt.Key_Select)
            sequence(win, "096753")
            self.assertEqual(c.currentDraft(), "hello world")
            press(win, Qt.Key_Right)
            sequence(win, "111")
            self.assertEqual(c.currentDraft(), "hello world?")
            press(win, Qt.Key_Select)
            self.assertEqual(c.currentDraft(), "hello world?")
            field.selectAll()
            sequence(win, "7330*8378464")
            self.assertEqual(c.currentDraft(), "see you testing")
            press(win, Qt.Key_Select)
            self.assertEqual(c.currentDraft(), "see you testing ")
            press(win, Qt.Key_Backspace)
            self.assertEqual(c.currentDraft(), "see you testing")
            field.selectAll()
            sequence(win, "4663*6659")
            self.assertEqual(c.currentDraft(), "home only")
            field.selectAll()
            sequence(win, "83784*6659")
            self.assertEqual(c.currentDraft(), "testing only")
            field.select(0, 7)
            sequence(win, "8378")
            press(win, Qt.Key_Select)
            self.assertEqual(c.currentDraft(), "test only")
            field.selectAll()
            sequence(win, "43556")
            press(win, Qt.Key_Select)
            press(win, (411, 0))
            QTest.qWait(180)
            self.assertFalse(pad.property("spaced"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_chat_context_and_prefix_completion(self):
        pad = Keypad()
        for context, expected in (
            ("i dont", "know"),
            ("I don’t", "know"),
            ("i’ll be", "there"),
            ("join the voice", "channel"),
            ("can u", "hear"),
            ("please send me", "the"),
            ("be right", "back"),
            ("just got", "back"),
        ):
            with self.subTest(context=context):
                choices = pad.nextWords(context)
                self.assertEqual(choices[0], expected)
                self.assertLessEqual(len(choices), 3)
                self.assertEqual(len(set(choices)), len(choices))
        self.assertEqual(pad.nextWords("@name"), [])
        self.assertEqual(pad.nextWords("12345"), [])
        self.assertEqual(pad.words("56", "i dont"), ["lo", "know", "56"])
        self.assertEqual(pad.words("56"), ["lo", "56"])
        self.assertEqual(pad.words("24", "the voice")[:3], ["ah", "ai", "channel"])

    def test_chat_training_split_and_phrase_boundaries(self):
        buckets = [i for partition in PARTITIONS.values() for i in partition]
        self.assertEqual(sorted(buckets), list(range(256)))
        self.assertEqual(PARTITIONS["holdout"], range(50, 256))
        archive = self.home / "untrusted.zip"
        archive.write_bytes(b"unexpected archive")
        with self.assertRaises(ValueError):
            list(samples(archive, "train"))
        counts = conversation_counts(
            [
                ["i", "dont", "know", "i", "dont", "know"],
                ["you", "|", "know"],
                ["chat", "unknownword", "room"],
                ["i", "don't", "know"],
            ]
        )
        self.assertEqual(counts["i.don't"]["know"], 2)
        self.assertEqual(counts["^i"]["know"], 2)
        self.assertFalse(counts["^you"])
        self.assertFalse(counts["^chat"])
        self.assertFalse(counts["you"])
        self.assertFalse(counts["chat"])

    def test_chat_continuations_and_intervening_words(self):
        pad = Keypad()
        self.assertIn("meeting", pad.nextWords("on our"))
        self.assertIn("later", pad.nextWords("call taylor"))
        self.assertIn("tomorrow", pad.nextWords("see taylor"))
        self.assertEqual(pad.nextWords("see you"), ["later", "soon", "at"])
        self.assertEqual(pad.nextWords("call. taylor"), [])
        self.assertEqual(pad.nextWords("call @taylor"), [])
        self.assertEqual(pad.nextWords("call 123"), [])
        self.assertEqual(pad._context, sorted(pad._context))

    def test_blended_continuations_and_remote_phrases(self):
        pad = Keypad()
        self.assertIn("going", pad.nextWords("are"))
        self.assertEqual(pad.nextWords("on our")[0], "way")
        self.assertEqual(pad.nextWords("can you hear")[0], "me")
        self.assertEqual(pad.nextWords("are u still")[0], "there")
        self.assertEqual(pad.nextWords("share the")[0], "link")
        self.assertEqual(pad.nextWords("testing the")[0], "mic")
        self.assertEqual(pad.words("52", "call taylor")[:2], ["la", "later"])
        self.assertEqual(pad.words("86", "see taylor")[:2], ["to", "tomorrow"])
        self.assertNotIn("tomorrow", pad.words("86", "see @taylor"))

    def test_contextual_completion_and_digit_undo_in_draft(self):
        def probe(win, c):
            field, pad = self.chat(win, c)
            field.insert(0, "i dont ")
            sequence(win, "56*")
            self.assertEqual(c.currentDraft(), "i dont know")
            press(win, Qt.Key_Backspace)
            self.assertEqual(pad.property("sequence"), "5")
            sequence(win, "6*0")
            self.assertEqual(c.currentDraft(), "i dont know ")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_questions_and_sparse_conversations(self):
        pad = Keypad()
        for context, expected in (
            ("how are you", "doing"),
            ("hey where are u", "now"),
            ("when are you", "free"),
            ("what are we", "playing"),
            ("when can you", "join"),
            ("can you", "hear"),
            ("i dont know", "if"),
            ("join mumble", "now"),
            ("mute your", "mic"),
        ):
            self.assertEqual(pad.nextWords(context)[0], expected, context)
        self.assertIn("is", pad.nextWords("my controller"))
        self.assertIn("at", pad.nextWords("next thursday"))
        self.assertIn("today", pad.words("86", "how are you"))
        self.assertNotIn("today", pad.words("86", "where are you"))

    def test_intervening_word_counts_are_never_suggestions(self):
        pad = Keypad()
        # A rare second word used to expose counts such as "to:2" from ^new.
        self.assertIn("to", pad.nextWords("new frobnicator"))
        for line in pad._context:
            if line.startswith("^"):
                context = line.split()[0][1:] + " frobnicator"
                for word in pad.nextWords(context):
                    self.assertRegex(word, "^[a-z]+(?:'[a-z]+)?$", context)

    def test_sparse_index_at_boundaries_and_last_row(self):
        source = "2 a\n22 ab\n222 abc\n2222 abba\n23 ad\n3 d\n9 y"
        for size in (3, 5, 6, 8, 11, 12, 29, 128):
            pad = Keypad()
            pad._BLOCK = size
            with patch.object(Path, "read_text", return_value=source):
                for row in source.splitlines():
                    key, token = row.split()
                    self.assertEqual(pad.words(key), [token, key], (key, size))
                self.assertEqual(pad.words("29"), ["29"])
                self.assertEqual(pad.words("99"), ["99"])

    def test_continuations_for_chat_voice_and_meetups(self):
        pad = Keypad()
        for context, expected in (
            ("talk to you", "later"),
            ("give me a", "minute"),
            ("the server is", "down"),
            ("my mic is", "muted"),
            ("the new", "channel"),
            ("whats going", "on"),
            ("push to", "talk"),
        ):
            self.assertEqual(pad.nextWords(context)[0], expected)
        self.assertIn("channel", pad.words("24", "the new"))
        self.assertEqual(pad.words("86", "good luck")[:3], ["to", "tomorrow", "today"])
        self.assertNotIn("tomorrow", pad.words("86", "good @friend"))
        for line in pad._context:
            if line.startswith("#"):
                key, *words = line.split()
                for word in words:
                    self.assertTrue(word.translate(KEYS).startswith(key[1:]))
                    self.assertGreaterEqual(len(word.translate(KEYS)), 4)

    def test_aggregate_topics_prefixes_and_openings_respect_boundaries(self):
        rows = conversation_counts(
            [
                ["go", "home", "safe", "go", "home", "again"],
                ["|", "go", "home"],
                ["phone", "works", "headset", "works"],
                ["headset", "works"],
                ["unknownword", "headset", "works"],
            ]
        )
        self.assertEqual(rows["!go"], {"home": 1})
        self.assertEqual(rows["!go.home"], {"safe": 1})
        self.assertEqual(rows["!headset"], {"works": 1})
        self.assertEqual(rows[TOPICS["phone"][0]], {"works": 3})
        self.assertEqual(rows["#46"]["home"], 2)
        self.assertFalse(any("unknownword" in counts for counts in rows.values()))

    def test_remote_two_digit_completion_after_weak_context(self):
        def probe(win, c):
            field, _ = self.chat(win, c)
            field.insert(0, "good luck ")
            sequence(win, "86*")
            self.assertEqual(c.currentDraft(), "good luck tomorrow")
            press(win, Qt.Key_Select)
            self.assertEqual(c.currentDraft(), "good luck tomorrow ")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_chat_shortcuts_keep_the_draft_style_local(self):
        pad = Keypad()
        for context, expected in (
            ("how r", "u"),
            ("when r u", "free"),
            ("wat r u", "doing"),
            ("c u", "later"),
            ("omw", "home"),
            ("idk", "if"),
            ("lmk", "when"),
            ("anyone wanna", "play"),
            ("you are on", "mute"),
            ("the invite", "link"),
            ("having trouble", "with"),
            ("how are", "you"),
        ):
            choices = pad.nextWords(context)
            self.assertEqual(choices[0], expected, context)
            self.assertEqual(len(set(choices)), len(choices))
        # A complete curated strip should not load either word file.
        self.assertIsNone(pad._context)
        self.assertIsNone(pad._index)
        self.assertNotIn("u", pad.nextWords("you r"))
        self.assertEqual(pad.nextWords("@name lmk"), [])
        self.assertEqual(pad.nextWords("idk 123"), [])
        self.assertEqual(pad.words("86", "see Taylor")[:3], ["to", "tomorrow", "today"])
        self.assertEqual(pad.words("8378464", "omw")[:2], ["testing", "vesting"])

    def test_remote_accepts_consecutive_shortcut_suggestions_and_undo(self):
        def probe(win, c):
            field, _ = self.chat(win, c)
            field.insert(0, "how r")
            sequence(win, "0*0*")
            self.assertEqual(c.currentDraft(), "how r u doing")
            press(win, Qt.Key_Backspace)
            self.assertEqual(c.currentDraft(), "how r u ")
            self.assertTrue(field.hasActiveFocus())

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_remote_completes_different_questions_without_crossing_punctuation(self):
        def probe(win, c):
            field, _ = self.chat(win, c)
            for start, expected in (
                ("how are ", "doing"),
                ("where are ", "now"),
                ("where. are ", "going"),
                ("where\nare ", "going"),
            ):
                field.setProperty("text", start)
                field.setProperty("cursorPosition", len(start))
                sequence(win, "9680*")
                self.assertEqual(c.currentDraft(), start + "you " + expected)
                press(win, Qt.Key_Backspace)
                self.assertEqual(c.currentDraft(), start + "you ")

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_testing_on_remote_and_ephemeral_choice(self):
        def probe(win, c):
            field, pad = self.chat(win, c)
            for d in "8378464":
                press(win, (520 + int(d), 0x10081200 + int(d)))
            self.assertEqual(c.currentDraft(), "testing")
            press(win, "*")
            self.assertEqual(c.currentDraft(), "vesting")
            sequence(win, "08378464")
            self.assertEqual(c.currentDraft(), "vesting vesting")
            press(win, (411, 0))
            QTest.qWait(170)
            sequence(win, "83784")
            self.assertEqual(c.currentDraft(), "testi")
            press(win, "*")
            self.assertEqual(c.currentDraft(), "testing")
            press(win, Qt.Key_Backspace)
            self.assertEqual(c.currentDraft(), "test")
            sequence(win, "464")
            self.assertEqual(c.currentDraft(), "testing")
            press(win, Qt.Key_Return)
            self.assertFalse(pad.property("pending"))
            field.selectAll()
            sequence(win, "4646404663")
            self.assertEqual(c.currentDraft(), "going home")
            field.selectAll()
            sequence(win, "3668")
            self.assertEqual(c.currentDraft(), "don't")
            press(win, Qt.Key_Backspace)
            self.assertEqual(len(c.currentDraft()), 3)
            self.assertTrue(field.hasActiveFocus())

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_offline_defaults_are_validated_and_exported(self):
        path = self.home / "offline.json"
        cfg = Config(template=True)
        for choice in ("Multi-tap", "Predictive", "Digits", "Off"):
            cfg.settings["tvKeypad"] = choice
            path.write_bytes(cfg.public())
            self.assertEqual(Config(path, True).settings["tvKeypad"], choice)
        with self.assertRaises(ValueError):
            validate({"settings": {"tvKeypad": "custom"}})

    def chat(self, win, c):
        win.showNormal()
        win.resize(1280, 720)
        win.requestActivate()
        c.demo()
        QTest.qWait(250)
        if c.bigscreen:
            press(win, Qt.Key_Return)
            QTest.qWait(200)
        return win.findChild(QObject, "composer"), win.findChild(QObject, "tvKeypad")

    def test_predictive_selection_and_changing_workspace(self):
        def probe(win, c):
            field, pad = self.chat(win, c)
            sequence(win, "4355604663")
            self.assertEqual(c.currentDraft(), "hello good")
            self.assertTrue(field.hasActiveFocus() and pad.property("shown"))
            press(win, (0, 0x1008120A))
            self.assertEqual(c.currentDraft(), "hello home")
            press(win, Qt.Key_Backspace)
            self.assertEqual(pad.property("sequence"), "466")
            press(win, (523, 0))
            press(win, (523, 0), repeat=True)
            self.assertEqual(c.currentDraft(), "hello good")
            press(win, Qt.Key_Return)
            press(win, Qt.Key_Return, repeat=True)
            self.assertFalse(pad.property("pending"))
            self.assertEqual(c.currentDraft(), "hello good ")
            field.select(0, 5)
            sequence(win, "96753")
            self.assertEqual(c.currentDraft(), "world good ")
            field.setProperty("cursorPosition", 0)
            self.assertFalse(pad.property("pending"))
            press(win, "4")
            self.assertEqual(c.currentDraft(), "iworld good ")
            old = c.channelId
            press(win, (411, 0))
            QTest.qWait(180)
            self.assertNotEqual(c.channelId, old)
            self.assertFalse(pad.property("shown"))
            self.assertEqual(c.currentDraft(), "")
            press(win, (410, 0))
            QTest.qWait(180)
            self.assertEqual(c.channelId, old)
            self.assertEqual(c.currentDraft(), "iworld good ")
            press(win, (407, 0))
            self.assertTrue(field.hasActiveFocus())
            press(win, (408, 0))
            QTest.qWait(180)
            self.assertTrue(win.findChild(QObject, "chatExpressions").property("visible"))
            press(win, (411, 0))
            self.assertEqual(c.channelId, old)
            press(win, Qt.Key_Close)
            QTest.qWait(240)
            press(win, (409, 0))
            QTest.qWait(200)
            self.assertTrue(win.findChild(QObject, "finderQuery").hasActiveFocus())
            sequence(win, "43556")
            self.assertEqual(win.findChild(QObject, "finderQuery").property("text"), "hello")
            press(win, Qt.Key_Escape)
            QTest.qWait(180)
            press(win, (406, 0))
            self.assertTrue(win.property("tvLanding"))
            press(win, (373, 0))
            self.assertTrue(win.property("showNav") and not win.property("tvLanding"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_remote_chat_keeps_draft_clear_of_keyboards(self):
        def probe(win, c):
            field, _ = self.chat(win, c)
            keyboard = win.findChild(QObject, "tvKeyboard")
            choices = win.findChild(QObject, "keypadSuggestions")
            field.forceActiveFocus()
            # Custom HP mapping (Enter), Qt Select and raw XF86OK.
            for key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select, (360, 0x10081160)):
                press(win, key)
                self.assertTrue(field.hasActiveFocus())
                self.assertFalse(keyboard.property("visible"))
                self.assertFalse(self.app.inputMethod().queryFocusObject(Qt.ImEnabled, None))
            sequence(win, "43556")
            self.assertTrue(choices.isVisible())
            self.assertLess(choices.y() + choices.height(), win.height() - field.property("draftSpace"))
            press(win, Qt.Key_Return)
            self.assertEqual(c.currentDraft(), "hello ")
            self.assertFalse(keyboard.property("visible"))
            # The custom mapping may have no Menu key available.
            press(win, Qt.Key_Right)
            self.assertEqual(win.activeFocusItem().objectName(), "chat-keyboard")
            press(win, Qt.Key_Return)
            QTest.qWait(190)
            self.assertEqual(win.activeFocusItem().objectName(), "tvKeyboardKeys")
            press(win, Qt.Key_Return)
            sequence(win, "096753")
            self.assertEqual(c.currentDraft(), "hello q world")
            for w, h in ((960, 540), (1280, 720), (1920, 1080)):
                win.resize(w, h)
                QTest.qWait(120)
                self.assertTrue(choices.isVisible())
                self.assertLess(choices.y() + choices.height(), keyboard.property("y"))
                bottom = keyboard.property("y") + keyboard.property("height")
                cursor = field.mapToScene(field.property("cursorRectangle").center())
                self.assertLess(bottom, cursor.y())
                self.assertLess(cursor.y(), win.height())
            press(win, Qt.Key_Escape)
            QTest.qWait(190)
            self.assertTrue(field.hasActiveFocus())
            self.assertEqual(c.currentDraft(), "hello q world")
            # Qt toggles input-method support itself when a send temporarily
            # makes a TextArea read-only. Remote entry must stay in effect.
            for busy in (True, False):
                c._sending = busy
                c.changed.emit()
                self.assertEqual(field.property("readOnly"), busy)
                self.assertFalse(self.app.inputMethod().queryFocusObject(Qt.ImEnabled, None))
            c.setting("tvKeypad", "Off")
            self.assertTrue(self.app.inputMethod().queryFocusObject(Qt.ImEnabled, None))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_multi_tap_timeout_and_editor_safety(self):
        def probe(win, c):
            field, pad = self.chat(win, c)
            sequence(win, [(0, 0x1008120B), "2", "2", Qt.Key_Right, "2", "8"])
            self.assertEqual(c.currentDraft(), "bat")
            QTest.qWait(1210)
            press(win, "8")
            self.assertEqual(c.currentDraft(), "batt")
            sequence(win, "#999011")
            self.assertEqual(c.currentDraft(), "battY ,")
            sequence(win, "#12300")
            self.assertEqual(c.currentDraft(), "battY ,12300")
            press(win, Qt.Key_Clear)
            self.assertEqual(c.currentDraft(), "battY ,1230")
            c.setting("tvKeypad", "Off")
            sequence(win, "2244")
            self.assertEqual(c.currentDraft(), "battY ,12302244")
            self.assertFalse(pad.property("shown"))
            c.setting("tvKeypad", "Multi-tap")
            press(win, Qt.Key_Menu)
            QTest.qWait(190)
            self.assertEqual(win.activeFocusItem().objectName(), "tvKeyboardKeys")
            sequence(win, "22")
            self.assertTrue(c.currentDraft().endswith("44b"))
            # Clear takes the last character back here too, once the letter is settled.
            QTest.qWait(1210)
            press(win, Qt.Key_Clear)
            press(win, Qt.Key_Clear)
            self.assertEqual(c.currentDraft(), "battY ,1230224")
            press(win, Qt.Key_Escape)
            QTest.qWait(200)
            self.assertTrue(field.hasActiveFocus())
            self.assertFalse(pad.property("shown"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_literal_secret_pin_and_mfa_and_masked_keyboard(self):
        def probe(win, c):
            win.requestActivate()
            QTest.qWait(180)
            expr = QQmlExpression(
                QQmlEngine.contextForObject(win),
                win,
                'setup.login(client.saveServer("Home","chat.example.org",""))',
            )
            expr.evaluate()
            self.assertFalse(expr.hasError())
            QTest.qWait(190)
            pad = win.findChild(QObject, "tvKeypad")
            for name in ("loginMfa", "loginSecret"):
                field = win.findChild(QObject, name)
                field.forceActiveFocus()
                sequence(win, ["4", "4", "5", (520, 0)])
                self.assertEqual(field.property("text"), "4450")
                self.assertFalse(pad.property("shown"))
                press(win, (360, 0x10081160))
                QTest.qWait(210)
                sequence(win, "23")
                self.assertEqual(field.property("text"), "445023")
                self.assertEqual(win.findChild(QObject, "keyboardPreview").property("text"), "••••••")
                press(win, Qt.Key_Clear)
                self.assertEqual(field.property("text"), "44502")
                self.assertFalse(pad.property("shown"))
                press(win, Qt.Key_Escape)
                QTest.qWait(190)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_the_remote_types_a_password_that_matty_made(self):
        def probe(win, c):
            win.requestActivate()
            QTest.qWait(180)
            context = QQmlEngine.contextForObject(win)
            QQmlExpression(
                context, win, 'setup.login(client.saveServer("Home","chat.example.org",""))'
            ).evaluate()
            QTest.qWait(190)
            field = win.findChild(QObject, "loginSecret")
            field.forceActiveFocus()
            press(win, Qt.Key_Select)
            QTest.qWait(210)
            self.assertEqual(win.activeFocusItem().objectName(), "tvKeyboardKeys")
            keyboard = win.findChild(QObject, "tvKeyboard")

            def lines():
                value, _ = QQmlExpression(context, keyboard, "JSON.stringify(labels)").evaluate()
                return json.loads(value)

            def go(row, col):
                """There with the arrows of the remote, then OK."""
                for name, key, places in (("row", Qt.Key_Down, 5), ("col", Qt.Key_Right, 10)):
                    for _ in range(places):
                        if keyboard.property(name) != (row if name == "row" else col):
                            press(win, key)
                self.assertEqual((keyboard.property("row"), keyboard.property("col")), (row, col))
                press(win, Qt.Key_Select)

            def turn(page, upper):
                for _ in range(2):
                    if keyboard.property("page") != page:
                        go(4, 1 if page in ("letters", "symbols") else 2)
                if keyboard.property("upper") != upper and page in ("letters", "accents"):
                    go(4, 0)
                self.assertEqual(keyboard.property("page"), page)

            # Where every character is, found by looking through all pages.
            places = {}
            for page in ("letters", "symbols", "accents", "signs"):
                for upper in (False, True):
                    turn(page, upper)
                    for row, line in enumerate(lines()[:4]):
                        self.assertEqual(len(line), 10)
                        for col, character in enumerate(line):
                            places.setdefault(character, (page, upper, row, col))
            self.assertFalse(set("".join(PASSWORD_CLASSES) + PASSWORD_EXTENDED) - set(places))
            press(win, Qt.Key_Escape)
            QTest.qWait(190)
            self.assertTrue(field.hasActiveFocus())
            self.assertEqual(field.property("text"), "")

            press(win, Qt.Key_Select)
            QTest.qWait(210)
            # It opens with the small letters again.
            self.assertEqual(lines()[1], list("qwertyuiop"))
            made = make_password()
            for character in made:
                page, upper, row, col = places[character]
                turn(page, upper)
                go(row, col)
            self.assertEqual(field.property("text"), made)
            # Backspace and Done have kept their place at the end of the last row.
            go(4, 4)
            self.assertEqual(field.property("text"), made[:-1])
            go(4, 5)
            QTest.qWait(190)
            self.assertTrue(field.hasActiveFocus())

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_desktop_numeric_keys_are_literal(self):
        def probe(win, c):
            field, pad = self.chat(win, c)
            field.forceActiveFocus()
            self.assertTrue(self.app.inputMethod().queryFocusObject(Qt.ImEnabled, None))
            self.assertFalse(win.findChild(QObject, "chat-keyboard").isVisible())
            sequence(win, "43556#*")
            self.assertEqual(c.currentDraft(), "43556#*")
            self.assertFalse(pad.property("shown"))

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)
