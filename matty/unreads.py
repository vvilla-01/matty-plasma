"""Combine Mattermost read counters and live activity without storing post text."""

from typing import NamedTuple

from . import conversations as conv


class Event(NamedTuple):
    channel: str
    root: str
    stamp: int
    team: str
    mention: bool
    direct: bool
    label: str


def key(account, channel, root):
    return f"{account.serial if account else 'demo'}:{channel}:{root}"


def conversations(client):
    """Yield the display row and its private, session-scoped destination."""
    sessions = (None,) if client._demo else client._accounts.values()
    for account in sessions:
        if account and (account.closed or not account.user or account in client._closing):
            continue
        active = account is client._active
        site = client.accountName(account.site) if account else "Matty"
        teams = dict(account.team_names) if account else {}
        channels = dict(account.channels) if account else {}
        if active:
            teams.update((x["id"], x.get("display_name", "")) for x in client._teams)
            channels.update((x["id"], x) for x in client._channels)
        groups = {}
        if account:
            for event in account.unreads.values():
                root = event.root if client._collapsed_threads else ""
                groups.setdefault((event.channel, root), []).append(event)
        for cid, c in channels.items():
            if c.get("mentions") or (c.get("unread") and not c.get("muted")):
                groups.setdefault((cid, ""), [])
        for (cid, root), events in groups.items():
            c = channels.get(cid, {})
            newest = max(events, key=lambda e: e.stamp, default=None)
            mentions = max(sum(e.mention for e in events), 0 if root else conv.number(c.get("mentions")))
            if c.get("muted") and not mentions:
                continue
            direct = conv.is_direct(c) or bool(newest and newest.direct)
            team = (
                c.get("team_id") or (newest and newest.team) or (client._teamId if active else account.team)
            )
            label = c.get("display_name") or (newest and newest.label)
            if direct:
                label = label or "Direct message"
            else:
                label = "# " + str(label or c.get("name") or "Channel")
            yield (
                dict(
                    id=key(account, cid, root),
                    label=str(label)[:160],
                    siteName=site,
                    teamName="" if direct else teams.get(team, ""),
                    mentions=min(mentions, 999999),
                    direct=direct,
                    thread=bool(root),
                    last=newest.stamp if newest else conv.number(c.get("last_post_at")),
                    messages=max(len(events), 0 if root else conv.number(c.get("unreadCount")), mentions),
                ),
                (account, team, cid, root),
            )


def rows(client):
    return sorted(
        (row for row, _ in conversations(client)),
        key=lambda r: (not r["mentions"], not r["direct"], -r["last"], r["label"].casefold(), r["id"]),
    )
