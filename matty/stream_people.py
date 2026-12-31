"""Everybody's streams, and who looks after their bearer tokens, for the server's admins.

From Matty Plugin 4.16. An older plugin does not say, and then nothing is shown.
A stream that was set up by hand can be taken over, and a token that the plugin
looks after can be replaced. No token is ever in an answer here.
"""

from PySide6.QtCore import Property, QObject, Signal, Slot

from .streaming_blocks import PATH, STATES, valid, word


def person(entry):
    """One person's stream, or None. What can be done about it is only what the server says."""
    if not valid(entry) or not word(entry.get("streamKey")):
        return None
    return {
        "id": word(entry["userId"]),
        "username": word(entry.get("username")),
        "name": word(entry.get("name")),
        "state": STATES.get(word(entry.get("state")), ""),
        "stream": word(entry["streamKey"]),
        "made": entry.get("made") is True,
        "canTake": entry.get("canTake") is True,
        "canReset": entry.get("canReset") is True,
        "why": word(entry.get("why")),
    }


def _who(one):
    return f"@{one['username']}" if one["username"] else ""


def streams(count):
    return "1 stream" if count == 1 else f"{count} streams"


def taken(answer, one, product):
    """What taking over came to, as (note, error). [one]: whom it was asked for, None for everybody."""
    count = answer.get("taken")
    count = count if isinstance(count, int) else 0
    failed = answer.get("failed")
    failed = [entry for entry in failed if isinstance(entry, dict)] if isinstance(failed, list) else []
    note, problems = "", []
    if count > 0 and one:
        whose = f"{_who(one)}’s" if _who(one) else "their"
        note = f"{product} looks after {whose} stream now. Nothing changes in their OBS."
    elif count > 0:
        note = f"{product} looks after {streams(count)} now. Nothing changes in anybody’s OBS."
    elif not failed:
        note = "There was no stream to take over."
    for entry in failed:
        username, error = word(entry.get("username")), word(entry.get("error"))
        problems.append(error if one or not username else f"@{username}: {error}")
    return note, " ".join(problems)


class StreamPeople(QObject):
    # Apart, because the rows are made anew with their signal, and lose the focus.
    peopleChanged = Signal()
    changed = Signal()

    people = Property("QVariantList", lambda self: self._people, notify=peopleChanged)
    # How many could be taken over with one press.
    takeable = Property(int, lambda self: sum(one["canTake"] for one in self._people), notify=peopleChanged)
    busy = Property(bool, lambda self: self._busy, notify=changed)
    note = Property(str, lambda self: self._note, notify=changed)
    error = Property(str, lambda self: self._error, notify=changed)

    def __init__(self, blocks):
        super().__init__(blocks)
        self.blocks = blocks
        self._people, self._busy, self._note, self._error = [], False, "", ""
        blocks.listed.connect(self._listed)

    def _say(self, note="", error="", busy=False):
        if (note, error, busy) != (self._note, self._error, self._busy):
            self._note, self._error, self._busy = note, error, busy
            self.changed.emit()

    def _listed(self, entries):
        people = [one for one in map(person, entries) if one] if isinstance(entries, list) else []
        if people != self._people:
            self._people = people
            self.peopleChanged.emit()
        if entries is None:
            self._say()

    def _find(self, uid):
        return next((one for one in self._people if one["id"] == uid), None)

    def _post(self, what, body, done):
        self._say(busy=True)

        def answered(data, error):
            note, problem = ("", error) if error else done(data if isinstance(data, dict) else {})
            # Said once the list agrees with it. Where that can't be read the old one stays.
            self.blocks.load(lambda: self._say(note, problem))

        self.blocks.ask("POST", f"{PATH}/{what}", answered, body)

    @Slot()
    def refresh(self):
        """Read the list again, for a page that was just opened."""
        if not self._busy:
            self._say()
            self.blocks.load(lambda: None)

    @Slot(str, str)
    def takeOver(self, uid, product):
        """Have the plugin look after somebody's token from now on, or with no [uid] after everybody's."""
        one = self._find(uid)
        if self._busy or (not one["canTake"] if one else uid or not self.takeable):
            return
        body = {"userId": uid} if one else {"all": True}
        self._post("take-over", body, lambda answer: taken(answer, one, product))

    @Slot(str, str)
    def resetToken(self, uid, product):
        """Give somebody another token. The one they have stops working."""
        one = self._find(uid)
        if self._busy or not one or not one["canReset"]:
            return
        have = f"{_who(one)} has" if _who(one) else "They have"
        note = f"{have} a new bearer token. {product} tells them to put it into OBS."
        self._post("reset", {"userId": uid}, lambda _: (note, ""))
