"""Authenticated site-bound Qt transport. No cookies, automatic redirects or disk cache."""

import json
import re

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWebSockets import QWebSocket


class ResponseHeaders(dict):
    """Keep local transport failures separate from untrusted server headers."""

    transient = False


class Transport(QObject):
    expired = Signal()
    rejected = Signal()
    realtime = Signal(str, dict)
    connection = Signal(bool)

    def __init__(self, offline=False):
        super().__init__()
        self.http = QNetworkAccessManager(self)
        self.offline = offline
        self.demo = False
        self.base = self.token = self.my_id = self.team_id = self.channel_id = ""
        self.allow_webrtc = False
        self.epoch = 0
        self.replies = set()
        self.socket = None
        self.retry = 1
        self.seq = 1
        self.retry_timer = QTimer(self, singleShot=True)
        self.retry_timer.timeout.connect(self.listen)
        self.ping = QTimer(self, interval=30000)
        self.ping.timeout.connect(self._ping)
        self.waiting = False

    def reset(self):
        self.epoch += 1
        self.retry_timer.stop()
        self.ping.stop()
        if self.socket:
            socket, self.socket = self.socket, None
            socket.abort()
            socket.deleteLater()
        for reply in list(self.replies):
            reply.abort()
        self.http.clearConnectionCache()
        self.base = self.token = self.my_id = self.team_id = self.channel_id = ""
        self.demo, self.retry = False, 1

    def request(self, method, path, callback, body=None, *, headers=None, raw=False, media=False):
        epoch = self.epoch

        def fail(reason):
            QTimer.singleShot(0, lambda: callback(None, reason, 0, {}) if epoch == self.epoch else None)

        if self.offline or self.demo or not self.base:
            return fail("Offline mode. Connect to a server to use this feature.")
        if (
            not path.startswith(("/api/v4/", "/plugins/"))
            or "\\" in path
            or "#" in path
            or any(c in path for c in "\r\n")
        ):
            return fail("Invalid request path.")
        url = QUrl(self.base + path)
        if not url.isValid() or ".." in url.path().split("/"):
            return fail("Invalid server URL.")
        req = QNetworkRequest(url)
        attr = QNetworkRequest.Attribute
        req.setAttribute(attr.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        for key in (
            attr.CookieLoadControlAttribute,
            attr.CookieSaveControlAttribute,
            attr.AuthenticationReuseAttribute,
        ):
            req.setAttribute(key, QNetworkRequest.LoadControl.Manual)
        req.setTransferTimeout(160000 if raw or method == "POST" else 30000)
        req.setRawHeader(b"User-Agent", b"MattyPlasma/0.10.0 (Linux; KDE)")
        if self.token:
            req.setRawHeader(b"Authorization", b"Bearer " + self.token.encode())
        if not media:
            req.setRawHeader(b"X-Requested-With", b"XMLHttpRequest")
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body).encode()
            req.setRawHeader(b"Content-Type", b"application/json")
        for key, val in (headers or {}).items():
            req.setRawHeader(key.encode(), str(val).encode())
        reply = self.http.sendCustomRequest(req, method.encode(), body or b"")
        self.replies.add(reply)
        limit = (128 if raw else 16) * 1024 * 1024

        def check():
            if reply.bytesAvailable() > limit:
                reply.setProperty("oversize", True)
                reply.abort()

        reply.readyRead.connect(check)

        def finish():
            self.replies.discard(reply)
            reply.deleteLater()
            if epoch != self.epoch:
                return
            status = int(reply.attribute(attr.HttpStatusCodeAttribute) or 0)
            meta = ResponseHeaders(
                {
                    bytes(k).decode("latin1").lower(): bytes(v).decode("latin1")
                    for k, v in reply.rawHeaderPairs()
                }
            )
            err = QNetworkReply.NetworkError
            meta.transient = not status and reply.error() in (
                err.ConnectionRefusedError,
                err.RemoteHostClosedError,
                err.HostNotFoundError,
                err.TimeoutError,
                err.TemporaryNetworkFailureError,
                err.NetworkSessionFailedError,
                err.ProxyConnectionRefusedError,
                err.ProxyConnectionClosedError,
                err.ProxyNotFoundError,
                err.ProxyTimeoutError,
            )
            if reply.property("oversize"):
                return callback(None, "Response exceeds the size limit.", status, meta)
            buf = bytes(reply.readAll()) if reply.isOpen() else b""
            error = ""
            good = (
                200 <= status < 300 or status == 304
            ) and reply.error() == QNetworkReply.NetworkError.NoError
            try:
                data = buf if raw and good else json.loads(buf) if buf else {}
            except (ValueError, RecursionError):
                data = None
                error = "Unexpected response. Check the server address and path."
            if not good:
                msg = (data.get("message") or data.get("error")) if isinstance(data, dict) else None
                error = str(msg or (f"HTTP {status}" if status else reply.errorString()))[:500]
            callback(data, error, status, meta)
            if (
                epoch == self.epoch
                and status == 401
                and self.my_id
                and path.startswith("/api/v4/")
                and path != "/api/v4/users/logout"
            ):
                self.expired.emit()

        reply.finished.connect(finish)
        return reply

    def _ping(self):
        if self.socket:
            if self.waiting:
                self.socket.abort()
            else:
                self.waiting = True
                self.socket.ping()

    def send(self, action, data):
        if self.socket and self.socket.isValid():
            self.seq += 1
            self.socket.sendTextMessage(json.dumps({"seq": self.seq, "action": action, "data": data}))

    def listen(self):
        if not self.my_id or not self.token or self.offline or self.demo or self.socket:
            return
        ws = self.socket = QWebSocket(parent=self)
        ws.setMaxAllowedIncomingMessageSize(8 * 1024 * 1024)
        self.seq = 0
        authenticated = False

        def connected():
            self.waiting = False
            self.ping.start()
            self.send("authentication_challenge", {"token": self.token})

        def receive(msg):
            nonlocal authenticated
            try:
                obj = json.loads(msg)
            except (ValueError, RecursionError):
                return
            if not isinstance(obj, dict) or self.socket is not ws:
                return
            if obj.get("seq_reply") == 1 and not authenticated:
                if obj.get("status") == "OK":
                    authenticated = True
                    self.retry = 1
                    self.connection.emit(True)
                else:
                    ws.abort()
                    self.rejected.emit()
            elif authenticated and isinstance(obj.get("event"), str) and isinstance(obj.get("data"), dict):
                self.realtime.emit(obj["event"], obj["data"])

        def lost(*_):
            if self.socket is ws:
                self.socket = None
                self.ping.stop()
                ws.deleteLater()
                self.connection.emit(False)
                self.retry_timer.start(self.retry * 1000)
                self.retry = min(self.retry * 2, 60)

        ws.connected.connect(connected)
        ws.pong.connect(lambda *_: setattr(self, "waiting", False))
        ws.textMessageReceived.connect(receive)
        ws.disconnected.connect(lost)
        ws.errorOccurred.connect(lost)
        ws.open(QUrl(re.sub("^http", "ws", self.base) + "/api/v4/websocket"))
