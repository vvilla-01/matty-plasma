"""Hand untrusted pictures and video frames to a separate process and take back plain pixels.

This is the only way encoded bytes from other people become a QImage in Matty.
The process holding the login never runs an image or video codec on them.
"""

import atexit
import json
import os
import re
import socket
import subprocess
import sys
from array import array
from concurrent.futures import Future
from fcntl import F_ADD_SEALS, F_GET_SEALS, F_SEAL_GROW, F_SEAL_SEAL, F_SEAL_SHRINK, F_SEAL_WRITE, fcntl
from pathlib import Path
from queue import SimpleQueue
from threading import Lock, Thread

from PySide6.QtGui import QImage

from .picture_info import probe

HELPERS = Path("/usr/libexec")
PACKAGED = Path("/usr/share/matty-plasma/matty")
SEALS = F_SEAL_SHRINK | F_SEAL_GROW | F_SEAL_WRITE | F_SEAL_SEAL
PIXELS = 40_000_000
FAILURES = (OSError, ValueError, KeyError, TypeError)
DEMUXERS = dict(mp4="mov", mkv="matroska", ogv="ogg", wmv="asf")


def helper(name, module):
    """The packaged helper enters its own SELinux domain. A checkout runs the same code without one."""
    here = Path(__file__).resolve().parent
    env = {"PATH": "/usr/bin:/bin", "HOME": "/", "LC_ALL": "C.UTF-8", "QT_QPA_PLATFORM": "offscreen"}
    if here == PACKAGED:
        return [str(HELPERS / name)], env
    for key in ("LD_LIBRARY_PATH", "PYTHONPATH"):
        if key in os.environ:
            env[key] = os.environ[key]
    return [sys.executable, "-BsP", str(here / (module + ".py"))], env


class _Starter:
    """Start every helper from one thread that lasts as long as this process.

    The kernel ends a helper together with the thread that started it.
    """

    def __init__(self):
        self.lock = Lock()
        self.jobs = None

    def __call__(self, command, **options):
        with self.lock:
            if self.jobs is None:
                self.jobs = SimpleQueue()
                Thread(name="Matty helpers", target=self._run, daemon=True).start()
        job = Future()
        self.jobs.put((job, subprocess.Popen, command, options))
        return job.result()

    def _run(self):
        while True:
            job, launch, command, options = self.jobs.get()
            try:
                job.set_result(launch(command, **options))
            except BaseException as exc:
                job.set_exception(exc)
            del job


start = _Starter()


def sealed(data):
    fd = os.memfd_create("matty-media", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    try:
        view = memoryview(data)
        pos = 0
        while pos < len(view):
            pos += os.write(fd, view[pos:])
        fcntl(fd, F_ADD_SEALS, SEALS)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _image(raw, width, height, stride, form):
    # The copy owns its pixels. QImage otherwise keeps pointing into raw.
    return QImage(raw, width, height, stride, form).copy()


def _pixels(reply, fd, box):
    """box is the largest picture that was asked for, either way up, or the number of pixels."""
    width, height, alpha = reply["w"], reply["h"], reply["alpha"]
    if type(width) is not int or type(height) is not int or type(alpha) is not bool:
        raise ValueError("Invalid picture")
    if not (0 < width <= 65535 and 0 < height <= 65535 and width * height <= PIXELS):
        raise ValueError("Invalid picture size")
    if isinstance(box, int):
        fits = width * height <= box
    else:
        fits = min(width, height) <= min(box) and max(width, height) <= max(box)
    if not fits:
        raise ValueError("Unexpected picture size")
    size = width * height * 4
    # Only memory whose size can no longer change, read rather than mapped.
    if fcntl(fd, F_GET_SEALS) & SEALS != SEALS or os.fstat(fd).st_size != size:
        raise ValueError("Invalid picture data")
    raw = os.pread(fd, size, 0)
    if len(raw) != size:
        raise ValueError("Incomplete picture")
    form = QImage.Format.Format_ARGB32_Premultiplied if alpha else QImage.Format.Format_RGB32
    return _image(raw, width, height, width * 4, form)


def _within(size, box):
    """The largest answer an honest helper gives for a picture of this size."""
    if not box:
        return tuple(size)
    return tuple(max(1, min(n, max(size))) for n in box)


class Decoder:
    """One helper process. Started when needed, replaced after a crash, error or timeout."""

    def __init__(self, timeout=10):
        self.timeout = timeout
        self.lock = Lock()
        self.link = self.process = None
        self.starts = 0

    def _start(self):
        command, env = helper("matty-plasma-media", "decode_worker")
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with theirs:
            try:
                self.process = start(
                    [*command, "pictures"],
                    stdin=theirs,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=env,
                    cwd="/",
                )
            except BaseException:
                ours.close()
                raise
        ours.settimeout(self.timeout)
        self.link = ours
        self.starts += 1

    def _stop(self):
        link, self.link = self.link, None
        process, self.process = self.process, None
        if link:
            link.close()
        if process:
            process.kill()
            process.wait()

    def close(self):
        """Forget every picture. A later request starts a fresh process."""
        with self.lock:
            self._stop()

    def _receive(self):
        data, extra, _, _ = self.link.recvmsg(4096, socket.CMSG_SPACE(4), socket.MSG_CMSG_CLOEXEC)
        fds = array("i")
        for level, kind, value in extra:
            if (level, kind) == (socket.SOL_SOCKET, socket.SCM_RIGHTS):
                fds.frombytes(value[: len(value) - len(value) % fds.itemsize])
        return data, fds

    def request(self, message, data=None, box=0):
        """Return the reply and its picture, no larger than the box. Safe to call from any thread."""
        with self.lock:
            fds = ()
            try:
                if self.link is None:
                    self._start()
                rights = []
                source = sealed(data) if data is not None else -1
                try:
                    if source >= 0:
                        rights = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array("i", [source]))]
                    self.link.sendmsg([json.dumps(message).encode()], rights)
                finally:
                    if source >= 0:
                        os.close(source)
                answer, fds = self._receive()
                if not answer:
                    raise OSError("The picture helper stopped")
                reply = json.loads(answer)
                if not isinstance(reply, dict):
                    raise ValueError("Invalid reply")
                image = _pixels(reply, fds[0], box) if fds else QImage()
            except BaseException:
                self._stop()  # Never let a late reply answer the next request.
                raise
            finally:
                for fd in fds:
                    os.close(fd)
        if reply.get("error"):
            raise ValueError("Unreadable picture")
        return reply, image

    def notify(self, message):
        """Tell a running helper something that has no answer."""
        with self.lock:
            if self.link:
                try:
                    self.link.send(json.dumps(message).encode())
                except OSError:
                    self._stop()

    def picture(self, data, box=None, pixels=PIXELS, details=None):
        """Decode one upright picture, scaled down to fit the box. A null image on failure."""
        found = probe(data)
        if not found or found[1] * found[2] > pixels:
            return QImage()
        message = dict(op="still", kind=found[0], box=box, pixels=pixels)
        try:
            reply, image = self.request(message, data, _within(found[1:], box))
        except FAILURES:
            return QImage()
        if details is not None:
            details.update(cmyk=reply.get("cmyk") is True)
        return image

    def drawing(self, data, box):
        """Draw an SVG as large as the box allows. A null image on failure, also for one with text.

        Text needs fonts, which the helper has no use for otherwise.
        """
        try:
            return self.request(dict(op="draw", box=box), data, box)[1]
        except FAILURES:
            return QImage()

    def convert(self, data, area, pixels=400_000_000):
        """Decode a local file in any format the desktop knows, scaled down to an area."""
        try:
            return self.request(dict(op="still", kind=None, area=area, pixels=pixels), data, area)[1]
        except FAILURES:
            return QImage()


def _ppm(raw):
    header = re.match(rb"P6\n([1-9][0-9]{0,4}) ([1-9][0-9]{0,4})\n255\n", raw)
    if not header:
        return QImage()
    width, height = int(header[1]), int(header[2])
    pixels = raw[header.end() :]
    if width * height > PIXELS or len(pixels) != width * height * 3:
        return QImage()
    return _image(pixels, width, height, width * 3, QImage.Format.Format_RGB888)


def video_frame(source, kind, box=720, timeout=8, cancelled=None):
    """First picture of a recording in an open file. Each one gets a process of its own."""
    command, env = helper("matty-plasma-media", "decode_worker")
    kind = DEMUXERS.get(kind, kind)
    with os.fdopen(os.memfd_create("matty-frame", os.MFD_CLOEXEC), "w+b", buffering=0) as out:
        try:
            os.lseek(source, 0, os.SEEK_SET)
            with start(
                [*command, "frame", kind, str(box)],
                stdin=source,
                stdout=out,
                stderr=subprocess.DEVNULL,
                env=env,
                cwd="/",
            ) as process:
                try:
                    for _ in range(timeout * 20):
                        try:
                            process.wait(0.05)
                            break
                        except subprocess.TimeoutExpired:
                            if cancelled is not None and cancelled.is_set():
                                break
                finally:
                    if process.poll() is None:
                        process.kill()
                if process.wait():
                    return QImage()
            size = os.fstat(out.fileno()).st_size
            return _ppm(os.pread(out.fileno(), size, 0)) if size <= 64 * 1024 * 1024 else QImage()
        except OSError:
            return QImage()


# Pictures on screen, moving ones, and files being prepared never wait for each other.
pictures = Decoder()
movies = Decoder()
uploads = Decoder(timeout=20)


@atexit.register
def close():
    for decoder in (pictures, movies, uploads):
        decoder.close()
