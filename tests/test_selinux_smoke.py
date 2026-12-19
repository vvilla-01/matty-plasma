"""Protect the packaged smoke test's enforcement gate and private profile."""

import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from matty.selinux_smoke import _check_domain, _isolate


class SelinuxSmoke(unittest.TestCase):
    def test_domain_and_enforcement_required(self):
        domain = "unconfined_u:unconfined_r:matty_plasma_t:s0-s0:c0.c1023\0"
        with patch("os.getuid", return_value=1000), patch("os.geteuid", return_value=1000):
            for context, enforcing in (
                (domain.replace("matty_plasma_t", "unconfined_t"), "1"),
                ("", "1"),
                (domain, "0"),
            ):
                with (
                    self.subTest(context=context, enforcing=enforcing),
                    patch.object(Path, "read_text", side_effect=[context, enforcing]),
                    self.assertRaises(RuntimeError),
                ):
                    _check_domain()
            with patch.object(Path, "read_text", side_effect=[domain, "1\n"]), redirect_stdout(StringIO()):
                _check_domain()

    def test_no_root(self):
        with patch("os.geteuid", return_value=0), self.assertRaisesRegex(RuntimeError, "ordinary"):
            _check_domain()

    def test_private_profile(self):
        for platform in ("", "wayland", "xcb"):
            with (
                self.subTest(platform=platform),
                tempfile.TemporaryDirectory() as temp,
                patch.dict(
                    os.environ,
                    HOME="/personal",
                    QT_QPA_PLATFORM=platform,
                    XDG_RUNTIME_DIR="/run/user/1000",
                    WAYLAND_DISPLAY="wayland-7",
                    XAUTHORITY="/run/user/1000/xauth",
                    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/1000/bus",
                    GST_REGISTRY="/personal/.cache/matty-plasma/registry.bin",
                ),
            ):
                home = Path(temp)
                _isolate(home)
                self.assertEqual(Path.home(), home)
                for key in ("CONFIG_HOME", "CACHE_HOME", "DATA_HOME", "STATE_HOME", "RUNTIME_DIR"):
                    self.assertTrue(Path(os.environ["XDG_" + key]).is_relative_to(home))
                self.assertIn(temp, os.environ["DBUS_SESSION_BUS_ADDRESS"])
                self.assertTrue(Path(os.environ["GST_REGISTRY"]).is_relative_to(home))
                self.assertEqual(os.environ["GST_REGISTRY_1_0"], os.environ["GST_REGISTRY"])
                self.assertEqual(os.environ["QT_QPA_PLATFORM"], platform or "offscreen")
                if platform == "wayland":
                    self.assertEqual(os.environ["WAYLAND_DISPLAY"], "/run/user/1000/wayland-7")
                elif platform == "xcb":
                    self.assertEqual(os.environ["XAUTHORITY"], "/run/user/1000/xauth")
