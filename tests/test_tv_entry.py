"""Writing with the number keys of a remote, and the pages of a television that hold the fields."""

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import SIGNAL, QCoreApplication, QMetaObject, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine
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


class EveryIcon(unittest.TestCase):
    # Kept in KDE's drawing: those of SystemIcon.qml beside a status, and what only a window shows.
    OTHERS = {"applications-games", "video-television", "password-show", "password-hide"}

    def test_each_is_drawn_for_the_television(self):
        """KDE's own are thin there, or a blot."""
        name = re.compile(r'"([a-z]+(?:-[a-z0-9]+)+)"')
        drawn = set(re.findall(r'case "([^"]+)"', (QML / "MediaGlyph.qml").read_text()))
        seen = set()
        for page in sorted(QML.glob("*.qml")):
            if page.name == "MediaGlyph.qml":
                continue
            for line in page.read_text().splitlines():
                if re.search(r"\bglyph\b|\bicon\b|\baction\(", line):
                    seen |= {found for found in name.findall(line) if not found.startswith("chat-")}
        without = seen - drawn - self.OTHERS
        self.assertGreater(len(seen), 50)
        self.assertEqual(without, set(), "Give these a drawing in MediaGlyph.qml.")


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

    def find_child(self, name):
        """Also one that is not on screen."""
        return self.win.findChild(QObject, name)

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

    def test_the_sign_in_page_goes_on_with_ok(self):
        def probe():
            self.client._demo = self.client._signedIn = False
            self.addCleanup(setattr, self.client, "_signedIn", True)
            self.client.changed.emit()
            self.settle(lambda: self.find("mainActionButton"))
            self.until(DOWN, "mainActionButton")
            self.press(OK, at="address")
            self.find("address").setProperty("text", "https://chat.local.invalid")
            self.press(OK, at="serverName")
            # Nothing is saved before the button for that.
            self.press(OK, at="useDirectVoice")
            self.assertTrue(self.find("address"))
            self.press(OK, DOWN, at="voiceAddress")
            self.press(OK, at="voicePin")
            self.assertEqual(self.client.servers, [])

        self.run_window(probe)

    def test_a_password_keeps_every_digit(self):
        def probe():
            self.qml("voiceLogin.open()")
            self.page("voiceLogin")
            self.on("voiceUser")
            self.press(DOWN, at="voicePassword")
            self.press(Qt.Key_1, Qt.Key_2)
            self.press(RIGHT, at="entryKeyboard")
            self.press(Qt.Key_7, Qt.Key_8, at="voicePassword")
            self.assertEqual(self.words("voicePassword"), "1278")
            # There are no letters on the number keys here, so OK has to bring them.
            self.press(OK)
            self.settle(self.keyboard)

        self.run_window(probe)

    def test_without_the_number_pad_a_page_starts_beside_its_field(self):
        def probe():
            self.client.setting("tvKeypad", "Off")
            self.find_child("voiceUser").setProperty("text", "iris")
            self.qml("voiceLogin.open()")
            self.page("voiceLogin")
            # Not on the button that joins, where a second OK would send no password at all.
            self.on("entryKeyboard")
            self.assertFalse(self.asks())
            self.press(OK)
            self.settle(self.keyboard)

        self.run_window(probe)

    def form(self, *elements, text=""):
        """What an integration asks, as its dialog gets it."""
        self.client.extras.formOpened.emit(
            {"title": "Hand over", "introduction_text": text, "elements": list(elements)}
        )
        return self.page("integrationForm")

    def test_ok_that_arrives_as_enter_writes_no_empty_lines(self):
        def probe():
            self.form({"name": "why", "type": "textarea"}, {"name": "sure", "type": "bool"})
            area = self.win.activeFocusItem()
            self.press(Qt.Key_Return)
            self.assertEqual(area.property("text"), "")
            self.assertIsNot(self.win.activeFocusItem(), area)
            # On a keyboard a new line is still to be had.
            self.press(UP)
            QTest.keyClick(self.win, Qt.Key_Return, Qt.ShiftModifier)
            self.assertEqual(area.property("text"), "\n")

        self.run_window(probe)

    def test_a_form_says_whose_it_is_and_a_bare_question_starts_on_the_way_out(self):
        def probe():
            self.form()
            form = self.win.findChild(QObject, "integrationForm")
            self.assertRegex(form.property("over"), "^Form of an integration")
            self.assertEqual(self.win.activeFocusItem().property("text"), "Cancel")
            with patch.object(self.client.extras, "submit") as submit:
                self.press(OK)
                submit.assert_called_once_with({}, True)

        self.run_window(probe)

    def test_a_form_without_anything_to_fill_in_is_a_bare_question(self):
        def probe():
            self.form(
                {"type": "radio", "name": "r", "display_name": "R", "optional": True, "options": None}
            )
            self.assertEqual(self.win.activeFocusItem().property("text"), "Cancel")

        self.run_window(probe)

    def test_a_message_does_not_fill_its_menu(self):
        def probe():
            # However it is called, it is one line that says where it is from.
            name = "\n" * 12 + "Copy text" + "\n" * 12
            actions = [{"id": f"a{i}", "name": name} for i in range(24)] + [
                {"id": "z", "name": "x" * 20_000}
            ]
            post = self.client.posts[-1]["id"]
            self.client.raw[post]["props"] = {"attachments": [{"text": "x", "actions": actions}] * 20}
            self.client._render(changed={post})
            self.qml("ui.resumeChat()")
            QTest.qWait(150)
            self.client._demo = False
            self.addCleanup(setattr, self.client, "_demo", True)
            self.client.changed.emit()
            self.press(OK)
            menu = self.win.findChild(QObject, "messageActions")
            self.settle(lambda: menu.property("opened"))
            texts = [self.qml(f"itemAt({i}).text || ''", menu) for i in range(menu.property("count"))]
            self.assertEqual(texts.count("In this message: Copy text"), 10)
            self.assertEqual(len(self.client.posts[-1]["attachments"][0]["actions"][-1]["name"]), 64)
            self.assertEqual(texts.count("Copy text"), 1)
            self.client._demo = True

        self.run_window(probe)

    def test_a_choice_is_said_once(self):
        def probe():
            options = [{"text": name, "value": name.lower()} for name in ("Mara", "Finn", "Otto", "Iris")]
            self.form({"name": "who", "type": "select", "options": options})
            choice, said = self.win.activeFocusItem(), []
            QObject.connect(choice, SIGNAL("activated(int)"), said.append)
            self.press(OK, DOWN, DOWN, DOWN, OK)
            self.assertEqual(said, [choice.property("currentIndex")])
            self.assertIn(choice.property("currentValue"), ("otto", "iris"))
            self.assertFalse(self.qml("popup.visible", choice))

        self.run_window(probe)

    def test_what_a_radio_offers_is_there_once(self):
        def probe():
            options = [{"text": "Hand over to Mara", "value": "m"}, {"text": "Keep it", "value": "k"}]
            self.form({"name": "who", "type": "radio", "options": options})
            row = self.win.activeFocusItem()
            self.assertEqual(row.property("text"), "Hand over to Mara")
            self.assertEqual(row.property("contentItem").opacity(), 0)
            self.assertEqual(row.property("indicator").opacity(), 0)

        self.run_window(probe)

    def test_a_field_below_a_long_text_is_in_view(self):
        def probe():
            sheet = self.form({"name": "why"}, {"name": "when"}, text="Read this first.\n\n" * 24)
            field = self.win.activeFocusItem()
            for key in (None, DOWN, UP):
                if key:
                    self.press(key)
                with self.subTest(key=key):
                    item = self.win.activeFocusItem()
                    window = self.win.contentItem()
                    self.settle(
                        lambda: window.boundingRect().contains(item.mapRectToScene(item.boundingRect()))
                    )
            self.assertIs(self.win.activeFocusItem(), field)
            sheet.close()

        self.run_window(probe)

    def test_a_page_of_words_moves_with_the_arrows(self):
        def probe():
            plugins = [
                {
                    "id": f"p{n}",
                    "name": f"Plugin {n}",
                    "version": "1.0",
                    "description": "Does one thing. " * 9,
                }
                for n in range(14)
            ]
            self.qml("extraUI.plugins()")
            self.client.extras._set(installed=plugins)
            sheet = self.page("serverPlugins")
            self.on("pageCloseButton")
            self.press(*[DOWN] * 12)
            self.assertAlmostEqual(
                self.qml("flick.contentHeight - flick.height - flick.contentY", sheet), 0, delta=1
            )
            self.assertGreater(self.qml("flick.contentY", sheet), 300)
            self.press(*[UP] * 12, at="pageCloseButton")
            self.assertEqual(self.qml("flick.contentY", sheet), 0)

        self.run_window(probe)

    def test_what_goes_with_its_own_press_leaves_the_remote_nearby(self):
        def probe():
            self.qml("extraUI.editStatus()")
            self.page("statusSheet")
            self.on("statusText")
            self.find_child("statusEmojiName").setProperty("text", "partyparrot")
            self.press(LEFT, at="statusNoEmoji")
            # One of the server's own has no letter, and is there by its name.
            self.assertEqual(self.words("statusEmojiButton"), "partyparrot")
            self.press(OK, at="statusEmojiButton")
            self.assertEqual(self.words("statusEmojiButton"), "")

        self.run_window(probe)

    def test_a_held_ok_presses_nothing_on_the_page_it_opens(self):
        def probe():
            self.qml("ui.openHome()")
            pressed = []
            opener = self.find("homeSettings")
            QObject.connect(opener, SIGNAL("clicked()"), lambda: pressed.append(1))
            opener.forceActiveFocus(Qt.TabFocusReason)
            for repeat in (False, True, True):
                event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key_Select, Qt.NoModifier, "", repeat)
                QCoreApplication.sendEvent(self.win, event)
                QTest.qWait(40)
            self.assertEqual(pressed, [1])

        self.run_window(probe)

    def test_a_channel_that_is_never_made_keeps_nobody(self):
        def probe():
            self.qml("ui.search('channels')")
            self.on("finderQuery")
            self.press(DOWN, UP, RIGHT)
            self.until(RIGHT, "newChannelButton")
            self.press(OK)
            sheet = self.page("createChannel")
            self.find("channelDisplayName").setProperty("text", "Raids")
            with patch.object(type(self.client), "createChannel", lambda *_: None):
                sheet.submitted.emit()
            QTest.qWait(60)
            self.leaves(sheet)
            self.on("newChannelButton")

        self.run_window(probe)

    def test_a_made_channel_is_ready_to_be_written_in(self):
        def probe():
            self.qml("ui.search('channels')")
            self.settle(lambda: self.find("newChannelButton"))
            self.qml("click()", self.find("newChannelButton"))
            self.on("channelDisplayName")
            self.find("channelDisplayName").setProperty("text", "Raids")
            for _ in range(4):
                QTest.keyClick(self.win, Qt.Key.Key_Tab)
            self.press(Qt.Key.Key_Space)
            self.settle(lambda: not self.qml("finder.visible"))
            QTest.qWait(300)
            self.on("composer")

        self.run_window(probe, "Desktop", (1250, 830))

    def test_a_layout_chosen_while_it_runs_leaves_every_control_whole(self):
        def faces():
            self.qml("extraUI.editStatus()")
            sheet = self.win.findChild(QObject, "statusSheet")
            self.settle(lambda: sheet.property("opened"))
            choice, field = self.find("statusExpiry"), self.find("statusText")
            self.qml("popup.open()", choice)
            QTest.qWait(60)
            said = {
                "list": round(self.qml("popup.width", choice)),
                "drop-down": choice.property("background").isVisible(),
                "frame": field.property("background").isVisible(),
                "letters": field.property("font").pixelSize(),
                "start": field.property("leftPadding"),
                "button": self.find("chooseStatusEmoji").property("background").isVisible(),
            }
            self.qml("popup.close()", choice)
            sheet.close()
            self.settle(lambda: not sheet.property("visible"))
            return said

        def probe():
            before = faces()
            for mode in ("Bigscreen", "Desktop"):
                self.client.setting("mode", mode)
                self.settle(lambda: self.client.bigscreen == (mode == "Bigscreen"))
                QTest.qWait(200)
            self.assertEqual(faces(), before)
            self.assertTrue(before["drop-down"] and before["frame"] and before["button"])

        self.run_window(probe, "Desktop", (1250, 830))

    def test_a_dialog_has_its_size_back_after_a_visit_to_the_television(self):
        openers = {
            "serverSwitcher": "",
            "directPane": "ui.directVoice()",
            "soundboard": "soundboard.open()",
            "reactionDefaults": "reactionDefaults.open()",
        }

        def sizes():
            self.win.resize(1250, 830)
            QTest.qWait(100)
            said = {}
            for name, opener in openers.items():
                if opener:
                    self.qml(opener)
                else:
                    QMetaObject.invokeMethod(self.win.findChild(QObject, name), "open")
                sheet = self.win.findChild(QObject, name) or self.qml(name)
                self.settle(lambda: sheet.property("opened"))
                QTest.qWait(60)
                said[name] = [round(sheet.property(key)) for key in ("width", "height", "topPadding")]
                sheet.close()
                self.settle(lambda: not sheet.property("visible"))
            self.qml("ui.settings()")
            self.settle(lambda: self.qml("preferences.opened"))
            QTest.qWait(100)
            for name, parts in {
                "choice_mode": ("background",),
                "option_members": ("indicator",),
            }.items():
                face = self.find(name)
                said[name] = [
                    face.property(part).isVisible() and face.property(part).opacity() > 0 for part in parts
                ]
            self.qml("preferences.close()")
            self.settle(lambda: not self.qml("preferences.visible"))
            return said

        def probe():
            before = sizes()
            for mode in ("Bigscreen", "Desktop"):
                self.client.setting("mode", mode)
                self.settle(lambda: self.client.bigscreen == (mode == "Bigscreen"))
                QTest.qWait(200)
            self.assertEqual(sizes(), before)
            self.assertTrue(all(before["choice_mode"] + before["option_members"]))

        self.run_window(probe, "Desktop", (1250, 830))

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

    def test_the_buttons_of_the_mumble_page_are_in_the_order_they_are_seen(self):
        def probe():
            self.client._demo = False
            self.addCleanup(setattr, self.client, "_demo", True)
            self.client.changed.emit()
            self.qml("ui.directVoice()")
            self.page("directPane")
            # Left at the start of a field leads to them, and Down past the last row as well.
            self.win.activeFocusItem().setProperty("text", "voice.local.invalid")
            self.win.activeFocusItem().setProperty("cursorPosition", 0)
            self.press(LEFT)
            self.assertEqual(self.win.activeFocusItem().property("text"), "Join muted")
            self.press(DOWN)
            self.assertEqual(self.win.activeFocusItem().property("text"), "Save address")
            self.press(UP)
            self.assertEqual(self.win.activeFocusItem().property("text"), "Join muted")
            self.press(UP, at="voiceCloseButton")
            self.client._demo = True

        self.run_window(probe)

    def test_the_rooms_of_a_call_are_beside_its_buttons(self):
        def probe():
            voice = QQmlEngine.contextForObject(self.win).contextProperty("mumble")
            voice.rooms = {0: {"name": "Villa"}} | {
                n: {"name": name, "parent": 0, "position": n}
                for n, name in enumerate(("Lobby", "Games", "Music"), 1)
            }
            voice.users = {7: {"name": "iris", "channel_id": 2}, 8: {"name": "mara", "channel_id": 2}}
            voice.session, voice.current, voice.socket = 7, 2, Mock()
            self.addCleanup(setattr, voice, "socket", None)
            voice.changed.emit()
            voice.rosterChanged.emit()
            self.qml("ui.directVoice()")
            self.page("directPane")
            self.on("directVoiceLeaveButton")
            self.press(RIGHT, at="directRoom2")
            self.press(DOWN, at="directRoom3")
            self.press(UP, UP, UP, at="directRoom0")
            with patch.object(voice, "move") as move:
                self.press(OK)
            move.assert_called_once_with(0)
            self.press(UP, at="voiceCloseButton")
            self.press(DOWN, at="directVoiceLeaveButton")
            voice.socket = voice.session = None
            voice.changed.emit()

        self.run_window(probe)

    def test_what_an_integration_asks_is_in_the_menu_of_its_message(self):
        actions = [
            {"id": "approve", "name": "Approve", "type": "button"},
            {"id": "off", "name": "Not now", "type": "button", "disabled": True},
            {
                "id": "who",
                "name": "Hand over to",
                "type": "select",
                "options": [{"text": "Mara", "value": "m"}, {"text": "Finn", "value": "f"}],
            },
            {"id": "whom", "name": "Tell", "type": "select", "data_source": "users"},
        ]

        def menu(to):
            self.press(OK)
            self.settle(lambda: self.win.findChild(QObject, "messageActions").property("opened"))
            # A second OK that comes late lands here.
            self.assertEqual(self.win.activeFocusItem().property("text"), "Reply in thread")
            for _ in range(8):
                if self.win.activeFocusItem().property("text") == to:
                    return
                self.press(DOWN)
            self.fail(f"{to} is not in the menu")

        def chosen():
            return self.win.activeFocusItem().property("text")

        def probe():
            post = self.client.posts[-1]["id"]
            self.client.raw[post]["props"] = {"attachments": [{"text": "Ready", "actions": actions}]}
            self.client._render(changed={post})
            self.qml("ui.resumeChat()")
            QTest.qWait(150)
            # The demo runs nothing, so it offers nothing either.
            self.client._demo = False
            self.addCleanup(setattr, self.client, "_demo", True)
            self.client.changed.emit()
            with patch.object(self.client.extras, "action") as action:
                menu("In this message: Approve")
                self.press(OK)
                action.assert_called_once_with(post, "approve", "", False)
                action.reset_mock()
                QTest.qWait(150)
                menu("In this message: Hand over to")
                self.press(OK)
                answers = self.win.findChild(QObject, "messageAnswers")
                self.settle(lambda: answers.property("opened"))
                # Another OK that comes late chooses nothing.
                self.press(OK)
                action.assert_not_called()
                self.settle(lambda: answers.property("currentIndex") == 0)
                self.press(DOWN, OK)
                action.assert_called_once_with(post, "who", "f", True)
                action.reset_mock()
                QTest.qWait(150)

                # People come from the server, and what else comes from it leaves the remote in its place.
                extras, source = self.client.extras, f"{self.client.teamId}:users"
                with patch.object(extras, "loadOptions"):
                    menu("In this message: Tell")
                    self.press(OK)
                    self.settle(lambda: answers.property("opened"))
                people = [{"text": f"@u{i}", "value": f"u{i}"} for i in range(6)]
                extras._set(options={source: people})
                self.settle(lambda: chosen() == "@u0")
                self.press(DOWN, DOWN)
                extras._set(pending=[])
                QTest.qWait(60)
                self.assertEqual(chosen(), "@u2")

                # It is about a message of this chat, and ends with it.
                other = next(c["id"] for c in self.client.channels if c["id"] != self.client.channelId)
                self.client.selectChannel(other)
                self.settle(lambda: not answers.property("visible"))
                self.press(DOWN, OK)
                action.assert_not_called()
            self.client._demo = True

        self.run_window(probe)

    def test_a_window_on_the_desktop_keeps_its_small_dialogs(self):
        def probe():
            self.qml("extraUI.editStatus()")
            sheet = self.win.findChild(QObject, "statusSheet")
            self.settle(lambda: sheet.property("opened"))
            self.assertLess(sheet.property("width"), 700)
            self.assertFalse(self.find("pageTitle") or self.find("entryKeyboard"))

        self.run_window(probe, "Desktop", (1250, 830))
