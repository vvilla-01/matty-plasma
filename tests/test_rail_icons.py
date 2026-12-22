"""Transparent team and profile icons in the real offline sidebar."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config
from matty.media import image_source
from matty.paste import encode_png


class RailIcons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home, HOME=home))

    def check_rail(self, window, client):
        window.showNormal()
        window.resize(1280, 720)
        client.demo()
        if client.bigscreen:
            window.openChannels()
        QTest.qWait(200)
        media = QQmlEngine.contextForObject(window).contextProperty("media")
        image = QImage(32, 32, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        for y in range(8, 24):
            for x in range(8, 24):
                image.setPixelColor(x, y, Qt.yellow)
        source = image_source(encode_png(image))

        def find(parent, condition):
            # Repeater delegates live in the visual tree. Traverse it inside
            # QML to avoid wrapping every anonymous control in PySide.
            expression = QQmlExpression(
                QQmlEngine.contextForObject(window),
                parent,
                """(function find(item) {
                    if (CONDITION) return item
                    for (const child of item.children) {
                        const hit = find(child)
                        if (hit) return hit
                    }
                    return null
                })(this)""".replace("CONDITION", condition),
            )
            hit, _ = expression.evaluate()
            self.assertFalse(expression.hasError(), expression.error().toString())
            self.assertIsNotNone(hit, condition)
            return hit

        def verify(name, letters, path, ready):
            button = find(window.contentItem(), f"item.objectName === '{name}'")
            label = find(button, f"item.text === '{letters}'")
            icon = find(button, "item.path !== undefined")
            self.assertTrue(button.isVisible())
            self.assertEqual(icon.property("path"), path)
            self.assertEqual(icon.isVisible() and icon.property("paintedWidth") > 0, ready)
            self.assertEqual(label.isVisible(), not ready)
            if ready:
                # Qt's software renderer can report a ready photo but draw no
                # pixels if the GPU mask is still active.
                frame = window.grabWindow()
                center = icon.mapToScene(QPointF(icon.width() / 2, icon.height() / 2))
                pixel = (center * frame.devicePixelRatio()).toPoint()
                self.assertEqual(frame.pixelColor(pixel), Qt.yellow)

        verify("team-north", "NO", "", False)
        # Allow avatar URLs in the UI while leaving the transport offline.
        with patch.object(client, "_demo", False):
            client._teams[0]["last_team_icon_update"] = 42
            client.changed.emit()
            client.navigation.emit()
            QTest.qWait(70)
            team, avatar = "teams/north/image?_=42", "users/leo/image?_=0"
            verify("team-north", "NO", team, False)
            verify("myProfile", "LP", avatar, False)
            media.ready.emit(team, source)
            media.ready.emit(avatar, source)
            QTest.qWait(70)
            verify("team-north", "NO", team, True)
            verify("myProfile", "LP", avatar, True)

            button = find(window.contentItem(), "item.objectName === 'team-north'")
            rim = find(button, "item.objectName === 'teamFrame'")
            focus = find(button, "item.objectName === 'teamFocus'")
            self.assertTrue(button.property("chosen"))

            def pixel(x, y):
                frame = window.grabWindow()
                pos = button.mapToScene(QPointF(x, y))
                return frame.pixelColor((pos * frame.devicePixelRatio()).toPoint()).name()

            # An opaque selection fill would show through transparent logos.
            self.assertEqual(
                pixel(button.width() * 0.25, button.height() / 2), window.property("rail").name()
            )
            self.assertEqual(pixel(button.width() / 2, 1), window.property("accent").name())
            button.forceActiveFocus(Qt.TabFocusReason)
            QTest.qWait(75)
            self.assertTrue(focus.isVisible())
            self.assertEqual(rim.property("color").alpha(), 0)
            self.assertEqual(pixel(button.width() / 2, 1), window.property("accent").name())
            self.assertEqual(
                pixel(button.width() * 0.25, button.height() / 2), window.property("rail").name()
            )
            other = find(window.contentItem(), "item.objectName === 'team-lab'")
            other.forceActiveFocus(Qt.TabFocusReason)
            QTest.qWait(50)
            self.assertFalse(focus.isVisible())
            self.assertTrue(button.property("chosen"))

            client._teams[0]["last_team_icon_update"] = 43
            client.navigation.emit()
            QTest.qWait(70)
            new = "teams/north/image?_=43"
            media.ready.emit(team, source)
            media.imageFailed.emit(new, "Unavailable")
            verify("team-north", "NO", new, False)
            media.ready.emit(new, source)
            QTest.qWait(70)
            verify("team-north", "NO", new, True)
            client._teams[0]["last_team_icon_update"] = 0
            client.navigation.emit()
            QTest.qWait(70)
            verify("team-north", "NO", "", False)

    def test_desktop(self):
        self.assertEqual(_window(self.app, Config(), "Desktop", probe=self.check_rail), 0)

    def test_bigscreen(self):
        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=self.check_rail), 0)
