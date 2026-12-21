"""Transient previews of the sanitized upload bytes. No file paths or URLs are opened."""

import base64
import weakref
from dataclasses import dataclass

from PySide6.QtCore import QBuffer, QIODevice, QObject, QSize, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QImage, QImageReader, QPainter
from PySide6.QtMultimedia import QMediaPlayer, QVideoFrame, QVideoSink

from .media import STILL_LIMIT, video_format
from .paste import MAX_BYTES, MAX_FILES

TILE = QSize(192, 192)


def _thumbnail(image):
    if image.isNull():
        return ""
    # Copy pixels onto a new canvas. Never propagate original comments,
    # profiles, animation frames or file bytes to the QML image cache.
    size = image.size().boundedTo(TILE)
    if size != image.size():
        size = image.size().scaled(TILE, Qt.KeepAspectRatio)
    if size.isEmpty():
        return ""
    clean = QImage(size, QImage.Format_RGB32)
    clean.fill(Qt.white)
    painter = QPainter(clean)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.drawImage(clean.rect(), image)
    painter.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    if not clean.save(buf, "JPEG", 82) or buf.size() > 65536:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(buf.data()).decode("ascii")


def picture(data):
    if not data or len(data) > MAX_BYTES:
        return ""
    buf = QBuffer()
    buf.setData(data)
    buf.open(QIODevice.ReadOnly)
    reader = QImageReader(buf)
    if bytes(reader.format()) not in (b"png", b"gif", b"jpeg", b"webp", b"avif", b"bmp"):
        return ""
    size = reader.size()
    if size.isEmpty() or size.width() * size.height() > 40_000_000 or max(size.toTuple()) > 16384:
        return ""
    reader.setAutoTransform(True)
    if size != size.boundedTo(TILE):
        reader.setScaledSize(size.scaled(TILE, Qt.KeepAspectRatio))
    return _thumbnail(reader.read())


@dataclass
class _Upload:
    channel: str
    items: list
    item: dict
    reply: object = None
    kind: str = ""
    data: bytes = b""


class UploadPreviews(QObject):
    """Track requests independently of the visible draft. Decode one silent movie at a time."""

    def __init__(self, client):
        super().__init__(client)
        self.client = weakref.proxy(client)
        self.jobs = {}
        self.current = ""
        self.player = self.sink = None
        self.timeout = QTimer(self, singleShot=True, interval=5000)
        self.timeout.timeout.connect(self._finish_frame)
        self.start = QTimer(self, singleShot=True, interval=0)
        self.start.timeout.connect(self._next_frame)
        client.sessionEnded.connect(self.clear)
        client.channelLost.connect(self._channel_lost)
        client.posted.connect(self._prune)

    def add(self, items, item, mime, data):
        key = item["pending"]
        job = self.jobs[key] = _Upload(self.client.channelId, items, item)
        if mime.startswith("image/"):
            item["preview"] = picture(data)
        elif mime.startswith("video/"):
            item["video"] = True
            kind = video_format(data[:16])
            if not kind:
                return
            # Keep full containers for MP4s with a trailing index. For a
            # large batch fall back to the same short probe as received media.
            waiting = [len(entry.data) for entry in self.jobs.values() if entry.data]
            if len(waiting) >= MAX_FILES:
                return
            job.kind = kind
            job.data = data if sum(waiting) + len(data) <= MAX_BYTES else data[:STILL_LIMIT]
            self.start.start()

    def track(self, key, reply):
        job = self.jobs.get(key)
        if not job or reply is None:
            return
        job.reply = reply

        def progress(done, total):
            if self.jobs.get(key) is not job or job.reply is None or total <= 0:
                return
            value = max(0, min(99, done * 100 // total))
            if value > job.item["progress"]:
                job.item["progress"] = value
                if job.items is self.client.attachments:
                    self.client.changed.emit()

        reply.uploadProgress.connect(progress)

    def completed(self, key):
        job = self.jobs.get(key)
        if job:
            job.reply = None
            if not job.data and self.current != key:
                self.jobs.pop(key)

    def cancel(self, key):
        job = self.jobs.pop(key, None)
        if job is None:
            return
        job.data = b""
        reply, job.reply = job.reply, None
        if reply is not None and reply.isRunning():
            reply.abort()
        if self.current == key:
            self._finish_frame()

    def clear(self):
        for key in list(self.jobs):
            self.cancel(key)
        self.start.stop()

    def _channel_lost(self, serial, channel):
        owner = self.client._active
        if owner and owner.serial == serial:
            for key, job in list(self.jobs.items()):
                if job.channel == channel:
                    self.cancel(key)

    def _prune(self):
        for key, job in list(self.jobs.items()):
            if job.item not in job.items:
                self.cancel(key)

    def _next_frame(self):
        if self.current:
            return
        for key, job in self.jobs.items():
            if not job.data:
                continue
            self.current = key
            self.player = player = QMediaPlayer(self)
            self.sink = QVideoSink(player)
            player.setVideoSink(self.sink)
            self.sink.videoFrameChanged.connect(self._frame, Qt.QueuedConnection)
            player.errorOccurred.connect(self._error, Qt.QueuedConnection)
            buf = QBuffer(player)
            buf.setData(job.data)
            job.data = b""
            buf.open(QIODevice.ReadOnly)
            self.timeout.start()
            player.setSourceDevice(buf, QUrl("frame." + job.kind))
            player.play()
            return

    @Slot()
    def _error(self):
        if self.player and self.sender() is self.player:
            self._finish_frame()

    @Slot(QVideoFrame)
    def _frame(self, frame):
        if not self.sink or self.sender() is not self.sink or not frame.isValid():
            return
        if not 0 < frame.width() * frame.height() <= 16_777_216:
            self._finish_frame()
            return
        self._finish_frame(_thumbnail(frame.toImage()))

    def _finish_frame(self, preview=""):
        self.timeout.stop()
        if self.player:
            self.player.stop()
            self.player.setVideoSink(None)
            self.player.setSource(QUrl())
            self.player.deleteLater()
            self.player = self.sink = None
        key, self.current = self.current, ""
        job = self.jobs.get(key)
        if job:
            if job.item.get("id"):
                self.jobs.pop(key)
            if preview and job.item in job.items:
                job.item["preview"] = preview
                if job.items is self.client.attachments:
                    self.client.changed.emit()
        self.start.start()
