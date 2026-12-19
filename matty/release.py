"""Verify the plugin's presented release using Matty's two pinned public certificates."""

import base64
import hashlib
import re
import ssl
import subprocess
import tempfile
from pathlib import Path

PINS = Path(__file__).with_name("pins")
DIGESTS = {
    "rsa": "e55250bea6690039b7849e33b049088ecbb998d9f20aaa8c7eb2dc5a4363273c",
    "mldsa87": "7578cb63b43ecc6fb127645154f522fb15d13a2608e459bcf42a7cd14186a949",
}


def _manifest_matches(text: str, version: str) -> bool:
    if len(text) > 1024**2 or not text.endswith("\n"):
        return False
    if not re.fullmatch(r"[ -~\n]+", text):
        return False
    lines = text[:-1].split("\n")
    if len(lines) < 7 or len(lines) > 10006:
        return False
    if lines[:4] != [
        "matty-release-manifest 1",
        "product ceo.villa.matty",
        "kind plugin",
        "version " + version,
    ]:
        return False
    number = r"(?:0|[1-9][0-9]{0,8})"
    if not re.fullmatch(rf"{number}\.{number}\.{number}", version):
        return False
    if not lines[4].startswith("platform ") or lines[5] != f"files {len(lines) - 6}":
        return False
    platforms = lines[4][9:].split(",")
    if platforms != sorted(set(platforms)) or any(
        not re.fullmatch(r"[a-z0-9]{1,16}-[a-z0-9]{1,16}", name) for name in platforms
    ):
        return False
    prev = ""
    for entry in lines[6:]:
        match = re.fullmatch(
            r"[0-9a-f]{64} (?:0|[1-9][0-9]{0,15}) ([A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*)", entry
        )
        if not match:
            return False
        path = match[1]
        parts = path.split("/")
        if path <= prev or parts[0] == "release" or "." in parts or ".." in parts:
            return False
        prev = path
    return True


def _verify(doc, manifest, pins, digests):
    with tempfile.TemporaryDirectory(prefix="matty-release-") as directory:
        path = Path(directory) / "manifest"
        path.write_bytes(manifest)
        for alg, size in (("rsa", 512), ("mldsa87", 4627)):
            cert = pins / f"matty-{alg}.pem"
            der = ssl.PEM_cert_to_DER_cert(cert.read_text(encoding="ascii"))
            if hashlib.sha256(der).hexdigest() != digests[alg]:
                return False
            signature = base64.b64decode(doc[alg], validate=True)
            if len(signature) != size:
                return False
            sig_path = path.with_suffix(".sig")
            sig_path.write_bytes(signature)
            opts = (
                [
                    "-digest",
                    "sha512",
                    "-pkeyopt",
                    "rsa_padding_mode:pss",
                    "-pkeyopt",
                    "rsa_pss_saltlen:64",
                    "-pkeyopt",
                    "rsa_mgf1_md:sha512",
                ]
                if alg == "rsa"
                else []
            )
            proc = subprocess.run(
                [
                    "/usr/bin/openssl",
                    "pkeyutl",
                    "-verify",
                    "-certin",
                    "-inkey",
                    cert,
                    "-rawin",
                    "-in",
                    path,
                    "-sigfile",
                    sig_path,
                    *opts,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
            )
            if proc.returncode:
                return False
    return True


def verify_release(doc: dict, version: str) -> str:
    """Verify signatures before parsing any field of the manifest."""
    if doc.get("state") == "unsigned" and not any(doc.get(x) for x in ("manifest", "rsa", "mldsa87")):
        return "Unsigned release"
    if doc.get("state") == "altered":
        return "The server reports changed plugin files"
    if doc.get("state") != "signed" or doc.get("version") != version:
        return "Release could not be verified"
    try:
        text = doc["manifest"]
        if not isinstance(text, str) or len(text) > 1024**2:
            return "Invalid release manifest"
        if not _verify(doc, text.encode(), PINS, DIGESTS):
            return "Release signature verification failed"
        if not _manifest_matches(text, version):
            return "Release manifest does not match this plugin"
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        return "Could not check the release signatures"
    return "Manifest verified with RSA and ML-DSA-87"
