"""Opt-in account snapshots and their pictures. The random key stays with the session in the wallet."""

import json
import os
import re
import stat
from collections import ChainMap, OrderedDict
from hashlib import sha256
from pathlib import Path
from threading import Lock

from .config import atomic, private_directory, read_regular, unlink_private
from .conversations import number
from .server_json import loads

IMAGE_LIMIT = 16 * 1024 * 1024
MEDIA_BYTES = 96 * 1024 * 1024
MEDIA_FILES = 400
CHAT_BYTES = 96 * 1024 * 1024
CHANNELS = 200
PAGE = 100
POSTS = 400
PEOPLE = 2000
KEPT_BYTES = 4 * 1024 * 1024
NAME_FIELDS = ("username", "nickname", "id", "first_name", "last_name", "last_picture_update")
_FILE_ID = re.compile(r"[A-Za-z0-9]{1,128}")
_VARIANTS = ("", "/preview", "/thumbnail", "/still")
_EMOJI = re.compile(r":([a-zA-Z0-9_+-]{1,64}):")
_ACCOUNT = re.compile(r"[0-9a-f]{64}")
_CACHE_FILE = re.compile(r"[0-9a-f]{64}\.(?:enc|[0-9a-f]{64}\.media)")


def _id(value):
    return isinstance(value, str) and _FILE_ID.fullmatch(value)


def _rows(items, limit=128):
    if isinstance(items, list):
        yield from (row for row in items[:limit] if isinstance(row, dict))


def _snapshot(recent, users, custom):
    """Keep only display names and picture versions. Participants in REST replies
    may be complete user objects with email, roles, time zone and status."""
    people, icons, posts = {}, {}, []

    def person(uid, fallback=None):
        if _id(uid) and uid not in people and len(people) < PEOPLE:
            user = users.get(uid) or fallback
            if user:
                people[uid] = {k: user[k] for k in NAME_FIELDS if k in user}

    def icon(ident):
        if _id(ident) and len(icons) < MEDIA_FILES:
            icons[ident] = None

    for post in reversed(recent):
        row = dict(post)
        person(row.get("user_id"))
        if row.get("participants"):
            participants = []
            for entry in _rows(row["participants"]):
                uid = entry.get("id")
                if _id(uid):
                    participants.append({"id": uid})
                    person(uid, entry)
            row["participants"] = participants
        meta = row.get("metadata") or {}
        for reaction in _rows(meta.get("reactions")):
            person(reaction.get("user_id"))
            icon(custom.get(str(reaction.get("emoji_name"))))
        for emoji in _rows(meta.get("emojis")):
            icon(emoji.get("id"))
        for match in _EMOJI.finditer(str(row.get("message") or "")[:65536]):
            icon(custom.get(match[1]))
        posts.append(row)
    return dict(posts=posts[::-1], people=people, icons=list(icons))


def ahead_pictures(snapshot, avatars=True):
    """Only authenticated, bounded preview routes. No arbitrary URLs or full attachments."""
    if avatars:
        for uid, person in snapshot["people"].items():
            if _id(uid):
                version = number(person.get("last_picture_update"))
                yield f"users/{uid}/image?_={version}"
    for row in reversed(snapshot["posts"]):
        for file in _rows((row.get("metadata") or {}).get("files"), 32):
            mime = str(file.get("mime_type") or "").lower().split(";")[0]
            if (
                _id(file.get("id"))
                and file.get("has_preview_image") is True
                and mime.startswith(("image/", "video/"))
                and mime != "image/gif"
                and not str(file.get("name") or "").lower().endswith(".gif")
            ):
                yield f"files/{file['id']}/preview"
    for ident in snapshot["icons"]:
        if _id(ident):
            yield f"emoji/{ident}/image"


def _digest(text):
    return sha256(text.encode()).hexdigest()


class History:
    # Only picture writes run off the Qt thread. Serialize their final commit
    # with invalidation and wipe, including when a new History replaces this one.
    _commit = Lock()

    def __init__(self, base, user, key):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        secret = bytes.fromhex(key)
        if len(secret) != 32:
            raise ValueError("Invalid history key.")
        self.cipher = AESGCM(secret)
        self.base, self.user = base, user
        self.directory = self.folder(base) / _digest(user)
        self._pending = {}
        self._pictures = OrderedDict()
        self._names = None

    @staticmethod
    def folder(base):
        return (
            Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
            / "matty-plasma"
            / _digest(base)
        )

    @classmethod
    def wipe(cls, base):
        import shutil

        directory = cls.folder(base)
        with cls._commit:
            try:
                private_directory(directory, levels=2)
            except FileNotFoundError:
                return
            shutil.rmtree(directory)

    @classmethod
    def clear_outboxes(cls, base):
        directory = cls.folder(base)
        with cls._commit:
            try:
                private_directory(directory, levels=2)
            except FileNotFoundError:
                return
            for account in directory.iterdir():
                if _ACCOUNT.fullmatch(account.name):
                    unlink_private(account / "pending.posts", levels=3)

    def path(self, channel):
        return self.directory / (_digest(channel) + ".enc")

    def _ensure_directory(self):
        private_directory(self.directory, levels=3, create=True)

    def _entries(self, pattern):
        for path in self.directory.glob(pattern):
            if _CACHE_FILE.fullmatch(path.name):
                yield path

    def _kept(self, kind):
        if kind not in ("people", "boards", "banners"):
            raise ValueError("Invalid cache kind")
        context = b"\xffkept1" + json.dumps([self.base, self.user, kind]).encode()
        return self.directory / (kind + ".kept"), context

    def read_kept(self, kind):
        try:
            data = json.loads(self._read(*self._kept(kind), KEPT_BYTES))
            return data if isinstance(data, dict) else {}
        except (ValueError, RecursionError):
            return {}

    def keep(self, kind, value):
        path, context = self._kept(kind)
        try:
            data = json.dumps(value, separators=(",", ":")).encode() if value else b""
            if not data or len(data) > KEPT_BYTES:
                unlink_private(path, levels=3)
                return
            self._ensure_directory()
            atomic(path, self._seal(data, context), lasting=False)
        except (OSError, ValueError, RecursionError):
            # A missing optional index must not interrupt chat.
            pass

    def names(self):
        if self._names is None:
            self._names = self.read_kept("people")
        return self._names

    def note_people(self, rows):
        """Only names and image revisions. Never persist full REST user objects."""
        names = self.names()
        changed = False
        for user in rows:
            uid = user.get("id")
            if _id(uid) and user.get("username"):
                name = {k: user[k] for k in NAME_FIELDS if k in user}
                if names.get(uid) != name:
                    names.pop(uid, None)
                    names[uid] = name
                    changed = True
        if len(names) > PEOPLE:
            self._names = dict(list(names.items())[-PEOPLE:])
        return changed

    def watch(self, channel):
        """Return a check for edits or removals received while a page is in flight."""
        scope = _digest(channel)
        marker = self._pending.setdefault(scope, object())
        return lambda: self._pending.get(scope) is marker

    def changed(self, channel):
        self._pending.pop(_digest(channel), None)

    def _seal(self, data, context):
        nonce = os.urandom(12)
        return nonce + self.cipher.encrypt(nonce, data, context)

    def _read(self, path, context, limit):
        from cryptography.exceptions import InvalidTag

        try:
            buf = read_regular(path, limit + 28, private_levels=3)
            if len(buf) >= 28:
                return self.cipher.decrypt(buf[:12], buf[12:], context)
        except (InvalidTag, ValueError, OSError):
            pass
        return b""

    def _track(self, scope, snapshot):
        # A channel is verified again on open. Bound the in-memory lookup
        # index separately from the account's encrypted disk budget.
        index = set(self._references(snapshot))
        self._pictures[scope] = index
        self._pictures.move_to_end(scope)
        if len(self._pictures) > 32:
            self._pictures.popitem(last=False)
        return index

    def _references(self, snapshot):
        """Only authenticated Mattermost images in a retained post can have a disk entry."""
        for key in ahead_pictures(snapshot):
            if not key.startswith("files/"):
                yield _digest(key)
        referenced = set()
        for post in reversed(snapshot["posts"]):
            meta = post.get("metadata")
            meta = meta if isinstance(meta, dict) else {}
            files, attached = meta.get("files"), post.get("file_ids")
            # Bound work independently of the size of the JSON envelope.
            ids = attached[:32] if isinstance(attached, list) else []
            if isinstance(files, list):
                ids.extend(f.get("id") for f in files[:32] if isinstance(f, dict))
            text = post.get("message") or ""
            if isinstance(text, str) and "/api/v4/files/" in text:
                from .formatting import inline_gifs

                for gif in inline_gifs(text, meta):
                    site, sep, key = gif["source"].partition("/api/v4/files/")
                    if sep and site in ("", self.base):
                        ids.append(key)
            for fid in ids:
                if _id(fid) and fid not in referenced:
                    referenced.add(fid)
                    for suffix in _VARIANTS:
                        yield _digest("files/" + fid + suffix)
                    if len(referenced) >= MEDIA_FILES:
                        return

    def _context(self, channel):
        return b"\xffchat2" + json.dumps([self.base, self.user, channel]).encode()

    def get(self, channel, *, collapsed=None):
        path = self.path(channel)
        self._pictures.pop(path.stem, None)
        data = self._read(path, self._context(channel), 8 * 1024 * 1024)
        if not data:
            return {}
        try:
            snapshot = loads(data)
            if collapsed is not None and snapshot["collapsed"] != collapsed:
                return {}
            # A change-only sync cannot fill in older messages missing from
            # a previous release's shorter initial page. Keep those rows
            # visible but request the full new window on the next refresh.
            if len(snapshot["posts"]) < PAGE and snapshot.get("page_size") != PAGE:
                snapshot["watermark"] = 0
            # Names may have arrived after the timeline was written. Consult
            # only the people involved in this conversation.
            people = snapshot["people"]
            names = self.names()
            if names:
                for post in reversed(snapshot["posts"]):
                    ids = [post.get("user_id")]
                    ids.extend(p.get("id") for p in _rows(post.get("participants")))
                    reactions = (post.get("metadata") or {}).get("reactions")
                    ids.extend(r.get("user_id") for r in _rows(reactions))
                    for uid in ids:
                        if uid in names and (uid in people or len(people) < PEOPLE):
                            people[uid] = names[uid]
            self._track(path.stem, snapshot)
            return snapshot
        except (ValueError, KeyError, TypeError, AttributeError):
            return {}

    def _discard(self, path):
        self._pending.pop(path.stem, None)
        self._pictures.pop(path.stem, None)
        try:
            private_directory(self.directory, levels=3)
        except FileNotFoundError:
            return
        path.unlink(missing_ok=True)
        for file in self._entries(path.stem + ".*.media"):
            file.unlink(missing_ok=True)

    def remove(self, channel, deleted=None):
        """Invalidate a conversation or remove just a deleted post and its replies."""
        if deleted:
            self.changed(channel)
            snapshot = self.get(channel)
            posts = snapshot.get("posts", [])
            left = [p for p in posts if p.get("id") != deleted and p.get("root_id") != deleted]
            if left:
                if len(left) != len(posts):
                    self.put(
                        channel,
                        left,
                        snapshot["people"],
                        collapsed=snapshot["collapsed"],
                        watermark=snapshot["watermark"],
                        gap=snapshot.get("gap"),
                    )
                return
        with self._commit:
            self._discard(self.path(channel))

    def put(self, channel, posts, users, *, collapsed=False, watermark=0, gap=None, custom=None):
        """Keep the newest posts. After the time of a gap some may be missing."""
        eligible = (
            p
            for p in posts
            if not p.get("delete_at")
            and p.get("type") != "system_ephemeral"
            and not p.get("localOnly")
            and not (collapsed and p.get("root_id"))
            and p.get("channel_id", channel) == channel
        )
        recent = sorted(eligible, key=lambda p: p["create_at"])[-POSTS:]
        snapshot = _snapshot(recent, ChainMap(users, self.names()), custom or {})
        snapshot.update(collapsed=collapsed, watermark=number(watermark), gap=gap, page_size=PAGE)
        data = json.dumps(snapshot, separators=(",", ":")).encode()
        if len(data) > 7 * 1024 * 1024:
            self.remove(channel)
            return
        self._ensure_directory()
        path = self.path(channel)
        try:
            atomic(path, self._seal(data, self._context(channel)), lasting=False)
        except OSError:
            # A failed rewrite must not leave the old copy of a deleted post available.
            self.remove(channel)
            raise
        with self._commit:
            allowed = self._track(path.stem, snapshot)
            for file in self._entries(path.stem + ".*.media"):
                if file.name.split(".")[1] not in allowed:
                    file.unlink(missing_ok=True)
            channels = sorted(
                ((f.lstat(), f) for f in self._entries("*.enc")),
                key=lambda entry: entry[0].st_mtime_ns,
                reverse=True,
            )
            total = 0
            for index, (info, file) in enumerate(channels):
                total += info.st_size
                if index >= CHANNELS or total > CHAT_BYTES:
                    self._discard(file)
        return snapshot

    def needs_media(self, channel, key):
        picture = self._picture(channel, key)
        if not picture:
            return False
        try:
            return not stat.S_ISREG(picture[0].lstat().st_mode)
        except OSError:
            return True

    def _picture(self, channel, key):
        scope, name = _digest(channel), _digest(key)
        if name not in self._pictures.get(scope, ()):
            return None
        try:
            private_directory(self.directory, levels=3)
            if not stat.S_ISREG(self.path(channel).lstat().st_mode):
                return None
        except OSError:
            return None
        self._pictures.move_to_end(scope)
        # Bind the origin, account, channel and exact variant. No UTF-8 snapshot
        # channel ID can start with this prefix, even if a server chooses the ID.
        context = b"\xffmedia" + json.dumps([self.base, self.user, channel, key]).encode()
        return self.directory / f"{scope}.{name}.media", context

    def get_media(self, channel, key):
        picture = self._picture(channel, key)
        return self._read(*picture, IMAGE_LIMIT) if picture else b""

    def put_media(self, channel, key, data, submit=None):
        if not data or len(data) > IMAGE_LIMIT or len(data) + 28 > MEDIA_BYTES:
            return
        picture = self._picture(channel, key)
        if not picture:
            return
        path, context = picture
        snapshot = self.path(channel)
        try:
            original = snapshot.lstat()
        except OSError:
            return

        def write():
            try:
                sealed = self._seal(data, context)
                with self._commit:
                    # A queued job is only for this exact atomic snapshot. A
                    # deletion, rewrite or disable/re-enable must win the race.
                    private_directory(self.directory, levels=3)
                    current = snapshot.lstat()
                    if (
                        not os.path.samestat(original, current)
                        or current.st_ctime_ns != original.st_ctime_ns
                    ):
                        return
                    self._reserve(path, len(sealed))
                    atomic(path, sealed, lasting=False)
            except OSError:
                # Media is optional even when the message cache remains usable.
                pass

        if submit:
            submit(write, len(data))
        else:
            write()

    def _reserve(self, path, total):
        files = sorted(
            ((f.lstat(), f) for f in self._entries("*.media") if f != path),
            key=lambda entry: entry[0].st_mtime_ns,
            reverse=True,
        )
        for count, (info, file) in enumerate(files, start=2):
            total += info.st_size
            if count > MEDIA_FILES or total > MEDIA_BYTES:
                file.unlink(missing_ok=True)
