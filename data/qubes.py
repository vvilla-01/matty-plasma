"""Session bridge to two fixed Qubes open operations. No Matty imports."""

import fcntl
import os
import re
import stat
import subprocess
import tempfile
import threading
from contextlib import contextmanager, nullcontext
from urllib.parse import unquote, urlsplit

from gi.repository import Gio, GLib

import selinux

SERVICE = "ceo.villa.MattyPlasma.Qubes"
XML = f"""<node><interface name="{SERVICE}">
<method name="OpenURL"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="b" direction="out"/></method>
<method name="OpenFile"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="h" direction="in"/><arg type="b" direction="out"/></method>
</interface></node>"""
HELPER = "/usr/bin/qvm-open-in-vm"
QUIET = dict(
    cwd="/",
    stdin=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
    close_fds=True,
    env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
)
MAX_FILE = 128 * 1024 * 1024
MAX_URL = 8192
SEALS = fcntl.F_SEAL_SEAL | fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK
SUFFIXES = frozenset(
    "pdf txt md csv rtf odt ods odp odg doc docx xls xlsx ppt pptx epub "
    "jpg jpeg png gif webp avif heic heif bmp tif tiff "
    "mp4 mov m4v webm mkv avi 3gp ogv mpeg mpg "
    "wav flac mp3 ogg m4a aiff aac opus mka weba wma".split()
)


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


def valid_target(target):
    if target == "@dispvm":
        return True
    name = target.removeprefix("@dispvm:")
    return (
        re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,30}", name) is not None
        and name.lower() not in ("dom0", "domain-0", "default", "none")
        and not name.lower().endswith("-dm")
    )


def valid_url(url):
    if len(url) > MAX_URL or not re.fullmatch(r"https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+", url):
        return False
    try:
        if re.search(r"%(?![0-9A-Fa-f]{2})", url) or re.search(
            r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", unquote(url, errors="strict")
        ):
            return False
        parts = urlsplit(url)
        if not parts.hostname or parts.port == 0 or parts.netloc.endswith(":") or "@" in parts.netloc:
            return False
        if parts.netloc.startswith("["):
            # urlsplit validates IPv6 addresses. Disallow zone identifiers.
            return bool(re.fullmatch(r"\[[0-9a-fA-F:.]+\](?::[0-9]{1,5})?", parts.netloc))
        host = parts.hostname.removesuffix(".")
        return len(host) <= 253 and all(
            re.fullmatch(r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?", label) for label in host.split(".")
        )
    except ValueError:
        return False


def ready():
    # QubesDB is local. Do not send RPCs from templates or unknown environments.
    if not os.access(HELPER, os.X_OK) or not stat.S_ISSOCK(os.stat("/run/qubes/qrexec-agent").st_mode):
        return False
    result = subprocess.run(["/usr/bin/qubesdb-read", "/type"], timeout=2, stdout=subprocess.PIPE, **QUIET)
    return result.returncode == 0 and result.stdout.strip() in (b"AppVM", b"StandaloneVM", b"DispVM")


@contextmanager
def attachment(fd, suffix):
    # The caller can give us sealed data, never a path for this process to open.
    if suffix not in SUFFIXES or fcntl.fcntl(fd, fcntl.F_GET_SEALS) & SEALS != SEALS:
        raise ValueError
    info = os.fstat(fd)
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_nlink
        or not 0 < info.st_size <= MAX_FILE
        or not os.readlink(f"/proc/self/fd/{fd}").startswith("/memfd:")
    ):
        raise ValueError
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if not os.path.isabs(runtime):
        raise ValueError
    directory = os.lstat(runtime)
    if (
        not stat.S_ISDIR(directory.st_mode)
        or directory.st_uid != os.getuid()
        or directory.st_mode & 0o077
        or os.path.realpath(runtime) != runtime
    ):
        raise ValueError
    with tempfile.TemporaryDirectory(prefix="matty-qubes-", dir=runtime) as temp:
        path = os.path.join(temp, "attachment." + suffix)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open(path, flags, 0o600), "wb") as out:
            offset = 0
            while offset < info.st_size:
                data = os.pread(fd, min(1024 * 1024, info.st_size - offset), offset)
                if not data:
                    raise OSError
                out.write(data)
                offset += len(data)
        del data
        yield path


def reply(invocation, ok):
    invocation.return_value(GLib.Variant("(b)", (ok,)))


class Broker:
    def __init__(self):
        self.pending = {}

    def receive(self, bus, sender, path, interface, method, params, invocation):
        key = object()
        fd = None
        try:
            if (
                path != "/Qubes"
                or interface != SERVICE
                or len(self.pending) >= 2
                or params.get_size() > MAX_URL + 128
                or not allowed(bus, sender)
            ):
                return reply(invocation, False)
            target, value, *handles = params.unpack()
            fds = invocation.get_message().get_unix_fd_list()
            count = fds.get_length() if fds else 0
            if not valid_target(target):
                return reply(invocation, False)
            if method == "OpenURL":
                if handles or count or not valid_url(value):
                    return reply(invocation, False)
            elif method == "OpenFile":
                if handles != [0] or count != 1 or value not in SUFFIXES:
                    return reply(invocation, False)
                fd = fds.get(0)  # Gio returns a duplicate owned by this process.
            else:
                return reply(invocation, False)
            self.pending[key] = invocation
            threading.Thread(target=self._open, args=(key, target, value, fd)).start()
        except (GLib.Error, OSError, TypeError, ValueError, RuntimeError):
            self.pending.pop(key, None)
            if fd is not None:
                os.close(fd)
            reply(invocation, False)

    def _open(self, key, target, value, fd):
        ok = False
        try:
            if not ready():
                return
            file = fd is not None
            arguments = [HELPER, "--view-only"] if file else [HELPER]
            with attachment(fd, value) if file else nullcontext(value) as item:
                if fd is not None:
                    os.close(fd)
                    fd = None
                child = subprocess.Popen(
                    [*arguments, "--", target, item],
                    stdout=subprocess.DEVNULL,
                    start_new_session=True,
                    **QUIET,
                )
                try:
                    # Most policy prompts can resolve before this deadline.
                    ok = child.wait(timeout=15) == 0
                except subprocess.TimeoutExpired:
                    # The target may keep the RPC open until its viewer exits.
                    # Acknowledge queueing, keep the slot and clean up on exit.
                    GLib.idle_add(self._result, key, True, False)
                    child.wait()
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        finally:
            if fd is not None:
                os.close(fd)
            GLib.idle_add(self._result, key, ok, True)

    def _result(self, key, ok, finished):
        if key not in self.pending:
            return
        invocation = self.pending.pop(key)
        if not finished:
            # Release the D-Bus message and its memfd while the viewer runs.
            self.pending[key] = None
        if invocation is not None:
            reply(invocation, ok)


def main():
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    broker = Broker()
    node = Gio.DBusNodeInfo.new_for_xml(XML)
    identifier = bus.register_object("/Qubes", node.interfaces[0], broker.receive, None, None)
    owner = Gio.bus_own_name_on_connection(bus, SERVICE, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, None, None)
    loop = GLib.MainLoop()

    def idle():
        if broker.pending:
            return True
        loop.quit()
        return False

    GLib.timeout_add_seconds(3, idle)
    loop.run()
    Gio.bus_unown_name(owner)
    bus.unregister_object(identifier)
    bus.flush_sync(None)


if __name__ == "__main__":
    main()
