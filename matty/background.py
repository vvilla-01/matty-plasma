"""Native tray controls and live stream visibility for one Plasma session."""

from gi.repository import GLib
from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QIcon

from .lock_controls import ScreenWatcher


class ChatVideo:
    """The video from a chat. It belongs to the window, also while another server is shown."""

    def __init__(self, window):
        self.window = window

    active = property(lambda self: bool(self.window.property("attachmentActive")))
    muted = property(lambda self: bool(self.window.property("attachmentMuted")))

    def protectOutput(self):
        self.window.protectAttachment()

    def stop(self):
        self.window.stopAttachment()


class Background(QObject):
    def __init__(self, client, routing, window, menu, *, inactive=False):
        super().__init__(client)
        self.client, self.routing, self.window = client, routing, window
        self.video = ChatVideo(window)
        self.player = self.watcher = None
        self.locked = self.watching = False
        self.inactive = inactive or client.template

        def action(icon, label, callback):
            item = menu.addAction(QIcon.fromTheme(icon), label)
            item.triggered.connect(callback)
            item.setVisible(False)
            return item

        self.mic = action("microphone-sensitivity-muted", "Mute microphone", self.mute_call)
        self.leave = action("call-stop", "Leave voice call", self.leave_call)
        self.quiet = action("audio-volume-muted", "Mute playback", self.mute_media)
        self.stop = action("media-playback-stop", "Stop playback", self.stop_media)
        if self.inactive:
            return
        routing.changed.connect(self.sync)
        window.visibilityChanged.connect(self.sync)
        window.attachmentActiveChanged.connect(self.sync)
        window.attachmentMutedChanged.connect(self.sync)
        client.playbackChanged.connect(self.bind)
        client.twitch.changed.connect(self.sync)
        self.bind()

    def bind(self):
        player = self.client.playback
        if player is not self.player:
            if self.player:
                self.player.changed.disconnect(self.sync)
            self.player = player
            self.player.changed.connect(self.sync)
        self.sync()

    def close(self):
        self.inactive = True
        if self.watcher:
            self.watcher.close()
            self.watcher = None

    def lock(self, locked):
        self.locked = locked
        self.sync()

    def sync(self):
        if self.inactive:
            return
        call = self.routing.call
        media = self.media()
        self.mic.setVisible(call.active)
        self.mic.setEnabled(
            call.active
            and (not call.muted or getattr(call, "micPending", False) or getattr(call, "holdMode", False))
        )
        self.leave.setVisible(call.active)
        self.quiet.setVisible(bool(media))
        self.quiet.setEnabled(any(not m.muted for m in media))
        self.stop.setVisible(bool(media))
        # Watch only live playback. A user can still see an inactive window
        # while working in another one, so focus alone is not a visibility test.
        live = bool(self.player.active and self.player.live and not self.player.error)
        if live != self.watching:
            self.watching = live
            if self.watcher:
                self.watcher.close()
                self.watcher = None
            self.locked = False
            if live:
                try:
                    self.watcher = ScreenWatcher(self.lock)
                except GLib.Error:
                    self.watcher = None
        hidden = not self.window.isVisible() or self.window.windowState() == Qt.WindowMinimized
        self.player.setBackgrounded(self.locked or hidden)

    def media(self):
        # Twitch and the player make way for each other. A chat video stays beside them, and with the window
        # hidden nothing shows which one is heard. The entries are therefore for all of them.
        return [m for m in (self.video, self.client.twitch, self.player) if m and m.active]

    def mute_call(self):
        call = self.routing.call
        if not self.inactive and call.active:
            call.muteMicrophone()

    def leave_call(self):
        call = self.routing.call
        if not self.inactive and call.active:
            call.leave()

    def mute_media(self):
        if not self.inactive:
            for media in self.media():
                if not media.muted:
                    media.protectOutput()

    def stop_media(self):
        if not self.inactive:
            for media in self.media():
                media.stop()
