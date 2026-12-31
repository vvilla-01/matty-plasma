"""Authenticated site-bound Qt transport. No cookies, automatic redirects or disk cache."""

import json
import re
from urllib.parse import parse_qsl, unquote

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QHttpMultiPart, QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWebSockets import QWebSocket

from . import AGENT_MARK, __version__
from .config import normalize
from .offline import direct
from .server_json import loads

REQUEST_HEADERS = {"accept", "content-type", "x-stream-handle", "if-none-match", "range", "accept-encoding"}
_PLUGIN_API = "/plugins/ceo.villa.matty/api/v1/"
# Another site's picture, through Matty Plugin's copies or Mattermost's image proxy, and the GIF search
# by way of the plugin.
FETCHED = (_PLUGIN_API + "picture?", "/api/v4/image?", _PLUGIN_API + "gifs/")

# The longest answer to a failed request that is read for what went wrong.
ERROR_LIMIT = 64 * 1024

# The longest address one of FETCHED is asked for at. The web server in front
# of Mattermost ends the whole connection over a longer one: nginx does past 8 KB.
FETCHED_ADDRESS = 8000


# These end a sign-in or take a conversation away, but only in Mattermost's own words.
FINAL = (401, 403, 404, 410)
BAD_GATEWAY = 502

# Routes the plugin answers before it has verified this session.
BOOTSTRAP = ("access", "release", "app/challenge", "app/attest")


def valid_site(base):
    try:
        return isinstance(base, str) and normalize(base) == base
    except ValueError:
        return False


def valid_token(token):
    return isinstance(token, str) and bool(re.fullmatch(r"[!-~]{1,2048}", token))


def own_error(data, status):
    """Whether Mattermost itself wrote this error. It gives each of them these three."""
    return (
        isinstance(data, dict)
        and isinstance(data.get("id"), str)
        and isinstance(data.get("message"), str)
        and data.get("status_code") == status
    )


def error_message(data, status, failure, credentials):
    """Keep useful server feedback without showing echoed secrets or Qt's full request URLs."""
    if not status:
        err = QNetworkReply.NetworkError
        return {
            err.SslHandshakeFailedError: "Could not establish a secure connection.",
            err.HostNotFoundError: "Server not found.",
            err.ConnectionRefusedError: "Connection refused.",
            err.TimeoutError: "Connection timed out.",
            err.OperationCanceledError: "Request cancelled.",
        }.get(failure, "Network request failed.")
    message = (data.get("message") or data.get("error")) if isinstance(data, dict) else None
    if not isinstance(message, str) or not message or len(message) > 4096:
        return f"HTTP {status}"
    decoded = unquote(message)
    if any(key and (key in message or key in decoded) for key in credentials):
        return f"HTTP {status}"
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]", message):
        return f"HTTP {status}"
    return " ".join(message[:500].split()) or f"HTTP {status}"


class ResponseHeaders(dict):
    """Keep local transport failures separate from untrusted server headers."""

    transient = False


class Transport(QObject):
    expired = Signal()
    rejected = Signal()
    appRefused = Signal(str)
    realtime = Signal(str, dict)
    connection = Signal(bool)

    def __init__(self, offline=False):
        super().__init__()
        self.http = direct(QNetworkAccessManager(self))
        # Pictures that this server fetches from other sites. A slow site holds
        # up only these: Qt makes at most six connections to one server here.
        self.fetched = direct(QNetworkAccessManager(self))
        self.offline = offline
        self.demo = False
        self.base = self.token = self.my_id = self.team_id = self.channel_id = ""
        self.allow_webrtc = False
        self.epoch = 0
        self.replies = set()
        self.socket = None
        self.retry = 1
        self.seq = 0
        self._authenticated = False
        self.retry_timer = QTimer(self, singleShot=True)
        self.retry_timer.timeout.connect(self.listen)
        # A proxy can accept TCP but never upgrade, or answer pings while
        # Mattermost never acknowledges the authentication challenge.
        self.handshake = QTimer(self, singleShot=True, interval=20000)
        self.handshake.timeout.connect(self._handshake_timeout)
        self.ping = QTimer(self, interval=30000)
        self.ping.timeout.connect(self._ping)
        self.probe = QTimer(self, singleShot=True, interval=5000)
        self.probe.timeout.connect(self._probe_timeout)
        self.waiting = False

    def _close_socket(self, *, abort):
        # Detach first. abort() may emit disconnected synchronously or,
        # during an incomplete upgrade, not emit it at all.
        ws, self.socket = self.socket, None
        self._authenticated = self.waiting = False
        self.handshake.stop()
        self.ping.stop()
        self.probe.stop()
        if ws is not None:
            if abort:
                ws.abort()
            ws.deleteLater()

    def reset(self):
        self.epoch += 1
        self.retry_timer.stop()
        self._close_socket(abort=True)
        for reply in list(self.replies):
            reply.abort()
        self.http.clearAccessCache()
        self.fetched.clearAccessCache()
        self.base = self.token = self.my_id = self.team_id = self.channel_id = ""
        self.demo, self.retry = False, 1

    def request(self, method, path, callback, body=None, *, headers=None, raw=False, media=False):
        epoch, base, token = self.epoch, self.base, self.token

        def current():
            return epoch == self.epoch and base == self.base and token == self.token

        def fail(reason):
            QTimer.singleShot(0, lambda: callback(None, reason, 0, {}) if current() else None)

        if self.offline or self.demo or not base:
            return fail("Offline mode. Connect to a server to use this feature.")
        if not valid_site(base) or (token and not valid_token(token)):
            return fail("Invalid server address or session.")
        if (
            method not in ("GET", "POST", "PUT", "DELETE")
            or not isinstance(path, str)
            or not path.startswith(("/api/v4/", "/plugins/"))
            or "\\" in path
            or "#" in path
            or re.search(r"[\x00-\x1f\x7f]", path)
        ):
            return fail("Invalid request path.")
        url = QUrl(base + path)
        if (
            not url.isValid()
            or re.search(r"[\x00-\x1f\x7f\\]", url.path())
            or any(segment in (".", "..") for segment in url.path().split("/"))
        ):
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
        fetched = path.startswith(FETCHED)
        if fetched and len(base + path) > FETCHED_ADDRESS:
            return fail("The picture's address is too long.")
        # Mattermost passes on what the other site answered, status and all.
        foreign = path.startswith(FETCHED[1])
        req.setTransferTimeout(160000 if (raw and not fetched) or method == "POST" else 30000)
        # Matty Plugin uses the Matty/ prefix for both version and session checks.
        plugin = path.startswith(_PLUGIN_API)
        agent = (
            f"Matty/{__version__} (Linux; KDE Plasma)"
            if plugin
            else f"MattyPlasma/{__version__} (Linux; KDE) {AGENT_MARK}"
        )
        req.setRawHeader(b"User-Agent", agent.encode("ascii"))
        if token:
            req.setRawHeader(b"Authorization", b"Bearer " + token.encode())
        if not media:
            req.setRawHeader(b"X-Requested-With", b"XMLHttpRequest")
        credentials = [token]
        # A clip URL may carry a short-lived download ticket or redirect grant.
        if url.hasQuery():
            for name, value in parse_qsl(url.query()):
                if name.lower() in ("t", "d", "token", "ticket", "access_token", "signature"):
                    credentials.append(value)
        if isinstance(body, dict):
            for name in (
                "password",
                "new_password",
                "current_password",
                "token",
                "mfa_code",
                "access_token",
                "secret",
            ):
                if isinstance(body.get(name), str):
                    credentials.append(body[name])
        multipart = isinstance(body, QHttpMultiPart)
        if multipart and (method != "POST" or path != "/api/v4/files"):
            return fail("Invalid multipart request.")
        if body is not None and not multipart and not isinstance(body, bytes):
            body = json.dumps(body).encode()
            req.setRawHeader(b"Content-Type", b"application/json")
        for key, val in (headers or {}).items():
            if (
                not isinstance(key, str)
                or key.lower() not in REQUEST_HEADERS
                or not isinstance(val, str)
                or not re.fullmatch(r"[ -~]{1,8192}", val)
            ):
                return fail("Invalid request header.")
            req.setRawHeader(key.encode(), val.encode())
        # Bound Qt's own receive buffer in addition to the size guard. Allow
        # one extra byte so a response right at the limit can still finish.
        http = self.fetched if fetched else self.http
        reply = http.sendCustomRequest(req, method.encode(), body or b"")
        if multipart:
            body.setParent(reply)
        self.replies.add(reply)
        limit = (128 if raw else 16) * 1024 * 1024
        reply.setReadBufferSize(limit + 1)

        def check():
            if reply.bytesAvailable() > limit:
                reply.setProperty("oversize", True)
                reply.abort()

        reply.readyRead.connect(check)

        def finish():
            self.replies.discard(reply)
            reply.deleteLater()
            if not current():
                return
            status = int(reply.attribute(attr.HttpStatusCodeAttribute) or 0)
            meta = ResponseHeaders()
            for key, value in reply.rawHeaderPairs():
                name = bytes(key).decode("latin1").lower()
                if name in ("set-cookie", "authorization", "proxy-authorization"):
                    continue
                if name == "token":
                    if token or method != "POST" or path != "/api/v4/users/login" or status != 200:
                        continue
                    if name in meta:
                        meta[name] = ""
                        continue
                meta[name] = bytes(value).decode("latin1")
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
            # A web server in front of Mattermost can answer with one of these for a while. That says
            # nothing about the session or the conversation, so it counts as a bad gateway.
            final = status in FINAL and path.startswith("/api/v4/") and not foreign
            if reply.property("oversize") or reply.bytesAvailable() > limit:
                return callback(
                    None, "Response exceeds the size limit.", BAD_GATEWAY if final else status, meta
                )
            buf = bytes(reply.readAll()) if reply.isOpen() else b""
            error = ""
            good = (
                200 <= status < 300 or status == 304
            ) and reply.error() == QNetworkReply.NetworkError.NoError
            silent = not good and (foreign or len(buf) > ERROR_LIMIT)
            try:
                data = buf if raw and good else loads(buf) if buf and not silent else {}
            except ValueError:
                data = None
                error = "Unexpected response. Check the server address and path."
            if not good:
                error = error_message(data, status, reply.error(), credentials)
                if plugin and status == 403 and isinstance(data, dict):
                    code = data.get("code")
                    # The panel handles its bootstrap failures directly. Sending
                    # them back through appRefused would schedule another check.
                    route = path[len(_PLUGIN_API) :].partition("?")[0]
                    if route not in BOOTSTRAP and code in ("app_unverified", "app_outdated"):
                        self.appRefused.emit(code)
            if final and not own_error(data, status):
                final, status = False, BAD_GATEWAY
            callback(data, error, status, meta)
            if current() and final and status == 401 and self.my_id and path != "/api/v4/users/logout":
                self.expired.emit()

        reply.finished.connect(finish)
        return reply

    def check_connection(self):
        """Check a live session after a route change without duplicating its socket."""
        if self.offline or self.demo or not self.my_id or not self.token:
            return
        if self.socket is None:
            self.retry_timer.stop()
            self.listen()
        elif self.ping.isActive() and not self.probe.isActive():
            self.ping.start()
            self.probe.start()
            self.socket.ping()

    def _lost(self, ws, *, abort=False):
        if ws is None or self.socket is not ws:
            return
        epoch = self.epoch
        self._close_socket(abort=abort)
        self.connection.emit(False)
        if epoch == self.epoch and self.socket is None:
            self.retry_timer.start(self.retry * 1000)
            self.retry = min(self.retry * 2, 60)

    def _handshake_timeout(self):
        if not self._authenticated:
            self._lost(self.socket, abort=True)

    def _probe_timeout(self):
        if self.socket and self.ping.isActive():
            self._lost(self.socket, abort=True)

    def _ping(self):
        if self.socket:
            if self.waiting:
                self._lost(self.socket, abort=True)
            else:
                self.waiting = True
                self.socket.ping()

    def send(self, action, data):
        if not self._authenticated and action != "authentication_challenge":
            return
        if self.socket and self.socket.isValid():
            self.seq += 1
            self.socket.sendTextMessage(json.dumps({"seq": self.seq, "action": action, "data": data}))

    def listen(self):
        if (
            not self.my_id
            or not valid_token(self.token)
            or not valid_site(self.base)
            or self.offline
            or self.demo
            or self.socket
        ):
            return
        self.retry_timer.stop()
        epoch, base, token = self.epoch, self.base, self.token
        target = QUrl(re.sub("^http", "ws", base) + "/api/v4/websocket")
        ws = self.socket = direct(QWebSocket(parent=self))
        ws.setMaxAllowedIncomingFrameSize(8 * 1024 * 1024)
        ws.setMaxAllowedIncomingMessageSize(8 * 1024 * 1024)
        self.seq = 0
        self._authenticated = False

        def current():
            return self.socket is ws and epoch == self.epoch and base == self.base and token == self.token

        def connected():
            if not current() or self.seq:
                return
            if ws.requestUrl() != target:
                self._lost(ws, abort=True)
                return
            self.waiting = False
            self.send("authentication_challenge", {"token": token})

        def pong(*_):
            if current():
                self.waiting = False
                self.probe.stop()

        def receive(msg):
            if not current():
                return
            try:
                obj = loads(msg)
            except ValueError:
                return
            if not isinstance(obj, dict):
                return
            if not self._authenticated:
                reply = obj.get("seq_reply")
                if self.seq != 1 or type(reply) is not int or reply != 1:
                    return
                if obj.get("status") == "OK":
                    self._authenticated = True
                    self.handshake.stop()
                    self.ping.start()
                    self.retry = 1
                    self.connection.emit(True)
                else:
                    self._lost(ws, abort=True)
                    if epoch == self.epoch:
                        self.rejected.emit()
            elif isinstance(obj.get("event"), str) and isinstance(obj.get("data"), dict):
                self.realtime.emit(obj["event"], obj["data"])

        def lost(*_):
            self._lost(ws)

        ws.connected.connect(connected)
        ws.pong.connect(pong)
        ws.textMessageReceived.connect(receive)
        ws.disconnected.connect(lost)
        ws.errorOccurred.connect(lost)
        self.handshake.start()
        ws.open(target)
