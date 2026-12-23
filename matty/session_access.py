"""Before anything else loads, give up the parts of the login session that Matty never uses."""

import os
import select
import socket
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from . import wallet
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
# Asks the small process below. None if this process can look for itself.
_namer = None


def filtered_bus(timeout=20):
    """Replace the session bus address by one that reaches only what Matty needs.

    A helper that ends early is noticed at once. The time is for a slow login,
    where giving up would cost notifications and the tray until the next start.
    """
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


def program(pid):
    """The executable of a process. OSError if that is not known."""
    if _namer is None:
        return os.readlink(f"/proc/{pid}/exe")
    _namer.send(b"%d" % pid)
    answer = path = b""
    # An answer that came too late for an earlier question names another process.
    while answer != b"%d" % pid:
        answer, _, path = _namer.recv(8192).partition(b" ")
        if not answer:
            raise ProcessLookupError("Cannot identify other processes")
    if not path:
        raise PermissionError(f"Cannot identify process {pid}")
    return os.fsdecode(path)


def _name_programs():
    """Answer program() from a process outside the socket limit.

    Landlock hides every process outside its own domain, for whatever reason
    it is used. This one can only say which file a process runs. It starts
    before any login is read and ends with the application.
    """
    global _namer
    ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    if os.fork():
        theirs.close()
        ours.settimeout(0.5)
        _namer = ours
        return
    try:
        number = os.dup2(theirs.fileno(), 0)
        os.closerange(3, os.sysconf("SC_OPEN_MAX"))
        while pid := os.read(number, 32):
            try:
                path = os.fsencode(os.readlink(f"/proc/{int(pid)}/exe"))
            except (OSError, ValueError):
                path = b""
            os.write(number, pid + b" " + path)
    finally:
        os._exit(0)


def restrict():
    os.environ.pop("AT_SPI_BUS_ADDRESS", None)
    os.environ.pop("DBUS_STARTER_ADDRESS", None)
    os.environ.pop("DBUS_STARTER_BUS_TYPE", None)
    wallet.start_helper()  # With the address of the real bus, and before the limit below.
    if os.environ.get("DBUS_SESSION_BUS_ADDRESS") and not filtered_bus():
        print("Matty continues without the session bus. Check xdg-dbus-proxy.", file=sys.stderr)
        # Not unset, or libraries would look for the real one.
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/run/matty-plasma-no-bus"
    _name_programs()
    limit_sockets([*SYSTEM, *session_sockets(os.environ)])
