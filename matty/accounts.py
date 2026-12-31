"""One authenticated live connection per signed-in server.

The window owns its short-lived REST requests. Each account owns its WebSocket
and notification actions, which must survive a change of workspace. Background
accounts keep channel routing and mute information, not a second chat UI.
"""

import secrets
import weakref
from time import monotonic
from typing import NamedTuple
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QTimer

from . import conversations as conv
from .network import Transport
from .outbox import Outbox
from .server_json import loads
from .system_wide import SystemWide


def decoded(value):
    if isinstance(value, str):
        try:
            value = loads(value)
        except ValueError:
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
    passing: bool  # For nobody in particular. Not counted, and the next one takes its place.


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
        # The last bar this server had above its pages, for a return to it without a jump.
        self.system_wide = SystemWide()
        self.unreads, self.team_names = {}, {}
        self.read_revision = {}
        self._mutes = {}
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
            alerts=self.alert_count(),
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

    def read_system_wide(self):
        """Ask again for the bar while another server is on screen. A return then shows the right one."""
        request = self.system_wide.ask()

        def ready(data, error, *_):
            if not error and self.system_wide.hear(data, request):
                self.client.system_wide_heard(self)

        self.request("GET", "/config/client?format=old", ready)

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
            if recovering and self.panel_running:
                # An event sent in the gap never comes, such as for a new emblem.
                self.plugin.refreshAccess()
        elif recovering:
            if self.panel_running:
                self.plugin.refresh()
            # Recover membership changes missed while disconnected.
            self.refresh.start()
            self.read_system_wide()
        if online:
            self.client._drain(self)
        self.client.accountChanged.emit()

    def remember_channels(self, rows):
        self.team_names.update((team["id"], team.get("display_name", "")) for team in self.client.teams)
        for row in rows:
            self.channels[row["id"]] = {
                k: row[k]
                for k in (
                    "type",
                    "team_id",
                    "muted",
                    "display_name",
                    "last_post_at",
                    "unread",
                    "mentions",
                    "unreadCount",
                )
                if k in row
            }
            if not conv.is_direct(row):
                self.channels[row["id"]]["team_id"] = row.get("team_id") or self.client.teamId

    def hear(self, cid, important, muted, unmuted):
        """Let a new message be heard and call unmuted(), unless its conversation is muted."""

        def tell(muted, unmuted):
            if not muted:
                self.client.incoming.emit(important)
                unmuted()

        if muted is not None:
            self._mutes.pop(cid, None)
            tell(muted, unmuted)
            return
        # A team that was not opened yet says nothing about its channels.
        asked = self._mutes.get(cid)
        if asked and monotonic() - asked[0] < 300:
            if asked[1] is None:
                # They are heard together, once the server answers. The newest one counts.
                self._mutes[cid] = (asked[0], None, unmuted)
            else:
                tell(asked[1], unmuted)
            return
        self._mutes[cid] = (monotonic(), None, unmuted)

        def answered(data, error, *_):
            asked = self._mutes.pop(cid, None)
            if not asked or asked[1] is not None or self.closed or error or not isinstance(data, dict):
                return
            self._mutes[cid] = (monotonic(), conv.muted(data), None)
            tell(conv.muted(data), asked[2])

        self.request("GET", f"/channels/{cid}/members/me", answered)

    def note_unread(self, pid, event):
        # This small index survives native notification expiry and server switches.
        self.unreads[pid] = event
        if len(self.unreads) > 2048:
            del self.unreads[next(iter(self.unreads))]
        self.client._unread_timer.start()

    def forget_unreads(self, cid):
        self.channels.pop(cid, None)
        self.read_revision.pop(cid, None)
        self.unreads = {k: v for k, v in self.unreads.items() if v.channel != cid}
        self.client._unread_timer.start()

    def reconcile_reads(self, members, pending):
        """Apply read receipts missed during a socket outage, up to the snapshot only."""
        for pid in pending & self.unreads.keys():
            event = self.unreads[pid]
            if event.root and self.client._collapsed_threads:
                continue
            member = members.get(event.channel, {})
            if event.stamp and event.stamp <= conv.number(member.get("last_viewed_at")):
                del self.unreads[pid]
                self.dismiss(pid)
                self.client._unread_timer.start()

    def prune_unreads(self, teams, pending, present=None):
        """Drop stale team/channel metadata only after a complete membership list."""

        def lost(cid, team):
            if present is None:
                return team and team not in teams
            return team in teams and cid not in present

        missing = {
            cid for cid, c in self.channels.items() if not conv.is_direct(c) and lost(cid, c.get("team_id"))
        }
        for pid, event in self.unreads.items():
            if pid in pending and not event.direct and lost(event.channel, event.team):
                missing.add(event.channel)
        # A newer event can belong to a channel joined during the request.
        missing.difference_update(e.channel for pid, e in self.unreads.items() if pid not in pending)
        if not missing:
            return
        for cid in missing:
            self.channels.pop(cid, None)
            self.read_revision.pop(cid, None)
        self.unreads = {k: e for k, e in self.unreads.items() if e.channel not in missing}
        for pid, alert in list(self.alerts.items()):
            if alert.channel in missing:
                self.dismiss(pid)
        self.client._unread_timer.start()

    def _remove_unread(self, pid):
        event = self.unreads.pop(pid, None)
        if not event:
            return
        if not event.root or not self.client._collapsed_threads:
            cid = event.channel
            for channel in self._channel_rows(cid):
                count = max(0, conv.number(channel.get("unreadCount")) - 1)
                channel.update(
                    unreadCount=count,
                    unread=bool(count),
                    mentions=max(0, conv.number(channel.get("mentions")) - int(event.mention)),
                )
            if self.active:
                self.client.navigation.emit()
        self.client._unread_timer.start()

    def _channel_rows(self, cid):
        if cid in self.channels:
            yield self.channels[cid]
        if self.active:
            active = next((row for row in self.client.channels if row["id"] == cid), None)
            if active is not None:
                yield active
            if self.client.channelId == cid and self.client.channel is not active:
                yield self.client.channel

    def prepare_panel(self):
        if not self.plugin:
            from .plugin import Plugin
            from .voice import Voice

            self.voice = Voice(self.api)
            self.plugin = Plugin(self.api, account=self)
            self.voice.setParent(self)
            self.plugin.setParent(self)
            self.plugin.voice = self.voice
            if self.client.pictures:
                self.plugin.show_pictures(self.client.pictures)
            self.plugin.player.changed.connect(self.client._player_changed)
            self.plugin.player.opening.connect(self.client.pluginVideoRequested)
            self.plugin.notice.connect(self._notice)
            self.voice.changed.connect(self.client._schedule_trim)
            self.plugin.linkedAccounts.said.connect(self.client.feedback)
            self.plugin.linkedAccounts.rested.connect(self.client._schedule_trim)
            board = self.plugin.soundboard
            board.told.connect(self.client.feedback)
            board.changed.connect(self.client._schedule_trim)
            board.changed.connect(self.client.boardChanged)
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
        read_revision = self.read_revision.copy()
        pending = set(self.unreads)
        rooms, counts = {}, {}

        def current():
            return not self.closed and not self.active and self.revision == revision

        def teams(data, error, *_):
            if not current() or error or not isinstance(data, list):
                return
            ids = [t["id"] for t in data if isinstance(t, dict) and conv.valid_id(t.get("id"))]
            self.team_names = {
                t["id"]: t.get("display_name", "")
                for t in data
                if isinstance(t, dict) and conv.valid_id(t.get("id"))
            }
            if len(ids) == len(data):
                self.prune_unreads(set(ids), pending)
            if ids and self.team not in ids:
                self.team = ids[0]
            for tid in ids:
                path = f"/users/me/teams/{tid}/channels"
                self.request(
                    "GET",
                    path + "?include_deleted=false",
                    lambda data, error, *_, team=tid: channels(team, data, error),
                )
                self.request("GET", path + "/members", members)

        def update(cid):
            # The two existing membership requests may finish in either order.
            if cid not in rooms and cid not in self.channels:
                return
            snapshot = self.channels.setdefault(cid, {})
            if cid in rooms:
                room = rooms[cid]
                snapshot.update(
                    type=room.get("type"),
                    team_id=room.get("team_id") or snapshot.get("team_id", ""),
                    last_post_at=conv.number(room.get("last_post_at")),
                )
                if room.get("display_name"):
                    snapshot["display_name"] = room["display_name"]
            if cid in counts:
                state = conv.unread(rooms.get(cid, {}), counts[cid], self.client._collapsed_threads)
                snapshot["muted"] = state["muted"]
                if cid in rooms and read_revision.get(cid) == self.read_revision.get(cid):
                    snapshot.update(state)
            self.client._unread_timer.start()

        def channels(team, data, error):
            if current() and not error and isinstance(data, list):
                present = set()
                for row in data:
                    if isinstance(row, dict) and conv.valid_id(row.get("id")) and not row.get("delete_at"):
                        if not conv.is_direct(row) and not row.get("team_id"):
                            row = dict(row, team_id=team)
                        present.add(row["id"])
                        rooms[row["id"]] = row
                        update(row["id"])
                if len(present) == len(data):
                    self.prune_unreads({team}, pending, present)

        def members(data, error, *_):
            if current() and not error and isinstance(data, list):
                for row in data:
                    if isinstance(row, dict) and conv.valid_id(row.get("channel_id")):
                        counts[row["channel_id"]] = row
                        update(row["channel_id"])
                self.reconcile_reads(counts, pending)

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
        if event == "multiple_channels_viewed":
            self._seen_elsewhere(decoded(data.get("channel_times")))
        if event == "post_deleted":
            removed = decoded(data.get("post"))
            self.dismiss(removed.get("id"))
            if conv.valid_id(removed.get("id")):
                self._remove_unread(removed["id"])
            if conv.valid_id(removed.get("id")) and conv.valid_id(removed.get("channel_id")):
                self.client.mediaRemoved.emit(self.serial, removed["channel_id"], removed["id"])
        if conv.valid_id(cid) and (
            event == "channel_deleted"
            or (event == "user_removed" and data.get("user_id") == self.api.my_id)
        ):
            self.client.channelLost.emit(self.serial, cid)
        if event == "channel_member_updated":
            # A message that still waits for its answer is not forgotten.
            self._mutes = {cid: asked for cid, asked in self._mutes.items() if asked[1] is None}
        if event == "config_changed" and self.system_wide.hear(decoded(data.get("config"))):
            self.client.system_wide_heard(self)
        if (
            event == "plugin_enabled"
            and self.panel_running
            and decoded(data.get("manifest")).get("id") == "ceo.villa.matty"
        ):
            # Started again, and maybe another version: what it does is asked anew.
            self.plugin.refreshAccess()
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
            if event != "posted":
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
                self.forget_unreads(cid)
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
        elif event == "license_changed":
            self.read_system_wide()

    def invalidate(self, cid, deleted=None):
        if self.history:
            try:
                self.history.remove(cid, deleted)
            except OSError:
                self.history = None
                self.client.feedback.emit("Could not clear the encrypted history.")

    def alert_count(self):
        return sum(not alert.passing for alert in self.alerts.values())

    def record(self, cid, root, pid, stamp, passing=False):
        if passing:
            for old, alert in list(self.alerts.items()):
                if alert.passing and alert.channel == cid:
                    self.dismiss(old)
        # A quick reply always belongs to its real thread. Only the scope
        # of a read action depends on how this notification was presented.
        inline = not self.client._collapsed_threads
        if not root or inline:
            # A push can arrive while the socket is down. Keep the same
            # newer-message guard as live alerts without regressing it.
            previous = self.alerts.get(self.latest.get(cid))
            if cid not in self.latest or (previous and previous.stamp <= stamp):
                self.latest[cid] = pid
        self.alerts[pid] = _Alert(cid, root, stamp, inline, passing)
        if len(self.alerts) > 512:
            self.dismiss(next(iter(self.alerts)))
        self.client.accountChanged.emit()

    def dismiss(self, pid):
        if isinstance(pid, str) and self.alerts.pop(pid, None) is not None:
            self.client.dismissAlert.emit(self.serial, pid)
            self.client.accountChanged.emit()

    def seen(self, cid, root, shown=0, through=None, *, inline=None, delivered=False):
        if inline is None:
            inline = not self.client._collapsed_threads
        self.read_revision[cid] = object()
        through_known = through in self.unreads
        for pid, event in list(self.unreads.items()):
            if (
                event.channel == cid
                and (event.root == root or (not root and inline))
                and (not shown or event.stamp <= shown)
            ):
                del self.unreads[pid]
            if pid == through:
                break
        if not root and (not through or through_known or self.latest.get(cid) == through):
            # A notification action can be older than a second post with
            # the same timestamp. Preserve that post in the sidebar as well.
            remaining = [e for e in self.unreads.values() if e.channel == cid and (inline or not e.root)]
            for channel in self._channel_rows(cid):
                # A grouped channel's last_post_at may be a hidden reply.
                # A successful view of the exact latest root is authoritative.
                if delivered or remaining or not shown or conv.number(channel.get("last_post_at")) <= shown:
                    channel.update(
                        unread=bool(remaining),
                        mentions=sum(e.mention for e in remaining),
                        unreadCount=len(remaining),
                    )
            if self.active:
                self.client._count_revision[cid] = object()
                self.client._counts.pop(cid, None)
                self.client.navigation.emit()
        self.client._unread_timer.start()
        for pid, alert in list(self.alerts.items()):
            in_scope = alert.channel == cid and (alert.root == root or (not root and inline))
            if in_scope and (not shown or alert.stamp <= shown):
                self.dismiss(pid)
            if pid == through:
                break

    def _seen_elsewhere(self, times):
        """Take in when the reader viewed channels, also on another device.

        The list can name all channels of a team. One without a mark has nothing to change here, but
        an answer with its counters that is still on its way is older than this.
        """
        rows = list(self.channels.items())
        if self.active:
            rows.extend((row.get("id"), row) for row in (*self.client.channels, self.client.channel))
        marked = {cid for cid, row in rows if row.get("unread") or row.get("mentions")}
        marked.update(note.channel for note in (*self.unreads.values(), *self.alerts.values()))
        known = {cid for cid, _ in rows}
        for cid, stamp in times.items():
            if not conv.number(stamp):
                continue
            if cid in marked:
                self.seen(cid, "", stamp)
            elif cid in known:
                self.read_revision[cid] = object()
                if self.active:
                    self.client._count_revision[cid] = object()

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
