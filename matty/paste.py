"""Read local clipboard attachments only on Paste. A preview never starts an upload."""

import base64
import re
from dataclasses import dataclass
from functools import partial

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPixmap

from . import decoder
from .local_files import LIMIT_MESSAGE, MAX_BYTES, MAX_FILES, Opened

WORKER_THRESHOLD = 128 * 1024
# KDE and GTK offer files to sandboxed programs under this name. The second is an older spelling.
TRANSFER = ("application/vnd.portal.filetransfer", "application/vnd.portal.files")


class Unnamed(Exception):
    """Files from a program that only names them. The argument is the first path."""


@dataclass(frozen=True)
class Attachment:
    name: str
    file: Opened | None = None
    expected: tuple | None = None
    data: bytes = b""

    def source(self):
        # Queue large selections as open files. Do not retain a whole batch in memory.
        if self.file is not None and self.expected[2] >= WORKER_THRESHOLD:
            return self
        return self.read()

    def read(self):
        return self.file.read(expected=self.expected) if self.file is not None else self.data


def reviewed(file):
    """Remember what the person saw. A file that changes later needs a new review."""
    return Attachment(file.name, file, file.identity())


def transfer_key(mime):
    """The one-time key for files on the clipboard or in a drag. The application never uses their paths."""
    for kind in TRANSFER:
        if mime.hasFormat(kind):
            key = bytes(mime.data(kind)).rstrip(b"\0")
            if re.fullmatch(rb"[!-~]{1,256}", key):
                return key.decode()
    return ""


def encode_png(image):
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise ValueError("Could not encode the pasted image.")
    if buffer.size() > MAX_BYTES:
        raise ValueError("The clipboard image exceeds 64 MiB.")
    return bytes(buffer.data())


def _decoded(raw, picture):
    if raw.size() > MAX_BYTES:
        raise ValueError("The clipboard image exceeds 64 MiB.")
    image = picture(bytes(raw))
    if image.isNull():
        raise ValueError("Pasted image is invalid or too large.")
    return image


def clipboard_image(mime):
    # Prefer the encoded bytes. Qt would decode them inside this process.
    for kind in ("image/png", "image/jpeg", "image/webp", "image/bmp"):
        if mime.hasFormat(kind):
            return _decoded(mime.data(kind), decoder.uploads.picture)
    # Without a format that Qt knows, this is text or something else that merely comes with a drawing.
    if mime.hasImage():
        for kind in mime.formats():
            if kind.startswith("image/"):
                return _decoded(mime.data(kind), partial(decoder.uploads.convert, area=40_000_000))
        # Without encoded bytes this can only be a picture from Matty itself.
        image = mime.imageData()
        if isinstance(image, QPixmap):
            image = image.toImage()
        if isinstance(image, QImage):
            return image
    return None


def prepare(mime, attached, receive):
    """Return None for ordinary paste, otherwise a reviewed snapshot and optional thumbnail.

    receive exchanges the key of copied files for open files. Without a key
    this raises Unnamed, and the person has to pick the files again.
    """
    if mime is None:
        return None
    # Do not read the names first. Qt would exchange the key itself, which can work only once and
    # which the bus filter refuses. It then reports no names at all.
    key = transfer_key(mime)
    if key:
        files, problem = receive(key)
        if problem:
            raise ValueError(problem)
        if len(files) + attached > MAX_FILES:
            raise ValueError(LIMIT_MESSAGE)
        return [reviewed(file) for file in files], ""
    urls = mime.urls() if mime.hasUrls() else []
    if any(url.isLocalFile() for url in urls):
        if len(urls) + attached > MAX_FILES:
            raise ValueError(LIMIT_MESSAGE)
        if any(not url.isLocalFile() or url.authority() for url in urls):
            raise ValueError("Paste local files only.")
        raise Unnamed(urls[0].toLocalFile())
    if urls:
        return None
    image = clipboard_image(mime)
    if image is None:
        return None
    if attached >= MAX_FILES:
        raise ValueError(LIMIT_MESSAGE)
    if image.isNull() or image.width() * image.height() > 40_000_000:
        raise ValueError("Pasted image is invalid or too large.")
    small = image.scaled(440, 220, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    preview = "data:image/png;base64," + base64.b64encode(encode_png(small)).decode("ascii")
    return [Attachment("Pasted image.png", data=encode_png(image))], preview
