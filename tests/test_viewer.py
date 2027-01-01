"""The picture viewer with a mouse: wheel, drag, double click and swipes between pictures."""

import os
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import (
    Q_ARG,
    Property,
    QBuffer,
    QCoreApplication,
    QEvent,
    QIODevice,
    QObject,
    QPoint,
    QPointF,
    Qt,
    QUrl,
)
from PySide6.QtGui import QImage, QWheelEvent
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_media import Client

from matty.media import Media, image_source

QML = Path(__file__).resolve().parents[1] / "matty" / "qml"
SIZES = (1600, 1000), (60, 40), (400, 1200)


class Desk(Client):
    bigscreen = Property(bool, lambda self: False, constant=True)


def picture(width, height, color=Qt.red):
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(color)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    assert image.save(buffer, "PNG")
    return bytes(buffer.data())


class ViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = Desk()
        self.media = Media(self.client)
        self.addCleanup(self.media.clear)
        self.addCleanup(self.client.api.reset)
        engine = self.engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("client", self.client)
        engine.rootContext().setContextProperty("media", self.media)
        engine.addImageProvider("matty-preview", self.media.previewProvider())
        engine.loadData(
            b"""
            import QtQuick
            import QtQuick.Controls as C
            C.ApplicationWindow {
                id: ui
                property real scale: 1
                property color accent: "blue"
                property color tint: "#224488"
                property color fg: "white"
                width: 800; height: 500; visible: true
                property int touched: 0
                ListView {
                    objectName: "behind"
                    anchors.fill: parent
                    model: 60
                    delegate: Item {
                        width: 800; height: 100
                        TapHandler {
                            acceptedButtons: Qt.AllButtons
                            onTapped: ui.touched++
                        }
                    }
                }
                Gallery { id: gallery; workspace: "example" }
                function present(files, index) { gallery.present(media.galleryFiles(files), index) }
                function words(item: Item): string {
                    const parts = item.visible ? Array.from(item.children).map(words) : []
                    const own = item.visible ? [item.text, item.Accessible.name && "name="+item.Accessible.name] : []
                    return [...own, ...parts].filter(Boolean).join("\\n")
                }
            }
            """,
            QUrl.fromLocalFile(str(QML / "GalleryTest.qml")),
        )
        self.assertTrue(engine.rootObjects())
        self.win = engine.rootObjects()[0]
        self.addCleanup(self.close)
        self.win.requestActivate()
        self.gallery = self.win.findChild(QObject, "attachmentGallery")

    def close(self):
        self.gallery.reset()
        self.win.hide()
        self.engine.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def until(self, condition):
        until = time.monotonic() + 4
        while not condition():
            if time.monotonic() > until:
                self.fail(f"Timed out in the viewer. {self.gallery.property('problem')}")
            QTest.qWait(20)

    def get(self, name):
        return self.gallery.property(name)

    def still(self):
        """Wait for the end of a glide and a turn."""
        self.until(lambda: self.get("glide") == 1 and self.get("slide") == 0 and self.get("leaving") == -1)
        QTest.qWait(30)

    def present(self, index=0, sizes=SIZES, known=True):
        files = [
            dict(id=f"p{i}", name=f"{i}.png", mime_type="image/png")
            | (dict(width=w, height=h) if known else {})
            for i, (w, h) in enumerate(sizes)
        ]
        self.win.present(files, index)
        self.answer(*sizes[index])

    def answer(self, *size):
        self.client.pending[-1][1](picture(*size), "", 200, {})
        self.until(lambda: self.get("loaded"))
        self.still()

    def shown(self):
        """The place of the current picture in the window."""
        page = self.gallery.property("page")
        photo = page.findChild(QQuickItem, "galleryPhoto")
        return photo.mapRectToScene(photo.boundingRect())

    def wheel(self, steps, at=(400, 250)):
        pos = QPointF(*at)
        for _ in range(abs(steps)):
            event = QWheelEvent(
                pos,
                self.win.mapToGlobal(pos),
                QPoint(),
                QPoint(0, 120 if steps > 0 else -120),
                Qt.NoButton,
                Qt.NoModifier,
                Qt.NoScrollPhase,
                False,
            )
            QCoreApplication.sendEvent(self.win, event)
        self.still()

    def drag(self, start, end, rest=0):
        a, b = QPoint(*start), QPoint(*end)
        QTest.mousePress(self.win, Qt.LeftButton, Qt.NoModifier, a)
        for n in range(1, 21):
            QTest.mouseMove(self.win, a + (b - a) * (n / 20), 8)
        QTest.qWait(rest)
        QTest.mouseRelease(self.win, Qt.LeftButton, Qt.NoModifier, b)

    def double(self, at=(400, 250)):
        QTest.mouseDClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(*at))
        # At once, not after waiting for a third click.
        self.assertEqual(self.get("zoom"), 1)
        self.still()
        # Not the start of another double click.
        QTest.qWait(self.app.doubleClickInterval() + 20)

    def test_fits_the_window_and_never_enlarges(self):
        for known in (True, False):
            for index, size in enumerate([(800, 500), (60, 40), (500 / 3, 500)]):
                with self.subTest(index=index, known=known):
                    self.media.cache.clear()
                    self.present(index, known=known)
                    place = self.shown()
                    ratio = self.win.devicePixelRatio()
                    if index == 1:
                        size = 60 / ratio, 40 / ratio
                    self.assertAlmostEqual(place.width(), size[0], delta=1)
                    self.assertAlmostEqual(place.height(), size[1], delta=1)
                    self.assertAlmostEqual(place.center().x(), 400, delta=1)
                    self.assertAlmostEqual(place.center().y(), 250, delta=1)
                    self.gallery.reset()

    def test_nothing_shows_or_says_the_file_name(self):
        self.present()
        # With the keyboard on the dots, the number of the page shows above them.
        self.win.findChild(QQuickItem, "galleryPager").forceActiveFocus(Qt.TabFocusReason)
        words = self.win.words(self.win.findChild(QQuickItem, "gallerySurface")).split("\n")
        self.assertIn("1 / 3", words)
        self.assertIn("1 of 3", words)
        self.assertFalse([text for text in words if ".png" in text])
        room = self.win.findChild(QQuickItem, "galleryKind")
        self.assertIn("name=Picture", words)
        self.assertIn("name=Attachment 2 of 3", words)
        # The buttons keep their place at the right.
        self.assertGreater(room.width(), self.win.width() / 2)

    def test_wheel_zooms_about_the_pointer(self):
        self.present()
        spot = QPointF(600, 150)
        before = self.shown()
        part = (spot.x() - before.x()) / before.width(), (spot.y() - before.y()) / before.height()
        self.wheel(3, (600, 150))
        self.assertAlmostEqual(self.get("zoom"), 1.2**3, places=5)
        after = self.shown()
        self.assertAlmostEqual(after.width(), before.width() * 1.2**3, delta=0.5)
        self.assertAlmostEqual(after.x() + part[0] * after.width(), spot.x(), delta=1.5)
        self.assertAlmostEqual(after.y() + part[1] * after.height(), spot.y(), delta=1.5)
        self.wheel(-9)
        self.assertEqual(self.get("zoom"), 1)
        self.assertEqual(self.shown(), before)
        self.wheel(60)
        self.assertEqual(self.get("zoom"), self.get("maxZoom"))
        self.assertEqual(len(self.client.pending), 1)

    def test_small_picture_can_be_enlarged_by_hand_and_double_click_fits(self):
        self.present(1)
        before = self.shown()
        self.double()
        self.assertEqual(self.shown(), before)
        self.wheel(20)
        self.assertGreater(self.shown().width(), 800)
        self.double((300, 200))
        self.assertEqual(self.shown(), before)

    def test_drag_moves_a_large_picture_and_stops_at_its_edge(self):
        self.present()
        self.wheel(4)
        before = self.shown()
        self.drag((400, 250), (300, 200))
        after = self.shown()
        self.assertAlmostEqual(after.x() - before.x(), -100, delta=1)
        self.assertAlmostEqual(after.y() - before.y(), -50, delta=1)
        self.assertEqual(self.get("position"), 0)
        self.drag((700, 250), (20, 250), 100)
        self.assertAlmostEqual(self.shown().right(), 800, delta=1)
        self.assertEqual(self.get("position"), 0)
        # From the edge the same movement turns the page.
        self.drag((700, 250), (300, 250))
        self.still()
        self.assertEqual(self.get("position"), 1)
        self.assertEqual(self.get("zoom"), 1)

    def test_the_chat_behind_does_not_notice_the_mouse(self):
        chat = self.win.findChild(QQuickItem, "behind")
        self.until(lambda: chat.property("contentHeight") >= 6000)
        chat.setProperty("contentY", 1000)
        QTest.qWait(50)
        QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(400, 250))
        self.assertEqual(self.win.property("touched"), 1)
        self.present()
        for button in (Qt.LeftButton, Qt.RightButton, Qt.MiddleButton):
            QTest.mouseClick(self.win, button, Qt.NoModifier, QPoint(400, 250))
        self.double()
        self.wheel(4)
        before = self.shown()
        # Along the list, which would take the drag over.
        self.drag((400, 300), (400, 200))
        self.assertAlmostEqual(self.shown().y() - before.y(), -100, delta=1)
        self.assertEqual(self.win.property("touched"), 1)
        self.assertEqual(chat.property("contentY"), 1000)

    def test_drag_follows_the_hand_while_the_zoom_still_glides(self):
        self.present()
        QTest.keyClick(self.win, Qt.Key_Select)
        self.assertLess(self.get("glide"), 1)
        self.drag((400, 250), (300, 250))
        self.still()
        self.assertEqual(self.get("zoom"), 2)
        self.assertAlmostEqual(self.get("offsetX"), -100, delta=1)

    def test_swipe_shows_the_neighbour_and_turns(self):
        self.media._received("files/p1/preview", self.source(60, 40), b"", None)
        self.present()
        start = QPoint(600, 250)
        QTest.mousePress(self.win, Qt.LeftButton, Qt.NoModifier, start)
        for x in range(590, 199, -10):
            QTest.mouseMove(self.win, QPoint(x, 250), 4)
        QTest.qWait(60)
        self.assertAlmostEqual(self.get("slide"), -400, delta=1)
        self.assertAlmostEqual(self.get("place"), 400 / self.get("step"), places=2)
        frame = self.win.grabWindow()
        ratio = frame.devicePixelRatio()
        # The first picture is red. The next one waits in the middle of its page.
        self.assertGreater(frame.pixelColor(int(100 * ratio), int(250 * ratio)).red(), 200)
        self.assertLess(frame.pixelColor(int(500 * ratio), int(250 * ratio)).red(), 60)
        self.assertEqual(len(self.client.pending), 1)
        self.assertEqual(self.get("position"), 0)
        QTest.mouseRelease(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(200, 250))
        self.assertEqual(self.get("position"), 1)
        self.assertGreater(self.get("slide"), 0)
        self.assertEqual(self.get("leaving"), 0)
        # Its preview is there before the full picture arrives.
        self.still()
        frame = self.win.grabWindow()
        self.assertGreater(frame.pixelColor(int(400 * ratio), int(250 * ratio)).blue(), 200)
        self.assertEqual([p[0] for p in self.client.pending], ["/files/p0", "/files/p1"])

    def source(self, width, height):
        return image_source(picture(width, height, Qt.blue))

    def test_short_or_undone_swipe_and_the_ends_stay(self):
        self.present()
        self.drag((500, 250), (420, 250), 120)
        self.still()
        self.assertEqual(self.get("position"), 0)
        # There is nothing to the left of the first picture.
        self.drag((300, 250), (700, 250))
        self.assertGreater(self.get("slide"), 0)
        self.assertLess(self.get("slide"), 100)
        self.still()
        self.assertEqual(self.get("position"), 0)
        # A quick flick is enough.
        QTest.mousePress(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(500, 250))
        for x in range(485, 409, -15):
            QTest.mouseMove(self.win, QPoint(x, 250), 8)
        QTest.mouseRelease(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(410, 250))
        self.still()
        self.assertEqual(self.get("position"), 1)

    def test_two_quick_flicks_turn_two_pages(self):
        self.present()
        for n in (1, 2):
            QTest.mousePress(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(500, 250))
            for x in range(480, 379, -20):
                QTest.mouseMove(self.win, QPoint(x, 250), 8)
            QTest.mouseRelease(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(380, 250))
            self.assertEqual(self.get("position"), n)
            self.assertGreater(self.get("slide"), 0)
            QTest.qWait(90)
        self.still()
        # A movement that goes back before the hand lets go turns nothing.
        QTest.mousePress(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(300, 250))
        for x in [*range(320, 561, 20), *range(540, 459, -20)]:
            QTest.mouseMove(self.win, QPoint(x, 250), 8)
        QTest.mouseRelease(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(460, 250))
        self.still()
        self.assertEqual(self.get("position"), 2)

    def test_jump_passes_no_page_in_between(self):
        self.present(sizes=SIZES * 4)
        self.gallery.metaObject().invokeMethod(self.gallery, "show", Q_ARG("QVariant", 9))
        self.assertEqual((self.get("position"), self.get("leaving"), self.get("stand")), (9, 0, 8))
        self.assertAlmostEqual(self.get("place"), 8, delta=0.3)
        self.until(lambda: self.get("place") > 8.2)
        QTest.keyClick(self.win, Qt.Key_Left)
        self.assertEqual((self.get("position"), self.get("leaving"), self.get("stand")), (8, 9, -1))
        self.still()
        self.assertEqual((self.get("place"), self.get("rest")), (8, 8))
        self.assertEqual([p[0] for p in self.client.pending], ["/files/p0", "/files/p9", "/files/p8"])

    def test_a_film_from_a_later_page_is_in_view_after_a_server_switch(self):
        files = [
            *(
                dict(id=f"p{i}", name=f"{i}.png", mime_type="image/png", width=60, height=40)
                for i in (0, 1)
            ),
            dict(id="film", name="film.webm", mime_type="video/webm"),
        ]
        self.win.present(files, 2)
        self.assertTrue(self.get("movie"))
        self.assertEqual((self.get("position"), self.get("place")), (2, 2))
        self.gallery.setProperty("previewHost", self.win.findChild(QQuickItem, "behind"))
        call = self.gallery.metaObject().invokeMethod
        call(self.gallery, "switchWorkspace")
        self.assertTrue(self.get("docked"))
        call(self.gallery, "restore")
        self.assertFalse(self.get("docked"))
        self.assertEqual((self.get("position"), self.get("place"), self.get("slide")), (0, 0, 0))

    def test_a_single_picture_does_not_swipe(self):
        self.present(sizes=SIZES[:1])
        self.drag((600, 250), (100, 250))
        self.assertEqual(self.get("slide"), 0)
        self.assertEqual(self.get("position"), 0)

    def test_keys_turn_quickly_through_all_pages(self):
        self.present(sizes=SIZES * 4)
        for n in range(1, 12):
            QTest.keyClick(self.win, Qt.Key_Right)
            self.assertEqual(self.get("position"), n)
            self.assertLessEqual(abs(self.get("place") - n), 2)
            QTest.qWait(15)
        self.still()
        for n in range(10, -1, -1):
            QTest.keyClick(self.win, Qt.Key_Left)
            self.assertEqual(self.get("position"), n)
        self.still()
        self.assertTrue(self.get("loaded"))
        self.gallery.reset()
        self.assertEqual((self.get("position"), self.get("slide"), self.get("leaving")), (-1, 0, -1))

    def test_hand_shows_what_can_be_moved(self):
        def cursor(at):
            QTest.mouseMove(self.win, QPoint(*at))
            QTest.qWait(40)
            return self.win.cursor().shape()

        self.present(sizes=SIZES[:1])
        self.assertEqual(cursor((400, 200)), Qt.ArrowCursor)
        self.wheel(3)
        self.assertEqual(cursor((410, 210)), Qt.OpenHandCursor)
        self.assertEqual(cursor((780, 20)), Qt.ArrowCursor)
        QTest.mousePress(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(400, 200))
        for x in range(390, 330, -10):
            QTest.mouseMove(self.win, QPoint(x, 200), 5)
        self.assertEqual(self.win.cursor().shape(), Qt.ClosedHandCursor)
        QTest.mouseRelease(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(330, 200))


if __name__ == "__main__":
    unittest.main()
