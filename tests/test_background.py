"""Tray actions and window visibility use the owner even when another server is shown."""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtWidgets import QApplication, QMenu

from matty.__main__ import _window
from matty.background import Background
from matty.config import Config


class Events(QObject):
    changed = Signal()
    playbackChanged = Signal()
    visibilityChanged = Signal(int)
    attachmentActiveChanged = Signal()
    attachmentMutedChanged = Signal()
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

    def test_the_playback_entries_are_for_all_that_plays(self):
        window, player, twitch = self.window, self.player, self.client.twitch
        twitch.muted, twitch.protectOutput, twitch.stop = False, Mock(), Mock()
        window.protectAttachment, window.stopAttachment = Mock(), Mock()

        def plays(video=None, other=None):
            """Each is None, or whether it is muted. The other is a stream or clip beside a chat video."""
            window.setProperty("attachmentActive", video is not None)
            window.setProperty("attachmentMuted", bool(video))
            window.attachmentActiveChanged.emit()
            window.attachmentMutedChanged.emit()
            source.active, source.muted = other is not None, bool(other)
            source.changed.emit()
            shown = self.bg.quiet.isVisible(), self.bg.quiet.isEnabled(), self.bg.stop.isVisible()
            calls = window.protectAttachment, source.protectOutput, window.stopAttachment, source.stop
            for call in calls:
                call.reset_mock()
            self.bg.quiet.trigger()
            self.bg.stop.trigger()
            return shown, [call.call_count for call in calls]

        for source in (player, twitch):
            with self.subTest("Twitch" if source is twitch else "player"):
                self.assertEqual(plays(video=False), ((True, True, True), [1, 0, 1, 0]))
                self.assertEqual(plays(video=True), ((True, False, True), [0, 0, 1, 0]))
                self.assertEqual(plays(video=False, other=False), ((True, True, True), [1, 1, 1, 1]))
                # One that started after the video was muted can be muted as well.
                self.assertEqual(plays(video=True, other=False), ((True, True, True), [0, 1, 1, 1]))
                self.assertEqual(plays(video=True, other=True), ((True, False, True), [0, 0, 1, 1]))
                self.assertEqual(plays(other=False), ((True, True, True), [0, 1, 0, 1]))
                self.assertEqual(plays(), ((False, False, False), [0, 0, 0, 0]))

    def test_template_stays_inactive(self):
        self.bg.close()
        self.client.template = True
        other = Background(self.client, self.router, self.window, self.menu)
        self.player.active = self.player.live = True
        self.client.playbackChanged.emit()
        self.assertFalse(other.stop.isVisible())
        self.saver.assert_not_called()


class ChatVideoTests(unittest.TestCase):
    """The same entries with the real window, hidden as after closing it to the tray."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        temp = tempfile.TemporaryDirectory(prefix="matty-background-")
        self.addCleanup(temp.cleanup)
        self.enterContext(
            patch.dict(
                os.environ, XDG_CONFIG_HOME=temp.name + "/config", XDG_CACHE_HOME=temp.name + "/cache"
            )
        )

    def test_a_chat_video_can_be_muted_and_stopped_while_the_window_is_hidden(self):
        def probe(win, client):
            def qml(expression):
                query = QQmlExpression(QQmlEngine.contextForObject(win), win, expression)
                value, _ = query.evaluate()
                self.assertFalse(query.hasError(), query.error().toString())
                return value

            client.demo()
            routing, menu = QQmlEngine.contextForObject(win).contextProperty("routing"), QMenu()
            tray = Background(client, routing, win, menu)
            try:
                win.hide()
                self.assertFalse(tray.quiet.isVisible() or tray.stop.isVisible())
                qml('chat.viewer.present([{id:"file1",name:"a.webm",video:true}],0)')
                qml('chat.viewer.problem="Could not play this video."')
                self.assertTrue(tray.quiet.isVisible() and tray.stop.isVisible())
                self.assertFalse(tray.quiet.isEnabled())
                qml('chat.viewer.problem=""')  # There is no video behind it.
                self.assertTrue(tray.quiet.isVisible() and tray.quiet.isEnabled() and tray.stop.isVisible())
                tray.quiet.trigger()
                self.assertTrue(qml("chat.viewer.audio.muted"))
                self.assertFalse(tray.quiet.isEnabled())
                tray.stop.trigger()
                self.assertFalse(qml("chat.viewer.movie || chat.viewer.visible"))
                self.assertFalse(tray.quiet.isVisible() or tray.stop.isVisible() or win.isVisible())
            finally:
                tray.close()

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)
