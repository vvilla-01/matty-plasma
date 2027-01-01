"""Planning a stream, changing one's own plan, and what the card of a plan says in a chat."""

import math
import time
from datetime import datetime, timedelta

from PySide6.QtCore import Property, QObject, Signal, Slot

from .free_times import SOMEBODY, _moment, a_day, at, clock, say_day
from .my_stream import IDENT, KINDS, SECRET, _line, _map

TITLE_MOST = 80
AHEAD = 90  # Days, as far as the server takes a plan.
EVENING = 20
LISTED = 3 * 3_600_000  # Milliseconds that a plan stays on the server's list once it has started.
ENDED = "This stream has been and gone."
CANCELLED = "This plan was cancelled."
TITLES = {"movie": "Movie", "tv": "TV series", "game": "Game"}
NAMED = 4  # How many people the page of a plan names before it counts the rest.


def usual_start(now):
    """This evening, or the next one when it is nearly that late already."""
    start = now.replace(hour=EVENING, minute=0, second=0, microsecond=0)
    return start if start - now >= timedelta(minutes=30) else start + timedelta(days=1)


def sentence(error):
    """The server's words about a plan, which begin small and end without a stop."""
    return error[:1].upper() + error[1:] + ("" if error.endswith((".", "!", "?")) else ".") if error else ""


def looked_up(plan):
    """The title somebody looked up for a plan, and what the server calls it."""
    media = _map(plan.get("media"))
    ref = media.get("ref")
    if not isinstance(ref, str) or not IDENT.fullmatch(ref):
        return "", ""
    title = _line(media.get("title"), TITLE_MOST) or _line(plan.get("title"), TITLE_MOST)
    return ref, " · ".join(filter(None, (title, _line(media.get("year"), 4))))


# A plan in a chat. The server posts only which plan it is and when it starts, so that nothing of one
# that was changed or cancelled stays behind in a message. The rest is the list's, as it is now.


def away(start, now, zone=None):
    """How far off a plan is, after its date: in 40 min, in 3 hours, tomorrow, in 3 days."""

    def whole(number):
        return math.floor(number + 0.5)

    minutes = whole((start - now) / 60_000)
    if minutes < 1:
        return "due now"
    if minutes < 60:
        return f"in {minutes} min"
    days = (at(start, zone).date() - at(now, zone).date()).days
    if not days or minutes < 240:
        hours = whole(minutes / 60)
        return "in 1 hour" if hours == 1 else f"in {hours} hours"
    return "tomorrow" if days == 1 else f"in {days} days"


def company(names, most=2):
    """Who is in beside the host, by name as far as most of them."""
    if not names:
        return ""
    if len(names) == 1:
        return "with " + names[0]
    if len(names) > most:
        named = names[: most - 1]
        return f"with {', '.join(named)} and {len(names) - len(named)} others"
    return f"with {', '.join(names[:-1])} and {names[-1]}"


def date_and_time(start, zone=None):
    when = at(start, zone)
    return f"{say_day(when)}, {clock(when.hour, when.minute)}"


def about(plan):
    """What was looked up for a plan, as its page shows it."""
    media = _map(plan.get("media"))
    title, name = (_line(plan.get("title"), TITLE_MOST), _line(media.get("title"), 200))
    kind = TITLES.get(str(media.get("kind") or plan.get("category")), "")
    return {
        "kind": " · ".join(filter(None, (kind, _line(media.get("year"), 4)))),
        # The title itself, where the plan has somebody's own words.
        "about": "" if name.casefold() == title.casefold() else name,
        "facts": _line(media.get("facts"), 100),
        "overview": _line(media.get("overview"), 320),
        "source": _line(media.get("source"), 20),
    }


def posted(ident, start, snapshot, me, now, zone=None):
    """What the card of plan ident says, whose post has start. There is no snapshot before the first answer."""
    plans = snapshot.get("schedule")
    plans = plans if isinstance(plans, list) else []
    plan = next((p for p in map(_map, plans) if p.get("id") == ident), None)
    begins = _moment(plan.get("startsAt")) if plan else 0
    if not begins:
        if not snapshot:
            return {
                "state": "waiting",
                "say": "Loading…",
                "line": date_and_time(start, zone) if start else "",
            }
        ended = now >= start + LISTED
        return {"state": "ended" if ended else "cancelled", "say": ENDED if ended else CANCELLED}
    joined = plan.get("joined")
    people = [
        {"id": str(person.get("userId") or ""), "name": _line(person.get("who"), 64) or SOMEBODY}
        for person in map(_map, [plan, *(joined if isinstance(joined, list) else [])])
    ]
    watch = {}
    if begins <= now:
        # Somebody who streams tonight has not started what they planned for tomorrow.
        known = _map(snapshot.get("people"))
        for person in people:
            handle = _map(known.get(person["id"])).get("live") if person["id"] else ""
            if handle and isinstance(handle, str):
                watch = {"handle": handle, "name": person["name"]}
                break
    return {
        "state": "live" if watch else "due" if begins <= now else "upcoming",
        "title": _line(plan.get("title"), TITLE_MOST) or "Untitled",
        "category": plan["category"] if plan.get("category") in KINDS else "",
        "line": date_and_time(begins, zone) + " · " + ("live now" if watch else away(begins, now, zone)),
        "people": people,
        "host": people[0]["name"],
        "company": company([person["name"] for person in people[1:]]),
        "everybody": company([person["name"] for person in people[1:]], NAMED),
        "watch": watch,
        "mine": bool(me) and people[0]["id"] == me,
        "attending": bool(me) and any(person["id"] == me for person in people[1:]),
        "full": plan.get("full") is True,
        "ref": looked_up(plan)[0],
        **about(plan),
    }


class Planning(QObject):
    changed = Signal()
    saved = Signal()

    def __init__(self, plugin, secret):
        super().__init__(plugin)
        self.plugin = plugin
        self._secret = secret
        self._forget()
        self._ticket = 0

    def _forget(self):
        self._shown = self._busy = False
        self._problem = ""
        self._plan = {}
        self._start = datetime.fromtimestamp(0)

    def clear(self):
        self._ticket += 1
        self._forget()
        self.changed.emit()

    shown = Property(bool, lambda self: self._shown, notify=changed)
    busy = Property(bool, lambda self: self._busy, notify=changed)
    problem = Property(str, lambda self: self._problem, notify=changed)
    ident = Property(str, lambda self: str(self._plan.get("id") or ""), notify=changed)
    title = Property(str, lambda self: _line(self._plan.get("title"), TITLE_MOST), notify=changed)
    category = Property(
        str,
        lambda self: self._plan["category"] if self._plan.get("category") in KINDS else "",
        notify=changed,
    )
    # It stays when the words change, and not when the kind does.
    linked = Property(str, lambda self: looked_up(self._plan)[1], notify=changed)
    start = Property(float, lambda self: self._start.timestamp() * 1000, notify=changed)
    day = Property(str, lambda self: self._start.date().isoformat(), notify=changed)
    time = Property(str, lambda self: self._start.strftime("%H:%M"), notify=changed)
    dayText = Property(str, lambda self: say_day(self._start), notify=changed)
    timeText = Property(str, lambda self: clock(self._start.hour, self._start.minute), notify=changed)
    lastDay = Property(
        str, lambda self: (datetime.now() + timedelta(days=AHEAD)).date().isoformat(), notify=changed
    )

    @Slot(float)
    def new(self, start):
        """A new plan at a time, or this evening when none is given."""
        self._open({}, start or usual_start(datetime.now()).timestamp() * 1000)

    @Slot(str)
    def change(self, ident):
        plan = next((p for p in self.plugin.plans if p.get("id") == ident), None)
        if plan and plan.get("userId") == self.plugin.api.my_id:
            self._open(plan, plan.get("startsAt") or 0)

    def _open(self, plan, start):
        self.clear()
        if self.plugin.canPlan:
            self._shown, self._plan = True, plan
            self._start = datetime.fromtimestamp(start / 1000)
            self._ask()
        self.changed.emit()

    @Slot()
    def unlink(self):
        self._plan = {key: value for key, value in self._plan.items() if key != "media"}
        self.changed.emit()

    @Slot()
    def hide(self):
        self.plugin.freeTimes.stopAsking()
        self.clear()

    @Slot(str, float, float, result="QVariantMap")
    def posted(self, ident, start, now):
        if not self.plugin.enabled:
            return {"state": "locked", "line": date_and_time(start) if start else ""}
        return posted(ident, start, self.plugin._snapshot, self.plugin.api.my_id, now)

    # When it starts.

    @Slot(float)
    def take(self, start):
        self._begin(datetime.fromtimestamp(start / 1000))

    @Slot(str)
    def setDay(self, text):
        day = a_day(text)
        if day:
            self._begin(datetime.combine(day, self._start.time()))

    @Slot(str)
    def setTime(self, text):
        self._begin(datetime.combine(self._start.date(), datetime.strptime(text, "%H:%M").time()))

    def _begin(self, start):
        self._start, self._problem = start, ""
        self._ask()
        self.changed.emit()

    def _ask(self):
        self.plugin.freeTimes.ask(self._start.timestamp() * 1000, self.ident)

    @Slot(str, str)
    def save(self, title, category):
        if not self._shown or self._busy:
            return
        title, category = _line(title, 4096), category if category in KINDS else ""
        start = int(self._start.timestamp() * 1000)
        if not title:
            self._problem = "Say what you are streaming."
        elif len(title) > TITLE_MOST:
            self._problem = f"A title can have {TITLE_MOST} characters."
        elif self._secret(title):
            self._problem = SECRET
        elif start <= time.time() * 1000 and start != self._plan.get("startsAt"):
            self._problem = "Pick a time in the future."
        else:
            self._problem = ""
        if self._problem:
            self.changed.emit()
            return
        sent = {"title": title, "category": category, "startsAt": start}
        ref, _ = looked_up(self._plan)
        if ref and category == self.category:
            sent["media"] = ref
        ticket, path = self._ticket, "/schedule"
        if self.ident:
            path, sent = "/schedule/edit", {"id": self.ident} | sent

        def answered(data, error, *_):
            if ticket != self._ticket:
                return
            self._busy = False
            self._problem = sentence(error)
            self.changed.emit()
            if not error:
                self.plugin._read("streams")
                self.saved.emit()

        self._busy = True
        self.changed.emit()
        if self.plugin.demoMode:
            self.plugin.demo_plan(sent)
            answered({}, "")
        else:
            self.plugin._request("POST", path, answered, sent)
