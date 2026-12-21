"""Remove private media metadata from the in-memory snapshot selected for upload.

Like Android's OutgoingMedia, identify containers by bytes. Keep compressed
pictures and movie samples intact. This cannot redact content in the pixels,
sound or timed data tracks. Documents and unrelated formats pass through.
"""

import mimetypes
import re
import struct
import zlib
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter

from .banner import clean_gif
from .paste import encode_png

PNG = b"\x89PNG\r\n\x1a\n"
EXIF = b"Exif\0\0"
# Bound work on malformed files containing huge numbers of tiny chunks.
MAX_PARTS = 200_000
IMAGE_BRANDS = set(
    b"heic heix hevc hevx heim heis hevm hevs mif1 mif2 msf1 avif avis avio avci avcs jpeg jpgs".split()
) | {b"crx "}
MOVIE_START = {b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot", b"styp"}
JPEG_MARKER = re.compile(rb"\xff+([^\x00\xff])")
SCAN_END = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")


def _require(ok):
    if not ok:
        raise ValueError("Malformed media container")


def _rotation(tiff):
    """Build fresh EXIF containing only the orientation, if a rotation is needed."""
    if len(tiff) < 8 or tiff[:4] not in (b"II*\0", b"MM\0*"):
        return b""
    order = "<" if tiff.startswith(b"II") else ">"
    start = struct.unpack_from(order + "I", tiff, 4)[0]
    if not 8 <= start <= len(tiff) - 2:
        return b""
    count = struct.unpack_from(order + "H", tiff, start)[0]
    first = start + 2
    for pos in range(first, min(first + 12 * count, len(tiff) - 11), 12):
        tag, kind, n, value = struct.unpack_from(order + "HHIH", tiff, pos)
        if (tag, kind, n) == (0x112, 3, 1) and 2 <= value <= 8:
            return struct.pack(">2sHIHHHIHHI", b"MM", 42, 8, 1, 0x112, 3, 1, value, 0, 0)
    return b""


def _jpeg_header(marker, p):
    """Check declared table, frame and scan lengths before keeping the segment."""
    if marker in (0xDB, 0xC4):
        off = 0
        while off < len(p):
            if marker == 0xDB:
                off += 1 + 64 * (1 + (p[off] >> 4))
            else:
                off += 17 + sum(p[off + 1 : off + 17])
        return off > 0 and off == len(p)
    if marker == 0xCC:
        return len(p) > 0 and len(p) % 2 == 0
    if marker in (0xDC, 0xDD, 0xDF):
        return len(p) == (1 if marker == 0xDF else 2)
    if marker == 0xDA:
        return bool(p) and 1 <= p[0] <= 4 and len(p) == 4 + 2 * p[0]
    if (0xC0 <= marker <= 0xCF and marker != 0xC8) or marker == 0xDE:
        return len(p) >= 6 and p[5] > 0 and len(p) == 6 + 3 * p[5]
    return False


def _jpeg(raw):
    pos = 2
    body = bytearray()
    orientation = b""
    channels = 0
    transform = None
    scanned = False
    for _ in range(MAX_PARTS):
        match = JPEG_MARKER.match(raw, pos)
        _require(match)
        marker = match[1][0]
        pos = match.end()
        if marker == 0xD9:
            _require(channels and scanned)
            # Some RGB and four-component JPEGs depend on the Adobe color
            # transform. Regenerate just this hint, never its source fields.
            adobe = b""
            if (channels, transform) in ((3, 0), (4, 0), (4, 2)):
                adobe = b"\xff\xee\x00\x0eAdobe\x00\x64\0\0\0\0" + bytes([transform])
            return b"".join((b"\xff\xd8", orientation, adobe, body, b"\xff\xd9"))
        size = int.from_bytes(raw[pos : pos + 2], "big")
        end = pos + size
        _require(size >= 2 and end <= len(raw))
        p = raw[pos + 2 : end]
        # Drop all application segments and comments, including JFIF density,
        # thumbnails, ICC profiles (which can carry text) and motion photos.
        if marker == 0xE1 and p.startswith(EXIF) and not orientation:
            rotation = _rotation(p[6:])
            if rotation:
                orientation = b"\xff\xe1" + struct.pack(">H", len(rotation) + 8) + EXIF + rotation
        elif marker == 0xEE and p.startswith(b"Adobe") and len(p) == 12:
            transform = p[-1]
        elif not (0xE0 <= marker <= 0xEF or marker == 0xFE):
            _require(_jpeg_header(marker, p))
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xCC):
                channels = p[5]
            if marker == 0xDA:
                # Stuffed bytes and restart markers belong to the scan.
                stop = SCAN_END.search(raw, end)
                _require(channels and stop and stop.start() > end)
                end = stop.start()
                scanned = True
            body += memoryview(raw)[pos - 2 : end]
        pos = end
    raise ValueError("Too many JPEG segments")


def _png(raw):
    # Keep only pixel data, transparency, animation and a validated sRGB
    # rendering intent. A profile, even a compressed one, can identify a device.
    keep = {b"IDAT", b"IEND", b"tRNS", b"acTL", b"fcTL", b"fdAT"}
    kind = None
    colors = 0
    srgb = False
    out = bytearray(PNG)
    pos = 8
    rotation = b""
    pixels = False
    for _ in range(MAX_PARTS):
        _require(pos + 12 <= len(raw))
        size, tag = struct.unpack_from(">I4s", raw, pos)
        end = pos + 12 + size
        _require(tag.isalpha() and end <= len(raw))
        if pos == 8:
            _require(tag == b"IHDR" and size == 13 and all(struct.unpack_from(">II", raw, pos + 8)))
            kind = raw[pos + 17]
        if tag == b"PLTE":
            # A suggested palette for a true-color image is optional.
            if kind != 3:
                pos = end
                continue
            _require(not colors and 0 < size <= 768 and size % 3 == 0)
            colors = size // 3
        elif tag == b"tRNS":
            _require((kind == 3 and 0 < size <= colors) or (kind, size) in ((0, 2), (2, 6)))
        elif tag == b"acTL":
            _require(size == 8)
        elif tag == b"fcTL":
            _require(size == 26)
        elif tag == b"fdAT":
            _require(size >= 4)
        intent = tag == b"sRGB" and not srgb and size == 1 and raw[pos + 8] <= 3
        if pos == 8 or tag in keep or tag == b"PLTE" or intent:
            srgb |= intent
            checksum = zlib.crc32(memoryview(raw)[pos + 4 : end - 4])
            _require(checksum == int.from_bytes(raw[end - 4 : end], "big"))
            out += memoryview(raw)[pos:end]
        elif tag == b"eXIf" and not rotation and size <= 256 * 1024:
            rotation = _rotation(raw[pos + 8 : end - 4])
        else:
            _require(tag[:1].islower())  # Never discard an unknown critical chunk.
        if tag == b"IDAT" and size:
            pixels = True
        if tag == b"IEND":
            _require(pixels and not size and (kind != 3 or colors))
            if rotation:
                data = b"eXIf" + rotation
                out[33:33] = struct.pack(">I", len(rotation)) + data + struct.pack(">I", zlib.crc32(data))
            return bytes(out)
        pos = end
    raise ValueError("Too many PNG chunks")


def _webp_chunks(raw, pos, end):
    for _ in range(MAX_PARTS):
        if pos == end:
            return
        _require(pos + 8 <= end)
        tag, size = struct.unpack_from("<4sI", raw, pos)
        next_pos = pos + 8 + size + size % 2
        _require(next_pos <= end)
        if tag == b"VP8 ":
            _require(size >= 10 and raw[pos + 11 : pos + 14] == b"\x9d\x01\x2a")
        elif tag == b"VP8L":
            _require(size >= 5 and raw[pos + 8] == 0x2F)
        yield pos, tag, size, next_pos
        pos = next_pos
    raise ValueError("Too many WebP chunks")


def _webp(raw):
    end = 8 + int.from_bytes(raw[4:8], "little")
    _require(end <= len(raw))
    out = bytearray(raw[:12])
    rotation = b""
    extended = pixels = False
    for pos, tag, size, next_pos in _webp_chunks(raw, 12, end):
        if pos == 12:
            _require(tag in (b"VP8X", b"VP8 ", b"VP8L"))
        if tag == b"VP8X":
            _require(pos == 12 and size == 10)
            extended = True
        if tag == b"ANIM":
            _require(size == 6)
        if tag in (b"VP8X", b"VP8 ", b"VP8L", b"ANIM", b"ANMF", b"ALPH"):
            start = len(out)
            out += memoryview(raw)[pos:next_pos]
            if size % 2:
                out[-1] = 0
        if tag == b"ANMF":
            # The frame is another container. Only alpha and picture data belong inside it.
            _require(size >= 16)
            out[start + 23] &= 3  # Clear reserved bits without changing blending or disposal.
            frame = False
            for _, inner, length, stop in _webp_chunks(raw, pos + 24, pos + 8 + size):
                _require(not frame and inner in (b"ALPH", b"VP8 ", b"VP8L"))
                if length % 2:
                    out[start + stop - pos - 1] = 0
                frame = inner != b"ALPH"
            _require(frame)
        if tag in (b"VP8 ", b"VP8L", b"ANMF"):
            pixels = True
        elif tag == b"EXIF" and not rotation and size <= 256 * 1024:
            rotation = _rotation(raw[pos + 8 : pos + 8 + size].removeprefix(EXIF))
        if pixels and not extended:
            break
    _require(pixels)
    if extended:
        out[20] &= 0x12  # Keep only alpha and animation. Drop ICC, XMP and original EXIF.
        out[21:24] = bytes(3)
        if rotation:
            out[20] |= 8
            out += b"EXIF" + struct.pack("<I", len(rotation)) + rotation
    struct.pack_into("<I", out, 4, len(out) - 8)
    return bytes(out)


def _movie(raw):
    """Blank personal boxes in place so sample offsets and rotation matrices stay valid."""
    top = set(b"ftyp styp moov mdat moof mfra sidx ssix pdin".split())
    blank = set(b"udta meta uuid XMP_ loci pnot PICT prft free wide skip".split())
    containers = set(b"moov trak mdia moof traf minf stbl edts".split())
    out = bytearray(raw)
    movie = False
    count = 0

    def walk(pos, end, depth):
        nonlocal count, movie
        _require(depth <= 8)
        while pos < end:
            count += 1
            _require(count <= MAX_PARTS)
            if end - pos < 8:
                if not depth and movie:
                    del out[pos:]
                    return
                _require(raw[pos:end] == bytes(4))
                return
            size, tag = struct.unpack_from(">I4s", raw, pos)
            header = 8
            if size == 1:
                _require(pos + 16 <= end)
                size = struct.unpack_from(">Q", raw, pos + 8)[0]
                header = 16
            elif not size:
                size = end - pos
            _require(header <= size <= end - pos and tag != b"cmov")
            start = pos + header
            stop = pos + size
            if not depth and tag == b"moov":
                movie = True
            if tag in blank or tag.startswith(b"\xa9") or (not depth and tag not in top):
                out[pos + 4 : pos + 8] = b"free"
                out[start:stop] = bytes(stop - start)
            elif tag in containers:
                walk(start, stop, depth + 1)
            elif tag in (b"mvhd", b"mdhd", b"tkhd"):
                _require(start < stop and raw[start] in (0, 1))
                n = 16 if raw[start] else 8
                _require(start + 4 + n <= stop)
                out[start + 4 : start + 4 + n] = bytes(n)
            pos = stop

    walk(0, len(raw), 0)
    _require(movie)
    return bytes(out)


def _redraw(raw):
    """Use Qt's raster decoders for other recognized photos. Copy upright pixels only."""
    src = QBuffer()
    src.setData(raw)
    src.open(QIODevice.ReadOnly)
    reader = QImageReader(src)
    reader.setAutoTransform(True)
    w, h = reader.size().toTuple()
    _require(min(w, h) > 0)
    scale = min(1, (24_000_000 / (w * h)) ** 0.5, 16384 / max(w, h))
    if scale < 1:
        reader.setScaledSize(QSize(max(1, int(w * scale)), max(1, int(h * scale))))
    image = reader.read()
    _require(not image.isNull() and image.width() * image.height() <= 24_000_000)
    pixels = QImage(image.size(), QImage.Format_ARGB32 if image.hasAlphaChannel() else QImage.Format_RGB32)
    _require(not pixels.isNull())
    pixels.fill(Qt.transparent)
    with QPainter(pixels) as painter:
        painter.drawImage(pixels.rect(), image)
    return _png(encode_png(pixels))


def _other_image(raw):
    if raw.startswith(
        (
            b"II*\0",
            b"MM\0*",
            b"II+\0",
            b"MM\0+",
            b"IIRO",
            b"IIU\0",
            b"FUJIFILMCCD-RAW",
            b"\0MRM",
            b"FOVb",
            b"II\xbc",
            b"\x8aMNG\r\n\x1a\n",
            b"\x8bJNG\r\n\x1a\n",
            b"8BPS",
            b"\xff\x0a",
        )
    ):
        return True
    if raw.startswith(b"BM") and int.from_bytes(raw[14:18], "little") in (12, 40, 52, 56, 64, 108, 124):
        return True
    if (
        raw.startswith((b"\0\0\1\0", b"\0\0\2\0"))
        and 1 <= int.from_bytes(raw[4:6], "little") <= 256
        and raw[9:10] == b"\0"
    ):
        return True
    return (raw[:2] == b"II" and raw[6:14] == b"HEAPCCDR") or (
        raw[:4] == b"\0\0\0\x0c" and raw[4:8] in (b"JXL ", b"jP  ")
    )


def sanitize(name, raw):
    """Return sanitized (upload name, MIME type, bytes) or fail before a request is built."""
    guessed, encoding = mimetypes.guess_type(name)
    mime = guessed if guessed and not encoding else "application/octet-stream"
    try:
        if raw.startswith(b"\xff\xd8"):
            return name, "image/jpeg", _jpeg(raw)
        if raw.startswith(PNG):
            return name, "image/png", _png(raw)
        if raw[:6] in (b"GIF87a", b"GIF89a"):
            return name, "image/gif", clean_gif(raw, banner=False)
        if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            return name, "image/webp", _webp(raw)
        ftyp = raw[4:8] == b"ftyp"
        if _other_image(raw) or (ftyp and raw[8:12] in IMAGE_BRANDS):
            return Path(name).stem + ".png", "image/png", _redraw(raw)
        size = int.from_bytes(raw[:4], "big")
        if ftyp or (raw[4:8] in MOVIE_START and (size in (0, 1) or 8 <= size <= len(raw))):
            if not mime.startswith(("video/", "audio/")):
                brand = raw[8:12] if ftyp else b"qt  "
                mime = {b"qt  ": "video/quicktime", b"M4A ": "audio/mp4", b"M4B ": "audio/mp4"}.get(
                    brand, "video/mp4"
                )
            return name, mime, _movie(raw)
        if mime in (
            "image/jpeg",
            "image/png",
            "image/gif",
            "image/webp",
            "image/avif",
            "image/heic",
            "image/tiff",
            "video/quicktime",
            "video/mp4",
            "audio/mp4",
            "video/3gpp",
            "video/x-m4v",
        ):
            raise ValueError("Unrecognized media container")
        return name, mime, raw
    except ValueError as exc:
        raise ValueError(
            f"{name} wasn't uploaded because its private metadata couldn't be removed."
        ) from exc
