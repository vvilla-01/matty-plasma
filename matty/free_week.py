"""The week somebody is usually free in: three parts of every day to press, or exact times.

The server keeps the other side of it, the hours somebody is not free. So everything here goes from
those and back to them, and what an older app saved still reads as it did. The rules are those of
"Asking when somebody is free" in Matty Plugin's contract/README.md, and
tests/fixtures/plugin/free-weeks.json has a case for each.
"""

from itertools import groupby

HOUR = 60
DAY = 24 * HOUR
WEEK = 7 * DAY
# What somebody does after midnight is the end of their evening. Between two and six nobody is asked.
DAY_STARTS = 2 * HOUR
MORNING = 6 * HOUR
PARTS = {
    "morning": (MORNING, 12 * HOUR),
    "afternoon": (12 * HOUR, 18 * HOUR),
    "evening": (18 * HOUR, DAY + DAY_STARTS),
}
# Monday first, which is the order that rows come in. 0 is Sunday, as the server counts.
DAYS = (1, 2, 3, 4, 5, 6, 0)

# A week is a byte for every minute from Sunday's midnight, 1 where they are free.


def minute_of(time):
    return int(time[:2]) * HOUR + int(time[3:])


def time_of(minute):
    return f"{minute % DAY // HOUR:02}:{minute % HOUR:02}"


# What is saved for somebody who is free at no time at all. Whoever has said nothing yet starts there.
NEVER = [{"days": sorted(DAYS), "from": time_of(DAY_STARTS), "to": time_of(DAY_STARTS)}]


def _fill(week, start, end, value):
    """Saturday's evening ends on Sunday, where the week begins."""
    for first, last in ((start, min(end, WEEK)), (max(start, WEEK) - WEEK, end - WEEK)):
        if first < last:
            week[first:last] = bytes([value]) * (last - first)


def _week(rows, inside):
    """One thing in all of these rows, and the other outside them."""
    week = bytearray([1 - inside]) * WEEK
    for row in rows:
        start, end = minute_of(row["from"]), minute_of(row["to"])
        end += DAY if end <= start else 0
        for day in row["days"]:
            _fill(week, day * DAY + start, day * DAY + end, inside)
    return bytes(week)


def week_of(shifts):
    """The week behind what the server keeps."""
    return _week(shifts, 0)


def week_of_times(times):
    """The week behind exact times."""
    return _week(times, 1)


def _runs(week, start, end, value):
    """The stretches of one value between two minutes, neither past the ends."""
    found, minute = [], start
    for what, those in groupby((week + week)[start:end]):
        last = minute + sum(1 for _ in those)
        if what == value:
            found.append((minute, last))
        minute = last
    return found


def _rows(found):
    """Stretches of different days at the same times are one row."""
    rows = []
    for start, end in found:
        day, first, last = start // DAY % 7, time_of(start), time_of(end)
        for row in rows:
            if (row["from"], row["to"]) == (first, last) and day not in row["days"]:
                row["days"] = sorted([*row["days"], day])
                break
        else:
            rows.append({"days": [day], "from": first, "to": last})
    return rows


def shifts_of(week):
    """A week as the server keeps it: when somebody is not free, day by day."""
    found = []
    for day in DAYS:
        start = day * DAY + DAY_STARTS
        found += _runs(week, start, start + DAY, 0)
    return _rows(found)


def _at_midnight(start, end):
    return start % DAY == 0 or end % DAY == 0


def _cut(start, end):
    """A stretch in rows no longer than a day, or in calendar days if it begins or ends at midnight."""
    while start < end:
        until = min(end, (start // DAY + 1) * DAY if _at_midnight(start, end) else start + DAY)
        yield start, until
        start = until


def _typed(start, end):
    """Whether a stretch is as somebody typed it, with the night in it.

    A whole day is, and so is one shorter than half a day. One from two in the morning is what is left of a day
    that was taken back, and any other through a night is an evening and the morning after it.
    """
    return _at_midnight(start, end) or (end - start < 12 * HOUR and start % DAY != DAY_STARTS)


def times_of(week):
    """A week as exact times, of when somebody is free.

    The hours of the night, which nobody was asked about, are left out of a stretch that nobody typed.
    """
    # From a minute that is not free, so that no stretch is cut in two. A week free throughout nobody typed.
    begin = week.find(0)
    typed = [run for run in _runs(week, begin, begin + WEEK, 1) if _typed(*run)] if begin >= 0 else []
    said = bytearray(week)
    for day in DAYS:
        start, end = day * DAY + DAY_STARTS, day * DAY + MORNING
        if all(week[start:end]):
            said[start:end] = bytes(end - start)
    for start, end in typed:
        _fill(said, start, end, 1)
    begin = said.find(0)
    found = [piece for run in _runs(said, begin, begin + WEEK, 1) for piece in _cut(*run)]
    return _rows(sorted(found, key=lambda run: (DAYS.index(run[0] // DAY % 7), run[0] % DAY)))


def cell_of(week, day, part):
    """How much of a part is free: all, some or none.

    `spans` are the free stretches as shares of the whole. For some there is also until when, or from when, if that
    is all there is to say.
    """
    start, end = (day * DAY + minute for minute in PARTS[part])
    free = _runs(week, start, end, 1)
    cell = {
        "state": "none" if not free else "all" if free == [(start, end)] else "some",
        "spans": [
            [(first - start) / (end - start), (last - start) / (end - start)] for first, last in free
        ],
        "until": "",
        "since": "",
    }
    if cell["state"] == "some" and len(free) == 1:
        ((first, last),) = free
        cell["until"] = time_of(last) if first == start else ""
        cell["since"] = time_of(first) if last == end else ""
    return cell


def press(week, cells):
    """Those parts free, or not free if they all were. Free for some of it becomes free for all of it."""
    after = bytearray(week)
    free = any(cell_of(week, day, part)["state"] != "all" for day, part in cells)
    for day, part in cells:
        start, end = PARTS[part]
        _fill(after, day * DAY + start, day * DAY + end, int(free))
    return bytes(after)


def ever_free(week):
    """Whether they are free at any of the times they are asked about."""
    return any(cell_of(week, day, part)["state"] != "none" for day in DAYS for part in PARTS)
