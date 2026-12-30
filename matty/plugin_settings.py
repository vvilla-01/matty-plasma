"""Matty Plugin's own settings, for system administrators.

The plugin describes each setting and checks each change. Edits stay here until
they are saved, and only the edited settings are sent. A test is the exception:
it sends the open section's edits to try them out, and saves nothing. A saved
password never leaves the server: this page only learns that there is one.
"""

import re

from PySide6.QtCore import Property, QObject, Signal, Slot

BASE = "/plugins/ceo.villa.matty/api/v1"
PATH = BASE + "/admin/settings/form"
TYPES = ("text", "longtext", "number", "bool", "dropdown", "minimum", "test")
# The server names where a test is sent. It is only ever one of the plugin's own routes for admins.
_ROUTE = re.compile(r"/admin(?:/[a-z0-9-]+)+")
_VERSION = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,9}){2}")
_WHOLE = re.compile(r"-?[0-9]{1,9}")


def words(value):
    return value if isinstance(value, str) else ""


def plain(text):
    """Plugin help is written for the System Console's Markdown."""
    return re.sub(r"\*\*|`", "", words(text)).strip()


def setting(row):
    """One setting this page can show, or None."""
    if not isinstance(row, dict) or row.get("type") not in TYPES:
        return None
    if not words(row.get("key")) or not words(row.get("name")):
        return None
    kind, secret, value = row["type"], row.get("secret") is True, row.get("value")
    route = words(row.get("route")) if kind == "test" else ""
    if kind == "test":
        # A button, not a setting: it tries the others of its section out.
        if not _ROUTE.fullmatch(route):
            return None
        secret, value = False, ""
    elif secret:
        value = ""
    elif not isinstance(value, {"bool": bool, "number": int}.get(kind, str)):
        return None
    elif kind == "number":
        value = str(value)
    options = [
        {"text": o["name"], "value": o["value"]}
        for o in row.get("options") or []
        if isinstance(o, dict) and words(o.get("name")) and isinstance(o.get("value"), str)
    ]
    return {
        "key": row["key"],
        "name": row["name"],
        "type": kind,
        "help": plain(row.get("help")),
        "placeholder": words(row.get("placeholder")),
        "options": options,
        "secret": secret,
        "saved": secret and row.get("set") is True,
        "value": value,
        "route": route,
    }


def parse(data):
    """Return the revision and sections, or raise ValueError for another shape."""
    if not isinstance(data, dict) or not words(data.get("revision")):
        raise ValueError
    if not isinstance(data.get("sections"), list):
        raise ValueError
    sections = []
    for row in data["sections"]:
        if not isinstance(row, dict) or not words(row.get("key")) or not words(row.get("title")):
            raise ValueError
        items = [item for item in map(setting, row.get("settings") or []) if item]
        sections.append(
            {
                "key": row["key"],
                "title": row["title"],
                "subtitle": plain(row.get("subtitle")),
                "console": [n for n in row.get("console") or [] if words(n)],
                "items": items,
            }
        )
    return data["revision"], sections


class PluginSettings(QObject):
    changed = Signal()
    # Fields are rebuilt only for this signal, so typing never replaces the
    # field being typed in.
    itemsChanged = Signal()
    opened = Signal()
    saved = Signal()

    info = Property("QVariantMap", lambda self: self._info, notify=changed)
    sections = Property("QVariantList", lambda self: self._rows(), notify=changed)
    items = Property("QVariantList", lambda self: self._items(), notify=itemsChanged)
    problems = Property("QVariantMap", lambda self: self._problems, notify=changed)
    count = Property(int, lambda self: len(self._drafts), notify=changed)
    # Whether what the open section shows can be tried out as it stands.
    testable = Property(bool, lambda self: self._testable(), notify=changed)

    def __init__(self, admin):
        super().__init__(admin)
        self.admin = admin
        self._clear()

    def _clear(self):
        self._revision, self._sections, self._section = "", [], ""
        self._drafts, self._problems, self._filter = {}, {}, ""
        self._info = {
            "loading": False,
            "saving": False,
            "error": "",
            "warnings": [],
            "section": {},
            "test": {},
        }

    def reset(self):
        self._clear()
        self.changed.emit()
        self.itemsChanged.emit()

    def refuse(self, reason):
        """The server no longer answers this copy of Matty. Show nothing it said before."""
        if self._sections:
            self.reset()
            self._set(error=reason)

    def _set(self, **fields):
        self._info = dict(self._info, **fields)
        self.changed.emit()

    def _find(self, key):
        return next((i for s in self._sections for i in s["items"] if i["key"] == key), None)

    def _rows(self):
        term = self._filter.casefold()
        rows = []
        for section in self._sections:
            matches = [i["name"] for i in section["items"] if term and term in i["name"].casefold()]
            if term and not matches and term not in section["title"].casefold():
                continue
            rows.append(
                {
                    "key": section["key"],
                    "title": section["title"],
                    "note": ", ".join(matches) or section["subtitle"],
                    "edited": sum(i["key"] in self._drafts for i in section["items"]),
                }
            )
        return rows

    def _items(self):
        section = next((s for s in self._sections if s["key"] == self._section), None)
        if not section:
            return []
        drafts = self._drafts
        return [
            dict(
                item,
                value=drafts.get(item["key"], item["value"]),
                removing=item["secret"] and drafts.get(item["key"]) == "",
            )
            for item in section["items"]
        ]

    @Slot()
    def open(self):
        """Start afresh from what the server has now."""
        if not self.admin._is_admin or self._info["saving"]:
            return
        self._clear()
        self.itemsChanged.emit()
        self.opened.emit()
        self._load()

    def _load(self, reason=""):
        self._set(loading=True, error="", test={})

        def result(data, error, code, *_):
            if error:
                old = "These settings need Matty Plugin 4.10 or newer." if code == 404 else error
                self._set(loading=False, error=old)
                return
            self._take(data, reason)

        self.admin._request("GET", PATH, result)

    def _take(self, data, error=""):
        try:
            revision, sections = parse(data)
        except (ValueError, TypeError, AttributeError):
            self._set(
                loading=False, saving=False, error="The server sent settings this version cannot read."
            )
            return False
        self._revision, self._sections = revision, sections
        # An edit that now matches the server is no longer one. Others stay.
        drafts, self._drafts, self._problems = self._drafts, {}, {}
        for key, value in drafts.items():
            item = self._find(key)
            if item and (item["secret"] or item["value"] != value):
                self._drafts[key] = value
                self._check(item, value)
        if not any(s["key"] == self._section for s in sections):
            self._section = ""
        self._set(loading=False, saving=False, error=error, warnings=[], section=self._shown())
        self.itemsChanged.emit()
        return True

    def _shown(self):
        section = next((s for s in self._sections if s["key"] == self._section), None)
        return {k: section[k] for k in ("key", "title", "subtitle", "console")} if section else {}

    @Slot(str)
    def filter(self, term):
        self._filter = term.strip()
        self.changed.emit()

    @Slot(str)
    def show(self, key):
        """Open one section, or the list of them for an empty key."""
        self._section = key
        self._set(section=self._shown(), test={})
        self.itemsChanged.emit()

    def _check(self, item, value):
        self._problems = {k: v for k, v in self._problems.items() if k != item["key"]}
        if item["type"] == "number" and not _WHOLE.fullmatch(value):
            self._problems[item["key"]] = "Enter a whole number."
        if item["type"] == "minimum" and value not in ("", "latest") and not _VERSION.fullmatch(value):
            self._problems[item["key"]] = "Enter a version such as 0.1.41."

    @Slot(str, "QVariant")
    def edit(self, key, value):
        item = self._find(key)
        if not item or item["type"] == "test" or self._info["saving"]:
            return
        if type(value) is not (bool if item["type"] == "bool" else str):
            return
        self._drafts.pop(key, None)
        # An empty password field leaves the saved password alone. See forget().
        if value != item["value"]:
            self._drafts[key] = value
        self._check(item, value)
        self._set(error="", test={})

    @Slot(str)
    def forget(self, key):
        """Remove a saved password with the next save."""
        item = self._find(key)
        if item and item["saved"] and not self._info["saving"]:
            self._drafts[key] = ""
            self._set(error="", test={})

    @Slot()
    def discard(self):
        if not self._info["saving"]:
            self.reset()

    def _changes(self, keys):
        """The edits of these settings, as the server takes them."""
        return {
            key: int(value) if self._find(key)["type"] == "number" else value
            for key, value in self._drafts.items()
            if key in keys
        }

    def _keys(self):
        section = next((s for s in self._sections if s["key"] == self._section), None)
        return [i["key"] for i in section["items"]] if section else []

    def _testable(self):
        busy = self._info["saving"] or self._info["loading"]
        return not busy and not any(key in self._problems for key in self._keys())

    @Slot(str)
    def test(self, key):
        """Try the open section out as it stands here, saved or not. Nothing is saved."""
        item = self._find(key)
        if (
            not self.admin._is_admin
            or not item
            or item["type"] != "test"
            or key not in self._keys()
            or self._info["test"].get("running")
            or not self._testable()
        ):
            return
        asked = {"key": key, "running": True, "done": "", "failed": ""}
        self._set(test=asked)

        def result(data, error, *_):
            # What it says is about the settings as they stood when it was asked.
            if self._info["test"] is not asked:
                return
            data = data if isinstance(data, dict) else {}
            done = "" if error else words(data.get("done")).strip()
            failed = error or words(data.get("failed")).strip()
            if not done and not failed:
                failed = "The server did not say how the test went."
            self._set(test={"key": key, "running": False, "done": done, "failed": failed})

        body = {"changes": self._changes(self._keys())}
        self.admin._request("POST", BASE + item["route"], result, body)

    @Slot(bool)
    def save(self, confirm):
        if (
            not self.admin._is_admin
            or not self._drafts
            or self._problems
            or self._info["saving"]
            or self._info["loading"]
            or (confirm and not self._info["warnings"])
        ):
            return
        changes = self._changes(self._drafts)
        self._set(saving=True, error="", warnings=[], test={})

        def result(data, error, code, *_):
            data = data if isinstance(data, dict) else {}
            if not error:
                adjusted = [n for n in data.get("adjusted") or [] if words(n)]
                self._drafts = {}
                if not self._take(data.get("form")):
                    return
                notes = ["Matty Plugin settings saved."]
                if adjusted:
                    notes.append(f"The server corrected: {', '.join(adjusted)}.")
                notes.append(words(data.get("warning")))
                self.admin.notice.emit(" ".join(filter(None, notes)))
                self.saved.emit()
                return
            reason = data.get("code")
            warnings = [w for w in data.get("warnings") or [] if words(w)]
            if code == 409 and reason == "confirm" and warnings:
                self._set(saving=False, warnings=warnings)
            elif code == 409 and reason == "conflict":
                self._set(saving=False)
                self._load(
                    "The settings were changed somewhere else. Your edits are still here. Review them and save again."
                )
            else:
                if reason == "bad_setting" and self._find(data.get("setting")):
                    self._problems = {data["setting"]: error}
                self._set(saving=False, error=error)

        body = {"revision": self._revision, "changes": changes, "confirm": confirm}
        self.admin._request("PUT", PATH, result, body)

    @Slot()
    def dismissWarnings(self):
        self._set(warnings=[])
