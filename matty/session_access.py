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
from .files import desktop_files

HELPER = "/usr/libexec/matty-plasma-bus"
SOUND = "/usr/libexec/matty-plasma-sound"
FOLDERS = "matty-plasma-bus", "matty-plasma-sound"
# Host names, users and the system log. None of these belong to the login session.
SYSTEM = """
/run/systemd/resolve /run/systemd/userdb /run/systemd/journal /run/avahi-daemon /run/nscd /var/lib/sss/pipes
""".split()
# Open for as long as this process runs. The filters end when they close.
_running = []
_portal = False
# Asks the small process below. None if this process can look for itself.
_namer = None


def _started(command, timeout):
    """Start a filter. The names of its sockets, and what stays open as long as it should run.

    A helper that ends early is noticed at once. The time is for a slow login,
    where giving up would cost notifications, the tray or sound until the next start.
    """
    ours, theirs = os.pipe()
    try:
        subprocess.Popen(
            [command], stdin=subprocess.DEVNULL, stdout=theirs, stderr=subprocess.DEVNULL, cwd="/"
        )
    except OSError:
        os.close(ours)
        return None
    finally:
        os.close(theirs)
    data = b""
    # One line with the socket names, then one byte when it listens.
    while b"\n" not in data or data.endswith(b"\n"):
        part = os.read(ours, 4096) if select.select([ours], [], [], timeout)[0] else b""
        data += part
        if not part or len(data) > 4096:
            os.close(ours)
            return None
    _running.append(ours)
    return data.partition(b"\n")[0].decode().split(" ")


def filtered_bus(timeout=20):
    """Replace the bus addresses by some that reach only what Matty needs."""
    global _portal
    sockets = _started(HELPER, timeout)
    if not sockets:
        return False
    names = ("DBUS_SESSION_BUS_ADDRESS", "DBUS_SYSTEM_BUS_ADDRESS", "AT_SPI_BUS_ADDRESS")
    for name, path in zip(names, sockets):
        os.environ[name] = "unix:path=" + path
    _portal = True
    return True


def filtered_sound(timeout=20):
    """Replace the address of the sound server on this computer in the same way."""
    server = os.environ.get("PULSE_SERVER", "")
    if server and not server.startswith(("unix:", "/")):
        return True  # On another computer, over a connection like any other.
    sockets = _started(SOUND, timeout)
    if sockets:
        os.environ["PULSE_SERVER"] = "unix:" + sockets[0]
    return bool(sockets)


@contextmanager
def portal_links():
    """Have the desktop portal start the browser. It would otherwise start inside Matty's own domain.

    Qt asks the portal only in a Snap or Flatpak, and looks for this name each time.
    """
    if not _portal or "SNAP" in os.environ:
        yield
        return
    os.environ["SNAP"] = "matty-plasma"
    try:
        yield
    finally:
        del os.environ["SNAP"]


def session_sockets(env):
    """The display and the filters."""
    # An X server shows and controls the windows of all its programs. Under Wayland Matty has no use for it.
    display = ["/tmp/.X11-unix", "/tmp/.ICE-unix"] if env.get("DISPLAY") else []
    runtime = env.get("XDG_RUNTIME_DIR", "")
    if not os.path.isabs(runtime):
        return display
    names = env.get("WAYLAND_DISPLAY") or "wayland-0", *FOLDERS
    return [*display, *(str(Path(runtime) / name) for name in names)]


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
    # With the address of the real bus, and before the limit below.
    wallet.start_helper()
    desktop_files.start()
    if os.environ.get("DBUS_SESSION_BUS_ADDRESS") and not filtered_bus():
        print("Matty continues without the session bus. Check xdg-dbus-proxy.", file=sys.stderr)
        # Not unset, or libraries would look for the real ones.
        for name in ("DBUS_SESSION_BUS_ADDRESS", "DBUS_SYSTEM_BUS_ADDRESS"):
            os.environ[name] = "unix:path=/run/matty-plasma-no-bus"
    if not filtered_sound():
        print("Matty continues without sound. Check matty-plasma-sound.", file=sys.stderr)
        os.environ["PULSE_SERVER"] = "unix:/run/matty-plasma-no-sound"
    try:
        desktop_files.prepare()
    except ValueError:
        print("Matty continues without file access. Check matty-plasma-files.", file=sys.stderr)
    _name_programs()
    limit_sockets([*SYSTEM, *session_sockets(os.environ)])
