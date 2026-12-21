"""Mattermost sidebar, team counters and notification decisions shared by the Qt views."""

import hashlib
import json
import re

OTHER = "local:other"


def number(value):
    return value if type(value) is int and value >= 0 else 0


def is_direct(channel):
    return channel.get("type") in ("D", "G")


def unread(channel, member, collapsed):
    """Older servers may omit the separate top-level counters."""
    roots = collapsed and "msg_count_root" in member and "total_msg_count_root" in channel
    suffix = "_root" if roots else ""
    total = number(channel.get("total_msg_count" + suffix))
    read = number(member.get("msg_count" + suffix))
    mentions = number(member.get("mention_count" + suffix, member.get("mention_count")))
    props = member.get("notify_props")
    muted = isinstance(props, dict) and props.get("mark_unread") == "mention"
    return dict(unread=total > read, mentions=mentions, muted=muted)


def categories(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("categories"), list):
        return []
    entries = {
        row["id"]: dict(row, channel_ids=row["channel_ids"] or [])
        for row in payload["categories"]
        if isinstance(row, dict)
        and isinstance(row.get("id"), str)
        and row["id"]
        and "channel_ids" in row
        and (row["channel_ids"] is None or isinstance(row["channel_ids"], list))
    }
    order = payload.get("order")
    order = [i for i in order if isinstance(i, str)] if isinstance(order, list) else []
    return [entries[i] for i in dict.fromkeys([*order, *entries]) if i in entries]


def grouped_channels(channels, groups, folds, current):
    """Keep unknown channels reachable even if the category response was stale."""
    if not groups:
        return channels
    rest = {c["id"]: c for c in channels}
    assigned = {i for g in groups for i in g["channel_ids"] if isinstance(i, str)}
    rows = []
    for group in groups:
        ids = dict.fromkeys(i for i in group["channel_ids"] if isinstance(i, str))
        kind = group.get("type", "custom")
        if kind in ("channels", "direct_messages"):
            # The server doesn't store unassigned DMs explicitly.
            ids.update(
                (i, None)
                for i, c in rest.items()
                if i not in assigned and is_direct(c) == (kind == "direct_messages")
            )
        items = [rest.pop(i) for i in ids if i in rest]
        if not items:
            continue
        if group.get("sorting") == "alpha":
            items.sort(key=lambda c: (c.get("display_name") or "").casefold())
        if group.get("sorting") == "recent" or (not group.get("sorting") and kind == "direct_messages"):
            items.sort(key=lambda c: number(c.get("last_post_at")), reverse=True)
        folded = folds.get(group["id"], bool(group.get("collapsed")))
        rows.append(
            dict(
                type="H",
                category=group["id"],
                kind=kind,
                display_name=str(group.get("display_name") or "Channels"),
                folded=folded,
            )
        )
        for channel in items:
            if (
                not folded
                or channel["id"] == current
                or channel.get("mentions")
                or (channel.get("unread") and not channel.get("muted"))
            ):
                rows.append(dict(channel, grouped=True) if is_direct(channel) else channel)
    direct = [c for c in rest.values() if is_direct(c)]
    rest = {i: c for i, c in rest.items() if not is_direct(c)}
    if rows and rest:
        folded = folds.get(OTHER, False)
        rows.append(dict(type="H", category=OTHER, display_name="Other channels", folded=folded))
        if folded:
            rest = {
                k: c
                for k, c in rest.items()
                if k == current or c.get("mentions") or (c.get("unread") and not c.get("muted"))
            }
    return rows + list(rest.values()) + direct


def mentioned(value, uid):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return False
    return isinstance(value, list) and uid in value


def valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value))


def reply_id(site, user, channel, thread, post, text):
    # Repeated delivery of an identical desktop action should not post twice.
    content = "\0".join((site, channel, thread, post, text.rstrip())).encode()
    return f"{user}:{hashlib.sha256(content).hexdigest()[:32]}"
