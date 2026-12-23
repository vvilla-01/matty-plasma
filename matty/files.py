"""The person's files, through a helper that opens nothing but what they pick.

The packaged application may not open, list or create anything in the home
folder besides its own settings and cache. A helper in an SELinux domain of
its own shows the desktop's file dialog and hands over the chosen files, open
for reading. To save, the application writes into a pipe, and the helper puts
the finished file where the person wanted it. A source checkout does the same
without SELinux.
"""

import json
import os
import select
import socket
import subprocess
import sys
import time
from array import array
from contextlib import suppress
from pathlib import Path

from .local_files import MAX_FILES, Opened

HELPER = "/usr/libexec/matty-plasma-files"
WORKER = Path(__file__).with_name("files_worker.py")
LIMIT = 65536
STOPPED = "The files helper stopped. Restart Matty to choose files."


def receive(link):
    """One message and the open files that came with it."""
    data, extra, _, _ = link.recvmsg(LIMIT, socket.CMSG_SPACE(4 * MAX_FILES), socket.MSG_CMSG_CLOEXEC)
    fds = array("i")
    for level, kind, value in extra:
        if (level, kind) == (socket.SOL_SOCKET, socket.SCM_RIGHTS):
            fds.frombytes(value[: len(value) - len(value) % fds.itemsize])
    return data, list(fds)


def send(link, message, fds=()):
    data = json.dumps(message, ensure_ascii=False).encode()
    if len(data) > LIMIT:
        raise ValueError("Too much for one message.")
    rights = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array("i", fds))] if fds else []
    link.sendmsg([data], rights)


def named(rows, fds):
    """Files with their names. Takes over the descriptors, also after an error."""
    files, fds = [], list(fds)
    try:
        for row in rows:
            name, folder = row["name"], row.get("folder", "")
            files.append(Opened(fds.pop(0), name, folder))
    finally:
        for fd in fds:
            os.close(fd)
    return files


class Saving:
    """A new file that the helper keeps out of sight until all of it has arrived."""

    def __init__(self, files, ticket, name, pipe):
        self.files, self.ticket, self.name = files, ticket, name
        self.size = 0
        self.pipe = pipe
        self.decided = False

    def write(self, data):
        view = memoryview(data)
        while view:
            view = view[os.write(self.pipe, view) :]
        self.size += len(data)

    def _end(self):
        if self.pipe >= 0:
            os.close(self.pipe)
            self.pipe = -1

    def commit(self, done):
        """done gets an empty text once the file is in place, or what went wrong."""
        self._end()
        self.decided = True
        self.files.request(lambda _, __, error: done(error), "commit", ticket=self.ticket, size=self.size)

    def cancel(self):
        self._end()
        self.decided = True
        self.files.request(lambda *_: None, "cancel", ticket=self.ticket)

    def __del__(self):
        with suppress(Exception):  # Also while Python itself ends.
            if not self.decided:
                self.cancel()


class Files:
    """All calls come from the thread of the interface."""

    def __init__(self):
        self.link = self.process = self._notifier = None
        self.number = 0
        self.waiting = {}
        self.late = []
        self.changed = None  # Called with new desktop settings.
        self.dialogs = 0
        self.watcher = lambda: None  # Weakly refers to who wants to know about open dialogs.
        self.names = (), False  # The files on the command line, and whether it asks for the TV layout.

    def start(self):
        """The launcher calls this while it can still start the helper."""
        if self.link is not None:
            return
        arguments, tv = self.names
        packaged = Path(__file__).parent == Path("/usr/share/matty-plasma/matty")
        command = [HELPER] if packaged else [sys.executable, "-BsP", str(WORKER)]
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        ours.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4 * LIMIT)
        with theirs:
            try:
                self.process = subprocess.Popen(
                    [*command, *(["--tv"] if tv else []), "--", *arguments],
                    stdin=theirs,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL if packaged else None,
                )
            except OSError:
                pass  # Every request then fails.
        self.link = ours

    def close(self):
        if self.link is not None:
            if self._notifier is not None:
                self._notifier.setEnabled(False)
                self._notifier = None
            self.link.close()
            self.link = None

    def _send(self, done, op, values):
        self.start()
        self.number += 1
        self.waiting[self.number] = done
        send(self.link, dict(values, id=self.number, op=op))
        return self.number

    def _receive(self, only=0):
        """Handle one message. An answer that arrives during a wait for another one stays for later."""
        try:
            data, fds = receive(self.link)
        except TimeoutError:
            raise
        except OSError:
            data, fds = b"", []
        if not data:
            waiting, self.waiting = self.waiting, {}
            self.close()
            # A later request starts a new helper, where that is possible.
            for done in waiting.values():
                done([], {}, STOPPED)
            return False
        try:
            message = json.loads(data)
            number = message["id"]
            files = named(message.get("files", []), fds)
        except (ValueError, KeyError, TypeError, IndexError):
            return True
        if number and number == only or not only:
            self._deliver(number, files, message)
        else:
            self.late.append((number, files, message))
        return True

    def _deliver(self, number, files, message):
        if not number:
            if self.changed and "desktop" in message:
                self.changed(message["desktop"])
        elif done := self.waiting.pop(number, None):
            done(files, message, message.get("error", ""))

    def _ready(self):
        # A wait for an answer may have taken this message after Qt saw it, and reading again would block.
        if self.link is not None and select.select([self.link], [], [], 0)[0]:
            self._receive()

    def _catch_up(self):
        late, self.late = self.late, []
        for number, files, message in late:
            self._deliver(number, files, message)

    def request(self, done, op, **values):
        """Ask and return at once. done gets the files, the whole answer and an error text."""
        try:
            self._send(done, op, values)
        except OSError:
            self.waiting.pop(self.number, None)
            return done([], {}, STOPPED)
        self.listen()

    def listen(self):
        """Take answers and news from the event loop, once there is one."""
        from PySide6.QtCore import QSocketNotifier

        if self._notifier is None and self.link is not None:
            self._notifier = QSocketNotifier(self.link.fileno(), QSocketNotifier.Type.Read)
            self._notifier.activated.connect(self._ready)

    def ask(self, op, timeout=5, **values):
        """The answer to something that nobody has to decide first. ValueError if it was refused."""
        result = []
        try:
            number = self._send(lambda *answer: result.append(answer), op, values)
            until = time.monotonic() + timeout
            while not result:
                self.link.settimeout(max(0.01, until - time.monotonic()))
                try:
                    if not self._receive(number):
                        break
                finally:
                    if self.link is not None:
                        self.link.settimeout(None)
                if time.monotonic() > until:
                    raise TimeoutError
        except TimeoutError:
            self.waiting.pop(self.number, None)
            raise ValueError("Opening this file took too long. Try again.") from None
        except OSError:
            self.waiting.pop(self.number, None)
            raise ValueError(STOPPED) from None
        if self.late:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(0, self._catch_up)
        files, message, error = result[0]
        if error:
            raise ValueError(error)
        return files, message

    # What the application needs.

    def prepare(self):
        """Create Matty's own folders, which the packaged application cannot."""
        self.ask("prepare", timeout=20)

    def argument(self, path):
        """A file from the command line of this start."""
        return self.ask("argument", path=str(path))[0][0]

    def _show(self, done, op, **values):
        """Ask something that covers the application with a dialog."""

        def count(change):
            self.dialogs += change
            if watcher := self.watcher():
                watcher()

        def answered(*answer):
            count(-1)
            done(*answer)

        count(1)
        self.request(answered, op, **values)

    def choose(self, kind, done, folder=""):
        """Show the desktop's dialog. done gets the files, none if it was closed, and an error text.

        There can be both, if the person chose several files and one of them cannot be read.
        """

        def answer(files, message, error):
            done(files, error or message.get("problem", ""))

        self._show(answer, "choose", kind=kind, folder=folder)

    def received(self, key, dropped=False):
        """Files that another program offered with a paste or a drag, and what is wrong with one of them.

        A drag may leave out a file that cannot be read, and may come from a hidden folder.
        """
        files, message = self.ask("received", key=key, dropped=dropped)
        return files, message.get("problem", "")

    def save(self, kind, name, done):
        """Ask where to save. done gets a Saving, or None, and an error text."""

        def answer(files, message, error):
            saving = None
            if files:
                file = files[0]
                saving = Saving(self, message["ticket"], file.name, os.dup(file.fd))
            done(saving, error)

        self._show(answer, "save", kind=kind, name=name)

    def keep(self, name):
        """A new video in Downloads, without a dialog. Only on a TV."""
        files, message = self.ask("keep", name=name)
        return Saving(self, message["ticket"], files[0].name, os.dup(files[0].fd))

    def pick(self, style, taken, done):
        """The media picker for a remote control. done gets files, whether to show the dialog, and an error."""

        def answer(files, message, error):
            done(files, message.get("other") is True, error or message.get("problem", ""))

        self._show(answer, "pick", style=style, taken=taken)

    def dismiss(self):
        """Close a dialog that nobody waits for any more."""
        if self.link is not None and self.waiting:
            self.request(lambda *_: None, "dismiss")

    def desktop(self):
        """Colors, fonts and other appearance settings of the desktop, by file name."""
        return self.ask("desktop")[1]["desktop"]


desktop_files = Files()
