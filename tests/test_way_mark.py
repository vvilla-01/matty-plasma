"""The mark in the corner of a picture that says which way it came."""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QEvent, QObject, QPointF, QUrl, Signal, Slot
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_cover_art import image

from matty.media import image_source

QML = Path(__file__).resolve().parents[1] / "matty/qml"


class Pictures(QObject):
    ready = Signal(str, str)
    previewMissing = Signal(str)
    imageFailed = Signal(str)
    unreadable = Signal(str)

    @Slot(str, result=str)
    def image(self, key):
        return image_source(image(size=int(key.rpartition("/")[2])))

    @Slot(str, result=bool)
    def held(self, key):
        return True

    @Slot(str, result=str)
    def way(self, key):
        return "site" if key.startswith("site") else "server"


class Marks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.media = Pictures()
        engine = self.engine = QQmlApplicationEngine()
        self.warnings = []
        engine.rootContext().setContextProperty("media", self.media)
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "Marks.qml").write_text(f"""
            import QtQuick
            import QtQuick.Window
            import "{QUrl.fromLocalFile(str(QML)).toString()}"
            Window {{
                id: ui
                property real scale: 1
                property QtObject client: QtObject {{ property bool bigscreen: false }}
                width: 400; height: 300; visible: true; color: "white"
                Item {{
                    objectName: "list"
                    width: 300; height: 200; clip: true
                    Picture {{ objectName: "picture"; width: 300; height: 200; marked: true }}
                }}
            }}
            """)
        # Not loadData(): with Plasma's controls that waits for itself.
        engine.load(QUrl.fromLocalFile(str(folder / "Marks.qml")))
        self.assertTrue(engine.rootObjects())
        engine.warnings.connect(lambda found: self.warnings.extend(w.toString() for w in found))
        self.win = engine.rootObjects()[0]
        self.picture = self.win.findChild(QQuickItem, "picture")
        self.addCleanup(self.close)

    def close(self):
        self.win.hide()
        self.engine.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def mark(self):
        """Every mark that is drawn."""

        def walk(item):
            for child in item.childItems():
                if child.isVisible():
                    yield child
                    yield from walk(child)

        found = [i for i in walk(self.picture) if i.objectName() == "wayMark"]
        self.assertLessEqual(len(found), 1)
        return found[0] if found else None

    def show(self, path):
        self.picture.setProperty("path", path)
        for _ in range(60):
            QTest.qWait(15)
            if self.picture.property("status") == 1:
                break
        QTest.qWait(30)

    def test_the_mark_is_in_the_corner_of_the_picture_itself(self):
        self.assertIsNone(self.mark(), "nothing is shown yet")
        self.show("server/900")
        mark = self.mark()
        self.assertEqual(mark.property("way"), "server")
        # 900 by 900 in 300 by 200: 200 wide, with 50 left and right.
        corner = mark.mapToItem(self.picture, QPointF(0, mark.height()))
        self.assertEqual((corner.x(), corner.y()), (55, 195))
        faint = mark.opacity()
        self.assertLess(faint, 0.7)
        self.show("site/900")
        mark = self.mark()
        self.assertEqual(mark.property("way"), "site")
        self.assertGreater(mark.opacity(), faint)
        # The two aren't told apart by their color alone.
        looks = []
        for path in ("server/900", "site/900"):
            self.show(path)
            shot = self.win.grabWindow().copy(50, 170, 30, 30)
            looks.append([shot.pixelColor(x, y).lightness() for x in range(30) for y in range(30)])
        self.assertGreater(sum(abs(a - b) > 40 for a, b in zip(*looks, strict=True)), 25)
        self.assertFalse(self.warnings)

    def test_a_mark_that_is_scrolled_out_of_its_list_is_not_drawn(self):
        self.show("site/900")
        self.win.findChild(QQuickItem, "list").setHeight(150)
        QTest.qWait(60)
        self.assertIsNotNone(self.mark())
        below = self.win.grabWindow().copy(50, 152, 60, 60)
        colors = {below.pixelColor(x, y).name() for x in range(60) for y in range(60)}
        self.assertEqual(colors, {"#ffffff"})
        self.assertFalse(self.warnings)

    def test_what_has_no_mark(self):
        self.show("site/20")
        self.picture.setSize(self.picture.size() * 0.1)
        QTest.qWait(30)
        self.assertIsNone(self.mark(), "it would cover an icon")
        self.picture.setSize(self.picture.size() * 10)
        QTest.qWait(30)
        self.assertIsNotNone(self.mark())
        self.picture.setProperty("marked", False)
        self.assertIsNone(self.mark(), "outside the chat")
        self.picture.setProperty("marked", True)
        self.picture.setProperty("path", "")
        QTest.qWait(30)
        self.assertIsNone(self.mark())
        self.assertFalse(self.warnings)


if __name__ == "__main__":
    unittest.main()
