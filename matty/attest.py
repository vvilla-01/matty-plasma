"""Prove a signed release, on this computer's own key, to Matty Plugin 4.9+.

The proof shows which computer is asking and which release it was installed
from. It does not show what this computer runs. See docs/verification.md.
"""

import base64
import hashlib
import ipaddress
import re

from PySide6.QtCore import QUrl

from . import policy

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


def earns(app):
    """Whether a proof is worth sending for the achievement for the official app alone.

    Only where the server accepts no computer: anywhere else the proof above earns it as well.
    """
    return (
        isinstance(app, dict)
        and app.get("earn") == "plasma"
        and app.get("check") in ("report", "require")
        and app.get("desktop") not in MODES
        and policy.denial(app) != "app_outdated"
    )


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


def challenge(data):
    """The server's challenge exactly as sent, or nothing."""
    value = data.get("challenge") if isinstance(data, dict) else None
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9+/_=-]{16,128}", value):
        return value
    return ""


def body(key, site, uid, word, release):
    """POST /app/attest. `release` holds the installed manifest and both raw signatures."""
    address = origin(site)
    signature = key.sign(address, uid, word, hashlib.sha256(release["manifest"]).hexdigest())

    def text(data):
        return base64.b64encode(data).decode("ascii")

    return {
        "challenge": word,
        "origin": address,
        "desktop": {
            "manifest": release["manifest"].decode("ascii"),
            "rsa": text(release["rsa"]),
            "mldsa87": text(release["mldsa87"]),
            "key": text(key.public),
            "signature": text(signature),
        },
    }


def reason(app):
    """The server's sentence, as plain bounded text. It is always shown as the server's own words."""
    text = app.get("reason") if isinstance(app, dict) else None
    if not isinstance(text, str):
        return ""
    return " ".join("".join(c if c.isprintable() else " " for c in text[:REASON_LIMIT]).split())
