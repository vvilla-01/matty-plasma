"""Receive text and local files from Dolphin without choosing a chat or sending anything."""

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage

from .desktop import APP_ID
from .extras import sensitive_command
from .paste import LIMIT_MESSAGE, MAX_BYTES, MAX_FILES, Attachment, identity, upload_name

SERVICE = APP_ID + ".Share"
OBJECT = "/Share"
INVALID = "Choose local files only. Links and private application folders cannot be shared."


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


def local_path(value):
    if not isinstance(value, str) or not value or len(value) > 4096 or "\x00" in value or "://" in value:
        raise ValueError(INVALID)
    path = Path(value)
    if not path.is_absolute() or value.startswith("//") or ".." in path.parts:
        raise ValueError(INVALID)
    if any(p.startswith(".") for p in path.parts[1:-1]) or path.parts[1:2] in (
        ("dev",),
        ("proc",),
        ("sys",),
    ):
        raise ValueError(INVALID)
    if any(upload_name(part) != part for part in path.parts[1:]):
        raise ValueError("Rename files with ambiguous characters before sharing.")
    value.encode("utf-8")
    return path


def snapshot(path):
    # The RPM may open ordinary home files. Avoid probing protected paths
    # or following a symlink out of the selected folder while confined.
    try:
        labels = Path("/proc/self/attr/current").read_bytes().split(b":")
    except OSError:
        labels = []
    if labels[2:3] == [b"matty_plasma_t"] and not path.is_relative_to(Path.home()):
        raise ValueError("Copy the files into your home folder before sharing.")
    if any(parent.is_symlink() for parent in reversed(path.parents)):
        raise ValueError(INVALID)
    return identity(path.lstat())


def selection(values):
    if not 1 <= len(values) <= MAX_FILES:
        raise ValueError(LIMIT_MESSAGE)
    files = []
    for value in values:
        value = os.fspath(value)
        if not value or "://" in value:
            raise ValueError(INVALID)
        path = local_path(os.path.abspath(value))
        files.append([str(path), snapshot(path)])
    return json.dumps(files, ensure_ascii=False)


def offered_content(payload):
    # The other process may be any app on the user's session bus. Do not stat,
    # open or decode a path here. Only the user's Upload action can do that.
    if len(payload) > 65536:
        raise ValueError(INVALID)
    rows = json.loads(payload)
    if isinstance(rows, dict) and set(rows) == {"text"}:
        return [], plain_text(rows["text"])
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_FILES:
        raise ValueError(LIMIT_MESSAGE)
    files = []
    for row in rows:
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError(INVALID)
        path, stamp = local_path(row[0]), row[1]
        if (
            not isinstance(stamp, list)
            or len(stamp) != 5
            or not all(type(v) is int for v in stamp)
            or not 0 <= stamp[2] <= MAX_BYTES
        ):
            raise ValueError(INVALID)
        files.append(Attachment(path.name, path, tuple(stamp)))
    return files, ""


class _Receiver(QObject):
    """This is the only method exported to the bus. Upload stays private."""

    @Slot(str, result=bool)
    def Offer(self, payload):
        return self.parent().offer(payload)


class Share(QObject):
    changed = Signal()
    textAdded = Signal()

    def __init__(self):
        super().__init__()
        self._bus = self._client = self._show = self._context = None
        self._receiver = _Receiver(self)
        self._files = []
        self._text = ""

    def start(self, files=None, text=None):
        try:
            if files and text is not None:
                raise ValueError("Share either files or text.")
            payload = selection(files) if files else ""
            if text is not None:
                payload = json.dumps({"text": plain_text(text)}, ensure_ascii=False)
        except (ValueError, OSError) as exc:
            print(exc, file=sys.stderr)
            return 1
        bus = QDBusConnection.sessionBus()
        if bus.isConnected() and bus.registerObject(
            OBJECT, SERVICE, self._receiver, QDBusConnection.ExportAllSlots
        ):
            if bus.registerService(SERVICE):
                self._bus = bus
            else:
                bus.unregisterObject(OBJECT)
                if payload:
                    call = QDBusMessage.createMethodCall(SERVICE, OBJECT, SERVICE, "Offer")
                    call.setArguments([payload])
                    reply = bus.call(call, QDBus.Block, 3000)
                    if reply.type() == QDBusMessage.ReplyMessage and reply.arguments() == [True]:
                        return 0
                    print("Could not share. Check the existing Matty window.", file=sys.stderr)
                    return 1
        if payload and not self.offer(payload):
            return 1
        return None

    def close(self):
        if self._bus:
            self._bus.unregisterService(SERVICE)
            self._bus.unregisterObject(OBJECT)
        self._bus = self._client = self._show = self._context = None
        self._files.clear()
        self._text = ""

    def bind(self, client, show):
        self._client, self._show = client, show

    def offer(self, payload):
        try:
            files, text = offered_content(payload)
        except (ValueError, RecursionError):
            return False
        if self._files or self._text:
            if self._client:
                self._show()
                self._client.feedback.emit("Finish or cancel the previous share first.")
            return False
        self._files, self._text = files, text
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
            dict(name=file.name, folder=str(file.path.parent), size=file.expected[2])
            for file in self._files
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
            if any(snapshot(item.path) != item.expected for item in files):
                raise ValueError("A file changed. Share the files again to review them.")
            for item in files:
                if context != client._paste_context() or not client._can_upload():
                    break
                client._upload_bytes(item.name, item.read())
                uploaded = True
        except (OSError, ValueError) as exc:
            client.feedback.emit(str(exc))
        return uploaded
