"""Opt-in account snapshots and their pictures. The random key stays with the session in the wallet."""

import json
import os
import re
from hashlib import sha256
from pathlib import Path
from threading import Lock

from .config import atomic

IMAGE_LIMIT = 16 * 1024 * 1024
MEDIA_BYTES = 96 * 1024 * 1024
MEDIA_FILES = 400
CHANNELS = 40
_FILE_ID = re.compile(r"[A-Za-z0-9]{1,128}")
_VARIANTS = ("", "/preview", "/thumbnail", "/still")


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
        self._pictures = {}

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
            if directory.is_dir():
                shutil.rmtree(directory)

    def path(self, channel):
        return self.directory / (_digest(channel) + ".enc")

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
            size = path.stat().st_size
            if not 28 <= size <= limit + 28:
                return b""
            with path.open("rb") as stream:
                buf = stream.read(size + 1)
            if len(buf) == size:
                return self.cipher.decrypt(buf[:12], buf[12:], context)
        except (InvalidTag, ValueError, OSError):
            pass
        return b""

    def _references(self, posts):
        """Only authenticated Mattermost files in a retained post can have a disk entry."""
        for post in posts:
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
                if isinstance(fid, str) and _FILE_ID.fullmatch(fid):
                    for suffix in _VARIANTS:
                        yield _digest("files/" + fid + suffix)

    def get(self, channel):
        path = self.path(channel)
        self._pictures.pop(path.stem, None)
        data = self._read(path, channel.encode(), 8 * 1024 * 1024)
        if not data:
            return {}
        try:
            snapshot = json.loads(data)
            self._pictures[path.stem] = set(self._references(snapshot["posts"]))
            return snapshot
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return {}

    def _discard(self, path):
        self._pending.pop(path.stem, None)
        self._pictures.pop(path.stem, None)
        path.unlink(missing_ok=True)
        for file in self.directory.glob(path.stem + ".*.media"):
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
                    self.put(channel, left, snapshot.get("people", {}))
                return
        with self._commit:
            self._discard(self.path(channel))

    def put(self, channel, posts, users):
        eligible = (
            p
            for p in posts
            if not p.get("delete_at")
            and p.get("type") != "system_ephemeral"
            and p.get("channel_id", channel) == channel
        )
        recent = sorted(eligible, key=lambda p: p["create_at"])[-60:]
        public = {
            p["user_id"]: {
                k: v
                for k, v in users.get(p["user_id"], {}).items()
                if k in ("username", "nickname", "id", "first_name", "last_name", "last_picture_update")
            }
            for p in recent
        }
        data = json.dumps({"posts": recent, "people": public}).encode()
        if len(data) > 7 * 1024 * 1024:
            self.remove(channel)
            return
        # mkdir(parents=True) only applies mode to its final component.
        # Both the site and user directories must be private.
        self.directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.directory.mkdir(mode=0o700, exist_ok=True)
        path = self.path(channel)
        allowed = set(self._references(recent))
        try:
            atomic(path, self._seal(data, channel.encode()))
        except OSError:
            # A failed rewrite must not leave the old copy of a deleted post available.
            self.remove(channel)
            raise
        with self._commit:
            self._pictures[path.stem] = allowed
            for file in self.directory.glob(path.stem + ".*.media"):
                if file.name.split(".")[1] not in allowed:
                    file.unlink(missing_ok=True)
            channels = sorted(
                self.directory.glob("*.enc"), key=lambda f: f.stat().st_mtime_ns, reverse=True
            )
            for file in channels[CHANNELS:]:
                self._discard(file)

    def _picture(self, channel, key):
        scope, name = _digest(channel), _digest(key)
        if name not in self._pictures.get(scope, ()) or not self.path(channel).is_file():
            return None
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
            original = snapshot.stat()
        except OSError:
            return

        def write():
            try:
                sealed = self._seal(data, context)
                with self._commit:
                    # A queued job is only for this exact atomic snapshot. A
                    # deletion, rewrite or disable/re-enable must win the race.
                    current = snapshot.stat()
                    if (
                        not os.path.samestat(original, current)
                        or current.st_ctime_ns != original.st_ctime_ns
                    ):
                        return
                    self._reserve(path, len(sealed))
                    atomic(path, sealed)
            except OSError:
                # Media is optional even when the message cache remains usable.
                pass

        if submit:
            submit(write, len(data))
        else:
            write()

    def _reserve(self, path, total):
        files = sorted(
            ((f.stat(), f) for f in self.directory.glob("*.media") if f != path),
            key=lambda entry: entry[0].st_mtime_ns,
            reverse=True,
        )
        for count, (info, file) in enumerate(files, start=2):
            total += info.st_size
            if count > MEDIA_FILES or total > MEDIA_BYTES:
                file.unlink(missing_ok=True)
