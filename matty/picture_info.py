"""Recognize a picture and its size without decoding it. Pure Python, bounds checked by slicing."""

import re
import struct
from itertools import chain, count

SOF = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
AVIF = (b"avif", b"avis")
FILL = re.compile(b"\xff+")  # Real files have a few of these between segments.


def _jpeg(data):
    pos = 2
    for _ in range(4096):
        fill = FILL.match(data, pos)
        if not fill:
            break
        pos = fill.end() - 1
        marker = data[pos + 1]
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            pos += 2
            continue
        size = int.from_bytes(data[pos + 2 : pos + 4])
        if marker in SOF:
            height, width = struct.unpack_from(">HH", data, pos + 5)
            return width, height
        if size < 2 or marker in (0xD9, 0xDA):
            break
        pos += 2 + size
    raise ValueError


def _webp(data):
    tag = data[12:16]
    if tag == b"VP8X":
        return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
    if tag == b"VP8L" and data[20] == 0x2F:
        bits = int.from_bytes(data[21:25], "little")
        return 1 + (bits & 0x3FFF), 1 + (bits >> 14 & 0x3FFF)
    if tag == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
        width, height = struct.unpack_from("<HH", data, 26)
        return width & 0x3FFF, height & 0x3FFF
    raise ValueError


def _boxes(data, pos, end, seen):
    while pos + 8 <= end:
        if next(seen) >= 4096:
            raise ValueError
        size, tag = struct.unpack_from(">I4s", data, pos)
        start = pos + 8
        if size == 1:
            size = int.from_bytes(data[start : start + 8])
            start += 8
        elif size == 0:
            size = end - pos
        if size < start - pos or pos + size > end:
            return
        yield tag, start, pos + size
        pos += size


def _avif(data):
    # The largest item, whether the picture is whole or assembled from tiles.
    best = (0, 0)
    seen = count()
    for tag, start, end in _boxes(data, 0, len(data), seen):
        if tag != b"meta":
            continue
        for tag, start, end in _boxes(data, start + 4, end, seen):
            if tag != b"iprp":
                continue
            for tag, start, end in _boxes(data, start, end, seen):
                if tag != b"ipco":
                    continue
                for tag, start, end in _boxes(data, start, end, seen):
                    if tag == b"ispe" and end - start >= 12:
                        size = struct.unpack_from(">II", data, start + 4)
                        best = max(best, size, key=lambda wh: wh[0] * wh[1])
    return best


def probe(data):
    """Return (format, width, height), or None for anything Matty does not show."""
    try:
        if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
            kind, size = "png", struct.unpack_from(">II", data, 16)
        elif data[:6] in (b"GIF87a", b"GIF89a"):
            kind, size = "gif", struct.unpack_from("<HH", data, 6)
        elif data.startswith(b"\xff\xd8\xff"):
            kind, size = "jpeg", _jpeg(data)
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            kind, size = "webp", _webp(data)
        elif data[4:8] == b"ftyp" and any(
            data[i : i + 4] in AVIF for i in chain((8,), range(16, min(int.from_bytes(data[:4]), 256), 4))
        ):
            kind, size = "avif", _avif(data)
        elif data.startswith(b"BM") and int.from_bytes(data[14:18], "little") >= 40:
            width, height = struct.unpack_from("<ii", data, 18)
            kind, size = "bmp", (width, abs(height))
        else:
            return None
    except (ValueError, IndexError, struct.error):
        return None
    return (kind, *size) if 0 < size[0] <= 65535 and 0 < size[1] <= 65535 else None
