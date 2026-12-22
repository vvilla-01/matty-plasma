"""A receive-only Broadcast Box peer. All UI and HTTP work stays on Qt's main thread."""

import ipaddress
import re
from threading import Lock
from time import monotonic

from PySide6.QtCore import (
    Property,
    QBuffer,
    QCoreApplication,
    QIODevice,
    QObject,
    QRectF,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QPainter
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickPaintedItem
from shiboken6 import isValid

from .live import REASONS, LivePeer, load_gst, sound
from .normalization import PlaybackGain, QtNormalizer

QML_IMPORT_NAME = "Matty.Playback"
QML_IMPORT_MAJOR_VERSION = 1


def _sound_counters(pipe, Gst):
    """Only numeric counters, like those of the live helper."""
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
                data["output_" + key] = int(element.get_property(key))
        elif name == "queue" and element.get_name() == "pcm":
            data["queued_ms"] = int(element.get_property("current-level-time")) // Gst.MSECOND
        elif name == "pulsesink":
            stats = element.get_property("stats")
            if stats and stats.has_field("dropped"):
                data["pulsesink_dropped"] = int(stats.get_value("dropped"))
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


class Player(QObject):
    changed = Signal()
    opening = Signal()
    progress = Signal()
    _heard = Signal(int, str, object)
    _problem = Signal(int, str)
    _picture_ready = Signal(int)

    def __init__(self, plugin):
        super().__init__(plugin)
        self.plugin = plugin
        self.serial = 0
        self.peer = self.pipe = self.audio = self.sink = None
        self.media = self.output = self.buffer = None
        self.handle = self._clip_path = self._title = self._error = ""
        self._reply = None
        self._clip_info = {}
        self._replay_id = ""
        self._lead = 0
        self._ended = False
        self._active = self._ready = self._muted = self._paused = False
        self._normalize = True
        self._meter = self._normalizer = None
        self._gain = PlaybackGain()
        self._backgrounded = False
        self._picture_lock = Lock()
        self._latest = None
        self._picture_ready.connect(self._present, Qt.QueuedConnection)
        self._idle = QTimer(self, singleShot=True, interval=5 * 60 * 1000)
        self._idle.setTimerType(Qt.PreciseTimer)
        self._idle.timeout.connect(self._expire_hidden)
        # Sound level messages only. The live helper's media clock paces pictures.
        self.ticker = QTimer(self, interval=40)
        self.ticker.timeout.connect(self._poll)
        self._timing = None
        app = QCoreApplication.instance()
        if app and app.property("mattyLiveTiming"):
            self._timing = QTimer(self, interval=10000)
            self._timing.timeout.connect(self._report_timing)
        self._heard.connect(self._hear, Qt.QueuedConnection)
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

    @Property(bool, notify=changed)
    def held(self):
        """The streamer paused, which leaves the last picture standing."""
        return self.live and any(
            stream.get("handle") == self.handle and stream.get("paused") for stream in self.plugin.streams
        )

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
        if self.peer:
            if not hidden:
                # Discard any queued picture that was still in flight when the window was hidden.
                with self._picture_lock:
                    self._latest = None
            # Keep receiving RTP and audio throughout. Never pause the shared peer.
            self.peer.tell("show", on=not hidden)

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
        pipe, self.pipe = self.pipe, None
        if pipe:
            pipe.set_state(self.Gst.State.NULL)
        peer, self.peer = self.peer, None
        if peer:
            peer.close()
        self._latest = None
        self.audio = None
        if self._normalizer:
            self._normalizer.set_enabled(False)
        self._meter = self._normalizer = None
        self._gain = PlaybackGain()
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
            self.Gst = load_gst()
            self._start_peer(serial)
        except (ImportError, OSError, ValueError, RuntimeError, TypeError, AttributeError):
            self._failure(serial, REASONS["missing"])

    def _start_peer(self, serial):
        def frame(picture):
            # The helper's thread. At most one wakeup and one picture wait for
            # the UI, even through a slow layout, GPU upload or window transition.
            with self._picture_lock:
                notify = self._latest is None
                self._latest = picture
            if notify:
                self._picture_ready.emit(serial)

        self.started = monotonic()
        self.peer = LivePeer(lambda kind, value: self._heard.emit(serial, kind, value), frame)
        if self._backgrounded:
            self.peer.tell("show", on=False)
        self.ticker.start()
        if self._timing is not None:
            self._timing.start()

    @Slot(int, str, object)
    def _hear(self, serial, kind, value):
        if serial != self.serial or not self.peer:
            return
        if kind == "failed":
            self._failure(serial, value)
        elif kind == "offer":
            self._post_offer(serial, value.encode("ascii"))
        elif kind == "media":
            if value == "audio" and not self.pipe:
                try:
                    self._play_sound(sound(self.Gst, self.peer.sound))
                except (AttributeError, RuntimeError, TypeError):
                    self._failure(serial, REASONS["decode"])
                    return
            if not self._ready:
                self._ready = True
                self.changed.emit()
        elif kind == "stats":
            self._print_timing(value)

    def _play_sound(self, pipe):
        self.pipe = pipe
        self.audio = pipe.get_by_name("vol")
        self.audio.set_property("mute", self._muted)
        self._meter = pipe.get_by_name("meter")
        if self._meter is not None:
            self._meter.set_property("post-messages", self._normalize)
        if pipe.set_state(self.Gst.State.PLAYING) == self.Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("Could not start the sound output")
        self.peer.tell("play")

    def _report_timing(self):
        if self.peer:
            self.peer.tell("stats")

    def _print_timing(self, counters):
        if self._timing is None:
            return
        try:
            if self.pipe:
                counters = counters | _sound_counters(self.pipe, self.Gst)
            elapsed = int(monotonic() - self.started)
            print(f"Matty live {elapsed}s", *(f"{k}={v}" for k, v in sorted(counters.items())), flush=True)
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            # A closed console or unsupported stats must never interrupt playback.
            self._timing.stop()

    def _post_offer(self, serial, body):
        # Broadcast Box is ICE-lite. No STUN server or local candidates go into our HTTP offer.
        if b"a=candidate" in body:
            self._failure(serial, REASONS["offer"])
            return

        def answer(data, error, status, headers):
            if serial != self.serial:
                return
            if error or not isinstance(data, bytes):
                self._failure(serial, error or "No valid WebRTC answer from Broadcast Box.")
                return
            try:
                self.peer.tell("answer", sdp=playback_answer(data, self.plugin.api.base))
            except ValueError:
                self._failure(serial, REASONS["answer"])

        self.plugin.offer(body, self.handle, answer)

    def _poll(self):
        if not self.peer and not self.pipe:
            return
        if not self.plugin.api.allow_webrtc:
            self.stop()
            return
        if not self._ready and monotonic() - self.started > 30:
            self._failure(self.serial, "Timed out waiting for live media.")
            return
        if self.pipe:
            self._poll_sound()

    def _poll_sound(self):
        Gst = self.Gst
        bus = self.pipe.get_bus()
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
                self._failure(self.serial, REASONS["ended"])
                return
            if message.type in (Gst.MessageType.LATENCY, Gst.MessageType.ASYNC_DONE):
                latency = True
                continue
            if self._normalize and self._meter is not None and message.src == self._meter:
                level = message.get_structure()
                if level and level.has_name("level"):
                    channels = level.get_value("rms")
                    if channels:
                        rms = 10 ** (min(0.0, max(channels)) / 20)
                        gain = self._gain.update(rms, level.get_value("duration") / Gst.SECOND)
                        self.audio.set_property("volume", gain)
        if latency:
            self.pipe.recalculate_latency()
            query = Gst.Query.new_latency()
            if self.peer and self.pipe.query(query):
                # Pictures wait as long as sound does in the sound server.
                self.peer.tell("delay", ms=min(1000, query.parse_latency()[1] // Gst.MSECOND))

    @Slot(int)
    def _present(self, serial):
        if serial != self.serial or not self.peer:
            return
        with self._picture_lock:
            frame, self._latest = self._latest, None
        if frame is None or self._backgrounded or not self.plugin.api.allow_webrtc:
            return
        if self.sink is not None and isValid(self.sink):
            self.sink.setVideoFrame(frame)
