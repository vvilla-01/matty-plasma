"""The sound of a new message. It keeps to Plasma's Do Not Disturb mode."""

import os
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher, QDBusVariant
from PySide6.QtMultimedia import QMediaDevices, QSoundEffect

SOUND = QUrl.fromLocalFile(str(Path(__file__).parent / "sounds" / "message_new.wav"))
SERVICE = "org.freedesktop.Notifications"
# A burst of messages is one event for the ear, and a late sound belongs to nothing.
APART, LATE = 2.0, 1.5
# A desktop that is busy with a game answers late, and may well want quiet.
NO_ANSWER = "org.freedesktop.DBus.Error.NoReply"


class MessageSound(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._effect = self._device = None
        self._asked = float("-inf")
        self._waiting = False
        self._question = None

    @Slot(bool)
    def play(self, ask):
        """Play it now, or first ask Plasma if notifications are to stay quiet."""
        now = monotonic()
        if now - self._asked < APART:
            return
        self._asked = now
        if not (ask and self._ask()):
            self._start()

    def _ask(self):
        bus = QDBusConnection.sessionBus() if os.environ.get("DBUS_SESSION_BUS_ADDRESS") else None
        if bus is None or not bus.isConnected():
            return False
        call = QDBusMessage.createMethodCall(
            SERVICE, "/org/freedesktop/Notifications", "org.freedesktop.DBus.Properties", "Get"
        )
        call.setAutoStartService(False)
        call.setArguments([SERVICE, "Inhibited"])
        watcher = self._question = QDBusPendingCallWatcher(bus.asyncCall(call, int(LATE * 1000)), self)
        watcher.finished.connect(self._answered)
        return True

    def _answered(self, watcher):
        reply = watcher.reply()
        watcher.deleteLater()
        if watcher is not self._question:
            return
        self._question = None
        if reply.errorName() == NO_ANSWER:
            return
        value = next(iter(reply.arguments()), None)
        if isinstance(value, QDBusVariant):
            value = value.variant()
        # Only Plasma has this property. Any other error means that nobody asked for quiet.
        if not (reply.type() == QDBusMessage.MessageType.ReplyMessage and value is True):
            self._start()

    def _start(self):
        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            self._drop()
            return
        if self._effect is None or self._device != device.id():
            self._drop()
            self._device = device.id()
            self._effect = QSoundEffect(device, self)
            self._effect.statusChanged.connect(self._ready)
            self._effect.setSource(SOUND)
        self._waiting = True
        self._ready()

    @Slot()
    def _ready(self):
        if not self._waiting or self._effect.status() == QSoundEffect.Status.Loading:
            return
        self._waiting = False
        if self._effect.status() == QSoundEffect.Status.Ready and monotonic() - self._asked < LATE:
            self._effect.play()

    def _drop(self):
        self._waiting = False
        effect, self._effect, self._device = self._effect, None, None
        if effect is not None:
            effect.stop()
            effect.deleteLater()

    @Slot()
    def stop(self):
        self._question = None
        self._drop()
