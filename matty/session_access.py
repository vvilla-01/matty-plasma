"""Before anything else loads, give up the parts of the login session that Matty never uses."""

import os
import select
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from .confine import limit_sockets

HELPER = "/usr/libexec/matty-plasma-bus"
FOLDER = "matty-plasma-bus"
# Host names, users, the system bus and log. None of these belong to the login session.
SYSTEM = """
/run/dbus /run/systemd/resolve /run/systemd/userdb /run/systemd/journal /run/avahi-daemon
/run/nscd /var/lib/sss/pipes /tmp/.X11-unix /tmp/.ICE-unix
""".split()
# Open for as long as this process runs. The proxy ends when it closes.
_running = None


def filtered_bus(timeout=5):
    """Replace the session bus address by one that reaches only what Matty needs."""
    global _running
    ours, theirs = os.pipe()
    try:
        subprocess.Popen(
            [HELPER], stdin=subprocess.DEVNULL, stdout=theirs, stderr=subprocess.DEVNULL, cwd="/"
        )
    except OSError:
        os.close(ours)
        return False
    finally:
        os.close(theirs)
    data = b""
    # One line with the socket names, then one byte when the proxy listens.
    while b"\n" not in data or data.endswith(b"\n"):
        part = os.read(ours, 4096) if select.select([ours], [], [], timeout)[0] else b""
        data += part
        if not part or len(data) > 4096:
            os.close(ours)
            return False
    bus, *reader = data.partition(b"\n")[0].decode().split(" ")
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + bus
    if reader:
        os.environ["AT_SPI_BUS_ADDRESS"] = "unix:path=" + reader[0]
    _running = ours
    return True


@contextmanager
def portal_links():
    """Have the desktop portal start the browser. It would otherwise start inside Matty's own domain.

    Qt asks the portal only in a Snap or Flatpak, and looks for this name each time.
    """
    if _running is None or "SNAP" in os.environ:
        yield
        return
    os.environ["SNAP"] = "matty-plasma"
    try:
        yield
    finally:
        del os.environ["SNAP"]


def session_sockets(env):
    """Display, sound and the filtered bus."""
    runtime = env.get("XDG_RUNTIME_DIR", "")
    if not os.path.isabs(runtime):
        return []
    runtime = Path(runtime)
    sound = env.get("PULSE_SERVER", "")
    return [
        str(path)
        for path in (
            runtime / (env.get("WAYLAND_DISPLAY") or "wayland-0"),
            runtime / "pipewire-0",
            runtime / "pulse",
            runtime / FOLDER,
            *([sound.removeprefix("unix:")] if sound.startswith("unix:/") else []),
        )
    ]


def restrict():
    os.environ.pop("AT_SPI_BUS_ADDRESS", None)
    os.environ.pop("DBUS_STARTER_ADDRESS", None)
    os.environ.pop("DBUS_STARTER_BUS_TYPE", None)
    if os.environ.get("DBUS_SESSION_BUS_ADDRESS") and not filtered_bus():
        print("Matty continues without the session bus. Check xdg-dbus-proxy.", file=sys.stderr)
        # Not unset, or libraries would look for the real one.
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/run/matty-plasma-no-bus"
    limit_sockets([*SYSTEM, *session_sockets(os.environ)])
