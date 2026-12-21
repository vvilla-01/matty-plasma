"""In-memory attachment optimization after mandatory metadata removal."""

import random
import struct
import unittest
import zlib
from unittest.mock import patch

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

from matty.image_compression import compress_image, compression_candidate
from matty.outgoing import EXIF, PNG, sanitize

PRIVATE = b"private-camera-location"
ROTATE = struct.pack("<2sHIHHHIHHI", b"II", 42, 8, 1, 0x112, 3, 1, 6, 0, 0)


def jpeg(w, h, quality=100, noise=False):
    row = bytes(i % 256 for i in range(w * 3))
    pixels = random.Random(26).randbytes(w * h * 3) if noise else row * h
    image = QImage(pixels, w, h, w * 3, QImage.Format_RGB888)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    if not image.save(buf, "JPEG", quality):
        raise AssertionError("JPEG encoder unavailable")
    return bytes(buf.data())


def chunk(tag, data=b""):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def png(width=600, height=240, animated=False, payload=None, blocksize=32768):
    header = chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    # Fine opaque strokes, semitransparent edges, and invisible pixels.
    row = b"\x00" + bytes.fromhex("fffeff00 0f1226ff b49f837f") * 200
    raw = zlib.compress(row * 240, 0) if payload is None else payload
    extra = (
        chunk(b"eXIf", ROTATE + PRIVATE)
        + chunk(b"tEXt", PRIVATE)
        + chunk(b"iCCP", b"private\0\0" + zlib.compress(PRIVATE))
        + chunk(b"pHYs", bytes(9))
        + chunk(b"sRGB", b"\0")
    )
    frame = struct.pack(">IIIIHHBB", width, height, 0, 0, 1, 10, 0, 0)
    if animated:
        extra += chunk(b"acTL", struct.pack(">II", 2, 0)) + chunk(b"fcTL", bytes(4) + frame)
    chunks = b"".join(chunk(b"IDAT", raw[i : i + blocksize]) for i in range(0, len(raw), blocksize))
    if animated:
        chunks += chunk(b"fcTL", struct.pack(">I", 1) + frame) + chunk(b"fdAT", struct.pack(">I", 2) + raw)
    return PNG + header + extra + chunks + chunk(b"IEND")


class ImageCompression(unittest.TestCase):
    def test_large_photo_is_smaller_upright_and_still_private(self):
        source = jpeg(3200, 1200)
        exif = EXIF + ROTATE + PRIVATE
        dirty = source[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + source[2:]
        clean = sanitize("camera.JPG", dirty)
        name, mime, data = compress_image(*clean)
        self.assertEqual((name, mime), ("camera.JPG", "image/jpeg"))
        self.assertLessEqual(len(data) * 8, len(clean[2]) * 7)
        self.assertNotIn(PRIVATE, data)
        self.assertNotIn(EXIF, data)
        self.assertNotIn(b"JFIF", data)
        self.assertEqual(sanitize(name, data)[2], data)
        image = QImage.fromData(data)
        self.assertEqual(image.size().toTuple(), (960, 2560))
        # A clockwise rotation takes the horizontal gradient into the vertical axis.
        self.assertLess(image.pixelColor(480, 5).red(), image.pixelColor(480, 50).red())

    def test_no_upscale_and_no_second_lossy_pass_for_small_savings(self):
        clean = sanitize("camera.jpg", jpeg(1536, 768))
        data = compress_image(*clean)[2]
        self.assertLess(len(data), len(clean[2]))
        self.assertEqual(QImage.fromData(data).size().toTuple(), (1536, 768))
        efficient = sanitize("compressed.jpg", jpeg(1024, 768, quality=45, noise=True))
        self.assertTrue(compression_candidate(*efficient[1:]))
        self.assertIs(compress_image(*efficient)[2], efficient[2])

    def test_png_is_pixel_exact_and_retains_alpha_color_and_rotation(self):
        clean = sanitize("screenshot.png", png())
        name, mime, data = compress_image(*clean)
        self.assertEqual((name, mime), clean[:2])
        self.assertLess(len(data), len(clean[2]) // 2)
        self.assertNotIn(PRIVATE, data)
        self.assertNotIn(b"iCCP", data)
        self.assertNotIn(b"pHYs", data)
        self.assertIn(chunk(b"sRGB", b"\0"), data)
        self.assertIn(b"eXIf", data)
        self.assertEqual(sanitize(name, data)[2], data)
        image = QImage.fromData(data)
        self.assertTrue(image.hasAlphaChannel())
        self.assertEqual(image, QImage.fromData(clean[2]))
        self.assertEqual(image.pixelColor(2, 2).alpha(), 127)

    def test_incompressible_png_is_unchanged(self):
        rng = random.Random(26)
        raw = b"".join(b"\x00" + rng.randbytes(600 * 4) for _ in range(240))
        clean = sanitize("noise.png", png(payload=zlib.compress(raw, 7), blocksize=1_000_000))
        self.assertTrue(compression_candidate(*clean[1:]))
        self.assertIs(compress_image(*clean)[2], clean[2])

    def test_animated_and_unsupported_formats_pass_through(self):
        clean = sanitize("motion.png", png(animated=True))
        self.assertNotIn(b"iCCP", clean[2])
        self.assertNotIn(b"pHYs", clean[2])
        self.assertIn(b"eXIf", clean[2])
        self.assertEqual(clean[2].count(b"fcTL"), 2)
        self.assertTrue(compression_candidate(*clean[1:]))
        self.assertIs(compress_image(*clean)[2], clean[2])
        for mime, data in (
            ("image/png", PNG + bytes(8000)),
            ("image/jpeg", b"\xff\xd8" + bytes(1000)),
            ("image/gif", b"GIF89a" + bytes(150000)),
            ("image/webp", b"RIFF" + bytes(4) + b"WEBPVP8X" + bytes(150000)),
            ("video/mp4", bytes(4) + b"ftyp" + bytes(150000)),
            ("image/jpeg", clean[2]),
        ):
            with self.subTest(mime=mime):
                self.assertFalse(compression_candidate(mime, data))
                self.assertIs(compress_image("sample", mime, data)[2], data)

    def test_bad_or_oversized_stream_never_falls_back_to_private_input(self):
        for source in (png(width=1, height=1), png(payload=bytes(180000)), png(width=601)):
            clean = sanitize("shot.png", source)
            self.assertNotIn(PRIVATE, clean[2])
            self.assertIs(compress_image(*clean)[2], clean[2])
        large = sanitize("shot.png", png(width=40000, height=40000))
        with patch("matty.image_compression.zlib.decompressobj") as inflate:
            self.assertIs(compress_image(*large)[2], large[2])
            inflate.assert_not_called()
