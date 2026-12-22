"""Private, in-memory profile banner preparation and cropping for Matty Plugin."""

import base64
import math
import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import (
    Property,
    QBuffer,
    QIODevice,
    QObject,
    QRect,
    QSize,
    Qt,
    QThreadPool,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QImage, QImageReader, QPainter

from .config import read_regular

MIB = 1024**2
BAD_IMAGE = "Choose a readable JPEG, PNG or GIF."
BAD_CROP = "This selection cannot be saved. Reset the frame and try again."


def crop_rect(rect):
    """Accept the server's one ten-thousandth rounding tolerance, but draw inside the edge."""
    if not isinstance(rect, list) or len(rect) != 4:
        return []
    if not all(type(v) in (float, int) and 0 <= v <= 1 for v in rect):
        return []
    x, y, w, h = rect
    if min(w, h) < 0.05 or max(x + w, y + h) > 1.00010001:
        return []
    return [x, y, min(w, 1 - x), min(h, 1 - y)]


@dataclass(frozen=True)
class Shape:
    """What Matty Plugin accepts for one kind of profile picture."""

    route: str
    noun: str
    aspect: int
    crop: tuple  # Narrowest and widest shape of a GIF's selection, each as a fraction.
    side: tuple  # Shortest and longest side of a GIF's logical screen.
    frames: int
    pixels: int
    gif_bytes: int
    still_height: tuple
    still_bytes: int
    alpha: bool


BANNER = Shape(
    "/me/banner",
    "banner",
    3,
    ((5, 2), (7, 2)),
    (64, 2400),
    300,
    419_430_400,
    8 * MIB,
    (64, 500),
    2 * MIB,
    True,
)
# The picture behind a name in the member list. The server takes no PNG here.
ROW = Shape(
    "/me/look/picture",
    "picture",
    6,
    ((5, 1), (15, 2)),
    (16, 640),
    150,
    61_440_000,
    MIB,
    (16, 100),
    256 * 1024,
    False,
)


def gif_crop(rect, width, height, shape=BANNER):
    """Send only plain decimal numbers accepted by the plugin, in fractions of the GIF."""
    if not rect:
        return None
    if not crop_rect(rect):
        raise ValueError(BAD_CROP)
    x, y, w, h = (int(v * 10000 + 0.5) for v in rect)
    (low, low_of), (high, high_of) = shape.crop
    if not (low * h * height <= low_of * w * width and high_of * w * width <= high * h * height):
        raise ValueError(BAD_CROP)
    return [v / 10000 if v % 10000 else v // 10000 for v in (min(x, 10000 - w), min(y, 10000 - h), w, h)]


def clean_gif(raw, *, banner=True, shape=BANNER):
    """Check frame bounds and budgets. Preserve timing, looping and frames without private metadata."""
    if banner and len(raw) > shape.gif_bytes:
        raise ValueError(f"Choose a GIF no larger than {shape.gif_bytes // MIB} MiB.")
    if len(raw) < 13 or raw[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError(BAD_IMAGE)
    width, height = struct.unpack_from("<HH", raw, 6)
    if not min(width, height):
        raise ValueError(BAD_IMAGE)
    if banner and (min(width, height) < shape.side[0] or max(width, height) > shape.side[1]):
        raise ValueError(f"Each side of a GIF must be between {shape.side[0]} and {shape.side[1]} pixels.")

    def palette(flags):
        return 6 << (flags & 7) if flags & 128 else 0

    pos = 13 + palette(raw[10])
    output = bytearray(raw[:pos])
    frames = pixels = 0
    looped = False
    control = b""
    while pos < len(raw):
        start, block = pos, raw[pos]
        if block == 0x3B and frames:
            output.append(block)
            return bytes(output)
        if block == 0x2C and pos + 10 <= len(raw):
            x, y, w, h, flags = struct.unpack_from("<HHHHB", raw, pos + 1)
            if not min(w, h) or x + w > width or y + h > height:
                raise ValueError(BAD_IMAGE)
            frames += 1
            pixels += w * h
            if banner and (frames > shape.frames or pixels > shape.pixels):
                raise ValueError("Choose a shorter GIF or one with smaller frames.")
            if frames > 100_000:
                raise ValueError(BAD_IMAGE)
            pos += 11 + palette(flags)  # Image descriptor, palette and LZW code size.
            if pos >= len(raw) or not 2 <= raw[pos - 1] <= 8 or not raw[pos]:
                raise ValueError(BAD_IMAGE)
            output += control
            control = b""
        elif block == 0x21 and pos + 3 <= len(raw):
            label = raw[pos + 1]
            pos += 2
            if label == 0xF9:
                if raw[pos] != 4 or raw[pos + 5 : pos + 6] != b"\x00":
                    raise ValueError(BAD_IMAGE)
                control = raw[start : pos + 6]
            if label == 0x01:
                # Plain text can reveal information even when the viewer
                # doesn't render it. It also consumes any pending control.
                if raw[pos] != 12:
                    raise ValueError(BAD_IMAGE)
                control = b""
            if (
                label == 0xFF
                and not looped
                and raw[pos : pos + 12] in (b"\x0bNETSCAPE2.0", b"\x0bANIMEXTS1.0")
            ):
                if raw[pos + 12 : pos + 14] == b"\x03\x01" and pos + 16 <= len(raw):
                    output += b"\x21\xff\x0bNETSCAPE2.0\x03\x01" + raw[pos + 14 : pos + 16] + b"\x00"
                    looped = True
        else:
            raise ValueError(BAD_IMAGE)
        # Both image data and extension payloads are runs of size-prefixed blocks.
        while pos < len(raw) and raw[pos]:
            pos += 1 + raw[pos]
        if pos >= len(raw):
            raise ValueError(BAD_IMAGE)
        pos += 1
        if block == 0x2C:
            output += raw[start:pos]
    raise ValueError(BAD_IMAGE)


def _encode(image, fmt, quality=-1):
    output = QBuffer()
    output.open(QIODevice.WriteOnly)
    if not image.save(output, fmt, quality):
        raise ValueError("Could not encode the banner.")
    return bytes(output.data())


def still_banner(image, rect, shape=BANNER):
    """Crop upright pixels to the shape. Rendering to a fresh image drops EXIF and text fields."""
    width, height = image.width(), image.height()
    x, y, w, h = rect or [0, 0, 1, 1]
    if not all(type(v) in (float, int) and 0 <= v <= 1 for v in (x, y, w, h)) or min(w, h) <= 0:
        raise ValueError(BAD_CROP)
    cut_width = max(1, min(round(width * w), shape.aspect * height))
    cut_height = max(1, cut_width // shape.aspect)
    left = min(width - cut_width, max(0, math.floor((x + w / 2) * width - cut_width / 2 + 1e-6)))
    top = min(height - cut_height, max(0, math.floor((y + h / 2) * height - cut_height / 2 + 1e-6)))
    out_height = max(shape.still_height[0], min(shape.still_height[1], cut_height))
    target = QImage(out_height * shape.aspect, out_height, QImage.Format_RGBA8888)
    target.fill(Qt.transparent)
    with QPainter(target) as painter:
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawImage(target.rect(), image, QRect(left, top, cut_width, cut_height))
    if image.hasAlphaChannel() and bytes(target.constBits())[3::4].count(255) < target.width() * out_height:
        if shape.alpha:
            data = _encode(target, "PNG")
            if len(data) <= shape.still_bytes:
                return data, "image/png"
        flat = QImage(target.size(), QImage.Format_RGB32)
        flat.fill(0xFF2E2E2E)
        with QPainter(flat) as painter:
            painter.drawImage(0, 0, target)
        target = flat
    data = _encode(target, "JPEG", 88)
    if len(data) > shape.still_bytes:
        raise ValueError(f"This {shape.noun} is too large. Choose a simpler picture.")
    return data, "image/jpeg"


class GifPreview:
    """Give Qt a seekable source for looping without caching every decoded frame."""

    def __init__(self):
        self._file = None
        self._source = ""

    def clear(self):
        if self._file:
            self._file.close()
        self._file = None
        self._source = ""

    def show(self, source):
        if not source.startswith("data:image/gif;base64,"):
            self.clear()
            return source
        if self._source != source:
            self.clear()
            try:
                self._file = os.fdopen(os.memfd_create("matty-banner"), "w+b")
                self._file.write(base64.b64decode(source.split(",", 1)[1]))
                self._file.seek(0)
            except OSError:
                self.clear()
                return ""
            self._source = source
        return f"file:///proc/self/fd/{self._file.fileno()}"


@dataclass
class Draft:
    preview: str
    width: int
    height: int
    image: QImage | None = None
    gif: bytes | None = None
    version: str = ""
    crop: list | None = None


def prepare(local_url, shape=BANNER):
    """Read the selected file once, so a later change cannot change the image sent."""
    url = QUrl(local_url)
    if not url.isLocalFile() or url.host():
        raise ValueError("Choose a local picture.")
    path = Path(url.toLocalFile())
    raw = read_regular(path, 32 * MIB)
    gif = raw.startswith((b"GIF87a", b"GIF89a"))
    if gif and len(raw) > shape.gif_bytes:
        raise ValueError(
            f"Choose a GIF up to {shape.gif_bytes // MIB} MiB or a still picture up to 32 MiB."
        )
    if gif:
        raw = clean_gif(raw, shape=shape)
    elif not raw.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8")):
        raise ValueError(BAD_IMAGE)
    buf = QBuffer()
    buf.setData(raw)
    buf.open(QIODevice.ReadOnly)
    reader = QImageReader(buf)
    reader.setAutoTransform(True)
    size = reader.size()
    w, h = size.width(), size.height()
    if min(w, h) < 1:
        raise ValueError(BAD_IMAGE)
    scale = min(1, math.sqrt(16_000_000 / (w * h)), 16384 / max(w, h))
    if scale < 1:
        reader.setScaledSize(QSize(max(1, int(w * scale)), max(1, int(h * scale))))
    image = reader.read()
    if image.isNull():
        raise ValueError(BAD_IMAGE)
    if gif:
        return Draft("data:image/gif;base64," + base64.b64encode(raw).decode(), w, h, gif=raw)
    # QImageReader applied EXIF orientation. Both views now use the same normalized coordinates.
    preview = image
    if max(image.width(), image.height()) > 2400:
        preview = image.scaled(2400, 2400, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    fmt = "png" if image.hasAlphaChannel() else "jpeg"
    data = _encode(preview, fmt, -1 if fmt == "png" else 92)
    return Draft(
        f"data:image/{fmt};base64," + base64.b64encode(data).decode(),
        image.width(),
        image.height(),
        image=image,
    )


class BannerEditor(QObject):
    """Keep the original local pixels out of the transport until the user presses Save."""

    started = Signal()
    finished = Signal()
    changed = Signal()
    draftChanged = Signal()
    _result = Signal(int, object, str)

    def __init__(self, plugin, shape=BANNER):
        super().__init__(plugin)
        self.shape = shape
        self._movie = GifPreview()
        self._session = 0
        self._draft = None
        self._busy = False
        self._error = ""
        self._result.connect(self._prepared)

    busy = Property(bool, lambda self: self._busy, notify=changed)
    error = Property(str, lambda self: self._error, notify=changed)

    @Property("QVariantMap", notify=draftChanged)
    def draft(self):
        item = self._draft
        if not item:
            return {}
        return dict(
            source=self._movie.show(item.preview),
            width=item.width,
            height=item.height,
            gif=item.image is None,
            adjusting=bool(item.version),
            crop=item.crop or [],
        )

    def _allowed(self):
        plugin = self.parent()
        available = plugin.bannersAvailable if self.shape is BANNER else plugin.lookPictures
        return available and plugin._profile == plugin.api.my_id

    @Slot()
    def cancel(self):
        self._session += 1
        self._movie.clear()
        self._draft = None
        self._error = ""
        self._busy = False
        self.changed.emit()
        self.draftChanged.emit()
        self.finished.emit()

    def _work(self, operation):
        session = self._session

        def run():
            try:
                result, error = operation(), ""
            except (OSError, MemoryError):
                result, error = None, BAD_IMAGE
            except ValueError as exc:
                result, error = None, str(exc)
            self._result.emit(session, result, error)

        QThreadPool.globalInstance().start(run)

    @Slot(str)
    def choose(self, local_url):
        if not self._allowed() or self._busy or self._draft:
            return
        self._busy = True
        self.changed.emit()
        self.started.emit()
        self._work(lambda: prepare(local_url, self.shape))

    @Slot()
    def adjust(self):
        if not self._allowed() or self._busy or self._draft:
            return
        plugin = self.parent()
        row, source = plugin.editable_picture(self.shape is BANNER)
        version = str(row.get("v", ""))
        if (
            row.get("type") not in ("image/gif", "gif")
            or not re.fullmatch("[0-9a-f]{16}", version)
            or not source.startswith("data:image/gif;base64,")
        ):
            plugin.notice.emit("The GIF is unavailable. Reopen your profile to try again.")
            return
        # The profile cache already holds the authenticated original, independent of the crop.
        header = base64.b64decode(source.split(",", 1)[1][:16])
        w, h = struct.unpack_from("<HH", header, 6)
        self._draft = Draft(source, w, h, version=version, crop=crop_rect(row.get("crop")))
        self.started.emit()
        self.draftChanged.emit()

    @Slot(int, object, str)
    def _prepared(self, session, result, error):
        if session != self._session:
            return
        if not self._allowed():
            self.cancel()
        elif error:
            self._busy = False
            self._error = error
            self.changed.emit()
        elif isinstance(result, Draft):
            self._busy = False
            self._draft = result
            self.changed.emit()
            self.draftChanged.emit()
        else:
            self._send(*result)

    @Slot("QVariantList", bool)
    def save(self, rect, changed):
        item = self._draft
        if not self._allowed() or self._busy or not item:
            return
        if item.version and not changed:
            return self.cancel()
        self._error = ""
        self._busy = True
        self.changed.emit()
        if item.image is not None:
            self._work(lambda: still_banner(item.image, rect, self.shape))
            return
        try:
            crop = gif_crop(rect, item.width, item.height, self.shape)
        except ValueError as exc:
            self._busy = False
            self._error = str(exc)
            self.changed.emit()
            return
        if item.version:
            if (item.crop or None) == crop:
                return self.cancel()
            self._send({"v": item.version, "crop": crop})
        else:
            self._send(item.gif, "image/gif", crop)

    def _send(self, payload, mime=None, crop=None):
        plugin, session = self.parent(), self._session
        adjusting = bool(self._draft.version)

        def saved(data, error, status, _):
            if session != self._session:
                return
            stale = adjusting and (
                status in (404, 409)
                or isinstance(data, dict)
                and data.get("code") in ("conflict", "not_found")
            )
            if error and not stale:
                self._busy = False
                self._error = error
                self.changed.emit()
                return
            self.cancel()
            if self.shape is BANNER:
                plugin._banner_changed(data)
            else:
                plugin.look_changed()
            if error:
                plugin.notice.emit(error)

        if adjusting:
            plugin._request("PUT", self.shape.route + "/crop", saved, payload)
        else:
            suffix = "?crop=" + ",".join(map(str, crop)) if crop else ""
            plugin._request(
                "POST", self.shape.route + suffix, saved, payload, headers={"Content-Type": mime}
            )
