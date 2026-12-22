"""Prove a signed release, on this computer's own key, to Matty Plugin 4.9+.

The proof shows which computer is asking and which release it was installed
from. It does not show what this computer runs. See docs/verification.md.
"""

import base64
import hashlib
import ipaddress
import re

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from PySide6.QtCore import QUrl

from . import policy, webpush

HEADER = "matty-desktop-check 1"
MODES = ("approved", "signed")
REASON_LIMIT = 600


def wanted(app, version, *, again=False):
    """Prove only to a server that accepts computers and has no current verdict for this version."""
    if (
        not isinstance(app, dict)
        or app.get("desktop") not in MODES
        or app.get("check") not in ("report", "require")
        or policy.denial(app) == "app_outdated"
    ):
        return False
    state = app.get("state", "none")
    if state == "verified":
        return app.get("version") != version
    return state == "none" or (again and state == "unverified")


def origin(site):
    """The server address in the one spelling both ends sign."""
    url = QUrl(site)
    scheme = url.scheme().lower()
    host = url.host(QUrl.ComponentFormattingOption.FullyEncoded).lower()
    if scheme not in ("https", "http") or not host:
        raise ValueError("Unsupported server address")
    try:
        address = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        pass
    else:
        mapped = getattr(address, "ipv4_mapped", None)
        host = str(mapped or address)
        if ":" in host:
            host = f"[{host}]"
    port = url.port()
    if port in (-1, {"https": 443, "http": 80}[scheme]):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def message(site, uid, challenge, manifest):
    """The exact text this computer's key signs."""
    digest = hashlib.sha256(manifest).hexdigest()
    return "\n".join((HEADER, origin(site), uid, challenge, digest)).encode()


def challenge(data):
    """The server's challenge exactly as sent, or nothing."""
    value = data.get("challenge") if isinstance(data, dict) else None
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9+/_=-]{16,128}", value):
        return value
    return ""


def new_key():
    return ec.generate_private_key(ec.SECP256R1())


def pack(key):
    return webpush.encode(key.private_numbers().private_value.to_bytes(32, "big"))


def unpack(value):
    return ec.derive_private_key(int.from_bytes(webpush.decode(value, 32), "big"), ec.SECP256R1())


def public(key):
    return key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def fingerprint(key):
    """What an administrator approves, written as the server writes it."""
    return hashlib.sha256(public(key)).digest().hex(":").upper()


def body(key, site, uid, word, release):
    """POST /app/attest. `release` holds the installed manifest and both raw signatures."""
    signature = key.sign(message(site, uid, word, release["manifest"]), ec.ECDSA(hashes.SHA256()))

    def text(data):
        return base64.b64encode(data).decode("ascii")

    return {
        "challenge": word,
        "origin": origin(site),
        "desktop": {
            "manifest": release["manifest"].decode("ascii"),
            "rsa": text(release["rsa"]),
            "mldsa87": text(release["mldsa87"]),
            "key": text(public(key)),
            "signature": text(signature),
        },
    }


def wallet_name(site, uid):
    return f"{site}#computer:{uid}"


def computer_key(wallet, site, uid):
    """One key for this server and account, made on first use. A new key is a new computer."""
    name = wallet_name(site, uid)
    saved = wallet.get(name)
    if saved:
        # An unreadable key is an error, not a reason to become another computer.
        return unpack(saved["private"])
    key = new_key()
    wallet.save(name, {"private": pack(key)})
    return key


def reason(app):
    """The server's sentence, as plain bounded text. It is always shown as the server's own words."""
    text = app.get("reason") if isinstance(app, dict) else None
    if not isinstance(text, str):
        return ""
    return " ".join("".join(c if c.isprintable() else " " for c in text[:REASON_LIMIT]).split())
