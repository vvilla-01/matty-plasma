"""Exercise portal startup without contacting the user's D-Bus or desktop."""

import os
import unittest
from unittest.mock import Mock, call, patch

from matty.__main__ import _application, _start_desktop_portal, protect_session

DESKTOP = {
    "DBUS_SESSION_BUS_ADDRESS": "unix:path=/mock",
    "XDG_CURRENT_DESKTOP": "KDE",
    "WAYLAND_DISPLAY": "wayland-test",
    "QT_QPA_PLATFORM": "wayland",
}


class PortalStartup(unittest.TestCase):
    def test_cold_activation_precedes_qt_registration_and_restores_bus_timeout(self):
        events = []
        with (
            patch.dict(os.environ, DESKTOP, clear=True),
            patch("PySide6.QtDBus.QDBusConnection") as dbus,
            patch("PySide6.QtCore.QCoreApplication"),
            patch("PySide6.QtQuickControls2.QQuickStyle"),
            patch("PySide6.QtGui.QIcon"),
            patch("PySide6.QtWidgets.QApplication") as qt,
            patch("matty.__main__.application_icon"),
            patch("matty.__main__.disable_dumping", side_effect=lambda: events.append("protect")),
        ):
            interface = dbus.sessionBus.return_value.interface.return_value
            interface.timeout.return_value = -1
            interface.startService.side_effect = lambda name: events.append(name)
            app = Mock()
            app.platformName.return_value = "wayland"
            app.findChildren.return_value = []
            app.sendPostedEvents.side_effect = lambda *_: events.append("register")

            def start_qt(_):
                events.append("qt")
                self.assertEqual(interface.method_calls[-1], call.setTimeout(-1))
                return app

            qt.side_effect = start_qt
            self.assertIs(_application(), app)
            self.assertEqual(events, ["org.freedesktop.portal.Desktop", "qt", "register", "protect"])
            self.assertEqual(interface.setTimeout.call_count, 2)
            timeout = interface.setTimeout.call_args_list[0].args[0]
            self.assertTrue(0 < timeout < 500)

    def test_no_activation_for_headless_offline_or_disabled_portals(self):
        for overrides in (
            {"DBUS_SESSION_BUS_ADDRESS": ""},
            {"WAYLAND_DISPLAY": ""},
            {"QT_QPA_PLATFORM": "offscreen"},
            {"QT_NO_XDG_DESKTOP_PORTAL": "1"},
        ):
            with (
                self.subTest(overrides),
                patch.dict(os.environ, DESKTOP | overrides, clear=True),
                patch("PySide6.QtDBus.QDBusConnection") as dbus,
            ):
                self.assertIsNone(_start_desktop_portal())
                dbus.sessionBus.assert_not_called()

    def test_unavailable_bus_and_expired_budget_never_delay_protection_again(self):
        app = Mock()
        app.platformName.return_value = "xcb"
        app.findChildren.return_value = [Mock(isFinished=lambda: False)]
        x11 = {"DISPLAY": ":1", "WAYLAND_DISPLAY": "", "QT_QPA_PLATFORM": "xcb"}
        with (
            patch.dict(os.environ, DESKTOP | x11, clear=True),
            patch("PySide6.QtDBus.QDBusConnection") as dbus,
            patch("PySide6.QtCore.QTimer") as timer,
            patch("matty.__main__.disable_dumping") as protect,
        ):
            dbus.sessionBus.return_value.interface.return_value = None
            deadline = _start_desktop_portal()
            self.assertLessEqual(deadline.remainingTime(), 500)
            deadline.setRemainingTime(0)
            protect_session(app, deadline)
            app.sendPostedEvents.assert_called_once()
            timer.assert_not_called()
            protect.assert_called_once()
