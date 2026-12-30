"""Authenticated chat media, optional encrypted pictures and isolated public GIF requests."""

import base64
import json
import os
import re
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from fcntl import F_ADD_SEALS, fcntl
from functools import partial
from threading import Event, Lock
from urllib.parse import parse_qsl, urlencode
from weakref import WeakMethod

from PySide6.QtCore import (
    QBuffer,
    QIODevice,
    QObject,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

from .decoder import SEALS, video_frame
from .formatting import _web, beside_gifs, markdown
from .offline import direct
from .picture_encoding import avif_ready
from .picture_info import probe
from .pictures import PREVIEW_BOX, PreviewProvider, moving, moving_webp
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


def passed_on(path):
    """Giphy's own address of a preview that Matty Plugin passes on. Empty for anything else."""
    if not isinstance(path, str) or not path.startswith("/"):
        return ""
    route, _, query = path.partition("?")
    try:
        [(name, address)] = parse_qsl(query, strict_parsing=True, errors="strict")
    except ValueError:
        return ""
    return (
        address if name == "url" and route.endswith("/plugins/ceo.villa.matty/api/v1/gifs/picture") else ""
    )


def searches_no_longer(status, data):
    """Whether a server that answers a GIF search so asks Giphy for nobody (any more).

    It was switched off a moment ago, has no such route or runs no plugins. To a reader who has not
    linked a stream, an older plugin says of any route it doesn't know that it is for those who have.
    """
    code = data.get("code") if isinstance(data, dict) else ""
    return status in (307, 404, 501) or (status == 403 and code in ("locked", "watch_only"))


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
COVER_LIMIT = MIB
COVER_URL = re.compile(
    r"https://(?:i\.scdn\.co/image/[a-fA-F0-9]{40}|"
    r"i\.ytimg\.com/vi/[a-zA-Z0-9_-]{11}/(?:mqdefault|hqdefault|sddefault|maxresdefault|default)\.jpg)"
)
VIDEO_LIMIT = 128 * MIB
STILL_LIMIT = 2 * MIB
INDEX_LIMIT = MIB // 2
IMAGE_BUDGETS = (40 * MIB, 16 * MIB)
MINIATURES = 1024
# More than there are pictures kept in memory.
STRAIGHT = 4096
# Moving pictures of other sites: loaded from there, through Mattermost's image
# proxy, or only as the copy that Matty Plugin keeps. A result of the GIF search
# comes the first or the second way, or as Matty Plugin passes it on without keeping it.
EXTERNAL = ("public:", "proxy:", "copy:", "search:")
# Pictures that Matty Plugin has for the cards of its announcements. Anybody may read them.
ANNOUNCED = "/plugins/ceo.villa.matty/static/announce/"
_still_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="matty-still")


def filename(name):
    """Treat the server's suggestion as a single display name."""
    name = re.sub(r"[\\/\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "_", str(name or ""))
    return name.encode("utf8", "replace")[:220].decode("utf8", "ignore").strip(". ") or "Attachment"


def image_source(data, pixels=40_000_000):
    """Check the format and size only. The pixels are decoded in another process."""
    found = probe(data) if data and len(data) <= IMAGE_LIMIT else None
    if not found:
        return ""
    kind, width, height = found
    if width * height > (min(pixels, 12_000_000) if kind == "gif" else pixels):
        return ""
    return f"data:image/{kind};base64," + base64.b64encode(data).decode()


def gif_like(data):
    """A GIF, or a WebP that moves: a site or the server can give one for the other."""
    return data.startswith((b"GIF87a", b"GIF89a")) or moving_webp(data[:21])


def _drawable(mime):
    """Whether the picture helper can show a file that the server made no preview of."""
    return mime in ("image/png", "image/jpeg", "image/webp", "image/bmp") or (
        mime == "image/avif" and avif_ready()
    )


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


def _probe_file(data, tail, size):
    # Give FFmpeg native seeks, including for a trailing MP4 index. Sparse
    # memory files retain the exact sample offsets without downloading or
    # allocating the intervening movie bytes.
    handle = os.fdopen(os.memfd_create("matty-poster", os.MFD_CLOEXEC), "w+b", buffering=0)
    fd = handle.fileno()
    try:
        if os.pwrite(fd, data, 0) != len(data) or (
            tail and os.pwrite(fd, tail, size - len(tail)) != len(tail)
        ):
            raise OSError("Incomplete video probe")
    except OSError:
        handle.close()
        raise
    return handle


def _frame_poster(frame):
    if not frame.isValid() or not 0 < frame.width() * frame.height() <= 16_777_216:
        return b""
    return _poster(frame.toImage())


def _poster(image):
    if image.isNull():
        return b""
    if max(image.width(), image.height()) > 720:
        image = image.scaled(720, 720, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    return bytes(buffer.data()) if image.save(buffer, "WEBP", 82) else b""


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
    unreadable = Signal(str)
    _still_ready = Signal(object, bytes)
    video = Signal(int)
    videoFailed = Signal(str)
    videoEnded = Signal()
    videoProgress = Signal(float)
    gifs = Signal("QVariantList")
    gifsFailed = Signal(str)

    def __init__(self, client):
        super().__init__()
        self.client = client
        self.cache = {}
        self.previews = None
        self.miniatures = OrderedDict()
        self._recent = (OrderedDict(), OrderedDict())
        self._usage = [0, 0]
        self.writer = QThreadPool(self)
        self.writer.setMaxThreadCount(1)
        self._queued = 0
        self._queue_lock = Lock()
        if hasattr(client, "_ahead"):
            client._ahead.writer = WeakMethod(self._enqueue)
        self.pending = set()
        self.unpreviewed = set()
        # Pictures that came straight from another site, which saw this computer's address. Every
        # other one came from the signed-in server.
        self.straight = OrderedDict()
        self.external = set()
        self.external_epoch = 0
        self.cover_replies = set()
        self.cover_epoch = 0
        if hasattr(client, "prefs"):
            client.prefs.connect(self._preferences_changed)
        self.http = direct(QNetworkAccessManager(self))
        self.fd = self.play_reply = None
        self.video_origin = None
        self.play_serial = self.generation = self.session = 0
        self.stills = OrderedDict()
        self.no_still = OrderedDict()
        self.still_key = ""
        self.still_target = None
        self._decoding = None
        self._still_ready.connect(self._still_decoded, Qt.QueuedConnection)
        self._player = None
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
        self._cancel_covers()
        if self.previews:
            self.previews.clear()
        self.miniatures.clear()
        self.cache.clear()
        for index in self._recent:
            index.clear()
        self._usage = [0, 0]
        self.pending.clear()
        self.unpreviewed.clear()
        self.straight.clear()
        self.stills.clear()
        self.no_still.clear()
        self.still_key = ""
        self.still_target = None
        self._stop_decoder()
        if not keep_video:
            self.closeVideo()
        self.gifs.emit([])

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
            size = f.get("size")
            size = size if type(size) is int and 0 < size < 2**53 else 0
            if not video and not f.get("has_preview_image") and 0 < size <= IMAGE_LIMIT and _drawable(mime):
                self.unpreviewed.add(path)
            w, h = f.get("width"), f.get("height")
            has_dimensions = all(type(n) is int and 0 < n <= 100000 for n in (w, h))
            known = self.previews.aspect(path) if self.previews else None
            result.append(
                dict(
                    id=key,
                    name=filename(f.get("name")),
                    video=video,
                    gif=mime == "image/gif",
                    preview=path,
                    hasDimensions=bool(known) or has_dimensions,
                    aspect=known or (w / h if has_dimensions else 16 / 9),
                    width=w if has_dimensions else 0,
                    height=h if has_dimensions else 0,
                    size=size if type(size) is int and 0 < size < 2**53 else 0,
                    miniature=self._miniature(key, f.get("mini_preview")),
                )
            )
        return result

    def _miniature(self, ident, value):
        """A key for the tiny picture inside a post, available before any download."""
        key = f"mini/{ident}"
        if key not in self.miniatures:
            src = miniature(value)
            if not src:
                return ""
            self.miniatures[key] = src
            if len(self.miniatures) > MINIATURES:
                self._provider().drop(self.miniatures.popitem(last=False)[0])
        self.miniatures.move_to_end(key)
        return key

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
                if re.fullmatch(r"files/[A-Za-z0-9]+", key):
                    return key
                # The server replaces addresses of other sites with its own image proxy.
                url = self._proxied(key)
                break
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
        return "copy:" + url if self._keeps_copy(url) else ""

    @Slot(str, result=str)
    def cardKey(self, url):
        """The same for a picture in a card, which can also be one that Matty Plugin has for announcements."""
        api = self.client.api
        if url and api.my_id and not (api.demo or api.offline):
            for root in (api.base + ANNOUNCED, ANNOUNCED):
                if url.startswith(root) and re.fullmatch("[0-9a-f]{16}", ident := url[len(root) :]):
                    return "announce/" + ident
        # From another site only a GIF is drawn, so nothing else is asked for. That keeps the address of
        # another server of the user's from this one, too.
        key = self.gifKey(url)
        return "" if key.startswith(EXTERNAL) and not re.search(r"\.gif(?:[?#]|$)", key, re.I) else key

    @Slot(str, result=str)
    def searchKey(self, url):
        """The same for a result of the GIF search, which nobody has posted: no copy is made of it."""
        return "search:" + url if giphy_asset(url) and self.gifKey(url) else ""

    def _external_key(self, key):
        """What the key of another site's picture would be now, empty when it may not be loaded."""
        kind, url = key.split(":", 1)
        return (self.searchKey if kind == "search" else self.gifKey)(url)

    def _keeps_copy(self, url):
        """Whether Matty Plugin offers this server's own copies of pictures from that site."""
        plugin = getattr(self.client, "plugin", None)
        return bool(plugin and plugin.keeps_copy(url))

    def _proxied(self, path):
        """The address inside a link to this server's image proxy. It must pass every check of its own."""
        route, _, query = path.partition("?")
        if route != "image" or not getattr(self.client, "imageProxyEnabled", False):
            return ""
        try:
            [(name, address)] = parse_qsl(query, strict_parsing=True, errors="strict")
        except ValueError:
            return ""
        return address if name == "url" else ""

    def _cancel_external(self):
        self.external_epoch += 1
        self.pending = {key for key in self.pending if not key.startswith(EXTERNAL)}
        for reply in list(self.external):
            if reply.isRunning():
                reply.abort()
        self.external.clear()

    def _covers_enabled(self):
        client = self.client
        api = client.api
        return (
            client.settings.get("linkPreviews")
            and not client.settings.get("disposableLinks")
            # Before that, nobody knows whether the server has an image proxy.
            and getattr(client, "serverConfigured", False)
            and getattr(client, "online", False)
            and not (api.offline or api.demo)
            and api.my_id
            and bool(api.token)
        )

    @Slot(str, result=str)
    def coverKey(self, url):
        """Only fixed, query-free artwork paths can reach the image proxy or the site itself."""
        if isinstance(url, str) and COVER_URL.fullmatch(url) and self._covers_enabled():
            return "cover:" + url
        return ""

    def _cancel_covers(self):
        self.cover_epoch += 1
        self.pending = {key for key in self.pending if not key.startswith("cover:")}
        for reply in list(self.cover_replies):
            if reply.isRunning():
                reply.abort()
        self.cover_replies.clear()

    def _load_cover(self, key):
        url = key.removeprefix("cover:")
        epoch = self.cover_epoch
        self.pending.add(key)
        self.straight.pop(key, None)

        def got(data, error, status=0, headers=None):
            if epoch != self.cover_epoch:
                return
            self.pending.discard(key)
            if (
                error
                or status != 200
                or self.coverKey(url) != key
                or not isinstance(data, bytes)
                or len(data) > COVER_LIMIT
                or not data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"))
                or (data.startswith(b"\x89PNG") and b"acTL" in data.partition(b"IDAT")[0])
            ):
                return
            src = image_source(data, pixels=2_097_152)
            if not src.startswith(("data:image/jpeg;", "data:image/png;")):
                return
            if "no-store" not in (headers or {}).get("cache-control", "").lower():
                shown = self._remember(key, src)
            else:
                shown = self._provider().register(key, src)
            if shown:
                self.ready.emit(key, shown)

        def answered(data, error, status=0, headers=None):
            # Opting out or leaving the server also ends this request. Nobody
            # else may be asked then.
            if epoch != self.cover_epoch:
                return
            if self._copied(data, error, status, headers, (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
                got(data, "", status, headers)
            elif self.coverKey(url) == key and self._has_none(error, status):
                load()
            else:
                self.pending.discard(key)

        def straight(data, error, status=0):
            if epoch == self.cover_epoch and not error:
                self._came_straight(key)
            got(data, error, status)

        # Never the encrypted attachment store. Without an image proxy the
        # site gets a request of its own, with nothing from the signed-in server.
        def load():
            if getattr(self.client, "imageProxyEnabled", False):
                self._watch_cover(
                    self.client.req("GET", "/image?" + urlencode({"url": url}), got, raw=True, media=True)
                )
            else:
                self._watch_cover(self._anonymous(url, straight))

        if self._keeps_copy(url):
            self._watch_cover(self.client.plugin.picture(url, answered))
        else:
            load()

    def _watch_cover(self, reply):
        if reply is not None:
            self.cover_replies.add(reply)
            reply.finished.connect(lambda: self.cover_replies.discard(reply))
            bound_reply(reply, COVER_LIMIT)

    @staticmethod
    def _copied(data, error, status, headers, kinds=b""):
        """Only what says it is a copy is one, not a page that some proxy answers with.

        A site can also give the server a WebP where it gives others what the address says.
        """
        return (
            not error
            and status == 200
            and (headers or {}).get("x-matty-picture") == "copy"
            and isinstance(data, bytes)
            and data.startswith(kinds)
        )

    @staticmethod
    def _has_none(error, status):
        """Whether the server has said that there is no copy, so that the site may be asked.

        Not when its answer never came or broke off, as over a picture that is too large to show.
        """
        return status not in (0, 200) or not error

    def _anonymous(self, url, got):
        reply = self.http.get(anonymous_request(url))

        def done():
            status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) or 0
            ok = status == 200 and not reply.error().value and not reply.property("oversize")
            got(bytes(reply.readAll()) if ok else None, "" if ok else "Picture unavailable.", status)
            reply.deleteLater()

        reply.finished.connect(done)
        return reply

    @Slot(QObject)
    def watchPlayback(self, player):
        self._player = player
        player.set_normalization(getattr(self.client, "settings", {}).get("normalizeMedia", True))
        player.destroyed.connect(self._forget_player)

    @Slot()
    def _forget_player(self):
        self._player = None

    def detachPlayback(self):
        if self._player:
            self._player.close()
            self._forget_player()

    def _preferences_changed(self):
        if self._player:
            self._player.set_normalization(self.client.settings.get("normalizeMedia", True))
        if not self._covers_enabled():
            self._cancel_covers()
            for key in list(self.cache):
                if key.startswith("cover:"):
                    self._drop(key)
        if not self.client.settings.get("remoteGifs"):
            self.generation += 1
            self._cancel_external()
            # Drop remote URLs and seekable animation handles on opt-out.
            for key in list(self.cache):
                if key.startswith(EXTERNAL):
                    self._drop(key)
            self.gifs.emit([])

    def _searched_there(self):
        """The plugin, while it asks Giphy for the GIF search in this computer's place."""
        plugin = getattr(self.client, "plugin", None)
        return plugin if plugin and plugin.searches_gifs else None

    def _external_gif(self, key, got):
        """The server's own copy first, if it keeps any. Without one, the way it was before."""
        kind, url = key.split(":", 1)
        if kind == "search" and (plugin := self._searched_there()):
            return self._watch_external(plugin.gifs("picture", {"url": url}, got))
        if kind == "search" or not self._keeps_copy(url):
            return self._remote_gif(key, got)
        session, epoch = self.session, self.external_epoch

        def answered(data, error, status=0, headers=None):
            # Turning remote GIFs off or leaving the server also ends this request.
            # Nobody else may be asked then.
            if session != self.session or epoch != self.external_epoch:
                return
            copied = self._copied(data, error, status, headers) and gif_like(data)
            if copied or kind == "copy" or not self._has_none(error, status) or self.gifKey(url) != key:
                got(data if copied else None, "" if copied else "GIF unavailable.", status, headers)
            else:
                bound_reply(self._remote_gif(key, got), IMAGE_LIMIT)

        return self._watch_external(self.client.plugin.picture(url, answered))

    def _watch_external(self, reply):
        if reply is not None:
            self.external.add(reply)
            reply.finished.connect(lambda: self.external.discard(reply))
        return reply

    def _remote_gif(self, key, got):
        kind, url = key.split(":", 1)
        if kind == "search":
            kind = self.gifKey(url).partition(":")[0]
            # The web server can answer for Mattermost's image proxy with Matty Plugin's copies, and
            # one would be made of this.
            if kind == "proxy" and self._keeps_copy(url):
                kind = "public"
        if kind == "proxy":
            reply = self.client.req("GET", "/image?" + urlencode({"url": url}), got, raw=True, media=True)
        elif kind != "public":
            # Nothing else may be loaded from its site.
            return QTimer.singleShot(0, lambda: got(None, "GIF unavailable."))
        else:
            request = anonymous_request(url)
            reply = self.http.get(request)
            session, epoch = self.session, self.external_epoch

            def done():
                status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
                ok = status == 200 and not reply.error().value and not reply.property("oversize")
                if ok and (session, epoch) == (self.session, self.external_epoch):
                    self._came_straight(key)
                got(bytes(reply.readAll()) if ok else None, "" if ok else "GIF unavailable.")
                reply.deleteLater()

            reply.finished.connect(done)
        return self._watch_external(reply)

    def previewProvider(self):
        self.previews = PreviewProvider()
        self.previews.ready.connect(self.ready)
        self.previews.missing.connect(self._undecodable)
        return self.previews

    def _provider(self):
        return self.previews or self.previewProvider()

    def _undecodable(self, key):
        if key.endswith("/preview"):
            self.previewMissing.emit(key)
        self.unreadable.emit(key)

    def pixels(self, key):
        """One finished still for text and icons, or None. The ready signal says when to ask again."""
        if key not in self.cache:
            self.image(key)
        src = self.cache.get(key)
        if not src:
            return None
        # A moving picture needs a second entry for its first frame.
        return self._provider().still("still:" + key if moving(src) else key, src)

    @Slot(str, result=bool)
    def decodedPreview(self, key):
        return bool(self.previews and self.previews.decoded(key))

    def _cached_source(self, key):
        for index in self._recent:
            if key in index:
                index.move_to_end(key)
                break
        src = self.cache[key]
        whole = key.startswith("files/") and not key.endswith(("/preview", "/thumbnail", "/still"))
        return self._provider().register(key, src, None if whole else PREVIEW_BOX)

    @Slot(str, result=bool)
    def holds(self, key):
        """Whether showing this picture needs no request."""
        return key in self.cache or key in self.miniatures

    def _came_straight(self, key):
        self.straight[key] = None
        self.straight.move_to_end(key)
        if len(self.straight) > STRAIGHT:
            self.straight.popitem(last=False)

    @Slot(str, result=str)
    def way(self, key):
        """How a picture that is shown came to this computer, for the mark in its corner.

        "server" when the signed-in server handed it out: a file on it, or another site's picture
        through its image proxy, from the copies that Matty Plugin keeps or through its GIF search.
        "site" when it was loaded from that site itself. It says what happened, not what the
        settings are now.
        """
        if key not in self.straight:
            return "server" if key else ""
        self.straight.move_to_end(key)
        return "site"

    def _drop(self, key):
        self.cache.pop(key, None)
        if self.previews:
            self.previews.drop(key)
            self.previews.drop("still:" + key)
        for group, index in enumerate(self._recent):
            self._usage[group] -= index.pop(key, 0)

    def _remember(self, key, src):
        # A few full-size photos should not evict every avatar, emoji and
        # poster. Maintain independent byte and entry limits in constant time.
        if key in self.cache:
            self._drop(key)
        small = key.startswith(("users/", "emoji/", "teams/", "cover:")) or key.endswith(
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
        if url := self._remember(key, src):
            self.ready.emit(key, url)

    @Slot(str, result=str)
    def image(self, key):
        if key.startswith("mini/"):
            src = self.miniatures.get(key)
            return self._provider().register(key, src) if src else ""
        if not key or self.client.api.demo or not self.client.api.my_id:
            return ""
        cover = key.startswith("cover:")
        if cover and self.coverKey(key.removeprefix("cover:")) != key:
            return ""
        external = key.startswith(EXTERNAL)
        if external and self._external_key(key) != key:
            return ""
        if key in self.cache:
            return self._cached_source(key)
        if key in self.pending:
            return ""
        if cover:
            self._load_cover(key)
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
            r"announce/[0-9a-f]{16}|"
            r"(?:users|files|emoji|teams)/[a-zA-Z0-9]+(?:/(?:preview|thumbnail|image))?(?:\?_=\d+)?",
            key,
        ):
            return ""
        self.pending.add(key)
        self.straight.pop(key, None)
        session = self.session
        epoch = self.external_epoch

        def fetch(path, whole=False):
            callback = partial(got, whole=whole)
            if key.startswith("announce/"):
                path = ANNOUNCED + key.removeprefix("announce/")
                return self.client.api.request("GET", path, callback, raw=True, media=True)
            return self.client.req("GET", "/" + path, callback, raw=True, media=True)

        def got(data, error, status=0, headers=None, whole=False):
            if session != self.session or (external and epoch != self.external_epoch):
                return
            if status == 400 and key in self.unpreviewed and not whole:
                # Mattermost can't draw some pictures, such as AVIF. Shrink the file itself for the tile.
                bound_reply(fetch(key.removesuffix("/preview"), True), IMAGE_LIMIT)
                return
            self.pending.discard(key)
            if external and (
                not self.client.settings.get("remoteGifs")
                or not isinstance(data, bytes)
                or not gif_like(data)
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

        bound_reply(self._external_gif(key, got) if external else fetch(key), IMAGE_LIMIT)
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
        try:
            handle = _probe_file(data, tail, size)
        except OSError:
            self._finish_still(remember=False)
            return
        cancelled = self._decoding = Event()

        def run():
            with handle:
                image = video_frame(handle.fileno(), video_format(data[:16]), 720, 5, cancelled)
            try:
                self._still_ready.emit(cancelled, _poster(image))
            except RuntimeError:
                pass  # Matty is closing.

        _still_worker.submit(run)

    @Slot(object, bytes)
    def _still_decoded(self, job, data):
        if job is self._decoding:
            self._finish_still(data)

    def _stop_decoder(self):
        job, self._decoding = self._decoding, None
        if job:
            job.set()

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
        ):
            return
        sink = player.videoSink
        # The process that plays it may still be starting.
        frame = sink.videoFrame() if sink and player.ready else None
        if frame and frame.isValid():
            data = _frame_poster(frame)
            src = image_source(data)
            if src:
                self.no_still.pop(key, None)
                self.stills.pop(key, None)
                self._received(key, src, data, target)
        elif attempt < 20:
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
            self.fd = os.memfd_create("matty-video", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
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
            try:
                # The process that plays it may only read.
                fcntl(self.fd, F_ADD_SEALS, SEALS)
            except OSError as exc:
                failed(str(exc))
                return
            self.video.emit(self.fd)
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
        kind = "search" if term else "trending"
        params = dict(api_key=self.client._giphy, q=term, rating="g", limit=18)
        if plugin := self._searched_there():
            self._search_there(plugin, kind, params)
        else:
            self._search_giphy(kind, params)

    def _search_there(self, plugin, kind, params):
        """The server searches. Whatever it says, Giphy does not hear of it from here."""
        gen = self.generation

        def done(data, error, status, headers):
            if gen != self.generation or not self.client.canGif:
                return
            if searches_no_longer(status, data):
                plugin.forget_gifs()
                return self._search_giphy(kind, params)
            if error or not isinstance(data, bytes):
                self.gifsFailed.emit(error or "GIFs aren't loading. Try again.")
                return
            self._found(data, passed_on)

        bound_reply(self._watch_external(plugin.gifs(kind, params, done)), 2 * MIB)

    def _search_giphy(self, kind, params):
        gen = self.generation
        url = f"https://api.giphy.com/v1/gifs/{kind}?" + urlencode(params)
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
            except ValueError:
                self._search_failed()
                return
            self._found(bytes(reply.readAll()))

        reply.finished.connect(done)

    def _search_failed(self):
        self.client.feedback.emit("Giphy search failed.")
        self.gifsFailed.emit("Giphy search failed.")

    def _found(self, data, preview=str):
        """The GIFs in Giphy's answer. preview makes Giphy's address of the one that stands there."""
        try:
            items = json.loads(data)["data"]
            if not isinstance(items, list):
                raise ValueError
        except (ValueError, TypeError, KeyError, RecursionError):
            self._search_failed()
            return
        result = []
        for item in items[:18]:
            try:
                pic = item["images"]["fixed_height"]["url"]
                thumb = preview(item["images"]["fixed_height_small"]["url"])
            except (TypeError, KeyError):
                # Giphy has not made every GIF in every size.
                continue
            if all(giphy_asset(v) for v in (pic, thumb)):
                result.append({"url": pic, "thumb": thumb})
        self.gifs.emit(result)
