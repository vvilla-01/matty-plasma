import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from gi.repository import Gio
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from matty.lock_controls import PLAYER, ROOT, CallControls, MediaRow, interface_xml, plasma_controller


class Client(QObject):
    prefs = Signal()
    feedback = Signal(str)
    template = isDemo = False


class Router(QObject):
    changed = Signal()


def call():
    return SimpleNamespace(
        active=True,
        connected=True,
        muted=True,
        deafened=False,
        restricted=False,
        busy=False,
        leave=Mock(),
        muteMicrophone=Mock(),
        toggleMute=Mock(),
    )


class CallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = Client()
        self.client.settings = {"lockControls": True}
        self.router = Router()
        self.router.call = self.voice = call()
        self.clock = self.enterContext(patch("matty.lock_controls.time.monotonic", return_value=1))
        self.watcher = self.enterContext(patch("matty.lock_controls.ScreenWatcher"))
        self.row = self.enterContext(patch("matty.lock_controls.MediaRow"))
        self.controls = CallControls(self.client, self.router)
        self.addCleanup(self.controls.close)

    def test_only_during_call_and_lock(self):
        self.row.assert_not_called()
        self.controls.lock(True)
        self.row.assert_called_once()
        self.controls.lock(False)
        self.row.return_value.close.assert_called_once()
        self.controls.command("Pause")
        self.voice.muteMicrophone.assert_not_called()
        self.voice.active = False
        self.router.changed.emit()
        self.watcher.return_value.close.assert_called_once()
        self.controls.lock(True)
        self.row.assert_called_once()

    def test_unavailable_in_demo_template_and_opted_out(self):
        self.controls.close()
        self.watcher.reset_mock()
        self.client.isDemo = True
        self.router.changed.emit()
        self.client.isDemo = False
        self.client.template = True
        CallControls(self.client, self.router)
        self.client.settings["lockControls"] = False
        self.client.prefs.emit()
        self.watcher.assert_not_called()

    def test_unmute_requires_prior_call_permission_and_two_deliberate_plays(self):
        self.controls.lock(True)
        self.controls.togglePermission()
        self.controls.command("PlayPause")
        self.clock.return_value += 1
        self.controls.command("Play")
        self.voice.toggleMute.assert_not_called()
        self.controls.lock(False)
        self.controls.togglePermission()
        self.controls.lock(True)
        self.controls.command("Play")
        self.controls.command("Play")
        self.voice.toggleMute.assert_not_called()
        self.clock.return_value += 1
        self.controls.command("PlayPause")
        self.voice.toggleMute.assert_called_once()
        self.controls.lock(False)
        self.assertFalse(self.controls.unmuteAllowed)

    def test_idempotent_pause_and_pending_unmute(self):
        self.controls.lock(True)
        self.controls.command("Pause")
        self.voice.micPending = True
        self.controls.command("PlayPause")
        self.voice.micPending = False
        self.voice.muted = False
        self.controls.command("PlayPause")
        self.assertEqual(self.voice.muteMicrophone.call_count, 3)
        self.voice.toggleMute.assert_not_called()

    def test_disconnect_and_voice_restrictions_revoke_unmute(self):
        for attr, value in (
            ("holdMode", True),
            ("restricted", True),
            ("connected", False),
            ("deafened", True),
        ):
            self.controls.togglePermission()
            self.controls.lock(True)
            self.controls.command("Play")
            setattr(self.voice, attr, value)
            self.router.changed.emit()
            self.assertFalse(self.controls.unmuteAllowed)
            self.assertFalse(self.controls.confirm)
            self.clock.return_value += 1
            self.controls.command("Play")
            self.voice.toggleMute.assert_not_called()
            self.controls.lock(False)
            setattr(self.voice, attr, not value)

    def test_hangup_expiration_and_original_call(self):
        self.controls.lock(True)
        self.controls.command("Next")
        self.clock.return_value += 5
        self.controls.command("Next")
        self.voice.leave.assert_not_called()
        self.router.changed.emit()
        self.clock.return_value += 1
        self.controls.command("Next")
        self.voice.leave.assert_called_once()
        self.controls.command("Stop")
        self.router.call = other = call()
        self.clock.return_value += 1
        self.controls.command("Stop")
        self.router.changed.emit()
        self.controls.lock(True)
        self.controls.command("Stop")
        other.leave.assert_not_called()
        self.voice.leave.assert_called_once()

    def test_mpris_metadata_contains_no_workspace_data_and_rejects_stale_requests(self):
        self.voice.label = "Secret room"
        self.controls.lock(True)
        row = object.__new__(MediaRow)
        row.control = self.controls
        for iface in (ROOT, PLAYER):
            node = Gio.DBusNodeInfo.new_for_xml("<node>" + interface_xml(iface) + "</node>")
            for prop in node.interfaces[0].properties:
                data = row.read(None, None, None, iface, prop.name)
                self.assertEqual(data.get_type_string(), prop.signature)
                self.assertNotIn(self.voice.label, str(data))
        self.assertFalse(row.read(None, None, None, PLAYER, "CanPlay").unpack())
        self.voice.muted = False
        self.assertTrue(row.read(None, None, None, PLAYER, "CanPlay").unpack())
        row.receive(None, None, None, PLAYER, "Pause", None, Mock())
        self.voice.muteMicrophone.assert_not_called()
        for action in ("Raise", "Quit", "OpenUri", "Seek", "Previous"):
            self.controls.command(action)
        self.voice.toggleMute.assert_not_called()
        self.voice.leave.assert_not_called()

    def test_require_local_plasma_controller(self):
        bus = Mock()
        reply = bus.call_sync.return_value.unpack
        identity = dict(ProcessID=1234, UnixUserID=os.geteuid())
        with patch("matty.lock_controls.os.readlink") as exe:
            exe.return_value = "/usr/libexec/kscreenlocker_greet"
            for sender in (None, "", "org.kde.kded6"):
                self.assertFalse(plasma_controller(bus, sender))
            bus.call_sync.assert_not_called()
            for fields in ({}, {"ProcessID": 1234}, identity | {"UnixUserID": os.geteuid() + 1}):
                reply.return_value = (fields,)
                self.assertFalse(plasma_controller(bus, ":1.314"))
            exe.assert_not_called()
            reply.return_value = (identity,)
            self.assertTrue(plasma_controller(bus, ":1.314"))
            exe.assert_called_once_with("/proc/1234/exe")
            self.assertEqual(bus.call_sync.call_args.args[4].unpack(), (":1.314",))
            exe.return_value = "/usr/bin/kded6"
            self.assertTrue(plasma_controller(bus, ":1.314"))
            exe.return_value = "/tmp/kded6"
            self.assertFalse(plasma_controller(bus, ":1.314"))
            exe.side_effect = PermissionError
            self.assertFalse(plasma_controller(bus, ":1.314"))

    def test_confirmations_bound_to_unique_sender_and_method(self):
        self.controls.togglePermission()
        self.controls.lock(True)
        row = object.__new__(MediaRow)
        self.controls.row = row
        row.control = self.controls
        row.update = row.close = Mock()
        row.last_command = None
        authorize = self.enterContext(patch("matty.lock_controls.plasma_controller"))

        def send(sender, method):
            self.clock.return_value += 1
            row.receive(None, sender, None, PLAYER, method, None, Mock())

        authorize.return_value = False
        send(":1.2", "Pause")
        self.voice.muteMicrophone.assert_not_called()
        authorize.return_value = True
        send(":1.2", "Play")
        send(":1.3", "Play")
        send(":1.3", "PlayPause")
        self.voice.toggleMute.assert_not_called()
        send(":1.3", "PlayPause")
        self.voice.toggleMute.assert_called_once()
        send(":1.2", "Next")
        send(":1.3", "Next")
        send(":1.3", "Stop")
        self.voice.leave.assert_not_called()
        send(":1.3", "Stop")
        self.voice.leave.assert_called_once()
