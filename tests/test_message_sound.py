"""Which new messages make a sound, and when Plasma keeps it quiet. Nothing is played on the host."""

import os
import struct
import tempfile
import unittest
import wave
from unittest.mock import Mock, patch

from gi.repository import Gio, GLib
from PySide6.QtCore import QObject
from PySide6.QtGui import QWindow
from PySide6.QtMultimedia import QSoundEffect
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty import message_sound
from matty.__main__ import _window
from matty.config import Config
from matty.message_sound import MessageSound
from tools import generate_ui_sounds as score

Status = QSoundEffect.Status
NOTIFICATIONS = """<node><interface name="org.freedesktop.Notifications">
<property name="Inhibited" type="b" access="read"/></interface></node>"""
PROPERTIES = """<node><interface name="org.freedesktop.DBus.Properties"><method name="Get">
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/>
</method></interface></node>"""


class Recording(unittest.TestCase):
    def test_file_is_the_score(self):
        with wave.open(message_sound.SOUND.toLocalFile()) as audio:
            self.assertEqual(
                (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()), (48000, 1, 2)
            )
            count = audio.getnframes()
            pcm = audio.readframes(count)
        self.assertEqual(pcm, score.render("new", score.MESSAGE))
        frames = struct.unpack(f"<{count}h", pcm)
        self.assertEqual((frames[0], frames[-1]), (0, 0))
        self.assertLess(count, 48000 / 2)
        # Above the interface cues, and still far below speech.
        self.assertTrue(0.1 < max(map(abs, frames)) / 32767 < 0.25)


class Playing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.clock = self.enterContext(patch.object(message_sound, "monotonic", return_value=10.0))
        outputs = self.enterContext(patch.object(message_sound, "QMediaDevices"))
        self.device = outputs.defaultAudioOutput.return_value
        self.device.id.return_value = b"speakers"
        self.device.isNull.return_value = False
        self.effects = []
        factory = self.enterContext(patch.object(message_sound, "QSoundEffect"))
        factory.Status = Status
        factory.side_effect = self.make_effect
        self.sound = MessageSound()
        self.addCleanup(self.sound.stop)

    def make_effect(self, device, parent):
        effect = Mock()
        effect.status.return_value = Status.Loading
        self.effects.append(effect)
        return effect

    def ready(self, effect):
        effect.status.return_value = Status.Ready
        effect.statusChanged.connect.call_args.args[0]()

    def desktop(self):
        flags = Gio.DBusConnectionFlags
        bus = Gio.DBusConnection.new_for_address_sync(
            os.environ["DBUS_SESSION_BUS_ADDRESS"],
            flags.AUTHENTICATION_CLIENT | flags.MESSAGE_BUS_CONNECTION,
            None,
            None,
        )
        self.addCleanup(bus.close_sync, None)
        return bus

    def claim(self, bus):
        args = GLib.Variant("(su)", ("org.freedesktop.Notifications", 4))
        name = "org.freedesktop.DBus"
        flags = Gio.DBusCallFlags.NONE
        bus.call_sync(name, "/org/freedesktop/DBus", name, "RequestName", args, None, flags, 2000, None)

    def test_one_sound_for_a_burst(self):
        self.sound.play(False)
        effect = self.effects[0]
        self.ready(effect)
        for i in range(8):
            self.clock.return_value = 10 + i * 0.2
            self.sound.play(False)
        effect.play.assert_called_once()
        self.clock.return_value = 12.1
        self.sound.play(False)
        self.assertEqual(effect.play.call_count, 2)
        self.assertEqual(len(self.effects), 1)

    def test_no_late_sound_and_none_without_an_output(self):
        self.device.isNull.return_value = True
        self.sound.play(False)
        self.assertEqual(self.effects, [])
        self.device.isNull.return_value = False
        self.clock.return_value = 20.0
        self.sound.play(False)
        self.clock.return_value = 23.0
        self.ready(self.effects[0])
        self.effects[0].play.assert_not_called()
        self.sound.play(False)
        self.effects[0].play.assert_called_once()
        self.device.id.return_value = b"headphones"
        self.clock.return_value = 30.0
        self.sound.play(False)
        self.effects[0].stop.assert_called()
        self.sound.stop()
        self.ready(self.effects[1])
        self.effects[1].play.assert_not_called()

    def test_do_not_disturb(self):
        def played(wait=300):
            self.clock.return_value += 5
            before = sum(e.play.call_count for e in self.effects)
            self.sound.play(True)
            for effect in self.effects:
                self.ready(effect)
            QTest.qWait(wait)
            for effect in self.effects:
                self.ready(effect)
            return sum(e.play.call_count for e in self.effects) - before

        # Nobody shows notifications, as in a minimal qube.
        self.assertEqual(played(), 1)
        bus = self.desktop()
        quiet = [True]
        node = Gio.DBusNodeInfo.new_for_xml(NOTIFICATIONS)
        bus.register_object(
            "/org/freedesktop/Notifications",
            node.interfaces[0],
            None,
            lambda *_: GLib.Variant("b", quiet[0]),
            None,
        )
        self.claim(bus)
        self.assertEqual(played(), 0)
        quiet[0] = False
        self.assertEqual(played(), 1)
        quiet[0] = True
        self.assertEqual(played(), 0)
        # Matty itself fills the screen, so Plasma's answer would be about Matty.
        self.clock.return_value += 5
        before = sum(e.play.call_count for e in self.effects)
        self.sound.play(False)
        self.assertEqual(sum(e.play.call_count for e in self.effects), before + 1)

    def test_a_busy_desktop_gets_time_to_answer(self):
        bus, calls = self.desktop(), []
        node = Gio.DBusNodeInfo.new_for_xml(PROPERTIES)
        path = "/org/freedesktop/Notifications"
        bus.register_object(path, node.interfaces[0], lambda *args: calls.append(args[-1]), None, None)
        self.claim(bus)
        self.enterContext(patch.object(message_sound, "LATE", 0.6))
        for answer, wait, sounds in ((True, 450, 0), (False, 450, 1), (None, 900, 0)):
            with self.subTest(answer):
                self.clock.return_value += 5
                before = sum(e.play.call_count for e in self.effects)
                self.sound.play(True)
                QTest.qWait(wait)
                self.assertEqual(len(calls), 1)
                call = calls.pop()
                if answer is not None:
                    call.return_value(GLib.Variant("(v)", (GLib.Variant("b", answer),)))
                    QTest.qWait(100)
                for effect in self.effects:
                    self.ready(effect)
                self.assertEqual(sum(e.play.call_count for e in self.effects) - before, sounds)


class Rules(unittest.TestCase):
    def test_setting_video_call_and_dictation(self):
        app = QApplication.instance() or QApplication([])
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home))
        played = []
        self.enterContext(patch.object(MessageSound, "play", lambda _, ask: played.append(ask)))

        def probe(win, client):
            def heard(important):
                played.clear()
                client.incoming.emit(important)
                return len(played)

            client.demo()
            QTest.qWait(200)
            self.assertEqual((heard(False), heard(True)), (1, 1))
            client.setting("messageSounds", "Mentions")
            self.assertEqual((heard(False), heard(True)), (0, 1))
            client.setting("messageSounds", "Off")
            self.assertEqual((heard(False), heard(True)), (0, 0))
            client.setting("messageSounds", "Everything")
            self.assertEqual(client.settings["messageSounds"], "Off")
            client.setting("messageSounds", "All")
            client.setting("notifications", False)
            self.assertEqual((heard(False), heard(True)), (0, 0))
            client.setting("notifications", True)
            choice = win.findChild(QObject, "choice_messageSounds")
            self.assertEqual(choice.property("currentIndex"), 0)
            played.clear()
            choice.activated.emit(1)
            self.assertEqual((client.settings["messageSounds"], played), ("Mentions", [False]))
            choice.activated.emit(2)
            self.assertEqual((client.settings["messageSounds"], played), ("Off", [False]))

        self.assertEqual(_window(app, Config(), "Desktop", probe=probe), 0)

    def test_a_picture_left_open_behind_another_app(self):
        app = QApplication.instance() or QApplication([])
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home))
        played = []
        self.enterContext(patch.object(MessageSound, "play", lambda _, ask: played.append(ask)))
        picture = '[{id:"file1",name:"a.png",mime:"image/png",kind:"image"}]'

        # A television shows a notification for the message there, so it is heard too.
        for mode, behind in (("Bigscreen", 1), ("Desktop", 0)):

            def probe(win, client, mode=mode, behind=behind):
                def heard():
                    played.clear()
                    client.incoming.emit(False)
                    return len(played)

                client.demo()
                win.requestActivate()
                QTest.qWait(200)
                expr = QQmlExpression(
                    QQmlEngine.contextForObject(win), win, f"chat.viewer.present({picture},0)"
                )
                expr.evaluate()
                self.assertFalse(expr.hasError(), expr.error().toString())
                QTest.qWait(200)
                self.assertTrue(win.isActive() and win.property("mediaSurface"))
                self.assertEqual(heard(), 0)
                other = QWindow()
                other.show()
                other.requestActivate()
                QTest.qWait(200)
                self.assertFalse(win.isActive())
                self.assertEqual(heard(), behind, mode)
                other.destroy()

            self.assertEqual(_window(app, Config(), mode, probe=probe), 0)


if __name__ == "__main__":
    unittest.main()
