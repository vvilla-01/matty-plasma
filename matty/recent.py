"""In-memory pages for navigating between conversations in a connected team."""

import json
from collections import OrderedDict

from .storage import PAGE


class RecentPages:
    """Hold only a small recent page per conversation, within one active team."""

    LIMIT = 6
    MAX_BYTES = 8 * 1024 * 1024

    def __init__(self):
        self._pages = OrderedDict()

    def clear(self):
        self._pages.clear()

    def drop(self, channel):
        self._pages.pop(channel, None)

    def reaction(self, post_id):
        for channel, (ids, _) in list(self._pages.items()):
            if post_id in ids:
                self.drop(channel)

    def remember(self, channel, rows, raw, beside=None):
        self.drop(channel)
        # Reuse the expensive Markdown conversion. Other fields, including
        # grouping, authors and flags, are derived again from the current state.
        page = []
        ids = set()
        for row in reversed(rows):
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
            if len(page) == PAGE:
                break
        if not page:
            return
        page.reverse()
        try:
            # Packing severs all references to mutable REST/model data and
            # gives an exact byte budget even for posts with large metadata.
            data = json.dumps([page, beside or {}], separators=(",", ":"), ensure_ascii=False).encode()
            if len(data) > self.MAX_BYTES // 2:
                # Expanded markup can exceed the limit even when all 100
                # messages fit. Rebuild the formatting on the next visit.
                data = json.dumps(
                    [[(post, None) for post, _ in page], {}], separators=(",", ":"), ensure_ascii=False
                ).encode()
        except (ValueError, RecursionError, TypeError):
            return
        if len(data) > self.MAX_BYTES // 2:
            return
        self._pages[channel] = (ids, data)
        while (
            len(self._pages) > self.LIMIT
            or sum(len(data) for _, data in self._pages.values()) > self.MAX_BYTES
        ):
            self._pages.popitem(last=False)

    def get(self, channel):
        # A quick A → B → A switch can cancel an in-flight refresh. Read
        # detached copies without consuming the snapshot.
        entry = self._pages.get(channel)
        if not entry:
            return None
        self._pages.move_to_end(channel)
        try:
            page, beside = json.loads(entry[1])
        except (ValueError, RecursionError):
            self.drop(channel)
            return None
        return (
            {p["id"]: p for p, _ in page},
            {p["message"]: body for p, body in page if p.get("message") and body is not None},
            beside,
        )
