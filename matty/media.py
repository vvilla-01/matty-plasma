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
    videoEnded = Signal()
    videoProgress = Signal(float)
    gifs = Signal("QVariantList")

    def __init__(self, client):
        super().__init__()
        self.client = client
        self.cache = OrderedDict()
        self.writer = QThreadPool(self)
        self.writer.setMaxThreadCount(1)
        self._queued = 0
        self._queue_lock = Lock()
        if hasattr(client, "_ahead"):
            client._ahead.writer = WeakMethod(self._enqueue)
        self.pending = set()
        self.animations = {}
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
            if video and not f.get("has_preview_image"):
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
        self._normalizer = QtNormalizer(
            player, getattr(self.client, "settings", {}).get("normalizeMedia", True)
        )
        player.destroyed.connect(self._forget_player)

    @Slot()
    def _forget_player(self):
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
                    self.cache.pop(key)
                    movie = self.animations.pop(key, None)
                    if movie:
                        movie.clear()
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
        src = self.cache[key]
        if src.startswith("data:image/gif;base64,"):
            # AnimatedImage with cache disabled needs a seekable stream to repeat frames.
            if key not in self.animations:
                self.animations[key] = GifPreview()
            return self.animations[key].show(src)
        return src

    def _remember(self, key, src):
        self.cache[key] = src
        while sum(map(len, self.cache.values())) > 40 * MIB or len(self.animations) >= 64:
            oldest, _ = self.cache.popitem(last=False)
            movie = self.animations.pop(oldest, None)
            if movie:
                movie.clear()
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
            self.cache.move_to_end(key)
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
            if key != self.still_key and key not in self.no_still and len(self.stills) < 32:
                self.stills[key] = target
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
        """One short, silent decode at a time. Never pass a URL or credentials to a decoder."""
        if self.still_key or not self.stills:
            return
        key, target = self.stills.popitem(last=False)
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
            if "no-store" not in (headers or {}).get("cache-control", "").lower():
                self.still_target = target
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
            self._finish_still(bytes(buffer.data()))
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

    def _finish_still(self, data=b"", remember=True):
        self._stop_decoder()
        key, self.still_key = self.still_key, ""
        target, self.still_target = self.still_target, None
        src = image_source(data)
        if src:
            self._received(key, src, data, target)
        elif remember and key:
            self.no_still[key] = None
            if len(self.no_still) > 400:
                self.no_still.popitem(last=False)
        self._next_still()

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
