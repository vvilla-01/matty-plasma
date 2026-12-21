"""Optional, in-memory compression of already sanitized chat attachments."""

import struct
import zlib

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QImageWriter

from .outgoing import PNG, sanitize
from .paste import MAX_BYTES, WORKER_THRESHOLD

_SIGNATURES = {"image/jpeg": b"\xff\xd8", "image/png": PNG}
_LONG_EDGE = 2560


def compression_candidate(mime, data):
    """Skip recompression for small attachments and other formats."""
    return (
        WORKER_THRESHOLD <= len(data) <= MAX_BYTES
        and mime in _SIGNATURES
        and data.startswith(_SIGNATURES[mime])
    )


def _jpeg(data):
    source = QBuffer()
    source.setData(data)
    if not source.open(QIODevice.ReadOnly):
        return
    reader = QImageReader(source, b"jpeg")
    reader.setAutoTransform(True)
    size = reader.size()
    if (
        size.isEmpty()
        or max(size.width(), size.height()) > 32768
        or size.width() * size.height() > 64_000_000
        or reader.imageFormat() == QImage.Format_CMYK8888
    ):
        return
    # Ask the JPEG decoder to scale before applying the EXIF transformation.
    # The result is upright even for clients that ignore orientation tags.
    if max(size.width(), size.height()) > _LONG_EDGE:
        reader.setScaledSize(size.scaled(QSize(_LONG_EDGE, _LONG_EDGE), Qt.KeepAspectRatio))
    image = reader.read()
    if image.isNull() or max(image.width(), image.height()) > _LONG_EDGE:
        return
    output = QBuffer()
    if not output.open(QIODevice.WriteOnly):
        return
    writer = QImageWriter(output, b"jpeg")
    writer.setOptimizedWrite(True)
    writer.setQuality(90)
    if writer.write(image) and output.size() * 8 <= len(data) * 7:
        # Reapply the same metadata rules to the new encoder output.
        return sanitize("photo.jpg", bytes(output.data()))[2]


def _png(data):
    # Repack filtered scanlines verbatim so fine text stays sharp. Keeping all
    # other chunks intact preserves transparency, orientation and color profiles.
    width, height, depth, kind, codec, method, interlace = struct.unpack_from(">IIBBBBB", data, 16)
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(kind)
    if (
        not channels
        or not width
        or not height
        or codec
        or method
        or interlace
        or depth not in (1, 2, 4, 8, 16)
    ):
        return
    # One filter byte per scanline. Bound both the total and the amount
    # inflated per call, even when a tiny stream claims enormous dimensions.
    remaining = height * (1 + (width * channels * depth + 7) // 8)
    if remaining > MAX_BYTES:
        return
    decoder = zlib.decompressobj()
    encoder = zlib.compressobj(7)
    packed = bytearray()
    source = memoryview(data)
    start = None
    pos = 33
    for _ in range(8192):
        length, tag = struct.unpack_from(">I4s", data, pos)
        end = pos + 12 + length
        if end > len(data) or tag in (b"acTL", b"fcTL", b"fdAT"):
            return
        if tag == b"IEND":
            break
        if tag == b"IDAT":
            if start is None:
                start = pos
            for offset in range(pos + 8, end - 4, 65536):
                block = source[offset : min(offset + 65536, end - 4)]
                while block:
                    raw = decoder.decompress(block, min(remaining + 1, 262144))
                    remaining -= len(raw)
                    if remaining < 0 or decoder.unused_data:
                        return
                    packed.extend(encoder.compress(raw))
                    if len(packed) >= len(data):
                        return
                    block = decoder.unconsumed_tail
        elif start is not None:
            return  # Only replace an uninterrupted IDAT sequence.
        pos = end
    else:
        return
    if start is None or remaining or not decoder.eof:
        return
    packed.extend(encoder.flush())
    if len(packed) + 12 >= pos - start:
        return
    head = struct.pack(">I4s", len(packed), b"IDAT")
    crc = struct.pack(">I", zlib.crc32(packed, zlib.crc32(b"IDAT")))
    return b"".join((source[:start], head, packed, crc, source[pos:]))


def compress_image(name, mime, data):
    """Return a smaller still image or the supplied sanitized snapshot unchanged."""
    if compression_candidate(mime, data):
        try:
            compressed = _jpeg(data) if mime == "image/jpeg" else _png(data)
            if compressed and len(compressed) < len(data):
                return name, mime, compressed
        except (MemoryError, OSError, ValueError, struct.error, zlib.error):
            pass
    return name, mime, data
