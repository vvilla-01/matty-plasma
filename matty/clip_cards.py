"""Short-lived, per-reader clip details for visible Matty posts."""

import random
import re
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass

from PySide6.QtCore import QTimer

SHARE_ID = re.compile("[0-9a-f]{16}")


def _number(value):
    return value if type(value) is int and 0 <= value < 2**53 else 0


def _details(value, ident):
    if not isinstance(value, dict) or value.get("id") != ident:
        return {}
    streamer = value.get("streamer")
    return {
        "id": ident,
        "title": str(value.get("title") or "")[:512],
        "streamer": str(streamer.get("name") or "")[:128] if isinstance(streamer, dict) else "",
        "durationMs": _number(value.get("durationMs")),
        "thumb": str(value.get("thumb") or "")[:128],
        "expiresAt": _number(value.get("expiresAt")),
        "upvotes": _number(value.get("upvotes")),
        "voted": value.get("voted") is True,
        "canVote": value.get("canVote") is True,
        "top": _number(value.get("top")),
    }


@dataclass
class _Entry:
    # None is a confirmed deletion. An empty map is a transient read failure.
    card: dict | None
    due: float
    retry: int = 0


class ClipCards:
    """Coalesce delegates, including duplicate shares, into batches of up to 25."""

    def __init__(self, plugin):
        self.plugin = plugin
        self.timer = QTimer(plugin, singleShot=True)
        self.timer.timeout.connect(self.pump)
        self.visible = Counter()
        self.entries = OrderedDict()
        self.pending = {}
        self.last_refresh = 0
        self.changed_at = 0

    def clear(self):
        self.timer.stop()
        self.entries.clear()
        self.pending.clear()
        self.last_refresh = 0
        self.changed_at = 0
        if self.visible and self.plugin.enabled:
            self.timer.start(80)

    def track(self, ident, shown):
        if not SHARE_ID.fullmatch(ident):
            return
        if not shown:
            self.visible[ident] -= 1
            if self.visible[ident] <= 0:
                del self.visible[ident]
            if not self.visible:
                self.timer.stop()
            return
        self.visible[ident] += 1
        if ident in self.entries:
            self.entries.move_to_end(ident)
        if not self.timer.isActive() or self.timer.remainingTime() > 80:
            self.timer.start(80)

    def changed(self):
        # Snapshot changes are shared by all viewers. Spread their refreshes
        # and avoid repeating a card read on every other person's vote.
        due = self.changed_at = max(time.monotonic(), self.last_refresh + 30) + random.uniform(0, 3)
        for entry in self.entries.values():
            if entry.card:
                entry.due = min(entry.due, due)
        if self.visible:
            self.timer.start(80)

    def get(self, ident):
        entry = self.entries.get(ident)
        if entry is None:
            return {"state": "loading"}
        card = entry.card
        if card is None or (card and 0 < card["expiresAt"] <= time.time() * 1000):
            return {"state": "gone"}
        if not card:
            return {"state": "retry"}
        return dict(card, state="ready")

    def gone(self, ident):
        if ident not in self.entries and ident not in self.pending:
            return
        self.pending.pop(ident, None)
        self.entries[ident] = _Entry(None, float("inf"))
        self.plugin.shareChanged.emit()

    def voted(self, ident, vote):
        entry = self.entries.get(ident)
        if entry and entry.card:
            # A card read dispatched before the vote must not roll it back.
            self.pending.pop(ident, None)
            entry.due = max(entry.due, self.last_refresh + 30)
            entry.card.update(voted=vote.get("voted") is True, upvotes=_number(vote.get("upvotes")))
            self.plugin.shareChanged.emit()

    def retry(self, ident):
        if ident in self.visible and self.get(ident)["state"] == "retry":
            del self.entries[ident]
            self.pump()
            self.plugin.shareChanged.emit()

    def pump(self):
        if not self.visible or not self.plugin.enabled or self.plugin.demoMode:
            return
        now = time.monotonic()
        batch, delay = [], 600
        expired = False
        for ident in self.visible:
            entry = self.entries.get(ident)
            if entry and entry.card and entry.card["expiresAt"]:
                remaining = entry.card["expiresAt"] / 1000 - time.time()
                if remaining <= 0:
                    self.entries[ident] = _Entry(None, float("inf"))
                    expired = True
                    continue
                delay = min(delay, remaining)
            if ident in self.pending:
                continue
            if not entry or entry.due <= now:
                batch.append(ident)
            else:
                delay = min(delay, entry.due - now)
        if expired:
            self.plugin.shareChanged.emit()
        self.timer.start(max(20, int(delay * 1000)))
        # Bound concurrent requests when a user scrolls quickly through a channel.
        if batch and not self.pending:
            self.read(batch[:25])

    def read(self, ids):
        ticket = object()
        self.pending.update(dict.fromkeys(ids, ticket))
        version = self.changed_at
        self.last_refresh = time.monotonic()

        def loaded(data, error, status, _):
            if not self.plugin.enabled:
                return
            cards = data.get("cards") if not error and isinstance(data, dict) else None
            now = time.monotonic()
            for ident in ids:
                if self.pending.get(ident) is not ticket:
                    continue
                del self.pending[ident]
                raw = cards.get(ident, {}) if isinstance(cards, dict) else {}
                card = _details(raw, ident)
                old = self.entries.pop(ident, None)
                if raw is None:
                    self.entries[ident] = _Entry(None, float("inf"))
                elif card:
                    due = self.changed_at if version != self.changed_at else now + 600
                    self.entries[ident] = _Entry(card, due)
                else:
                    retry = min(600, max(30, 2 * old.retry)) if old else 30
                    self.entries[ident] = _Entry(old.card if old else {}, now + retry, retry)
            if len(self.entries) > 160:
                for key in list(self.entries):
                    if key not in self.visible:
                        del self.entries[key]
                        if len(self.entries) <= 160:
                            break
            self.plugin.shareChanged.emit()
            if self.visible:
                self.timer.start(20)

        self.plugin._request("GET", "/clips/cards?ids=" + ",".join(ids), loaded)
