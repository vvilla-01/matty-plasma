"""Profile crop tests using in-memory images, a mock server and real Qt controls."""

import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from chosen import Chosen
from PySide6.QtCore import QEvent, QMetaObject, QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QImage, QPainter
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow, QSGRendererInterface
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.banner import BANNER, ROW, Draft, clean_gif, crop_rect, gif_crop, prepare, still_banner
from matty.network import Transport
from matty.picture_encoding import avif_ready
from matty.picture_info import probe
from matty.pictures import PreviewProvider, content
from matty.plugin import BASE, Plugin

QML = Path(__file__).resolve().parents[1] / "matty" / "qml"
VERSION = "da2390f30fa62551"
# Two looping 90x90 frames. Only the center stripe changes color.
GIF = base64.b64decode(
    "R0lGODlhWgBaAIEAAIPY6p5nrL5jeAAAACH/C05FVFNDQVBFMi4wAwEAAAAh+QQACwAAACwAAAAAWgBaAAAI+QAFCBxIsKDB"
    "gwgTKlzIsKHDhxAjSpxIsaLFixgzatzIsaPHjyBDihxJsqTJkyhTqlzJsqXLlzBjypxJs6bNmzhz6tzJs6fPn0CDCh1KtKjR"
    "o0iRAljKtKnTp1CjSp1KtarVq1izat3KtavXr2DDih1LtqzZs2jTql3Ltq3bt3Djyp1Lt67du3jz6t3Lt6/fv4ADCx5MuLDh"
    "w4gTK17MuLHjx5AjRw5AubLly5gza97MubPnz6BDix5NurTp06hTq17NurXr17Bjy55Nu7bt27hz697Nu7fv38CDCx9OvLjx"
    "48iTK1/OvLnz59CjS59Ovbr169iza9ceEAAh+QQBCwADACwAAB4AWgAeAIHds/+eZ6y+Y3gAAAAIVQABCBxIsKDBgwgTKlzI"
    "sKHDhxAjSpxIsaLFixgzatzIsaPHjyBDihxJsqTJkyhTqlzJsqXLlzBjypxJs6bNmzhz6tzJs6fPn0CDCh1KtKjRo0iRBgQAOw=="
)


class Banners(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.chosen = Chosen(self)
        self.api = Transport(offline=True)
        self.api.my_id = "me"
        self.api.request = Mock()
        self.p = Plugin(self.api)
        self.provider = PreviewProvider()
        self.p.show_pictures(self.provider)
        self.p._access = {"contract": 4, "access": "locked"}
        self.editor = self.p.bannerEditor
        self.p.profile("me")
        self.reply({"people": {}})
        self.api.request.reset_mock()
        self.addCleanup(self.p.reset)

    def reply(self, body, error="", status=200):
        self.api.request.call_args.args[2](body, error, status, {})

    def wait(self, check):
        for _ in range(150):
            if check():
                return
            QTest.qWait(20)
        self.fail("Timed out waiting for Qt")

    def current_gif(self, rect):
        self.p._banner_changed({})
        self.reply({"people": {"me": {"v": VERSION, "type": "image/gif", "crop": rect}}})
        req = self.api.request.call_args
        self.assertEqual(req.args[:2], ("GET", BASE + "/banner?user=me&v=" + VERSION))
        self.assertTrue(req.kwargs["media"] and req.kwargs["raw"])
        self.reply(GIF)
        self.api.request.reset_mock()
        self.assertEqual(self.p.person("me")["bannerCrop"], rect)
        self.editor.adjust()

    def test_wire_bounds(self):
        for bad in ([0, 0, 1, True], [0, 0, 1, "1"], [0, 0, 1, float("nan")], [0, 0.8, 1, 0.201]):
            self.assertFalse(crop_rect(bad))
        self.assertEqual(crop_rect([0.5, 0, 0.5001, 0.21]), [0.5, 0, 0.5, 0.21])
        self.assertEqual(gif_crop([0, 1 / 3, 1, 1 / 3], 90, 90), [0, 0.3333, 1, 0.3333])
        for bad in ([0, 0, 1, 1], [0, 0, 0.09, 0.03]):
            with self.assertRaises(ValueError):
                gif_crop(bad, 90, 90)

    def test_still_alpha_and_size(self):
        image = QImage(24, 40, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        image.setText("Comment", "Private")
        data, mime = still_banner(image, [])
        self.assertNotIn(b"Private", data)
        self.assertEqual(mime, "image/png")
        result = QImage.fromData(data)
        self.assertEqual((result.width(), result.height()), (192, 64))
        self.assertEqual(result.pixelColor(75, 12).alpha(), 0)
        image = QImage(2300, 900, QImage.Format_RGB32)
        image.fill(Qt.blue)
        result = QImage.fromData(still_banner(image, [0, 0, 1, 0.85])[0])
        self.assertEqual((result.width(), result.height()), (1500, 500))

    def test_webp_for_a_server_that_takes_it(self):
        clear = QImage(400, 200, QImage.Format_ARGB32)
        clear.fill(Qt.transparent)
        with QPainter(clear) as painter:
            painter.fillRect(0, 0, 200, 200, Qt.red)
        clear.setText("Comment", "Private")
        solid = QImage(400, 200, QImage.Format_ARGB32)
        solid.fill(Qt.red)
        solid.setText("Comment", "Private")
        # The server refuses transparency behind a name in the member list.
        cases = ((clear, BANNER, True), (solid, BANNER, False), (clear, ROW, False), (solid, ROW, False))
        for image, shape, alpha in cases:
            with self.subTest(noun=shape.noun, alpha=alpha):
                data, mime = still_banner(image, [], shape, True)
                self.assertEqual(mime, "image/webp")
                self.assertEqual(probe(data)[0], "webp")
                self.assertNotIn(b"Private", data)
                self.assertNotIn(b"EXIF", data)
                result = QImage.fromData(data)
                self.assertEqual(result.hasAlphaChannel(), alpha)
                self.assertEqual(result.width(), result.height() * shape.aspect)
                self.assertGreater(result.pixelColor(10, result.height() // 2).red(), 240)
        self.assertEqual(still_banner(solid, [], ROW)[1], "image/jpeg")

    def test_banner_from_webp_or_avif(self):
        with tempfile.TemporaryDirectory() as folder:
            for kind in ["webp"] + ["avif"] * avif_ready():
                path = Path(folder) / f"photo.{kind}"
                image = QImage(300, 100, QImage.Format_RGB32)
                image.fill(Qt.blue)
                self.assertTrue(image.save(str(path)))
                with path.open("rb") as file:
                    draft = prepare(file)
                self.assertGreater(draft.image.pixelColor(150, 50).blue(), 240)
            path.write_bytes(b"BM" + bytes(100))
            with path.open("rb") as file, self.assertRaisesRegex(ValueError, "WebP, AVIF or GIF"):
                prepare(file)

    def test_still_upload_uses_chosen_pixels_only_after_save(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "banner.png"
            picture = QImage(300, 300, QImage.Format_RGB32)
            picture.fill(Qt.blue)
            with QPainter(picture) as painter:
                painter.fillRect(0, 0, 300, 100, Qt.red)
            picture.setText("Comment", "Private")
            self.assertTrue(picture.save(str(path)))
            self.chosen.paths = [path]
            self.editor.choose()
            self.wait(lambda: self.editor.draft)
        self.api.request.assert_not_called()
        self.editor.save([0, 0, 1, 1 / 3], True)
        self.wait(lambda: self.api.request.called)
        req = self.api.request.call_args
        self.assertEqual(req.args[:2], ("POST", BASE + "/me/banner"))
        self.assertEqual(req.kwargs["headers"]["Content-Type"], "image/jpeg")
        self.assertNotIn(b"Private", req.args[3])
        result = QImage.fromData(req.args[3])
        self.assertEqual((result.width(), result.height()), (300, 100))
        self.assertGreater(result.pixelColor(150, 50).red(), 240)
        self.reply({"v": VERSION}, status=201)
        self.assertFalse(self.editor.draft)
        self.assertEqual(self.api.request.call_args.args[1], BASE + "/banners")

    def test_still_goes_as_the_newest_type_the_server_names(self):
        picture = QImage(300, 100, QImage.Format_RGB32)
        picture.fill(Qt.red)
        cases = (
            ({}, "image/jpeg"),
            ({"pictures": {"avif": True}}, "image/jpeg"),
            ({"pictures": {"types": "image/webp"}}, "image/jpeg"),
            ({"pictures": {"types": ["image/webp"], "avif": True}}, "image/webp"),
        )
        for snapshot, mime in cases:
            with self.subTest(snapshot=snapshot):
                self.p._snapshot = snapshot
                self.editor._draft = Draft(BANNER, 300, 100, image=picture)
                self.api.request.reset_mock()
                self.editor.save([], True)
                self.wait(lambda: self.api.request.called)
                req = self.api.request.call_args
                self.assertEqual(req.args[:2], ("POST", BASE + "/me/banner"))
                self.assertEqual(req.kwargs["headers"]["Content-Type"], mime)
                self.assertEqual("image/" + probe(req.args[3])[0], mime)
                self.reply({"v": VERSION}, status=201)

    def test_gif_metadata_budget_and_post(self):
        private = GIF[:-1] + b"!\xfe\x07Private\x00;Trailing"
        self.assertEqual(clean_gif(private), GIF)
        for bad in (GIF[:-1], GIF[:6] + b"\x05\x00" + GIF[8:], GIF[:-1] + GIF[52:-1] * 301 + b";"):
            with self.assertRaises(ValueError):
                clean_gif(bad)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "clip.gif"
            path.write_bytes(private)
            self.chosen.paths = [path]
            self.editor.choose()
            self.wait(lambda: self.editor.draft)
        self.api.request.assert_not_called()
        self.editor.save([0, 0.1, 1, 1 / 3], True)
        req = self.api.request.call_args
        self.assertEqual(req.args[:2], ("POST", BASE + "/me/banner?crop=0,0.1,1,0.3333"))
        self.assertEqual(req.args[3], GIF)
        self.assertEqual(req.kwargs["headers"]["Content-Type"], "image/gif")

    def test_adjust_reuses_authenticated_gif_and_checks_version(self):
        self.current_gif([0, 0, 1, 0.3333])
        self.editor.save([], False)
        self.api.request.assert_not_called()
        self.editor.adjust()
        self.editor.save([0, 0.3, 1, 1 / 3], True)
        req = self.api.request.call_args
        self.assertEqual(req.args[:2], ("PUT", BASE + "/me/banner/crop"))
        self.assertEqual(req.args[3], {"v": VERSION, "crop": [0, 0.3, 1, 0.3333]})
        self.reply({}, "Please wait", 429)
        self.assertTrue(self.editor.draft and not self.editor.busy)
        self.assertEqual(self.editor.error, "Please wait")
        self.editor.save([], True)
        self.assertEqual(self.api.request.call_args.args[3], {"v": VERSION, "crop": None})
        self.reply({"code": "conflict"}, "Image changed", 409)
        self.assertFalse(self.editor.draft)
        self.assertEqual(self.api.request.call_args.args[1], BASE + "/banners")

    def test_remove_targets_current_profile_and_ignores_stale_list(self):
        self.current_gif([])
        self.editor.cancel()
        self.p.clearBanner("another")
        self.api.request.assert_not_called()
        self.p._read("banners")
        stale = self.api.request.call_args.args[2]
        self.p.clearBanner("me")
        self.assertEqual(self.api.request.call_args.args[:2], ("DELETE", BASE + "/me/banner"))
        self.reply({"ok": True})
        stale({"people": {"me": {"v": VERSION, "type": "image/gif"}}}, "", 200, {})
        self.assertFalse(self.p.person("me")["hasBanner"])
        self.assertEqual(self.api.request.call_args.args[:2], ("GET", BASE + "/banners"))
        self.reply({"people": {"another": {"v": VERSION, "type": "image/gif"}}})
        self.p.profile("another")
        self.p.clearBanner("another")
        self.assertEqual(
            self.api.request.call_args.args[:2], ("DELETE", BASE + "/admin/banner?user=another")
        )

    def test_local_only_and_session_reset(self):
        self.editor.choose()  # Closed without a choice.
        self.assertFalse(self.editor.busy or self.editor.draft)
        self.current_gif([])
        token = self.editor.draft["source"].removeprefix("movie:")
        self.assertEqual(content(self.provider.reels[token]), GIF)
        self.p.reset()
        self.assertFalse(self.editor.draft or self.provider.reels)
        self.editor.save([], True)
        self.api.request.assert_not_called()

    def test_qml_remote_crop_animation_and_cancel(self):
        engine = QQmlApplicationEngine()
        engine.addImageProvider("matty-preview", self.provider)
        engine.rootContext().setContextProperty("plugin", self.p)
        engine.loadData(
            b"""
            import QtQuick
            import QtQuick.Controls as C
            import QtQuick.Layouts
            import org.kde.kirigami as Kirigami
            C.ApplicationWindow {
                id: ui
                width: 900
                height: 600
                visible: true
                property real scale: 1
                property real tvSafe: 24
                property bool tv: true
                property bool remoteDigits: false
                property string controller: "TV remote"
                property string menuKey: "Menu"
                property string serverName: "Villa"
                property color panel: "black"
                property color tint: "gray"
                property color bg: "black"
                property color subtle: "gray"
                property color fg: "white"
                property color muted: "silver"
                property color accent: "blue"
                property color line: "gray"
                QtObject {
                    id: client
                    property bool bigscreen: true
                    signal prefs()
                }
                BannerEditor {}
            }
        """,
            QUrl.fromLocalFile(str(QML / "BannerTest.qml")),
        )
        self.assertTrue(engine.rootObjects())
        window = engine.rootObjects()[0]
        self.assertIsInstance(window, QQuickWindow)
        try:
            window.requestActivate()
            self.current_gif([0, 0, 1, 0.3333])
            sheet = window.findChild(QObject, "bannerEditor")
            frame = window.findChild(QQuickItem, "bannerFrame")
            self.wait(lambda: frame.hasActiveFocus() and frame.property("ready"))
            self.assertAlmostEqual(sheet.property("centerY"), 1 / 6, places=3)
            QTest.keyClick(window, Qt.Key_Plus)
            QTest.keyClick(window, Qt.Key_Up)
            self.assertGreater(sheet.property("zoom"), 1)
            self.assertGreater(sheet.property("centerY"), 1 / 6)
            if window.rendererInterface().graphicsApi() == QSGRendererInterface.Software:
                point = frame.mapToScene(QPointF(frame.width() / 2, frame.height() / 2)).toPoint()
                QTest.keyClick(window, Qt.Key_Up)
                QTest.keyClick(window, Qt.Key_Up)
                colors = set()
                for _ in range(10):
                    QTest.qWait(65)
                    colors.add(window.grabWindow().pixelColor(point).name())
                self.assertIn("#83d8ea", colors)
                self.assertIn("#ddb3ff", colors)
            QTest.keyClick(window, Qt.Key_Select)
            self.assertFalse(frame.hasActiveFocus())
            QTest.keyClick(window, Qt.Key_Escape)
            self.wait(lambda: not sheet.property("visible"))
            self.assertFalse(self.editor.draft)
            self.api.request.assert_not_called()
            self.editor.adjust()
            self.wait(lambda: frame.hasActiveFocus() and frame.property("ready"))
            QTest.keyClick(window, Qt.Key_Up)
            QMetaObject.invokeMethod(sheet, "submitted")
            req = self.api.request.call_args
            self.assertEqual(req.args[:2], ("PUT", BASE + "/me/banner/crop"))
            self.assertGreater(req.args[3]["crop"][1], 0)
            self.reply({"v": VERSION})
            self.wait(lambda: not sheet.property("visible"))
        finally:
            window.close()
            engine.deleteLater()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)
