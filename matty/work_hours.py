"""When the reader is free and on holiday, which the server gives to nobody else.

It asks for one thing only, when they are free. The server keeps the other side of it, as work hours, and
free_week.py goes from one to the other.
"""

import re
import unicodedata
from copy import deepcopy
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from zoneinfo import TZPATH, available_timezones

from PySide6.QtCore import Property, QLocale, QObject, Signal, Slot

from .free_times import _list, _map, a_day, clock, device_zone, say_day, short_days, zone_info
from .free_week import (
    DAYS,
    NEVER,
    PARTS,
    cell_of,
    ever_free,
    press,
    shifts_of,
    time_of,
    times_of,
    week_of,
    week_of_times,
)

TIME = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
# As many as the server takes.
SHIFTS_MOST, OFF_MOST = 14, 20
# Another row of exact times: an evening, on no day until one is chosen.
EVENING = {"days": [], "from": "18:00", "to": "23:00"}
# What a save has to wait for.
NO_TIME = "Pick at least one time you’re free."
NO_DAY = "Choose at least one day for each of your times."
TOO_MANY = "That’s more different times than there’s room for. Use the same times on more days."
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


def say_time(text):
    hour, minute = map(int, text.split(":"))
    return clock(hour, minute)


def cell_words(cell):
    """What a part of a day says, and nothing where they are not free."""
    if cell["state"] != "some":
        return "Free" if cell["state"] == "all" else ""
    if cell["since"]:
        return f"from {say_time(cell['since'])}"
    return f"until {say_time(cell['until'])}" if cell["until"] else "Partly"


def part_times(part):
    """6:00–12:00, or from 18:00. When an evening ends is not said."""
    start, end = (say_time(time_of(minute)).removeprefix("0") for minute in PARTS[part])
    return f"from {start}" if part == "evening" else f"{start}–{end}"


def next_day(row):
    """Times that end no later than they start end on the day after."""
    return row["to"] <= row["from"]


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


def begin(saved, here):
    """The form over what is saved. Whoever has said nothing yet starts with nothing chosen."""
    form = deepcopy(saved)
    form["zone"] = form["zone"] or here
    if not saved["set"]:
        form["shifts"] = deepcopy(NEVER)
    return form | {"exact": None}


def differs(form, before):
    """Whether a save would change anything, or there are exact times that only want a day yet.

    A week is what they are free for, however its hours are written.
    """
    known = [EVENING, *(before.get("exact") or [])]
    if any(not row["days"] and row not in known for row in form["exact"] or []):
        return True
    sent, had = body(form), body(before)
    return any(sent[key] != had[key] for key in ("zone", "off")) or week_of(form["shifts"]) != week_of(
        before["shifts"]
    )


def needs(form):
    """What a save has to wait for, or nothing."""
    if not all(row["days"] for row in form["exact"] or []):
        return NO_DAY
    if len(form["shifts"]) > SHIFTS_MOST:
        return TOO_MANY
    return "" if ever_free(week_of(form["shifts"])) else NO_TIME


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
        # shifts is what a save sends, when they are not free. exact is when they are, while the exact times are
        # open instead of the week, and shifts follows it.
        self._form = self._filled = deepcopy(self._saved) | {"exact": None}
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
        bool,
        lambda self: (
            bool(self._form["zone"]) and not self.missing and (self.edited or not self._saved["set"])
        ),
        notify=changed,
    )
    # Whether closing the sheet would lose something.
    edited = Property(bool, lambda self: differs(self._form, self._filled), notify=changed)
    missing = Property(str, lambda self: needs(self._form), notify=changed)
    zone = Property(str, lambda self: self._form["zone"], notify=changed)
    here = Property(str, lambda self: self._here, notify=changed)
    exact = Property(bool, lambda self: self._form["exact"] is not None, notify=changed)
    roomForTimes = Property(bool, lambda self: len(self._form["exact"] or []) < SHIFTS_MOST, notify=changed)
    roomForHoliday = Property(bool, lambda self: len(self._form["off"]) < OFF_MOST, notify=changed)

    @Property("QVariantList", constant=True)
    def week(self):
        """The seven days in the reader's order, with the short name to show and the one to say."""
        return [
            {
                "day": day,
                "short": short_days()[day],
                "name": QLocale().standaloneDayName(day or 7, QLocale.LongFormat),
            }
            for day in week()
        ]

    @Property("QVariantList", constant=True)
    def parts(self):
        """The three parts of a day."""
        return [
            {
                "name": part.capitalize(),
                "times": part_times(part),
                "tip": f"Every {part}",
                "spoken": f"Every {part}, {part_times(part)}",
            }
            for part in PARTS
        ]

    @Property("QVariantList", notify=changed)
    def cells(self):
        """The parts of the seven days, in the order of `week` and `parts`."""
        free = week_of(self._form["shifts"])
        rows = []
        for day in self.week:
            row = []
            for part in PARTS:
                cell = cell_of(free, day["day"], part)
                words, spoken = cell_words(cell), f"{day['name']} {part}"
                if cell["state"] == "some":
                    spoken += f", {words}"
                row.append(
                    {key: cell[key] for key in ("state", "spans")} | {"words": words, "spoken": spoken}
                )
            rows.append(row)
        return rows

    @Property("QVariantList", notify=changed)
    def times(self):
        """The rows of exact times, while those are open."""
        return [
            row
            | {"fromText": say_time(row["from"]), "toText": say_time(row["to"]), "nextDay": next_day(row)}
            for row in self._form["exact"] or []
        ]

    @Property("QVariantList", notify=changed)
    def off(self):
        return [row | {"text": say_days(row["first"], row["last"])} for row in self._form["off"]]

    @Slot(str, result=str)
    def timeText(self, text):
        return say_time(text)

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
            self._problem = error or "Your free times could not be read just now. Try again in a moment."
            self._form["zone"] = ""  # Nothing to save over what could not be read.
            return
        self._take(saved)
        self.plugin.freeTimes.heard_hours(saved["set"])
        self.changed.emit()
        self.opened.emit()

    def _take(self, saved):
        self._saved = saved
        self._form = begin(saved, self._here)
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
        times.heard_hours(entered, first=entered and not self._saved["set"])
        times.read()
        self.closed.emit()

    # Changing the form. Each row keeps its place, so a remote keeps its focus.

    def _edit(self):
        self._problem = ""
        self.changed.emit()

    def _row(self, rows, index):
        """Nothing once the form is gone. A picker hands over its value as it goes with the sheet."""
        rows = self._form[rows] or []
        return rows[index] if 0 <= index < len(rows) else None

    @Slot(str)
    def setZone(self, zone):
        if zone_info(zone):
            self._form["zone"] = current(zone)
            self._edit()

    @Slot(int, int)
    def pressPart(self, day, part):
        """A part of a day. With no part (-1) it is all of the day, and with no day (-1) it is every day."""
        days = [day] if day >= 0 else DAYS
        parts = [list(PARTS)[part]] if part >= 0 else PARTS
        pressed = press(week_of(self._form["shifts"]), [(d, p) for d in days for p in parts])
        self._form["shifts"] = shifts_of(pressed)
        self._edit()

    @Slot(bool)
    def setExact(self, exact):
        """The exact times of the week as it is, or the week again with what was changed in them."""
        times = times_of(week_of(self._form["shifts"])) or [deepcopy(EVENING)]
        self._form["exact"] = times if exact else None
        self._edit()

    def _edit_times(self):
        """Exact times are the whole answer. Outside them they are not free."""
        self._form["shifts"] = shifts_of(week_of_times(self._form["exact"]))
        self._edit()

    @Slot(int, int)
    def toggleDay(self, index, day):
        if row := self._row("exact", index):
            row["days"] = sorted({day} ^ set(row["days"]))
            self._edit_times()

    @Slot(int, str, str)
    def setTime(self, index, edge, text):
        row = self._row("exact", index)
        if row and edge in ("from", "to") and TIME.fullmatch(text):
            row[edge] = text
            self._edit_times()

    @Slot()
    def addTimes(self):
        if self.exact and self.roomForTimes:
            self._form["exact"].append(deepcopy(EVENING))
            self._edit_times()

    @Slot(int)
    def removeTimes(self, index):
        """Any but the only one there is."""
        if self._row("exact", index) and len(self._form["exact"]) > 1:
            del self._form["exact"][index]
            self._edit_times()

    @Slot()
    def addHoliday(self):
        if self.roomForHoliday:
            info = zone_info(self._form["zone"])
            day = (datetime.now(info).date() + timedelta(days=1)).isoformat()
            self._form["off"].append({"first": day, "last": day, "away": True, "zone": ""})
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
