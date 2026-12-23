"""Names, limits and open files of the person. No Qt, so that the files helper can use it too."""

import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from .upload_limits import MAX_RECORDING, MAX_UPLOAD, over_limit

MAX_FILES = 10
MAX_BYTES = 64 * 1024 * 1024
RECORDINGS = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".3gp", ".wav", ".flac", ".ogg", ".ogv"}
LIMIT_MESSAGE = "Select up to 10 files per message."
INVALID = "Choose local files only. Links and private application folders cannot be shared."
PROTECTED = "Matty is not allowed to read this file. Copy it to another folder and choose the copy."
CHANGED = "A file changed after you chose it. Choose it again to review it."


def input_limit(name):
    # This only admits a recording for inspection. Its bytes must match a supported container.
    return MAX_RECORDING if Path(name).suffix.lower() in RECORDINGS else MAX_UPLOAD


def upload_name(name):
    return re.sub(r'[\x00-\x1f\x7f-\x9f"\\/\u202a-\u202e\u2066-\u2069]', "_", name)


def local_path(value, *, clipboard=False):
    """Validate the path of an incoming offer without accessing any file."""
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
def parent(path):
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


def identity(info, limit=MAX_BYTES):
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Select local files only. Folders cannot be uploaded.")
    if info.st_size > limit:
        raise ValueError(over_limit(limit))
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


class Opened:
    """One open file. The name and folder are for display only, nothing opens it again by path."""

    def __init__(self, fd, name, folder=""):
        self.fd = fd
        self.name = upload_name(name)
        self.folder = folder
        self.lock = Lock()  # Every reader moves the same position.

    def identity(self, limit=None):
        return identity(os.fstat(self.fd), input_limit(self.name) if limit is None else limit)

    @contextmanager
    def reader(self, expected=None, limit=MAX_BYTES):
        """The whole file from its start. It must stay the same until the end."""
        with self.lock:
            before = self.identity(limit)
            if expected is not None and before != expected:
                raise ValueError(CHANGED)
            with os.fdopen(os.dup(self.fd), "rb", buffering=0) as src:
                src.seek(0)
                yield src
                if self.identity(limit) != before:
                    raise ValueError("A file changed while reading it. Choose it again to review it.")

    def read(self, limit=MAX_BYTES, expected=None):
        with self.reader(expected, limit) as src:
            return read_all(src, limit)

    def __del__(self):
        if getattr(self, "fd", -1) >= 0:
            os.close(self.fd)
            self.fd = -1


def read_all(src, limit=MAX_BYTES):
    size = os.fstat(src.fileno()).st_size
    if size > limit:
        raise ValueError(over_limit(limit))
    src.seek(0)
    parts = []
    while size and (part := src.read(size)):
        parts.append(part)
        size -= len(part)
    if size:
        raise ValueError("Could not read the entire file. Choose it again.")
    return b"".join(parts)


_READING = os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC


def open_plain(path, expected=None):
    """Open one regular file. No links on the way and no second name for the file."""
    try:
        return _open_plain(path, expected)
    except PermissionError:
        raise ValueError(PROTECTED) from None


def _open_plain(path, expected):
    with parent(path) as directory:
        selected = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        if stat.S_ISLNK(selected.st_mode) or stat.S_ISREG(selected.st_mode) and selected.st_nlink != 1:
            raise ValueError(INVALID)
        if expected is not None and identity(selected, input_limit(path.name)) != expected:
            raise ValueError(CHANGED)
        identity(selected, input_limit(path.name))
        fd = os.open(path.name, _READING | os.O_NOFOLLOW, dir_fd=directory)
    file = Opened(fd, path.name, str(path.parent))
    if not os.path.samestat(os.fstat(fd), selected):
        raise ValueError(CHANGED)
    return file


def open_chosen(path):
    """Open what a person named. Their folders may be links, but the file itself may not pose as another."""
    file = open_plain(Path(os.path.realpath(path.parent)) / path.name)
    file.folder = str(path.parent)
    return file
