"""Local reading progress for one open channel or thread, separate from read receipts."""

from .conversations import number


def system_notice(post):
    return str(post.get("type", "")).startswith("system_")


def counts_for(post, user):
    return (
        post.get("user_id") != user
        and not post.get("localOnly")
        and not post.get("delete_at")
        and not system_notice(post)
    )


class ReadingPosition:
    def __init__(self):
        self._through = 0
        self._pending = ""
        self._unseen = {}

    def _record(self, rows, index):
        # Local rows are appended after delivered posts. Never use the
        # device's clock to decide whether a server reply has been seen.
        newest = rows[index]
        while index >= 0 and rows[index].get("localOnly"):
            index -= 1
        stamp = number(rows[index].get("create_at")) if index >= 0 else 0
        if stamp > self._through or (stamp == self._through and newest.get("localOnly")):
            self._through = stamp
            self._pending = newest["id"] if newest.get("localOnly") else ""

    def follow(self, rows):
        self._unseen.clear()
        if rows:
            self._record(rows, len(rows) - 1)

    def refresh(self, rows, user, root, arrival=""):
        """Reconcile the count with a rerender while the reader is up in history."""
        if root:
            # A local reply we followed can come back with its server ID.
            if self._pending:
                for post in rows:
                    if (
                        post.get("user_id") == user
                        and not post.get("localOnly")
                        and post.get("pending_post_id") == self._pending
                    ):
                        self._through = max(self._through, number(post.get("create_at")))
                        self._pending = ""
                        break
            self._unseen = {
                i: post["id"]
                for i, post in enumerate(rows)
                if number(post.get("create_at")) > self._through
                and post["id"] != root
                and counts_for(post, user)
            }
        else:
            # A channel can replace an entire cached page or prepend older
            # history. Retain the live arrivals by ID across these changes.
            waiting = set(self._unseen.values())
            if arrival:
                waiting.add(arrival)
            self._unseen = {
                i: post["id"]
                for i, post in enumerate(rows)
                if post["id"] in waiting and counts_for(post, user)
            }

    def below(self, rows, index, key):
        # Ignore a stale delegate during a model replacement. Scrolling back
        # up must never restore a count that has already gone down.
        if 0 <= index < len(rows) and rows[index]["id"] == key:
            # Even a row excluded from the count can advance the timestamp
            # past replies delivered later in a thread snapshot.
            self._record(rows, index)
            if self._unseen and next(iter(self._unseen)) <= index:
                self._unseen = {i: pid for i, pid in self._unseen.items() if i > index}
        return len(self._unseen)
