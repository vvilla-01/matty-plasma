"""Play a whole video or clip. A separate process without login, files or network decodes it."""

import os
from threading import Lock

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtMultimedia import QtVideo, QVideoFrame
from PySide6.QtQml import QmlElement
from shiboken6 import isValid

from .live import REASONS, Peer, follow, load_gst, sound
from .normalization import PlaybackGain

QML_IMPORT_NAME = "Matty.Playback"
QML_IMPORT_MAJOR_VERSION = 1


class FilmPeer(Peer):
    HELPER = "matty-plasma-media", "decode_worker", "play"

    def _message(self, message, fds):
        op = message["op"]
        if op == "video":
            self._layout(message, fds[0])
            file, picture = (n if n in (90, 180, 270) else 0 for n in message["rotation"])
            self.format.setRotation(QtVideo.Rotation(file))
            self.format.setMirrored(message["mirror"][0] is True)
            self.rotation, self.mirrored = QtVideo.Rotation(picture), message["mirror"][1] is True
        elif op == "frame":
            frame = self._picture(message)
            frame.setRotation(self.rotation)
            frame.setMirrored(self.mirrored)
            self.frame(frame, message["turn"])
        elif op in ("loaded", "at", "sought", "end"):
            if op == "loaded":
                self._first(op)
            numbers = {key: message[key] for key in ("duration", "ms", "turn") if key in message}
            if any(type(n) is not int or not 0 <= n < 2**53 for n in numbers.values()):
                raise ValueError("Invalid video position")
            self.event(op, numbers | {key: message.get(key) is True for key in ("seekable", "sound")})
        elif op == "failed":
            self.event("failed", REASONS["play"])


@QmlElement
class Film(QObject):
    """Playback controls, the sound output and the last picture. Never the encoded video."""

    changed = Signal()
    progress = Signal()
    loaded = Signal()
    finished = Signal()
    failed = Signal(str)
    _told = Signal(object, str, object)
    _shown = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.peer = self.pipe = self._sink = self._volume = self._meter = self.Gst = None
        self._muted = False
        self._normalize = True
        self._lock = Lock()
        self._forget()
        self.ticker = QTimer(self, interval=40)
        self.ticker.timeout.connect(self._poll)
        self._told.connect(self._hear, Qt.QueuedConnection)
        self._shown.connect(self._present, Qt.QueuedConnection)

    def _forget(self):
        self._ready = self._playing = self._ended = self._seekable = self._sound = False
        self._resting = False
        self._position = self._duration = self._from = 0
        self._turn = 0
        self._sought = None  # Set while the helper moves. A list holds the newest position asked for since.
        self._latest = None
        self._gain = PlaybackGain()

    ready = Property(bool, lambda self: self._ready, notify=changed)
    playing = Property(bool, lambda self: self._playing, notify=changed)
    ended = Property(bool, lambda self: self._ended, notify=changed)
    # From the end until a picture from elsewhere in the video is there. A replay has no gap before it.
    resting = Property(bool, lambda self: self._resting, notify=changed)
    seekable = Property(bool, lambda self: self._seekable, notify=changed)
    duration = Property("qint64", lambda self: self._duration, notify=changed)

    def _get_position(self):
        return self._position

    def _set_position(self, position):
        self.seek(position)

    position = Property("qint64", _get_position, _set_position, notify=progress)

    def _get_muted(self):
        return self._muted

    def _set_muted(self, muted):
        if self._muted != muted:
            self._muted = muted
            if self._volume:
                self._volume.set_property("mute", muted)
            self.changed.emit()

    muted = Property(bool, _get_muted, _set_muted, notify=changed)

    def _get_sink(self):
        return self._sink

    def _set_sink(self, sink):
        if sink is not self._sink:
            self._sink = sink
            self.changed.emit()

    videoSink = Property(QObject, _get_sink, _set_sink, notify=changed)

    @Slot(int)
    def open(self, fd):
        """Hand over a file in memory. The caller may close its descriptor afterwards."""
        self.close()

        def frame(picture, turn):
            # At most one wakeup and one picture wait for the interface.
            with self._lock:
                notify = self._latest is None
                self._latest = picture, turn
            if notify:
                self._shown.emit(peer)

        # Assigned before the helper has the file, so before its first message.
        peer = self.peer = FilmPeer(lambda kind, value: self._told.emit(peer, kind, value), frame)
        peer.tell("open", fd=fd)

    @Slot()
    def close(self):
        if self.peer is None:
            return  # Nothing changed, so tell nobody. The gallery would show its controls.
        self._silence()
        peer, self.peer = self.peer, None
        if peer:
            peer.close()
        self.ticker.stop()
        self._forget()
        if self._sink is not None and isValid(self._sink):
            self._sink.setVideoFrame(QVideoFrame())
        self.changed.emit()
        self.progress.emit()

    @Slot()
    def play(self):
        if self.peer and not self._playing:
            if self._ended:
                self.seek(0)
            self._playing = True
            if self._ready:
                self._run()
            self.changed.emit()

    @Slot()
    def pause(self):
        if self.peer and self._playing:
            self._playing = False
            if self._ready:
                self.peer.tell("pause")
                if self.pipe:
                    self.pipe.set_state(self.Gst.State.PAUSED)
            self.changed.emit()

    def _run(self):
        if self.pipe:
            self.pipe.set_state(self.Gst.State.PLAYING)
        elif self._sought is None:
            self._listen()
        self.peer.tell("play")

    @Slot("qint64")
    def seek(self, position):
        if not self.peer or not self._ready or not self._seekable:
            return
        position = max(0, min(int(position), self._duration))
        if self._ended and position >= self._duration > 0:
            return  # Already there, and resting. Its very last picture is no other place.
        self._position = position
        if self._ended:
            self._ended = False
            self.changed.emit()
        self.progress.emit()
        if self._sought is None:
            self._move()
        else:
            self._sought = [self._position]

    def _move(self):
        self._turn += 1
        self._sought = []
        self._from = self._position
        # Its samples belong to the old position.
        self._silence()
        self.peer.tell("seek", ms=self._position, turn=self._turn)

    def set_normalization(self, enabled):
        if self._normalize != enabled:
            self._normalize = enabled
            self._gain = PlaybackGain()
            if self._meter is not None:
                self._meter.set_property("post-messages", enabled)
            if self._volume:
                self._volume.set_property("volume", 1.0)

    volume = Property(float, lambda self: self._gain.value, notify=progress)

    def _listen(self):
        """Start the sound output, then let the helper send samples for the current position."""
        if not self._sound:
            return
        self._silence()  # There is never more than one output.
        fd = self.peer.sound
        os.set_blocking(fd, False)
        try:
            # As much as the pipe can hold. A broken helper may never stop writing.
            for _ in range(16):
                if not os.read(fd, 65536):
                    break
        except BlockingIOError:
            pass
        try:
            self.Gst = self.Gst or load_gst()
            self.pipe = pipe = sound(self.Gst, fd)
            self._volume = pipe.get_by_name("vol")
            self._volume.set_property("mute", self._muted)
            self._volume.set_property("volume", self._gain.value)
            self._meter = pipe.get_by_name("meter")
            if self._meter is not None:
                self._meter.set_property("post-messages", self._normalize)
            if pipe.set_state(self.Gst.State.PLAYING) == self.Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("Could not start the sound output")
        except (AttributeError, ImportError, RuntimeError, TypeError, ValueError):
            self._mutely()
            return
        self.peer.tell("hear", turn=self._turn)

    def _mutely(self):
        """The picture is still worth watching without any sound output."""
        self._sound = False
        self._silence()

    def _silence(self):
        pipe, self.pipe = self.pipe, None
        self._volume = self._meter = None
        if pipe:
            pipe.set_state(self.Gst.State.NULL)

    @Slot()
    def _poll(self):
        if self.pipe:
            meter = self._meter if self._normalize else None
            working, delay = follow(self.Gst, self.pipe, meter, self._volume, self._gain)
            if not working:
                self._mutely()
            elif delay is not None:
                self.peer.tell("delay", ms=delay)

    @Slot(object, str, object)
    def _hear(self, peer, kind, value):
        if peer is not self.peer:
            return
        if kind == "failed":
            self.close()
            self.failed.emit(value)
        elif kind == "loaded":
            self._ready = True
            self._duration = value["duration"]
            self._seekable = value["seekable"]
            self._sound = value["sound"]
            self.ticker.start()
            self.loaded.emit()
            if peer is self.peer:
                if self._playing:
                    self._run()
                else:
                    peer.tell("pause")  # Shows the first picture.
                self.changed.emit()
        elif value["turn"] != self._turn:
            return
        elif kind == "sought":
            if self._sought is None:
                return  # Answers no move. Its sound goes on as it is.
            newer, self._sought = self._sought, None
            if newer:
                self._move()
            elif self._playing:
                self._listen()
        elif kind == "at":
            if self._sought is None and not self._ended:
                self._position = min(value["ms"], self._duration) if self._duration else value["ms"]
                if self._resting and self._playing and self._position > self._from + 500:
                    self._resting = False  # Only its sound goes on from there.
                    self.changed.emit()
                self.progress.emit()
        elif kind == "end":
            self._playing = False
            self._ended = self._resting = True
            self._position = self._duration
            self._silence()
            self.changed.emit()
            self.progress.emit()
            self.finished.emit()

    @Slot(object)
    def _present(self, peer):
        with self._lock:
            latest, self._latest = self._latest, None
        if peer is self.peer and latest and latest[1] == self._turn:
            if self._sink is not None and isValid(self._sink):
                self._sink.setVideoFrame(latest[0])
            # The very last picture can arrive after the end. A video that cannot seek plays on as ended.
            if self._resting and (self._playing or not self._ended):
                self._resting = False
                self.changed.emit()
