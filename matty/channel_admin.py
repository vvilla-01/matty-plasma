"""User-initiated channel management. No permissions or member lists persist on disk."""

import re
from typing import NamedTuple

from PySide6.QtCore import Property, QObject, Signal, Slot

from .conversations import valid_id

LIMITS = {"display_name": 64, "purpose": 250, "header": 1024, "name": 64}
PAGE_SIZE = 50
INVALID = "The server returned an unexpected response. Reopen Manage to refresh."


class Scope(NamedTuple):
    account: object
    generation: int
    site: str
    user: str
    team: str
    channel: str
    kind: str
    demo: bool


def allowed(channel, permissions, *, demo=False):
    """Offer the actions granted by the server's roles, including custom schemes.

    The server enforces permissions again on every write. Membership constraints
    and changes since opening this dialog can still cause it to reject a change.
    """
    prefix = "public" if channel["type"] == "O" else "private"
    destination = "private" if prefix == "public" else "public"
    actions = {
        "edit": f"manage_{prefix}_channel_properties",
        "members": f"manage_{prefix}_channel_members",
        "roles": "manage_channel_roles",
        "archive": f"delete_{prefix}_channel",
        "convert": f"convert_{prefix}_channel_to_{destination}",
    }
    rights = {key: demo or perm in permissions for key, perm in actions.items()}
    rights["url"] = rights["edit"]
    if channel.get("name") == "town-square":
        rights["url"] = rights["archive"] = rights["convert"] = False
    return rights


def candidate(user, me):
    if not isinstance(user, dict) or user.get("delete_at"):
        return
    uid, username = user.get("id"), user.get("username")
    if uid == me or not valid_id(uid) or not isinstance(username, str) or not username:
        return
    # Always show the unique handle in confirmation dialogs, never a nickname alone.
    return {"id": uid, "handle": "@" + username[:128]}


class ChannelAdmin(QObject):
    changed = Signal()
    rowsChanged = Signal()
    ready = Signal()
    selected = Signal()
    completed = Signal(str)
    invalidated = Signal()
    rights = Property("QVariantMap", lambda s: s._rights, notify=changed)
    rows = Property("QVariantList", lambda s: s._rows, notify=rowsChanged)
    target = Property("QVariantMap", lambda s: s._target, notify=changed)
    message = Property(str, lambda s: s._message, notify=changed)
    pending = Property(bool, lambda s: s._job is not None, notify=changed)
    more = Property(bool, lambda s: s._more, notify=changed)

    def __init__(self, client):
        super().__init__(client)
        self.client = client
        self.end()
        client.navigation.connect(self._check)
        client.sessionEnded.connect(self._check)

    def _context(self):
        c = self.client
        ch = c._channel
        if (
            c._signedIn
            and not c._template
            and all(valid_id(x) for x in (c._teamId, c._channelId, c._myId))
            and ch.get("id") == c._channelId
            and ch.get("team_id", c._teamId) == c._teamId
            and ch.get("type") in ("P", "O")
            and not ch.get("delete_at")
        ):
            return Scope(c._active, c._gen, c._site, c._myId, c._teamId, c._channelId, ch["type"], c._demo)

    def _check(self):
        if self._scope and self._scope != self._context():
            self.end()
            self.invalidated.emit()

    @Slot()
    def end(self):
        self._job = self._scope = None
        self._rights, self._target, self._original = {}, {}, {}
        self._message = self._query = self._url = ""
        self._rows = []
        self._more = self._adding = False
        self._page = 0
        self.rowsChanged.emit()
        self.changed.emit()

    def _begin(self, message):
        self._job = object()
        self._message = message
        self.changed.emit()
        return self._job

    def _current(self, job):
        return job is self._job and self._scope and self._scope == self._context()

    def _finish(self, message=""):
        self._job = None
        self._message = message
        self.changed.emit()

    @Slot(str)
    def begin(self, cid):
        self.end()
        c = self.client
        if cid != c._channelId or c._channelBusy or not self._context():
            self._finish("Channel unavailable. Close and reopen Manage.")
            return
        self._scope = self._context()
        job = self._begin("Checking permissions…")
        self._original = {key: c._channel.get(key, "") for key in LIMITS}
        tid, uid = c._teamId, c._myId
        names, waiting = set(), {"channel_id", "team_id", "id"}

        def roles(data, error, *_):
            if not self._current(job):
                return
            if error or not isinstance(data, list):
                return self._finish(error or INVALID)
            perms = set()
            for row in data:
                if (
                    isinstance(row, dict)
                    and isinstance(row.get("name"), str)
                    and row["name"] in names
                    and not row.get("delete_at")
                    and isinstance(row.get("permissions"), list)
                ):
                    perms.update(p for p in row["permissions"] if isinstance(p, str))
            self._rights = allowed(c._channel, perms)
            self._finish("" if any(self._rights.values()) else "Your roles do not allow channel changes.")
            self.ready.emit()

        def collect(key, expected, data, error):
            if not self._current(job):
                return
            if (
                error
                or not isinstance(data, dict)
                or data.get(key) != expected
                or (key != "id" and data.get("user_id") != uid)
                or data.get("delete_at")
                or not isinstance(data.get("roles"), str)
            ):
                return self._finish(error or INVALID)
            names.update(data["roles"].split())
            waiting.discard(key)
            if waiting:
                return
            if not names or len(names) > 128 or not all(valid_id(name) for name in names):
                return self._finish(INVALID)
            c.req("POST", "/roles/names", roles, sorted(names))

        if c._demo:
            self._rights = allowed(c._channel, set(), demo=True)
            self._finish()
            self.ready.emit()
            return
        c.req("GET", f"/channels/{cid}/members/{uid}", lambda d, e, *_: collect("channel_id", cid, d, e))
        c.req("GET", f"/teams/{tid}/members/{uid}", lambda d, e, *_: collect("team_id", tid, d, e))
        c.req("GET", "/users/me", lambda d, e, *_: collect("id", uid, d, e))

    @Slot()
    def resetPeople(self):
        if not self.client._channelBusy:
            self._url = ""
            self._rows, self._target, self._more = [], {}, False
            self.rowsChanged.emit()
            self._finish()

    @Slot(bool, str, bool)
    def people(self, adding, query, more):
        c = self.client
        if (
            not self._scope
            or self._scope != self._context()
            or c._channelBusy
            or not (self._rights.get("members") or (not adding and self._rights.get("roles")))
        ):
            return
        query = query.strip()[:128]
        if more and (self._job or not self._more or query != self._query or adding != self._adding):
            return
        if not more:
            self._rows = []
            self.rowsChanged.emit()
            self._page = 0
        self._adding, self._query = adding, query
        self._target, self._more = {}, False
        job = self._begin("Finding people…")
        tid, cid = c._teamId, c._channelId

        def found(data, error, *_):
            if not self._current(job):
                return
            if error or not isinstance(data, list):
                return self._finish(error or INVALID)
            seen = {row["id"] for row in self._rows}
            for user in data[:PAGE_SIZE]:
                row = candidate(user, c._myId)
                if row and row["id"] not in seen:
                    self._rows.append(row)
                    seen.add(row["id"])
            self._page += 1
            self._more = not query and len(data) >= PAGE_SIZE and self._page < 100
            self.rowsChanged.emit()
            self._finish("" if self._rows else "No matching people.")

        if c._demo:
            found(
                [
                    user
                    for uid, user in c.users.items()
                    if (uid in c._memberIds) != adding and query.casefold() in user["username"].casefold()
                ],
                "",
            )
        elif query:
            body = {"term": query, "team_id": tid, "limit": PAGE_SIZE}
            body["not_in_channel_id" if adding else "in_channel_id"] = cid
            if adding and c._channel.get("group_constrained"):
                body["group_constrained"] = True
            c.req("POST", "/users/search", found, body)
        else:
            scope = f"in_team={tid}&not_in_channel={cid}" if adding else f"in_channel={cid}"
            if adding and c._channel.get("group_constrained"):
                scope += "&group_constrained=true"
            c.req("GET", f"/users?{scope}&page={self._page}&per_page={PAGE_SIZE}", found)

    @Slot(str)
    def select(self, uid):
        c = self.client
        row = next((r for r in self._rows if r["id"] == uid), None)
        if not row or self._job or c._channelBusy or self._scope != self._context():
            return
        self._target = {}
        cid = c._channelId
        job = self._begin("Checking membership…")

        def found(data, error, *_):
            if not self._current(job):
                return
            if (
                error
                or not isinstance(data, dict)
                or data.get("channel_id") != cid
                or data.get("user_id") != uid
            ):
                return self._finish(error or INVALID)
            can_change = (
                self._rights["roles"]
                and data.get("scheme_user") is True
                and data.get("scheme_guest") is False
                and type(data.get("scheme_admin")) is bool
            )
            self._target = dict(
                row,
                remove=self._rights["members"] and not c._channel.get("group_constrained"),
                change=can_change,
                admin=data.get("scheme_admin") is True,
            )
            self._finish()
            self.selected.emit()

        if self._adding:
            self._target = dict(row, add=True)
            self._finish()
            self.selected.emit()
        elif c._demo:
            admins = c._channel.get("_demoAdmins", [])
            found(
                dict(
                    channel_id=cid,
                    user_id=uid,
                    scheme_user=True,
                    scheme_guest=False,
                    scheme_admin=uid in admins,
                ),
                "",
            )
        else:
            c.req("GET", f"/channels/{cid}/members/{uid}", found)

    @Slot(str, str, result=bool)
    def save(self, field, value):
        """Only a valid new URL requests confirmation. Other text fields save directly."""
        self._url = ""
        if (
            not self._rights.get("edit")
            or field not in LIMITS
            or self._job
            or self._scope != self._context()
        ):
            return False
        error = ""
        if field == "display_name":
            value = value.strip()
            if not value or "\n" in value or "\r" in value:
                error = "Enter a channel name."
        c = self.client
        if field == "name":
            if not self._rights.get("url") or c._channel.get("name") == "town-square":
                return False
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value) or value == "town-square":
                error = "Start with a lowercase letter or digit. Only lowercase letters, digits, - and _ are allowed."
            elif any(row.get("name") == value and row["id"] != c._channelId for row in c._channels):
                error = "This channel URL is already in use."
        if len(value) > LIMITS[field] or "\x00" in value:
            error = f"Use at most {LIMITS[field]} characters."
        if c._channel.get(field, "") != self._original[field]:
            error = "This field changed. Reopen Manage to see the latest value."
        elif value == self._original[field]:
            error = "Enter a change before saving."
        if error:
            self._finish(error)
            return False
        if field == "name":
            self._url = value
            return True
        self._write("edit", "PUT", f"/channels/{c._channelId}/patch", {field: value})
        return False

    @Slot(str)
    def apply(self, action):
        c = self.client
        if not self._scope or self._scope != self._context() or self._job:
            return
        path = f"/channels/{c._channelId}"
        if action in ("archive", "url", "public", "private"):
            if c._channel.get("name") == "town-square":
                return
            if c._channel.get("name", "") != self._original["name"]:
                return self._finish("This channel URL changed. Reopen Manage to review it.")
            if action == "archive" and self._rights.get("archive"):
                self._write(action, "DELETE", path)
            elif action == "url" and self._rights.get("url") and self._url:
                slug, self._url = self._url, ""
                self._write("edit", "PUT", path + "/patch", {"name": slug})
            elif action == ("public" if self._scope.kind == "P" else "private") and self._rights.get(
                "convert"
            ):
                privacy = "O" if action == "public" else "P"
                self._write("privacy", "PUT", path + "/privacy", {"privacy": privacy})
            return
        uid = self._target.get("id")
        if not valid_id(uid) or uid == c._myId:
            return
        member = path + "/members/" + uid
        if action == "add" and self._target.get("add") and self._rights["members"]:
            self._write(action, "POST", path + "/members", {"user_id": uid})
        elif action == "remove" and self._target.get("remove") and not c._channel.get("group_constrained"):
            self._write(action, "DELETE", member)
        elif (
            action in ("promote", "demote")
            and self._target.get("change")
            and (self._target["admin"] == (action == "demote"))
        ):
            self._write(
                action,
                "PUT",
                member + "/schemeRoles",
                {
                    "scheme_guest": False,
                    "scheme_user": True,
                    "scheme_admin": action == "promote",
                },
            )

    def _write(self, action, method, path, body=None):
        c = self.client
        if c._channelBusy:
            return
        cid, tid, scope = c._channelId, c._teamId, self._scope
        uid = self._target.get("id")
        c._channelBusy = True
        job = self._begin("Saving…")
        c.navigation.emit()

        def done(data, error, *_):
            if c._active is not scope.account or c._gen != scope.generation:
                return
            c._channelBusy = False
            if scope != self._context():
                c.navigation.emit()
                return
            if not isinstance(data, dict):
                error = error or INVALID
            elif action in ("edit", "privacy"):
                kind = body.get("privacy", scope.kind)
                if data.get("id") != cid or data.get("team_id") != tid or data.get("type") != kind:
                    error = error or INVALID
                elif action == "edit" and not all(data.get(k) == v for k, v in body.items()):
                    error = error or INVALID
            elif action == "add":
                if data.get("user_id") != uid or data.get("channel_id") != cid:
                    error = error or INVALID
            elif data.get("status") != "OK":
                error = error or INVALID
            if error:
                c.navigation.emit()
                if self._current(job):
                    self._finish(error)
                else:
                    c.feedback.emit(error)
                return
            if action == "archive":
                c._channel_removed(tid, cid)
                return
            if action == "privacy":
                # The public/private roles no longer apply. Close the editor
                # and require a fresh permission lookup on the next visit.
                c._channel["type"] = body["privacy"]
                c._label_channels()
                return
            if action == "edit":
                c._channel.update(body)
                c._label_channels()
            else:
                if c._demo:
                    admins = c._channel.setdefault("_demoAdmins", [])
                    if action == "add":
                        c._memberIds.append(uid)
                    if action == "remove":
                        c._memberIds.remove(uid)
                    if action == "promote":
                        admins.append(uid)
                    elif action in ("demote", "remove") and uid in admins:
                        admins.remove(uid)
                    c._channel["participants"] = c._memberIds.copy()
                    c._people()
                else:
                    c._rosters.pop(cid, None)
                    c._loadMembers(cid)
                c.inspectChannel()
            if self._current(job):
                self._original = {key: c._channel.get(key, "") for key in LIMITS}
                self._target = {}
                self._finish()
                self.completed.emit(action)

        if c._demo:
            if action == "edit":
                done(dict(c._channel, team_id=tid, **body), "")
            elif action == "privacy":
                done(dict(c._channel, team_id=tid, type=body["privacy"]), "")
            elif action == "add":
                done(dict(channel_id=cid, user_id=uid), "")
            else:
                done({"status": "OK"}, "")
        else:
            c.req(method, path, done, body)
