"""KDE shell selection and launcher identity shared by the GUI and packaging tests."""

import os
import re
from pathlib import Path

APP_ID = "ceo.villa.MattyPlasma"


def bigscreen_mode(mode, environ=None):
    """Use the current login session. Plasma and Bigscreen both advertise KDE."""
    if mode != "Auto":
        return mode == "Bigscreen"
    env = os.environ if environ is None else environ
    # plasma-bigscreen-common-env sets both of these in Fedora's TV session.
    for key in ("PLASMA_PLATFORM", "QT_FILE_SELECTORS"):
        if "mediacenter" in re.split(r"[:,;\s]+", env.get(key, "").casefold()):
            return True
    for key in ("PLASMA_DEFAULT_SHELL", "DESKTOP_SESSION", "XDG_SESSION_DESKTOP", "XDG_CURRENT_DESKTOP"):
        # Allow full paths, reverse-domain shell packages and colon-separated desktops.
        if "bigscreen" in re.split(r"[^a-z0-9]+", env.get(key, "").casefold()):
            return True
    return False


def application_icon():
    """Give Wayland both a theme icon name and an installed icon of the same name."""
    from PySide6.QtGui import QIcon

    return QIcon.fromTheme(APP_ID, QIcon(str(Path(__file__).with_name("matty.svg"))))
