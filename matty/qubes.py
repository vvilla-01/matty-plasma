"""User-selected Qubes routing. The RPM's session service owns the qvm helper."""

import fcntl
import os
import re
from pathlib import PurePath

from PySide6.QtCore import QCoreApplication, QObject, QUrl, Signal, Slot
from PySide6.QtDBus import (
    QDBusConnection,
    QDBusMessage,
    QDBusPendingCallWatcher,
    QDBusUnixFileDescriptor,
)

from .config import valid_qube_target

SERVICE = "ceo.villa.MattyPlasma.Qubes"
LIMIT = 128 * 1024 * 1024
DOCUMENTS = frozenset("pdf txt md csv rtf odt ods odp odg doc docx xls xlsx ppt pptx epub".split())
MEDIA = frozenset(
    "jpg jpeg png gif webp avif heic heif bmp tif tiff mp4 mov m4v webm mkv avi 3gp ogv mpeg mpg "
    "wav flac mp3 ogg m4a aiff aac opus mka weba wma".split()
)
YOUTUBE = frozenset(
    "youtube.com www.youtube.com m.youtube.com music.youtube.com youtu.be youtube-nocookie.com www.youtube-nocookie.com".split()
)
STREAMING = frozenset(
    "open.spotify.com spotify.link spotify.app.link play.spotify.com twitch.tv www.twitch.tv m.twitch.tv clips.twitch.tv player.twitch.tv".split()
)


def destination(settings, route):
    if not settings["disposableLinks"]:
        return ""
    if route == "qubesYouTube" and not settings[route]:
        route = "qubesMedia"
    if route == "qubesMedia" and not settings[route]:
        route = "qubesWeb"
    value = settings[route]
    return (value or "@dispvm") if valid_qube_target(value) else ""


def url_target(settings, url):
    if (
        not url.isValid()
        or url.scheme() not in ("https", "http")
        or not url.host()
        or "@" in url.authority()
        or len(url.toEncoded()) > 8192
    ):
        return ""
    # No DNS, probing or redirects in the source qube. A lookalike or a
    # nonstandard port belongs to the web handler, never a special player.
    host = url.host().lower()
    if url.port() in (-1, 443 if url.scheme() == "https" else 80):
        if host in YOUTUBE:
            return destination(settings, "qubesYouTube")
        if host in STREAMING:
            return destination(settings, "qubesMedia")
    return destination(settings, "qubesWeb")


def label(target):
    if target == "@dispvm":
        return "the default disposable qube"
    if target.startswith("@dispvm:"):
        return "a new disposable based on " + target[8:]
    return "the qube " + target


def _request(method, args, done):
    app = QCoreApplication.instance()
    if app is None or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return False
    call = QDBusMessage.createMethodCall(SERVICE, "/Qubes", SERVICE, method)
    call.setArguments(args)
    watcher = QDBusPendingCallWatcher(bus.asyncCall(call, 30000), app)

    def finished(result):
        reply = result.reply()
        result.deleteLater()
        done(reply.signature() == "b" and reply.arguments() == [True])

    watcher.finished.connect(finished)
    return True


def send_file(target, suffix, data, done):
    # Share a sealed snapshot. No local pathname or account credentials
    # cross the bus, and a large file never becomes a D-Bus byte array.
    if not data or len(data) > LIMIT:
        return False
    try:
        fd = os.memfd_create("matty-attachment", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            stream.seek(0)
            fcntl.fcntl(
                fd,
                fcntl.F_ADD_SEALS,
                fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL,
            )
            handle = QDBusUnixFileDescriptor(fd)
            return handle.isValid() and _request("OpenFile", [target, suffix, handle], done)
    except OSError:
        return False


class QubeOpener(QObject):
    confirmFile = Signal(str, str)

    def __init__(self, client):
        super().__init__(client)
        self.client = client
        self.pending = self.fetching = None
        client.sessionEnded.connect(self.reset)
        client.openChat.connect(self.reset)

    def reset(self):
        self.pending = self.fetching = None

    @Slot(str, result=str)
    def linkTitle(self, text):
        target = url_target(self.client.settings, QUrl(text, QUrl.ParsingMode.StrictMode))
        return f"Open in {label(target)}?" if target else "Invalid Qubes destination"

    def _result(self, ok):
        if not ok and not self.client._quitting:
            self.client.feedback.emit(
                "Qubes could not open this item. Check the destination, Matty RPM and Qubes policy."
            )

    def open_url(self, url):
        target = url_target(self.client.settings, url)
        if not target or not _request(
            "OpenURL", [target, bytes(url.toEncoded()).decode("ascii")], self._result
        ):
            self._result(False)

    def _attachment(self, post_id, key):
        c = self.client
        if not (
            c.settings["disposableLinks"] and c._can_upload() and re.fullmatch(r"[a-zA-Z0-9]{1,128}", key)
        ):
            return None
        post = c.raw.get(post_id)
        if not post or post.get("channel_id") != c.channelId or post.get("delete_at"):
            return None
        if post.get("file_ids") and key not in post["file_ids"]:
            return None
        for file in (post.get("metadata") or {}).get("files") or []:
            if not isinstance(file, dict) or file.get("id") != key:
                continue
            name = PurePath(str(file.get("name") or "")).name
            suffix = PurePath(name).suffix[1:].lower()
            size = file.get("size", 0)
            if type(size) is not int or not 0 <= size <= LIMIT or not name.isprintable():
                return None
            if suffix in DOCUMENTS:
                route = "qubesDocuments"
            elif suffix in MEDIA:
                mime = str(file.get("mime_type") or "").lower()
                if (
                    mime
                    and mime != "application/octet-stream"
                    and not mime.startswith(("audio/", "video/", "image/"))
                ):
                    return None
                route = "qubesMedia"
            else:
                return None
            target = destination(c.settings, route)
            if target:
                return c._paste_context(), post_id, key, name, suffix, size, target
        return None

    @Slot(str, str)
    def ask(self, post_id, key):
        self.pending = self._attachment(post_id, key)
        if not self.pending:
            self.client.feedback.emit(
                "Cannot open this attachment in Qubes. Check the file type and 128 MiB limit."
            )
            return
        *_, name, suffix, size, target = self.pending
        message = "A view-only copy will be sent as attachment." + suffix + "."
        if not target.startswith("@"):
            message += " The named qube can keep a copy."
        self.confirmFile.emit(f"Open in {label(target)}?", message + "\n\n" + name)

    @Slot()
    def cancel(self):
        self.pending = None

    @Slot()
    def accept(self):
        request, self.pending = self.pending, None
        if not request:
            return
        _, post_id, key, _, suffix, size, target = request
        if self.fetching or request != self._attachment(post_id, key):
            self.client.feedback.emit("Attachment busy or changed. Try opening it again.")
            return
        self.fetching = request

        def downloaded(data, error, *_):
            if self.fetching is not request:
                return
            self.fetching = None
            if request != self._attachment(post_id, key):
                self.client.feedback.emit("The attachment or destination changed. No file was sent.")
            elif error or not data or (size and len(data) != size):
                self.client.feedback.emit(error or "Attachment download was incomplete.")
            elif not send_file(target, suffix, data, self._result):
                self._result(False)

        self.client.feedback.emit(f"Preparing a copy for {label(target)}…")
        self.client.req("GET", "/files/" + key, downloaded, raw=True, media=True)
