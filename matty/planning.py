"""Planning a stream, and changing one's own plan."""

import time
from datetime import datetime, timedelta

from PySide6.QtCore import Property, QObject, Signal, Slot

from .free_times import a_day, clock, say_day
from .my_stream import IDENT, KINDS, SECRET, _line, _map

TITLE_MOST = 80
AHEAD = 90  # Days, as far as the server takes a plan.
EVENING = 20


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
