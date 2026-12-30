"""Show pictures decoded elsewhere. The interface only ever receives finished pixels."""

import base64
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from time import monotonic
from weakref import WeakValueDictionary

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QImage
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickImageProvider

from . import decoder

QML_IMPORT_NAME = "Matty.Playback"
QML_IMPORT_MAJOR_VERSION = 1

MIB = 1024 * 1024
URL = "image://matty-preview/"
MOVIE = "movie:"
DRAWING = "data:image/svg+xml;base64,"
PREVIEW_BOX = (1080, 1080)
MOVIE_BOX = (1920, 1920)
# Decoded pixels kept for tiles scrolling back into view.
PREVIEW_BUDGET = 32 * MIB
BUDGETS = {"chat": PREVIEW_BUDGET, "panel": 64 * MIB}
_tokens = count(1)
_owners = WeakValueDictionary()
# Python joins these before process exit. The first picture starts each thread.
_preview_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="matty-preview")
_movie_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="matty-movie")


def content(src):
    """The bytes of one of Matty's own data addresses."""
    return base64.b64decode(src.partition(",")[2])


def moving(src):
    """Any GIF, or a WebP whose header announces animation."""
    if src.startswith("data:image/gif;base64,"):
        return True
    prefix = "data:image/webp;base64,"
    if not src.startswith(prefix):
        return False
    return moving_webp(base64.b64decode(src[len(prefix) : len(prefix) + 28]))


def moving_webp(header):
    """Whether these first bytes are of a WebP that announces animation."""
    return (
        len(header) >= 21 and header[:4] == b"RIFF" and header[8:16] == b"WEBPVP8X" and bool(header[20] & 2)
    )


def _decode_preview(src, box):
    if src.startswith(DRAWING):
        return decoder.pictures.drawing(content(src), box)
    return decoder.pictures.picture(content(src), box)


class PreviewProvider(QQuickImageProvider):
    """Keep decoded pixels private to this engine, outside Qt's global cache."""

    done = Signal(str, str, QImage)
    ready = Signal(str, str)
    missing = Signal(str)

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.tokens = {}
        self.sources = OrderedDict()
        self.aspects = {}
        self.groups = {}
        self.pixels = {name: OrderedDict() for name in BUDGETS}
        self.used = dict.fromkeys(BUDGETS, 0)
        self.reels = {}
        self.frames = {}
        self.loading = None
        self.done.connect(self._publish, Qt.QueuedConnection)

    def _token(self, key, group):
        # A new address for every replacement, even across sign-outs and
        # servers with identical file IDs.
        if key not in self.tokens:
            self.tokens[key] = token = str(next(_tokens))
            self.groups[token] = group
        return self.tokens[key]

    def register(self, key, src, box=PREVIEW_BOX, group="chat", still=False, finish=None):
        """Return an address once the picture is decoded, or at once for a moving one.

        With still, a moving picture gives its first frame, for places where nothing plays.
        finish changes the decoded pixels, on the thread that waits for them.
        """
        token = self._token(key, group)
        if not still and moving(src):
            self.reels[token] = src
            _owners[token] = self
            return MOVIE + token
        return URL + token if self._have(key, token, src, box, finish) else ""

    def still(self, key, src, box=PREVIEW_BOX):
        """Pixels of a picture or of the first frame of a moving one, once decoded."""
        token = self._token(key, "chat")
        return QImage(self.pixels["chat"][token]) if self._have(key, token, src, box) else None

    def _have(self, key, token, src, box, finish=None):
        pixels = self.pixels[self.groups[token]]
        if token in pixels:
            pixels.move_to_end(token)
            return True
        if self.loading != token:
            self.sources[key] = src, box, finish
            self.sources.move_to_end(key)
            self._next()
        return False

    def drop(self, key):
        token = self.tokens.pop(key, None)
        self.sources.pop(key, None)
        self.aspects.pop(token, None)
        self.reels.pop(token, None)
        group = self.groups.pop(token, "chat")
        image = self.pixels[group].pop(token, None)
        if image is not None:
            self.used[group] -= image.sizeInBytes()

    def clear(self):
        for store in (self.tokens, self.sources, self.aspects, self.groups, self.reels):
            store.clear()
        for name, pixels in self.pixels.items():
            pixels.clear()
            self.used[name] = 0
        # Another server or account starts with a decoder that saw nothing.
        _preview_worker.submit(decoder.pictures.close)
        _movie_worker.submit(decoder.movies.close)

    def aspect(self, key):
        return self.aspects.get(self.tokens.get(key))

    def decoded(self, key):
        token = self.tokens.get(key)
        return token in self.pixels[self.groups.get(token, "chat")]

    def _next(self):
        # Favor newly visible tiles. Decode only one at a time and publish
        # on the GUI thread. Qt can cancel a loader while recycling an item,
        # so never call into Python from Qt's own pixmap reader thread.
        if self.loading or not self.sources:
            return
        key, (src, box, finish) = self.sources.popitem()
        token = self.loading = self.tokens[key]

        def run():
            try:
                image = _decode_preview(src, box)
                if finish:
                    image = finish(image)
            except (MemoryError, ValueError, OSError):
                image = QImage()
            try:
                self.done.emit(key, token, image)
            except RuntimeError:
                pass  # The owning engine has already shut down.

        _preview_worker.submit(run)

    @Slot(str, str, QImage)
    def _publish(self, key, token, image):
        self.loading = None
        if self.tokens.get(key) == token:
            if image.isNull():
                self.missing.emit(key)
            else:
                group = self.groups[token]
                pixels = self.pixels[group]
                self.aspects[token] = image.width() / image.height()
                pixels[token] = image
                self.used[group] += image.sizeInBytes()
                # Always keep the newest, even a photo larger than the budget.
                # The interface has yet to fetch it.
                while self.used[group] > BUDGETS[group] and len(pixels) > 1:
                    self.used[group] -= pixels.popitem(last=False)[1].sizeInBytes()
                self.ready.emit(key, URL + token)
        self._next()

    def requestImage(self, token, size, requested):
        reel, _, frame = token.partition("-")
        if frame:
            image = self.frames.get(reel)
        else:
            image = next((p[token] for p in self.pixels.values() if token in p), None)
        return QImage(image) if image is not None else QImage()


NULL, READY, LOADING, ERROR = range(4)  # Image.Status in QML.


@QmlElement
class MovieFeed(QObject):
    """Play one moving picture. Each frame arrives from the helper shortly before it is due."""

    changed = Signal()
    frameChanged = Signal()
    _arrived = Signal(int, object, QImage)
    _running = 0

    def __init__(self, parent=None):
        super().__init__(parent)
        self._name = f"m{next(_tokens)}"
        self._source = self._url = ""
        self._provider = None
        self._serial = self._shown = self._frames = self._current = self._opens = 0
        self._status = NULL
        self._playing, self._paused = True, False
        self._movie = None
        self._pending = None
        self._asking = self._ended = False
        self._due = 0.0
        self._timer = QTimer(self, singleShot=True)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._show)
        self._arrived.connect(self._receive, Qt.ConnectionType.QueuedConnection)
        name = self._name
        self.destroyed.connect(lambda: MovieFeed._forget(name))

    # Movies open in the helper. Only used on the GUI thread.
    _open = {}

    @staticmethod
    def _forget(name):
        """Also reached while QML destroys the item, when self no longer works."""
        entry = MovieFeed._open.pop(name, None)
        if entry:
            movie, provider = entry
            provider.frames.pop(name, None)
            _movie_worker.submit(decoder.movies.notify, {"op": "close", "movie": movie})
            if not MovieFeed._open:
                _movie_worker.submit(MovieFeed._rest)

    @staticmethod
    def _rest():
        # Nothing moves any more, so no process is needed either.
        if not MovieFeed._open:
            decoder.movies.close()

    status = Property(int, lambda self: self._status, notify=changed)
    frameCount = Property(int, lambda self: self._frames, notify=changed)
    currentFrame = Property(int, lambda self: self._current, notify=frameChanged)
    url = Property(str, lambda self: self._url, notify=frameChanged)

    def _set_source(self, source):
        if source == self._source:
            return
        self._source = source
        self._reset()
        self._status = NULL
        self._opens = 0
        token = source.removeprefix(MOVIE)
        self._provider = _owners.get(token) if source.startswith(MOVIE) else None
        if source and (not self._provider or token not in self._provider.reels):
            self._status = ERROR
        elif source:
            self._status = LOADING
            self._begin()
        self.frameChanged.emit()
        self.changed.emit()

    def _set_playing(self, playing):
        if playing != self._playing:
            self._playing = playing
            self._continue()
            self.changed.emit()

    def _set_paused(self, paused):
        if paused != self._paused:
            self._paused = paused
            self._continue()
            self.changed.emit()

    source = Property(str, lambda self: self._source, _set_source, notify=changed)
    playing = Property(bool, lambda self: self._playing, _set_playing, notify=changed)
    paused = Property(bool, lambda self: self._paused, _set_paused, notify=changed)

    def _reset(self):
        self._serial += 1
        self._timer.stop()
        self._pending = None
        self._asking = self._ended = False
        self._url = ""
        self._frames = self._current = self._shown = 0
        self._forget(self._name)

    def _ask(self, job):
        serial, arrived = self._serial, self._arrived
        self._asking = True

        def run():
            try:
                reply, image = job()
            except decoder.FAILURES:
                reply, image = None, QImage()
            try:
                arrived.emit(serial, reply, image)
            except RuntimeError:
                pass  # The item is gone.

        _movie_worker.submit(run)

    def _begin(self):
        src = self._provider.reels.get(self._source.removeprefix(MOVIE))
        if src is None:
            self._fail()
            return
        self._forget(self._name)
        movie = self._movie = next(_tokens)
        self._open[self._name] = movie, self._provider
        self._opens += 1

        def job():
            data = content(src)
            found = decoder.probe(data)
            if not found:
                raise ValueError
            opened, _ = decoder.movies.request(
                dict(op="open", movie=movie, kind=found[0], box=MOVIE_BOX), data
            )
            reply, image = decoder.movies.request(dict(op="next", movie=movie), box=MOVIE_BOX)
            return reply | {"frames": opened.get("frames")}, image

        self._ask(job)

    def _fail(self):
        self._reset()
        self._status = ERROR
        self.frameChanged.emit()
        self.changed.emit()

    @Slot(int, object, QImage)
    def _receive(self, serial, reply, image):
        if serial != self._serial:
            return
        self._asking = False
        if reply is None:
            # Another picture may have taken the shared helper down. Start
            # over once or twice, but never keep restarting a broken one.
            if self._opens < 3:
                self._begin()
            else:
                self._fail()
            return
        if image.isNull():
            self._ended = True
            if not self._url:
                self._fail()  # Not one frame of it can be read.
            return
        if "frames" in reply:
            frames = reply["frames"]
            self._frames = frames if type(frames) is int and 0 < frames <= 100_000 else 0
        delay = reply.get("delay")
        delay = delay if type(delay) is int and 10 < delay <= 60_000 else 100
        index = reply.get("index")
        self._pending = image, delay, index if type(index) is int and 0 <= index < 2**31 else 0
        self._continue()

    def _continue(self):
        """Always show a first frame. Later ones only while playing."""
        if self._pending and (not self._url or (self._playing and not self._paused)):
            if not self._timer.isActive():
                self._timer.start(max(0, round((self._due - monotonic()) * 1000)))
        else:
            self._timer.stop()

    def _show(self):
        if not self._pending or not self._provider:
            return
        image, delay, self._current = self._pending
        self._pending = None
        first = not self._url
        self._shown += 1
        now = monotonic()
        # Keep the rhythm after a slightly late frame. Never rush after a pause.
        self._due = max(self._due, now - delay / 2000) + delay / 1000
        self._provider.frames[self._name] = image
        self._url = f"{URL}{self._name}-{self._shown}"
        if self._shown > 2:
            self._opens = 1
        self.frameChanged.emit()
        if first:
            self._status = READY
            self.changed.emit()
        if self._frames != 1 and not self._asking and not self._ended:
            movie = self._movie
            self._ask(lambda: decoder.movies.request(dict(op="next", movie=movie), box=MOVIE_BOX))
