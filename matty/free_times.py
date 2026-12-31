"""When everybody is free, from Matty Plugin 4.14. The server works it out, and every client says it in the same words."""

import re
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from PySide6.QtCore import Property, QDate, QLocale, QObject, QTime, QTimer, QTimeZone, Signal, Slot

from .server_json import line, number

DAYS = 14
MOST = 100  # People, as many as the server counts.
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
REST = 300  # Milliseconds a time has to stay chosen before the server is asked about it.
AGAIN = 300  # Seconds before an open page asks again only because time has passed.
SOMEBODY = "Somebody"
NOBODY = "Nobody has added their free times yet."
NEVER = "No time in the next two weeks suits enough people."
NOT_COUNTED = "You’re not counted yet."
COUNTED = "Saved. You’re counted now."


def _map(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


# The clock and the calendar of the reader.


def device_zone():
    """The time zone this computer shows times in, by its IANA name."""
    name = bytes(QTimeZone.systemTimeZoneId()).decode("ascii", "replace")
    return name if zone_info(name) else "UTC"


def zone_info(name):
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        return None


def a_day(text):
    """A day the server or the form names, or nothing."""
    try:
        return date.fromisoformat(text) if isinstance(text, str) and DAY.fullmatch(text) else None
    except ValueError:
        return None


def clock(hour, minute):
    return QLocale().toString(QTime(hour, minute), QLocale.ShortFormat)


def say_day(day, form="ddd d MMM"):
    return QLocale().toString(QDate(day.year, day.month, day.day), form)


def short_days():
    """The names of the days from Sunday on, short enough to stand over a column.

    Some languages' short names are the whole word. In Latin letters its first three do, and any other script
    has one letter for each.
    """

    def names(form):
        return [QLocale().standaloneDayName(day or 7, form) for day in range(7)]

    short = names(QLocale.ShortFormat)
    if max(map(len, short)) <= 5:
        return short
    cut = [name[:3] for name in short]
    latin = re.fullmatch("[A-Za-z\u00c0-\u024f.]+", "".join(cut)) and len(set(cut)) == 7
    return cut if latin else names(QLocale.NarrowFormat)


def at(ms, zone):
    return datetime.fromtimestamp(ms / 1000, zone)


# What the server's answer says, without what this client could not show.


def _who(row):
    """Who is out, who of them is on holiday, and whose clock reads something else."""
    out = [uid for uid in _list(row.get("out"))[:MOST] if isinstance(uid, str)]
    clocks = []
    for entry in map(_map, _list(row.get("clocks"))[:MOST]):
        uid, offset = entry.get("userId"), entry.get("offset")
        if isinstance(uid, str) and type(offset) is int and abs(offset) < 1440:
            clocks.append((uid, offset))
    return {
        "out": out,
        "holiday": [uid for uid in _list(row.get("holiday"))[:MOST] if isinstance(uid, str) and uid in out],
        "clocks": clocks,
    }


def _start(row):
    row = _map(row)
    start, first, last = (_moment(row.get(key)) for key in ("start", "from", "to"))
    if not start:
        return None
    return {"start": start, "from": first or start, "to": last or start} | _who(row)


def _moment(value):
    """Milliseconds that a date can be made of."""
    value = number(value)
    return int(value) if 0 < value < 32503680000000 else 0


def read(data):
    """The answer of GET /free-times, or nothing for one that is not."""
    data = _map(data)
    if not isinstance(data.get("people"), list) or not isinstance(data.get("days"), list):
        return None
    people = {}
    for person in map(_map, data["people"]):
        uid = person.get("userId")
        if isinstance(uid, str) and uid:
            people[uid] = line(person.get("who"), 64) or SOMEBODY
    days = []
    for row in map(_map, data["days"][:DAYS]):
        day = a_day(row.get("date"))
        if day:
            days.append({"date": day, "best": _start(row.get("best"))})
    asked = _map(data.get("asked"))
    start = _moment(asked.get("start"))
    return {
        "people": people,
        "days": days,
        "pick": a_day(data.get("pick")),
        "asked": {"start": start, "better": _start(asked.get("better"))} | _who(asked) if start else None,
    }


# The words, the same in every client. contract/README.md of Matty Plugin has them.


def joined(names):
    *most, last = names
    return f"{', '.join(most)} and {last}" if most else last


def names(ids, people, me):
    """Who they are. The reader is “you”, and comes last."""
    return [people.get(uid, SOMEBODY) for uid in ids if uid != me] + ["you"] * (me in ids)


def free_words(out, people, me):
    if not out:
        return "Everyone’s free"
    if len(out) <= 2:
        return "All but " + joined(names(out, people, me))
    return f"{len(people) - len(out)} of {len(people)} free"


def only_away(out, holiday, people):
    """Whether the one or two who aren’t free are all on holiday. Then that is said of them, and once."""
    return 0 < len(out) <= 2 and len(out) < len(people) and len(holiday) == len(out)


def asked_words(out, people, me, holiday=()):
    if not out:
        return "Everyone’s free then"
    if len(out) >= len(people):
        return "Nobody’s free then"
    if only_away(out, holiday, people):
        return holiday_words(out, people, me) + " then"
    if len(out) > 2:
        return f"{len(out)} of {len(people)} aren’t free then"
    if out == [me]:
        return "You aren’t free then"
    return f"{joined(names(out, people, me))} {'isn’t' if len(out) == 1 else 'aren’t'} free then"


def holiday_words(away, people, me):
    if not away:
        return ""
    if len(away) > 2:
        return f"{len(away)} people are on holiday"
    if away == [me]:
        return "You’re on holiday"
    return f"{joined(names(away, people, me))} {'is' if len(away) == 1 else 'are'} on holiday"


def clock_words(start, clocks, people, me, zone):
    """What the clocks read that do not read what the reader's does, the earliest first."""
    here = at(start, zone).date()
    groups = {}
    for uid, offset in clocks:
        groups.setdefault(offset, []).append(uid)
    said = []
    for offset in sorted(groups):
        there = at(start, timezone(timedelta(minutes=offset)))
        weekday = "" if there.date() == here else " " + say_day(there, "ddd")
        those = groups[offset]
        whose = joined(names(those, people, me)) if len(those) <= 2 else f"{len(those)} people"
        said.append(f"{clock(there.hour, there.minute)}{weekday} for {whose}")
    return said[:3] + ([f"and {len(said) - 3} more"] if len(said) > 3 else [])


def about(time_, people, me, zone):
    """The quiet line of a time: the holidays, then the clocks."""
    holiday = holiday_words(time_["holiday"], people, me)
    return " · ".join(
        [holiday] * bool(holiday) + clock_words(time_["start"], time_["clocks"], people, me, zone)
    )


def note(people, days, me):
    """The one sentence there is instead of the calendar, or nothing."""
    if not people:
        return NOBODY
    if len(people) == 1:
        ((who, name),) = people.items()
        if who == me:
            return "Only you have added your free times so far."
        return f"Only {name} has added free times so far."
    return "" if any(day["best"] for day in days) else NEVER


def counting(people, days, me):
    """What the times on the days are, and who everyone is, from two people on."""
    if len(people) < 2:
        return ""
    who = f"{len(people)} people" if len(people) > 3 else joined(names(people, people, me))
    return ("The best time each day for " if any(day["best"] for day in days) else "Added so far: ") + who


def state(best):
    """How a day is drawn: everyone, some or none."""
    return "none" if not best else "some" if best["out"] else "everyone"


def cell(day, people, me, zone):
    """One day of the calendar, with the words a screen reader says for it."""
    best, spoken = day["best"], say_day(day["date"], "dddd d MMMM")
    result = {
        "date": day["date"].isoformat(),
        "day": str(day["date"].day),
        "state": state(best),
        "time": "",
    }
    if not best:
        return result | {"spoken": f"{spoken}, no good time"}
    start = at(best["start"], zone)
    words = free_words(best["out"], people, me)
    said = clock(start.hour, start.minute)
    return result | {"time": said, "spoken": f"{spoken}, {said}, {words[0].lower()}{words[1:]}"}


def chosen_day(day, people, me, zone):
    """What the line under the calendar says of the chosen day."""
    best = day["best"]
    if not best:
        return {"when": say_day(day["date"]), "who": "No good time", "stretch": "", "about": "", "start": 0}
    start, first, last = (at(best[key], zone) for key in ("start", "from", "to"))
    return {
        "when": f"{say_day(day['date'])}, {clock(start.hour, start.minute)}",
        "who": free_words(best["out"], people, me),
        "stretch": f"{clock(first.hour, first.minute)} to {clock(last.hour, last.minute)}",
        "about": about(best, people, me, zone),
        "start": best["start"],
    }


def asked_line(asked, people, me, zone):
    if not asked or len(people) < 2:
        return ""
    out, holiday = asked["out"], asked["holiday"]
    rest = asked | {"holiday": []} if only_away(out, holiday, people) else asked
    more = about(rest, people, me, zone)
    return asked_words(out, people, me, holiday) + (f" · {more}" if more else "")


def better_chip(better, people, me, zone, today):
    if not better or len(people) < 2:
        return {}
    start = at(better["start"], zone)
    day = {0: "Today", 1: "Tomorrow"}.get((start.date() - today).days) or say_day(start, "ddd")
    return {
        "text": f"{day} {clock(start.hour, start.minute)} · {free_words(better['out'], people, me)}",
        "start": better["start"],
    }


class FreeTimes(QObject):
    """The card in Up next, and the line under the time of a plan."""

    changed = Signal()
    askedChanged = Signal()

    def __init__(self, plugin):
        super().__init__(plugin)
        self.plugin = plugin
        self._rest = QTimer(self, singleShot=True, interval=REST)
        self._rest.timeout.connect(self._ask)
        self._question = 0
        self._forget()

    def _forget(self):
        self._data = None
        self._word = None
        self._reading = self._dirty = False
        self._read_at = 0
        self._day = None  # Chosen by the reader. Otherwise the server's pick shows.
        self._entered = None  # What /me/hours last said, until the free times say it too.
        self._thanked = False  # The reader has just been counted for the first time.
        self._zone = None
        self._quiet()

    def _quiet(self):
        self._rest.stop()
        self._question += 1
        self._wanted = None  # The time in the form, and the plan it would move.
        self._waiting = False
        self._answer = None

    def clear(self):
        self._forget()
        self.changed.emit()
        self.askedChanged.emit()

    # When to read. The snapshot's word moves with anybody's hours, and a plan keeps people busy.

    def _offered(self):
        plugin = self.plugin
        word = _map(plugin._snapshot.get("freeTimes")).get("version")
        return isinstance(word, str) and bool(word) and plugin._may("join")

    def _moved(self):
        snapshot = self.plugin._snapshot
        return _map(snapshot.get("freeTimes")).get("version"), snapshot.get("schedule")

    def follow(self, showing):
        """A new snapshot came. Read again only while somebody looks."""
        if not self._offered():
            if self._data is not None:
                self.clear()
        elif showing and self._word != self._moved():
            self._again()

    def _again(self):
        self.read()
        if self._wanted and not self._rest.isActive():
            self._ask()

    def tick(self):
        """The page stays open while a read fails, a day begins, or the first time of the list passes."""
        now = time.time()
        if self._word != self._moved():
            self._again()
            return
        if self._data is None or now - self._read_at < AGAIN:
            return
        days = self._data["days"]
        best = days[0]["best"] if days else None
        if (
            not days
            or days[0]["date"] != at(now * 1000, self._zone).date()
            or (best and best["start"] <= now * 1000)
        ):
            self.read()

    def read(self):
        if not self._offered():
            return
        if self._reading:
            self._dirty = True
            return
        name = device_zone()
        self._word, self._read_at = self._moved(), time.time()
        self._reading = True

        def answered(data, error, *_):
            self._reading = False
            fresh = None if error else read(data)
            if fresh is None:
                self._word = None
            elif self._offered():
                self._take(fresh, zone_info(name))
            if self._dirty:
                self._dirty = False
                self.read()

        self._send({"zone": name}, answered)

    def _send(self, question, answered):
        if self.plugin.demoMode:
            answered(self.plugin.sample.times(question), "")
        else:
            self.plugin._request("GET", "/free-times?" + urlencode(question), answered)

    def _take(self, fresh, zone):
        self._data, self._zone = fresh, zone
        if self._me() in fresh["people"]:
            self._entered = None
        if self._day not in [day["date"] for day in fresh["days"]]:
            self._day = None
        self.changed.emit()

    def heard_hours(self, entered, first=False):
        """What the reader just saved or removed. It counts before the next answer says so."""
        self._entered, self._thanked = entered, first
        self.changed.emit()

    def left(self):
        """Nobody looks any more, and the next time there is nothing new to say of the reader."""
        if self._thanked:
            self._thanked = False
            self.changed.emit()

    def _me(self):
        return self.plugin.api.my_id

    def _behind(self):
        """The last answer is older than what the reader just saved or removed."""
        return self._entered is not None and self._entered != (self._me() in self._data["people"])

    def _said(self):
        return self._data["people"], self._me(), self._zone

    # The card.

    @Property(bool, notify=changed)
    def shown(self):
        return self._data is not None and self._offered()

    @Property(bool, notify=changed)
    def mine(self):
        """Whether the reader has said when they are free."""
        if self._entered is not None:
            return self._entered
        return self._data is not None and self._me() in self._data["people"]

    @Property(str, notify=changed)
    def asks(self):
        """Over the button that asks a reader who is not counted for their free times."""
        if not self._data or self.mine:
            return ""
        others = {uid: who for uid, who in self._data["people"].items() if uid != self._me()}
        return NOT_COUNTED if len(others) > 1 else note(others, [], self._me())

    @Property(str, notify=changed)
    def thanks(self):
        return COUNTED if self._thanked else ""

    @Property(bool, notify=changed)
    def calendar(self):
        """Whether any of the days has a time that suits enough people."""
        return self._data is not None and not note(self._data["people"], self._data["days"], self._me())

    @Property(str, notify=changed)
    def note(self):
        """What stands in place of the calendar, unless the question to the reader says it."""
        if not self._data or self._behind() or (len(self._data["people"]) < 2 and not self.mine):
            return ""
        return note(self._data["people"], self._data["days"], self._me())

    @Property(str, notify=changed)
    def counting(self):
        if not self._data or (self._behind() and not self.calendar):
            return ""
        return counting(self._data["people"], self._data["days"], self._me())

    @Property("QVariantList", notify=changed)
    def weekdays(self):
        days = self._data["days"][:7] if self._data else []
        names = short_days()
        return [names[day["date"].isoweekday() % 7] for day in days]

    @Property("QVariantList", notify=changed)
    def days(self):
        return [cell(day, *self._said()) for day in self._data["days"]] if self._data else []

    @Property(int, notify=changed)
    def chosen(self):
        if not self._data:
            return 0
        wanted = self._day or self._data["pick"]
        return next((i for i, day in enumerate(self._data["days"]) if day["date"] == wanted), 0)

    @Property("QVariantMap", notify=changed)
    def line(self):
        if not self._data or not self._data["days"]:
            return {}
        return chosen_day(self._data["days"][self.chosen], *self._said())

    @Slot(int)
    def choose(self, index):
        days = self._data["days"] if self._data else []
        if 0 <= index < len(days) and days[index]["date"] != self._day:
            self._day = days[index]["date"]
            self.changed.emit()

    # A time in the planning form.

    @Slot(float, str)
    def ask(self, start, plan):
        """Ask about a time once it has stayed chosen for a moment. The answer of an earlier one is dropped."""
        if not self._offered():
            return
        self._question += 1
        self._wanted, self._waiting = (int(start), plan), True
        self._rest.start()
        self.askedChanged.emit()

    @Slot()
    def stopAsking(self):
        self._quiet()
        self.askedChanged.emit()

    def _ask(self):
        """Once the time has rested, and again when hours or plans move under it."""
        self._question += 1
        start, plan = self._wanted
        name, question = device_zone(), self._question

        def answered(data, error, *_):
            if question != self._question:
                return
            fresh = None if error else read(data)
            if fresh or self._waiting:  # What is said of this time stays when asking again fails.
                self._answer = (fresh, zone_info(name)) if fresh and fresh["asked"] else None
            self._waiting = False
            self.askedChanged.emit()

        self._send({"zone": name, "at": start} | ({"plan": plan} if plan else {}), answered)

    @Property(bool, notify=askedChanged)
    def asking(self):
        """The line on show is of an earlier time."""
        return self._waiting

    @Property(str, notify=askedChanged)
    def askedLine(self):
        if not self._answer:
            return ""
        data, zone = self._answer
        return asked_line(data["asked"], data["people"], self._me(), zone)

    @Property("QVariantMap", notify=askedChanged)
    def better(self):
        if not self._answer:
            return {}
        data, zone = self._answer
        today = at(time.time() * 1000, zone).date()
        return better_chip(data["asked"]["better"], data["people"], self._me(), zone, today)
