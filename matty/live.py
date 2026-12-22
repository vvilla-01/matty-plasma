"""The application's side of a live stream: plain pictures and sound from a separate process."""

import json
import mmap
import os
import re
import socket
import subprocess
from array import array
from fcntl import F_GET_SEALS, F_SEAL_GROW, F_SEAL_SHRINK, fcntl
from threading import Lock, Thread

from PySide6.QtCore import QSize
from PySide6.QtMultimedia import QVideoFrame, QVideoFrameFormat

from .decoder import helper

# GStreamer only carries sound in this one fixed format from here to the output.
SAMPLES = "audio/x-raw,format=S16LE,rate=48000,channels=2,layout=interleaved"
REASONS = {
    "missing": "Live video needs GStreamer WebRTC and libnice-gstreamer1.",
    "offer": "Could not prepare a WebRTC offer.",
    "answer": "Broadcast Box sent an invalid session description.",
    "decode": "Could not decode the live stream.",
    "format": "Could not read the live video format.",
    "ended": "The stream ended or a media decoder is unavailable.",
    "reach": "WebRTC could not reach Broadcast Box.",
}
STOPPED = "The live video helper stopped."
_FIXED = F_SEAL_SHRINK | F_SEAL_GROW


def load_gst():
    import gi

    gi.require_version("Gst", "1.0")
    from gi.repository import Gst

    Gst.init(None)
    return Gst


def live_output(_bin, sink):
    # Pulse clock estimates on PipeWire can jump by an output quantum.
    # The default second skew controller turned those estimates into
    # 20-80 ms holes even with continuous PCM. Let RTP track sender drift
    # and keep the sink clocked, without another skip/repeat controller.
    factory = sink.get_factory()
    if factory and factory.get_name() == "pulsesink":
        sink.set_property("slave-method", 2)  # GST_AUDIO_BASE_SINK_SLAVE_NONE


def sound(Gst, fd, sink="autoaudiosink name=output"):
    """Play the helper's samples. It has no connection to the sound server, nor to the microphone."""
    meter = "level name=meter interval=80000000 ! " if Gst.ElementFactory.find("level") else ""
    pipe = Gst.parse_launch(
        # Samples arrive when they are due, but a busy computer can pass some on
        # late. The output holds enough to play those without a gap, so only a
        # real interruption may change their even spacing.
        f"fdsrc name=samples fd={fd} blocksize=3840 is-live=true do-timestamp=true ! "
        "rawaudioparse use-sink-caps=false format=pcm pcm-format=s16le sample-rate=48000 num-channels=2 ! "
        "audiorate name=pace skip-to-first=true tolerance=120000000 ! "
        "queue name=pcm max-size-time=500000000 max-size-buffers=0 max-size-bytes=0 ! "
        f"audioconvert ! audioresample ! {meter}volume name=vol ! {sink}"
    )
    output = pipe.get_by_name("output")
    if output is not None and hasattr(output, "get_by_name"):
        # Let GStreamer choose the device, including in an AppVM.
        output.connect("element-added", live_output)
    return pipe


def video_format(message):
    """Check the announced picture layout before touching any of its memory."""
    width, height = message["w"], message["h"]
    if type(width) is not int or type(height) is not int:
        raise ValueError("Invalid live frame size")
    if not (0 < width <= 16384 and 0 < height <= 16384 and width * height <= 16777216):
        raise ValueError("Invalid live frame size")
    fmt = QVideoFrameFormat(QSize(width, height), QVideoFrameFormat.PixelFormat.Format_YUV420P)
    space = QVideoFrameFormat.ColorSpace
    spaces = {709: space.ColorSpace_BT709, 601: space.ColorSpace_BT601, 2020: space.ColorSpace_BT2020}
    if message["matrix"] in spaces:
        fmt.setColorSpace(spaces[message["matrix"]])
    if message["full"] is True:
        fmt.setColorRange(QVideoFrameFormat.ColorRange.ColorRange_Full)
    return fmt


def picture(fmt, raw):
    """Copy packed 4:2:0 planes. Qt then owns a frame that the helper cannot reach."""
    frame = QVideoFrame(fmt)
    if not frame.map(QVideoFrame.MapMode.WriteOnly):
        raise ValueError("Could not allocate a video frame")
    try:
        width, height = fmt.frameWidth(), fmt.frameHeight()
        pos = 0
        for plane in range(3):
            row, rows = (width, height) if not plane else ((width + 1) // 2, (height + 1) // 2)
            dest, pitch = frame.bits(plane), frame.bytesPerLine(plane)
            if pitch < row or pos + rows * row > len(raw) or (rows - 1) * pitch + row > len(dest):
                raise ValueError("Invalid live frame layout")
            if pitch == row:
                dest[: rows * row] = raw[pos : pos + rows * row]
                pos += rows * row
            else:
                # Qt may pad each row.
                for y in range(rows):
                    dest[y * pitch : y * pitch + row] = raw[pos : pos + row]
                    pos += row
    finally:
        frame.unmap()
    return frame


class LivePeer:
    """One helper process for one stream. Its thread reports through the two callbacks."""

    def __init__(self, event, frame):
        self.event, self.frame = event, frame
        self.closed = False
        self.sending = Lock()
        self.format = self.pixels = None
        command, env = helper("matty-plasma-live", "live_worker")
        self.link, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.sound, output = os.pipe()
        try:
            self.process = subprocess.Popen(
                command, stdin=theirs, stdout=output, stderr=subprocess.DEVNULL, env=env, cwd="/"
            )
        except BaseException:
            self.link.close()
            os.close(self.sound)
            raise
        finally:
            theirs.close()
            os.close(output)
        self.link.settimeout(None)
        self.reader = Thread(name="Matty live picture", target=self._read, daemon=True)
        self.reader.start()

    def tell(self, op, **values):
        with self.sending:
            if not self.closed:
                try:
                    self.link.send(json.dumps({"op": op, **values}).encode(), socket.MSG_DONTWAIT)
                except OSError:
                    pass  # The reader notices a helper that stopped.

    def _layout(self, message, fd):
        self.format = fmt = video_format(message)
        width, height = fmt.frameWidth(), fmt.frameHeight()
        self.size = width * height + 2 * ((width + 1) // 2) * ((height + 1) // 2)
        # The helper may still write, which could only spoil its own picture.
        # It must not be able to shrink memory while it is being read.
        length = os.fstat(fd).st_size
        if fcntl(fd, F_GET_SEALS) & _FIXED != _FIXED or not self.size <= length <= 8 * self.size:
            raise ValueError("Invalid live frame memory")
        if self.pixels:
            self.pixels.close()
        self.pixels = mmap.mmap(fd, length, prot=mmap.PROT_READ)

    def _message(self, data, fds):
        message = json.loads(data)
        op = message["op"]
        if op == "video":
            self._layout(message, fds[0])
        elif op == "frame":
            slot = message["slot"]
            if type(slot) is not int or slot < 0 or (slot + 1) * self.size > len(self.pixels):
                raise ValueError("Invalid live frame")
            with memoryview(self.pixels) as pixels:
                frame = picture(self.format, pixels[slot * self.size : (slot + 1) * self.size])
            self.tell("done", slot=slot)
            self.frame(frame)
        elif op == "offer":
            text = message["sdp"]
            if (
                not isinstance(text, str)
                or not text.isascii()
                or len(text) > 65536
                or not re.match(r"v=0\r?\n", text)
            ):
                raise ValueError("Invalid offer")
            self.event("offer", text)
        elif op == "media":
            if message["kind"] in ("audio", "video"):
                self.event("media", message["kind"])
        elif op == "stats":
            self.event("stats", {k: v for k, v in message["counters"].items() if type(v) is int})
        elif op == "failed":
            self.event("failed", REASONS.get(message["why"], STOPPED))

    def _read(self):
        try:
            while True:
                data, extra, _, _ = self.link.recvmsg(131072, socket.CMSG_SPACE(4), socket.MSG_CMSG_CLOEXEC)
                fds = array("i")
                for level, kind, value in extra:
                    if (level, kind) == (socket.SOL_SOCKET, socket.SCM_RIGHTS):
                        fds.frombytes(value[: len(value) - len(value) % fds.itemsize])
                try:
                    if not data:
                        break
                    if not self.closed:
                        self._message(data, fds)
                finally:
                    for fd in fds:
                        os.close(fd)
        except Exception:
            pass  # Broken memory, messages or connections all end this stream.
        if not self.closed:
            self.event("failed", STOPPED)

    def close(self):
        """Let the helper say goodbye to the server, but never wait for it here."""
        with self.sending:
            if self.closed:
                return
            self.closed = True
            self.link.shutdown(socket.SHUT_RDWR)

        def finish():
            try:
                self.process.wait(1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

        self.reader.join()
        self.link.close()
        os.close(self.sound)
        if self.pixels:
            self.pixels.close()
        Thread(name="Matty live end", target=finish).start()
