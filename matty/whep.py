"""A receive-only Broadcast Box peer. All UI and HTTP work stays on Qt's main thread."""

import ipaddress
import re
from threading import Event, Lock, Thread
from time import monotonic

from PySide6.QtCore import (
    Property,
    QBuffer,
    QCoreApplication,
    QIODevice,
    QObject,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QPainter
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame, QVideoFrameFormat
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickPaintedItem
from shiboken6 import isValid

from .normalization import PlaybackGain, QtNormalizer

QML_IMPORT_NAME = "Matty.Playback"
QML_IMPORT_MAJOR_VERSION = 1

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
_AUDIO_SINK = "autoaudiosink name=output"


def _smooth_reports(peer):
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


def _live_output(_bin, sink):
    # Pulse clock estimates on PipeWire can jump by an output quantum.
    # The default second skew controller turned those estimates into
    # 20-80 ms holes even with continuous PCM. Let RTP track sender drift
    # and keep the sink clocked, without another skip/repeat controller.
    factory = sink.get_factory()
    if factory and factory.get_name() == "pulsesink":
        sink.set_property("slave-method", 2)  # GST_AUDIO_BASE_SINK_SLAVE_NONE


def _timing_counters(pipe, Gst):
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
        elif name == "queue" and element.get_name() == "pcm":
            data["queued_ms"] = int(element.get_property("current-level-time")) // Gst.MSECOND
        elif name in ("rtpjitterbuffer", "opusdec", "appsink", "pulsesink"):
            stats = element.get_property("stats")
            if not stats:
                continue
            keys = {
                "rtpjitterbuffer": ("num-lost", "num-late"),
                "opusdec": ("plc-num-samples",),
                "appsink": ("rendered", "dropped"),
                "pulsesink": ("dropped",),
            }
            for field in keys[name]:
                if stats.has_field(field):
                    key = name + "_" + field
                    data[key] = data.get(key, 0) + int(stats.get_value(field))
    return data


def playback_answer(data, site):
    """Accept bounded audio/video answers and only literal UDP ICE addresses."""
    if len(data) > 65536 or b"\0" in data:
        raise ValueError
    lines = data.decode("utf-8").splitlines()
    if not lines or lines[0] != "v=0":
        raise ValueError
    local = QUrl(site).host() in ("localhost", "127.0.0.1", "::1")
    kept = []
    media = set()
    candidates = 0
    for line in lines:
        if not line:
            continue
        if len(line) > 4096 or line != line.lstrip() or line[1:2] != "=":
            raise ValueError
        if line.startswith("m="):
            kind = line.split()[0]
            if kind not in ("m=audio", "m=video") or kind in media:
                raise ValueError
            media.add(kind)
        if line.lower().startswith("a=candidate:"):
            fields = line.split()
            if len(fields) < 8:
                raise ValueError
            if fields[2].lower() == "tcp":
                # Some servers include optional TCP candidates alongside UDP.
                continue
            if (
                fields[2].lower() != "udp"
                or fields[6] != "typ"
                or fields[7] not in ("host", "srflx", "relay")
                or not re.fullmatch(r"[0-9]{1,5}", fields[5])
                or not 1 <= int(fields[5]) <= 65535
                or "%" in fields[4]
            ):
                raise ValueError
            address = ipaddress.ip_address(fields[4])
            if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
                address = address.ipv4_mapped
            if (
                address.is_multicast
                or address.is_link_local
                or address.is_unspecified
                or (address.is_loopback and not local)
                or (address.is_reserved and not address.is_loopback)
            ):
                # Ignore unusable interface addresses on multi-homed servers.
                # Only the reconstructed description is passed to GStreamer.
                continue
            candidates += 1
        kept.append(line)
    if not media or not 1 <= candidates <= 128:
        raise ValueError
    return "\r\n".join(kept) + "\r\n"


@QmlElement
class SoftwareVideoFrame(QQuickPaintedItem):
    """VideoOutput needs shaders. Raster-only Qt Quick sessions can paint the same sink."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sink = None

    @Slot(QObject)
    def attach(self, sink):
        if self._sink:
            self._sink.videoFrameChanged.disconnect(self.update)
        self._sink = sink
        if sink:
            sink.videoFrameChanged.connect(self.update)
        self.update()

    def paint(self, painter):
        if not self._sink:
            return
        frame = self._sink.videoFrame()
        if not frame.isValid():
            return
        image = frame.toImage()
        if image.isNull():
            return
        bounds = self.boundingRect()
        target = QRectF(image.rect())
        target.setSize(target.size().scaled(bounds.size(), Qt.KeepAspectRatio))
        target.moveCenter(bounds.center())
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawImage(target, image)


def _gst():
    import gi

    for module in ("Gst", "GstWebRTC", "GstSdp", "GstVideo"):
        gi.require_version(module, "1.0")
    from gi.repository import Gst, GstSdp, GstWebRTC

    Gst.init(None)
    if not all(Gst.ElementFactory.find(i) for i in ("webrtcbin", "nicesrc", "appsink")):
        raise ImportError("Missing GStreamer WebRTC support")
    return Gst, GstWebRTC, GstSdp


def _picture(sample, video):
    """Keep 4:2:0 until presentation. Qt must own its planes after Gst recycles the sample."""
    info = video.VideoInfo.new_from_caps(sample.get_caps())
    buffer = sample.get_buffer()
    w, h = info.width, info.height
    size = buffer.get_size()
    if not (0 < w <= 16384 and 0 < h <= 16384 and w * h <= 16777216 and size <= 67108864):
        raise ValueError("Invalid live frame size")
    layout = video.buffer_get_video_meta(buffer) or info
    offsets, strides = layout.offset, layout.stride
    fmt = QVideoFrameFormat(QSize(w, h), QVideoFrameFormat.PixelFormat.Format_YUV420P)
    colors = info.colorimetry
    space = QVideoFrameFormat.ColorSpace
    if colors.matrix == video.VideoColorMatrix.BT709:
        fmt.setColorSpace(space.ColorSpace_BT709)
    elif colors.matrix == video.VideoColorMatrix.BT601:
        fmt.setColorSpace(space.ColorSpace_BT601)
    elif colors.matrix == video.VideoColorMatrix.BT2020:
        fmt.setColorSpace(space.ColorSpace_BT2020)
    if int(colors.range) == 1:  # GST_VIDEO_COLOR_RANGE_0_255 starts with a digit in GI.
        fmt.setColorRange(QVideoFrameFormat.ColorRange.ColorRange_Full)
    frame = QVideoFrame(fmt)
    if not frame.map(QVideoFrame.MapMode.WriteOnly):
        raise ValueError("Could not allocate a video frame")
    try:
        raw = memoryview(buffer.extract_dup(0, size))
        for plane in range(3):
            pos, stride = offsets[plane], strides[plane]
            row, rows = (w, h) if not plane else ((w + 1) // 2, (h + 1) // 2)
            dest, pitch = frame.bits(plane), frame.bytesPerLine(plane)
            if (
                stride < row
                or pitch < row
                or pos < 0
                or pos + (rows - 1) * stride + row > len(raw)
                or (rows - 1) * pitch + row > len(dest)
            ):
                raise ValueError("Invalid live frame layout")
            if stride == pitch == row:
                dest[: rows * row] = raw[pos : pos + rows * row]
            else:
                # The decoder and Qt may pad each row to different boundaries.
                for y in range(rows):
                    dest[y * pitch : y * pitch + row] = raw[pos : pos + row]
                    pos += stride
    finally:
        frame.unmap()
    return frame


class Player(QObject):
    changed = Signal()
    opening = Signal()
    progress = Signal()
    _offer = Signal(int, object)
    _problem = Signal(int, str)
    _picture_ready = Signal(int)

    def __init__(self, plugin):
        super().__init__(plugin)
        self.plugin = plugin
        self.serial = 0
        self.pipe = self.pc = self.audio = self.video = self.sink = None
        self.media = self.output = self.buffer = None
        self.handle = self._clip_path = self._title = self._error = ""
        self._reply = None
        self._clip_info = {}
        self._replay_id = ""
        self._lead = 0
        self._ended = False
        self._active = self._ready = self._muted = self._paused = False
        self._audio_lock = Lock()
        self._normalize = True
        self._meter = self._normalizer = None
        self._gain = PlaybackGain()
        self._backgrounded = self._video_warm = False
        self._video_gate = None
        self._video_stop = Event()
        self._video_reader = None
        self._picture_lock = Lock()
        self._latest = None
        self._picture_ready.connect(self._present, Qt.QueuedConnection)
        self._idle = QTimer(self, singleShot=True, interval=5 * 60 * 1000)
        self._idle.setTimerType(Qt.PreciseTimer)
        self._idle.timeout.connect(self._expire_hidden)
        # Bus and level messages only. The appsink's media clock paces pictures.
        self.ticker = QTimer(self, interval=40)
        self.ticker.timeout.connect(self._poll)
        self._timing = None
        app = QCoreApplication.instance()
        if app and app.property("mattyLiveTiming"):
            self._timing = QTimer(self, interval=10000)
            self._timing.timeout.connect(self._report_timing)
        self._offer.connect(self._post_offer)
        self._problem.connect(self._failure)

    active = Property(bool, lambda self: self._active, notify=changed)
    ready = Property(bool, lambda self: self._ready, notify=changed)
    paused = Property(bool, lambda self: self._paused, notify=changed)
    muted = Property(bool, lambda self: self._muted, notify=changed)
    live = Property(bool, lambda self: bool(self.handle), notify=changed)
    title = Property(str, lambda self: self._title, notify=changed)
    error = Property(str, lambda self: self._error, notify=changed)
    ended = Property(bool, lambda self: self._ended, notify=changed)
    replayId = Property(str, lambda self: self._replay_id, notify=changed)
    clipInfo = Property("QVariantMap", lambda self: self._clip_info, notify=changed)

    @Property(int, notify=progress)
    def position(self):
        return max(0, self.media.position() - self._lead) if self.media else 0

    @Property(int, notify=progress)
    def duration(self):
        return max(0, self.media.duration() - self._lead) if self.media else 0

    @Slot(QObject)
    def attach(self, sink):
        if sink is self.sink:
            return
        self.sink = sink
        if self.media:
            self.media.setVideoSink(sink)

    @Slot(bool)
    def setBackgrounded(self, hidden):
        """A minimized, hidden or locked window. A visible compact player still needs video."""
        if self._backgrounded == hidden:
            return
        self._backgrounded = hidden
        self._update_idle()
        self.ticker.setInterval(250 if hidden else 40)
        if self._video_warm:
            self._gate_video(hidden)

    def _gate_video(self, drop):
        # Keep receiving RTP and audio throughout. Never pause the shared peer.
        if not self._video_gate:
            return
        if not drop:
            # Only the reader pulls from appsink. Discard any queued Qt
            # picture that was still in flight when the window was hidden.
            with self._picture_lock:
                self._latest = None
        self._video_gate.set_property("drop", drop)
        if not drop:
            # Ask for a fresh keyframe instead of waiting for the next periodic one.
            try:
                import gi

                gi.require_version("GstVideo", "1.0")
                from gi.repository import GstVideo

                event = GstVideo.video_event_new_upstream_force_key_unit(self.Gst.CLOCK_TIME_NONE, True, 0)
                self._video_gate.get_static_pad("sink").push_event(event)
            except (ImportError, ValueError, AttributeError, RuntimeError, TypeError):
                # The next keyframe also resumes the picture without GstVideo introspection.
                pass

    def _idle_live(self):
        return self._backgrounded and self._muted and self.active and self.live and not self.error

    def _update_idle(self):
        if not self._idle_live():
            self._idle.stop()
        elif not self._idle.isActive():
            self._idle.start()

    def _expire_hidden(self):
        if self._idle_live():
            self.stop()

    @Slot()
    def toggleMute(self):
        # A GStreamer streaming thread may be bringing up the audio branch
        # while Qt reports that the output just changed.
        with self._audio_lock:
            self._muted = not self._muted
            if self.audio:
                self.audio.set_property("mute", self._muted)
        if self.output:
            self.output.setMuted(self._muted)
        self._update_idle()
        self.changed.emit()

    def set_normalization(self, enabled):
        if self._normalize == enabled:
            return
        with self._audio_lock:
            self._normalize = enabled
            self._gain = PlaybackGain()
            if self._meter is not None:
                self._meter.set_property("post-messages", enabled)
                self.audio.set_property("volume", 1.0)
        if self._normalizer:
            self._normalizer.set_enabled(enabled)

    @Slot(result=bool)
    def protectOutput(self):
        """Also latch mute while the clip downloads or the live peer negotiates."""
        if not self.active or self.error or self.muted:
            return False
        self.toggleMute()
        return True

    @Slot()
    def togglePause(self):
        if self.media:
            if self.media.isPlaying():
                self.media.pause()
            else:
                if self._ended:
                    self.seek(0)
                self.media.play()

    @Slot()
    def interrupt(self):
        """A chat video is taking the audio focus. Resume only on user input."""
        if not self.active or self.error:
            return
        if self.live:
            self.protectOutput()
        elif self.media:
            if self.media.isPlaying():
                self.media.pause()
        else:
            # The clip may still be downloading when the gallery starts.
            self._paused = True
            self.changed.emit()

    @Slot(int)
    def seek(self, ms):
        if self.media and self.media.isSeekable():
            self.media.setPosition(self._lead + max(0, min(ms, self.duration)))
            if self._ended and ms < self.duration:
                self._ended = False
                self.changed.emit()

    def _open(self, title, *, handle="", path=""):
        self.stop()
        self._title = title
        self.handle = handle
        self._clip_path = path
        self._active = True
        self._update_idle()
        self.changed.emit()
        self.opening.emit()
        return self.serial

    @Slot()
    def stop(self):
        self.serial += 1
        self._active = False
        self._dispose()
        self._error = self.handle = self._clip_path = self._title = ""
        self._clip_info = {}
        self.changed.emit()

    @Slot()
    def dismiss(self):
        # A replay link is just an ID in this login. Reopening checks access
        # again rather than retaining a decoder, media URL or decrypted bytes.
        if self._clip_path and not self.error:
            self._replay_id = self._clip_info.get("id", "")
        self.stop()

    def clear_session(self):
        self._replay_id = ""
        self.stop()

    def _dispose(self):
        reply, self._reply = self._reply, None
        if reply is not None and reply.isRunning():
            reply.abort()
        self._ended = False
        self._lead = 0
        self.ticker.stop()
        if self._timing is not None:
            self._timing.stop()
        self._idle.stop()
        self._video_stop.set()
        pipe, self.pipe = self.pipe, None
        if pipe:
            pipe.set_state(self.Gst.State.NULL)
        if self._video_reader:
            self._video_reader.join()
            self._video_reader = None
        self._latest = None
        self.pc = self.ice = self.audio = self.video = None
        if self._normalizer:
            self._normalizer.set_enabled(False)
        self._meter = self._normalizer = None
        self._gain = PlaybackGain()
        self._video_gate = None
        self._video_warm = False
        if self.media:
            media, self.media = self.media, None
            media.stop()
            media.setVideoSink(None)
            media.setSource(QUrl())
            media.deleteLater()
            self.output = self.buffer = None
        sink, self.sink = self.sink, None
        if sink is not None and isValid(sink):
            sink.setVideoFrame(QVideoFrame())
        self._ready = self._paused = False
        self.progress.emit()

    @Slot(int, str)
    def _failure(self, serial, message):
        if serial == self.serial:
            self.serial += 1
            self._dispose()
            self._error = message or "Could not open this stream"
            self.changed.emit()

    def clip(self, title, path, info=None, *, lookup=False):
        # Do not restart a pending request on a second activation.
        if self.active and not self.error and self._clip_path == path:
            self.opening.emit()
            return
        serial = self._open(title, path=path)
        info = info or {}
        ident = info.get("id", "")
        self._clip_info = {"id": ident}

        def loaded(data, error, status, headers):
            if serial != self.serial:
                return
            self._reply = None
            if error or not isinstance(data, bytes) or data[4:8] != b"ftyp":
                self._failure(serial, error or "The server did not send an MP4 clip.")
                return
            self.media = media = QMediaPlayer(self)
            self.output = QAudioOutput(media)
            self.output.setMuted(self._muted)
            media.setAudioOutput(self.output)
            self._normalizer = QtNormalizer(media, self._normalize)
            media.setVideoSink(self.sink)
            self.buffer = QBuffer(media)
            self.buffer.setData(data)
            self.buffer.open(QIODevice.ReadOnly)

            def state_changed(*_):
                if serial == self.serial:
                    self._paused = not media.isPlaying()
                    self._ready = True
                    self.changed.emit()

            started = False

            def status_changed(status):
                nonlocal started
                if serial != self.serial or self.media is not media:
                    return
                # Qt can report LoadedMedia again during a seek.
                if status == QMediaPlayer.LoadedMedia and not started:
                    started = True
                    # Matty cuts at a keyframe before the chosen start. Seek
                    # once before playback and expose a clip-relative timeline.
                    lead = self._clip_info.get("leadMs")
                    if type(lead) is int and 0 < lead < media.duration() and media.isSeekable():
                        self._lead = lead
                        media.setPosition(lead)
                    if self._paused:
                        media.pause()
                    else:
                        media.play()
                elif status == QMediaPlayer.EndOfMedia:
                    self._ended = True
                    self._paused = True
                    self.changed.emit()

            media.mediaStatusChanged.connect(status_changed)
            media.durationChanged.connect(lambda _: self.progress.emit())
            media.positionChanged.connect(lambda _: self.progress.emit())
            media.playbackStateChanged.connect(state_changed)
            media.errorOccurred.connect(lambda _, msg: self._problem.emit(serial, msg))
            media.setSourceDevice(self.buffer, QUrl("clip.mp4"))

        def identified(row, error, status, _):
            if serial != self.serial:
                return
            self._reply = None
            if error or not isinstance(row, dict) or row.get("id", "") != ident:
                self._failure(serial, error or "Could not verify this clip.")
                return
            self._clip_info = dict(row)
            self._title = str(row.get("title") or title)
            self.changed.emit()
            if serial == self.serial:
                self._reply = self.plugin.load_media(path, loaded)

        if lookup:
            self._reply = self.plugin.clip_details(ident, identified)
        else:
            identified(info, "", 200, {})

    def update_vote(self, ident, vote):
        if self._clip_info.get("id") == ident:
            for key in ("voted", "upvotes"):
                if key in vote:
                    self._clip_info[key] = vote[key]
            self.changed.emit()

    def watch(self, title, handle):
        if not self.plugin.api.allow_webrtc:
            self.plugin.notice.emit("Enable WebRTC in Settings to watch a live stream.")
            return
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", handle):
            self.plugin.notice.emit("Invalid stream handle.")
            return
        if self.active and not self.error and self.handle == handle:
            self.opening.emit()
            return
        serial = self._open(title, handle=handle)
        try:
            self.Gst, self.rtc, self.sdp = _gst()
            self._start_peer(serial)
        except (ImportError, ValueError, RuntimeError, TypeError, AttributeError):
            self._failure(serial, "Live video needs GStreamer WebRTC and libnice-gstreamer1.")

    def _start_peer(self, serial):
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
        _smooth_reports(pc)
        self.ice.get_property("agent").set_property("upnp", False)
        pc.connect("pad-added", self._incoming, serial)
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
                self._offer.emit(serial, offer.copy())
            else:
                self._problem.emit(serial, "Could not prepare a WebRTC offer.")

        self.started = monotonic()
        self.ticker.start()
        if self._timing is not None:
            self._timing.start()
        pc.emit("create-offer", None, Gst.Promise.new_with_change_func(offered, None))

    def _report_timing(self):
        if self.pipe is None:
            return
        try:
            counters = _timing_counters(self.pipe, self.Gst)
            elapsed = int(monotonic() - self.started)
            print(f"Matty live {elapsed}s", *(f"{k}={v}" for k, v in sorted(counters.items())), flush=True)
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            # A closed console or unsupported stats must never interrupt playback.
            self._timing.stop()

    @Slot(int, object)
    def _post_offer(self, serial, offer):
        if serial != self.serial:
            return
        # Broadcast Box is ICE-lite. No STUN server or local candidates go into our HTTP offer.
        body = offer.sdp.as_text().encode("ascii")
        self.pc.emit("set-local-description", offer, None)

        def answer(data, error, status, headers):
            if serial != self.serial:
                return
            if error or not isinstance(data, bytes):
                self._failure(serial, error or "No valid WebRTC answer from Broadcast Box.")
                return
            try:
                text = playback_answer(data, self.plugin.api.base)
                result, message = self.sdp.SDPMessage.new_from_text(text)
                if result != self.sdp.SDPResult.OK:
                    raise ValueError("Invalid SDP")
                remote = self.rtc.WebRTCSessionDescription.new(self.rtc.WebRTCSDPType.ANSWER, message)
                self.pc.emit("set-remote-description", remote, None)
            except (TypeError, ValueError, RuntimeError):
                self._failure(serial, "Broadcast Box sent an invalid session description.")

        self.plugin.offer(body, self.handle, answer)

    def _incoming(self, pc, pad, serial):
        """GStreamer streaming thread. Link before the first RTP packet arrives."""
        Gst, pipe = self.Gst, self.pipe
        if serial != self.serial or not pipe or pad.get_direction() != Gst.PadDirection.SRC:
            return
        try:
            caps = pad.get_current_caps()
            kind = caps.get_structure(0).get_string("media") if caps else ""
            if kind == "audio":
                meter = "level name=meter interval=80000000 ! " if Gst.ElementFactory.find("level") else ""
                # OPUS is the only audio codec offered. Conceal missing packets
                # and recover from FEC if present. Never leak queued sound.
                tail = (
                    "rtpopusdepay ! opusdec name=speech plc=true use-inband-fec=true ! "
                    "audioconvert ! audioresample ! "
                    # Derive adjacent PCM timestamps from sample counts even
                    # when the relay marks a small adjustment as RESYNC. Start
                    # at the first audio sample, never fill from stream zero.
                    "audiorate name=pace skip-to-first=true tolerance=40000000 ! "
                    "queue name=pcm max-size-time=500000000 max-size-buffers=0 max-size-bytes=0 ! "
                    f"{meter}volume name=vol ! {_AUDIO_SINK}"
                )
            elif kind == "video":
                gate = ""
                if Gst.ElementFactory.find("valve"):
                    gate = "valve name=picture drop-mode=forward-sticky-events ! "
                tail = (
                    f"{gate}decodebin ! "
                    "queue max-size-buffers=3 max-size-bytes=0 max-size-time=0 ! "
                    "videoconvert ! video/x-raw,format=I420 ! "
                    "appsink name=screen max-buffers=1 drop=true sync=true async=false "
                    "enable-last-sample=false wait-on-eos=false"
                )
            else:
                return
            # decodebin links to the converter dynamically, so explicitly expose
            # the input queue rather than letting parse_bin pick the converter.
            branch = Gst.parse_bin_from_description("queue name=rtp ! " + tail, False)
            entry = branch.get_by_name("rtp").get_static_pad("sink")
            branch.add_pad(Gst.GhostPad.new("sink", entry))
            if serial != self.serial:
                return
            if kind == "audio":
                output = branch.get_by_name("output")
                if output is not None:
                    # Let GStreamer choose the device, including in an AppVM.
                    output.connect("element-added", _live_output)
                with self._audio_lock:
                    self.audio = branch.get_by_name("vol")
                    self.audio.set_property("mute", self._muted)
                    self._meter = branch.get_by_name("meter")
                    if self._meter is not None:
                        self._meter.set_property("post-messages", self._normalize)
            else:
                self._video_gate = branch.get_by_name("picture")
                self.video = branch.get_by_name("screen")
            pipe.add(branch)
            link = pad.link(branch.get_static_pad("sink"))
            if link != Gst.PadLinkReturn.OK:
                raise RuntimeError("Could not link stream")
            branch.sync_state_with_parent()
        except Exception:
            self._problem.emit(serial, "Could not decode the live stream.")

    def _poll(self):
        if not self.pipe:
            return
        if not self.plugin.api.allow_webrtc:
            self.stop()
            return
        Gst = self.Gst
        bus = self.pipe.get_bus()
        recalculate = False
        for _ in range(24):
            message = bus.pop_filtered(
                Gst.MessageType.ERROR
                | Gst.MessageType.EOS
                | Gst.MessageType.ELEMENT
                | Gst.MessageType.LATENCY
            )
            if not message:
                break
            if message.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS):
                self._failure(self.serial, "The stream ended or a media decoder is unavailable.")
                return
            if message.type == Gst.MessageType.LATENCY:
                # Audio and video sinks are linked after PLAYING. Redistribute
                # latency once per batch so their presentation clocks agree.
                recalculate = True
                continue
            if self._normalize and self._meter is not None and message.src == self._meter:
                level = message.get_structure()
                if level and level.has_name("level"):
                    channels = level.get_value("rms")
                    if channels:
                        rms = 10 ** (min(0.0, max(channels)) / 20)
                        gain = self._gain.update(rms, level.get_value("duration") / Gst.SECOND)
                        self.audio.set_property("volume", gain)
        if recalculate:
            self.pipe.recalculate_latency()
        if self.pc.get_property("connection-state").value_nick in ("failed", "closed"):
            self._failure(self.serial, "WebRTC could not reach Broadcast Box.")
            return
        if not self._ready and monotonic() - self.started > 30:
            self._failure(self.serial, "Timed out waiting for live media.")
            return
        if not self._ready and (self.audio or self.video):
            self._ready = True
            self.changed.emit()
        if self.video and not self._video_reader:
            self._video_stop.clear()
            self._video_reader = Thread(
                name="Matty live picture",
                target=self._read_pictures,
                args=(self.serial, self.video),
                daemon=True,
            )
            self._video_reader.start()

    def _read_pictures(self, serial, screen):
        # Pull on our own thread. No GStreamer streaming thread waits for the
        # GUI, Python pixel copies, or a new-sample callback during shutdown.
        try:
            import gi

            gi.require_version("GstVideo", "1.0")
            from gi.repository import GstVideo

            while not self._video_stop.is_set():
                # With the valve closed, use the same idle cadence as the bus.
                # A fresh picture or a pipeline stop wakes the pull immediately.
                timeout_ms = 250 if self._backgrounded and self._video_warm else 50
                sample = screen.emit("try-pull-sample", timeout_ms * 1_000_000)
                if sample is None:
                    # The sink can return immediately during preroll or EOS.
                    self._video_stop.wait(0.01)
                    continue
                if self._video_stop.is_set() or (self._backgrounded and self._video_warm):
                    del sample
                    continue
                frame = _picture(sample, GstVideo)
                del sample  # Return decoder buffers before blocking on the next pull.
                if self._video_stop.is_set():
                    return
                # At most one wakeup and one picture wait for the UI, even
                # through a slow layout, GPU upload or window transition.
                with self._picture_lock:
                    notify = self._latest is None
                    self._latest = frame
                del frame
                if notify:
                    self._picture_ready.emit(serial)
        except Exception:
            if not self._video_stop.is_set():
                self._problem.emit(serial, "Could not read the live video format.")

    @Slot(int)
    def _present(self, serial):
        if serial != self.serial or not self.pipe:
            return
        with self._picture_lock:
            frame, self._latest = self._latest, None
        if frame is None or not self.plugin.api.allow_webrtc:
            return
        # Let decodebin negotiate the first picture even when starting hidden.
        # Closing the valve earlier can stall preroll on the entire pipeline.
        self._video_warm = True
        if self._backgrounded:
            self._gate_video(True)
            return
        if self.sink is not None and isValid(self.sink):
            self.sink.setVideoFrame(frame)
