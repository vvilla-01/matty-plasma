"""The server's system-wide notification, one text of its administrator above every page.

Mattermost keeps it in its public settings, and tells every client at once when it changes.
Matty Plugin has announcements of its own. These are posts, and have nothing to do with it.
"""

import hashlib
import re
from typing import NamedTuple

from PySide6.QtGui import QColor

from .config import atomic, read_regular, unlink_private
from .formatting import MAX_TEXT, one_line
from .reactions import account_key, site_key

# Mattermost's own colors, for one that says nothing.
COLOR, INK = "#f2a93b", "#333333"
READABLE = 3  # The least contrast that WCAG 2.1 accepts for large text and for symbols.


class Notice(NamedTuple):
    """What the server says about the bar. Without a text it is off."""

    text: str = ""
    line: str = ""
    color: str = ""
    ink: str = ""
    dismissable: bool = False
    mark: str = ""  # Of the exact text, also of what is too long to show.


OFF = Notice()


def _on(value):
    return str(value).strip().lower() == "true"


def notice(config):
    """The bar in a configuration, or None if that says nothing about it.

    Mattermost leaves these settings out for somebody who is not signed in.
    """
    if not isinstance(config, dict) or "EnableBanner" not in config:
        return None
    if not _on(config["EnableBanner"]):
        return OFF
    text = config.get("BannerText")
    if not isinstance(text, str):
        return None
    if not text.strip():
        return OFF
    color, ink = (
        value[:100] if isinstance(value := config.get(key), str) else ""
        for key in ("BannerColor", "BannerTextColor")
    )
    return Notice(
        text[: MAX_TEXT + 1],
        one_line(text),
        color,
        ink,
        _on(config.get("AllowBannerDismissal")),
        hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest(),
    )


class SystemWide:
    """The bar of one signed-in server, from answers that can overtake each other."""

    def __init__(self):
        self.notice = OFF
        self.spoken = False
        self._asked = self._heard = 0

    def ask(self):
        """Number a request for the configuration, for hear() to put its answer in order."""
        self._asked += 1
        return self._asked

    def hear(self, config, request=None):
        """Take in a configuration. False if it says nothing, or something older than is known.

        One that comes with a live event has no request. It is newer than any answer still on its way.
        """
        if request is not None and request < self._heard:
            return False
        found = notice(config)
        if found is None:
            return False
        self._heard = self.ask() if request is None else request
        if found.mark != self.notice.mark:
            self.spoken = False
        self.notice = found
        return True


class Dismissals:
    """The text that each account put away, as hashes in a small private file of its own.

    Not in the settings file: a released Matty refuses all of that, with its list of servers,
    for one entry that it does not know. Without saved sessions this lasts until Matty quits.
    """

    MOST = 256
    ENTRY = re.compile("([0-9a-f]{128}) ([0-9a-f]{64})")

    def __init__(self, config):
        self.config = config
        self._marks = {}
        if not self._saved:
            return
        try:
            data = read_regular(config.dismissed_file, 65536, private_levels=1)
        except (OSError, ValueError):
            return
        entries = map(self.ENTRY.fullmatch, data.decode("ascii", "replace").splitlines())
        self._marks.update(entry.groups() for entry in entries if entry)
        self._trim()

    @property
    def _saved(self):
        return not self.config.template and self.config.settings["remember"]

    def _trim(self):
        while len(self._marks) > self.MOST:
            del self._marks[next(iter(self._marks))]

    def holds(self, site, user, mark):
        return bool(mark) and self._marks.get(account_key(site, user)) == mark

    def put(self, site, user, mark):
        key = account_key(site, user)
        self._marks.pop(key, None)
        self._marks[key] = mark
        self._trim()
        self.save()

    def heard(self, site, user, mark):
        """Forget a text that the server has changed or switched off since. It may come back."""
        key = account_key(site, user)
        if self._marks.get(key, mark) != mark:
            del self._marks[key]
            self.save()

    def forget(self, site):
        """Whoever signs in there again sees the bar again."""
        known = [key for key in self._marks if key.startswith(site_key(site))]
        for key in known:
            del self._marks[key]
        if known:
            self.save()

    def save(self):
        if self.config.template:
            return
        if self._marks and self._saved:
            content = "\n".join(map(" ".join, self._marks.items()))
            atomic(self.config.dismissed_file, content.encode("ascii"))
        else:
            unlink_private(self.config.dismissed_file)


_HEX = re.compile("#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})")
_FUNCTION = re.compile(r"rgba?\(([^()]+)\)")
_PART = re.compile(r"([+-]?(?:[0-9]{1,9}(?:\.[0-9]{0,9})?|\.[0-9]{1,9}))(%?)")


def _parsed(value):
    value = value.strip().lower()
    if _HEX.fullmatch(value):
        digits = value[1:] if len(value) > 5 else "".join(2 * digit for digit in value[1:])
        # CSS writes the opacity last. Qt expects it first.
        return QColor(*bytes.fromhex(digits))
    if match := _FUNCTION.fullmatch(value):
        parts = [_PART.fullmatch(part) for part in re.split(r"\s*[,/]\s*|\s+", match[1].strip())]
        if len(parts) not in (3, 4) or not all(parts):
            return None
        shares = [
            float(number) / (100 if percent else 1 if i == 3 else 255)
            for i, (number, percent) in enumerate(part.groups() for part in parts)
        ]
        return QColor.fromRgbF(*(max(0, min(1, share)) for share in shares))
    if re.fullmatch("[a-z]+", value) and QColor.isValidColorName(value):
        return QColor.fromString(value)
    return None


def _over(color, page):
    """A see-through color as it looks on the page."""
    share = color.alphaF()
    return QColor.fromRgbF(
        *(a * share + b * (1 - share) for a, b in zip(color.getRgbF()[:3], page.getRgbF()[:3], strict=True))
    )


def _luminance(color):
    parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in color.getRgbF()[:3]]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(a, b):
    """As WCAG 2.1 measures it, from 1 to 21."""
    dark, bright = sorted((_luminance(a), _luminance(b)))
    return (bright + 0.05) / (dark + 0.05)


def colors(color, ink, page):
    """The bar and its text as they are drawn on this page. The administrator can type anything."""
    back = _over(_parsed(color) or QColor(COLOR), page)
    text = _over(_parsed(ink) or QColor(INK), back)
    if contrast(text, back) < READABLE:
        text = max(QColor("black"), QColor("white"), key=lambda choice: contrast(choice, back))
    return back, text
