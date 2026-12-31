"""Receive text and local files from Dolphin without choosing a chat or sending anything.

A sign-in that the browser hands back for Connected accounts comes in the same way.
"""

import json
import os
import re
import socket
import sys
import time
from urllib.parse import unquote

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage, QDBusUnixFileDescriptor

from .desktop import APP_ID
from .extras import sensitive_command
from .files import desktop_files, named, receive, send
from .linked_accounts import NOT_OURS, deliver, encoded, opened
from .local_files import CHANGED, INVALID, LIMIT_MESSAGE, MAX_FILES, local_path
from .paste import reviewed

SERVICE = APP_ID + ".Share"
OBJECT = "/Share"
_TOKEN = re.compile(r"[!-~]{1,512}")


CREDENTIAL = re.compile(
    r"(?i)(?:\b(?:password|passwd|secret|token|access_token|auth_token|refresh_token|client_secret|"
    r"api[_-]?key|mmauthtoken|authorization|signature|x-amz-signature|x-goog-signature)\s*[\"']?\s*[:=]"
    r"|://[^/\s?#]*@|-----BEGIN [^-]*PRIVATE KEY-----|\beyJ[\w-]+\.[\w-]+\.[\w-]+)"
)
UNSAFE = "Check your text for credentials or commands before sharing."


def plain_text(text, client=None):
    if not isinstance(text, str) or not text.strip() or len(text) > 16000:
        raise ValueError("Share between 1 and 16,000 characters.")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text.encode("utf-8")
    if text.lstrip().startswith("/") or re.search(
        r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", text
    ):
        raise ValueError(UNSAFE)
    for variant in (text, unquote(text)):
        if (
            sensitive_command(variant)
            or CREDENTIAL.search(variant)
            or (client and client._contains_credential(variant))
        ):
            raise ValueError(UNSAFE)
    return text


def selection(values):
    """Open the files named on the command line, through the files helper."""
    if not 1 <= len(values) <= MAX_FILES:
        raise ValueError(LIMIT_MESSAGE)
    names = []
    for value in values:
        name = os.fspath(value)
        if not name or "://" in name or ".." in name.split("/"):
            raise ValueError(INVALID)
        local_path(os.path.abspath(name))
        names.append(name)
    return [reviewed(desktop_files.argument(name)) for name in names]


def offered_text(payload):
    # The other process may be any app on the user's session bus.
    if len(payload) > 65536:
        raise ValueError(INVALID)
    content = json.loads(payload)
    if not isinstance(content, dict) or set(content) != {"text"}:
        raise ValueError(INVALID)
    return plain_text(content["text"])


def pack_files(items):
    """One end of a socket that already holds the names and the open files."""
    ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with ours:
        rows = [{"name": item.name, "folder": item.file.folder} for item in items]
        send(ours, rows, [item.file.fd for item in items])
    return theirs


def offered_files(link):
    """Files that are open already. The names are for the review only, and nothing is read before it."""
    link.settimeout(0.5)
    data, fds = receive(link)
    items = [reviewed(file) for file in named(json.loads(data), fds)]
    if not 1 <= len(items) <= MAX_FILES:
        raise ValueError(LIMIT_MESSAGE)
    for item in items:
        local_path(os.path.join(item.file.folder, item.name), clipboard=True)
    return items


class _Receiver(QObject):
    """Only raise the window or offer content. Upload stays private."""

    @Slot(result=bool)
    def Activate(self):
        return self.parent().activate()

    @Slot(str, result=bool)
    def ActivateWithToken(self, token):
        return bool(_TOKEN.fullmatch(token)) and self.parent().activate(token)

    @Slot(str, str, result=bool)
    def Finish(self, link, token):
        return (not token or bool(_TOKEN.fullmatch(token))) and self.parent().finish(link, token)

    @Slot(str, result=bool)
    def Offer(self, payload):
        try:
            return self.parent().offer(text=offered_text(payload))
        except (ValueError, RecursionError):
            return False

    @Slot(QDBusUnixFileDescriptor, result=bool)
    def OfferFiles(self, link):
        try:
            with socket.socket(fileno=os.dup(link.fileDescriptor())) as end:
                return self.parent().offer(offered_files(end))
        except (ValueError, KeyError, TypeError, IndexError, OSError, RecursionError):
            return False


class Share(QObject):
    changed = Signal()
    textAdded = Signal()

    def __init__(self):
        super().__init__()
        self._bus = self._client = self._show = self._context = None
        self._receiver = _Receiver(self)
        self._closed = False
        self._raise_pending = None
        self._files = []
        self._text = self._link = ""
        self._stale = False

    def start(self, files=None, text=None, link=None, *, background=False, primary=True, recover=None):
        try:
            if files and text is not None:
                raise ValueError("Share either files or text.")
            files = selection(files) if files else []
            text = "" if text is None else plain_text(text)
            if link is not None:
                link = encoded(link)
                if not opened(link):
                    raise ValueError("Not an address from the end of a sign-in.")
        except (ValueError, OSError) as exc:
            print(exc, file=sys.stderr)
            return 1
        bus = QDBusConnection.sessionBus()
        if not primary:
            status = self._forward(bus, files, text, link, background)
            if status == 0:
                return 0
            # A closing owner may vanish during activation. Never replay a
            # share or bypass the kernel lock on an activation timeout.
            if files or text or not recover or not recover():
                print(
                    "Could not share. Check the existing Matty window, or restart it after an update."
                    if files or text
                    else "Matty is already running. Check the current window or wait for it to finish closing.",
                    file=sys.stderr,
                )
                return 1
        if bus.isConnected():
            if not bus.registerObject(OBJECT, SERVICE, self._receiver, QDBusConnection.ExportAllSlots):
                print("Could not register the Matty window.", file=sys.stderr)
                return 1
            if bus.registerService(SERVICE):
                self._bus = bus
            else:
                bus.unregisterObject(OBJECT)
                if self._owned(bus):
                    # A different profile or an unrelated owner on the bus.
                    # Never send it paths or private text from this profile.
                    print("Another application owns the Matty launch service.", file=sys.stderr)
                    return 1
                # Nobody has the name, so the bus itself refused it. This
                # process holds the profile's lock. Open without the service.
                print(
                    "Matty continues without its launch service. Check matty-plasma-bus.", file=sys.stderr
                )
        if background and not self._bus:
            return 0
        if (files or text) and not self.offer(files, text):
            return 1
        # Whoever began it is no longer there. The window says so once a server is open or none is.
        self._stale = bool(link)
        return None

    @staticmethod
    def _owned(bus):
        call = QDBusMessage.createMethodCall(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner"
        )
        call.setArguments([SERVICE])
        # Without an answer, assume that someone else has it.
        reply = bus.call(call, QDBus.Block, 1000)
        return reply.type() != QDBusMessage.ReplyMessage or reply.arguments() != [False]

    @staticmethod
    def _forward(bus, files, text, linked, background):
        if background:
            return 0
        # A concurrent launch can win the profile lock just before exporting
        # /Share. Only retry a missing owner, never replay a delivered offer.
        if bus.isConnected():
            token = os.environ.get("XDG_ACTIVATION_TOKEN", "")
            use_token = not (files or text) and bool(_TOKEN.fullmatch(token))
            method, argument = "Activate", None
            if files:
                with pack_files(files) as link:
                    method, argument = "OfferFiles", QDBusUnixFileDescriptor(link.fileno())
            elif text:
                method, argument = "Offer", json.dumps({"text": text}, ensure_ascii=False)
            elif linked:
                method = "Finish"
            elif use_token:
                method, argument = "ActivateWithToken", token
            call = QDBusMessage.createMethodCall(SERVICE, OBJECT, SERVICE, method)
            call.setAutoStartService(False)
            if linked:
                call.setArguments([linked, token if use_token else ""])
            elif argument is not None:
                call.setArguments([argument])
            until = time.monotonic() + 1
            while True:
                # First-time QML compilation can delay activation past three seconds.
                reply = bus.call(call, QDBus.Block, 3000 if files or text else 6000)
                if reply.type() == QDBusMessage.ReplyMessage and reply.arguments() == [True]:
                    return 0
                if (
                    use_token
                    and not linked
                    and reply.errorName() == "org.freedesktop.DBus.Error.UnknownMethod"
                ):
                    # Matty may still be running the previous RPM.
                    use_token = False
                    call = QDBusMessage.createMethodCall(SERVICE, OBJECT, SERVICE, "Activate")
                    call.setAutoStartService(False)
                    continue
                if (
                    reply.errorName()
                    not in (
                        "org.freedesktop.DBus.Error.ServiceUnknown",
                        "org.freedesktop.DBus.Error.NameHasNoOwner",
                    )
                    or time.monotonic() >= until
                ):
                    break
                time.sleep(0.05)
        return 1

    def retire(self):
        self._closed = True
        self._raise_pending = None

    def close(self):
        self.retire()
        bus, self._bus = self._bus, None
        if bus:
            bus.unregisterService(SERVICE)
            bus.unregisterObject(OBJECT)
        self._client = self._show = self._context = None
        self._files.clear()
        self._text = self._link = ""
        self._stale = False

    def bind(self, client, show):
        self._client, self._show = client, show
        link, self._link = self._link, ""
        if link:
            deliver(client, link)
        if self._stale:
            client.openChat.connect(self._late)
            client.startupFallback.connect(self._late)
            client.changed.connect(self._failed)
        if self._raise_pending is not None:
            self.activate(self._raise_pending)

    @Slot()
    def _late(self):
        """Matty has started. A notice before that would go with the start screen."""
        if self._stale:
            self._stale = False
            self._client.changed.disconnect(self._failed)
            self._client.feedback.emit(NOT_OURS)

    @Slot()
    def _failed(self):
        client = self._client
        if self._stale and (client.retrying or (client.error and not client.busy and not client.signedIn)):
            self._late()

    def activate(self, token=""):
        if self._closed:
            return False
        self._raise_pending = token if self._show is None else None
        if self._show:
            self._show(token=token)
        return True

    def finish(self, link, token=""):
        """The browser is done with a sign-in. Only the account that began it takes the answer."""
        if self._closed or not opened(link):
            return False
        self.activate(token)
        if self._client:
            deliver(self._client, link)
        else:
            self._link = link
        return True

    def offer(self, files=(), text=""):
        if self._closed:
            return False
        if self._files or self._text:
            if self._client:
                self._show()
                self._client.feedback.emit("Finish or cancel the previous share first.")
            return False
        self._files, self._text = list(files), text
        if self._show:
            self._show()
        self.changed.emit()
        return True

    @Property(str, notify=changed)
    def text(self):
        return self._text

    @Property("QVariantList", notify=changed)
    def files(self):
        return [
            dict(name=item.name, folder=item.file.folder, size=item.expected[2]) for item in self._files
        ]

    @Slot()
    def cancel(self):
        self._context = None
        self._files = []
        self._text = ""
        self.changed.emit()

    @Slot(result=bool)
    def review(self):
        client = self._client
        if not (self._files or self._text) or not client or not client._can_upload():
            return False
        if self._text:
            try:
                plain_text(self._text, client)
            except ValueError as exc:
                self.cancel()
                client.feedback.emit(str(exc))
                return False
        self._context = client._paste_context()
        return True

    @Slot(result=bool)
    def attach(self):
        client = self._client
        context, self._context = self._context, None
        if not context or not client or not (self._files or self._text):
            return False
        if not client._can_upload() or context != client._paste_context() or client.composerBusy:
            client.feedback.emit("Conversation changed. Review the destination again.")
            return False
        if self._text:
            draft = client.currentDraft().rstrip()
            merged = draft + "\n" + self._text if draft else self._text
            try:
                plain_text(self._text, client)
                plain_text(merged, client)
            except ValueError as exc:
                self.cancel()
                client.feedback.emit(str(exc))
                return False
            self.cancel()
            client.draft(merged)
            self.textAdded.emit()
            return True
        if len(client.attachments) + len(self._files) > MAX_FILES:
            client.feedback.emit(LIMIT_MESSAGE)
            return False
        files = self._files
        self.cancel()
        uploaded = False
        try:
            if any(item.file.identity() != item.expected for item in files):
                raise ValueError(CHANGED)
            for item in files:
                if context != client._paste_context() or not client._can_upload():
                    break
                client._upload_bytes(item.name, item.source())
                uploaded = True
        except (OSError, ValueError) as exc:
            client.feedback.emit(str(exc))
        return uploaded
