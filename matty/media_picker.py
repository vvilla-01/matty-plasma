"""Remote-controlled, local-only media browsing. Expose row numbers, never file URLs."""

import base64
import os
import weakref
from collections import OrderedDict
from pathlib import Path
from threading import Event

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QModelIndex,
    QStandardPaths,
    Qt,
    QThreadPool,
    Signal,
    Slot,
)

from .paste import (
    LIMIT_MESSAGE,
    MAX_FILES,
    Attachment,
    _parent,
    checked_file,
    identity,
    input_limit,
    local_path,
    read_snapshot,
    snapshot,
)
from .recording_compression import _input, _run, container, memory_file
from .upload_limits import size_text
from .upload_previews import picture

KINDS = {
    suffix: kind
    for kind, suffixes in {
        "photo": "jpg jpeg png gif webp",
        "video": "mp4 mov m4v webm mkv avi 3gp ogv",
        "audio": "wav flac mp3 ogg m4a aiff aac opus mka",
    }.items()
    for suffix in suffixes.split()
}
MAX_ROWS = 1000


def _roots():
    home = Path.home()
    result = []
    for location, fallback in (
        (QStandardPaths.PicturesLocation, "Pictures"),
        (QStandardPaths.MoviesLocation, "Videos"),
        (QStandardPaths.DownloadLocation, "Downloads"),
    ):
        try:
            path = local_path(QStandardPaths.writableLocation(location))
            if not path.is_relative_to(home) or path == home:
                raise ValueError
        except ValueError:
            path = home / fallback
        result.append(path)
    return result


def _scan(directories, recent, stop):
    """Merge Pictures and Videos, including one level of albums, without following links."""
    rows = []
    roots = list(dict.fromkeys(directories))
    folders = list(roots)
    remaining = 25000
    opened = False
    partial = False
    for folder in folders:
        if stop.is_set() or not remaining:
            break
        try:
            with _parent(folder / "entry") as parent:
                fd = os.open(".", os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent)
            try:
                with os.scandir(fd) as entries:
                    opened = True
                    for entry in entries:
                        if stop.is_set() or not remaining:
                            break
                        remaining -= 1
                        if entry.name.startswith("."):
                            continue
                        try:
                            path = local_path(str(folder / entry.name))
                            if entry.is_dir(follow_symlinks=False):
                                if not recent:
                                    rows.append((Attachment(path.name, path), "folder"))
                                elif folder in roots and path not in folders:
                                    if len(folders) < 50:
                                        folders.append(path)
                                    else:
                                        partial = True
                                continue
                            kind = KINDS.get(path.suffix[1:].lower())
                            if kind and entry.is_file(follow_symlinks=False):
                                info = entry.stat(follow_symlinks=False)
                                if info.st_nlink == 1 and info.st_size:
                                    expected = identity(info, input_limit(path))
                                    rows.append((Attachment(path.name, path, expected), kind))
                        except (OSError, ValueError):
                            continue
            finally:
                os.close(fd)
        except (OSError, ValueError):
            continue
    rows.sort(
        key=lambda pair: (
            (0, pair[0].name.casefold())
            if pair[1] == "folder"
            else (1, -pair[0].expected[3], pair[0].name.casefold())
        )
    )
    if not opened and not recent:
        return [], "Folder unavailable. Choose a different location."
    limited = partial or not remaining or len(rows) > MAX_ROWS
    return rows[:MAX_ROWS], "Showing a limited selection. Use Other files for more." if limited else ""


def _preview(item, kind, stop):
    with checked_file(item.path, item.expected, input_limit(item.path)) as src:
        if kind == "photo":
            return picture(read_snapshot(src))
        fmt = container(src.read(16))
        if fmt not in ("mov", "matroska", "avi", "ogg"):
            return ""
        # Seekable input by descriptor, no autodetected playlists, no network,
        # no temporary files. Decode one silent frame on the preview worker.
        command = [
            "/usr/bin/ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-max_alloc",
            "67108864",
            "-filter_threads",
            "1",
            "-threads",
            "1",
            "-hwaccel",
            "none",
            *_input(fmt),
            "-map",
            "0:V:0",
            "-frames:v",
            "1",
            "-an",
            "-sn",
            "-dn",
            "-map_metadata",
            "-1",
            "-map_metadata:s",
            "-1",
            "-vf",
            "scale=320:200:force_original_aspect_ratio=decrease",
            "-c:v",
            "mjpeg",
            "-threads",
            "1",
            "-f",
            "image2pipe",
            "pipe:1",
        ]
        with memory_file() as out:
            if _run(command, src, out, stop, 5, 262144) and out.tell():
                out.seek(0)
                return "data:image/jpeg;base64," + base64.b64encode(out.read()).decode("ascii")
    return ""


class MediaPicker(QAbstractListModel):
    """Scope selections and asynchronous previews to the active composer."""

    changed = Signal()
    ready = Signal(int)
    _loaded = Signal(object, object, str)
    _rendered = Signal(object, int, str)
    LABEL, KIND, DETAIL, THUMB, CHOSEN = range(Qt.UserRole + 1, Qt.UserRole + 6)

    def __init__(self, client):
        super().__init__(client)
        self.client = weakref.proxy(client)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.stop = Event()
        self.rows = []
        self.selected = {}
        self.thumbs = OrderedDict()
        self.pending = set()
        self.context = None
        self.stack = []
        self.section = 0
        self.notice = ""
        self.busy = False
        self._loaded.connect(self._finish, Qt.QueuedConnection)
        self._rendered.connect(self._show, Qt.QueuedConnection)
        client.sessionEnded.connect(self.clear)

    loading = Property(bool, lambda s: s.busy, notify=changed)
    message = Property(str, lambda s: s.notice, notify=changed)
    picked = Property(int, lambda s: len(s.selected), notify=changed)
    album = Property(int, lambda s: s.section, notify=changed)
    folder = Property(str, lambda s: s.stack[-1][0].name if s.stack else "", notify=changed)

    def roleNames(self):
        return {
            self.LABEL: b"fileLabel",
            self.KIND: b"kind",
            self.DETAIL: b"detail",
            self.THUMB: b"thumbnail",
            self.CHOSEN: b"chosen",
        }

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role):
        i = index.row()
        if not index.isValid() or i >= len(self.rows):
            return None
        item, kind = self.rows[i]
        if role == self.LABEL:
            return item.name
        if role == self.KIND:
            return kind
        if role == self.DETAIL:
            if item.expected:
                size = item.expected[2]
                if size >= 1024 * 1024:
                    return f"{size / (1024 * 1024):.1f} MiB"
                if size >= 1024:
                    return f"{size / 1024:.1f} KiB"
                return size_text(size)
            return ""
        if role == self.CHOSEN:
            return item.path in self.selected
        if role == self.THUMB:
            if kind in ("photo", "video") and i not in self.thumbs and i not in self.pending:
                self._request(i, item, kind)
            return self.thumbs.get(i, "")

    def _request(self, i, item, kind):
        stop = self.stop
        self.pending.add(i)

        def work():
            if stop.is_set():
                return
            try:
                image = _preview(item, kind, stop)
            except (OSError, ValueError):
                image = ""
            if not stop.is_set():
                self._rendered.emit(stop, i, image)

        # New visible tiles take priority over those scrolled off screen.
        self.pool.start(work, len(self.pending))

    @Slot(object, int, str)
    def _show(self, stop, i, image):
        if stop is not self.stop or stop.is_set():
            return
        self.pending.discard(i)
        self.thumbs[i] = image
        if len(self.thumbs) > 64:
            self.thumbs.popitem(last=False)
        self.dataChanged.emit(self.index(i), self.index(i), [self.THUMB])

    def _reset(self):
        self.stop.set()
        self.pool.clear()
        self.beginResetModel()
        self.rows.clear()
        self.thumbs.clear()
        self.pending.clear()
        self.busy = False
        self.notice = ""
        self.endResetModel()

    @Slot()
    def clear(self):
        self.context = None
        self.selected.clear()
        self.stack.clear()
        self._reset()
        self.changed.emit()

    def shutdown(self):
        self.clear()
        self.pool.waitForDone(2000)

    @Slot()
    def begin(self):
        self.clear()
        self.context = self.client._paste_context()
        self.roots = _roots()
        self.choose(0)

    @Slot(int)
    def choose(self, section):
        if self.context is None or not 0 <= section <= 3:
            return
        self.section = section
        self.stack.clear()
        self._open()

    def _open(self, restore=0):
        self._reset()
        stop = self.stop = Event()
        self.restore = restore
        recent = self.section == 0
        dirs = (
            self.roots[:2]
            if recent
            else [self.stack[-1][0] if self.stack else self.roots[self.section - 1]]
        )
        self.busy = True
        self.changed.emit()

        def work():
            rows, notice = _scan(dirs, recent, stop)
            if not stop.is_set():
                self._loaded.emit(stop, rows, notice)

        self.pool.start(work)

    @Slot(object, object, str)
    def _finish(self, stop, rows, notice):
        if stop is not self.stop or stop.is_set():
            return
        self.beginResetModel()
        self.rows = rows
        self.busy = False
        self.notice = notice
        self.endResetModel()
        self.changed.emit()
        self.ready.emit(min(self.restore, len(rows) - 1))

    @Slot(result=bool)
    def up(self):
        if not self.stack:
            return False
        _, row = self.stack.pop()
        self._open(row)
        return True

    @Slot(int)
    def toggle(self, i):
        if not 0 <= i < len(self.rows):
            return
        item, kind = self.rows[i]
        self.notice = ""
        if kind == "folder":
            self.stack.append((item.path, i))
            self._open()
            return
        if item.path in self.selected:
            del self.selected[item.path]
        elif len(self.selected) + len(self.client.attachments) >= MAX_FILES:
            self.notice = LIMIT_MESSAGE
        else:
            self.selected[item.path] = item
        self.dataChanged.emit(self.index(i), self.index(i), [self.CHOSEN])
        self.changed.emit()

    @Slot(result=bool)
    def attach(self):
        client = self.client
        items = list(self.selected.values())
        if not items:
            return False
        try:
            if not client._can_upload() or client._sending or self.context != client._paste_context():
                raise ValueError("Reopen the picker in an active conversation.")
            if len(items) + len(client.attachments) > MAX_FILES:
                raise ValueError(LIMIT_MESSAGE)
            for item in items:
                if snapshot(item.path) != item.expected:
                    raise ValueError("A selection changed. Reopen the picker and review it.")
            for item in items:
                if self.context != client._paste_context():
                    return False
                client._upload_bytes(item.name, item.source())
                self.selected.pop(item.path, None)
        except (OSError, ValueError) as exc:
            self.notice = (
                str(exc) if isinstance(exc, ValueError) else "Cannot read this file. Select it again."
            )
            if self.rows:
                self.dataChanged.emit(self.index(0), self.index(len(self.rows) - 1), [self.CHOSEN])
            self.changed.emit()
            return False
        self.clear()
        return True
