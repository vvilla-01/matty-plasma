"""Play one video for Matty, away from its session, files and sound server.

The application passes the whole file in memory. It gets plain pictures in
shared memory and plain sound through a pipe, both when they are due.
"""

import json
import mmap
import os
import socket
from collections import deque
from fcntl import F_ADD_SEALS, F_SEAL_GROW, F_SEAL_SEAL, F_SEAL_SHRINK, fcntl
from time import monotonic

from PySide6.QtCore import QCoreApplication, QFile, QIODevice, QObject, QSocketNotifier, Qt, QTimer, Slot
from PySide6.QtMultimedia import (
    QAudioBuffer,
    QAudioBufferOutput,
    QAudioFormat,
    QMediaPlayer,
    QVideoFrame,
    QVideoSink,
)

from .confine import MIB, confine
from .decode_worker import receive, send
from .raw_video import PIXELS, pack, rows

SLOTS = 3
WAITING = 90  # Pictures held back at most, a second and a half at 60 per second.


class Pictures:
    """A few finished pictures in shared memory. The newest waits when the application is busy."""

    def __init__(self, tell):
        self.tell = tell
        self.layout = self.map = self.next = None
        self.waiting = set()

    def _describe(self, frame):
        form = frame.surfaceFormat()
        view = form.viewport()
        return {
            "w": frame.width(),
            "h": frame.height(),
            "pixels": form.pixelFormat().name,
            "view": [view.x(), view.y(), view.width(), view.height()],
            "space": form.colorSpace().name,
            "transfer": form.colorTransfer().name,
            "range": form.colorRange().name,
            "light": form.maxLuminance(),
            # Qt keeps these for the file and for each picture, and applies both.
            "rotation": [form.rotation().value, frame.rotation().value],
            "mirror": [form.isMirrored(), frame.mirrored()],
        }

    def _room(self, layout):
        """Changing the layout drops the old memory. Its last pictures stay readable on the other side."""
        if layout == self.layout:
            return
        size = sum(row * count for row, count in rows(layout["pixels"], layout["w"], layout["h"]))
        fd = os.memfd_create("matty-video", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        try:
            os.ftruncate(fd, size * SLOTS)
            fcntl(fd, F_ADD_SEALS, F_SEAL_SHRINK | F_SEAL_GROW | F_SEAL_SEAL)
            self.map = mmap.mmap(fd, size * SLOTS)
            self.layout, self.size = layout, size
            self.waiting.clear()
            self.tell({"op": "video", **layout}, fd)
        finally:
            os.close(fd)

    def done(self, slot):
        self.waiting.discard(slot)
        if self.next:
            self.put(*self.next)

    def put(self, frame, turn):
        self.next = None
        layout = self._describe(frame)
        slot = next((i for i in range(SLOTS) if i not in self.waiting), None)
        if slot is None:
            self.next = frame, turn
            return
        self._room(layout)
        if not frame.map(QVideoFrame.MapMode.ReadOnly):
            raise ValueError("Unreadable video frame")
        try:
            position = slot * self.size
            planes = rows(layout["pixels"], layout["w"], layout["h"])
            if frame.planeCount() != len(planes):
                raise ValueError("Invalid video frame layout")
            for plane, (row, count) in enumerate(planes):
                position = pack(
                    self.map, position, frame.bits(plane), frame.bytesPerLine(plane), row, count
                )
        finally:
            frame.unmap()
        self.waiting.add(slot)
        self.tell({"op": "frame", "slot": slot, "turn": turn})


class Playback(QObject):
    def __init__(self, link):
        super().__init__()
        self.link = link
        self.pictures = Pictures(self.tell)
        # Counts seeks. The application ignores what belongs to an earlier position.
        self.turn = 0
        self.opened = self.heard = self.paused = False
        self.delay = 0.0
        self.due = deque()
        self.held = 0.0
        self.source = QFile(self)
        self.sink = QVideoSink(self)
        form = QAudioFormat()
        form.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        form.setSampleRate(48000)
        form.setChannelCount(2)
        self.sound = QAudioBufferOutput(form, self)
        self.player = player = QMediaPlayer(self)
        player.setVideoSink(self.sink)
        player.setAudioBufferOutput(self.sound)
        self.sink.videoFrameChanged.connect(self.picture)
        self.sound.audioBufferReceived.connect(self.samples)
        player.positionChanged.connect(self.moved)
        player.mediaStatusChanged.connect(self.status)
        player.errorOccurred.connect(self.failed)
        self.timer = QTimer(self, singleShot=True)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.release)
        self.notifier = QSocketNotifier(link.fileno(), QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self.command)

    def tell(self, message, fd=None):
        try:
            send(self.link, message, fd)
        except OSError:
            QCoreApplication.quit()

    @Slot()
    def failed(self):
        self.tell({"op": "failed", "why": "play"})
        QCoreApplication.quit()

    @Slot(QMediaPlayer.MediaStatus)
    def status(self, status):
        known = QMediaPlayer.MediaStatus
        if status == known.LoadedMedia and not self.opened:
            self.opened = True
            player = self.player
            self.tell(
                {
                    "op": "loaded",
                    "duration": player.duration(),
                    "seekable": player.isSeekable(),
                    "sound": player.hasAudio(),
                }
            )
        elif status == known.EndOfMedia:
            self.later("end", None)
        elif status == known.InvalidMedia:
            self.failed()

    @Slot(QAudioBuffer)
    def samples(self, buffer):
        if self.heard and not self.paused and buffer.isValid():
            try:
                os.write(1, buffer.constData())
            except BlockingIOError:
                pass  # The sound output is stuck. Never let old samples pile up.
            except OSError:
                self.heard = False

    @Slot(QVideoFrame)
    def picture(self, frame):
        if frame.isValid():
            self.later("frame", frame)

    @Slot("qint64")
    def moved(self, position):
        self.later("at", position)

    def later(self, kind, value):
        """Sound still waits in the application's output. Hold everything else back by the same time."""
        # A paused player shows a picture only for a new position.
        wait = 0 if self.paused or not self.heard else self.delay
        if len(self.due) > 3 * WAITING:
            self.due.popleft()
        self.due.append((monotonic() + wait, kind, value))
        if wait == 0 or not self.timer.isActive():
            self.release()

    @Slot()
    def release(self):
        now = monotonic()
        try:
            # After a new position while paused, what is due now has no delay.
            while self.due and self.due[0][0] <= now + 0.001 and not self.held:
                _, kind, value = self.due.popleft()
                if kind == "frame":
                    self.pictures.put(value, self.turn)
                elif kind == "at":
                    self.tell({"op": "at", "ms": value, "turn": self.turn})
                else:
                    self.paused = True
                    self.tell({"op": "end", "turn": self.turn})
        except (BufferError, KeyError, ValueError):
            self.failed()
            return
        if self.due and not self.held:
            self.timer.start(max(1, int((self.due[0][0] - now) * 1000)))

    def hold(self, on):
        """Keep the pictures that belong to samples the application has not played yet."""
        if on and self.due and not self.held:
            self.held = monotonic()
            self.timer.stop()
        elif not on and self.held:
            passed, self.held = monotonic() - self.held, 0.0
            self.due = deque((due + passed, kind, value) for due, kind, value in self.due)
            self.release()

    @Slot()
    def command(self):
        try:
            data, fds = receive(self.link)
            if not data:
                QCoreApplication.quit()
                return
            self.act(json.loads(data), fds)
        except (OSError, ValueError, KeyError, TypeError):
            self.failed()

    def act(self, request, fds):
        player = self.player
        match request["op"]:
            case "open":
                handle = QFile.FileHandleFlag.AutoCloseHandle
                if not self.source.open(fds[0], QIODevice.OpenModeFlag.ReadOnly, handle):
                    raise ValueError("Unreadable file")
                player.setSourceDevice(self.source)
            case "play":
                self.paused = False
                self.hold(False)
                player.play()
            case "pause":
                self.paused = True
                self.hold(True)
                player.pause()
            case "seek":
                self.due.clear()
                self.pictures.next = None
                self.timer.stop()
                self.held = 0.0
                self.heard = False
                self.turn = request["turn"]
                if player.playbackState() == QMediaPlayer.PlaybackState.StoppedState:
                    player.pause()  # At the end. Otherwise it would show no picture.
                player.setPosition(request["ms"])
                self.tell({"op": "sought", "turn": self.turn})
            case "hear":
                self.heard = request["turn"] == self.turn
            case "delay":
                self.delay = max(0, min(1000, int(request["ms"]))) / 1000
            case "done":
                self.pictures.done(request["slot"])


def play(read=()):
    os.environ["QT_FFMPEG_DECODING_HW_DEVICE_TYPES"] = ","
    # Qt would compile patterns to machine code, which this process may never run.
    os.environ["QT_ENABLE_REGEXP_JIT"] = "0"
    with socket.socket(fileno=os.dup(0)) as link:
        os.set_blocking(1, False)
        # A decoder for a very large picture needs room, but not all memory.
        confine(read=read, memory=4096 * MIB, output=SLOTS * 4 * PIXELS)
        app = QCoreApplication(["matty-video"])
        playback = Playback(link)
        app.exec()
        playback.player.stop()
    # Skip destructors. A stuck decoder thread must not keep this process alive.
    os._exit(0)
