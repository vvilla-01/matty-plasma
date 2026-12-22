"""The real session bus filter on a private bus, and the limit on session sockets."""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from matty import session_access

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "selinux"))
import bus  # noqa: E402

CLIENT = """
import sys
from gi.repository import Gio, GLib
sys.path.insert(0, {root!r})
from matty import session_access
session_access.HELPER = {helper!r}
real = Gio.DBusConnection.new_for_address_sync(
    __import__("os").environ["DBUS_SESSION_BUS_ADDRESS"], Gio.DBusConnectionFlags(9), None, None)
names = {names!r}
for name in names:
    Gio.bus_own_name_on_connection(real, name, Gio.BusNameOwnerFlags.NONE, None, None)
D = "org.freedesktop.DBus"
def call(bus, name, path, interface, method, signature="()", *values):
    try:
        return bus.call_sync(name, path, interface, method, GLib.Variant(signature, values),
                             None, Gio.DBusCallFlags.NO_AUTO_START, 2000, None).unpack()
    except GLib.Error as exc:
        return Gio.DBusError.get_remote_error(exc) or str(exc)
for name in names:
    call(real, D, "/", D, "NameHasOwner", "(s)", name)
assert session_access.filtered_bus()
ours = Gio.bus_get_sync(Gio.BusType.SESSION, None)
"""


@unittest.skipUnless(
    shutil.which("xdg-dbus-proxy") and shutil.which("dbus-run-session"), "xdg-dbus-proxy is not installed"
)
class FilteredBus(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.temp.chmod(0o700)
        self.helper = self.temp / "helper"
        self.helper.write_text(f"#!/bin/sh\nexec {sys.executable} -B {ROOT}/selinux/bus.py\n")
        self.helper.chmod(0o755)

    def run_client(self, code, names=()):
        script = CLIENT.format(root=str(ROOT), helper=str(self.helper), names=list(names)) + code
        result = subprocess.run(
            ["dbus-run-session", "--", sys.executable, "-B", "-c", script],
            env=os.environ | {"XDG_RUNTIME_DIR": str(self.temp)},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_only_listed_names_and_calls_are_reachable(self):
        self.run_client(
            """
hidden = ("org.freedesktop.systemd1", "org.freedesktop.Flatpak", "org.kde.KWin", "org.kde.krunner")
seen = call(ours, D, "/", D, "ListNames")[0]
assert not set(hidden) & set(seen), seen
for name in hidden:
    assert call(real, name, "/", "org.freedesktop.DBus.Peer", "Ping") == ()
    answer = call(ours, name, "/", "org.freedesktop.DBus.Peer", "Ping")
    assert answer in (D + ".Error.ServiceUnknown", D + ".Error.NameHasNoOwner"), (name, answer)
    assert call(ours, D, "/", D, "RequestName", "(su)", name, 0) != (1,)
answer = call(ours, D, "/", D, "UpdateActivationEnvironment", "(a{ss})", {"PATH": "/tmp"})
assert answer == "org.freedesktop.DBus.Error.AccessDenied", answer
assert call(ours, D, "/", D, "RequestName", "(su)", "ceo.villa.MattyPlasma", 4) == (1,)
assert call(real, D, "/", D, "NameHasOwner", "(s)", "ceo.villa.MattyPlasma") == (True,)
portal, desktop = "org.freedesktop.portal.", "/org/freedesktop/portal/desktop"
for method in ("ScreenCast.CreateSession", "RemoteDesktop.CreateSession", "OpenURI.OpenFile"):
    answer = call(ours, portal + "Desktop", desktop, portal + method.split(".")[0], method.split(".")[1])
    assert answer == "org.freedesktop.DBus.Error.AccessDenied", (method, answer)
""",
            (
                "org.freedesktop.systemd1",
                "org.freedesktop.Flatpak",
                "org.kde.KWin",
                "org.kde.krunner",
                "org.freedesktop.portal.Desktop",
            ),
        )

    def test_filter_ends_with_the_application_and_cleans_up_after_a_crash(self):
        self.run_client("pass")
        folder = self.temp / session_access.FOLDER
        old = folder / "1-2"
        with socket.socket(socket.AF_UNIX) as crashed:
            crashed.bind(str(old))
        self.run_client("pass")
        self.assertFalse(old.exists())
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)

    def test_addresses_and_folders_from_elsewhere_are_refused(self):
        for address in (
            "unixexec:path=/bin/sh",
            "tcp:host=x,port=1",
            "unix:path=/a b",
            "unix:path=/a;tcp:",
            "",
        ):
            self.assertFalse(bus.valid(address))
        self.assertTrue(bus.valid("unix:path=/run/user/1000/bus,guid=0123abcd"))
        self.temp.chmod(0o777)
        with self.assertRaises(ValueError):
            bus.folder(str(self.temp))
        self.temp.chmod(0o700)
        (self.temp / "elsewhere").mkdir()
        (self.temp / session_access.FOLDER).symlink_to("elsewhere")
        with self.assertRaises(ValueError):
            bus.folder(str(self.temp))


class Restrict(unittest.TestCase):
    def test_a_missing_filter_never_leaves_the_real_bus(self):
        env = {
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1/bus",
            "AT_SPI_BUS_ADDRESS": "unix:path=/x",
        }
        with (
            patch.dict(os.environ, env),
            patch.object(session_access, "HELPER", "/nonexistent"),
            patch.object(session_access, "_name_programs") as namer,
            patch.object(
                session_access, "limit_sockets", side_effect=lambda _: namer.assert_called_once()
            ) as limit,
            patch("builtins.print"),
        ):
            session_access.restrict()
            self.assertEqual(os.environ["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/run/matty-plasma-no-bus")
            self.assertNotIn("AT_SPI_BUS_ADDRESS", os.environ)
            limit.assert_called_once()

    def test_links_go_through_the_portal_only_with_the_filter(self):
        with session_access.portal_links():
            self.assertNotIn("SNAP", os.environ)
        with patch.object(session_access, "_running", 3):
            with session_access.portal_links():
                self.assertIn("SNAP", os.environ)
            self.assertNotIn("SNAP", os.environ)

    def test_a_separate_process_names_programs(self):
        code = f"""
import os, sys
sys.path.insert(0, {str(ROOT)!r})
from matty import session_access
session_access._name_programs()
me = os.readlink("/proc/self/exe")
assert session_access.program(os.getpid()) == me
try:
    session_access.program(2**30)
except PermissionError:
    pass
else:
    sys.exit("named a missing process")
session_access._namer.send(b"1")  # An answer nobody waited for.
assert session_access.program(os.getpid()) == me
"""
        subprocess.run([sys.executable, "-B", "-c", code], check=True, timeout=20)

    def test_other_session_sockets_are_out_of_reach(self):
        with tempfile.TemporaryDirectory() as temp:
            for name in ("allowed", "other"):
                listener = socket.socket(socket.AF_UNIX)
                self.addCleanup(listener.close)
                listener.bind(f"{temp}/{name}")
                listener.listen()
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    f"""
import socket, sys
sys.path.insert(0, {str(ROOT)!r})
from matty.confine import limit_sockets
if not limit_sockets([{temp + "/allowed"!r}, "/nonexistent"]):
    sys.exit(77)
socket.socket(socket.AF_UNIX).connect({temp + "/allowed"!r})
own = socket.socket(socket.AF_UNIX)
own.bind({temp + "/own"!r})
own.listen()
socket.socket(socket.AF_UNIX).connect({temp + "/own"!r})
try:
    socket.socket(socket.AF_UNIX).connect({temp + "/other"!r})
except PermissionError:
    sys.exit(0)
sys.exit(1)
""",
                ],
                timeout=20,
            )
        if result.returncode == 77:
            self.skipTest("This kernel cannot limit sockets with a path")
        self.assertEqual(result.returncode, 0)
