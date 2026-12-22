"""One authenticated live connection per signed-in server.

The window owns its short-lived REST requests. Each account owns its WebSocket
and notification actions, which must survive a change of workspace. Background
accounts keep channel routing and mute information, not a second chat UI.
"""

import json
import secrets
import weakref
from typing import NamedTuple
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QTimer

from . import conversations as conv
from .network import Transport
from .outbox import Outbox


def decoded(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return {}
    return value if isinstance(value, dict) else {}


def duplicate(recent, pid):
    if pid in recent:
        return True
    recent[pid] = None
    if len(recent) > 512:
        recent.pop(next(iter(recent)))
    return False


class _Alert(NamedTuple):
    channel: str
    root: str
    stamp: int
    inline: bool


class Account(QObject):
    def __init__(self, client, site, token, personal):
        super().__init__(client)
        self.client = weakref.proxy(client)
        self.site = site
        # A fresh identifier for every sign-in, even on the same origin.
        self.serial = secrets.token_hex(16)
        self.api = Transport(client.api.offline or client.template)
        self.api.setParent(self)
        self.api.base, self.api.token = site, token
        self.personal = personal
        self.api.expired.connect(self._expired)
        self.api.rejected.connect(self._validate)
        self.api.connection.connect(self._connection)
        self.api.realtime.connect(self._event)
        self.retry = QTimer(self, singleShot=True)
        self.retry.timeout.connect(self.authenticate)
        self.delay = 2
        self.rate_limited = False
        self.refresh = QTimer(self, singleShot=True, interval=500)
        self.refresh.timeout.connect(self.memberships)
        self.revision = 0
        self.closed = self.online = self.cached = self.checking = False
        self._connection_gap = False
        self.user = {}
        self.key = None
        self.history = None
        self.team = self.channel = self.thread = ""
        self.last_channel, self.folds = {}, {}
        self.drafts, self.uploads = {}, {}
        self.outbox = Outbox()
        self.recent_emoji = []
        self.channels, self.latest, self.recent = {}, {}, {}
        self.alerts = {}
        # A panel is created only after this account has been opened. Its
        # transport is never rebound to a different Mattermost login.
        self.plugin = self.voice = None
        self.panel_running = False

    @property
    def active(self):
        return self.client._active is self

    @property
    def name(self):
        return next(
            (s["name"] for s in self.client.servers if s["url"] == self.site), urlsplit(self.site).netloc
        )

    def summary(self):
        return dict(
            url=self.site,
            name=self.name,
            username=self.user.get("username", ""),
            online=self.online,
            alerts=len(self.alerts),
            active=self.active,
            retrying=not bool(self.user),
        )

    def request(self, method, path, done, body=None):
        if not self.closed:
            return self.api.request(method, "/api/v4" + path, done, body)

    def authenticate(self):
        """Validate a saved login without opening its workspace or fetching its timeline."""
        if self.closed or self.checking or self.user:
            return
        self.retry.stop()
        self.checking = True

        def ready(data, error, status, headers):
            self.checking = False
            self.rate_limited = status == 429
            if error and (getattr(headers, "transient", False) or status in (408, 429, 502, 503, 504)):
                self.retry.start(1000 * self.delay)
                self.delay = min(60, self.delay * 2)
                self.client._startup_ready()
                return
            if (
                error
                or not isinstance(data, dict)
                or not conv.valid_id(data.get("id"))
                or (self.api.my_id and self.api.my_id != data["id"])
            ):
                self.client._restore_failed(self, status in (401, 403) or not error)
                return
            self.start(data)
            self.client._startup_ready()
            if not self.active:
                self.memberships()

        self.request("GET", "/users/me", ready)

    def start(self, user):
        self.user = user
        self.api.my_id = user["id"]
        self.api.listen()
        self.client.accountChanged.emit()

    def _validate(self):
        # A proxy can interrupt a socket handshake without invalidating the
        # token. Only an authenticated HTTP check can expire this login.
        if self.closed or self.checking:
            return
        self.checking = True

        def checked(data, error, status, *_):
            self.checking = False
            if status == 403 or (not error and isinstance(data, dict) and data.get("id") != self.api.my_id):
                self._expired()

        self.request("GET", "/users/me", checked)

    def _expired(self):
        if not self.closed:
            self.client._session_expired(self)

    def _connection(self, online):
        if self.closed:
            return
        # REST can finish loading a workspace before the first WebSocket
        # handshake succeeds. Carry that gap across workspace switches.
        recovering = online and self._connection_gap
        self._connection_gap = not online
        self.online = online
        if self.active:
            self.client._connection(online, recovering=recovering)
        elif recovering:
            if self.panel_running:
                self.plugin.refresh()
            # Recover membership changes missed while disconnected.
            self.refresh.start()
        if online:
            self.client._drain(self)
        self.client.accountChanged.emit()

    def remember_channels(self, rows):
        for row in rows:
            self.channels[row["id"]] = {k: row[k] for k in ("type", "team_id", "muted") if k in row}

    def prepare_panel(self):
        if not self.plugin:
            from .plugin import Plugin
            from .voice import Voice

            self.voice = Voice(self.api)
            self.plugin = Plugin(self.api, account=self)
            self.voice.setParent(self)
            self.plugin.setParent(self)
            self.plugin.voice = self.voice
            self.plugin.player.changed.connect(self.client._player_changed)
            self.plugin.player.opening.connect(self.client.pluginVideoRequested)
            self.plugin.notice.connect(self._notice)
            self.voice.changed.connect(self.client._schedule_trim)
        self.api.allow_webrtc = self.client.settings["allowWebRTC"]
        self.voice.sounds = self.client.settings["voiceSounds"]
        self.plugin.player.set_normalization(self.client.settings["normalizeMedia"])

    def _notice(self, text):
        if self.active:
            self.client.feedback.emit(text)

    def start_panel(self):
        if self.panel_running:
            # Keep in-flight WHEP negotiation, the clip buffer and the voice peer.
            self.plugin.refreshAccess()
        else:
            self.panel_running = True
            self.plugin.start()

    def stop_panel(self):
        if self.panel_running:
            self.panel_running = False
            self.voice.reset()
            self.plugin.reset()

    def park(self):
        c = self.client
        self.user, self.team = c.me, c.teamId
        self.channel, self.thread = c.channelId, c.rootId
        self.last_channel, self.folds = c._last_channel, c._folds
        self.history = c.history
        self.drafts, self.uploads = c.drafts, c._uploads
        self.remember_channels(c.channels)
        self.api.team_id = self.api.channel_id = ""
        if self.panel_running:
            self.plugin.park()

    def memberships(self):
        """Fetch compact per-team notification metadata only for a background login."""
        if self.active or self.closed or not self.user:
            return
        self.refresh.stop()
        self.revision += 1
        revision = self.revision

        def current():
            return not self.closed and not self.active and self.revision == revision

        def teams(data, error, *_):
            if not current() or error or not isinstance(data, list):
                return
            ids = [t["id"] for t in data if isinstance(t, dict) and conv.valid_id(t.get("id"))]
            if ids and self.team not in ids:
                self.team = ids[0]
            for tid in ids:
                path = f"/users/me/teams/{tid}/channels"
                self.request("GET", path + "?include_deleted=false", channels)
                self.request("GET", path + "/members", members)

        def channels(data, error, *_):
            if current() and not error and isinstance(data, list):
                for row in data:
                    if isinstance(row, dict) and conv.valid_id(row.get("id")):
                        self.channels.setdefault(row["id"], {}).update(
                            type=row.get("type"), team_id=row.get("team_id") or ""
                        )

        def members(data, error, *_):
            if current() and not error and isinstance(data, list):
                for row in data:
                    if isinstance(row, dict) and conv.valid_id(row.get("channel_id")):
                        self.channels.setdefault(row["channel_id"], {})["muted"] = conv.unread(
                            {}, row, False
                        )["muted"]

        self.request("GET", "/users/me/teams", teams)

    def _event(self, event, data):
        if self.closed:
            return
        cid = data.get("channel_id")
        if (
            event == "channel_viewed"
            and conv.valid_id(cid)
            and data.get("user_id", self.api.my_id) == self.api.my_id
        ):
            self.seen(cid, "")
        if event == "post_deleted":
            removed = decoded(data.get("post"))
            self.dismiss(removed.get("id"))
            if conv.valid_id(removed.get("id")) and conv.valid_id(removed.get("channel_id")):
                self.client.mediaRemoved.emit(self.serial, removed["channel_id"], removed["id"])
        if conv.valid_id(cid) and (
            event == "channel_deleted"
            or (event == "user_removed" and data.get("user_id") == self.api.my_id)
        ):
            self.client.channelLost.emit(self.serial, cid)
        if not self.active and self.panel_running and event.startswith("custom_ceo.villa.matty_"):
            self.plugin.event(event, data)
        if self.active:
            self.client.receive(event, data)
            return
        if event in ("posted", "post_edited", "post_deleted"):
            post = decoded(data.get("post"))
            cid, pid = post.get("channel_id"), post.get("id")
            if not conv.valid_id(cid) or not conv.valid_id(pid):
                return
            if event == "posted" and duplicate(self.recent, pid):
                return
            if event == "posted":
                self.outbox.acknowledge(post)
            elif event == "post_deleted":
                self.outbox.forget(cid, pid)
            self.invalidate(cid, pid if event == "post_deleted" else None)
            if event == "posted" and post.get("user_id") != self.api.my_id:
                self.client._alert(post, data, self)
        elif event in (
            "channel_member_updated",
            "channel_updated",
            "user_added",
            "direct_added",
            "group_added",
            "user_removed",
            "channel_deleted",
        ):
            if conv.valid_id(cid) and (
                event == "channel_deleted"
                or (event == "user_removed" and data.get("user_id") == self.api.my_id)
            ):
                self.invalidate(cid)
                self.channels.pop(cid, None)
                self.outbox.forget(cid)
                if self.channel == cid:
                    self.channel = self.thread = ""
                for mapping in (self.drafts, self.uploads):
                    for key in list(mapping):
                        if key[0] == cid:
                            mapping.pop(key)
                for pid, row in list(self.alerts.items()):
                    if row[0] == cid:
                        self.dismiss(pid)
            self.refresh.start()

    def invalidate(self, cid, deleted=None):
        if self.history:
            try:
                self.history.remove(cid, deleted)
            except OSError:
                self.history = None
                self.client.feedback.emit("Could not clear the encrypted history.")

    def record(self, cid, root, pid, stamp):
        # A quick reply always belongs to its real thread. Only the scope
        # of a read action depends on how this notification was presented.
        inline = not self.client._collapsed_threads
        if not root or inline:
            # A push can arrive while the socket is down. Keep the same
            # newer-message guard as live alerts without regressing it.
            previous = self.alerts.get(self.latest.get(cid))
            if cid not in self.latest or (previous and previous.stamp <= stamp):
                self.latest[cid] = pid
        self.alerts[pid] = _Alert(cid, root, stamp, inline)
        if len(self.alerts) > 512:
            self.dismiss(next(iter(self.alerts)))
        self.client.accountChanged.emit()

    def dismiss(self, pid):
        if isinstance(pid, str) and self.alerts.pop(pid, None) is not None:
            self.client.dismissAlert.emit(self.serial, pid)
            self.client.accountChanged.emit()

    def seen(self, cid, root, shown=0, through=None, *, inline=None):
        if inline is None:
            inline = not self.client._collapsed_threads
        for pid, alert in list(self.alerts.items()):
            in_scope = alert.channel == cid and (alert.root == root or (not root and inline))
            if in_scope and (not shown or alert.stamp <= shown):
                self.dismiss(pid)
            if pid == through:
                break

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.outbox.attach(None, None)
        self.outbox.items.clear()
        self.recent_emoji.clear()
        self.retry.stop()
        self.refresh.stop()
        self.client.accountEnded.emit(self.serial)
        self.stop_panel()
        self.api.reset()
        self.key = self.history = None
        self.deleteLater()
