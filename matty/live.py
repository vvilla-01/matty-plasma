"""The application's side of live streams and videos: plain pictures and sound from a separate process."""

import json
import mmap
import os
import re
import socket
import subprocess
from array import array
from fcntl import F_GET_SEALS, F_SEAL_GROW, F_SEAL_SHRINK, fcntl
from threading import Event, Lock, Thread
from time import monotonic

from PySide6.QtCore import QRect, QSize
from PySide6.QtMultimedia import QVideoFrame, QVideoFrameFormat

from .decoder import helper, start
from .raw_video import PLANES, rows, unpack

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
    "play": "Can't play this video.",
}
STOPPED = "The video helper stopped."
_FIXED = F_SEAL_SHRINK | F_SEAL_GROW
# Messages read in a second, far above what any video needs. Each full KiB counts as another one.
_RATE = 1000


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


def follow(Gst, pipe, meter, volume, gain):
    """Handle what the sound output reported. Returns whether it still works and its new delay in ms, or None."""
    bus = pipe.get_bus()
    latency = False
    for _ in range(24):
        message = bus.pop_filtered(
            Gst.MessageType.ERROR
            | Gst.MessageType.EOS
            | Gst.MessageType.ELEMENT
            | Gst.MessageType.LATENCY
            | Gst.MessageType.ASYNC_DONE
        )
        if not message:
            break
        if message.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS):
            return False, None
        if message.type in (Gst.MessageType.LATENCY, Gst.MessageType.ASYNC_DONE):
            latency = True
            continue
        if meter is not None and message.src == meter:
            level = message.get_structure()
            if level and level.has_name("level"):
                channels = level.get_value("rms")
                if channels:
                    rms = 10 ** (min(0.0, max(channels)) / 20)
                    volume.set_property(
                        "volume", gain.update(rms, level.get_value("duration") / Gst.SECOND)
                    )
    if latency:
        pipe.recalculate_latency()
        query = Gst.Query.new_latency()
        if pipe.query(query):
            return True, min(1000, query.parse_latency()[1] // Gst.MSECOND)
    return True, None


def _choose(kind, name):
    """One of Qt's own names. The helper cannot pass anything else."""
    return kind[name] if name in kind.__members__ else next(iter(kind))


def live_format(message):
    """What the live helper announces: always 8 bit 4:2:0."""
    spaces = {709: "ColorSpace_BT709", 601: "ColorSpace_BT601", 2020: "ColorSpace_BT2020"}
    return dict(
        w=message["w"],
        h=message["h"],
        pixels="Format_YUV420P",
        space=spaces.get(message["matrix"]),
        range="ColorRange_Full" if message["full"] is True else "",
    )


def video_format(message):
    """Check the announced picture layout before touching any of its memory."""
    width, height = message["w"], message["h"]
    if message["pixels"] not in PLANES:
        raise ValueError("Unknown pixel format")
    rows(message["pixels"], width, height)
    known = QVideoFrameFormat
    fmt = known(QSize(width, height), known.PixelFormat[message["pixels"]])
    fmt.setColorSpace(_choose(known.ColorSpace, message.get("space")))
    fmt.setColorTransfer(_choose(known.ColorTransfer, message.get("transfer")))
    fmt.setColorRange(_choose(known.ColorRange, message.get("range")))
    light = message.get("light", 0)
    if type(light) in (int, float) and 0 < light <= 10000:
        fmt.setMaxLuminance(light)
    view = message.get("view")
    if view:
        x, y, w, h = view
        if any(type(n) is not int for n in view) or not (
            0 <= x < x + w <= width and 0 <= y < y + h <= height
        ):
            raise ValueError("Invalid video frame size")
        fmt.setViewport(QRect(x, y, w, h))
    return fmt


def picture(fmt, raw):
    """Copy packed planes. Qt then owns a frame that the helper cannot reach."""
    frame = QVideoFrame(fmt)
    if not frame.map(QVideoFrame.MapMode.WriteOnly):
        raise ValueError("Could not allocate a video frame")
    try:
        planes = rows(fmt.pixelFormat().name, fmt.frameWidth(), fmt.frameHeight())
        if frame.planeCount() != len(planes):
            raise ValueError("Invalid video frame layout")
        position = 0
        for plane, (row, count) in enumerate(planes):
            position = unpack(frame.bits(plane), frame.bytesPerLine(plane), raw, position, row, count)
    finally:
        frame.unmap()
    return frame


class Peer:
    """One helper process for one stream or video. Its thread reports through the two callbacks."""

    HELPER = ()

    def __init__(self, event, frame):
        self.event, self.frame = event, frame
        self.closed = False
        self.ending = Event()
        self.sending = Lock()
        self.once = set()
        self.format = self.pixels = None
        name, module, *args = self.HELPER
        command, env = helper(name, module)
        self.link, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.sound, output = os.pipe()
        try:
            self.process = start(
                [*command, *args], stdin=theirs, stdout=output, stderr=subprocess.DEVNULL, env=env, cwd="/"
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

    def tell(self, op, fd=None, **values):
        rights = [] if fd is None else [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array("i", [fd]))]
        with self.sending:
            if not self.closed:
                try:
                    message = json.dumps({"op": op, **values}).encode()
                    self.link.sendmsg([message], rights, socket.MSG_DONTWAIT)
                except OSError:
                    pass  # The reader notices a helper that stopped.

    def _layout(self, message, fd):
        self.format = fmt = video_format(message)
        planes = rows(fmt.pixelFormat().name, fmt.frameWidth(), fmt.frameHeight())
        self.size = sum(row * count for row, count in planes)
        # The helper may still write, which could only spoil its own picture.
        # It must not be able to shrink memory while it is being read.
        length = os.fstat(fd).st_size
        if fcntl(fd, F_GET_SEALS) & _FIXED != _FIXED or not self.size <= length <= 8 * self.size:
            raise ValueError("Invalid video frame memory")
        if self.pixels:
            self.pixels.close()
        self.pixels = mmap.mmap(fd, length, prot=mmap.PROT_READ)

    def _picture(self, message):
        slot = message["slot"]
        if type(slot) is not int or slot < 0 or (slot + 1) * self.size > len(self.pixels):
            raise ValueError("Invalid video frame")
        with memoryview(self.pixels) as pixels:
            frame = picture(self.format, pixels[slot * self.size : (slot + 1) * self.size])
        self.tell("done", slot=slot)
        return frame

    def _message(self, message, fds):
        raise NotImplementedError

    def _first(self, what):
        """These start something, which a broken helper must not do again and again."""
        if what in self.once:
            raise ValueError("Repeated message")
        self.once.add(what)

    def _read(self):
        spent, begun = 0, monotonic()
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
                        self._message(json.loads(data), fds)
                finally:
                    for fd in fds:
                        os.close(fd)
                spent += 1 + len(data) // 1024
                if spent >= _RATE:
                    # Leave the interface time for everything else.
                    self.ending.wait(max(0, begun + 1 - monotonic()))
                    spent, begun = 0, monotonic()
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
            self.ending.set()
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


class LivePeer(Peer):
    HELPER = "matty-plasma-live", "live_worker"

    def _message(self, message, fds):
        op = message["op"]
        if op == "video":
            self._layout(live_format(message), fds[0])
        elif op == "frame":
            self.frame(self._picture(message))
        elif op == "offer":
            text = message["sdp"]
            if (
                not isinstance(text, str)
                or not text.isascii()
                or len(text) > 65536
                or not re.match(r"v=0\r?\n", text)
            ):
                raise ValueError("Invalid offer")
            self._first(op)
            self.event("offer", text)
        elif op == "media":
            if message["kind"] in ("audio", "video") and message["kind"] not in self.once:
                self._first(message["kind"])
                self.event("media", message["kind"])
        elif op == "stats":
            counters = message["counters"]
            if len(counters) <= 64:
                self.event("stats", {k[:64]: v for k, v in counters.items() if type(v) is int})
        elif op == "failed":
            self.event("failed", REASONS.get(message["why"], STOPPED))
