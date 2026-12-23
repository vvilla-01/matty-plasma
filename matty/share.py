"""Receive text and local files from Dolphin without choosing a chat or sending anything."""

import json
import os
import re
import sys
import time
from urllib.parse import unquote

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage

from .desktop import APP_ID
from .extras import sensitive_command
from .paste import INVALID, LIMIT_MESSAGE, MAX_FILES, Attachment, input_limit, local_path, snapshot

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
    if not 1 <= len(values) <= MAX_FILES:
        raise ValueError(LIMIT_MESSAGE)
    files = []
    for value in values:
        value = os.fspath(value)
        if not value or "://" in value or ".." in value.split("/"):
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
            or not 0 <= stamp[2] <= input_limit(path)
        ):
            raise ValueError(INVALID)
        files.append(Attachment(path.name, path, tuple(stamp)))
    return files, ""


class _Receiver(QObject):
    """Only raise the window or offer content. Upload stays private."""

    @Slot(result=bool)
    def Activate(self):
        return self.parent().activate()

    @Slot(str, result=bool)
    def ActivateWithToken(self, token):
        return bool(_TOKEN.fullmatch(token)) and self.parent().activate(token)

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
        self._closed = False
        self._raise_pending = None
        self._files = []
        self._text = ""

    def start(self, files=None, text=None, *, background=False, primary=True, recover=None):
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
        if not primary:
            status = self._forward(bus, payload, background)
            if status == 0:
                return 0
            # A closing owner may vanish during activation. Never replay a
            # share or bypass the kernel lock on an activation timeout.
            if payload or not recover or not recover():
                print(
                    "Could not share. Check the existing Matty window."
                    if payload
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
        if payload and not self.offer(payload):
            return 1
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
    def _forward(bus, payload, background):
        if background:
            return 0
        # A concurrent launch can win the profile lock just before exporting
        # /Share. Only retry a missing owner, never replay a delivered offer.
        if bus.isConnected():
            token = os.environ.get("XDG_ACTIVATION_TOKEN", "")
            use_token = not payload and bool(_TOKEN.fullmatch(token))
            method = "Offer" if payload else "ActivateWithToken" if use_token else "Activate"
            call = QDBusMessage.createMethodCall(SERVICE, OBJECT, SERVICE, method)
            call.setAutoStartService(False)
            if payload or use_token:
                call.setArguments([payload or token])
            until = time.monotonic() + 1
            while True:
                # First-time QML compilation can delay activation past three seconds.
                reply = bus.call(call, QDBus.Block, 3000 if payload else 6000)
                if reply.type() == QDBusMessage.ReplyMessage and reply.arguments() == [True]:
                    return 0
                if use_token and reply.errorName() == "org.freedesktop.DBus.Error.UnknownMethod":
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
        self._text = ""

    def bind(self, client, show):
        self._client, self._show = client, show
        if self._raise_pending is not None:
            self.activate(self._raise_pending)

    def activate(self, token=""):
        if self._closed:
            return False
        self._raise_pending = token if self._show is None else None
        if self._show:
            self._show(token=token)
        return True

    def offer(self, payload):
        if self._closed:
            return False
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
                client._upload_bytes(item.name, item.source())
                uploaded = True
        except (OSError, ValueError) as exc:
            client.feedback.emit(str(exc))
        return uploaded
