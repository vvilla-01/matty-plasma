"""Small opt-in, per-account snapshot. The random key lives with the session in the wallet."""

import json
import os
from hashlib import sha256
from pathlib import Path

from .config import atomic


class History:
    def __init__(self, base, user, key):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        self.cipher = AESGCM(bytes.fromhex(key))
        self.directory = self.folder(base) / sha256(user.encode()).hexdigest()
        self.pending = {}

    @staticmethod
    def folder(base):
        return (
            Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
            / "matty-plasma"
            / sha256(base.encode()).hexdigest()
        )

    @classmethod
    def wipe(cls, base):
        import shutil

        directory = cls.folder(base)
        if directory.is_dir():
            shutil.rmtree(directory)

    def path(self, channel):
        return self.directory / (sha256(channel.encode()).hexdigest() + ".enc")

    def get(self, channel):
        from cryptography.exceptions import InvalidTag

        try:
            path = self.path(channel)
            if path.stat().st_size > 8 * 1024 * 1024:
                return {}
            buf = path.read_bytes()
            return json.loads(self.cipher.decrypt(buf[:12], buf[12:], channel.encode()))
        except (InvalidTag, ValueError, OSError):
            return {}

    def put(self, channel, posts, users):
        recent = sorted(posts, key=lambda p: p["create_at"])[-60:]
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
            return
        # mkdir(parents=True) only applies mode to its final component.
        # Both the site and user directories must be private.
        self.directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.directory.mkdir(mode=0o700, exist_ok=True)
        nonce = os.urandom(12)
        atomic(self.path(channel), nonce + self.cipher.encrypt(nonce, data, channel.encode()))
        for file in sorted(self.directory.glob("*.enc"), key=lambda f: f.stat().st_mtime, reverse=True)[
            40:
        ]:
            file.unlink(missing_ok=True)
