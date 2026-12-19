"""Read local clipboard attachments only on Paste. A preview never starts an upload."""

import base64
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QImageReader, QPixmap

MAX_FILES = 10
MAX_BYTES = 64 * 1024 * 1024
LIMIT_MESSAGE = "Select up to 10 files, each at most 64 MiB."


def upload_name(name):
    return re.sub(r'[\x00-\x1f\x7f-\x9f"\\/\u202a-\u202e\u2066-\u2069]', "_", name)


def identity(info):
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Select local files only. Folders cannot be uploaded.")
    if info.st_size > MAX_BYTES:
        raise ValueError(LIMIT_MESSAGE)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read_file(path, expected=None):
    """Check the actual descriptor before reading. Replaced files need a new preview."""
    with open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK)) as src:
        before = identity(os.fstat(src.fileno()))
        if expected is not None and before != expected:
            raise ValueError("A file changed after pasting. Paste it again to review it.")
        data = src.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError(LIMIT_MESSAGE)
        if expected is not None and identity(os.fstat(src.fileno())) != expected:
            raise ValueError("A file changed while reading it. Paste it again to review it.")
        return data


@dataclass(frozen=True)
class Attachment:
    name: str
    path: Path | None = None
    expected: tuple | None = None
    data: bytes = b""

    def read(self):
        return read_file(self.path, self.expected) if self.path is not None else self.data


def encode_png(image):
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise ValueError("Could not encode the pasted image.")
    if buffer.size() > MAX_BYTES:
        raise ValueError(LIMIT_MESSAGE)
    return bytes(buffer.data())


def clipboard_image(mime):
    if mime.hasImage():
        image = mime.imageData()
        if isinstance(image, QPixmap):
            image = image.toImage()
        if isinstance(image, QImage):
            return image
    # Some clipboard providers expose encoded pixels without Qt's image format.
    for kind in ("image/png", "image/jpeg", "image/webp", "image/bmp"):
        if mime.hasFormat(kind):
            raw = mime.data(kind)
            if raw.size() > MAX_BYTES:
                raise ValueError(LIMIT_MESSAGE)
            buffer = QBuffer(raw)
            buffer.open(QIODevice.ReadOnly)
            reader = QImageReader(buffer, kind.split("/")[1].encode())
            size = reader.size()
            if size.isEmpty() or size.width() * size.height() > 40_000_000:
                raise ValueError("Pasted image is invalid or too large.")
            reader.setAutoTransform(True)
            return reader.read()
    return None


def prepare(mime, attached):
    """Return None for ordinary paste, otherwise a reviewed snapshot and optional thumbnail."""
    if mime is None:
        return None
    urls = mime.urls() if mime.hasUrls() else []
    if any(url.isLocalFile() for url in urls):
        if len(urls) + attached > MAX_FILES:
            raise ValueError(LIMIT_MESSAGE)
        files = []
        for url in urls:
            path = Path(url.toLocalFile())
            if not url.isLocalFile() or url.authority() or not path.is_absolute():
                raise ValueError("Paste local files only.")
            files.append(Attachment(upload_name(path.name), path, identity(path.stat())))
        return files, ""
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
