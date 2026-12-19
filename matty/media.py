"""Authenticated in-memory attachments and separate opt-in Giphy searches."""

import base64
import json
import os
import re
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlencode

from PySide6.QtCore import QBuffer, QIODevice, QObject, QStandardPaths, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QImageReader
from PySide6.QtMultimedia import QMediaPlayer, QVideoFrame, QVideoSink
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

MIB = 1024 * 1024
IMAGE_LIMIT = 16 * MIB
VIDEO_LIMIT = 128 * MIB
STILL_LIMIT = 2 * MIB


def filename(name):
    """Treat the server's suggestion as a single display name."""
    name = re.sub(r"[\\/\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "_", str(name or ""))
    return name.encode("utf8", "replace")[:220].decode("utf8", "ignore").strip(". ") or "Attachment"


def image_source(data, pixels=40_000_000):
    if not data or len(data) > IMAGE_LIMIT:
        return ""
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.ReadOnly)
    reader = QImageReader(buffer)
    kind = bytes(reader.format())
    if kind not in (b"png", b"gif", b"jpeg", b"webp", b"avif", b"bmp"):
        return ""
    size = reader.size()
    if size.isEmpty() or size.width() * size.height() > pixels:
        return ""
    return f"data:image/{kind.decode()};base64," + base64.b64encode(data).decode()


def miniature(value):
    if isinstance(value, str) and len(value) < 32768:
        try:
            return image_source(base64.b64decode(value, validate=True), 65536)
        except ValueError:
            pass
    return ""


def video_format(header):
    """Only hand actual container bytes to the player. Never load a remote playlist."""
    if header[4:8] in (b"ftyp", b"moov", b"mdat", b"wide"):
        return "mp4"
    if header[:4] == b"RIFF" and header[8:12] == b"AVI ":
        return "avi"
    for magic, kind in (
        (b"\x1a\x45\xdf\xa3", "mkv"),
        (b"OggS", "ogv"),
        (b"FLV", "flv"),
        (b"\x30\x26\xb2\x75\x8e\x66\xcf\x11", "wmv"),
        (b"\x00\x00\x01\xba", "mpeg"),
    ):
        if header.startswith(magic):
            return kind
    return ""


def bound_reply(reply, limit):
    """Stop a server ignoring Range or sending an oversized file, including chunked replies."""
    if reply is None:
        return

    def check():
        length = reply.header(QNetworkRequest.KnownHeaders.ContentLengthHeader) or 0
        if reply.isRunning() and (int(length) > limit or reply.bytesAvailable() > limit):
            reply.setProperty("oversize", True)
            reply.abort()

    reply.setReadBufferSize(limit + 1)
    reply.metaDataChanged.connect(check)
    reply.readyRead.connect(check)


class Media(QObject):
    ready = Signal(str, str)
    imageFailed = Signal(str, str)
    video = Signal(str)
    videoFailed = Signal(str)
    videoProgress = Signal(float)
    gifs = Signal("QVariantList")

    def __init__(self, client):
        super().__init__()
        self.client = client
        self.cache = OrderedDict()
        self.pending = set()
        self.http = QNetworkAccessManager(self)
        self.fd = self.play_reply = None
        self.play_serial = self.generation = self.session = 0
        self.stills = OrderedDict()
        self.no_still = OrderedDict()
        self.still_key = ""
        self.decoder = self.sink = None
        self.timeout = QTimer(self, singleShot=True, interval=5000)
        self.timeout.timeout.connect(self._finish_still)
        client.sessionEnded.connect(self.clear)

    def clear(self):
        self.session += 1
        self.generation += 1
        self.cache.clear()
        self.pending.clear()
        self.stills.clear()
        self.no_still.clear()
        self.still_key = ""
        self._stop_decoder()
        self.closeVideo()
        self.gifs.emit([])

    @Slot(str, result=QUrl)
    def saveTarget(self, name):
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        return QUrl.fromLocalFile(str(Path(folder) / filename(name)))

    @Slot("QVariantList", result="QVariantList")
    def galleryFiles(self, files):
        result = []
        for f in files:
            if not isinstance(f, dict) or not re.fullmatch(r"[a-zA-Z0-9]+", str(f.get("id") or "")):
                continue
            mime = str(f.get("mime_type") or "").lower().split(";")[0]
            if not mime.startswith(("image/", "video/")):
                continue
            key = str(f["id"])
            video = mime.startswith("video/")
            path = "files/" + key
            if video and not f.get("has_preview_image"):
                path += "/still"
            elif mime != "image/gif":
                path += "/preview"
            w, h = f.get("width"), f.get("height")
            aspect = w / h if all(type(n) is int and 0 < n <= 100000 for n in (w, h)) else 16 / 9
            size = f.get("size")
            result.append(
                dict(
                    id=key,
                    name=filename(f.get("name")),
                    video=video,
                    preview=path,
                    aspect=aspect,
                    size=size if type(size) is int and 0 < size < 2**53 else 0,
                    miniature=miniature(f.get("mini_preview")),
                )
            )
        return result

    def _remember(self, key, src):
        self.cache[key] = src
        while sum(map(len, self.cache.values())) > 40 * MIB:
            self.cache.popitem(last=False)
        self.ready.emit(key, src)

    @Slot(str, result=str)
    def image(self, key):
        if not key or self.client.api.demo or not self.client.api.my_id:
            return ""
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        if re.fullmatch(r"files/[a-zA-Z0-9]+/still", key):
            if key != self.still_key and key not in self.no_still and len(self.stills) < 32:
                self.stills[key] = None
                self._next_still()
            return ""
        if key in self.pending or not re.fullmatch(
            r"(?:users|files|emoji|teams)/[a-zA-Z0-9]+(?:/(?:preview|thumbnail|image))?(?:\?_=\d+)?", key
        ):
            return ""
        self.pending.add(key)
        session = self.session

        def got(data, error, *_):
            if session != self.session:
                return
            self.pending.discard(key)
            src = image_source(data) if not error else ""
            if src:
                self._remember(key, src)
            else:
                self.imageFailed.emit(
                    key, error or "Picture unavailable or too large. Try saving the file."
                )

        bound_reply(self.client.req("GET", "/" + key, got, raw=True, media=True), IMAGE_LIMIT)
        return ""

    def _next_still(self):
        """One short, silent decode at a time. Never pass a URL or credentials to a decoder."""
        if self.still_key or not self.stills:
            return
        key = self.stills.popitem(last=False)[0]
        self.still_key = key
        session = self.session

        def got(data, error, status, headers):
            if session != self.session or key != self.still_key:
                return
            if error or status not in (200, 206) or not data or len(data) > STILL_LIMIT:
                self._finish_still(remember=status in (200, 206, 403, 404, 416))
                return
            kind = video_format(data[:16])
            if not kind:
                self._finish_still()
                return
            self.decoder = player = QMediaPlayer(self)
            self.sink = QVideoSink(player)
            player.setVideoSink(self.sink)
            self.sink.videoFrameChanged.connect(self._frame, Qt.QueuedConnection)
            player.errorOccurred.connect(self._decoder_error, Qt.QueuedConnection)
            buffer = QBuffer(player)
            buffer.setData(data)
            buffer.open(QIODevice.ReadOnly)
            self.timeout.start()
            player.setSourceDevice(buffer, QUrl("frame." + kind))
            player.play()

        reply = self.client.req(
            "GET",
            "/" + key.removesuffix("/still"),
            got,
            raw=True,
            media=True,
            headers={"Range": f"bytes=0-{STILL_LIMIT - 1}", "Accept-Encoding": "identity"},
        )
        bound_reply(reply, STILL_LIMIT)
        if reply is not None:
            stop = QTimer(reply, singleShot=True, interval=12000)
            stop.timeout.connect(reply.abort)
            stop.start()

    @Slot()
    def _decoder_error(self):
        if self.decoder and self.sender() is self.decoder:
            self._finish_still()

    @Slot(QVideoFrame)
    def _frame(self, frame):
        if not self.sink or self.sender() is not self.sink or not frame.isValid():
            return
        image = frame.toImage().scaled(720, 720, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        if image.save(buffer, "JPEG", 82):
            self._finish_still(image_source(bytes(buffer.data())))
        else:
            self._finish_still()

    def _stop_decoder(self):
        self.timeout.stop()
        if self.decoder:
            self.decoder.stop()
            self.decoder.setVideoSink(None)
            self.decoder.setSource(QUrl())
            self.decoder.deleteLater()
            self.decoder = self.sink = None

    def _finish_still(self, src="", remember=True):
        self._stop_decoder()
        key, self.still_key = self.still_key, ""
        if src:
            self._remember(key, src)
        elif remember and key:
            self.no_still[key] = None
            if len(self.no_still) > 400:
                self.no_still.popitem(last=False)
        self._next_still()

    @Slot()
    def closeVideo(self):
        self.play_serial += 1
        reply, self.play_reply = self.play_reply, None
        if reply is not None and reply.isRunning():
            reply.abort()
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    @Slot(str)
    @Slot(str, float)
    def play(self, key, size=0):
        self.closeVideo()
        if not re.fullmatch(r"[a-zA-Z0-9]+", key) or self.client.api.demo or not self.client.api.my_id:
            self.videoFailed.emit("Video unavailable.")
            return
        if size > VIDEO_LIMIT:
            self.videoFailed.emit("Video exceeds the 128 MiB playback limit.")
            return
        try:
            self.fd = os.memfd_create("matty-video")
        except OSError as exc:
            self.videoFailed.emit(str(exc))
            return
        serial = self.play_serial
        written = 0

        def failed(message):
            self.closeVideo()
            self.videoFailed.emit(message)

        def append(chunk):
            nonlocal written
            if written + len(chunk) > VIDEO_LIMIT:
                failed("Video exceeds the 128 MiB playback limit.")
                return False
            try:
                if os.pwrite(self.fd, chunk, written) != len(chunk):
                    raise OSError("Could not buffer the complete video.")
            except OSError as exc:
                failed(str(exc))
                return False
            written += len(chunk)
            return True

        def receive():
            if serial != self.play_serial:
                return
            if reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) != 200:
                if reply.bytesAvailable() >= MIB:
                    reply.abort()
                return
            while reply.bytesAvailable() > 0:
                if not append(bytes(reply.read(MIB))):
                    return

        def progress(done, total):
            if serial == self.play_serial and total > 0:
                self.videoProgress.emit(done / total)

        def got(data, error, status, *_):
            if serial != self.play_serial:
                return
            self.play_reply = None
            if error or status != 200:
                failed(error or "Video unavailable.")
                return
            if data and not append(data):
                return
            if not video_format(os.pread(self.fd, 16, 0)):
                failed("Unsupported video format. Try saving the file.")
                return
            self.video.emit(f"file:///proc/self/fd/{self.fd}")

        # Drain the authenticated reply incrementally into a private, seekable file in memory.
        reply = self.client.req("GET", "/files/" + key, got, raw=True, media=True)
        if reply is not None:
            self.play_reply = reply
            bound_reply(reply, VIDEO_LIMIT)
            reply.setReadBufferSize(MIB)
            reply.readyRead.connect(receive)
            reply.downloadProgress.connect(progress)

    @Slot(str)
    def searchGif(self, term):
        if not self.client.canGif:
            return
        self.generation += 1
        gen = self.generation
        params = urlencode(dict(api_key=self.client._giphy, q=term, rating="g", limit=18))
        url = "https://api.giphy.com/v1/gifs/" + ("search" if term else "trending") + "?" + params
        req = QNetworkRequest(QUrl(url))
        req.setTransferTimeout(15000)
        req.setAttribute(req.Attribute.RedirectPolicyAttribute, req.RedirectPolicy.ManualRedirectPolicy)
        reply = self.http.get(req)

        def done():
            reply.deleteLater()
            if gen != self.generation or not self.client.canGif:
                return
            try:
                items = json.loads(bytes(reply.readAll()))["data"]
                result = []
                for item in items:
                    pic = item["images"]["fixed_height"]["url"]
                    thumb = item["images"]["fixed_height_small"]["url"]
                    if all(re.fullmatch(r"https://[\w.-]+\.giphy\.com/[^\s()]+", v) for v in (pic, thumb)):
                        result.append({"url": pic, "thumb": thumb})
                self.gifs.emit(result)
            except (ValueError, TypeError, KeyError):
                self.client.feedback.emit("Giphy search failed.")

        reply.finished.connect(done)
