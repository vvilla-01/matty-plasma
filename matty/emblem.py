"""The server's own emblem, which the web panel fades into its corner. It is the picture of the TV home."""

import base64
from functools import partial

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QImage, QPainter

from .pictures import DRAWING

# Anybody may read it, so unlike the plugin's API it also answers a locked reader.
ROUTE = "/plugins/ceo.villa.matty/static/brand/logo"
LIMIT = 1024 * 1024  # Matty Plugin takes half of this.
BOX = (1440, 1440)  # The TV home needs a little less of it on a 4K screen.
TRIES = 2  # A drawing that is too much for the picture helper keeps other pictures waiting.
WAIT = 15_000, 600_000  # Until the first request after a bad connection, and at most.
FAINT = 8  # Of 255. Closer to the page than that, an emblem is as good as none.


def drawing(raw):
    """The plugin takes an SVG by the same sign. Only the picture helper reads the rest."""
    if not isinstance(raw, bytes) or len(raw) > LIMIT or b"<svg" not in raw[:1024].lower():
        return ""
    return DRAWING + base64.b64encode(raw).decode()


def lit(image):
    """The picture as light on a dark page, as in the web panel: its black lets the page through.

    With the brightest color of a pixel as its opacity, the colors are already premultiplied.
    """
    image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    width, height = image.width(), image.height()
    pixels = bytearray(image.constBits())

    def channel(at):
        plane = QImage(bytes(pixels[at::4]), width, height, width, QImage.Format.Format_Grayscale8)
        return plane.convertToFormat(QImage.Format.Format_RGB32)

    brightest = channel(0)
    painter = QPainter(brightest)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Lighten)
    painter.drawImage(0, 0, channel(1))
    painter.drawImage(0, 0, channel(2))
    painter.end()
    pixels[3::4] = bytes(brightest.constBits())[::4]
    form = QImage.Format.Format_ARGB32_Premultiplied
    return QImage(bytes(pixels), width, height, width * 4, form).copy()


def placed(image, dark):
    """The picture for a dark or a light page, or a null one if nobody would see it there."""
    if image.isNull():
        return image
    small = image.scaled(90, 90, mode=Qt.TransformationMode.SmoothTransformation)
    page = QImage(small.size(), QImage.Format.Format_RGB32)
    page.fill(0xFF000000 if dark else 0xFFFFFFFF)
    painter = QPainter(page)
    painter.drawImage(0, 0, small)
    painter.end()
    colors = bytearray(page.constBits())
    del colors[3::4]
    if (max(colors) if dark else 255 - min(colors)) < FAINT:
        return QImage()
    return lit(image) if dark else image


class Emblem(QObject):
    changed = Signal()

    def __init__(self, plugin, picture):
        super().__init__(plugin)
        self.plugin = plugin
        self._checked = picture
        self._gallery = None
        self._revision = self._ticket = 0
        self._again = QTimer(self, singleShot=True)
        self._again.timeout.connect(self._retry)
        self._forget()

    def _forget(self):
        self._ticket += 1
        self._has = None  # Unknown until the server says it.
        self._known = False
        self._source = self._tag = ""
        self._stale = self._asking = self._failed = False
        self._bad, self._tries = "", 0
        self._dark = None
        self._answered()

    def _answered(self):
        self._again.stop()
        self._wait = WAIT[0]

    def _later(self):
        self._again.start(self._wait)
        self._wait = min(self._wait * 2, WAIT[1])

    def _tell(self):
        self._revision += 1
        self.changed.emit()

    def _key(self, dark):
        return f"emblem:{self.plugin.shareOwner}:{'dark' if dark else 'light'}"

    def _drop(self):
        self._source = self._tag = ""
        if self._gallery:
            for dark in (True, False):
                self._gallery.drop(self._key(dark))

    def clear(self):
        self._drop()
        self._forget()
        self._tell()

    def show_pictures(self, provider):
        self._gallery = provider
        provider.ready.connect(self._decoded)
        provider.missing.connect(self._unreadable)

    def _ours(self, key):
        return key in (self._key(True), self._key(False))

    def _decoded(self, key, _):
        if self._ours(key):
            self._failed = False
            self._bad, self._tries = "", 0
            self._tell()

    def _unreadable(self, key):
        if self._ours(key):
            self._tries = self._tries + 1 if self._source == self._bad else 1
            self._bad = self._source
            # Without its tag the next answer brings the whole picture for another try.
            self._drop()
            self._failed = True
            if self._tries < TRIES:
                self._later()
            self._tell()

    def _retry(self):
        if not self._known:
            return self.plugin.refreshAccess()
        self._stale = self._has
        self._tell()

    def heard(self, access):
        """What the server says about this reader, or None if it gave no usable answer."""
        if access is None:
            if not self._known:
                self._has = False
                self._later()
                self._tell()
            return  # Otherwise nothing suggests that its last answer changed.
        if not self._known:
            self._known = True
            self._answered()
        artwork = access.get("artwork")
        self._has = isinstance(artwork, dict) and artwork.get("emblem") is True
        # An upload that replaces another is announced in the same way as any other change.
        self._stale = self._has
        if not self._has:
            self._ticket += 1
            self._asking = self._failed = False
            self._answered()
            self._drop()
        self._tell()

    def _load(self):
        self._stale, self._asking = False, True
        self._ticket += 1
        ticket = self._ticket

        def loaded(data, error, status, headers):
            if ticket != self._ticket:
                return
            self._asking = False
            source = "" if error or status != 200 else self._checked(data) or drawing(data)
            same = status == 304 and bool(self._source)
            # A transfer that breaks off has the status of a good one, and an error.
            answered = same or status == 404 or status == 200 and not error
            if answered:
                self._answered()
            else:
                self._later()
            if self._tries >= TRIES and source == self._bad:
                source = ""
            if source:
                if source != self._source:
                    self._drop()
                # After a failure the landscape stays until this one is decoded.
                self._source, self._tag = source, headers.get("etag", "")
            elif answered and not same or not self._source:
                # Through a bad connection the last one stays.
                self._drop()
                self._failed = True
            self._tell()

        options = {"headers": {"If-None-Match": self._tag}} if self._tag else {}
        self.plugin.api.request("GET", ROUTE, loaded, raw=True, media=True, **options)

    revision = Property(int, lambda self: self._revision, notify=changed)
    # Matty's own landscape is for a server without an emblem. Never show it only to replace it.
    absent = Property(bool, lambda self: self._has is False or self._failed, notify=changed)

    @Slot(bool, result=str)
    def picture(self, dark):
        """Nothing is asked of the server before a page wants to show it."""
        if not self._has or not self._gallery:
            return ""
        if dark != self._dark:
            # What fails to show on one page can still suit the other.
            self._dark = dark
            self._bad, self._tries = "", 0
            self._stale = self._stale or self._failed
        if self._stale and not self._asking:
            self._load()
        if not self._source:
            return ""
        return self._gallery.register(
            self._key(dark), self._source, BOX, "panel", still=True, finish=partial(placed, dark=dark)
        )
