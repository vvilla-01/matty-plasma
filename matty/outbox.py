"""Per-login pending posts. Only never-dispatched posts can be sent automatically."""

import json
import re
from dataclasses import dataclass
from secrets import token_hex

from .config import atomic, private_directory, unlink_private
from .conversations import valid_id


@dataclass
class Pending:
    channel: str
    root: str
    author: str
    message: str
    uploads: list
    created: int
    key: str
    error: str = ""
    team: str = ""
    waiting: bool = False

    @property
    def destination(self):
        return self.channel, self.root

    def payload(self):
        return dict(
            channel_id=self.channel,
            root_id=self.root,
            message=self.message,
            file_ids=[file["id"] for file in self.uploads],
            pending_post_id=self.key,
        )

    def post(self):
        return dict(
            self.payload(),
            id=self.key,
            create_at=self.created,
            user_id=self.author,
            metadata={"files": [{"id": f["id"], "name": f["name"]} for f in self.uploads]},
        )

    def matches(self, post):
        return (
            post.get("user_id") == self.author
            and post.get("channel_id") == self.channel
            and (post.get("root_id") or "") == self.root
        )


class Outbox:
    def __init__(self):
        self.items = {}
        self.history = None
        self.warn = None
        self.inflight = ""

    def attach(self, history, warn):
        if self.history is history:
            return
        self.history, self.warn = history, warn
        if not history:
            return
        try:
            try:
                private_directory(history.directory, levels=3)
                self.path.lstat()
            except FileNotFoundError:
                pass
            else:
                raw = history._read(self.path, self.context, 8 * 1024 * 1024)
                rows = json.loads(raw)
                if not isinstance(rows, list) or len(rows) > 64:
                    raise ValueError
                restored = {}
                for row in rows:
                    item = Pending(**row)
                    if not (
                        item.author == history.user
                        and re.fullmatch(re.escape(item.author) + r":[a-f0-9]{24}", item.key)
                        and valid_id(item.channel)
                        and (item.root == "" or valid_id(item.root))
                        and (item.team == "" or valid_id(item.team))
                        and isinstance(item.message, str)
                        and type(item.created) is int
                        and isinstance(item.uploads, list)
                        and len(item.uploads) <= 10
                        and all(valid_id(f["id"]) and isinstance(f["name"], str) for f in item.uploads)
                    ):
                        raise ValueError
                    # A crash can happen between acceptance and the receipt.
                    # Never replay across a process boundary without an explicit retry.
                    item.waiting = False
                    item.error = "Restored from this device. Check the conversation before retrying."
                    restored[item.key] = item
                if len(restored.keys() | self.items.keys()) > 64:
                    raise ValueError
                restored.update(self.items)
                self.items = restored
            self.save()
        except (ValueError, KeyError, TypeError, RecursionError, OSError):
            self.history = None
            warn("Could not restore the encrypted outbox. New pending posts will stay in memory.")

    @property
    def path(self):
        return self.history.directory / "pending.posts"

    @property
    def context(self):
        return b"\xffoutbox-v1" + json.dumps([self.history.base, self.history.user]).encode()

    def save(self):
        history = self.history
        if history is None:
            return
        try:
            if not self.items:
                unlink_private(self.path, levels=3)
                return
            rows = [
                dict(
                    channel=p.channel,
                    root=p.root,
                    team=p.team,
                    author=p.author,
                    key=p.key,
                    created=p.created,
                    message=p.message,
                    uploads=[{"id": f["id"], "name": f["name"]} for f in p.uploads],
                )
                for p in self.items.values()
            ]
            raw = json.dumps(rows, ensure_ascii=False).encode()
            if len(raw) > 8 * 1024 * 1024:
                raise ValueError
            history._ensure_directory()
            atomic(self.path, history._seal(raw, self.context))
        except (ValueError, OSError):
            self.warn("Could not update the encrypted outbox. Check delivery before closing Matty.")

    def discard(self, key):
        self.items.pop(key, None)
        self.save()

    def add(self, channel, root, author, message, uploads, now, team=""):
        key = author + ":" + token_hex(12)
        item = Pending(channel, root, author, message, list(uploads), now, key, team=team)
        self.items[key] = item
        self.save()
        return item

    def acknowledge(self, post):
        key = post.get("pending_post_id")
        item = self.items.get(key) if isinstance(key, str) else None
        if item and item.matches(post):
            self.discard(key)
            return True
        return False

    def forget(self, channel, root=None):
        for key, item in list(self.items.items()):
            if item.channel == channel and (root is None or item.root == root):
                self.discard(key)

    def rows(self, channel, root):
        return [p for p in self.items.values() if p.destination == (channel, root)]
