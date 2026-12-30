"""Short-lived session bridge to VacuumTube, OpenTubeX, FreeTube and Spotify. No Matty imports."""

import os
import re
import stat
import subprocess

from gi.repository import Gio, GLib

import selinux

SERVICE = "ceo.villa.MattyPlasma.VacuumTube"
XML = f"""<node><interface name="{SERVICE}">
<method name="Available"><arg type="b" direction="out"/></method>
<method name="Launch"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
<method name="SpotifyAvailable"><arg type="b" direction="out"/></method>
<method name="SpotifyLaunch"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
<method name="OpenTubeXAvailable"><arg type="b" direction="out"/></method>
<method name="OpenTubeXLaunch"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
<method name="FreeTubeAvailable"><arg type="b" direction="out"/></method>
<method name="FreeTubeLaunch"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
</interface></node>"""
FLATPAK = "/usr/bin/flatpak"
APP = "rocks.shy.VacuumTube"
SPOTIFY = "com.spotify.Client"
# These come as a Flatpak or as an RPM with a program of its own.
OPENTUBEX = "org.opentubex.OpenTubeX", "/usr/bin/opentubex"
FREETUBE = "io.freetubeapp.FreeTube", "/usr/bin/freetube"
YOUTUBE = re.compile(
    r"https://www\.youtube\.com/(?:watch\?v=[A-Za-z0-9_-]{11}(?:&t=(?P<start>[1-9][0-9]{0,4})s)?"
    r"(?:&list=[A-Za-z0-9_-]{13,64})?|playlist\?list=[A-Za-z0-9_-]{13,64}"
    r"|(?:(?:channel/UC[A-Za-z0-9_-]{22}|(?:@|c/|user/)[A-Za-z0-9._%-]{1,270})(?:/(?:about|community"
    r"|featured|live|playlists|podcasts|releases|shorts|streams|videos))?)?)"
)
# The hosts of the links that Matty rebuilds, and only the characters that they need.
SITES = re.compile(
    r"https://(?:(?:www|clips)\.twitch\.tv|rumble\.com|kick\.com|odysee\.com|www\.dailymotion\.com"
    r"|(?:on\.)?soundcloud\.com|(?:www|space|live)\.bilibili\.com|b23\.tv|media\.ccc\.de|www\.nicovideo\.jp|nico\.ms"
    r"|vimeo\.com|(?:www|vm|vt)\.tiktok\.com|www\.instagram\.com|www\.facebook\.com|vk\.com|vkvideo\.ru"
    r"|x\.com|www\.reddit\.com|bsky\.app|[a-z0-9-]{1,63}\.bandcamp\.com)"
    r"/[A-Za-z0-9@_.-][A-Za-z0-9@:._~%/-]{0,480}"
    r"(?:\?(?:clip|p|start|t|v)=[A-Za-z0-9:_-]{1,65}(?:&(?:start|t)=[0-9hms:]{1,12})?)?(?:#t=[0-9hms:]{1,12})?"
)
# PeerTube runs on many servers. A video has the same address on each of them.
PEERTUBE = re.compile(
    r"https://(?=[a-z0-9.-]{4,253}/)(?:[a-z0-9-]{1,63}\.)+(?=[a-z0-9-]*[a-z])[a-z0-9-]{1,63}"
    r"/(?:w|videos/(?:watch|embed))/(?:[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
    r"|[1-9A-HJ-NP-Za-km-z]{22})(?:\?start=[0-9hms:]{1,12})?"
)
LONGEST = 500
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


def program(path):
    """The program behind a path that a package installed, or nothing."""
    path = os.path.realpath(path)
    try:
        info = os.stat(path)
    except OSError:
        return ""
    # Only what nobody but root can have put there.
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid
        or info.st_mode & 0o022
        or not os.access(path, os.X_OK)
    ):
        return ""
    return path


def command(app, path):
    """How to start an app: its Flatpak, or else its own program. Nothing when it isn't there."""
    try:
        if installed(app):
            return [FLATPAK, "run", app]
    except (OSError, subprocess.SubprocessError):
        pass
    path = program(path)
    return [path] if path else []


def youtube(target):
    # This boundary must check the complete URL even when a caller bypasses
    # Matty's link parser. No general URLs, command options or extra arguments.
    match = YOUTUBE.fullmatch(target)
    return bool(match) and int(match["start"] or "0") <= 86400


def launch(target):
    if not youtube(target) or not installed():
        return False
    # VacuumTube's Flatpak wrapper adds Electron flags. Terminate option
    # parsing explicitly so the URL cannot be consumed as a flag value.
    return _start(FLATPAK, "run", APP, "--", target)


def launch_opentubex(target):
    if len(target) > LONGEST or not (
        youtube(target) or SITES.fullmatch(target) or PEERTUBE.fullmatch(target)
    ):
        return False
    return _launch(OPENTUBEX, target)


def launch_freetube(target):
    return youtube(target) and _launch(FREETUBE, target)


def _launch(app, target):
    # Both look for a link among their arguments. It starts with https://, so
    # it is never an option, and it is the only argument.
    found = command(*app)
    return bool(found) and _start(*found, target)


def launch_spotify(target):
    # Accept only normalized object URIs. Never pass a web URL or user
    # controlled flags, query parameters, additional fields or program ID.
    if not re.fullmatch(
        r"spotify:(?:track|album|artist|playlist|show|episode|audiobook|chapter):[0-9A-Za-z]{22}",
        target,
    ) or not installed(SPOTIFY):
        return False
    return _start(FLATPAK, "run", SPOTIFY, target)


def _start(*args):
    child = subprocess.Popen(args, stdout=subprocess.DEVNULL, start_new_session=True, **QUIET)
    try:
        return child.wait(timeout=0.2) == 0
    except subprocess.TimeoutExpired:
        return True


def receive(bus, sender, path, interface, method, params, invocation):
    ok = False
    try:
        if interface == SERVICE and params.get_size() <= LONGEST + 12 and allowed(bus, sender):
            if method == "Available":
                ok = installed()
            elif method == "Launch":
                ok = launch(params.unpack()[0])
            elif method == "SpotifyAvailable":
                ok = installed(SPOTIFY)
            elif method == "SpotifyLaunch":
                ok = launch_spotify(params.unpack()[0])
            elif method == "OpenTubeXAvailable":
                ok = bool(command(*OPENTUBEX))
            elif method == "OpenTubeXLaunch":
                ok = launch_opentubex(params.unpack()[0])
            elif method == "FreeTubeAvailable":
                ok = bool(command(*FREETUBE))
            elif method == "FreeTubeLaunch":
                ok = launch_freetube(params.unpack()[0])
    except (GLib.Error, OSError, subprocess.SubprocessError):
        pass
    invocation.return_value(GLib.Variant("(b)", (ok,)))


def main():
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    node = Gio.DBusNodeInfo.new_for_xml(XML)
    loop = GLib.MainLoop()
    timer = GLib.timeout_add(2500, loop.quit)

    def answer(*call):
        # Matty asks about several apps in a row. Each question finds this one running.
        nonlocal timer
        receive(*call)
        GLib.source_remove(timer)
        timer = GLib.timeout_add(2500, loop.quit)

    identifier = bus.register_object("/VacuumTube", node.interfaces[0], answer, None, None)
    owner = Gio.bus_own_name_on_connection(bus, SERVICE, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, None, None)
    loop.run()
    Gio.bus_unown_name(owner)
    bus.unregister_object(identifier)
    bus.flush_sync(None)


if __name__ == "__main__":
    main()
