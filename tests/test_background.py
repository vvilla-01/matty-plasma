"""Tray actions and window visibility use the owner even when another server is shown."""

import os
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QMenu

from matty.background import Background


class Events(QObject):
    changed = Signal()
    playbackChanged = Signal()
    visibilityChanged = Signal(int)
    template = False


class BackgroundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = Events()
        self.router = Events()
        self.window = Events()
        self.window.isVisible = Mock(return_value=True)
        self.window.windowState = Mock(return_value=Qt.WindowNoState)
        self.client.twitch = Events()
        self.client.twitch.active = False
        self.router.call = Mock(active=False, muted=False, holdMode=False, micPending=False)
        self.client.playback = self.player = self.make_player()
        self.saver = self.enterContext(patch("matty.background.ScreenWatcher"))
        self.menu = QMenu()
        self.bg = Background(self.client, self.router, self.window, self.menu)
        self.addCleanup(self.bg.close)

    @staticmethod
    def make_player():
        player = Events()
        player.active = player.live = player.muted = False
        player.error = ""
        player.setBackgrounded = Mock()
        player.protectOutput = Mock()
        player.stop = Mock()
        return player

    def test_call_mute_only_and_leave_without_changing_server(self):
        self.assertFalse(any(action.isVisible() for action in self.menu.actions()))
        call = self.router.call
        call.active = True
        self.router.changed.emit()
        self.bg.mic.trigger()
        call.muted = True
        self.router.changed.emit()
        self.assertFalse(self.bg.mic.isEnabled())
        self.bg.leave.trigger()
        call.muteMicrophone.assert_called_once()
        call.toggleMute.assert_not_called()
        call.leave.assert_called_once()
        call.active = False
        self.router.changed.emit()
        self.assertFalse(self.bg.leave.isVisible())

    def test_media_replacement_tracks_owner_and_shuts_down_watcher(self):
        player = self.player
        player.active = player.live = True
        player.changed.emit()
        self.assertTrue(self.bg.quiet.isVisible())
        self.bg.quiet.trigger()
        player.protectOutput.assert_called_once()
        self.saver.call_args.args[0](True)
        player.setBackgrounded.assert_called_with(True)
        self.saver.call_args.args[0](False)
        player.setBackgrounded.assert_called_with(False)
        replacement = self.client.playback = self.make_player()
        replacement.active = True
        self.client.playbackChanged.emit()
        self.saver.return_value.close.assert_called_once()
        self.bg.stop.trigger()
        replacement.stop.assert_called_once()
        player.stop.assert_not_called()

    def test_hidden_and_minimized_only(self):
        self.window.windowState.return_value = Qt.WindowMinimized
        self.window.visibilityChanged.emit(3)
        self.player.setBackgrounded.assert_called_with(True)
        self.window.windowState.return_value = Qt.WindowNoState
        self.window.isVisible.return_value = False
        self.window.visibilityChanged.emit(0)
        self.player.setBackgrounded.assert_called_with(True)
        self.window.isVisible.return_value = True
        self.window.visibilityChanged.emit(1)
        self.player.setBackgrounded.assert_called_with(False)
        self.saver.assert_not_called()

    def test_template_stays_inactive(self):
        self.bg.close()
        self.client.template = True
        other = Background(self.client, self.router, self.window, self.menu)
        self.player.active = self.player.live = True
        self.client.playbackChanged.emit()
        self.assertFalse(other.stop.isVisible())
        self.saver.assert_not_called()
