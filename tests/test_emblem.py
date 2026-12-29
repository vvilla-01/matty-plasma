"""The server's own emblem on the TV home, in place of Matty's landscape."""

import os
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QBuffer, QIODevice, QObject
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty import decoder, emblem
from matty.__main__ import _window
from matty.config import Config
from matty.emblem import BOX, LIMIT, ROUTE, drawing, lit, placed
from matty.pictures import URL, PreviewProvider
from matty.plugin import BASE, PREFIX, Plugin

ACCESS = dict(access="linked", contract=4, configured=True, version="4.12.0")
WITH = dict(ACCESS, artwork={"emblem": True, "ghost": False})
WITHOUT = dict(ACCESS, artwork={"emblem": False, "ghost": True})


def svg(color="red", inside="", size='width="24" height="24"'):
    """A disc, as an editor writes it, with its corners left open."""
    return (
        f'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg" {size}>'
        f'<circle cx="12" cy="12" r="12" fill="{color}"/>{inside}</svg>'
    ).encode()


def png(*colors):
    """One opaque pixel for each color."""
    image = QImage(len(colors), 1, QImage.Format_RGB32)
    for x, color in enumerate(colors):
        image.setPixelColor(x, 0, QColor(color))
    out = QBuffer()
    out.open(QIODevice.WriteOnly)
    assert image.save(out, "PNG")
    return bytes(out.data())


class Site:
    my_id = "u-bob"
    channel_id = "games"
    allow_webrtc = False

    def __init__(self):
        self.calls = []

    def request(self, method, path, callback, body=None, **options):
        self.calls.append((method, path, options, callback))

    def asked(self):
        """How often the picture was asked for and not yet answered."""
        return [call[1] for call in self.calls].count(ROUTE)

    def answer(self, path, data, error="", status=200, **headers):
        """Answer the oldest request of that path and return its options."""
        at = next(i for i, call in enumerate(self.calls) if call[1] == path)
        _, _, options, callback = self.calls.pop(at)
        callback(data, error, status, headers)
        return options


class Drawings(unittest.TestCase):
    def test_a_drawing_fills_the_box_and_stays_see_through(self):
        for size in ('width="24" height="24"', 'width="24000000" height="24000000" viewBox="0 0 24 24"'):
            with self.subTest(size):
                image = decoder.pictures.drawing(svg(size=size), (300, 200))
                self.assertEqual((image.width(), image.height()), (200, 200))
                self.assertEqual(image.pixelColor(100, 100), QColor("red"))
                self.assertEqual(image.pixelColor(2, 2).alpha(), 0)

    def test_a_drawing_keeps_its_proportions_as_in_a_browser(self):
        wide = svg(size='width="100" height="100" viewBox="0 0 24 48"')
        image = decoder.pictures.drawing(wide, (96, 96))
        self.assertEqual((image.width(), image.height()), (96, 96))
        # A disc half as large, in the middle of the upper half.
        inside = [
            image.pixelColor(x, y).alpha() == 255 for x, y in ((48, 24), (28, 24), (20, 24), (48, 44))
        ]
        self.assertEqual(inside, [True, True, False, True])

    def test_what_cannot_be_drawn_fails_alone(self):
        for data in (b"<svg", b"plain", svg(inside="<text>Hi</text>")):
            self.assertTrue(decoder.pictures.drawing(data, BOX).isNull())
            self.assertFalse(decoder.pictures.drawing(svg(), BOX).isNull())

    def test_only_the_beginning_decides_what_a_drawing_is(self):
        self.assertTrue(drawing(svg()).startswith("data:image/svg+xml;base64,"))
        self.assertTrue(drawing(b"<SVG>"))
        for data in (b"", b"<html>", b" " * 1024 + b"<svg>", svg() + bytes(LIMIT), None, {}):
            self.assertEqual(drawing(data), "")

    def test_black_lets_a_dark_page_through(self):
        colors = "black", "#808080", "white", "red", "#102030"
        image = QImage(len(colors), 1, QImage.Format_RGB32)
        for x, color in enumerate(colors):
            image.setPixelColor(x, 0, QColor(color))
        seen = lit(image)
        self.assertEqual([seen.pixelColor(x, 0).alpha() for x in range(5)], [0, 128, 255, 255, 48])
        self.assertEqual(seen.pixelColor(3, 0), QColor("red"))
        self.assertEqual(image.pixelColor(0, 0), QColor("black"))
        # The same goes for one with transparency. What it leaves open stays open.
        for color, middle in (("black", 0), ("white", 255), ("#808080", 128)):
            disc = lit(decoder.pictures.drawing(svg(color), (40, 40)))
            self.assertEqual([disc.pixelColor(x, x).alpha() for x in (20, 1)], [middle, 0])
        self.assertTrue(placed(QImage(), True).isNull())

    def test_what_nobody_would_see_on_a_page_does_not_count(self):
        def seen(data):
            image = decoder.pictures.drawing(data, (200, 200))
            return [not placed(image, dark).isNull() for dark in (True, False)]

        self.assertEqual(seen(svg("red")), [True, True])
        self.assertEqual(seen(svg("black")), [False, True])
        self.assertEqual(seen(svg("white")), [True, False])
        self.assertEqual(seen(svg("none")), [False, False])
        # Thin lines count.
        line = '<path d="M0 12H24" stroke="white" stroke-width=".1"/>'
        self.assertEqual(seen(svg("none", line)), [True, False])

    def test_nothing_is_left_out_without_an_error(self):
        # Qt stops at 32767 parts of one path unless told otherwise. Tracing a picture gives such paths.
        path = "".join(f"M{i % 100} {i // 100}h.8v.8h-.8z" for i in range(10_000))
        data = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path d="{path}"/></svg>'
        image = decoder.pictures.drawing(data.encode(), (1000, 1000))
        self.assertEqual([image.pixelColor(x, x).alpha() for x in (4, 504, 994, 999)], [255, 255, 255, 0])
        fading = "<style>@keyframes in{from{opacity:0}to{opacity:1}} circle{animation:in 2s}</style>"
        image = decoder.pictures.drawing(svg("red", fading), (40, 40))
        self.assertEqual(image.pixelColor(20, 20), QColor("red"))


class Emblems(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Site()
        self.plugin = Plugin(self.api)
        self.emblem = self.plugin.emblem
        self.gallery = PreviewProvider()
        self.addCleanup(self.gallery.clear)
        self.addCleanup(self.plugin.reset)
        self.plugin.show_pictures(self.gallery)
        self.start()

    def start(self):
        self.plugin.start()
        del self.api.calls[:-1]

    def access(self, answer, error="", status=200):
        self.api.answer(BASE + "/access", answer, error, status)

    def again(self, answer=WITH):
        """The server says that something changed, and what it has now."""
        self.plugin._last_check = 0
        self.plugin.event(PREFIX + "me", {"artwork": answer["artwork"]})
        self.access(answer)

    def shown(self, dark=True):
        """What the page gets once the picture is decoded."""
        until = time.monotonic() + 8
        while not (url := self.emblem.picture(dark)):
            self.assertLess(time.monotonic(), until)
            QTest.qWait(5)
        self.assertTrue(url.startswith(URL))
        return url

    def pixel(self, url, x=0.5):
        image = self.gallery.requestImage(url.removeprefix(URL), None, None)
        return image.pixelColor(int(x * image.width()), image.height() // 2)

    def test_the_landscape_waits_for_the_first_answer(self):
        self.assertFalse(self.emblem.absent or self.emblem.picture(True))
        self.access(WITHOUT)
        self.assertTrue(self.emblem.absent)
        self.assertFalse(self.emblem.picture(True))
        self.assertFalse(self.api.asked())

    def test_servers_without_an_answer_keep_the_landscape(self):
        for answer in (
            ({}, "Not found", 404),
            (None, "Timed out", 0),
            (ACCESS, "", 200),
            (dict(ACCESS, contract=3), "", 200),
            (dict(ACCESS, artwork=[]), "", 200),
            (dict(ACCESS, artwork={"emblem": "yes"}), "", 200),
        ):
            with self.subTest(answer):
                self.start()
                self.assertFalse(self.emblem.absent)
                self.access(*answer)
                self.assertTrue(self.emblem.absent)
                self.assertFalse(self.emblem.picture(True) or self.api.asked())
        self.plugin.demo()
        self.assertTrue(self.emblem.absent)

    def test_it_is_asked_for_once_and_only_when_a_page_shows_it(self):
        self.access(WITH)
        self.assertFalse(self.emblem.absent or self.api.asked())
        for _ in range(3):
            self.assertEqual(self.emblem.picture(True), "")
        self.assertEqual(self.api.asked(), 1)
        self.assertEqual(self.api.answer(ROUTE, svg()), {"raw": True, "media": True})
        url = self.shown()
        self.assertEqual(self.pixel(url), QColor("red"))
        self.assertEqual(self.pixel(url, 0.5).alpha(), 255)
        self.assertEqual(self.emblem.picture(True), url)
        self.assertFalse(self.emblem.absent or self.api.asked())

    def test_a_locked_reader_and_a_refused_copy_see_it_too(self):
        for answer in (
            dict(WITH, access="locked"),
            dict(WITH, configured=False),
            dict(WITH, app={"check": "require", "state": "none"}),
        ):
            with self.subTest(answer):
                self.start()
                self.access(answer)
                self.emblem.picture(True)
                self.api.answer(ROUTE, svg())
                self.assertTrue(self.shown())

    def test_black_shows_only_on_a_light_page(self):
        self.access(WITH)
        self.emblem.picture(True)
        self.api.answer(ROUTE, png("black", "white", "red"))
        dark, light = self.shown(True), self.shown(False)
        self.assertNotEqual(dark, light)
        self.assertEqual([self.pixel(dark, x / 6).alpha() for x in (1, 3, 5)], [0, 255, 255])
        self.assertEqual([self.pixel(light, x / 6).alpha() for x in (1, 3, 5)], [255] * 3)
        self.assertEqual(self.pixel(light, 1 / 6), QColor("black"))

    def test_an_admin_replaces_and_removes_it(self):
        self.access(WITH)
        self.emblem.picture(True)
        self.api.answer(ROUTE, svg("red"), etag='"one"')
        first = self.shown()
        # Something else changed. The server still has the same picture.
        self.again()
        self.assertEqual(self.emblem.picture(True), first)
        options = self.api.answer(ROUTE, b"", "", 304)
        self.assertEqual(options["headers"], {"If-None-Match": '"one"'})
        self.assertEqual(self.emblem.picture(True), first)
        self.assertFalse(self.api.asked())
        # A bad connection takes nothing away, also one that breaks after a good beginning.
        for status in (0, 200, 502):
            self.again()
            self.emblem.picture(True)
            self.api.answer(ROUTE, {}, "Cut off", status)
            self.assertEqual(self.emblem.picture(True), first)
            self.assertFalse(self.emblem.absent)
        self.again()
        self.emblem.picture(True)
        self.api.answer(ROUTE, svg("blue"), etag='"two"')
        second = self.shown()
        self.assertNotEqual(second, first)
        self.assertEqual(self.pixel(second), QColor("blue"))
        self.again(WITHOUT)
        self.assertTrue(self.emblem.absent)
        self.assertFalse(self.emblem.picture(True) or self.api.asked())
        self.again()
        self.emblem.picture(True)
        self.assertEqual(self.api.answer(ROUTE, svg("lime")), {"raw": True, "media": True})
        self.assertEqual(self.pixel(self.shown()), QColor("lime"))

    def test_a_change_during_a_request_is_followed(self):
        self.access(WITH)
        self.emblem.picture(True)
        self.again()
        self.emblem.picture(True)
        self.assertEqual(self.api.asked(), 1)
        self.api.answer(ROUTE, svg("red"), etag='"one"')
        self.emblem.picture(True)
        self.api.answer(ROUTE, svg("blue"), etag='"two"')
        self.assertEqual(self.pixel(self.shown()), QColor("blue"))
        # An answer from before the removal, or from another sign-in, comes too late.
        for leave in (lambda: self.again(WITHOUT), self.plugin.start):
            self.again()
            self.emblem.picture(True)
            leave()
            self.api.answer(ROUTE, svg("red"))
            self.assertFalse(self.emblem.picture(True))
            self.start()
            self.access(WITH)

    def failed(self, dark=True):
        until = time.monotonic() + 8
        while not self.emblem.absent or self.gallery.loading:
            self.emblem.picture(dark)
            self.assertLess(time.monotonic(), until)
            QTest.qWait(5)
        self.assertFalse(self.emblem.picture(dark) or self.api.asked())

    def test_what_cannot_be_shown_gives_the_landscape_and_is_tried_again(self):
        self.access(WITH)
        for data, error, status in (
            (None, "Not found", 404),
            (None, "Timed out", 0),
            (b"<html>", "", 200),
            (b"", "", 200),
            (svg(inside="<text>Hi</text>"), "", 200),
        ):
            with self.subTest(data=data, status=status):
                self.emblem.picture(True)
                options = self.api.answer(ROUTE, data, error, status, etag='"bad"')
                self.assertNotIn("headers", options)
                self.failed()
                self.again()
                self.assertTrue(self.emblem.absent)
        self.emblem.picture(True)
        self.api.answer(ROUTE, svg())
        # The landscape stays until there is something to replace it with.
        self.assertTrue(self.emblem.absent)
        self.assertTrue(self.shown())
        self.assertFalse(self.emblem.absent)

    def test_the_helper_gets_a_bad_drawing_twice_at_most(self):
        self.access(WITH)
        bad, asked = svg(inside="<text>Hi</text>"), []
        draw = decoder.pictures.drawing
        absent = []
        self.emblem.changed.connect(lambda: absent.append(self.emblem.absent))
        with patch.object(decoder.pictures, "drawing", lambda *args: asked.append(1) or draw(*args)):
            for _ in range(4):
                self.emblem.picture(True)
                self.api.answer(ROUTE, bad)
                self.failed()
                self.again()
        self.assertEqual(len(asked), 2)
        # Once it is there, the landscape never blinks.
        self.assertNotIn(False, absent[absent.index(True) :])
        self.emblem.picture(True)
        self.api.answer(ROUTE, svg())
        self.assertTrue(self.shown())

    def test_a_good_drawing_outlives_a_helper_that_stops_now_and_then(self):
        self.access(WITH)
        draw = decoder.pictures.drawing
        for _ in range(3):
            with patch.object(decoder.pictures, "drawing", return_value=QImage()):
                self.emblem.picture(True)
                self.api.answer(ROUTE, svg())
                self.failed()
            self.assertEqual(decoder.pictures.drawing, draw)
            self.emblem._retry()
            self.emblem.picture(True)
            self.api.answer(ROUTE, svg())
            self.assertTrue(self.shown())
            self.gallery.clear()
            self.again()

    def test_another_theme_gets_its_own_try(self):
        self.access(WITH)
        for dark, color in ((True, "black"), (False, "black"), (True, "white"), (False, "white")):
            self.emblem.picture(dark)
            self.api.answer(ROUTE, svg(color))
            if dark == (color == "white"):
                self.assertTrue(self.shown(dark))
                self.assertFalse(self.emblem.absent)
                self.again()
            else:
                self.failed(dark)

    def test_a_failed_question_about_access_is_asked_again(self):
        with patch.object(emblem, "WAIT", (10, 30)):
            self.start()
            for _ in range(3):
                self.access(None, "Bad gateway", 502)
                self.assertTrue(self.emblem.absent)
                self.plugin._last_check = 0
                until = time.monotonic() + 8
                while not self.api.calls:
                    self.assertLess(time.monotonic(), until)
                    QTest.qWait(2)
            self.access(WITH)
            self.assertFalse(self.emblem.absent)
            # A later failure says nothing about the emblem.
            self.plugin._last_check = 0
            self.plugin.refreshAccess()
            self.access(None, "Bad gateway", 502)
            QTest.qWait(50)
            self.assertFalse(self.emblem.absent)
            self.assertNotIn(BASE + "/access", [call[1] for call in self.api.calls])

    def test_a_bad_connection_is_tried_again_without_a_new_answer_about_access(self):
        def retried():
            until = time.monotonic() + 8
            while not self.emblem.picture(True) and not self.api.asked():
                self.assertLess(time.monotonic(), until)
                QTest.qWait(2)

        with patch.object(emblem, "WAIT", (10, 30)):
            self.start()
            self.access(WITH)
            for error, status in (("Timed out", 0), ("Bad gateway", 502), ("HTTP 200", 200)):
                self.emblem.picture(True)
                self.api.answer(ROUTE, None, error, status)
                self.assertTrue(self.emblem.absent)
                self.assertFalse(self.emblem.picture(True) or self.api.asked())
                retried()
            self.assertEqual(self.api.asked(), 1)
            self.api.answer(ROUTE, svg())
            self.shown()
            QTest.qWait(50)
            self.emblem.picture(True)
            self.assertFalse(self.api.asked())
            # Nor after the emblem or the session is gone.
            for leave in (lambda: self.again(WITHOUT), self.plugin.reset):
                self.start()
                self.access(WITH)
                self.emblem.picture(True)
                self.api.answer(ROUTE, None, "Timed out", 0)
                leave()
                QTest.qWait(50)
                self.assertFalse(self.emblem.picture(True) or self.api.asked())


class Home(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home))

    def test_the_emblem_takes_the_place_of_the_landscape(self):
        def probe(win, client):
            win.showNormal()
            win.resize(1280, 720)
            client.demo()
            QTest.qWait(300)
            picture = win.findChild(QObject, "homeEmblem")
            landscape = win.findChild(QObject, "homeLandscape")
            emblem = client.plugin.emblem

            def settle(check):
                until = time.monotonic() + 8
                while not check():
                    self.assertLess(time.monotonic(), until)
                    QTest.qWait(10)

            self.assertTrue(landscape.property("active"))
            self.assertEqual(picture.property("opacity"), 0)
            api = client.plugin.api = Site()
            emblem.heard(WITH)
            self.assertFalse(landscape.property("active"))
            self.assertEqual(api.asked(), 1)
            api.answer(ROUTE, svg("red"))
            settle(lambda: picture.property("opacity") == 0.5)
            middle = picture.mapToScene(picture.boundingRect().center())
            # The upper right crossing of a camera's grid.
            self.assertAlmostEqual(middle.x(), win.width() * 2 / 3, delta=1)
            self.assertAlmostEqual(middle.y(), win.height() / 3, delta=1)
            words = win.findChild(QObject, "homeDescription")
            words.setProperty("text", "Everything in between. " * 20)
            settle(lambda: words.property("width") > 300)
            end = words.mapToScene(words.boundingRect().bottomRight())
            self.assertLess(end.x(), middle.x() - picture.width() / 2)
            self.assertLess(words.height(), 1.5 * words.property("font").pixelSize())
            # Between the header and the activity card.
            top = picture.mapToScene(picture.boundingRect().topLeft())
            color = win.grabWindow().pixelColor(int(middle.x()), int(top.y() + picture.height() * 0.25))
            self.assertGreater(color.red(), 60)
            self.assertLess(max(color.green(), color.blue()), 50)
            for theme, strength in (("OLED", 0.2), ("Light", 0.5)):
                client.setting("theme", theme)
                settle(lambda: abs(picture.property("opacity") - strength) < 0.001)
            # Another page needs neither, and coming back asks for nothing.
            win.setProperty("tvLanding", False)
            self.assertTrue(picture.property("source").isEmpty())
            win.setProperty("tvLanding", True)
            settle(lambda: picture.property("opacity") == 0.5)
            self.assertFalse(api.calls)
            emblem.heard(WITHOUT)
            self.assertTrue(landscape.property("active"))
            settle(lambda: picture.property("opacity") == 0)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)


if __name__ == "__main__":
    unittest.main()
