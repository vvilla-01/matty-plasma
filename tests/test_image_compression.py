"""In-memory attachment optimization after mandatory metadata removal."""

import random
import struct
import unittest
import zlib
from unittest.mock import patch

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

from matty import outgoing
from matty.image_compression import compress_image, compression_candidate
from matty.outgoing import EXIF, PNG, clean_avif, encode_photo, sanitize
from matty.picture_encoding import AVIF_QUALITY, WEBP_SIDE, avif_ready, encode, opaque
from matty.picture_info import probe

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


def screenshot(width=700, height=400, form=QImage.Format_RGB32):
    """Grey noise on a gradient, which PNG packs badly and lossless WebP well."""
    rng = random.Random(4)
    image = QImage(width, height, form)
    for y in range(height):
        for x in range(width):
            level = (x + y) // 8 + rng.randrange(32)
            image.setPixel(x, y, 0xFF000000 | level << 16 | level + 20 << 8 | level + 40)
    return image


def written(image, kind="PNG", quality=-1):
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    if not image.save(buf, kind, quality):
        raise AssertionError(kind + " encoder unavailable")
    return bytes(buf.data())


class ImageCompression(unittest.TestCase):
    def test_large_photo_is_smaller_upright_and_still_private(self):
        source = jpeg(3200, 1200)
        exif = EXIF + ROTATE + PRIVATE
        dirty = source[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + source[2:]
        clean = sanitize("camera.JPG", dirty)
        for allowed, expected in (
            ({}, ("camera.webp", "image/webp")),
            ({"photos": False}, ("camera.JPG", "image/jpeg")),
            ({"webp": False}, ("camera.JPG", "image/jpeg")),
        ):
            with self.subTest(allowed=allowed):
                name, mime, data = compress_image(*clean, **allowed)
                self.assertEqual((name, mime), expected)
                self.assertEqual("image/" + probe(data)[0], mime)
                self.assertLessEqual(len(data) * 8, len(clean[2]) * 7)
                for private in (PRIVATE, EXIF, b"EXIF", b"ICCP", b"JFIF"):
                    self.assertNotIn(private, data)
                self.assertEqual(sanitize(name, data)[2], data)
                image = QImage.fromData(data)
                self.assertEqual(image.size().toTuple(), (960, 2560))
                # A clockwise rotation takes the horizontal gradient into the vertical axis.
                self.assertLess(image.pixelColor(480, 5).red(), image.pixelColor(480, 50).red())

    def test_opaque_screenshot_becomes_lossless_webp(self):
        image = screenshot()
        clean = sanitize("Screen shot.png", written(image))
        name, mime, data = compress_image(*clean)
        self.assertEqual((name, mime), ("Screen shot.webp", "image/webp"))
        self.assertIn(b"VP8L", data[:40])
        self.assertLessEqual(len(data) * 8, len(clean[2]) * 7)
        self.assertEqual(QImage.fromData(data).convertToFormat(QImage.Format_RGB32), image)
        self.assertEqual(sanitize(name, data)[2], data)
        # An alpha channel without a single transparent pixel is no loss either.
        solid = sanitize("shot.png", written(image.convertToFormat(QImage.Format_ARGB32)))
        self.assertEqual(compress_image(*solid)[1], "image/webp")
        # The avatar keeps the format that it has.
        self.assertEqual(compress_image(*clean, webp=False)[:2], clean[:2])
        # Mattermost's previews of a lossless WebP are right, so it needs nothing from the server.
        self.assertEqual(compress_image(*clean, photos=False), (name, mime, data))

    def test_png_stays_where_webp_would_lose_something(self):
        image = screenshot(form=QImage.Format_ARGB32)
        image.setPixel(3, 3, 0x80123456)
        self.assertFalse(opaque(image))
        turned = written(screenshot())
        turned = turned[:33] + chunk(b"eXIf", ROTATE) + turned[33:]
        for name, data in (
            ("transparent", written(image)),
            ("deep", written(screenshot().convertToFormat(QImage.Format_RGBX64))),
            ("turned", turned),
        ):
            with self.subTest(name=name):
                clean = sanitize(name + ".png", data)
                self.assertTrue(compression_candidate(*clean[1:]))
                result = compress_image(*clean)
                self.assertEqual(result[:2], clean[:2])
                self.assertEqual(QImage.fromData(result[2]), QImage.fromData(clean[2]))
        # WebP has no room for a longer side.
        wide = QImage(WEBP_SIDE + 1, 2, QImage.Format_RGB32)
        wide.fill(0xFF336699)
        self.assertEqual(encode(wide, "webp", 90), b"")
        self.assertIsNone(encode_photo(wide))
        self.assertTrue(encode(wide.copy(0, 0, WEBP_SIDE, 2), "webp", 90))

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


@unittest.skipUnless(avif_ready(), "KDE's optional image formats are not installed")
class AvifTest(unittest.TestCase):
    def setUp(self):
        self.sizes = []
        self.clean = sanitize("camera.jpg", jpeg(1600, 900))

    def compared(self, *sizes):
        self.sizes.append(sizes)

    def test_photo_is_made_both_ways_and_goes_as_avif(self):
        name, mime, data = compress_image(*self.clean, compared=self.compared)
        self.assertEqual((name, mime), ("camera.avif", "image/avif"))
        self.assertEqual(probe(data), ("avif", 1600, 900))
        [(webp, avif, seconds)] = self.sizes
        self.assertEqual(avif, len(data))
        self.assertEqual(webp, len(compress_image(*self.clean)[2]))
        self.assertIsInstance(seconds, float)
        image = QImage.fromData(data)
        self.assertEqual(image.size().toTuple(), (1600, 900))
        # Only the picture. The encoder also writes the time, the time zone and the screen's resolution.
        raw = encode(QImage.fromData(self.clean[2]), "avif", AVIF_QUALITY)
        self.assertIn(b"Exif", raw)
        for private in (b"Exif", b"II*\0", b"MM\0*", b"mime", b"prof"):
            self.assertNotIn(private, data)
        self.assertEqual(clean_avif(data), data)
        self.assertEqual(clean_avif(raw).count(b"infe"), 1)
        self.assertEqual(QImage.fromData(clean_avif(raw)), QImage.fromData(raw))

    def test_the_smaller_one_goes(self):
        plain = compress_image(*self.clean)
        size = len(plain[2])
        for avif in (size, size + 1, len(self.clean[2])):
            with patch.object(outgoing, "clean_avif", return_value=bytes(avif)):
                self.assertEqual(compress_image(*self.clean, compared=self.compared), plain)
            self.assertEqual(self.sizes.pop()[:2], (size, avif))
        with patch.object(outgoing, "clean_avif", return_value=bytes(size - 1)):
            self.assertEqual(compress_image(*self.clean, compared=self.compared)[1], "image/avif")

    def test_transparency_survives_the_cleaning(self):
        image = QImage(80, 60, QImage.Format_ARGB32)
        image.fill(0x40FF0000)
        raw = encode(image, "avif", AVIF_QUALITY)
        clean = clean_avif(raw)
        self.assertNotIn(b"Exif", clean)
        self.assertEqual(QImage.fromData(clean).pixelColor(9, 9).alpha(), 64)

    def test_webp_goes_quietly_if_avif_fails(self):
        plain = compress_image(*self.clean)
        for result in (b"", b"\0\0\0\x20ftypavif" + bytes(100)):

            def broken(image, kind, quality, result=result):
                return result if kind == "avif" else encode(image, kind, quality)

            with patch.object(outgoing, "encode", side_effect=broken):
                self.assertEqual(compress_image(*self.clean, compared=self.compared), plain)
        self.assertEqual(self.sizes, [])

    def test_only_a_file_like_this_encoders_own_is_accepted(self):
        good = compress_image(*self.clean, compared=self.compared)[2]
        profile = good.replace(b"nclx", b"prof")
        for bad in (
            good + chunk(b"free"),
            good[:-1],
            good.replace(b"iprp", b"idat"),
            good.replace(b"pixi", b"udes"),
            good.replace(b"av01Color", b"mimeColor"),
            good[:8] + b"heic" + good[12:],
            profile,
        ):
            with self.assertRaises((ValueError, KeyError)):
                clean_avif(bad)

    def test_screenshots_and_the_avatar_never_become_avif(self):
        shot = sanitize("shot.png", written(screenshot()))
        self.assertEqual(compress_image(*shot, compared=self.compared)[1], "image/webp")
        self.assertEqual(compress_image(*self.clean, webp=False, compared=self.compared)[1], "image/jpeg")
        self.assertEqual(self.sizes, [])
