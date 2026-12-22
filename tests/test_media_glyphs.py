"""Render the actual TV paths at composer sizes without a live account or media."""

import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


class MediaGlyphs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_curves_and_diagonals_at_tv_sizes(self):
        view = QQuickView()
        self.addCleanup(view.close)
        view.setColor(QColor(Qt.black))
        view.setResizeMode(QQuickView.SizeRootObjectToView)
        view.setInitialProperties({"tv": True, "glyph": "smiley-add", "ink": QColor(Qt.white)})
        path = Path(__file__).resolve().parents[1] / "matty/qml/MediaGlyph.qml"
        view.setSource(QUrl.fromLocalFile(str(path)))
        self.assertEqual(view.status(), QQuickView.Ready, view.errors())
        view.show()
        for size in (40, 60, 120):
            view.resize(size, size)
            for name in ("smiley-add", "mail-attachment", "mail-send"):
                with self.subTest(glyph=name, size=size):
                    view.rootObject().setProperty("glyph", name)
                    QTest.qWait(60)
                    frame = view.grabWindow()
                    self.assertFalse(frame.isNull())
                    self.assertTrue(view.rootObject().property("drawing"))
                    # White on black isolates actual edge coverage. A hard
                    # staircase has only fully on or fully off pixels.
                    levels = [
                        frame.pixelColor(x, y).red()
                        for y in range(frame.height())
                        for x in range(frame.width())
                    ]
                    self.assertGreater(sum(v > 240 for v in levels), frame.width())
                    self.assertGreater(sum(15 < v < 240 for v in levels), frame.width())
