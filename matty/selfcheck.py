"""Verify the installed Plasma payload against Matty's two release pins, offline."""

import base64
import hashlib
import os
import re
import stat
import subprocess
from contextlib import contextmanager
from pathlib import Path

from . import __version__
from .release import DIGESTS, PINS, _verify

_APP = "usr/share/matty-plasma"
_PROGRAMS = (
    "usr/bin/matty-plasma",
    "usr/libexec/matty-plasma-sso",
    "usr/libexec/matty-plasma-bus",
    "usr/libexec/matty-plasma-encode",
    "usr/libexec/matty-plasma-files",
    "usr/libexec/matty-plasma-live",
    "usr/libexec/matty-plasma-media",
    "usr/libexec/matty-plasma-qubes",
    "usr/libexec/matty-plasma-sound",
    "usr/libexec/matty-plasma-vacuumtube",
    "usr/libexec/matty-plasma-voice",
    "usr/libexec/matty-plasma-wallet",
)
_REQUIRED = {
    "matty/__init__.py",
    "matty/__main__.py",
    "matty/selfcheck.py",
    "matty/release.py",
    "matty/pins/matty-rsa.pem",
    "matty/pins/matty-mldsa87.pem",
    "tools/sso.py",
}
_MANIFEST_LIMIT = 1024**2
_DIR_FLAGS = os.O_DIRECTORY | os.O_NOFOLLOW


@contextmanager
def _directory(parent, path, *, listing=False):
    """Open one component at a time so intermediate links are refused too."""
    fd = os.dup(parent)
    try:
        parts = path.split("/")
        for index, name in enumerate(parts):
            mode = os.O_RDONLY if listing and index == len(parts) - 1 else os.O_PATH
            child = os.open(name, _DIR_FLAGS | mode, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _read(parent, name, limit):
    if not stat.S_ISREG(os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode):
        raise ValueError("Unexpected file type")
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError("Unexpected file type or size")
        data = file.read(info.st_size + 1)
        if len(data) != info.st_size:
            raise ValueError("File size changed during verification")
        return data


def _manifest(root):
    """Rebuild the only acceptable manifest. Never open a path from a signed document."""
    records = {}
    remaining = 128 * 1024**2
    entries = 0

    def add(parent, name, path):
        nonlocal remaining
        data = _read(parent, name, min(remaining, 32 * 1024**2))
        remaining -= len(data)
        records[path] = f"{hashlib.sha256(data).hexdigest()} {len(data)} {path}\n"

    def walk(parent, prefix):
        nonlocal entries
        with os.scandir(parent) as listing:
            for entry in listing:
                entries += 1
                path = f"{prefix}/{entry.name}"
                if entries > 10_000 or len(path) > 512 or path.count("/") > 16:
                    raise ValueError("Plasma payload exceeds release limits")
                if not re.fullmatch(r"[a-zA-Z0-9._-]+", entry.name):
                    raise ValueError("Unexpected filename")
                if path == _APP + "/release":
                    if not entry.is_dir(follow_symlinks=False):
                        raise ValueError("Unexpected release directory")
                    continue
                if entry.is_dir(follow_symlinks=False):
                    with _directory(parent, entry.name, listing=True) as child:
                        walk(child, path)
                else:
                    add(parent, entry.name, path)

    for path in _PROGRAMS:
        folder, name = path.rsplit("/", 1)
        with _directory(root, folder) as parent:
            add(parent, name, path)
    with _directory(root, _APP, listing=True) as app:
        walk(app, _APP)
    if any(f"{_APP}/{name}" not in records for name in _REQUIRED):
        raise ValueError("Incomplete Plasma payload")
    header = (
        "matty-release-manifest 1\nproduct ceo.villa.matty\nkind plasma\n"
        f"version {__version__}\nplatform linux-noarch\nfiles {len(records)}\n"
    )
    manifest = (header + "".join(records[path] for path in sorted(records))).encode("ascii")
    if len(manifest) > _MANIFEST_LIMIT:
        raise ValueError("Plasma manifest too large")
    return manifest


def generate_manifest(root: Path) -> bytes:
    """Generate the bytes to sign from an extracted unsigned Plasma RPM."""
    fd = os.open(root, _DIR_FLAGS | os.O_PATH)
    try:
        return _manifest(fd)
    finally:
        os.close(fd)


def _check(root):
    """The verdict, its explanation and, only for a verified payload, the signed release."""
    with _directory(root, _APP) as app:
        try:
            os.stat("release", dir_fd=app, follow_symlinks=False)
        except FileNotFoundError:
            return "unsigned", "This build has no Plasma release signatures.", None
        with _directory(app, "release", listing=True) as release:
            expected = {"manifest.txt", "manifest.rsa.sig", "manifest.mldsa87.sig"}
            with os.scandir(release) as listing:
                for entry in listing:
                    if entry.name not in expected:
                        return "failed", "Unexpected files in the release directory.", None
                    expected.remove(entry.name)
            if expected:
                return "failed", "The release manifest or a signature is missing.", None
            manifest = _read(release, "manifest.txt", _MANIFEST_LIMIT)
            doc = {
                alg: base64.b64encode(_read(release, f"manifest.{alg}.sig", size))
                for alg, size in (("rsa", 512), ("mldsa87", 4627))
            }
    # Check every local path, including the pins, before opening the certificates.
    # The supplied manifest remains opaque. It never controls the filesystem walk.
    if manifest != _manifest(root):
        return "failed", "Installed Plasma files differ from the signed release.", None
    if not _verify(doc, manifest, PINS, DIGESTS):
        return "failed", "Plasma release signatures could not be verified.", None
    release = {"manifest": manifest, **{alg: base64.b64decode(text) for alg, text in doc.items()}}
    return "verified", "App files, launcher and helpers match the signed release.", release


def _payload(root):
    try:
        fd = os.open(root, _DIR_FLAGS | os.O_PATH)
        try:
            return _check(fd)
        finally:
            os.close(fd)
    except (ValueError, FileNotFoundError, NotADirectoryError):
        return "failed", "Missing or unexpected Plasma release files.", None
    except (OSError, subprocess.SubprocessError):
        return "unavailable", "Could not read the app files or run the signature check.", None


def check_payload(root: Path) -> tuple[str, str]:
    return _payload(root)[:2]


def installed_release():
    """This copy's verdict and, when it is a verified system install, its release for a server."""
    # A checkout or user install must never borrow a system copy's verification.
    if Path(__file__) != Path("/") / _APP / "matty/selfcheck.py":
        return "unsigned", "This copy is running outside the system RPM location.", None
    return _payload(Path("/"))


def check_local() -> tuple[str, str]:
    return installed_release()[:2]
