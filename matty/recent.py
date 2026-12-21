"""Short-lived in-memory views for navigating back to a recently opened channel."""

import json
import time
from collections import OrderedDict

from .preload import PAGE


class RecentPages:
    """Hold only a small recent page per conversation, within one active team."""

    LIMIT = 6
    MAX_BYTES = 4 * 1024 * 1024
    TTL = 90

    def __init__(self):
        self._pages = OrderedDict()

    def clear(self):
        self._pages.clear()

    def drop(self, channel):
        self._pages.pop(channel, None)

    def reaction(self, post_id):
        for channel, (_, ids, _) in list(self._pages.items()):
            if post_id in ids:
                self.drop(channel)

    def remember(self, channel, rows, raw):
        self.drop(channel)
        # Reuse the expensive Markdown conversion. Other fields, including
        # grouping, authors and flags, are derived again from the current state.
        page = []
        ids = set()
        for row in rows[-PAGE:]:
            post = raw.get(row["id"])
            if (
                not post
                or post.get("channel_id") != channel
                or post.get("delete_at")
                or post.get("type") == "system_ephemeral"
                or row.get("localOnly")
            ):
                continue
            page.append((post, row["body"]))
            ids.add(post["id"])
        if not page:
            return
        try:
            # Packing severs all references to mutable REST/model data and
            # gives an exact byte budget even for posts with large metadata.
            data = json.dumps(page, separators=(",", ":"), ensure_ascii=False).encode()
        except (ValueError, RecursionError, TypeError):
            return
        if len(data) > self.MAX_BYTES // 2:
            return
        self._pages[channel] = (time.monotonic(), ids, data)
        while (
            len(self._pages) > self.LIMIT
            or sum(len(entry[2]) for entry in self._pages.values()) > self.MAX_BYTES
        ):
            self._pages.popitem(last=False)

    def take(self, channel):
        entry = self._pages.pop(channel, None)
        if not entry or time.monotonic() - entry[0] >= self.TTL:
            return None
        try:
            page = json.loads(entry[2])
        except (ValueError, RecursionError):
            return None
        return {p["id"]: p for p, _ in page}, {p["message"]: body for p, body in page if p.get("message")}
