"""Shows the desktop's file dialog and hands the application only what the person chose there.

The application may be under someone else's control. It can ask for a dialog,
suggest a file name and write into a file that the person agreed to. Titles,
folders and everything else are fixed here, and no request names a file to open.
"""

import argparse
import fcntl
import json
import os
import re
import signal
import socket
import stat
import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from queue import SimpleQueue
from secrets import token_hex
from threading import Thread

if not __package__:
    # Started by the packaged helper, isolated from other module directories.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gi.repository import Gio, GLib

from matty import files
from matty.desktop import APP_ID, bigscreen_mode
from matty.local_files import (
    CHANGED,
    INVALID,
    LIMIT_MESSAGE,
    MAX_FILES,
    local_path,
    open_chosen,
    open_plain,
    upload_name,
)

PICKER = Path(__file__).with_name("files_picker.py")
PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
REQUEST = "org.freedesktop.portal.Request"
CHOOSER = "org.freedesktop.portal.FileChooser"
NO_DIALOG = "The desktop could not show a file dialog. Check xdg-desktop-portal-kde."
OCCUPIED = "Close the open file dialog first."
NO_PICKER = "The media picker stopped. Open it again."
FAILED = "Could not save the file. Check free space and choose another folder."
CLOSED = "Could not write here. Choose another filename or folder."
UNREADABLE = "Could not open this file. Choose it again."
PROTECTED = "Choose a new filename. This file is linked or protected."
HIDDEN = "Choose a file and folder that are not hidden."
OPEN = {
    "attachments": ("Attach files to your message", "Attach", True, ""),
    "picture": ("Choose a picture", "Choose", False, "image/png image/jpeg image/gif"),
    "banner": (
        "Choose a picture",
        "Choose",
        False,
        "image/png image/jpeg image/webp image/avif image/gif",
    ),
    "settings": ("Import Matty settings", "Import", False, "application/json"),
}
SAVE = {
    "attachment": ("Save attachment", ""),
    "clip": ("Save clip", ".mp4"),
    "settings": ("Export Matty settings", ".json"),
}
_CHUNK = 256 * 1024
_INCOMING = GLib.IOCondition.IN | GLib.IOCondition.HUP

# Appearance only. The same files can hold recent folders and command lines.
APPEARANCE = {
    "kdeglobals": re.compile(
        r"General|KDE|Icons|WM|Sounds|Toolbar style|Colors:[A-Za-z]+|ColorEffects:[A-Za-z]+"
    ),
    "kcminputrc": re.compile(r"Mouse|Keyboard"),
    "kcmfonts": re.compile(r"General"),
    "breezerc": re.compile(r"Common|Style|Windeco"),
    "plasmarc": re.compile(r"Theme|PlasmaToolTips"),
}
APPEARANCE_LIMIT = 48 * 1024
_GROUP = re.compile(r"\[([^\]]+)\]")
# KConfig would replace variables and run commands in such a value.
_EXPAND = re.compile(r"\[\$[a-z]*e")


def appearance(text, groups):
    """The allowed groups of one KConfig file."""
    kept, inside = [], False
    for line in text.splitlines():
        if line.startswith("["):
            inside = bool((name := _GROUP.match(line)) and groups.fullmatch(name[1]))
        if inside and not _EXPAND.search(line):
            kept.append(line)
    return "\n".join(kept) + "\n" if kept else ""


def config_home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def desktop_settings():
    result = {}
    total = 0
    for folder in ("", "kdedefaults/"):
        for name, groups in APPEARANCE.items():
            path = config_home() / folder / name
            try:
                with open(path, encoding="utf-8", errors="replace") as src:
                    text = appearance(src.read(1024 * 1024), groups)
            except OSError:
                continue
            total += len(text.encode())
            if text and total <= APPEARANCE_LIMIT:
                result[folder + name] = text
    return result


def private_folders():
    """The application's own folders. It cannot create anything next to them."""
    config = config_home()
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    for path in (config / "matty-plasma", cache / "matty-plasma", cache / APP_ID):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.mkdir(mode=0o700, exist_ok=True)


def downloads():
    folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
    return Path(folder or Path.home() / "Downloads")


def file_name(name, suffix=""):
    """A suggestion for the dialog, or the name of a new video."""
    name = upload_name(name.strip()).lstrip(".").strip() if isinstance(name, str) else ""
    # Bytes count, and the temporary name must not be longer than the final one may be.
    stem = name.removesuffix(suffix) if suffix else name
    while len((stem + suffix).encode()) > 240:
        stem = stem[:-1]
    return (stem or "Matty") + suffix


def visible(path):
    return path.is_absolute() and not any(part.startswith(".") for part in path.parts[1:])


class Save(Thread):
    """Collects one new file next to its place and moves it there when it is complete."""

    def __init__(self, target, *, reserved=False):
        super().__init__(daemon=True)
        self.verdict = SimpleQueue()
        self.name = target.name
        self.folder = os.open(target.parent, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC)
        self.file = self.pipe = -1
        self.reserved = reserved
        try:
            if reserved:
                self._reserve()
            else:
                self._replaceable()
            self.part = f".matty-{token_hex(8)}.part"
            self.file = os.open(self.part, self._NEW, 0o600, dir_fd=self.folder)
            self.pipe, self.writer = os.pipe2(os.O_CLOEXEC)
            fcntl.fcntl(self.writer, fcntl.F_SETPIPE_SZ, 1024 * 1024)
        except BaseException:
            self._discard()
            raise

    _NEW = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC

    def _reserve(self):
        """Take the first free name. Never write over another file without a question."""
        stem, suffix = os.path.splitext(self.name)
        for number in range(1, 1000):
            try:
                os.close(os.open(self.name, self._NEW, 0o600, dir_fd=self.folder))
                return
            except FileExistsError:
                self.name = f"{stem} ({number}){suffix}"
        self.reserved = False
        raise FileExistsError

    def _replaceable(self):
        try:
            info = os.stat(self.name, dir_fd=self.folder, follow_symlinks=False)
        except FileNotFoundError:
            return
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1:
            raise ValueError(PROTECTED)

    def run(self):
        size, failed = 0, False
        while data := os.read(self.pipe, _CHUNK):
            size += len(data)
            if not failed:
                try:
                    view = memoryview(data)
                    while view:
                        view = view[os.write(self.file, view) :]
                except OSError:
                    failed = True  # Keep reading, so that the application does not wait forever.
        expected, done = self.verdict.get()
        try:
            if expected is None:
                raise InterruptedError
            if failed or size != expected:
                raise OSError
            os.fsync(self.file)
            if not self.reserved:
                self._replaceable()
            os.rename(self.part, self.name, src_dir_fd=self.folder, dst_dir_fd=self.folder)
            self.part = ""
            self.reserved = False
            error = ""
        except InterruptedError:
            error = "Cancelled"
        except ValueError as exc:
            error = str(exc)
        except OSError:
            error = FAILED
        finally:
            self._discard()
        done(error)

    def _discard(self):
        """Never raises. The folder can be gone by now, such as with a USB stick."""
        with suppress(OSError):
            if getattr(self, "part", "") and self.file >= 0:
                os.unlink(self.part, dir_fd=self.folder)
        with suppress(OSError):
            if self.reserved:
                os.unlink(self.name, dir_fd=self.folder)
        for fd in (self.file, self.pipe, self.folder):
            if fd >= 0:
                os.close(fd)


def opened(paths, reader=open_chosen):
    """The files that could be opened, and a text about the first other one. ValueError without any."""
    files, problem = [], ""
    for path in paths:
        try:
            files.append(reader(path))
        except (ValueError, OSError) as exc:
            reason = str(exc) if type(exc) is ValueError else UNREADABLE
            problem = problem or (f"{upload_name(path.name)}: {reason}" if len(paths) > 1 else reason)
    if paths and not files:
        raise ValueError(problem)
    return {"opened": files, "problem": problem}


class Worker:
    def __init__(self, link, arguments, tv):
        self.link = link
        self.arguments = arguments
        self.tv = tv
        self.loop = GLib.MainLoop()
        self.bus = None
        self.dialog = None  # The request that waits for a dialog, and how to end that one.
        self.saves = {}
        self.threads = []
        self.watches = []
        self.shown = {}
        self.settling = 0

    def run(self):
        GLib.io_add_watch(self.link.fileno(), GLib.PRIORITY_DEFAULT, _INCOMING, self.ready)
        self.loop.run()
        self.dismiss()
        for save in self.saves.values():
            save.verdict.put((None, lambda _: None))
        for thread in self.threads:
            thread.join(5)  # A file that is complete may still have to reach the disk.

    def ready(self, *_):
        try:
            data, extra = files.receive(self.link)
        except OSError:
            data, extra = b"", []
        for fd in extra:
            os.close(fd)
        if not data:
            self.loop.quit()
            return False
        number = 0
        try:
            message = json.loads(data)
            number = message["id"]
            operation = getattr(self, "do_" + message["op"])
            answer = operation(number, message)
            if answer is not None:
                self.answer(number, **answer)
        except ValueError as exc:
            # Only our own texts, not those of a decoder.
            self.answer(number, error=str(exc) if type(exc) is ValueError else INVALID)
        except Exception:
            self.answer(number, error=UNREADABLE)
        return True

    def answer(self, number, opened=(), **values):
        rows = [{"name": f.name, "folder": f.folder} for f in opened]
        try:
            files.send(self.link, dict(values, id=number, files=rows), [f.fd for f in opened])
        except OSError:
            self.loop.quit()

    def later(self, number, **values):
        """From another thread."""
        GLib.idle_add(lambda: self.answer(number, **values) and False)

    # Without a question to the person.

    def do_prepare(self, number, message):
        private_folders()
        return {}

    def do_argument(self, number, message):
        name = message["path"]
        if name not in self.arguments:
            raise ValueError(INVALID)
        return {"opened": [open_chosen(Path(os.path.abspath(name)))]}

    def do_received(self, number, message):
        key = message["key"]
        if not isinstance(key, str):
            raise ValueError(INVALID)
        try:
            paths = self.session().call_sync(
                "org.freedesktop.portal.Documents",
                "/org/freedesktop/portal/documents",
                "org.freedesktop.portal.FileTransfer",
                "RetrieveFiles",
                GLib.Variant("(sa{sv})", (key, {})),
                GLib.VariantType("(as)"),
                Gio.DBusCallFlags.NONE,
                3000,
                None,
            )[0]
        except GLib.Error:
            raise ValueError("These files are no longer offered. Copy them again.") from None
        if not 0 < len(paths) <= MAX_FILES:
            raise ValueError(LIMIT_MESSAGE)
        if message.get("dropped") is True:
            # Someone saw this file and moved it here by hand, also out of a hidden folder.
            return opened([Path(path) for path in paths])
        return {"opened": [open_chosen(local_path(path, clipboard=True)) for path in paths]}

    def do_keep(self, number, message):
        if not self.tv:
            raise ValueError("Choose where to save this clip.")
        folder = downloads()
        if not visible(folder) or not folder.is_relative_to(Path.home()):
            raise ValueError("Choose where to save this clip.")
        folder.mkdir(exist_ok=True)
        self.save(number, Save(folder / file_name(message["name"], ".mp4"), reserved=True))

    def do_desktop(self, number, message):
        self.shown = desktop_settings()
        if not self.watches:
            for folder in ("", "kdedefaults/"):
                for name in APPEARANCE:
                    watch = Gio.File.new_for_path(str(config_home() / folder / name)).monitor_file(
                        Gio.FileMonitorFlags.NONE, None
                    )
                    watch.connect("changed", self.changed)
                    self.watches.append(watch)
        return {"desktop": self.shown}

    def changed(self, *_):
        if self.settling:
            GLib.source_remove(self.settling)
        self.settling = GLib.timeout_add(150, self.settled)

    def settled(self):
        self.settling = 0
        current = desktop_settings()
        if current != self.shown:
            self.shown = current
            self.answer(0, desktop=current)
        return False

    # What the person decides.

    def session(self):
        if self.bus is None:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self.bus.set_exit_on_close(False)
        return self.bus

    def do_choose(self, number, message):
        title, accept, several, kinds = OPEN[message["kind"]]
        options = {
            "accept_label": GLib.Variant("s", accept),
            "multiple": GLib.Variant("b", several),
        }
        if kinds:
            options["filters"] = GLib.Variant(
                "a(sa(us))", [(accept, [(1, kind) for kind in kinds.split()])]
            )
        # Where a program named files without offering them. The person still has to pick them.
        folder = message.get("folder")
        if folder and isinstance(folder, str) and visible(Path(folder)) and "\0" not in folder:
            options["current_folder"] = GLib.Variant("ay", folder.encode() + b"\0")

        def chosen(paths):
            if len(paths) > MAX_FILES:
                raise ValueError(LIMIT_MESSAGE)
            self.answer(number, **opened(paths))

        self.ask(number, "OpenFile", title, options, chosen)

    def do_save(self, number, message):
        title, suffix = SAVE[message["kind"]]
        if len(self.saves) >= MAX_FILES:
            raise ValueError("Wait until the other files are saved.")

        def chosen(paths):
            if not paths:
                return self.answer(number)
            path = paths[0]
            if not visible(path):
                raise ValueError(HIDDEN)
            # The dialog did not ask about a file with the full name, so never replace one.
            whole = path.name.lower().endswith(suffix)
            path = path if whole else path.with_name(path.name + suffix)
            try:
                save = Save(path, reserved=not whole)
            except OSError:
                raise ValueError(CLOSED) from None
            self.save(number, save)

        options = {"current_name": GLib.Variant("s", file_name(message["name"], suffix))}
        folder = downloads()
        if message["kind"] != "settings" and folder.is_dir():
            options["current_folder"] = GLib.Variant("ay", os.fsencode(folder) + b"\0")
        self.ask(number, "SaveFile", title, options, chosen)

    def save(self, number, save):
        self.saves[number] = save
        rights = [files.Opened(save.writer, save.name)]
        save.writer = -1
        self.answer(number, opened=rights, ticket=number)
        self.threads = [thread for thread in self.threads if thread.is_alive()] + [save]
        save.start()

    def finish(self, number, message, size):
        save = self.saves.pop(message["ticket"], None)
        if save is None:
            raise ValueError(FAILED)
        save.verdict.put((size, lambda error: self.later(number, error=error)))

    def do_commit(self, number, message):
        size = message["size"]
        self.finish(number, message, size if isinstance(size, int) else -1)

    def do_cancel(self, number, message):
        self.finish(number, message, None)

    def dismiss(self):
        """End the open dialog, as if the person had closed it."""
        if self.dialog:
            number, closing = self.dialog
            closing()
            self.answer(number)

    def do_dismiss(self, number, message):
        self.dismiss()
        return {}

    def ask(self, number, method, title, options, chosen):
        """Call the portal. chosen gets the paths, none if the person closed the dialog."""
        if self.dialog:
            raise ValueError(OCCUPIED)
        try:
            bus = self.session()
        except GLib.Error:
            raise ValueError(NO_DIALOG) from None
        token = "matty_" + token_hex(8)
        sender = bus.get_unique_name()[1:].replace(".", "_")
        handle = f"{PORTAL_PATH}/request/{sender}/{token}"
        options["handle_token"] = GLib.Variant("s", token)
        subscription = 0

        def end():
            nonlocal subscription
            if subscription:
                bus.signal_unsubscribe(subscription)
                subscription = 0
            self.dialog = None

        def closing():
            end()
            bus.call(
                PORTAL,
                handle,
                REQUEST,
                "Close",
                None,
                None,
                Gio.DBusCallFlags.NO_AUTO_START,
                -1,
                None,
                None,
            )
            bus.flush_sync(None)

        def response(_, __, ___, ____, _____, values):
            end()
            code, results = values.unpack()
            try:
                if code == 2:
                    raise ValueError(NO_DIALOG)
                paths = [
                    Gio.File.new_for_uri(uri).get_path() for uri in results.get("uris", []) if not code
                ]
                if not all(paths):
                    raise ValueError("Choose files on this computer or a mounted folder.")
                chosen([Path(path) for path in paths])
            except ValueError as exc:
                self.answer(number, error=str(exc))
            except OSError:
                self.answer(number, error=UNREADABLE)

        def called(source, result):
            try:
                source.call_finish(result)
            except GLib.Error:
                if subscription:
                    end()
                    self.answer(number, error=NO_DIALOG)

        subscription = bus.signal_subscribe(
            PORTAL, REQUEST, "Response", handle, None, Gio.DBusSignalFlags.NONE, response
        )
        self.dialog = number, closing
        bus.call(
            PORTAL,
            PORTAL_PATH,
            CHOOSER,
            method,
            GLib.Variant("(ssa{sv})", ("", title, options)),
            GLib.VariantType("(o)"),
            Gio.DBusCallFlags.NONE,
            25000,
            None,
            called,
        )

    def do_pick(self, number, message):
        """The picker for a remote control is a program of its own, with only this result."""
        if self.dialog:
            raise ValueError(OCCUPIED)
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        order = json.dumps({"style": message["style"], "taken": message["taken"]})
        # A source checkout can have Qt in a folder of its own, like the application.
        flags = "-IB" if sys.flags.isolated else "-BsP"
        with theirs:
            process = subprocess.Popen(
                [sys.executable, flags, str(PICKER), order], stdin=theirs, stdout=subprocess.DEVNULL
            )
        data = bytearray()
        source = 0

        def closing():
            nonlocal source
            self.dialog = None
            if source:
                GLib.source_remove(source)
                source = 0
            process.kill()
            process.wait()
            ours.close()

        def result(*_):
            nonlocal source
            part = ours.recv(65536)
            data.extend(part)
            if part and len(data) < 1024 * 1024:
                return True
            source = 0  # Returning False removes it.
            closing()
            try:
                answer = json.loads(data)
                seen = {Path(path): tuple(identity) for path, identity in answer["files"][:MAX_FILES]}
                files = opened(list(seen), lambda path: open_plain(path, seen[path]))
                self.answer(number, **files, other=bool(answer["other"]))
            except ValueError as exc:
                self.answer(number, error=str(exc) if type(exc) is ValueError else NO_PICKER)
            except OSError:
                self.answer(number, error=CHANGED)
            return False

        self.dialog = number, closing
        source = GLib.io_add_watch(ours.fileno(), GLib.PRIORITY_DEFAULT, _INCOMING, result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tv", action="store_true")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args()
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C in a terminal is for the application.
    os.umask(0o077)
    link = socket.socket(fileno=os.dup(0))
    if link.type != socket.SOCK_SEQPACKET:
        return 1
    link.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4 * files.LIMIT)
    Worker(link, args.files, args.tv or bigscreen_mode("Auto")).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
