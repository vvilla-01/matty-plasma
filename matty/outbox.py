"""Pending posts belong to a live login. Never cache or automatically replay them."""

from dataclasses import dataclass
from secrets import token_hex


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

    def add(self, channel, root, author, message, uploads, now):
        key = author + ":" + token_hex(12)
        item = Pending(channel, root, author, message, list(uploads), now, key)
        self.items[key] = item
        return item

    def acknowledge(self, post):
        key = post.get("pending_post_id")
        item = self.items.get(key) if isinstance(key, str) else None
        if item and item.matches(post):
            del self.items[key]
            return True
        return False

    def forget(self, channel, root=None):
        for key, item in list(self.items.items()):
            if item.channel == channel and (root is None or item.root == root):
                del self.items[key]

    def rows(self, channel, root):
        return [p for p in self.items.values() if p.destination == (channel, root)]
