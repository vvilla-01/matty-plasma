"""Receive a single RFC 8291 aes128gcm Web Push record using the platform crypto library."""

import base64
import os
import re

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def decode(value, length):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", value):
        raise ValueError
    data = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    if len(data) != length or encode(data) != value:
        raise ValueError
    return data


def public_key(data):
    if len(data) != 65 or data[0] != 4:
        raise ValueError
    return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), data)


def new_keys():
    key = ec.generate_private_key(ec.SECP256R1())
    point = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return dict(
        p256dh=encode(point),
        private=encode(key.private_numbers().private_value.to_bytes(32, "big")),
        auth=encode(os.urandom(16)),
    )


def open_record(keys, data):
    if not (
        103 <= len(data) <= 4096 and data[20] == 65 and int.from_bytes(data[16:20], "big") > len(data) - 86
    ):
        raise ValueError
    server = data[21:86]
    private = ec.derive_private_key(int.from_bytes(decode(keys["private"], 32), "big"), ec.SECP256R1())
    shared = private.exchange(ec.ECDH(), public_key(server))
    info = b"WebPush: info\x00" + decode(keys["p256dh"], 65) + server
    material = HKDF(hashes.SHA256(), 32, decode(keys["auth"], 16), info).derive(shared)

    def content(name, size):
        return HKDF(hashes.SHA256(), size, data[:16], b"Content-Encoding: " + name + b"\x00").derive(
            material
        )

    clear = (
        AESGCM(content(b"aes128gcm", 16)).decrypt(content(b"nonce", 12), data[86:], None).rstrip(b"\x00")
    )
    if not clear.endswith(b"\x02"):
        raise ValueError
    return clear[:-1]
