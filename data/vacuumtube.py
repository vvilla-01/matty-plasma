"""Short-lived session bridge to the VacuumTube and Spotify Flatpaks. No Matty imports."""

import os
import re
import subprocess

from gi.repository import Gio, GLib

import selinux

SERVICE = "ceo.villa.MattyPlasma.VacuumTube"
XML = f"""<node><interface name="{SERVICE}">
<method name="Available"><arg type="b" direction="out"/></method>
<method name="Launch"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
<method name="SpotifyAvailable"><arg type="b" direction="out"/></method>
<method name="SpotifyLaunch"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
</interface></node>"""
FLATPAK = "/usr/bin/flatpak"
APP = "rocks.shy.VacuumTube"
SPOTIFY = "com.spotify.Client"
QUIET = dict(stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


def allowed(bus, sender):
    credentials = bus.call_sync(
        "org.freedesktop.DBus",
        "/org/freedesktop/DBus",
        "org.freedesktop.DBus",
        "GetConnectionCredentials",
        GLib.Variant("(s)", (sender,)),
        GLib.VariantType.new("(a{sv})"),
        Gio.DBusCallFlags.NONE,
        500,
        None,
    ).unpack()[0]
    if credentials.get("UnixUserID") != os.getuid():
        return False
    enabled = selinux.is_selinux_enabled()
    label = bytes(credentials.get("LinuxSecurityLabel", [])).split(b":")
    return enabled == 0 or (enabled == 1 and label[2:3] == [b"matty_plasma_bus_t"])


def installed(app=APP):
    # Query the local installation. Never run a desktop entry's Exec field.
    result = subprocess.run(
        [FLATPAK, "info", "--show-ref", app], stdout=subprocess.PIPE, timeout=1.5, **QUIET
    )
    return result.returncode == 0 and result.stdout.startswith(f"app/{app}/".encode())


def launch(target):
    # This boundary must check the complete URL even when a caller bypasses
    # Matty's link parser. No general URLs, command options or extra arguments.
    match = re.fullmatch(
        r"https://www\.youtube\.com/(?:watch\?v=[A-Za-z0-9_-]{11}(?:&t=([1-9][0-9]{0,4})s)?"
        r"|playlist\?list=[A-Za-z0-9_-]{13,64}"
        r"|(?:(?:@[A-Za-z0-9._-]{1,30}|channel/UC[A-Za-z0-9_-]{22})(?:/(?:videos|shorts|streams|playlists))?)?)",
        target,
    )
    if not match or int(match[1] or "0") > 86400 or not installed():
        return False
    # VacuumTube's Flatpak wrapper adds Electron flags. Terminate option
    # parsing explicitly so the URL cannot be consumed as a flag value.
    return _start(APP, "--", target)


def launch_spotify(target):
    # Accept only normalized object URIs. Never pass a web URL or user
    # controlled flags, query parameters, additional fields or program ID.
    if not re.fullmatch(
        r"spotify:(?:track|album|artist|playlist|show|episode|audiobook|chapter):[0-9A-Za-z]{22}",
        target,
    ) or not installed(SPOTIFY):
        return False
    return _start(SPOTIFY, target)


def _start(app, *args):
    child = subprocess.Popen(
        [FLATPAK, "run", app, *args], stdout=subprocess.DEVNULL, start_new_session=True, **QUIET
    )
    try:
        return child.wait(timeout=0.2) == 0
    except subprocess.TimeoutExpired:
        return True


def receive(bus, sender, path, interface, method, params, invocation):
    ok = False
    try:
        if interface == SERVICE and params.get_size() <= 128 and allowed(bus, sender):
            if method == "Available":
                ok = installed()
            elif method == "Launch":
                ok = launch(params.unpack()[0])
            elif method == "SpotifyAvailable":
                ok = installed(SPOTIFY)
            elif method == "SpotifyLaunch":
                ok = launch_spotify(params.unpack()[0])
    except (GLib.Error, OSError, subprocess.SubprocessError):
        pass
    invocation.return_value(GLib.Variant("(b)", (ok,)))


def main():
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    node = Gio.DBusNodeInfo.new_for_xml(XML)
    identifier = bus.register_object("/VacuumTube", node.interfaces[0], receive, None, None)
    loop = GLib.MainLoop()
    owner = Gio.bus_own_name_on_connection(bus, SERVICE, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, None, None)
    GLib.timeout_add(2500, loop.quit)
    loop.run()
    Gio.bus_unown_name(owner)
    bus.unregister_object(identifier)
    bus.flush_sync(None)


if __name__ == "__main__":
    main()
