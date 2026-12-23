"""Decode pictures and videos for Matty, away from its session and files.

The application sends bytes in memory over a private socket and gets plain
pixels back. Nothing here can open a connection, write a file or see an account.
"""

import json
import os
import socket
import sys
from array import array
from fcntl import F_ADD_SEALS, F_SEAL_GROW, F_SEAL_SEAL, F_SEAL_SHRINK, F_SEAL_WRITE, fcntl

if __package__:
    from .confine import confine
else:
    here = os.path.dirname(os.path.abspath(__file__))
    # Not this directory. Its module names must not shadow others.
    sys.path[:] = [os.path.dirname(here), *(p for p in sys.path if p != here)]
    from matty.confine import confine

MIB = 1024 * 1024
KINDS = ("png", "gif", "jpeg", "webp", "avif", "bmp")
DEMUXERS = ("mov", "matroska", "avi", "ogg", "flv", "asf", "mpeg")
MOVIES = 80


def receive(link):
    data, extra, flags, _ = link.recvmsg(65536, socket.CMSG_SPACE(4), socket.MSG_CMSG_CLOEXEC)
    fds = array("i")
    for level, kind, value in extra:
        if (level, kind) == (socket.SOL_SOCKET, socket.SCM_RIGHTS):
            fds.frombytes(value[: len(value) - len(value) % fds.itemsize])
    return data, list(fds)


def send(link, message, fd=None):
    rights = [] if fd is None else [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array("i", [fd]))]
    link.sendmsg([json.dumps(message, separators=(",", ":")).encode()], rights)


class Pictures:
    def __init__(self, link):
        from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
        from PySide6.QtGui import QImage, QImageIOHandler, QImageReader

        self.link = link
        self.movies = {}
        self.Buffer, self.ReadOnly = QBuffer, QIODevice.OpenModeFlag.ReadOnly
        self.Rotate = QImageIOHandler.Transformation.TransformationRotate90
        self.Size, self.Qt, self.Image, self.Reader = QSize, Qt, QImage, QImageReader

    def reader(self, data, kind, box=None, area=0):
        source = self.Buffer()
        source.setData(data)
        source.open(self.ReadOnly)
        reader = self.Reader(source, kind.encode()) if kind else self.Reader(source)
        reader.setDecideFormatFromContent(not kind)
        reader.setAutoTransform(True)
        size = reader.size()
        if area and not size.isEmpty():
            width, height = size.width(), size.height()
            scale = min(1, (area / (width * height)) ** 0.5, 16384 / max(width, height))
            if scale < 1:
                reader.setScaledSize(self.Size(max(1, int(width * scale)), max(1, int(height * scale))))
        if box and not size.isEmpty() and max(size.width() / box[0], size.height() / box[1]) > 1:
            turned = bool(reader.transformation() & self.Rotate)
            limit = self.Size(*(reversed(box) if turned else box))
            size = size.scaled(limit, self.Qt.AspectRatioMode.KeepAspectRatio)
            reader.setScaledSize(size.expandedTo(self.Size(1, 1)))
        return source, reader

    def reply(self, image, message):
        alpha = image.hasAlphaChannel()
        form = self.Image.Format
        image = image.convertToFormat(form.Format_ARGB32_Premultiplied if alpha else form.Format_RGB32)
        width, height = image.width(), image.height()
        pixels = memoryview(image.constBits())
        if image.isNull() or len(pixels) != width * height * 4:
            raise ValueError
        fd = os.memfd_create("matty-pixels", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        try:
            pos = 0
            while pos < len(pixels):
                pos += os.write(fd, pixels[pos:])
            fcntl(fd, F_ADD_SEALS, F_SEAL_SHRINK | F_SEAL_GROW | F_SEAL_WRITE | F_SEAL_SEAL)
            send(self.link, message | {"w": width, "h": height, "alpha": alpha}, fd)
        finally:
            os.close(fd)

    def still(self, request, data):
        source, reader = self.reader(data, request["kind"], request.get("box"), request.get("area"))
        size = reader.size()
        if size.isEmpty() or size.width() * size.height() > request["pixels"]:
            raise ValueError
        cmyk = reader.imageFormat() == self.Image.Format.Format_CMYK8888
        self.reply(reader.read(), {"cmyk": cmyk})

    def open(self, request, data):
        if len(self.movies) >= MOVIES:
            raise ValueError
        source, reader = self.reader(data, request["kind"], request.get("box"))
        size, count = reader.size(), reader.imageCount()
        self.movies[request["movie"]] = [data, request, source, reader, 0, 0]
        send(self.link, {"w": size.width(), "h": size.height(), "frames": count})

    def next(self, request):
        movie = self.movies[request["movie"]]
        data, opened, source, reader, index, repeats = movie
        image = reader.read()
        if image.isNull():
            loops = reader.loopCount()
            if not index or index == 1 or 0 <= loops <= repeats:
                send(self.link, {"end": True})
                return
            source, reader = self.reader(data, opened["kind"], opened.get("box"))
            index, repeats = 0, repeats + 1
            image = reader.read()
        delay = reader.nextImageDelay()
        movie[2:] = source, reader, index + 1, repeats
        self.reply(image, {"index": index, "delay": delay})

    def run(self):
        while True:
            message, fds = receive(self.link)
            try:
                if not message:
                    return
                request = json.loads(message)
                data = b""
                if fds:
                    size = os.fstat(fds[0]).st_size
                    data = os.pread(fds[0], size, 0)
                try:
                    match request["op"]:
                        case "still":
                            self.still(request, data)
                        case "open":
                            self.open(request, data)
                        case "next":
                            self.next(request)
                        case "close":
                            self.movies.pop(request["movie"], None)
                except (ValueError, KeyError, TypeError, MemoryError, OSError):
                    send(self.link, {"error": True})
            finally:
                for fd in fds:
                    os.close(fd)


def frame(kind, box):
    """Replace this process with FFmpeg: one picture from descriptor 0, as plain RGB, to descriptor 1."""
    if kind not in DEMUXERS:
        raise ValueError
    command = [
        "/usr/bin/ffmpeg -v quiet -nostdin -max_alloc 268435456 -filter_threads 1 -threads 2 -hwaccel none",
        f"-protocol_whitelist fd -f {kind} -fd 0 -i fd:",
        "-map 0:V:0 -frames:v 1 -an -sn -dn",
        f"-vf scale=min(iw\\,{box}):min(ih\\,{box}):force_original_aspect_ratio=decrease",
        "-c:v ppm -f image2pipe pipe:1",
    ]
    os.execve("/usr/bin/ffmpeg", " ".join(command).split(), {"LC_ALL": "C", "PATH": "/usr/bin"})


def main(args, read=()):
    if args[:1] == ["frame"] and len(args) == 3:
        confine(read=read, memory=3072 * MIB, output=64 * MIB, cpu=10, execute=True)
        frame(args[1], max(16, min(2160, int(args[2]))))
    if args == ["play"]:
        from matty.play_worker import play

        play(read)
    if args != ["pictures"]:
        return 1
    with socket.socket(fileno=os.dup(0)) as link:
        pictures = Pictures(link)
        confine(read=read, memory=2048 * MIB)
        try:
            pictures.run()
        except (BrokenPipeError, ConnectionResetError):
            pass
    return 0


if __name__ == "__main__":
    # A private runtime of a user install lies outside the system directories.
    sys.exit(main(sys.argv[1:], [p for p in sys.path if p.startswith("/")]))
