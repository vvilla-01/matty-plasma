"""Bigscreen post gestures, with real window event filtering and demo data."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config


class PostOk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def test_remote_gestures(self):
        def probe(win, client):
            def hp(edge, repeat=False):
                event = QKeyEvent(edge, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0, "", repeat)
                self.app.sendEvent(win, event)

            def tap():
                hp(QEvent.KeyPress)
                hp(QEvent.KeyRelease)

            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            client._got_emoji([dict(name="otter", id="marker")], "")
            client.chooseFavorite("otter", "marker")
            post = client.posts[-1]["id"]
            client.raw[post]["metadata"] = {
                "files": [
                    dict(id="film", name="clip.mp4", mime_type="video/mp4"),
                    dict(id="img", name="art.png", mime_type="image/png"),
                ]
            }
            client._render()
            QTest.qWait(260)
            tap()
            QTest.qWait(240)
            timeline = win.findChild(QObject, "timeline")
            gallery = win.findChild(QObject, "attachmentGallery")
            menu = win.findChild(QObject, "messageActions")

            def in_chat():
                self.assertTrue(timeline.property("okTarget"), win.activeFocusItem())
                self.assertFalse(gallery.property("visible"))
                self.assertFalse(menu.property("visible"))

            in_chat()
            self.assertEqual(timeline.property("okTarget"), post)
            prior = win.visibility()
            tap()
            QTest.qWait(420)
            self.assertEqual(win.visibility(), QQuickWindow.FullScreen)
            self.assertTrue(gallery.property("visible"))
            self.assertEqual(gallery.property("position"), 1)
            self.assertFalse(gallery.property("chrome"))
            media = QQmlEngine.contextForObject(win).contextProperty("media")
            media.ready.emit(
                "files/img",
                "data:image/png;base64,"
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
            )
            QTest.qWait(120)
            self.assertTrue(gallery.property("loaded"))
            self.assertFalse(gallery.property("chrome"))
            QTest.keyClick(win, Qt.Key_Info)
            self.assertTrue(gallery.property("chrome"))
            QTest.keyClick(win, Qt.Key_Back)
            QTest.qWait(180)
            self.assertEqual(win.visibility(), prior)
            in_chat()

            with patch.object(client, "react") as react:
                tap()
                QTest.qWait(105)
                tap()
                QTest.qWait(380)
                react.assert_called_once_with(post, "otter")
                in_chat()
                hp(QEvent.KeyPress)
                QTest.qWait(730)
                self.assertTrue(menu.property("opened"))
                action = win.activeFocusItem()
                for _ in range(3):
                    hp(QEvent.KeyRelease, True)
                    hp(QEvent.KeyPress, True)
                hp(QEvent.KeyRelease)
                QTest.qWait(360)
                self.assertTrue(menu.property("opened"))
                self.assertIs(action, win.activeFocusItem())
                QTest.keyClick(win, Qt.Key_Back)
                QTest.qWait(300)
                in_chat()

                # Neither a pending single tap nor an interrupted hold
                # may apply an action to a different post.
                tap()
                QTest.keyClick(win, Qt.Key_Up)
                QTest.qWait(430)
                in_chat()
                other = timeline.property("okTarget")
                self.assertTrue(other and other != post)
                QTest.keyPress(win, Qt.Key_Return)
                QTest.keyClick(win, Qt.Key_Down)
                QTest.keyRelease(win, Qt.Key_Return)
                QTest.qWait(580)
                in_chat()
                react.assert_called_once()
                QTest.keyClick(win, Qt.Key_Up)
                QTest.keyClick(win, Qt.Key_Enter)
                QTest.keyClick(win, Qt.Key_Enter)
                QTest.qWait(390)
                react.assert_called_with(other, "otter")
                self.assertEqual(react.call_count, 2)
                in_chat()

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
