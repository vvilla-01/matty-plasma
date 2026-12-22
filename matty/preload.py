"""Foreground-only Mattermost page and image prefetch for an opted-in account."""

import time
import weakref
from collections import deque
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage, QDBusVariant
from PySide6.QtNetwork import QNetworkInformation

from .conversations import number, valid_id
from .storage import ahead_pictures

SINCE_LIMIT = 1000
MAX_CHANNELS = 12
MAX_IMAGES = 60
IMAGE_LIMIT = 2 * 1024 * 1024
ROUND_BYTES = 24 * 1024 * 1024


def watermark(records):
    """Only REST results can advance the sync cursor. A socket may have missed earlier posts."""
    return max(
        (number(row.get(k)) for row in records for k in ("update_at", "create_at", "delete_at")),
        default=0,
    )


def merge_changes(held, records, channel, collapsed):
    """Return None if the server may have truncated the interval. Reload a whole page then."""
    if not isinstance(records, dict) or len(records) >= SINCE_LIMIT:
        return None
    latest = {p["id"]: p for p in held}
    # A deletion can shorten a previously full page. Its lower boundary
    # must still exclude older edits to avoid skipping intervening messages.
    oldest = min((number(p.get("create_at")) for p in held), default=0)
    removed = set()
    for pid, row in records.items():
        if not isinstance(row, dict) or row.get("id") != pid or row.get("channel_id", channel) != channel:
            return None
        if row.get("delete_at"):
            removed.add(pid)
        elif not (collapsed and row.get("root_id")):
            # An edit of an older post cannot extend the contiguous window.
            if pid in latest or number(row.get("create_at")) >= oldest:
                latest[pid] = row
    return [p for pid, p in latest.items() if pid not in removed and p.get("root_id") not in removed]


def _power_property(bus, service, path, interface, name):
    """Read an existing service only. Never activate a daemon or change profiles."""
    if not bus.isConnected():
        return None
    request = QDBusMessage.createMethodCall(service, path, "org.freedesktop.DBus.Properties", "Get")
    request.setAutoStartService(False)
    request.setArguments([interface, name])
    reply = bus.call(request, QDBus.CallMode.Block, 80)
    if reply.type() == QDBusMessage.MessageType.ReplyMessage and reply.arguments():
        value = reply.arguments()[0]
        return value.variant() if isinstance(value, QDBusVariant) else value


def power_saver():
    """Fedora's tuned-ppd is a separate SELinux domain. Confined apps ask the desktop portal."""
    try:
        unconfined = ":unconfined_t:" in Path("/proc/self/attr/current").read_text()
    except OSError:
        unconfined = False
    if unconfined:
        ppd = "org.freedesktop.UPower.PowerProfiles"
        profile = _power_property(
            QDBusConnection.systemBus(), ppd, "/org/freedesktop/UPower/PowerProfiles", ppd, "ActiveProfile"
        )
        if isinstance(profile, str):
            return profile == "power-saver"
    return (
        _power_property(
            QDBusConnection.sessionBus(),
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.PowerProfileMonitor",
            "power-saver-enabled",
        )
        is True
    )


def network_ready():
    """Ask the local Qt backend only. An unknown or metered route is never a preload route."""
    info = QNetworkInformation.instance()
    features = QNetworkInformation.Feature.Metered | QNetworkInformation.Feature.Reachability
    if not info and QNetworkInformation.loadBackendByFeatures(features):
        info = QNetworkInformation.instance()
    return bool(
        info
        and info.supports(features)
        and info.reachability()
        in (
            QNetworkInformation.Reachability.Site,
            QNetworkInformation.Reachability.Online,
        )
        and not info.isMetered()
        and not info.isBehindCaptivePortal()
    )


def ahead_channels(channels, seen, current):
    eligible = (
        row
        for row in channels
        if valid_id(row.get("id"))
        and row["id"] != current
        and not row.get("delete_at")
        and number(row.get("last_post_at", 1))
    )
    return sorted(eligible, key=lambda row: (not row.get("unread"), -number(seen.get(row["id"]))))[
        :MAX_CHANNELS
    ]


class LoadAhead(QObject):
    """One bounded round per active workspace. No navigation or read acknowledgments."""

    def __init__(self, client):
        super().__init__(client)
        self.client = weakref.proxy(client)
        self.writer = None
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.step)
        self.channels = deque()
        self.images = {}
        self.generation = 0
        self.reply = self.scope = self.last = None
        self.connected = False
        self.monitoring = False
        self.power_checked = 0
        self.saving = False
        client.sessionEnded.connect(self.reset)
        client.prefs.connect(self.preferences)

    def reset(self):
        self.stop()
        self.last = None

    def stop(self):
        self.generation += 1
        self.scope = None
        self.timer.stop()
        self.channels.clear()
        self.images.clear()
        reply, self.reply = self.reply, None
        if reply is not None and reply.isRunning():
            reply.abort()

    def preferred(self):
        c = self.client
        return (
            c.history
            and c._signedIn
            and not c._template
            and not c._demo
            and not c.api.offline
            and c.api.token
            and (c.api.base, c.api.my_id) == (c.history.base, c.history.user)
            and all(c._settings.get(key) for key in ("preload", "remember", "cache"))
        )

    def allowed(self):
        window = self.client.window
        if not (
            self.preferred() and window and window.isActive() and window.isVisible() and network_ready()
        ):
            return False
        # A burst of thumbnails should make at most one local profile query per second.
        now = time.monotonic()
        if now - self.power_checked >= 1:
            self.saving = power_saver()
            self.power_checked = now
        return not self.saving

    def preferences(self):
        if not self.preferred():
            self.reset()
        elif self.client._channels:
            self.start()

    def context(self):
        c = self.client
        return c.history, c._teamId, c._collapsed_threads, c._settings["disposableLinks"]

    def start(self):
        c = self.client
        if not self.connected and c.window:
            c.window.activeChanged.connect(self.start)
            c.window.visibleChanged.connect(self.start)
            self.connected = True
        if not self.allowed():
            self.stop()
            return
        info = QNetworkInformation.instance()
        if info and not self.monitoring:
            info.isMeteredChanged.connect(self.start)
            info.reachabilityChanged.connect(self.start)
            info.isBehindCaptivePortalChanged.connect(self.start)
            self.monitoring = True
        scope, now = self.context(), time.monotonic()
        if self.scope == scope or (self.last and self.last[0] == scope and now - self.last[1] < 300):
            return
        self.stop()
        self.channels.extend(ahead_channels(c._channels, c._last_seen, c._channelId))
        if not self.channels:
            return
        self.last = scope, now
        self.scope = scope
        self.budget = ROUND_BYTES
        self.remaining = MAX_IMAGES
        self.step()

    def current(self):
        return self.scope == self.context() and self.allowed()

    def eligible(self, cid):
        c = self.client
        return cid != c._channelId and any(row["id"] == cid for row in c._channels)

    def collect(self, cid, snapshot, current):
        if not snapshot or len(self.images) >= MAX_IMAGES:
            return
        c = self.client
        for key in ahead_pictures(snapshot, avatars=not c._settings["compactMessages"]):
            if c._settings["disposableLinks"] and key.startswith("files/"):
                continue
            if key not in self.images and c.history.needs_media(cid, key):
                self.images[key] = cid, current
                if len(self.images) == MAX_IMAGES:
                    break

    def step(self):
        if not self.current():
            self.stop()
            return
        c = self.client
        while self.channels:
            row = self.channels.popleft()
            cid = row["id"]
            if not self.eligible(cid):
                continue
            held = c.history.get(cid, collapsed=c._collapsed_threads)
            if held and number(row.get("last_post_at")) and held["watermark"] >= row["last_post_at"]:
                self.collect(cid, held, c.history.watch(cid))
                if self.channels:
                    # Return control to Qt between large encrypted snapshots.
                    self.timer.start(0)
                    return
                continue
            self.page(cid, held)
            return
        while self.images and self.remaining and self.budget > 0:
            key = next(iter(self.images))
            cid, current = self.images.pop(key)
            if current() and self.eligible(cid) and c.history.needs_media(cid, key):
                self.picture(cid, key, current)
                return
        self.stop()

    def page(self, cid, held):
        c = self.client
        current = c.history.watch(cid)
        generation = self.generation
        since = held.get("watermark", 0)

        def got(data, error, status=0, headers=None):
            if generation != self.generation:
                return
            self.reply = None
            if self.current() and current() and self.eligible(cid):
                if status in (403, 404, 410):
                    c._drop_history(cid)
                elif not error and isinstance(data, dict) and isinstance(data.get("posts"), dict):
                    records = data["posts"]
                    if since:
                        rows = merge_changes(held["posts"], records, cid, c._collapsed_threads)
                    else:
                        rows = [
                            records[k]
                            for k in data.get("order") or records
                            if isinstance(k, str)
                            and isinstance(records.get(k), dict)
                            and records[k].get("id") == k
                            and records[k].get("channel_id", cid) == cid
                            and number(records[k].get("create_at"))
                            and records[k].get("user_id")
                        ]
                    if rows is not None:
                        mark = max(since, watermark(records.values() if since else rows))
                        snap = c._cache(cid, rows, mark)
                        self.collect(cid, snap, current)
                    else:
                        # The next open will request a full page.
                        c._drop_history(cid)
            self.timer.start(250)

        self.reply = c.req("GET", c._postpath(cid, since), got)

    def picture(self, cid, key, current):
        from .media import bound_reply, image_source

        generation = self.generation
        limit = min(IMAGE_LIMIT, self.budget)
        self.remaining -= 1

        def got(data, error, status=0, headers=None):
            if generation != self.generation:
                return
            self.reply = None
            self.budget -= min(limit, len(data)) if isinstance(data, bytes) and not error else limit
            if (
                self.current()
                and current()
                and self.eligible(cid)
                and not error
                and status == 200
                and isinstance(data, bytes)
                and len(data) <= limit
                and "no-store" not in (headers or {}).get("cache-control", "").lower()
                and image_source(data)
            ):
                writer = self.writer() if self.writer else None
                self.client.history.put_media(cid, key, data, writer)
            self.timer.start(40)

        self.reply = self.client.req("GET", "/" + key, got, raw=True, media=True)
        bound_reply(self.reply, limit)
