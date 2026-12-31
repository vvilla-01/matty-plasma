"""OLED protection moves, dims and covers the picture without costing the user a key press."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import (
    QGuiApplication,
    QImage,
    QInputMethodEvent,
    QMouseEvent,
    QPointingDevice,
    QWheelEvent,
    QWindow,
)
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.burn_in import DIMMED, REACH, RESTING, BurnIn, orbit
from matty.config import Config


def move(win, pos):
    pos = QPointF(pos)
    event = QMouseEvent(
        QEvent.MouseMove, pos, win.mapToGlobal(pos), Qt.NoButton, Qt.NoButton, Qt.NoModifier
    )
    QCoreApplication.sendEvent(win, event)


def turn(win, pos, steps=1):
    event = QWheelEvent(
        pos,
        win.mapToGlobal(pos),
        QPoint(),
        QPoint(0, 120 * steps),
        Qt.NoButton,
        Qt.NoModifier,
        Qt.NoScrollPhase,
        False,
    )
    QCoreApplication.sendEvent(win, event)


def middle(item):
    return item.mapToScene(item.boundingRect().center()).toPoint()


def brightness(win):
    picture = win.grabWindow().convertToFormat(QImage.Format_Grayscale8)
    size = picture.size()
    samples = [
        picture.pixelColor(x, y).red()
        for x in range(0, size.width(), 9)
        for y in range(0, size.height(), 9)
    ]
    return sum(samples) / len(samples)


class Seen(QObject):
    """Stands in for the controls behind the filter."""

    def __init__(self, parent):
        super().__init__(parent)
        self.kinds = []

    def eventFilter(self, _, event):
        if event.type() in (
            QEvent.KeyPress,
            QEvent.KeyRelease,
            QEvent.MouseButtonPress,
            QEvent.MouseButtonRelease,
            QEvent.TouchBegin,
            QEvent.TouchEnd,
            QEvent.Wheel,
        ):
            self.kinds.append(event.type())
        return False


class TimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = QWindow()
        self.addCleanup(self.window.deleteLater)
        self.seen = Seen(self.window)
        self.window.installEventFilter(self.seen)
        self.held = Qt.Key_F8
        self.guard = BurnIn(self.window, passes=lambda key: key == self.held)
        self.guard._dim.setInterval(40)
        self.guard._rest.setInterval(40)
        self.guard.watch(self.window)
        self.addCleanup(self.guard.close)
        self.guard.rests = True
        self.guard.on = True

    def rest(self):
        self.guard._enter(DIMMED)
        self.guard._enter(RESTING)
        self.assertTrue(self.guard.resting)
        self.seen.kinds.clear()

    def test_orbit_spends_equal_time_everywhere(self):
        path = orbit()
        side = range(-REACH, REACH + 1)
        self.assertEqual(path[0], (0, 0))
        self.assertEqual(sorted(path), [(x, y) for x in side for y in side])
        for (ax, ay), (bx, by) in zip(path, path[1:]):
            self.assertEqual(abs(ax - bx) + abs(ay - by), 1)

        visited = []
        for _ in range(2 * len(path)):
            visited.append((self.guard.x, self.guard.y))
            self.guard.step()
        self.assertEqual(visited[: len(path)], path)
        self.assertEqual(visited[len(path) : -1], path[-2::-1])

    def test_dims_then_rests_only_on_a_tv(self):
        QTest.qWait(20)
        self.assertFalse(self.guard.dimmed)
        QTest.qWait(45)
        self.assertTrue(self.guard.dimmed)
        QTest.qWait(80)
        self.assertTrue(self.guard.resting)
        self.guard.rests = False
        self.assertFalse(self.guard.dimmed)
        QTest.qWait(160)
        self.assertTrue(self.guard.dimmed)
        self.assertFalse(self.guard.resting)

    def test_a_video_keeps_the_picture_bright(self):
        self.guard.busy = True
        QTest.qWait(120)
        self.assertFalse(self.guard.dimmed)
        # The countdown starts over when it ends.
        self.guard.busy = False
        self.assertFalse(self.guard.dimmed)
        QTest.qWait(80)
        self.assertTrue(self.guard.dimmed)
        self.guard.busy = True
        self.assertFalse(self.guard.dimmed)

    def test_turning_it_off_restores_the_picture(self):
        self.guard.step()
        self.assertNotEqual((self.guard.x, self.guard.y), (0, 0))
        self.rest()
        self.guard.on = False
        self.assertEqual((self.guard.x, self.guard.y), (0, 0))
        self.assertFalse(self.guard.dimmed)
        QTest.qWait(100)
        self.assertFalse(self.guard.dimmed)
        self.assertFalse(self.guard._orbit.isActive())

    def test_first_key_only_wakes_a_covered_screen(self):
        self.rest()
        QTest.keyPress(self.window, Qt.Key_Select)
        self.assertFalse(self.guard.dimmed)
        QTest.keyRelease(self.window, Qt.Key_Select)
        self.assertEqual(self.seen.kinds, [])
        QTest.keyClick(self.window, Qt.Key_Select)
        self.assertEqual(self.seen.kinds, [QEvent.KeyPress, QEvent.KeyRelease])

    def test_a_key_works_on_a_dimmed_screen(self):
        self.guard._enter(DIMMED)
        QTest.keyClick(self.window, Qt.Key_Select)
        self.assertFalse(self.guard.dimmed)
        self.assertEqual(self.seen.kinds, [QEvent.KeyPress, QEvent.KeyRelease])

    def test_talk_and_sound_keys_reach_a_covered_screen(self):
        for key in (Qt.Key_F8, Qt.Key_MediaTogglePlayPause):
            self.rest()
            QTest.keyClick(self.window, key)
            self.assertFalse(self.guard.dimmed)
            self.assertEqual(self.seen.kinds, [QEvent.KeyPress, QEvent.KeyRelease])
        self.held = None
        self.rest()
        QTest.keyClick(self.window, Qt.Key_F8)
        self.assertEqual(self.seen.kinds, [])

    def test_focus_loss_forgets_a_held_key(self):
        self.rest()
        QTest.keyPress(self.window, Qt.Key_Select)
        QCoreApplication.sendEvent(self.window, QEvent(QEvent.WindowDeactivate))
        QTest.keyPress(self.window, Qt.Key_Select)
        self.assertEqual(self.seen.kinds, [QEvent.KeyPress])

    def test_pointer_jitter_does_not_wake(self):
        self.guard._dim.setInterval(10_000)
        self.guard._enter(DIMMED)
        for x in (200, 201, 199, 200):
            move(self.window, QPointF(x, 100))
        self.assertTrue(self.guard.dimmed)
        move(self.window, QPointF(206, 100))
        self.assertFalse(self.guard.dimmed)

    def test_first_click_only_wakes_a_covered_screen(self):
        self.rest()
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, QPointF(20, 20).toPoint())
        self.assertFalse(self.guard.dimmed)
        self.assertEqual(self.seen.kinds, [])
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, QPointF(20, 20).toPoint())
        self.assertEqual(self.seen.kinds, [QEvent.MouseButtonPress, QEvent.MouseButtonRelease])

    def test_first_touch_only_wakes_a_covered_screen(self):
        device = QTest.createTouchDevice()
        self.assertIsInstance(device, QPointingDevice)
        for expected in ([], [QEvent.TouchBegin, QEvent.TouchEnd]):
            if not expected:
                self.rest()
            point = QPointF(20, 20).toPoint()
            QTest.touchEvent(self.window, device).press(0, point, self.window).commit()
            QTest.touchEvent(self.window, device).release(0, point, self.window).commit()
            self.assertFalse(self.guard.dimmed)
            touched = [k for k in self.seen.kinds if k in (QEvent.TouchBegin, QEvent.TouchEnd)]
            self.assertEqual(touched, expected)


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home))

    def run_window(self, mode, check):
        def probe(win, client):
            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            QTest.qWait(300)
            self.win = win
            self.guard = QQmlEngine.contextForObject(win).contextProperty("burnIn")
            check(win, client, self.guard)

        self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)

    def qml(self, code):
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), self.win, code)
        value, _ = expr.evaluate()
        self.assertFalse(expr.hasError(), expr.error().toString())
        return value

    def rest(self, guard):
        guard._enter(DIMMED)
        guard._enter(RESTING)
        self.assertTrue(guard.resting)

    def test_covers_dialogs_too(self):
        def check(win, client, guard):
            client.setting("theme", "OLED")
            self.qml("settings()")
            QTest.qWait(1000)  # The shade behind the dialog fades in too.
            bright = brightness(win)
            guard._enter(DIMMED)
            QTest.qWait(1100)
            self.assertAlmostEqual(brightness(win) / bright, 0.5, delta=0.06)
            self.assertIsNone(QGuiApplication.overrideCursor())
            guard._enter(RESTING)
            QTest.qWait(1100)
            self.assertLess(brightness(win), 1)
            self.assertEqual(QGuiApplication.overrideCursor().shape(), Qt.BlankCursor)
            guard.wake()
            QTest.qWait(50)
            self.assertAlmostEqual(brightness(win) / bright, 1, delta=0.02)
            self.assertIsNone(QGuiApplication.overrideCursor())

        for mode in ("Bigscreen", "Desktop"):
            with self.subTest(mode):
                self.run_window(mode, check)

    def test_shortcuts_wake(self):
        # A matched shortcut takes the key before any key press is sent.
        def check(win, client, guard):
            client.setting("theme", "OLED")
            self.qml("showPlugin()")
            QTest.qWait(200)
            guard._enter(DIMMED)
            QTest.keyClick(win, Qt.Key_Escape)
            self.assertFalse(win.property("showingPlugin"))
            self.assertFalse(guard.dimmed)

        self.run_window("Desktop", check)

    def test_call_status_leaves_out_names(self):
        def check(win, client, guard):
            client.setting("theme", "OLED")
            line = win.findChild(QObject, "burnInCall")
            self.assertEqual(line.property("text"), "")
            mumble = QQmlEngine.contextForObject(win).contextProperty("mumble")
            mumble._resuming = True
            mumble.destination = {"name": "Private room"}
            mumble.changed.emit()
            mumble.rosterChanged.emit()
            self.assertIn("Private room", win.findChild(QObject, "callState").property("text"))
            self.assertEqual(line.property("text"), "Mic off")
            mumble._resuming = False
            mumble.destination = None
            mumble.changed.emit()
            self.assertEqual(line.property("text"), "")

        self.run_window("Bigscreen", check)

    def test_full_screen_playback(self):
        def check(win, client, guard):
            client.setting("theme", "OLED")
            player = client.plugin.player
            player._active = player._ready = True
            player.changed.emit()
            self.qml("playback.expand()")
            QTest.qWait(200)
            self.assertTrue(guard.busy)

            # The next step must not look like a hand on the mouse.
            move(win, QPointF(600, 300))
            move(win, QPointF(640, 300))
            self.qml("playback.hideControls()")
            self.assertFalse(self.qml("playback.chrome"))
            for _ in range(3):
                guard.step()
                QTest.qWait(80)
            self.assertFalse(self.qml("playback.chrome"))
            move(win, QPointF(660, 300))
            self.assertTrue(self.qml("playback.chrome"))

            player._paused = True
            player.changed.emit()
            self.assertFalse(guard.busy)
            player._paused = False
            player.handle = "a"
            player.changed.emit()
            self.assertTrue(guard.busy)
            snapshot = client.plugin._snapshot
            for paused in (True, False):
                streams = [dict(row, paused=paused) for row in snapshot["streams"]]
                client.plugin._update(dict(snapshot, streams=streams))
                self.assertEqual(guard.busy, not paused)
            player.stop()
            self.assertFalse(guard.busy)

        self.run_window("Desktop", check)

    def test_follows_the_oled_theme(self):
        def check(win, client, guard):
            option = win.findChild(QObject, "option_burnInProtection")
            for theme in ("System", "Light", "Dim"):
                client.setting("theme", theme)
                self.qml("settings()")
                self.assertFalse(option.property("visible"), theme)
                self.assertFalse(guard.on, theme)
            client.setting("theme", "OLED")
            self.assertTrue(option.property("visible"))
            self.assertTrue(option.property("checked"))
            self.assertTrue(guard.on)
            self.assertFalse(guard.rests)
            soft = win.property("fg")
            client.setting("burnInProtection", False)
            self.assertFalse(guard.on)
            self.assertGreater(win.property("fg").lightness(), soft.lightness())
            client.setting("burnInProtection", True)
            win.showMinimized()
            self.assertFalse(guard.on)
            win.showNormal()
            self.assertTrue(guard.on)

        self.run_window("Desktop", check)

    def test_shifted_page_and_popups_stay_aligned_and_clickable(self):
        def check(win, client, guard):
            client.setting("theme", "OLED")
            search = win.findChild(QObject, "sidebarSearch")
            # Let the sidebar finish sliding in.
            QTest.qWait(400)
            before = middle(search)
            origin = self.qml("contentItem.mapToItem(null,0,0)")
            for _ in range(8):
                guard.step()
            QTest.qWait(50)
            self.assertNotEqual((guard.x, guard.y), (0, 0))
            shift = QPointF(guard.x, guard.y)
            self.assertEqual(QPointF(middle(search) - before), shift)
            self.assertEqual(self.qml("contentItem.mapToItem(null,0,0)") - origin, shift)
            self.assertEqual(self.qml("C.Overlay.overlay.mapToItem(null,0,0)"), shift)
            QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, middle(search))
            QTest.qWait(200)
            self.assertTrue(self.qml("finder.visible"))

        self.run_window("Desktop", check)

    def test_wheel_reaches_an_open_dialog(self):
        # Qt drops the wheel when another item covers a modal dialog.
        def check(win, client, guard):
            self.qml(
                """Qt.createQmlObject(`import QtQuick; import QtQuick.Controls as C
                C.Popup {
                    objectName: "dialog"; parent: C.Overlay.overlay; modal: true; visible: true
                    width: 400; height: 300; property real turned: 0
                    contentItem: Item { WheelHandler {
                        target: null
                        acceptedDevices: PointerDevice.AllDevices
                        onWheel: event => turned += event.angleDelta.y
                    } }
                }`, ui, "Dialog").visible"""
            )
            QTest.qWait(250)
            for theme in ("OLED", "Dim"):
                client.setting("theme", theme)
                QTest.qWait(50)
                turn(win, QPointF(200, 150))
            dialog = win.findChild(QObject, "dialog")
            self.assertEqual(dialog.property("turned"), 240)
            # Also at the step that ends the dimming.
            client.setting("theme", "OLED")
            guard._enter(DIMMED)
            QTest.qWait(50)
            turn(win, QPointF(200, 150))
            self.assertEqual(dialog.property("turned"), 360)
            self.assertFalse(guard.dimmed)

        self.run_window("Desktop", check)

    def test_tv_rest_screen(self):
        def check(win, client, guard):
            client.setting("theme", "OLED")
            self.assertTrue(guard.rests)
            self.rest(guard)
            QTest.qWait(1400)
            rest = win.findChild(QObject, "burnInRest")
            card = win.findChild(QObject, "burnInCard")
            self.assertEqual(rest.property("opacity"), 1)
            self.assertGreaterEqual(card.x(), 0)
            self.assertLessEqual(card.x() + card.width(), win.width())
            self.assertLessEqual(card.y() + card.height(), win.height())
            self.assertIn("2 unread", win.findChild(QObject, "burnInUnread").property("text"))

            # OK would open the conversation. Behind the rest screen it only wakes.
            focus = win.activeFocusItem()
            self.assertEqual(focus.objectName(), "homeResume")
            QTest.keyClick(win, Qt.Key_Select)
            QTest.qWait(50)
            self.assertFalse(rest.property("visible"))
            self.assertIs(win.activeFocusItem(), focus)
            self.assertTrue(win.property("tvLanding"))
            # Neither does Back offer to quit, though it is a window shortcut.
            self.rest(guard)
            QTest.keyClick(win, Qt.Key_Escape)
            QTest.qWait(50)
            self.assertFalse(self.qml("quitTv.visible"))
            QTest.keyClick(win, Qt.Key_Select)
            QTest.qWait(300)
            self.assertFalse(win.property("tvLanding"))

        self.run_window("Bigscreen", check)

    def test_rest_screen_stops_read_receipts(self):
        def check(win, client, guard):
            client.setting("theme", "OLED")
            self.qml("resumeChat()")
            QTest.qWait(300)
            self.assertTrue(self.qml("chat.readingChat"))
            guard._enter(DIMMED)
            self.assertTrue(self.qml("chat.readingChat"))
            guard._enter(RESTING)
            self.assertFalse(self.qml("chat.readingChat"))
            guard.wake()
            self.assertTrue(self.qml("chat.readingChat"))

        self.run_window("Bigscreen", check)

    def test_typing_without_keys_wakes(self):
        def check(win, client, guard):
            client.setting("theme", "OLED")
            self.qml("chat.remoteWrite()")
            composer = win.activeFocusItem()
            self.assertEqual(composer.objectName(), "composer")
            guard._enter(DIMMED)
            composer.setProperty("text", "from an on-screen keyboard")
            self.assertFalse(guard.dimmed)
            guard._enter(DIMMED)
            QCoreApplication.sendEvent(composer, QInputMethodEvent("に", []))
            self.assertEqual(composer.property("preeditText"), "に")
            self.assertFalse(guard.dimmed)

        self.run_window("Desktop", check)


class SettingTests(unittest.TestCase):
    def test_default_and_saved_choice(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, XDG_CONFIG_HOME=home):
            config = Config()
            self.assertTrue(config.settings["burnInProtection"])
            config.settings["burnInProtection"] = False
            config.save()
            self.assertTrue(Path(home, "matty-plasma/settings.json").is_file())
            self.assertFalse(Config().settings["burnInProtection"])


if __name__ == "__main__":
    unittest.main()
