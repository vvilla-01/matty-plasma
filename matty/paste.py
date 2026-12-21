"""Read local clipboard attachments only on Paste. A preview never starts an upload."""

import base64
import os
import re
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QImageReader, QPixmap

MAX_FILES = 10
MAX_BYTES = 64 * 1024 * 1024
LIMIT_MESSAGE = "Select up to 10 files, each at most 64 MiB."
INVALID = "Choose local files only. Links and private application folders cannot be shared."


def upload_name(name):
    return re.sub(r'[\x00-\x1f\x7f-\x9f"\\/\u202a-\u202e\u2066-\u2069]', "_", name)


def local_path(value, *, clipboard=False):
    """Validate an incoming offer without accessing any file until user review."""
    if not isinstance(value, str) or not value or len(value) > 4096 or "\x00" in value or "://" in value:
        raise ValueError(INVALID)
    path = Path(value)
    if not path.is_absolute() or value.startswith("//") or not path.name:
        raise ValueError(INVALID)
    if any(p.startswith(".") for p in path.parts[1:]) or path.parts[1] in ("dev", "proc", "sys"):
        raise ValueError(INVALID)
    for part in path.parts[1:]:
        # A pasted quote is displayed and sent as an underscore.
        display = part.replace('"', "_") if clipboard else part
        if upload_name(part) != display:
            raise ValueError("Rename files with ambiguous characters before sharing.")
    value.encode("utf-8")
    return path


@contextmanager
def _parent(path):
    """Walk local Linux directories without traversing links, including at upload time."""
    if path.anchor != "/" or not path.name or ".." in path.parts or path.parts[1] in ("dev", "proc", "sys"):
        raise ValueError(INVALID)
    flags = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open("/", flags)
    try:
        for component in path.parts[1:-1]:
            try:
                child = os.open(component, flags, dir_fd=directory)
            except NotADirectoryError as exc:
                raise ValueError(INVALID) from exc
            os.close(directory)
            directory = child
        yield directory
    finally:
        os.close(directory)


def snapshot(path):
    # Avoid probing protected paths while confined.
    try:
        labels = Path("/proc/self/attr/current").read_bytes().split(b":")
    except OSError:
        labels = []
    if labels[2:3] == [b"matty_plasma_t"] and not path.is_relative_to(Path.home()):
        raise ValueError("Copy the files into your home folder before sharing.")
    with _parent(path) as directory:
        info = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        if info.st_nlink != 1:
            raise ValueError(INVALID)
        return identity(info)


def identity(info):
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Select local files only. Folders cannot be uploaded.")
    if info.st_size > MAX_BYTES:
        raise ValueError(LIMIT_MESSAGE)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read_file(path, expected=None):
    """Check the actual descriptor before reading. Replaced files need a new preview."""
    with _parent(path) as directory:
        selected = identity(os.stat(path.name, dir_fd=directory, follow_symlinks=False))
        flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_NOCTTY
        fd = os.open(path.name, flags, dir_fd=directory)
    with os.fdopen(fd, "rb") as src:
        before = identity(os.fstat(src.fileno()))
        if before != selected or (expected is not None and before != expected):
            raise ValueError("A file changed after pasting. Paste it again to review it.")
        data = src.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError(LIMIT_MESSAGE)
        if len(data) != before[2] or identity(os.fstat(src.fileno())) != before:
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
            if not url.isLocalFile() or url.authority():
                raise ValueError("Paste local files only.")
            path = local_path(url.toLocalFile(), clipboard=True)
            files.append(Attachment(upload_name(path.name), path, snapshot(path)))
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
