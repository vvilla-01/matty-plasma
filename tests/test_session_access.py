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
from matty.private_sockets import folder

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
os_environ = __import__("os").environ
login = os_environ["DBUS_SYSTEM_BUS_ADDRESS"] = os_environ["DBUS_SESSION_BUS_ADDRESS"]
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

START = """
import os
import subprocess
import sys
sys.path.insert(0, {root!r})
login = dict(os.environ)
from matty import session_access
session_access.HELPER = {helper!r}
session_access.SOUND = {sound!r}
session_access.restrict()
assert os.environ["PULSE_SERVER"].startswith("unix:" + os.environ["XDG_RUNTIME_DIR"] + "/matty-plasma-sound/")
from PySide6.QtCore import QTimer
from PySide6.QtQuick import QQuickWindow
from PySide6.QtWidgets import QApplication
from matty import __main__ as start
if "--second" in sys.argv:
    sys.argv.remove("--second")
    sys.exit(start.main())
real = QApplication.exec
def run(*_):
    app = QApplication.instance()
    window = next(w for w in app.topLevelWindows() if isinstance(w, QQuickWindow))
    second = subprocess.Popen([sys.executable, "-B", *sys.orig_argv[2:], "--second"], env=login)
    def check():
        if window.isVisible() and second.poll() is not None:
            print("window opened, second start", second.returncode, flush=True)
            timer.stop()
            app.quit()
    timer = QTimer(interval=100)
    timer.timeout.connect(check)
    timer.start()
    return real()
QApplication.exec = run
sys.exit(start.main())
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
        self.sound = self.temp / "sound"
        self.sound.write_text(f"#!/bin/sh\nexec {sys.executable} -IB {ROOT}/matty/sound_filter.py\n")
        self.sound.chmod(0o755)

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
hidden = [name for name in names if name != "org.freedesktop.portal.Desktop"]
seen = call(ours, D, "/", D, "ListNames")[0]
assert not set(hidden) & set(seen), seen
for name in hidden:
    assert call(real, name, "/", "org.freedesktop.DBus.Peer", "Ping") == ()
    answer = call(ours, name, "/", "org.freedesktop.DBus.Peer", "Ping")
    assert answer in (D + ".Error.ServiceUnknown", D + ".Error.NameHasNoOwner"), (name, answer)
    assert call(ours, D, "/", D, "RequestName", "(su)", name, 0) != (1,)
answer = call(ours, D, "/", D, "UpdateActivationEnvironment", "(a{ss})", {"PATH": "/tmp"})
assert answer == "org.freedesktop.DBus.Error.AccessDenied", answer
for name in ("ceo.villa.MattyPlasma", "ceo.villa.MattyPlasma.Other"):
    assert call(ours, D, "/", D, "RequestName", "(su)", name, 4) != (1,), name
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
                # Each of these gives out every entry of an open wallet.
                "org.freedesktop.secrets",
                "org.kde.secretservicecompat",
                "org.kde.kwalletd5",
                "org.kde.kwalletd6",
                "org.gnome.keyring",
                "org.freedesktop.portal.Desktop",
            ),
        )

    def test_a_program_behind_an_allowed_name_shows_only_that_part(self):
        # Plasma's shell shows the notifications. It also runs any script given to it.
        objects = [(name.replace("*", "Test"), *rest) for name, *rest in bus.OBJECTS]
        self.run_client(
            f"objects = {objects!r}"
            """
seen = []
ours.signal_subscribe(None, None, None, None, None, 0, lambda _, sender, *what: seen.append(what[:3]))
standard = "org.freedesktop.DBus."
def missing(answer):  # From the program itself, which has no objects here.
    return answer in (D + ".Error.UnknownMethod", D + ".Error.UnknownObject")
for name, interface, path in objects:
    for other in (
        ("/PlasmaShell", "org.kde.PlasmaShell", "evaluateScript"),
        ("/kded", "org.kde.kded6", "loadModule"),
        ("/", standard + "Introspectable", "Introspect"),
        ("/", interface, "Any"),
        (path, "org.kde.Other", "Any"),
        (path + "/other", interface, "Any"),
    ):
        assert missing(call(real, name, *other)) or "Introspect" in other
        answer = call(ours, name, *other)
        assert answer == D + ".Error.AccessDenied", (name, other, answer)
    for part in (interface, standard + "Properties"):
        answer = call(ours, name, path, part, "GetAll")
        assert missing(answer), (name, part, answer)
    assert "<node" in call(ours, name, path, standard + "Introspectable", "Introspect")[0]
    for where in (path, "/elsewhere"):
        real.emit_signal(None, where, interface, "Changed", None)
    real.emit_signal(ours.get_unique_name(), path, interface, "OnlyForMatty", None)
# The same programs call the application back, for its tray icon and its call controls.
item = f"org.kde.StatusNotifierItem-{__import__('os').getpid()}-1"
assert call(ours, D, "/", D, "RequestName", "(su)", item, 4) == (1,)
loop = GLib.MainLoop()
def answered(bus, result):
    assert bus.call_finish(result).unpack() == ()
    loop.quit()
GLib.timeout_add_seconds(10, sys.exit, "not called back")
real.call(item, "/", standard + "Peer", "Ping", None, None, 0, 5000, None, answered)
loop.run()
expected = {(path, interface, signal) for _, interface, path in objects for signal in ("Changed", "OnlyForMatty")}
assert {what for what in seen if what[1] != D} == expected, seen
""",
            [name for name, *_ in objects],
        )

    def test_every_name_the_application_claims_is_allowed(self):
        # Through the code that claims them, so that neither side can change alone.
        self.run_client(
            """
import os
from unittest.mock import Mock
from PySide6.QtCore import QCoreApplication
from matty import lock_controls, push_bus, share
app = QCoreApplication([])
def owned(name):
    return call(real, D, "/", D, "NameHasOwner", "(s)", name) == (True,)
from matty.selinux_smoke import _names
_names(os.environ["DBUS_SESSION_BUS_ADDRESS"])
service = share.Share()
assert service.start() is None and service._bus and owned(share.SERVICE)
push = push_bus.Connector(Mock())
row = lock_controls.MediaRow(push.bus, Mock(), 1)
push.daemon("ListNames")  # Both names were requested before this answer.
assert owned(push_bus.SERVICE)
assert owned(f"org.mpris.MediaPlayer2.MattyCall.instance{os.getpid()}_1")
for number in range(1, 5):
    name = f"org.kde.StatusNotifierItem-{os.getpid()}-{number}"
    assert call(ours, D, "/", D, "RequestName", "(su)", name, 4) == (1,), name
"""
        )

    def test_keys_for_sounds(self):
        # The answers and each press come as signals to Matty alone.
        self.run_client(
            f"""
import json, os, subprocess, time
sys.path.insert(0, {str(ROOT / "tests")!r})
from PySide6.QtWidgets import QApplication
from matty import shortcuts
from test_shortcuts import Desk
shortcuts._named = lambda: True
app = QApplication([])
portal = subprocess.Popen(
    [sys.executable, "-B", {str(ROOT / "tests/fake_shortcuts.py")!r}, "{{}}"],
    env=os_environ | dict(DBUS_SESSION_BUS_ADDRESS=login), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
def until(done):
    end = time.monotonic() + 8
    while not done():
        assert time.monotonic() < end and not keys.trouble, keys.trouble
        app.processEvents()
        time.sleep(0.005)
def person(*does):
    print(json.dumps(does), file=portal.stdin, flush=True)
try:
    assert "ready" in portal.stdout.readline()
    desk = Desk()
    keys = shortcuts.Shortcuts(desk)
    board = desk._active.plugin.soundboard
    desk.board(desk._active, offered=True)
    until(lambda: keys.offered)
    keys.assign("horn", "Horn")
    until(lambda: keys._busy)
    while "dialog" not in portal.stdout.readline():
        pass
    person("choose", "Meta+1")
    until(lambda: keys.keys == {{"horn": "Meta+1"}})
    person("press", keys._here() + "horn")
    until(lambda: board.played)
    keys.configure()
    while "settings" not in (line := portal.stdout.readline()):
        assert line
    # With the last one, Matty could take the name of another program, and its keys.
    for method in ("portal.ScreenCast.CreateSession", "portal.GlobalShortcuts.Other", "host.portal.Registry.Register"):
        part, _, method = method.rpartition(".")
        answer = call(ours, "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                      "org.freedesktop." + part, method)
        assert answer == D + ".Error.AccessDenied", answer
    keys.close()
finally:
    portal.kill()
    portal.communicate()
"""
        )

    def start(self, *args):
        """Everything the launcher does, up to the first window. Then start Matty a second time."""
        script = self.temp / "start.py"
        script.write_text(START.format(root=str(ROOT), helper=str(self.helper), sound=str(self.sound)))
        home = self.temp / "home"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "DBUS_", "WAYLAND_"))}
        env.update(
            HOME=str(home),
            XDG_RUNTIME_DIR=str(self.temp),
            QT_QPA_PLATFORM="offscreen",
            QT_QUICK_BACKEND="software",
        )
        return subprocess.run(
            ["dbus-run-session", "--", sys.executable, "-B", str(script), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_a_normal_start_opens_the_window(self):
        for layout in ("--desktop", "--bigscreen"):
            with self.subTest(layout=layout):
                result = self.start(layout)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("window opened, second start 0", result.stdout)
                self.assertNotIn("launch service", result.stderr)

    def test_the_installed_self_test_notices_a_refused_name(self):
        self.run_client(
            """
import os
from unittest.mock import patch
from matty import selinux_smoke, share
with patch.object(share, "SERVICE", "ceo.villa.MattyPlasma.Other"):
    try:
        selinux_smoke._names(os.environ["DBUS_SESSION_BUS_ADDRESS"])
    except RuntimeError as exc:
        assert "filter refuses" in str(exc)
    else:
        raise AssertionError
"""
        )

    def test_the_installed_self_test_notices_a_wallet_within_reach(self):
        self.helper.write_text(
            f"#!/bin/sh\nexec {sys.executable} -B -c '"
            f'import sys; sys.path.insert(0, "{ROOT}/selinux"); import bus; '
            'full = bus.rules; bus.rules = lambda pid: [*full(pid), "--talk=org.freedesktop.secrets"]; '
            "sys.exit(bus.main())'\n"
        )
        self.run_client(
            """
import os
from matty import selinux_smoke
# Answer in another thread, because the self-test waits in this one.
from threading import Thread
Thread(target=GLib.MainLoop().run, daemon=True).start()
try:
    selinux_smoke._names(os.environ["DBUS_SESSION_BUS_ADDRESS"])
except RuntimeError as exc:
    assert "whole wallet" in str(exc), exc
else:
    raise AssertionError
""",
            ["org.freedesktop.secrets"],
        )

    def test_a_refused_name_does_not_keep_the_window_closed(self):
        # As in 0.38.0, whose filter had the wrong name.
        self.helper.write_text(
            f"#!/bin/sh\nexec {sys.executable} -B -c '"
            f'import sys; sys.path.insert(0, "{ROOT}/selinux"); import bus; '
            'full = bus.rules; bus.rules = lambda pid: [r for r in full(pid) if not r.endswith(".Share")]; '
            "sys.exit(bus.main())'\n"
        )
        result = self.start("--desktop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("window opened, second start 1", result.stdout)
        self.assertIn("without its launch service", result.stderr)

    def test_filter_ends_with_the_application_and_cleans_up_after_a_crash(self):
        self.run_client("pass")
        folder = self.temp / session_access.FOLDERS[0]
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
        name = session_access.FOLDERS[0]
        with self.assertRaises(ValueError):
            folder(str(self.temp), name)
        self.temp.chmod(0o700)
        (self.temp / "elsewhere").mkdir()
        (self.temp / name).symlink_to("elsewhere")
        with self.assertRaises(ValueError):
            folder(str(self.temp), name)

    def test_the_system_bus_only_tells_about_the_network(self):
        # Stands in for the system bus: the same private bus, with a service that could also change things.
        self.run_client(
            """
import os
manager, root = "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager"
system = Gio.DBusConnection.new_for_address_sync(
    os.environ["DBUS_SYSTEM_BUS_ADDRESS"], Gio.DBusConnectionFlags(9), None, None)
P = D + ".Properties"
seen = []
system.signal_subscribe(None, None, None, None, None, 0, lambda _, __, *what: seen.append(what[:3]))
for name, path, interface, method in (
    (manager, root, manager, "AddAndActivateConnection"),
    (manager, root, manager, "Enable"),
    (manager, root, P, "Set"),
    (manager, root + "/Settings", manager + ".Settings", "AddConnection"),
    (manager, root + "/Settings/1", manager + ".Settings.Connection", "GetSecrets"),
    (manager, root + "/Devices/1", P, "GetAll"),
):
    assert call(real, name, path, interface, method) != D + ".Error.AccessDenied"
    answer = call(system, name, path, interface, method)
    assert answer == D + ".Error.AccessDenied", (path, method, answer)
for method in ("Get", "GetAll"):
    assert call(system, manager, root, P, method) in (D + ".Error.UnknownMethod", D + ".Error.UnknownObject")
for name in names[1:]:
    answer = call(system, name, "/", D + ".Peer", "Ping")
    assert answer in (D + ".Error.ServiceUnknown", D + ".Error.NameHasNoOwner"), (name, answer)
    assert name not in call(system, D, "/", D, "ListNames")[0]
real.emit_signal(None, root, P, "PropertiesChanged", GLib.Variant("(sa{sv}as)", (manager, {}, [])))
real.emit_signal(None, root + "/Settings", manager + ".Settings", "NewConnection", None)
loop = GLib.MainLoop()
GLib.timeout_add(300, loop.quit)
loop.run()
assert {what for what in seen if what[1] != D} == {(root, P, "PropertiesChanged")}, seen
""",
            ("org.freedesktop.NetworkManager", "org.freedesktop.login1", "org.freedesktop.UDisks2"),
        )


class Restrict(unittest.TestCase):
    def test_a_missing_filter_never_leaves_the_real_bus(self):
        address = "unix:path=/run/user/1/bus"
        env = {
            "DBUS_SESSION_BUS_ADDRESS": address,
            "AT_SPI_BUS_ADDRESS": "unix:path=/x",
        }
        with (
            patch.dict(os.environ, env),
            patch.object(session_access, "HELPER", "/nonexistent"),
            patch.object(session_access, "SOUND", "/nonexistent"),
            patch.object(
                session_access.wallet,
                "start_helper",
                side_effect=lambda: self.assertEqual(os.environ["DBUS_SESSION_BUS_ADDRESS"], address),
            ) as wallet,
            patch.object(session_access, "_name_programs") as namer,
            patch.object(
                session_access, "limit_sockets", side_effect=lambda _: namer.assert_called_once()
            ) as limit,
            patch("builtins.print"),
        ):
            session_access.restrict()
            self.assertEqual(os.environ["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/run/matty-plasma-no-bus")
            self.assertEqual(os.environ["DBUS_SYSTEM_BUS_ADDRESS"], "unix:path=/run/matty-plasma-no-bus")
            self.assertEqual(os.environ["PULSE_SERVER"], "unix:/run/matty-plasma-no-sound")
            self.assertNotIn("AT_SPI_BUS_ADDRESS", os.environ)
            wallet.assert_called_once()
            limit.assert_called_once()

    def test_links_go_through_the_portal_only_with_the_filter(self):
        with session_access.portal_links():
            self.assertNotIn("SNAP", os.environ)
        with patch.object(session_access, "_portal", True):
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

    def test_new_privileges_are_given_up_on_every_kernel(self):
        code = f"""
import sys
sys.path.insert(0, {str(ROOT)!r})
from matty import confine
class Older:
    prctl = confine._libc.prctl
    def syscall(self, *_):
        return 8  # Cannot limit sockets with a path.
confine._libc = Older()
assert confine.limit_sockets([]) is False
assert "NoNewPrivs:\\t1\\n" in open("/proc/self/status").read()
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
