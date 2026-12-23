"""Receive and decode one live stream for Matty, away from its session, files and sound server.

The application gets plain pictures in shared memory and plain sound through a
pipe. This process sees UDP packets and an SDP answer, but no address, login,
desktop bus, microphone or screen.
"""

import importlib
import json
import mmap
import os
import socket
import sys
from array import array
from fcntl import F_ADD_SEALS, F_SEAL_GROW, F_SEAL_SEAL, F_SEAL_SHRINK, fcntl
from pathlib import Path
from select import select
from threading import Event, Lock, Thread

if __package__:
    from .confine import MIB, confine
    from .raw_video import PIXELS
else:
    here = os.path.dirname(os.path.abspath(__file__))
    # Not this directory. Its module names must not shadow others.
    sys.path[:] = [os.path.dirname(here), *(p for p in sys.path if p != here)]
    from matty.confine import MIB, confine
    from matty.raw_video import PIXELS

AUDIO = (
    "application/x-rtp,media=audio,encoding-name=OPUS,payload=(int)111,"
    "clock-rate=(int)48000,encoding-params=(string)2,stereo=(string)1,sprop-stereo=(string)1,"
    "useinbandfec=(string)1"
)
VIDEO = ";".join(
    "application/x-rtp,media=video,clock-rate=(int)90000," + codec
    for codec in [
        "encoding-name=VP8,payload=(int)96",
        "encoding-name=H264,payload=(int)102,packetization-mode=(string)1,"
        "profile-level-id=(string)42e01f,level-asymmetry-allowed=(string)1",
        "encoding-name=H264,payload=(int)104,packetization-mode=(string)1,"
        "profile-level-id=(string)64001f,level-asymmetry-allowed=(string)1",
        "encoding-name=VP9,payload=(int)98",
        "encoding-name=AV1,payload=(int)45",
    ]
)
# Nothing else is ever loaded, so no other demuxer, decoder or source can be reached.
PLUGINS = """
coreelements webrtc nice dtls srtp sctp rtp rtpmanager udp opus opusparse audioconvert audioresample
audiorate app playback typefindfunctions videoconvertscale videoparsersbad vpx openh264 dav1d libav
""".split()
NEEDED = ("webrtcbin", "nicesrc", "appsink", "decodebin", "valve")
SAMPLES = "audio/x-raw,format=S16LE,rate=48000,channels=2,layout=interleaved"
SLOTS = 3
# Closed until the application listens, so that no backlog of old samples delays the rest.
_SOUND = f"{SAMPLES} ! valve name=heard drop=true drop-mode=forward-sticky-events ! fdsink name=output fd=1 sync=true async=false"


def load(plugins=PLUGINS, needed=NEEDED, modules=("Gst", "GstWebRTC", "GstSdp", "GstVideo")):
    """Load GStreamer without its plugin cache, scanner process or environment.

    Returns the modules in the given order. The first one is always Gst.
    """
    for name in [key for key in os.environ if key.startswith("GST_")]:
        del os.environ[name]
    os.environ.update(
        GST_PLUGIN_SYSTEM_PATH_1_0="",
        GST_PLUGIN_PATH_1_0="",
        GST_REGISTRY_UPDATE="no",
        GST_REGISTRY_FORK="no",
    )
    os.environ["GST_REGISTRY_1_0"] = "/dev/null/registry"
    # ORC would write machine code at run time. This process may never run such memory.
    os.environ["ORC_CODE"] = "backup"
    import gi

    for module in modules:
        gi.require_version(module, "1.0")
    loaded = [importlib.import_module("gi.repository." + module) for module in modules]
    Gst = loaded[0]
    Gst.init(None)
    for folder in (
        "/usr/lib64/gstreamer-1.0",
        *map(str, Path("/usr/lib").glob("*-linux-gnu/gstreamer-1.0")),
    ):
        for name in plugins:
            path = f"{folder}/libgst{name}.so"
            if os.path.exists(path):
                plugin = Gst.Plugin.load_file(path)
                Gst.Registry.get().add_plugin(plugin)
    if not all(Gst.ElementFactory.find(name) for name in needed):
        raise ImportError("Missing GStreamer WebRTC support")
    return loaded


def smooth_reports(peer):
    """Keep long-term A/V sync without stepping the clock at every relay report."""
    rtp = peer.get_by_name("rtpbin")
    if rtp is None:
        return
    # Each track's report may describe a different forwarding delay. Keep
    # sender drift tracking, but average eight reports, ignore small changes
    # and spread the rest over frames instead of a single discontinuity.
    for prop, value in (
        ("ts-offset-smoothing-factor", 8),
        ("min-ts-offset", 12_000_000),
        ("max-ts-offset-adjustment", 50_000),
    ):
        if rtp.find_property(prop):
            rtp.set_property(prop, value)


def timing_counters(pipe, Gst):
    """Only numeric counters. Never serialize caps, session descriptions, URLs or tags."""
    data = {}
    elements = pipe.iterate_recurse()
    while True:
        status, element = elements.next()
        if status != Gst.IteratorResult.OK:
            break
        factory = element.get_factory()
        name = factory.get_name() if factory else ""
        if name == "audiorate":
            for key in ("in", "add", "drop"):
                data["samples_" + key] = int(element.get_property(key))
        elif name in ("rtpjitterbuffer", "opusdec", "appsink"):
            stats = element.get_property("stats")
            if not stats:
                continue
            keys = {
                "rtpjitterbuffer": ("num-lost", "num-late"),
                "opusdec": ("plc-num-samples",),
                "appsink": ("rendered", "dropped"),
            }
            for field in keys[name]:
                if stats.has_field(field):
                    key = name + "_" + field
                    data[key] = data.get(key, 0) + int(stats.get_value(field))
    return data


class Pictures:
    """A few finished pictures in memory shared with the application, which copies each one out."""

    def __init__(self, tell):
        self.tell = tell
        self.lock = Lock()
        self.free = Event()
        self.layout = self.map = None
        self.waiting = set()

    def done(self, slot):
        with self.lock:
            self.waiting.discard(slot)
        self.free.set()

    def _room(self, layout):
        """Changing size drops the old memory. Its last pictures stay readable on the other side."""
        if layout != self.layout:
            width, height = layout[:2]
            size = width * height + 2 * ((width + 1) // 2) * ((height + 1) // 2)
            fd = os.memfd_create("matty-live", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
            try:
                os.ftruncate(fd, size * SLOTS)
                fcntl(fd, F_ADD_SEALS, F_SEAL_SHRINK | F_SEAL_GROW | F_SEAL_SEAL)
                self.map = mmap.mmap(fd, size * SLOTS)
                self.layout, self.size = layout, size
                with self.lock:
                    self.waiting.clear()
                self.tell(
                    {"op": "video", "w": width, "h": height, "matrix": layout[2], "full": layout[3]}, fd
                )
            finally:
                os.close(fd)

    def slot(self):
        with self.lock:
            self.free.clear()
            return next((i for i in range(SLOTS) if i not in self.waiting), None)

    def put(self, sample, video, stopped):
        info = video.VideoInfo.new_from_caps(sample.get_caps())
        buffer = sample.get_buffer()
        w, h, length = info.width, info.height, buffer.get_size()
        if not (0 < w <= 16384 and 0 < h <= 16384 and w * h <= 16777216 and length <= 67108864):
            raise ValueError("Invalid live frame size")
        layout = video.buffer_get_video_meta(buffer) or info
        offsets, strides = layout.offset, layout.stride
        colors, known = info.colorimetry, video.VideoColorMatrix
        matrix = {known.BT709: 709, known.BT601: 601, known.BT2020: 2020}.get(colors.matrix, 0)
        # GST_VIDEO_COLOR_RANGE_0_255 starts with a digit in GI.
        self._room((w, h, matrix, int(colors.range) == 1))
        while (slot := self.slot()) is None:
            if stopped.is_set():
                return
            self.free.wait(0.1)
        raw = memoryview(buffer.extract_dup(0, length))
        to = slot * self.size
        for plane in range(3):
            pos, stride = offsets[plane], strides[plane]
            row, rows = (w, h) if not plane else ((w + 1) // 2, (h + 1) // 2)
            if stride < row or pos < 0 or pos + (rows - 1) * stride + row > len(raw):
                raise ValueError("Invalid live frame layout")
            if stride == row:
                self.map[to : to + rows * row] = raw[pos : pos + rows * row]
                to += rows * row
            else:
                # The decoder may pad each row.
                for _ in range(rows):
                    self.map[to : to + row] = raw[pos : pos + row]
                    pos += stride
                    to += row
        with self.lock:
            self.waiting.add(slot)
        self.tell({"op": "frame", "slot": slot})


class Live:
    def __init__(self, link, loaded):
        self.link = link
        self.Gst, self.rtc, self.sdp, self.GstVideo = loaded
        self.sending = Lock()
        self.stopped = Event()
        self.pictures = Pictures(self.tell)
        self.pipe = self.pc = self.ice = self.gate = self.screen = self.reader = None
        self.heard = None
        self.hidden = False
        self.warm = Event()
        self.delay = 0
        self.failed = False

    def tell(self, message, fd=None):
        rights = [] if fd is None else [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array("i", [fd]))]
        with self.sending:
            try:
                self.link.sendmsg([json.dumps(message, separators=(",", ":")).encode()], rights)
            except OSError:
                self.stopped.set()

    def fail(self, reason):
        self.failed = True
        self.tell({"op": "failed", "why": reason})

    def start(self):
        Gst, rtc = self.Gst, self.rtc
        self.pipe = pipe = Gst.Pipeline.new(None)
        from gi.repository import GObject

        # Construct the ICE agent ourselves. In GStreamer 1.28 the default ICE
        # object's floating reference can be consumed by PyGObject on lookup.
        Gst.ElementFactory.make("webrtcbin")  # Register the concrete ICE class.
        self.ice = GObject.new(GObject.type_from_name("GstWebRTCNice"), name="ice")
        # Match the bridge's UDP-only ICE policy before gathering candidates.
        # Passive TCP candidates would start a listener on each interface.
        self.ice.set_property("ice-tcp", False)
        self.pc = pc = Gst.ElementFactory.make_with_properties("webrtcbin", ["ice-agent"], [self.ice])
        pipe.add(pc)
        pc.set_property("bundle-policy", rtc.WebRTCBundlePolicy.MAX_BUNDLE)
        # Give both tracks the same jitter budget for bursty Wi-Fi delivery.
        pc.set_property("latency", 300)
        smooth_reports(pc)
        self.ice.get_property("agent").set_property("upnp", False)
        pc.connect("pad-added", self.incoming)
        if pipe.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("Could not start GStreamer")
        for caps in (AUDIO, VIDEO):
            pc.emit(
                "add-transceiver", rtc.WebRTCRTPTransceiverDirection.RECVONLY, Gst.Caps.from_string(caps)
            )

        def offered(promise, *_):
            reply = promise.get_reply()
            offer = reply.get_value("offer") if reply else None
            if offer:
                # Before the local description exists there are no candidates
                # in it, so the local addresses never leave this computer.
                text = offer.sdp.as_text()
                pc.emit("set-local-description", offer, None)
                self.tell({"op": "offer", "sdp": text})
            else:
                self.fail("offer")

        pc.emit("create-offer", None, Gst.Promise.new_with_change_func(offered, None))

    def answer(self, text):
        result, message = self.sdp.SDPMessage.new_from_text(text)
        if result != self.sdp.SDPResult.OK:
            raise ValueError("Invalid SDP")
        remote = self.rtc.WebRTCSessionDescription.new(self.rtc.WebRTCSDPType.ANSWER, message)
        self.pc.emit("set-remote-description", remote, None)

    def incoming(self, pc, pad):
        """GStreamer streaming thread. Link before the first RTP packet arrives."""
        Gst, pipe = self.Gst, self.pipe
        if self.stopped.is_set() or not pipe or pad.get_direction() != Gst.PadDirection.SRC:
            return
        try:
            caps = pad.get_current_caps()
            kind = caps.get_structure(0).get_string("media") if caps else ""
            if kind == "audio":
                # OPUS is the only audio codec offered. Conceal missing packets
                # and recover from FEC if present. Never leak queued sound.
                tail = (
                    "rtpopusdepay ! opusdec name=speech plc=true use-inband-fec=true ! "
                    "audioconvert ! audioresample ! "
                    # Derive adjacent PCM timestamps from sample counts even
                    # when the relay marks a small adjustment as RESYNC. Start
                    # at the first audio sample, never fill from stream zero.
                    "audiorate name=pace skip-to-first=true tolerance=40000000 ! "
                    "queue name=pcm max-size-time=500000000 max-size-buffers=0 max-size-bytes=0 ! " + _SOUND
                )
            elif kind == "video":
                tail = (
                    "valve name=picture drop-mode=forward-sticky-events ! decodebin ! "
                    "queue max-size-buffers=3 max-size-bytes=0 max-size-time=0 ! "
                    "videoconvert ! video/x-raw,format=I420 ! "
                    "appsink name=screen max-buffers=1 drop=true sync=true async=false "
                    "enable-last-sample=false wait-on-eos=false"
                )
            else:
                return
            # decodebin links to the converter dynamically, so explicitly expose
            # the input queue rather than letting parse_bin pick the converter.
            # Compressed pictures wait here for as long as sound waits in the
            # sound server.
            branch = Gst.parse_bin_from_description(
                "queue name=rtp max-size-buffers=0 max-size-bytes=33554432 max-size-time=2000000000 ! "
                + tail,
                False,
            )
            entry = branch.get_by_name("rtp").get_static_pad("sink")
            branch.add_pad(Gst.GhostPad.new("sink", entry))
            if kind == "audio":
                self.heard = branch.get_by_name("heard")
            else:
                self.gate = branch.get_by_name("picture")
                branch.get_by_name("screen").set_property("ts-offset", self.delay)
            pipe.add(branch)
            if pad.link(branch.get_static_pad("sink")) != Gst.PadLinkReturn.OK:
                raise RuntimeError("Could not link stream")
            branch.sync_state_with_parent()
            if kind == "video":
                self.screen = branch.get_by_name("screen")
            self.tell({"op": "media", "kind": kind})
        except Exception:
            self.fail("decode")

    def show(self, visible):
        """Keep receiving RTP and audio while hidden. Never pause the shared peer."""
        self.hidden = not visible
        # Let decodebin negotiate the first picture even when starting hidden.
        # Closing the valve earlier can stall preroll on the entire pipeline.
        if self.warm.is_set():
            self._valve()

    def _valve(self):
        if self.gate.get_property("drop") == self.hidden:
            return
        self.gate.set_property("drop", self.hidden)
        if not self.hidden:
            # Ask for a fresh keyframe instead of waiting for the next periodic one.
            event = self.GstVideo.video_event_new_upstream_force_key_unit(self.Gst.CLOCK_TIME_NONE, True, 0)
            self.gate.get_static_pad("sink").push_event(event)

    def late(self, ms):
        """Sound still waits in the application's output. Hold pictures back by the same time."""
        self.delay = max(0, min(1000, int(ms))) * 1_000_000
        if self.screen:
            self.screen.set_property("ts-offset", self.delay)

    def read_pictures(self):
        # Pull on our own thread. No GStreamer streaming thread waits for
        # Python's pixel copies, or a new-sample callback during shutdown.
        try:
            while not self.stopped.is_set():
                idle = self.hidden and self.warm.is_set()
                sample = self.screen.emit("try-pull-sample", (250 if idle else 50) * 1_000_000)
                if sample is None:
                    # The sink can return immediately during preroll or EOS.
                    self.stopped.wait(0.01)
                    continue
                if not idle:
                    self.pictures.put(sample, self.GstVideo, self.stopped)
                    if not self.warm.is_set():
                        self.warm.set()
                        self._valve()
        except Exception:
            if not self.stopped.is_set():
                self.fail("format")

    def bus(self):
        Gst = self.Gst
        bus = self.pipe.get_bus()
        recalculate = False
        for _ in range(24):
            message = bus.pop_filtered(
                Gst.MessageType.ERROR | Gst.MessageType.EOS | Gst.MessageType.LATENCY
            )
            if not message:
                break
            if message.type == Gst.MessageType.LATENCY:
                # Audio and video sinks are linked after PLAYING. Redistribute
                # latency once per batch so their presentation clocks agree.
                recalculate = True
            else:
                self.fail("ended")
                return
        if recalculate:
            self.pipe.recalculate_latency()
        if self.pc.get_property("connection-state").value_nick in ("failed", "closed"):
            self.fail("reach")
        if self.screen and not self.reader:
            self.reader = Thread(name="live picture", target=self.read_pictures, daemon=True)
            self.reader.start()

    def command(self, request):
        match request["op"]:
            case "done":
                self.pictures.done(request["slot"])
            case "answer":
                try:
                    self.answer(request["sdp"])
                except (TypeError, ValueError, RuntimeError):
                    self.fail("answer")
            case "play":
                if self.heard:
                    self.heard.set_property("drop", False)
            case "show":
                self.show(request["on"] is True)
            case "delay":
                self.late(request["ms"])
            case "stats":
                self.tell({"op": "stats", "counters": timing_counters(self.pipe, self.Gst)})

    def run(self):
        while not self.failed and not self.stopped.is_set():
            if select([self.link], [], [], 0.04)[0]:
                message = self.link.recv(131072)
                if not message:
                    break
                self.command(json.loads(message))
            self.bus()
        self.stop()

    def stop(self):
        self.stopped.set()
        if self.pipe:
            self.pipe.set_state(self.Gst.State.NULL)


def main(read=()):
    with socket.socket(fileno=os.dup(0)) as link:
        try:
            loaded = load()
        except (ImportError, ValueError):
            link.send(b'{"op":"failed","why":"missing"}')
            return 1
        # A decoder for a very large picture needs room, but not all memory.
        confine(read=read, memory=4096 * MIB, output=SLOTS * 2 * PIXELS, files=256, network=True)
        live = Live(link, loaded)
        try:
            live.start()
            live.run()
        except (RuntimeError, TypeError, AttributeError):
            live.fail("missing")
        except OSError:
            pass
        live.stop()
    return 0


if __name__ == "__main__":
    status = main([p for p in sys.path if p.startswith("/")])
    # Skip destructors. A stuck network thread must not keep this process alive.
    os._exit(status)
