"""Authenticated chat media, optional encrypted pictures and isolated public GIF requests."""

import base64
import json
import os
import re
from collections import OrderedDict
from pathlib import Path
from threading import Lock
from urllib.parse import urlencode
from weakref import WeakMethod

from PySide6.QtCore import (
    QBuffer,
    QFile,
    QFileDevice,
    QIODevice,
    QObject,
    QStandardPaths,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QImageReader
from PySide6.QtMultimedia import QMediaPlayer, QVideoFrame, QVideoSink
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

from .banner import GifPreview
from .formatting import _web, beside_gifs, markdown
from .normalization import QtNormalizer
from .storage import IMAGE_LIMIT


def giphy_asset(url):
    return (
        isinstance(url, str)
        and bool(
            re.fullmatch(
                r"https://(?:media[0-9]*|i)\.giphy\.com/(?:media/)?[a-zA-Z0-9_./~-]+\.gif(?:\?[^\s\\<>#()]*)?",
                url,
            )
        )
        and ".." not in url.split("?", 1)[0].split("/")
    )


def anonymous_request(url):
    request = QNetworkRequest(QUrl(url))
    request.setTransferTimeout(15000)
    attr = QNetworkRequest.Attribute
    request.setAttribute(attr.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
    for policy in (
        attr.CookieLoadControlAttribute,
        attr.CookieSaveControlAttribute,
        attr.AuthenticationReuseAttribute,
    ):
        request.setAttribute(policy, QNetworkRequest.LoadControl.Manual)
    return request


MIB = 1024 * 1024
VIDEO_LIMIT = 128 * MIB
STILL_LIMIT = 2 * MIB
INDEX_LIMIT = MIB // 2
IMAGE_BUDGETS = (40 * MIB, 16 * MIB)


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
    if kind == b"gif" and (size.width() * size.height() > 12_000_000 or reader.read().isNull()):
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


def _mp4_index(data, content_range):
    """Find a bounded missing MP4 index after the first media-data box."""
    header = re.fullmatch(r"bytes 0-(\d{1,10})/(\d{1,10})", content_range)
    if not header or int(header[1]) + 1 != len(data):
        return None
    size = int(header[2])
    if not len(data) < size <= VIDEO_LIMIT:
        return None
    pos = 0
    for _ in range(64):
        if pos + 8 > len(data):
            break
        length = int.from_bytes(data[pos : pos + 4])
        tag = data[pos + 4 : pos + 8]
        if length == 1 and pos + 16 <= len(data):
            length = int.from_bytes(data[pos + 8 : pos + 16])
            if length < 16:
                break
        if tag == b"moov" or length < 8:
            break
        pos += length
        if tag == b"mdat" and pos + 8 <= size and size - pos <= INDEX_LIMIT:
            # The beginning of the moov box may be in the first response.
            return max(pos, len(data)), size
    return None


def _preview_source(player, data, tail, size):
    # Give FFmpeg native seeks, including for a trailing MP4 index. Sparse
    # memory files retain the exact sample offsets without downloading or
    # allocating the intervening movie bytes. The parent owns the descriptor.
    handle = QFile(player)
    fd = os.memfd_create("matty-poster")
    try:
        if os.pwrite(fd, data, 0) != len(data) or (
            tail and os.pwrite(fd, tail, size - len(tail)) != len(tail)
        ):
            raise OSError("Incomplete video probe")
        if not handle.open(fd, QIODevice.ReadOnly, QFileDevice.AutoCloseHandle):
            raise OSError("Cannot read video probe")
    except OSError:
        os.close(fd)
        raise
    return QUrl.fromLocalFile(f"/proc/self/fd/{fd}")


def _poster_jpeg(frame):
    if not frame.isValid() or not 0 < frame.width() * frame.height() <= 16_777_216:
        return b""
    image = frame.toImage()
    if max(image.width(), image.height()) > 720:
        image = image.scaled(720, 720, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    return bytes(buffer.data()) if image.save(buffer, "JPEG", 82) else b""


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
    previewMissing = Signal(str)
    video = Signal(str)
    videoFailed = Signal(str)
    videoEnded = Signal()
    videoProgress = Signal(float)
    gifs = Signal("QVariantList")

    def __init__(self, client):
        super().__init__()
        self.client = client
        self.cache = {}
        self._recent = (OrderedDict(), OrderedDict())
        self._usage = [0, 0]
        self.writer = QThreadPool(self)
        self.writer.setMaxThreadCount(1)
        self._queued = 0
        self._queue_lock = Lock()
        if hasattr(client, "_ahead"):
            client._ahead.writer = WeakMethod(self._enqueue)
        self.pending = set()
        self.animations = OrderedDict()
        self.external = set()
        self.external_epoch = 0
        if hasattr(client, "prefs"):
            client.prefs.connect(self._preferences_changed)
        self.http = QNetworkAccessManager(self)
        self.fd = self.play_reply = None
        self.video_origin = None
        self.play_serial = self.generation = self.session = 0
        self.stills = OrderedDict()
        self.no_still = OrderedDict()
        self.still_key = ""
        self.still_target = None
        self.decoder = self.sink = None
        self._normalizer = None
        self._player = None
        self.timeout = QTimer(self, singleShot=True, interval=5000)
        self.timeout.timeout.connect(self._finish_still)
        client.sessionEnded.connect(self._switch)
        if hasattr(client, "accountEnded"):
            client.accountEnded.connect(self._revoke)
            client.channelLost.connect(self._revoke)
            client.mediaRemoved.connect(self._revoke)
            client.pluginVideoRequested.connect(self._replace)

    def _switch(self):
        # Images, search results and decoders are strictly workspace-local.
        # Only the one playing video may retain its owner and private fd.
        self.clear(keep_video=bool(self.video_origin))

    def _revoke(self, serial, channel=None, post=None):
        if self.video_origin:
            origin, room, pid = self.video_origin
            if origin == serial and (channel is None or channel == room) and (post is None or post == pid):
                self._replace()

    def _replace(self):
        if self.video_origin:
            self.videoEnded.emit()
            if self.video_origin:
                self.closeVideo()

    def clear(self, keep_video=False):
        self.session += 1
        self.generation += 1
        self._cancel_external()
        for movie in self.animations.values():
            movie.clear()
        self.animations.clear()
        self.cache.clear()
        for index in self._recent:
            index.clear()
        self._usage = [0, 0]
        self.pending.clear()
        self.stills.clear()
        self.no_still.clear()
        self.still_key = ""
        self.still_target = None
        self._stop_decoder()
        if not keep_video:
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
            if mime in ("", "application/octet-stream") and str(f.get("name", "")).lower().endswith(".gif"):
                mime = "image/gif"
            if not mime.startswith(("image/", "video/")):
                continue
            key = str(f["id"])
            video = mime.startswith("video/")
            path = "files/" + key
            if video and (not f.get("has_preview_image") or path + "/still" in self.cache):
                path += "/still"
            elif mime != "image/gif":
                path += "/preview"
            w, h = f.get("width"), f.get("height")
            has_dimensions = all(type(n) is int and 0 < n <= 100000 for n in (w, h))
            size = f.get("size")
            result.append(
                dict(
                    id=key,
                    name=filename(f.get("name")),
                    video=video,
                    gif=mime == "image/gif",
                    preview=path,
                    hasDimensions=has_dimensions,
                    aspect=w / h if has_dimensions else 16 / 9,
                    size=size if type(size) is int and 0 < size < 2**53 else 0,
                    miniature=miniature(f.get("mini_preview")),
                )
            )
        return result

    @Slot(str, "QVariantList", "QVariantList", result=str)
    def gifHtml(self, source, custom, ready):
        shown = beside_gifs(source, set(ready))
        return markdown(shown, {entry["name"]: entry["id"] for entry in custom}) if shown else ""

    @Slot(str, result=str)
    def gifKey(self, url):
        """Return a restricted loader key, never a URL to be opened by QML."""
        api = self.client.api
        if not url or api.demo or api.offline or not api.my_id:
            return ""
        prefix = api.base + "/api/v4/"
        for root in (prefix, "/api/v4/"):
            if url.startswith(root):
                key = url[len(root) :]
                return key if re.fullmatch(r"files/[A-Za-z0-9]+", key) else ""
        if not self.client.settings.get("remoteGifs"):
            return ""
        address = _web(url)
        if not address or address.scheme != "https" or address.port not in (443, None):
            return ""
        if not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,63}", address.hostname):
            return ""
        if getattr(self.client, "imageProxyEnabled", False):
            return "proxy:" + url
        if giphy_asset(url) or re.fullmatch(
            r"https://media[0-9]*\.tenor\.com/[a-zA-Z0-9_-]+/[a-zA-Z0-9_.~-]+\.gif(?:\?[^\s\\<>#()]*)?", url
        ):
            return "public:" + url
        return ""

    def _cancel_external(self):
        self.external_epoch += 1
        self.pending = {key for key in self.pending if not key.startswith(("public:", "proxy:"))}
        for reply in list(self.external):
            if reply.isRunning():
                reply.abort()
        self.external.clear()

    @Slot(QObject)
    def watchPlayback(self, player):
        self._player = player
        self._normalizer = QtNormalizer(
            player, getattr(self.client, "settings", {}).get("normalizeMedia", True)
        )
        player.destroyed.connect(self._forget_player)

    @Slot()
    def _forget_player(self):
        self._player = None
        self._normalizer = None

    def detachPlayback(self):
        if self._normalizer:
            self._normalizer.set_enabled(False)
            self._forget_player()

    def _preferences_changed(self):
        if self._normalizer:
            self._normalizer.set_enabled(self.client.settings.get("normalizeMedia", True))
        if not self.client.settings.get("remoteGifs"):
            self.generation += 1
            self._cancel_external()
            # Drop remote URLs and seekable animation handles on opt-out.
            for key in list(self.cache):
                if key.startswith(("public:", "proxy:")):
                    self._drop(key)
            self.gifs.emit([])

    def _external_gif(self, key, got):
        url = key.split(":", 1)[1]
        if key.startswith("proxy:"):
            reply = self.client.req("GET", "/image?" + urlencode({"url": url}), got, raw=True, media=True)
        else:
            request = anonymous_request(url)
            reply = self.http.get(request)

            def done():
                status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
                ok = status == 200 and not reply.error().value and not reply.property("oversize")
                got(bytes(reply.readAll()) if ok else None, "" if ok else "GIF unavailable.")
                reply.deleteLater()

            reply.finished.connect(done)
        if reply is not None:
            self.external.add(reply)
            reply.finished.connect(lambda: self.external.discard(reply))
        return reply

    def _cached_source(self, key):
        for index in self._recent:
            if key in index:
                index.move_to_end(key)
                break
        src = self.cache[key]
        if src.startswith("data:image/gif;base64,"):
            # AnimatedImage with cache disabled needs a seekable stream to repeat frames.
            if key not in self.animations:
                if len(self.animations) >= 64:
                    self._drop(next(iter(self.animations)))
                self.animations[key] = GifPreview()
            self.animations.move_to_end(key)
            return self.animations[key].show(src)
        return src

    def _drop(self, key):
        self.cache.pop(key, None)
        for group, index in enumerate(self._recent):
            self._usage[group] -= index.pop(key, 0)
        movie = self.animations.pop(key, None)
        if movie:
            movie.clear()

    def _remember(self, key, src):
        # A few full-size photos should not evict every avatar, emoji and
        # poster. Maintain independent byte and entry limits in constant time.
        if key in self.cache:
            self._drop(key)
        small = key.startswith(("users/", "emoji/", "teams/")) or key.endswith(
            ("/preview", "/thumbnail", "/still")
        )
        group = int(small and len(src) <= MIB)
        index = self._recent[group]
        self.cache[key] = src
        index[key] = len(src)
        self._usage[group] += len(src)
        while self._usage[group] > IMAGE_BUDGETS[group] or len(index) > 1024:
            self._drop(next(iter(index)))
        return self._cached_source(key)

    def _target(self, key):
        """Only a live, wallet-backed account may use its recent attachments on disk."""
        api = self.client.api
        history = getattr(self.client, "history", None)
        if (
            history
            and key.startswith(("files/", "users/", "emoji/"))
            and not (api.offline or api.demo)
            and api.token
            and api.channel_id
            and (api.base, api.my_id) == (history.base, history.user)
            and self.client.settings.get("remember")
            and self.client.settings.get("cache")
        ):
            return history, api.channel_id

    def _enqueue(self, write, size):
        # A burst of pictures must not block scrolling on fsync or fill RAM.
        # Charge a minimum per item to bound the queue to 64 small pictures.
        cost = max(size, MIB // 2)
        with self._queue_lock:
            if self._queued + cost > 32 * MIB:
                return
            self._queued += cost

        def run():
            try:
                write()
            finally:
                with self._queue_lock:
                    self._queued -= cost

        self.writer.start(run)

    def _received(self, key, src, data, target):
        # A reply or decoder may finish after a wipe, channel switch or new sign-in.
        if target and target == self._target(key):
            history, channel = target
            history.put_media(channel, key, data, self._enqueue)
        self.ready.emit(key, self._remember(key, src))

    @Slot(str, result=str)
    def image(self, key):
        if not key or self.client.api.demo or not self.client.api.my_id:
            return ""
        external = key.startswith(("public:", "proxy:"))
        if external and self.gifKey(key.split(":", 1)[1]) != key:
            return ""
        if key in self.cache:
            return self._cached_source(key)
        if key in self.pending:
            return ""
        target = self._target(key)
        if target:
            history, channel = target
            src = image_source(history.get_media(channel, key))
            if src:
                return self._remember(key, src)
        if re.fullmatch(r"files/[a-zA-Z0-9]+/still", key):
            if key != self.still_key and key not in self.no_still:
                # Fast scrolling can outpace a single decoder. Favor newly
                # displayed or revisited tiles over work for old delegates.
                self.stills[key] = target
                self.stills.move_to_end(key)
                if len(self.stills) > 32:
                    self.stills.popitem(last=False)
                self._next_still()
            return ""
        if not external and not re.fullmatch(
            r"(?:users|files|emoji|teams)/[a-zA-Z0-9]+(?:/(?:preview|thumbnail|image))?(?:\?_=\d+)?",
            key,
        ):
            return ""
        self.pending.add(key)
        session = self.session
        epoch = self.external_epoch

        def got(data, error, status=0, headers=None):
            if session != self.session or (external and epoch != self.external_epoch):
                return
            self.pending.discard(key)
            if external and (
                not self.client.settings.get("remoteGifs")
                or not isinstance(data, bytes)
                or not data.startswith((b"GIF87a", b"GIF89a"))
            ):
                error = "GIF unavailable."
            src = image_source(data) if not error else ""
            if src:
                keep = status == 200 and "no-store" not in (headers or {}).get("cache-control", "").lower()
                self._received(key, src, data, target if keep else None)
            else:
                if key.endswith("/preview") and status in (200, 204, 404, 410, 415):
                    self.previewMissing.emit(key)
                self.imageFailed.emit(
                    key, error or "Picture unavailable or too large. Try saving the file."
                )

        reply = (
            self._external_gif(key, got)
            if external
            else self.client.req("GET", "/" + key, got, raw=True, media=True)
        )
        bound_reply(reply, IMAGE_LIMIT)
        return ""

    def _next_still(self):
        """One short, silent decode at a time. Never pass network URLs or credentials to a decoder."""
        if self.still_key or not self.stills:
            return
        key, target = self.stills.popitem()
        self.still_key = key
        session = self.session

        def request(first, end, callback):
            reply = self.client.req(
                "GET",
                "/" + key.removesuffix("/still"),
                callback,
                raw=True,
                media=True,
                headers={"Range": f"bytes={first}-{end - 1}", "Accept-Encoding": "identity"},
            )
            bound_reply(reply, end - first)
            if reply is not None:
                stop = QTimer(reply, singleShot=True, interval=12000)
                stop.timeout.connect(reply.abort)
                stop.start()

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
            if "no-store" not in (headers or {}).get("cache-control", "").lower():
                self.still_target = target
            if kind == "mp4" and status == 206:
                bounds = _mp4_index(data, (headers or {}).get("content-range", ""))
                if bounds:
                    first, size = bounds

                    def got_index(tail, error, status, headers):
                        if session != self.session or key != self.still_key:
                            return
                        expected = f"bytes {first}-{size - 1}/{size}"
                        if (
                            error
                            or status != 206
                            or not tail
                            or len(tail) != size - first
                            or (headers or {}).get("content-range") != expected
                        ):
                            self._finish_still(remember=status in (200, 403, 404, 416))
                            return
                        if "no-store" in headers.get("cache-control", "").lower():
                            self.still_target = None
                        self._decode_still(data, tail, size)

                    request(first, size, got_index)
                    return
            self._decode_still(data)

        request(0, STILL_LIMIT, got)

    def _decode_still(self, data, tail=b"", size=0):
        self.decoder = player = QMediaPlayer(self)
        try:
            source = _preview_source(player, data, tail, size)
        except OSError:
            self._finish_still(remember=False)
            return
        self.sink = QVideoSink(player)
        player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._frame, Qt.QueuedConnection)
        player.errorOccurred.connect(self._decoder_error, Qt.QueuedConnection)
        self.timeout.start()
        player.setSource(source)
        player.play()

    @Slot()
    def _decoder_error(self):
        if self.decoder and self.sender() is self.decoder:
            self._finish_still()

    @Slot(QVideoFrame)
    def _frame(self, frame):
        if not self.sink or self.sender() is not self.sink or not frame.isValid():
            return
        self._finish_still(_poster_jpeg(frame))

    def _stop_decoder(self):
        self.timeout.stop()
        if self.decoder:
            self.decoder.stop()
            self.decoder.setVideoSink(None)
            self.decoder.setSource(QUrl())
            self.decoder.deleteLater()
            self.decoder = self.sink = None

    def _finish_still(self, data=b"", remember=True):
        self._stop_decoder()
        key, self.still_key = self.still_key, ""
        target, self.still_target = self.still_target, None
        src = image_source(data)
        if src:
            self._received(key, src, data, target)
        elif remember and key and key not in self.cache:
            self.no_still[key] = None
            if len(self.no_still) > 400:
                self.no_still.popitem(last=False)
        self._next_still()

    def _playback_still(self, key, serial, session, target, attempt=0):
        # A server may ignore byte ranges or use an index bigger than our
        # probe budget. Reuse an actual frame when the user plays that file.
        player = self._player
        if (
            self.session != session
            or self.play_serial != serial
            or not player
            or self.fd is None
            or key in self.cache
            or key.removesuffix("/still") + "/preview" in self.cache
            or player.source().toLocalFile() != f"/proc/self/fd/{self.fd}"
        ):
            return
        sink = player.videoSink()
        frame = sink.videoFrame() if sink else None
        if frame and frame.isValid():
            data = _poster_jpeg(frame)
            src = image_source(data)
            if src:
                self.no_still.pop(key, None)
                self.stills.pop(key, None)
                self._received(key, src, data, target)
        elif attempt < 8:
            QTimer.singleShot(
                250, self, lambda: self._playback_still(key, serial, session, target, attempt + 1)
            )

    @Slot()
    def closeVideo(self):
        self.video_origin = None
        self.play_serial += 1
        reply, self.play_reply = self.play_reply, None
        if reply is not None and reply.isRunning():
            reply.abort()
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    @Slot(str)
    @Slot(str, float)
    @Slot(str, float, str)
    def play(self, key, size=0, post=""):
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
        session = self.session
        poster = f"files/{key}/still"
        target = self._target(poster)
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

        def got(data, error, status, headers=None):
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
            if self._player and session == self.session and serial == self.play_serial:
                keep = "no-store" not in (headers or {}).get("cache-control", "").lower()
                QTimer.singleShot(
                    250,
                    self,
                    lambda: self._playback_still(poster, serial, session, target if keep else None),
                )

        # Drain the authenticated reply incrementally into a private, seekable file in memory.
        account = getattr(self.client, "_active", None)
        if account:
            self.video_origin = (account.serial, self.client.channelId, post)
            reply = account.api.request("GET", "/api/v4/files/" + key, got, raw=True, media=True)
        else:
            reply = self.client.req("GET", "/files/" + key, got, raw=True, media=True)
        if reply is not None:
            self.play_reply = reply
            bound_reply(reply, VIDEO_LIMIT)
            reply.setReadBufferSize(MIB)
            reply.readyRead.connect(receive)
            reply.downloadProgress.connect(progress)

    @Slot(str)
    def searchGif(self, term):
        if (
            not self.client.canGif
            or self.client.api.demo
            or self.client.api.offline
            or not self.client.settings.get("remoteGifs")
        ):
            return
        self.generation += 1
        gen = self.generation
        params = urlencode(dict(api_key=self.client._giphy, q=term, rating="g", limit=18))
        url = "https://api.giphy.com/v1/gifs/" + ("search" if term else "trending") + "?" + params
        reply = self.http.get(anonymous_request(url))
        self.external.add(reply)
        bound_reply(reply, 2 * MIB)

        def done():
            self.external.discard(reply)
            reply.deleteLater()
            if gen != self.generation or not self.client.canGif:
                return
            try:
                if (
                    reply.error().value
                    or reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) != 200
                    or reply.property("oversize")
                    or reply.bytesAvailable() > 2 * MIB
                ):
                    raise ValueError
                items = json.loads(bytes(reply.readAll()))["data"]
                if not isinstance(items, list):
                    raise ValueError
                result = []
                for item in items[:18]:
                    pic = item["images"]["fixed_height"]["url"]
                    thumb = item["images"]["fixed_height_small"]["url"]
                    if all(giphy_asset(v) for v in (pic, thumb)):
                        result.append({"url": pic, "thumb": thumb})
                self.gifs.emit(result)
            except (ValueError, TypeError, KeyError, RecursionError):
                self.client.feedback.emit("Giphy search failed.")

        reply.finished.connect(done)
