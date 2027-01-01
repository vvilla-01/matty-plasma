"""Writing with the number keys of a remote, and the pages of a television that hold the fields."""

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QMetaObject, QObject, Qt
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config

if __package__:
    from .on_screen import OnScreen
else:
    from on_screen import OnScreen

QML = Path(__file__).parents[1] / "matty/qml"
UP, DOWN, LEFT, RIGHT = Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right
OK, BACK = Qt.Key_Select, Qt.Key_Back
FIELDS = r"(?<![\w.])((?:[A-Z]\w*\.)?(?:\w*Text(?:Field|Area|Input|Edit)|SearchField|PasswordField))\s*\{"
CHOICES = r"(?<![\w.])((?:[A-Z]\w*\.)?(?:ComboBox|SpinBox))\s*\{"


def parts(source, kinds):
    """Every object of these kinds: its line, its type and what is between its braces."""
    for found in re.finditer(kinds, source):
        depth, end = 1, found.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(source[end], 0)
            end += 1
        yield source.count("\n", 0, found.start()) + 1, found[1], source[found.end() : end - 1]


class EveryField(unittest.TestCase):
    def test_each_keeps_plasmas_keyboard_away(self):
        """It comes up over whatever has the focus and accepts an input method."""
        seen, bare = 0, []
        for page in sorted(QML.glob("*.qml")):
            source = page.read_text()
            for line, kind, inside in parts(source, FIELDS):
                if "readOnly: true" in inside:
                    continue
                seen += 1
                if not re.search(r"RemoteEntry|EntryFace|remotePad\.remoteEditor", inside):
                    bare.append(f"{page.name}:{line} {kind}")
            # One that can be written in is a field as well.
            bare += [
                f"{page.name}:{line} {kind}"
                for line, kind, inside in parts(source, CHOICES)
                if "editable: true" in inside
            ]
        self.assertGreater(seen, 4)
        self.assertEqual(bare, [], "Use EntryField or EntryArea, or put a RemoteEntry inside.")


class Television(OnScreen, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))

    def run_window(self, probe, mode="Bigscreen", size=(1280, 720)):
        def start(win, client):
            self.win, self.client = win, client
            win.showNormal()
            win.resize(*size)
            win.requestActivate()
            client.demo()
            QTest.qWait(250)
            probe()

        self.assertEqual(_window(self.app, Config(), mode, probe=start), 0)

    def asks(self):
        """Whether Plasma would show its keyboard for what has the focus."""
        return bool(self.win.activeFocusItem().flags() & QQuickItem.Flag.ItemAcceptsInputMethod)

    def keyboard(self):
        return bool(self.find("tvKeyboardKeys"))

    def page(self, name):
        """This dialog fills the screen, and its way out is at the top right."""
        sheet = self.win.findChild(QObject, name) or self.qml(name)
        self.settle(lambda: sheet.property("opened"))
        QTest.qWait(60)
        size = [round(sheet.property(part)) for part in ("x", "y", "width", "height")]
        self.assertEqual(size, [0, 0, self.win.width(), self.win.height()], name)
        return sheet

    def leaves(self, sheet):
        self.press(BACK)
        self.settle(lambda: not sheet.property("visible"))

    def test_number_keys_write_without_a_keyboard(self):
        def probe():
            self.qml("ui.search('channels')")
            QTest.qWait(150)
            self.on("finderQuery")
            self.assertFalse(self.asks())
            self.press(DOWN, UP, RIGHT)
            self.until(RIGHT, "newChannelButton")
            self.press(OK)
            sheet = self.page("createChannel")
            self.on("channelDisplayName")
            self.assertFalse(self.asks())
            # Two words, as in chat. OK takes the word, and the next one goes on.
            self.press(Qt.Key_4, Qt.Key_2, Qt.Key_6, Qt.Key_3)
            self.assertEqual(self.words("channelDisplayName"), "game")
            self.press(OK, OK, at="channelPurpose")
            self.assertFalse(self.asks() or self.keyboard())
            self.press(OK, at="channelPrivate")
            self.press(DOWN, at="pageSubmit")
            self.press(RIGHT, at="channelPrivate")
            self.press(UP, UP, at="channelDisplayName")
            # The keyboard is one press past the text.
            self.press(RIGHT, at="entryKeyboard")
            self.press(OK)
            self.settle(self.keyboard)
            self.press(BACK)
            self.settle(lambda: not self.keyboard())
            self.assertTrue(sheet.property("opened"))
            self.leaves(sheet)
            self.on("newChannelButton")

        self.run_window(probe)

    def test_without_the_number_pad_ok_opens_the_keyboard(self):
        def probe():
            self.client.setting("tvKeypad", "Off")
            self.qml("ui.search('channels')")
            QTest.qWait(150)
            self.on("finderQuery")
            self.assertTrue(self.asks())
            self.press(OK)
            self.settle(self.keyboard)

        self.run_window(probe)

    def test_forms_and_lists_fill_the_screen(self):
        pages = {
            "editSheet": "extraUI.editProfile()",
            "statusSheet": "extraUI.editStatus()",
            "memberPane": "extraUI.members()",
            "serverSwitcher": "",
            "directPane": "ui.directVoice()",
            "voiceLogin": "voiceLogin.open()",
            "soundboard": "soundboard.open()",
            "reactionDefaults": "reactionDefaults.open()",
        }

        def probe():
            for name, opener in pages.items():
                with self.subTest(name):
                    if opener:
                        self.qml(opener)
                    else:
                        QMetaObject.invokeMethod(self.win.findChild(QObject, name), "open")
                    sheet = self.page(name)
                    start = self.win.activeFocusItem()
                    self.assertIsNotNone(start)
                    self.assertFalse(self.asks())
                    # Whatever is on it, the arrows lead to the way out.
                    out = {"reactionDefaults": "finishReactions", "directPane": "voiceCloseButton"}
                    if name == "memberPane":
                        # Two buttons are side by side there.
                        self.until(UP, "memberSearch")
                        self.press(RIGHT)
                    self.until(DOWN if name == "reactionDefaults" else UP, out.get(name, "pageCloseButton"))
                    self.leaves(sheet)
                    self.qml("ui.openHome()")
                    QTest.qWait(60)

        self.run_window(probe)

    def test_a_window_on_the_desktop_keeps_its_small_dialogs(self):
        def probe():
            self.qml("extraUI.editStatus()")
            sheet = self.win.findChild(QObject, "statusSheet")
            self.settle(lambda: sheet.property("opened"))
            self.assertLess(sheet.property("width"), 700)
            self.assertFalse(self.find("pageTitle") or self.find("entryKeyboard"))

        self.run_window(probe, "Desktop", (1250, 830))
