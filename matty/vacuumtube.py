"""Use the optional VacuumTube broker without exposing Matty data or blocking Qt."""

import os
import re
import time
from urllib.parse import parse_qs

from PySide6.QtCore import QCoreApplication, QUrl
from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher

from .desktop import APP_ID
from .formatting import _media_link, _web

SERVICE = APP_ID + ".VacuumTube"
PATH = "/VacuumTube"
_present = False
_expires = 0.0
_checking = False
_callbacks = []


def destination(url: QUrl) -> str:
    """Rebuild the link from the same IDs and time offsets as the message cards."""
    if not url.isValid() or url.scheme() not in ("https", "http"):
        return ""
    parts = _web(bytes(url.toEncoded()).decode("ascii"))
    if not parts:
        return ""
    query = parse_qs(parts.query, keep_blank_values=True)
    if any(len(query.get(key, ())) > 1 for key in ("v", "list")):
        return ""
    if parts.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com") and parts.port in (
        None,
        443 if parts.scheme == "https" else 80,
    ):
        path = parts.path.rstrip("/")
        if not path or re.fullmatch(
            r"/(?:@[A-Za-z0-9._-]{1,30}|channel/UC[A-Za-z0-9_-]{22})(?:/(?:videos|shorts|streams|playlists))?",
            path,
        ):
            return "https://www.youtube.com" + (path or "/")
    media = _media_link(parts)
    if not media or media[0] != "YouTube":
        return ""
    _, kind, target = media
    if kind == "Shorts":
        return "https://www.youtube.com/watch?v=" + target.rsplit("/", 1)[1]
    return target.replace("https://music.youtube.com/", "https://www.youtube.com/", 1)


def _request(method, args, done):
    app = QCoreApplication.instance()
    if app is None or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return False
    call = QDBusMessage.createMethodCall(SERVICE, PATH, SERVICE, method)
    call.setArguments(args)
    watcher = QDBusPendingCallWatcher(bus.asyncCall(call, 3500), app)

    def finished(result):
        reply = result.reply()
        result.deleteLater()
        done(reply.signature() == "b" and reply.arguments() == [True])

    watcher.finished.connect(finished)
    return True


def _checked(present):
    global _checking, _present, _expires
    _checking = False
    _present = present
    _expires = time.monotonic() + (60 if present else 5)
    callbacks = _callbacks.copy()
    _callbacks.clear()
    for notify in callbacks:
        notify()


def checking() -> bool:
    return _checking


def available(refresh_callback=None, *, refresh=False) -> bool:
    """Return cached availability, coalescing UI queries into one async lookup."""
    global _checking
    if refresh or _checking or time.monotonic() >= _expires:
        if refresh_callback and refresh_callback not in _callbacks:
            _callbacks.append(refresh_callback)
        if not _checking:
            _checking = True
            if not _request("Available", [], _checked):
                _checked(False)
    return _present


def launch(url: QUrl, done=None) -> bool:
    """Return whether a validated request was queued. Report its result asynchronously."""
    target = destination(url)
    if not target or not _present:
        return False

    def result(ok):
        if not ok and not _checking:
            _checked(False)
        if done:
            done(ok)

    if _request("Launch", [target], result):
        return True
    if not _checking:
        _checked(False)
    return False
