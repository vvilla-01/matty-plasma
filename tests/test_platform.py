"""Desktop identity and Fedora Plasma session detection without a running compositor."""

import os
import unittest
from configparser import ConfigParser
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from matty.command_line import arguments
from matty.desktop import APP_ID, application_icon, bigscreen_mode
from matty.linked_accounts import SCHEME

ROOT = Path(__file__).resolve().parents[1]


class PlatformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_bigscreen_auto(self):
        for key, value in [
            ("PLASMA_PLATFORM", "mediacenter"),
            ("QT_FILE_SELECTORS", "desktop,mediacenter"),
            ("PLASMA_DEFAULT_SHELL", "org.kde.plasma.bigscreen"),
            ("DESKTOP_SESSION", "/usr/share/wayland-sessions/plasma-bigscreen-wayland.desktop"),
            ("XDG_SESSION_DESKTOP", "plasma-bigscreen"),
            ("XDG_CURRENT_DESKTOP", "KDE:Plasma-Bigscreen"),
        ]:
            with self.subTest(key=key):
                self.assertTrue(bigscreen_mode("Auto", {key: value}))
                self.assertFalse(bigscreen_mode("Desktop", {key: value}))

    def test_plasma_desktop_and_fallback(self):
        for env in (
            {},
            {"DESKTOP_SESSION": "/usr/share/wayland-sessions/plasma.desktop", "XDG_CURRENT_DESKTOP": "KDE"},
            {"KWIN_IM_SHOW_ALWAYS": "1", "XDG_SESSION_TYPE": "wayland"},
            {"PLASMA_PLATFORM": "desktop", "DESKTOP_SESSION": "notbigscreen"},
        ):
            self.assertFalse(bigscreen_mode("Auto", env))
            self.assertTrue(bigscreen_mode("Bigscreen", env))

    def test_launcher_icon_and_wmclass_match(self):
        desktop = ConfigParser(interpolation=None)
        desktop.read(ROOT / f"data/{APP_ID}.desktop")
        for key in ("Icon", "StartupWMClass"):
            self.assertEqual(desktop["Desktop Entry"][key], APP_ID)
        for size in (16, 22, 24, 32, 48, 64, 96, 128, 256, 512):
            icon = QImage(str(ROOT / f"data/icons/{size}.png"))
            self.assertEqual((icon.width(), icon.height()), (size, size))
            self.assertFalse(application_icon().pixmap(size).isNull())
            self.assertEqual(icon.pixelColor(0, 0).alpha(), 0)
            self.assertGreater(icon.pixelColor(size // 2, size // 2).alpha(), 0)

    def test_the_browser_starts_matty_at_the_end_of_a_sign_in(self):
        entry = ConfigParser(interpolation=None)
        entry.optionxform = str
        entry.read(ROOT / f"data/{APP_ID}.Linked.desktop")
        entry = entry["Desktop Entry"]
        self.assertEqual(entry["MimeType"], f"x-scheme-handler/{SCHEME};")
        self.assertEqual((entry["Exec"], entry["NoDisplay"]), ("matty-plasma --linked %u", "true"))
        self.assertEqual(entry["Icon"], APP_ID)
        # Plasma finds a window's entry by this line first. With it here too, the taskbar
        # could take this entry for Matty's window, and starting it from there does nothing.
        self.assertNotIn("StartupWMClass", entry)
        link = f"{SCHEME}:/steam?state=a"
        with patch("sys.argv", ["matty-plasma", "--linked", link]):
            self.assertEqual(arguments().linked, link)
        for words in (["--linked"], ["--linked", link, "--demo"], ["--linked", link, "--share-text", "a"]):
            with patch("sys.argv", ["matty-plasma", *words]), patch("sys.stderr", StringIO()):
                self.assertRaises(SystemExit, arguments)
