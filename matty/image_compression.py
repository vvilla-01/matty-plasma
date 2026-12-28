"""Optional, in-memory compression of already sanitized chat attachments."""

import struct
import zlib
from pathlib import Path

from . import decoder
from .outgoing import PNG, encode_photo, sanitize
from .paste import MAX_BYTES, WORKER_THRESHOLD
from .picture_encoding import LOSSLESS, WEBP_SIDE, encode, opaque
from .picture_info import probe

_SIGNATURES = {"image/jpeg": b"\xff\xd8", "image/png": PNG}
_LONG_EDGE = 2560
# Two 4K screens side by side. Lossless WebP takes a few seconds for that many.
_LOSSLESS_PIXELS = 17_000_000


def compression_candidate(mime, data):
    """Skip recompression for small attachments and other formats."""
    return (
        WORKER_THRESHOLD <= len(data) <= MAX_BYTES
        and mime in _SIGNATURES
        and data.startswith(_SIGNATURES[mime])
    )


def _smaller(size):
    """The largest result that is clearly smaller than this many bytes."""
    return size * 7 // 8


def _photo(data, webp, compared):
    found = probe(data)
    if not found or found[0] != "jpeg" or max(found[1:]) > 32768:
        return
    # The JPEG decoder scales before applying the EXIF transformation.
    # The result is upright even for clients that ignore orientation tags.
    details = {}
    image = decoder.uploads.picture(data, (_LONG_EDGE, _LONG_EDGE), 64_000_000, details)
    if image.isNull() or details["cmyk"] or max(image.width(), image.height()) > _LONG_EDGE:
        return
    return encode_photo(image, _smaller(len(data)), compared, webp)


def _lossless(data, size):
    """An opaque PNG as lossless WebP. Nothing where a pixel, a turn or a movement would be lost."""
    width, height, depth = struct.unpack_from(">IIB", data, 16)
    start = data.find(b"IDAT")
    if (
        depth > 8
        or max(width, height) > WEBP_SIDE
        or width * height > _LOSSLESS_PIXELS
        or any(data.find(tag, 0, start) >= 0 for tag in (b"acTL", b"eXIf"))
    ):
        return
    image = decoder.uploads.picture(data, None, _LOSSLESS_PIXELS)
    # The helper rounds the colours under partial transparency. Mattermost would
    # also draw its preview without any. Such a picture stays a PNG.
    if (image.width(), image.height()) != (width, height) or not opaque(image):
        return
    packed = encode(image, "webp", LOSSLESS)
    if packed and len(packed) <= _smaller(size):
        return sanitize("picture.webp", packed)[1:]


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


def compress_image(name, mime, data, *, webp=True, photos=True, compared=None):
    """Return a smaller still image or the supplied sanitized snapshot unchanged.

    Without webp a JPEG stays a JPEG and a PNG stays a PNG, as for the avatar.
    Without photos only the PNG may become a WebP.
    compared belongs to the AVIF test, see encode_photo.
    """
    if compression_candidate(mime, data):
        try:
            if mime == "image/jpeg":
                made = _photo(data, webp and photos, compared)
            else:
                packed = _png(data)
                made = webp and _lossless(data, len(packed or data)) or (packed and (mime, packed))
            if made and len(made[1]) < len(data):
                kind, compressed = made
                if kind != mime:
                    name = f"{Path(name).stem}.{kind.removeprefix('image/')}"
                return name, kind, compressed
        except (MemoryError, OSError, ValueError, struct.error, zlib.error):
            pass
    return name, mime, data
