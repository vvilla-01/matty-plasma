"""Colors, fonts and icons of the desktop, for an application that cannot read its settings files.

The files helper sends a copy of the few groups that matter. KDE's libraries
find it through XDG_CONFIG_DIRS, as they would find the files of the desktop.
"""

import os
import re
from pathlib import Path

from .config import atomic
from .files import desktop_files

_NAME = re.compile(r"(?:kdedefaults/)?[a-z]+")


def folder():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "matty-plasma/desktop"


def write(settings):
    """Replace the copy. Files that are gone from the desktop must also go here."""
    root = folder()
    for place in (root, root / "kdedefaults"):
        place.mkdir(mode=0o700, parents=True, exist_ok=True)
        for old in place.iterdir():
            if old.is_file() and str(old.relative_to(root)) not in settings:
                old.unlink()
    for name, text in settings.items():
        if _NAME.fullmatch(name):
            atomic(root / name, text.encode())


def prepare():
    """Before the application starts. System-wide defaults stay behind the copy."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    system = [
        path
        for path in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":")
        if path and not Path(path).is_relative_to(config)
    ]
    write(desktop_files.desktop())
    root = folder()
    os.environ["XDG_CONFIG_DIRS"] = ":".join(
        [str(root), str(root / "kdedefaults"), *(system or ["/etc/xdg"])]
    )


def follow():
    """Apply later changes. The signal of the desktop itself comes before the new copy."""

    def changed(settings):
        from PySide6.QtDBus import QDBusConnection, QDBusMessage

        try:
            write(settings)
        except OSError:
            return
        bus = QDBusConnection.sessionBus()
        for kind in range(4):  # Colors, fonts, widget style and other settings.
            signal = QDBusMessage.createSignal(
                "/KGlobalSettings", "org.kde.KGlobalSettings", "notifyChange"
            )
            signal.setArguments([kind, 0])
            bus.send(signal)

    desktop_files.changed = changed
