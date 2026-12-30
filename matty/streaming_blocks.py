"""Whom an admin has unlinked, and who can't set up streaming again until an admin allows it.

From Matty Plugin 4.15. An older plugin has no such list, and then nothing is shown.
"""

import re
from datetime import datetime

from PySide6.QtCore import Property, QObject, Signal, Slot

PATH = "/plugins/ceo.villa.matty/api/v1/admin/publish-keys"
_ID = re.compile(r"[a-z0-9]{26}")


def _word(value):
    return value.strip() if isinstance(value, str) else ""


def _day(ms):
    try:
        return datetime.fromtimestamp(ms / 1000).strftime("%x") if ms else ""
    except (ValueError, TypeError, OSError, OverflowError):
        return ""


def row(entry):
    """One person of the list, in words, or None. A name is only there where it is not the username."""
    if not isinstance(entry, dict) or not _ID.fullmatch(_word(entry.get("userId"))):
        return None
    admin, day = _word(entry.get("byUsername")), _day(entry.get("at"))
    state = {"deactivated": "Deactivated", "gone": "Account deleted"}.get(_word(entry.get("state")), "")
    return {
        "id": entry["userId"].strip(),
        "username": _word(entry.get("username")),
        "name": _word(entry.get("name")),
        "state": state,
        "about": ", ".join(filter(None, (f"unlinked by @{admin}" if admin else "unlinked", day))),
    }


class StreamingBlocks(QObject):
    # Apart, because the rows are made anew with their signal, and lose the focus.
    peopleChanged = Signal()
    errorChanged = Signal()
    allowing = Signal()  # One of them is about to go from the list.
    allowed = Signal()

    people = Property("QVariantList", lambda self: self._people, notify=peopleChanged)
    error = Property(str, lambda self: self._error, notify=errorChanged)

    def __init__(self, admin):
        super().__init__(admin)
        self.admin = admin
        self._people, self._error, self._asking, self._ticket = [], "", "", 0

    def reset(self):
        """Another server or account, or one that no longer answers this copy of Matty."""
        self._ticket += 1
        self._asking = ""
        self._show([])

    def _show(self, people, error=""):
        if people != self._people:
            self._people = people
            self.peopleChanged.emit()
        if error != self._error:
            self._error = error
            self.errorChanged.emit()

    def _request(self, method, path, done):
        ticket = self._ticket

        def answered(data, error, *_):
            if ticket == self._ticket:
                done(data, error)

        self.admin._request(method, path, answered)

    def load(self):
        def listed(data, error):
            rows = None if error or not isinstance(data, dict) else data.get("blocked")
            self._show([one for one in map(row, rows) if one] if isinstance(rows, list) else [])

        self._request("GET", PATH, listed)

    @Slot(str)
    def allow(self, uid):
        """Let them set up streaming again. It gives them nothing by itself."""
        if self._asking or uid not in [one["id"] for one in self._people]:
            return
        self._asking = uid
        self._show(self._people)

        def answered(_, error):
            self._asking = ""
            if error:
                self._show(self._people, error)
                return
            self.allowing.emit()
            self._show([one for one in self._people if one["id"] != uid])
            self.allowed.emit()

        self._request("DELETE", f"{PATH}?userId={uid}", answered)
