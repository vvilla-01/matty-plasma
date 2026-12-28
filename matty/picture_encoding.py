"""Encode pictures that Matty sends, from pixels that the picture helper has already decoded."""

from functools import cache

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImageWriter

WEBP_QUALITY = 90
JPEG_QUALITY = 90
# Looks like the WebP, so that their sizes can be compared. From 80 on KDE's encoder keeps the full
# colour resolution, which WebP always halves.
AVIF_QUALITY = 79
LOSSLESS = 100  # Qt writes lossless WebP at this quality and nowhere below it.
WEBP_SIDE = 16383  # The format has no room for more.


@cache
def avif_ready():
    """KDE's optional image formats bring AVIF. The same plugin reads it in the picture helper."""
    return any(kind == b"avif" for kind in QImageWriter.supportedImageFormats())


def encode(image, kind, quality):
    """One encoded picture, or nothing if this computer can't write it."""
    if kind == "webp" and max(image.width(), image.height()) > WEBP_SIDE:
        return b""
    output = QBuffer()
    if not output.open(QIODevice.WriteOnly):
        return b""
    writer = QImageWriter(output, kind.encode())
    writer.setOptimizedWrite(True)
    writer.setQuality(quality)
    return bytes(output.data()) if writer.write(image) else b""


def opaque(image):
    """Whether every pixel is solid. The helper's pictures have 32 bits per pixel, alpha last."""
    if not image.hasAlphaChannel():
        return True
    alpha = memoryview(image.constBits())[3::4].tobytes()
    return alpha.count(255) == len(alpha)
