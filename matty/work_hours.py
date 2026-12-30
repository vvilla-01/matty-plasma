"""The reader's own work hours and holidays, which the server gives to nobody else."""

import re
import unicodedata
from copy import deepcopy
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from zoneinfo import TZPATH, available_timezones

from PySide6.QtCore import Property, QLocale, QObject, Signal, Slot

from .free_times import _list, _map, a_day, clock, device_zone, say_day, zone_info

TIME = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
# As many as the server takes.
SHIFTS_MOST, OFF_MOST = 14, 20
USUAL = {"days": [1, 2, 3, 4, 5], "from": "09:00", "to": "17:00"}
NO_DAY = "Choose at least one day of the week for each of your hours."
# Browsers save some places under the name they had once.
RENAMED = {
    "Africa/Asmera": "Africa/Asmara",
    "America/Buenos_Aires": "America/Argentina/Buenos_Aires",
    "America/Catamarca": "America/Argentina/Catamarca",
    "America/Coral_Harbour": "America/Atikokan",
    "America/Cordoba": "America/Argentina/Cordoba",
    "America/Godthab": "America/Nuuk",
    "America/Indianapolis": "America/Indiana/Indianapolis",
    "America/Jujuy": "America/Argentina/Jujuy",
    "America/Louisville": "America/Kentucky/Louisville",
    "America/Mendoza": "America/Argentina/Mendoza",
    "Asia/Calcutta": "Asia/Kolkata",
    "Asia/Katmandu": "Asia/Kathmandu",
    "Asia/Rangoon": "Asia/Yangon",
    "Asia/Saigon": "Asia/Ho_Chi_Minh",
    "Atlantic/Faeroe": "Atlantic/Faroe",
    "Etc/UTC": "UTC",
    "Europe/Kiev": "Europe/Kyiv",
    "Pacific/Enderbury": "Pacific/Kanton",
    "Pacific/Ponape": "Pacific/Pohnpei",
    "Pacific/Truk": "Pacific/Chuuk",
}


# The parts of the form, without Qt's objects.


def week(first=None):
    """The days of a week in the reader's order. 0 is Sunday, as the server counts."""
    first = (first or QLocale().firstDayOfWeek().value) % 7
    return [(first + i) % 7 for i in range(7)]


def current(zone):
    return RENAMED.get(zone, zone)


def place(zone):
    """A zone in plain words, and where that is: Chicago, America."""
    region, _, name = zone.replace("_", " ").rpartition("/")
    return name, region


def _by_place(names):
    return sorted(names, key=lambda zone: (place(zone)[0].casefold(), zone))


@cache
def older():
    """Every zone with a place in its name, former names too. Etc/GMT+5 and EST5EDT have none."""
    return _by_place(zone for zone in available_timezones() if "/" in zone and not zone.startswith("Etc/"))


@cache
def zones():
    """The zones to choose from: those in the system's table of places, and UTC."""
    for path in TZPATH:
        try:
            rows = (Path(path) / "zone.tab").read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError):
            continue
        listed = {row.split("\t")[2] for row in rows if not row.startswith("#") and row.count("\t") > 1}
        if listed := listed & available_timezones():
            return _by_place(listed | {"UTC"})
    return _by_place([*older(), "UTC"])


def find(words, *first):
    """The zones with all of these words: the computer's own, the chosen one, then the others."""
    words = "".join(c for c in unicodedata.normalize("NFD", words) if not unicodedata.combining(c))
    words = words.replace("_", " ").casefold().split()

    def among(names):
        return [zone for zone in names if all(word in zone.replace("_", " ").casefold() for word in words)]

    # Somebody can know a place by the name it had. Asia/Calcutta is still a zone.
    return among(dict.fromkeys([*filter(None, first), *zones()])) or among(older())


def another(shifts):
    """The usual week first, and then the days that have no hours yet."""
    taken = {day for shift in shifts for day in shift["days"]}
    return USUAL | {"days": [day for day in range(7) if day not in taken] if shifts else USUAL["days"][:]}


def next_day(shift):
    """A shift that ends no later than it starts ends on the day after."""
    return shift["to"] <= shift["from"]


def tidy(data):
    """What the server keeps, or nothing if this is not it."""
    data = _map(data)
    if not isinstance(data.get("shifts"), list) or not isinstance(data.get("off"), list):
        return None
    shifts, off = [], []
    for row in map(_map, data["shifts"][:SHIFTS_MOST]):
        times = [row.get("from"), row.get("to")]
        if all(isinstance(t, str) and TIME.fullmatch(t) for t in times):
            days = {day for day in _list(row.get("days")) if type(day) is int and 0 <= day <= 6}
            shifts.append({"days": sorted(days), "from": times[0], "to": times[1]})
    for row in map(_map, data["off"][:OFF_MOST]):
        first, last = a_day(row.get("first")), a_day(row.get("last"))
        if first and last and first <= last:
            zone = row.get("zone") if isinstance(row.get("zone"), str) else ""
            off.append(
                {
                    "first": first.isoformat(),
                    "last": last.isoformat(),
                    "away": row.get("away") is True,
                    "zone": current(zone) if zone_info(zone) else "",
                }
            )
    zone = data.get("zone") if isinstance(data.get("zone"), str) else ""
    return {
        "set": data.get("set") is True,
        "zone": current(zone) if zone_info(zone) else "",
        "shifts": shifts,
        "off": off,
    }


def body(form):
    """The form as the server takes it. A holiday away, or in the zone of the hours, names none."""
    off = []
    for row in form["off"]:
        sent = {key: row[key] for key in ("first", "last", "away")}
        named = not row["away"] and row["zone"] not in ("", form["zone"])
        off.append(sent | ({"zone": row["zone"]} if named else {}))
    return {
        "zone": form["zone"],
        "shifts": [{**shift, "days": sorted(shift["days"])} for shift in form["shifts"]],
        "off": sorted(off, key=lambda row: row["first"]),
    }


def differs(form, saved):
    """Whether there is anything to save. Before the first save there always is."""
    return not saved["set"] or body(form) != body(saved)


def complete(form):
    return bool(form["zone"]) and all(shift["days"] for shift in form["shifts"])


def say_days(first, last):
    """24 Dec – 2 Jan, or 24 Dec for a single day."""
    first, last = (say_day(date.fromisoformat(day), "d MMM") for day in (first, last))
    return first if first == last else f"{first} – {last}"


class WorkHours(QObject):
    changed = Signal()
    opened = Signal()  # What is saved is known, and the form is filled in.
    closed = Signal()  # Saved or removed, so there is nothing left to do here.

    def __init__(self, plugin):
        super().__init__(plugin)
        self.plugin = plugin
        self._ticket = 0
        self._forget()

    def _forget(self):
        self._ticket += 1
        self._shown = self._loading = self._busy = False
        self._problem = ""
        self._saved = {"set": False, "zone": "", "shifts": [], "off": []}
        self._form = self._filled = deepcopy(self._saved)
        self._here = "UTC"

    def clear(self):
        self._forget()
        self.changed.emit()

    shown = Property(bool, lambda self: self._shown, notify=changed)
    loading = Property(bool, lambda self: self._loading, notify=changed)
    busy = Property(bool, lambda self: self._busy, notify=changed)
    problem = Property(str, lambda self: self._problem, notify=changed)
    entered = Property(bool, lambda self: self._saved["set"], notify=changed)
    canSave = Property(
        bool, lambda self: complete(self._form) and differs(self._form, self._saved), notify=changed
    )
    # Whether closing the sheet would lose something.
    edited = Property(bool, lambda self: body(self._form) != body(self._filled), notify=changed)
    missing = Property(
        str,
        lambda self: "" if all(shift["days"] for shift in self._form["shifts"]) else NO_DAY,
        notify=changed,
    )
    zone = Property(str, lambda self: self._form["zone"], notify=changed)
    here = Property(str, lambda self: self._here, notify=changed)
    roomForShift = Property(bool, lambda self: len(self._form["shifts"]) < SHIFTS_MOST, notify=changed)
    roomForHoliday = Property(bool, lambda self: len(self._form["off"]) < OFF_MOST, notify=changed)

    @Property("QVariantList", constant=True)
    def week(self):
        """The seven days in the reader's order, with the letter to show and the name to say."""
        return [
            {
                "day": day,
                "letter": QLocale().standaloneDayName(day or 7, QLocale.NarrowFormat),
                "name": QLocale().standaloneDayName(day or 7, QLocale.LongFormat),
            }
            for day in week()
        ]

    @Property("QVariantList", notify=changed)
    def shifts(self):
        return [
            shift
            | {
                "fromText": self.timeText(shift["from"]),
                "toText": self.timeText(shift["to"]),
                "nextDay": next_day(shift),
            }
            for shift in self._form["shifts"]
        ]

    @Property("QVariantList", notify=changed)
    def off(self):
        return [row | {"text": say_days(row["first"], row["last"])} for row in self._form["off"]]

    @Slot(str, result=str)
    def timeText(self, text):
        hour, minute = map(int, text.split(":"))
        return clock(hour, minute)

    # Zones.

    @Slot(str, result="QVariantMap")
    def place(self, zone):
        name, region = place(zone)
        return {"name": name, "region": region}

    @Slot(str, result=str)
    def clock(self, zone):
        """What a clock there reads now."""
        info = zone_info(zone)
        if not info:
            return ""
        there = datetime.now(info)
        return clock(there.hour, there.minute)

    @Slot(str, str, result="QStringList")
    def find(self, words, chosen):
        return find(words, self._here, chosen)

    # Reading and saving.

    @Slot()
    def show(self):
        self._forget()
        if self.plugin.freeTimes.shown:
            self._shown = self._loading = True
            self._here = current(device_zone())
            self._send("GET", None, self._read)
        self.changed.emit()

    @Slot()
    def hide(self):
        self.clear()

    def _send(self, method, sent, done):
        ticket = self._ticket

        def answered(data, error, *_):
            if ticket == self._ticket:
                done(data, error)
                self.changed.emit()

        if self.plugin.demoMode:
            answered(self.plugin.sample.hours(method, sent), "")
        else:
            self.plugin._request(method, "/me/hours", answered, sent)

    def _read(self, data, error):
        saved = None if error else tidy(data)
        self._loading = False
        if not saved:
            self._problem = error or "Your work hours could not be read just now. Try again in a moment."
            self._form["zone"] = ""  # Nothing to save over what could not be read.
            return
        self._take(saved)
        self.plugin.freeTimes.heard_hours(saved["set"])
        self.changed.emit()
        self.opened.emit()

    def _take(self, saved):
        self._saved = saved
        self._form = deepcopy(saved)
        if not saved["set"]:
            self._form["shifts"] = [deepcopy(USUAL)]
        self._form["zone"] = self._form["zone"] or self._here
        self._filled = deepcopy(self._form)

    @Slot()
    def save(self):
        if self._busy or self._loading or not self.canSave:
            return

        def saved(data, error):
            self._busy = False
            self._problem = error or ""
            if not error:
                self._done(True)

        self._busy, self._problem = True, ""
        self.changed.emit()
        self._send("PUT", body(self._form), saved)

    @Slot()
    def remove(self):
        if self._busy or not self._saved["set"]:
            return

        def removed(data, error):
            self._busy = False
            self._problem = error or ""
            if not error:
                self._done(False)

        self._busy, self._problem = True, ""
        self.changed.emit()
        self._send("DELETE", None, removed)

    def _done(self, entered):
        self._filled = self._form
        times = self.plugin.freeTimes
        times.heard_hours(entered)
        times.read()
        self.closed.emit()

    # Changing the form. Each row keeps its place, so a remote keeps its focus.

    def _edit(self):
        self._problem = ""
        self.changed.emit()

    def _row(self, rows, index):
        """Nothing once the form is gone. A picker hands over its value as it goes with the sheet."""
        rows = self._form[rows]
        return rows[index] if 0 <= index < len(rows) else None

    @Slot(str)
    def setZone(self, zone):
        if zone_info(zone):
            self._form["zone"] = current(zone)
            self._edit()

    @Slot(int, int)
    def toggleDay(self, index, day):
        if row := self._row("shifts", index):
            row["days"] = sorted({day} ^ set(row["days"]))
            self._edit()

    @Slot(int, str, str)
    def setTime(self, index, edge, text):
        row = self._row("shifts", index)
        if row and edge in ("from", "to") and TIME.fullmatch(text):
            row[edge] = text
            self._edit()

    @Slot()
    def addShift(self):
        if self.roomForShift:
            self._form["shifts"].append(another(self._form["shifts"]))
            self._edit()

    @Slot(int)
    def removeShift(self, index):
        if self._row("shifts", index):
            del self._form["shifts"][index]
            self._edit()

    @Slot()
    def addHoliday(self):
        if self.roomForHoliday:
            info = zone_info(self._form["zone"])
            day = (datetime.now(info).date() + timedelta(days=1)).isoformat()
            self._form["off"].append({"first": day, "last": day, "away": False, "zone": ""})
            self._edit()

    @Slot(int, str, str)
    def setDates(self, index, first, last):
        row = self._row("off", index)
        first, last = sorted((first, last))
        if row and a_day(first) and a_day(last):
            row.update(first=first, last=last)
            self._edit()

    @Slot(int, bool)
    def setAway(self, index, away):
        if row := self._row("off", index):
            row["away"] = away
            self._edit()

    @Slot(int, str)
    def setHolidayZone(self, index, zone):
        """Another zone for those days, or none for that of the hours."""
        row = self._row("off", index)
        if row and (not zone or zone_info(zone)):
            zone = current(zone)
            row["zone"] = "" if zone == self._form["zone"] else zone
            self._edit()

    @Slot(int)
    def removeHoliday(self, index):
        if self._row("off", index):
            del self._form["off"][index]
            self._edit()
