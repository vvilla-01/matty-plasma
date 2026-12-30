"""Asynchronous D-Bus requests to the packaged media launcher."""

import os
import time

from PySide6.QtCore import QCoreApplication, QUrl
from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher

from .desktop import APP_ID

# Keep the existing service name so the RPM update needs no new bus permissions.
SERVICE = APP_ID + ".VacuumTube"
PATH = "/VacuumTube"


class Player:
    def __init__(self, prefix, destination):
        self.prefix = prefix
        self.destination = destination
        self._checking = self._present = False
        self._expires = 0.0
        self._callbacks = []

    def _request(self, method, args, done, limit=3500):
        app = QCoreApplication.instance()
        if app is None or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            return False
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return False
        call = QDBusMessage.createMethodCall(SERVICE, PATH, SERVICE, method)
        call.setArguments(args)
        watcher = QDBusPendingCallWatcher(bus.asyncCall(call, limit), app)

        def finished(result):
            reply = result.reply()
            result.deleteLater()
            done(reply.signature() == "b" and reply.arguments() == [True])

        watcher.finished.connect(finished)
        return True

    def _checked(self, present):
        self._checking = False
        self._present = present
        self._expires = time.monotonic() + (60 if present else 5)
        callbacks = self._callbacks.copy()
        self._callbacks.clear()
        for notify in callbacks:
            notify()

    def checking(self) -> bool:
        return self._checking

    def available(self, refresh_callback=None, *, refresh=False) -> bool:
        """Return cached availability, coalescing UI queries into one async lookup."""
        if refresh or self._checking or time.monotonic() >= self._expires:
            if refresh_callback and refresh_callback not in self._callbacks:
                self._callbacks.append(refresh_callback)
            if not self._checking:
                self._checking = True
                # The helper asks Flatpak about one app at a time, for 1.5 s at the most, and is asked
                # about all of them at once.
                if not self._request(self.prefix + "Available", [], self._checked, 7500):
                    self._checked(False)
        return self._present

    def launch(self, url: QUrl, done=None) -> bool:
        """Return whether a validated request was queued. Report its result asynchronously."""
        target = self.destination(url)
        if not target or not self._present:
            return False

        def result(ok):
            if not ok and not self._checking:
                self._checked(False)
            if done:
                done(ok)

        if self._request(self.prefix + "Launch", [target], result):
            return True
        if not self._checking:
            self._checked(False)
        return False
