"""Team-scoped Mattermost sidebar edits. Category PUT replaces whole channel lists."""

import secrets

from PySide6.QtCore import Property, QObject, Signal, Slot

from . import conversations as conv

KINDS = ("custom", "favorites", "channels", "direct_messages", "managed")
SORTS = ("", "manual", "recent", "alpha")
STALE = "Categories changed. Review the current list and try again."


def parse(payload, uid, team):
    """Reject partial, duplicate or foreign snapshots before any replace operation."""
    groups = conv.categories(payload)
    order = payload.get("order") if isinstance(payload, dict) else None
    if not groups or len(groups) != len(payload["categories"]):
        return []
    if order != [g["id"] for g in groups]:
        return []
    normalized = []
    for group in groups:
        key, kind = group["id"], group.get("type")
        ids = group.get("channel_ids")
        if (
            not conv.valid_id(key)
            or key == "order"
            or kind not in KINDS
            or group.get("user_id") != uid
            or group.get("team_id") != team
            or group.get("sorting", "") not in SORTS
            or not isinstance(group.get("display_name"), str)
            or not isinstance(group.get("muted", False), bool)
            or not isinstance(group.get("collapsed", False), bool)
            or type(group.get("sort_order", 0)) is not int
            or not all(conv.valid_id(i) for i in ids)
            or len(ids) != len(set(ids))
        ):
            return []
        normalized.append(
            dict(
                id=key,
                type=kind,
                team_id=team,
                user_id=uid,
                display_name=group["display_name"],
                sorting=group.get("sorting", ""),
                sort_order=group.get("sort_order", 0),
                muted=group.get("muted", False),
                collapsed=group.get("collapsed", False),
                channel_ids=list(ids),
            )
        )
    return normalized


def compatible(group, channel):
    kind = group["type"]
    if conv.is_direct(channel):
        return kind in ("custom", "favorites", "direct_messages")
    return kind in ("custom", "favorites", "channels")


def home_group(groups, channel):
    kind = "direct_messages" if conv.is_direct(channel) else "channels"
    fallback = ""
    for group in groups:
        if channel["id"] in group["channel_ids"]:
            return group["id"]
        if group["type"] == kind:
            fallback = group["id"]
    return fallback


def change(groups, key, action, value, channels):
    """Return one atomic REST operation and the corresponding demo state."""
    by_id = {g["id"]: g for g in groups}
    group = by_id.get(key)
    if action in ("create", "rename"):
        value = value.strip()
        if not value or len(value) > 64 or not value.isprintable():
            raise ValueError("Choose a category name of 1 to 64 characters.")
        if any(g["display_name"].casefold() == value.casefold() for g in groups if g["id"] != key):
            raise ValueError("That category name is taken.")
    if action == "create" and not key:
        new = dict(
            team_id=groups[0]["team_id"],
            user_id=groups[0]["user_id"],
            type="custom",
            display_name=value,
            channel_ids=[],
            sorting="",
            muted=False,
            collapsed=False,
        )
        return "POST", "", new, [*groups, dict(new, id=secrets.token_hex(10))]
    if not group or group["type"] == "managed":
        raise ValueError("This category cannot be edited.")
    if action == "delete" and group["type"] == "custom":
        return "DELETE", "/" + key, None, [g for g in groups if g["id"] != key]
    if action in ("up", "down"):
        updated = groups.copy()
        i = updated.index(group)
        dest = i + (1 if action == "down" else -1)
        if not 0 <= dest < len(groups) or groups[dest]["type"] == "managed":
            raise ValueError("This category cannot move there.")
        updated[dest], updated[i] = updated[i], updated[dest]
        return "PUT", "/order", [g["id"] for g in updated], updated
    if action == "move":
        channel = next((c for c in channels if c["id"] == value and not c.get("delete_at")), None)
        if not channel or not compatible(group, channel) or home_group(groups, channel) == key:
            raise ValueError("Select another conversation or category.")
        # Direct messages in their default section can be implicit on the server.
        sources = [g for g in groups if value in g["channel_ids"]]
        if any(g["type"] == "managed" for g in sources):
            raise ValueError("This conversation is managed by your administrator.")
        replacements = {
            g["id"]: dict(g, channel_ids=[i for i in g["channel_ids"] if i != value]) for g in sources
        }
        replacements[key] = dict(group, channel_ids=[value, *group["channel_ids"]])
        updated = [replacements.get(g["id"], g) for g in groups]
        return "PUT", "", list(replacements.values()), updated

    if action == "rename" and group["type"] == "custom":
        item = dict(group, display_name=value)
    elif action == "sort" and value in SORTS:
        item = dict(group, sorting=value)
    elif action == "collapse":
        item = dict(group, collapsed=not group["collapsed"])
    else:
        raise ValueError("This action is unavailable.")
    return "PUT", "/" + key, item, [item if g["id"] == key else g for g in groups]


class CategoryEditor(QObject):
    changed = Signal()
    finished = Signal(str)
    replaced = Signal()

    def __init__(self, client):
        super().__init__(client)
        self.client = client
        self._demo = {}
        self.reset()
        client.sessionEnded.connect(self._demo.clear)

    def reset(self):
        self._token = object()
        self._groups = []
        self._busy = False
        self._error = ""
        self.changed.emit()

    @Property(bool, notify=changed)
    def busy(self):
        return self._busy

    @Property(str, notify=changed)
    def error(self):
        return self._error

    def _valid(self):
        c = self.client
        return c.signedIn and not c.template and conv.valid_id(c.teamId) and conv.valid_id(c.myId)

    def _path(self):
        c = self.client
        return f"/users/{c.myId}/teams/{c.teamId}/channels/categories"

    def _install(self, groups):
        c = self.client
        different = self._groups != groups
        self._groups = groups
        if c._categories != groups:
            c._categories = groups
            c.navigation.emit()
        if different:
            self.replaced.emit()

    def demo(self):
        """Keep edits in memory per demo team until exit, including empty categories."""
        c = self.client
        if c.teamId in self._demo:
            self._install(self._demo[c.teamId])
            return
        rows = [dict(g, type="custom") for g in c._categories]
        rows.extend(
            dict(id=kind, display_name=name, channel_ids=[], type=kind)
            for kind, name in (
                ("favorites", "Favorites"),
                ("channels", "Channels"),
                ("direct_messages", "Direct messages"),
            )
        )
        for g in rows:
            g.update(user_id=c.myId, team_id=c.teamId, muted=False, collapsed=False, sorting="")
        self._groups = rows

    @Slot()
    def refresh(self):
        if not self._valid() or self.client.isDemo or self._busy:
            return
        self._read(False)

    def _read(self, after_write):
        c = self.client
        token = self._token = object()

        def done(data, error, *_):
            if token is not self._token:
                return
            groups = parse(data, c.myId, c.teamId) if not error else []
            self._busy = False
            self._error = ""
            if groups:
                self._install(groups)
            elif after_write:
                self._groups = []
                self._error = "Saved. Reload categories before editing again."
            elif not self._groups:
                self._error = error or "This server did not return editable categories."
                if not error:
                    # Older servers may only supply part of the category metadata.
                    fallback = [
                        row
                        for row in conv.categories(data)
                        if row.get("team_id", c.teamId) == c.teamId
                        and row.get("user_id", c.myId) == c.myId
                        and conv.valid_id(row["id"])
                    ]
                    if c._categories != fallback:
                        c._categories = fallback
                        c.navigation.emit()
            self.changed.emit()

        c.req("GET", self._path(), done)

    @Slot(result="QVariantList")
    def rows(self):
        return [
            {k: g[k] for k in ("id", "display_name", "type", "sorting", "collapsed", "muted")}
            for g in self._groups
        ]

    @Slot(str, result=str)
    def owner(self, cid):
        channel = next((c for c in self.client.channels if c["id"] == cid), None)
        return home_group(self._groups, channel) if channel else ""

    @Slot()
    def clearError(self):
        if self._error and self._groups:
            self._error = ""
            self.changed.emit()

    @Slot(str, result="QVariantList")
    def candidates(self, key):
        group = next((g for g in self._groups if g["id"] == key), None)
        if not group:
            return []
        assigned = {}
        for g in self._groups:
            for cid in g["channel_ids"]:
                assigned[cid] = g
        return [
            dict(id=c["id"], name=c.get("display_name") or c.get("name") or c["id"], kind=c["type"])
            for c in self.client.channels
            if compatible(group, c)
            and assigned.get(c["id"], {}).get("type") != "managed"
            and (
                assigned.get(c["id"]) != group
                if c["id"] in assigned
                else group["type"] not in ("channels", "direct_messages")
            )
        ]

    @Slot(str, str, str)
    def edit(self, key, action, value):
        c = self.client
        if self._busy or not self._valid() or not self._groups:
            return
        original = self._groups
        token = self._token = object()
        self._busy = True
        self._error = ""
        self.changed.emit()

        def fail(reason):
            self._busy = False
            self._error = reason
            self.changed.emit()

        def prepare(data, error, *_):
            if token is not self._token:
                return
            if error:
                fail(error)
                return
            if not c.isDemo:
                current = parse(data, c.myId, c.teamId)
                if current != original:
                    if current:
                        self._busy = False
                        self._install(current)
                    fail(STALE)
                    return
            try:
                method, suffix, body, updated = change(original, key, action, value, c.channels)
            except ValueError as exc:
                fail(str(exc))
                return

            def saved(result, err, *_):
                if token is not self._token:
                    return
                if err:
                    fail(err)
                    return
                if action in ("collapse", "delete"):
                    c._folds.get(c.teamId, {}).pop(key, None)
                if c.isDemo:
                    self._busy = False
                    self._demo[c.teamId] = updated
                    self._install(updated)
                    self.changed.emit()
                else:
                    self._read(True)
                self.finished.emit(action)

            if c.isDemo:
                saved(None, "")
            else:
                c.req(method, self._path() + suffix, saved, body)

        if c.isDemo:
            prepare(None, "")
        else:
            # Check for concurrent edits before sending a full replacement.
            c.req("GET", self._path(), prepare)
