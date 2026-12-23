"""The key that proves this computer to one server and account. See docs/verification.md.

The packaged application never holds a saved key. The wallet helper makes it,
gives out the public half and signs one kind of text with it. This module is
part of that helper, so it needs neither Qt nor the network.
"""

import hashlib
import json
import re

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from . import webpush

HEADER = "matty-desktop-check 1"
MARK = "#computer:"


def entry(site, uid):
    return f"{site}{MARK}{uid}"


def message(origin, uid, challenge, digest):
    """The exact text a key signs. `digest` is the SHA-256 of the installed manifest."""
    for text, form in (
        (origin, r"https?://[a-z0-9._:\[\]-]{1,300}"),
        (uid, r"[A-Za-z0-9_-]{1,100}"),
        (challenge, r"[A-Za-z0-9+/_=-]{16,128}"),
        (digest, r"[0-9a-f]{64}"),
    ):
        if not isinstance(text, str) or not re.fullmatch(form, text):
            raise ValueError
    return "\n".join((HEADER, origin, uid, challenge, digest)).encode()


def fingerprint(public):
    """What an administrator approves, written as the server writes it."""
    return hashlib.sha256(public).digest().hex(":").upper()


class Key:
    def __init__(self, private=None):
        self._private = private or ec.generate_private_key(ec.SECP256R1())
        self.public = self._private.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )

    @classmethod
    def unpack(cls, text):
        number = int.from_bytes(webpush.decode(json.loads(text)["private"], 32), "big")
        return cls(ec.derive_private_key(number, ec.SECP256R1()))

    def pack(self):
        number = self._private.private_numbers().private_value
        return json.dumps({"private": webpush.encode(number.to_bytes(32, "big"))})

    def sign(self, *parts):
        return self._private.sign(message(*parts), ec.ECDSA(hashes.SHA256()))


def saved(entries, name):
    """One key for this server and account, made on first use. A new key is a new computer."""
    text = entries.get(name)
    if text and text != "{}":
        # An unreadable key is an error, not a reason to become another computer.
        return Key.unpack(text)
    key = Key()
    entries.save(name, key.pack())
    return key
