#!/usr/bin/python3 -IB
"""Matty's only connection to the buses of the login session and the system. What is below is all it can reach.

A session bus lets programs start other programs, script the desktop and
control windows. Matty gets xdg-dbus-proxy in front of it, in an SELinux
domain of its own. The caller cannot change these rules.
"""

import os
import re
import stat
import sys

PROXY = "/usr/bin/xdg-dbus-proxy"
PROPERTIES = "org.freedesktop.DBus.Properties"
PORTAL = "org.freedesktop.portal.Desktop"
DESKTOP = "/org/freedesktop/portal/desktop"
# The programs behind these names also answer to much more. Plasma's shell
# runs scripts, for example. Matty reaches one object of each and no other.
OBJECTS = (
    ("org.freedesktop.Notifications", "org.freedesktop.Notifications", "/org/freedesktop/Notifications"),
    ("org.kde.StatusNotifierWatcher", "org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher"),
    ("org.unifiedpush.Distributor.*", "org.unifiedpush.Distributor2", "/org/unifiedpush/Distributor"),
)


def rules(pid):
    """Command options for a Matty process with this ID."""
    own = [
        # Claimed at every start, for a second start and the share menu.
        "ceo.villa.MattyPlasma.Share",
        "ceo.villa.MattyPlasma.Push",  # UnifiedPush deliveries.
        "org.mpris.MediaPlayer2.MattyCall.*",  # Call controls on the lock screen.
        *(f"org.kde.StatusNotifierItem-{pid}-{i}" for i in range(1, 5)),
    ]
    talk = [
        "ceo.villa.MattyPlasma.Qubes",  # Both check every request again.
        "ceo.villa.MattyPlasma.VacuumTube",
        # Input methods, through the interfaces meant for sandboxed programs.
        "org.freedesktop.portal.Fcitx",
        "org.freedesktop.portal.IBus",
    ]
    portals = (
        "OpenURI.OpenURI",
        "Settings.*",
        "PowerProfileMonitor.*",
        # Keys for sounds. Plasma asks the person for each new one, and only tells Matty of its own.
        # Never add host.portal.Registry. With it, Matty could take the name of another program.
        "GlobalShortcuts.CreateSession",
        "GlobalShortcuts.ListShortcuts",
        "GlobalShortcuts.BindShortcuts",
        "GlobalShortcuts.ConfigureShortcuts",
    )
    call = [(PORTAL, f"org.freedesktop.portal.{name}@{DESKTOP}") for name in portals] + [
        (PORTAL, f"{PROPERTIES}.*@{DESKTOP}"),
        (PORTAL, f"org.freedesktop.DBus.Introspectable.Introspect@{DESKTOP}"),
        (PORTAL, f"org.freedesktop.DBus.Peer.Ping@{DESKTOP}"),
        ("org.freedesktop.ScreenSaver", "org.freedesktop.ScreenSaver.GetActive"),
        ("org.a11y.Bus", f"{PROPERTIES}.Get@/org/a11y/bus"),
        ("org.a11y.Bus", f"{PROPERTIES}.GetAll@/org/a11y/bus"),
    ]
    for name, interface, path in OBJECTS:
        for rule in (f"{interface}.*", f"{PROPERTIES}.*", "org.freedesktop.DBus.Introspectable.Introspect"):
            call.append((name, f"{rule}@{path}"))
    broadcast = [
        (PORTAL, "*"),
        ("org.freedesktop.ScreenSaver", "org.freedesktop.ScreenSaver.*"),
        ("org.a11y.Bus", f"{PROPERTIES}.PropertiesChanged@/org/a11y/bus"),
        # Colors, fonts and icons changed in System Settings.
        *((name, "*") for name in ("org.kde.systemsettings", "org.kde.kded6", "org.kde.plasmashell")),
        *((name, f"*@{path}") for name, _, path in OBJECTS),
    ]
    return [
        "--filter",
        *("--own=" + name for name in own),
        *("--talk=" + name for name in talk),
        *(f"--call={name}={rule}" for name, rule in call),
        *(f"--broadcast={name}={rule}" for name, rule in broadcast),
    ]


def system_rules():
    """Whether there is a network, and one that costs money. The same service could also change it."""
    name, path = "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager"
    return [
        "--filter",
        *(f"--call={name}={PROPERTIES}.{method}@{path}" for method in ("Get", "GetAll")),
        f"--broadcast={name}={PROPERTIES}.PropertiesChanged@{path}",
    ]


def reader_rules():
    """What a screen reader needs from an application, as Flatpak has it. No control of other windows."""
    registry, root = "org.a11y.atspi.Registry", "/org/a11y/atspi/registry"
    calls = [
        "org.a11y.atspi.Socket.Embed@/org/a11y/atspi/accessible/root",
        "org.a11y.atspi.Socket.Unembed@/org/a11y/atspi/accessible/root",
        f"org.a11y.atspi.Registry.GetRegisteredEvents@{root}",
        f"org.a11y.atspi.DeviceEventController.GetKeystrokeListeners@{root}/deviceeventcontroller",
        f"org.a11y.atspi.DeviceEventController.GetDeviceEventListeners@{root}/deviceeventcontroller",
        f"org.a11y.atspi.DeviceEventController.NotifyListenersSync@{root}/deviceeventcontroller",
        f"org.a11y.atspi.DeviceEventController.NotifyListenersAsync@{root}/deviceeventcontroller",
    ]
    return ["--filter", "--sloppy-names", *(f"--call={registry}={rule}" for rule in calls)]


def reader_address():
    """The accessibility bus, if the desktop reports a screen reader or similar tool in use."""
    from gi.repository import Gio, GLib

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

        def ask(interface, method, *names):
            args = GLib.Variant("(ss)", names) if names else None
            path = "/org/a11y/bus"
            flags = Gio.DBusCallFlags.NO_AUTO_START
            return bus.call_sync("org.a11y.Bus", path, interface, method, args, None, flags, 500, None)

        states = ("IsEnabled", "ScreenReaderEnabled")
        if any(ask(PROPERTIES, "Get", "org.a11y.Status", state).unpack()[0] is True for state in states):
            return valid(ask("org.a11y.Bus", "GetAddress").unpack()[0])
    except GLib.Error:
        pass
    return ""


def valid(address):
    """Only sockets of this login. Never a program to start or a remote host."""
    return address if re.fullmatch(r"unix:(?:path|abstract)=[^\s;,]+(?:,guid=[0-9a-f]+)?", address) else ""


def main():
    import selinux

    enabled = selinux.is_selinux_enabled()
    if enabled < 0 or (enabled and selinux.getcon()[1].split(":")[2] != "matty_plasma_bus_t"):
        return 1
    if len(sys.argv) != 1 or not stat.S_ISFIFO(os.fstat(1).st_mode):
        return 1
    address = valid(os.environ.get("DBUS_SESSION_BUS_ADDRESS", ""))
    system = valid(os.environ.get("DBUS_SYSTEM_BUS_ADDRESS") or "unix:path=/run/dbus/system_bus_socket")
    if not address or not system:
        return 1
    sys.path.insert(0, "/usr/share/matty-plasma")
    from matty.private_sockets import folder

    try:
        path = folder(os.environ["XDG_RUNTIME_DIR"], "matty-plasma-bus")
    except (KeyError, OSError, ValueError):
        return 1
    pid, mine = os.getppid(), os.getpid()
    sockets = [path / f"{pid}-{mine}", path / f"{pid}-{mine}-system"]
    options = [address, str(sockets[0]), *rules(pid), system, str(sockets[1]), *system_rules()]
    reader = reader_address()
    if reader:
        sockets.append(path / f"{pid}-{mine}-reader")
        options += [reader, str(sockets[2]), *reader_rules()]
    # The proxy writes one more byte once it listens, and ends when the
    # reading side closes with the application.
    os.write(1, (" ".join(map(str, sockets)) + "\n").encode())
    env = {"PATH": "/usr/bin", "LC_ALL": "C.UTF-8", "XDG_RUNTIME_DIR": os.environ["XDG_RUNTIME_DIR"]}
    os.execve(PROXY, [PROXY, "--fd=1", *options], env)


if __name__ == "__main__":
    sys.exit(main())
