"""Project Matty board records into bounded profile awards with local artwork."""

from datetime import datetime

COINS = ("streamed", "snooped", "podium", "thumbs", "channel")
# Free times and Matty's official apps are added or opened, or they are not: one step each, so one coin.
ONE_STEP = ("freetimes", "android", "plasma")
MAX_ROWS = 64
MAX_BESIDE = 8
# The streamers somebody is the biggest fan of who are named before "and 3 more".
MAX_NAMED = 6


def _text(value):
    return value.strip()[:160] if isinstance(value, str) else ""


def _number(value):
    return value if type(value) is int and 0 <= value <= 2**53 - 1 else 0


def _items(values, limit=24):
    return [v for v in values[:limit] if isinstance(v, dict)] if isinstance(values, list) else []


def _plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def _duration(seconds):
    hours, minutes = divmod(seconds // 60, 60)
    if not hours:
        return f"{minutes}m" if minutes or seconds == 0 else f"{seconds}s"
    return f"{hours}h {minutes}m" if minutes and hours < 24 else f"{hours}h"


def _months(values):
    result = []
    for value in values[:120] if isinstance(values, list) else []:
        if isinstance(value, str) and len(value) == 7:
            try:
                result.append(datetime.strptime(value, "%Y-%m"))
            except ValueError:
                continue
    return result


def _dates(months):
    return ", ".join(month.strftime("%b\u00a0%Y") for month in months)


def _by_year(months):
    """Each month with its year while there are few, and a line for each year when there are more."""
    if len(months) <= 3:
        return _dates(months)
    years = {}
    for month in months:
        years.setdefault(month.year, []).append(month.strftime("%b"))
    return "\n".join(f"{year}: {', '.join(names)}" for year, names in years.items())


def _coin(family, tier):
    """The coin of an achievement, and the studs that mark the tiers past the last picture."""
    if family in ONE_STEP:
        return f"ach_{family}_1", 0
    tier = min(8, max(1, tier))
    studs = tier - 5 if tier >= 7 else 0
    return f"ach_{family if family in COINS else 'channel'}_{5 if studs else tier}", studs


def _badge(row):
    """The picture, studs and place of an award beside a name, and no picture for an unknown kind."""
    kind, rank = row.get("kind"), _number(row.get("rank"))
    if kind in ("alltime", "month", "past") and rank in (1, 2, 3):
        return f"stream_{'monthly' if kind == 'month' else kind}_{rank}", 0, rank
    if kind == "ach" and _text(row.get("family")) and _number(row.get("tier")):
        return *_coin(row["family"], row["tier"]), 0
    single = dict(snooper="snoop_alltime_1", clipper="clip_best", fan="fan_biggest")
    art = single.get(kind, "") if isinstance(kind, str) else ""
    return art, 0, 1 if art else 0


def beside(rows):
    """The awards somebody shows next to their name, in the server's order.

    One without a picture here, such as a kind from a newer plugin, is left out.
    It is never drawn as another award.
    """
    result = []
    for row in _items(rows, MAX_BESIDE):
        art, studs, _ = _badge(row)
        if art:
            result.append(dict(art=art, studs=studs, label=_text(row.get("label"))))
    return result


def profile_awards(rows, labels, fan):
    """One entry for each award, in the server's order: a square on the profile.

    `detail` is what the chosen one shows under its title, `count` is the number on its corner,
    and `says` is all of it for a screen reader. Last comes who *their* biggest fan is.
    """
    result = []

    def add(key, title, art="", detail="", *, rank=0, count=1, says="", studs=0, **more):
        if title and len(result) < MAX_ROWS:
            says = says or ": ".join(filter(None, (title, detail)))
            result.append(
                dict(key=key or title, title=title, art=art, detail=detail, says=says)
                | dict(rank=rank, count=count, studs=studs)
                | more
            )

    def month_medal(title, rank, months):
        if months:
            says = f"{title}, {_plural(len(months), 'month')}: {_dates(months)}"
            art = f"stream_past_{rank}"
            add(f"past {rank}", title, art, _by_year(months), rank=rank, count=len(months), says=says)

    # One for each streamer somebody is the biggest fan of, so there can be many.
    rows = [row for row in _items(rows, 512) if _text(row.get("title"))]
    fans = [row for row in rows if row.get("kind") == "fan"]
    hours = [_plural(_number(row.get("hours")), "hour") for row in fans]
    for row in rows:
        title, kind, key = _text(row["title"]), row.get("kind"), _text(row.get("id"))
        rank = _number(row.get("rank"))
        if kind == "board":
            place = rank if rank in (1, 2, 3) else 1
            art = {
                "alltime": f"stream_alltime_{place}",
                "month": f"stream_monthly_{place}",
                "snooper": "snoop_alltime_1",
            }.get(key, "")
            duration = _duration(_number(row.get("seconds")))
            time = " ".join(filter(None, (duration, _text(row.get("doing")))))
            add(key, title, art, " · ".join(filter(None, (_text(row.get("board")), time))), rank=rank)
        elif kind == "clipper":
            votes = _plural(_number(row.get("upvotes")), "upvote")
            clips = _plural(_number(row.get("clips")), "clip")
            add(key, title, "clip_best", f"All time · {votes} on {clips}", rank=rank)
        elif kind == "fan":
            if len(fans) == 1:
                add("fan", title, "fan_biggest", hours[0] + " watching", rank=rank)
            elif row is fans[0]:
                # The biggest fan of more than one streamer has one square for all of them.
                names = [_text(one.get("streamer")) or _text(one["title"]) for one in fans]
                whom = [f"{name} · {time}" for name, time in zip(names, hours)]
                if len(whom) > MAX_NAMED:
                    whom[MAX_NAMED - 1 :] = [f"and {len(whom) - MAX_NAMED + 1} more"]
                add(
                    "fan",
                    f"Biggest fan of {len(fans)} streamers",
                    "fan_biggest",
                    "\n".join(whom),
                    rank=1,
                    count=len(fans),
                )
        elif kind == "achievements":
            for step in _items(row.get("steps"), 16):
                art, studs = _coin(step.get("id"), _number(step.get("tier")))
                name = _text(step.get("name"))
                add(f"step {_text(step.get('id'))}", name, art, "Achievement", studs=studs)
        elif kind == "months":
            month_medal(title, 1, _months(row.get("gold")))
            for tally in _items(row.get("tallies"), 2):
                place = _number(tally.get("rank"))
                if place in (2, 3):
                    name = "Monthly runner-up" if place == 2 else "Monthly third place"
                    month_medal(name, place, _months(tally.get("months")))
        else:
            add(key, title, rank=rank)
    if not result:
        # What they show beside their name, until the boards are read. Under the same keys, so that
        # the one that is chosen stays chosen.
        for record in _items(labels):
            art, studs, rank = _badge(record)
            kind = _text(record.get("kind"))
            key = {"past": f"past {rank}", "ach": f"step {_text(record.get('family'))}"}.get(kind, kind)
            if any(award["key"] == key for award in result):
                key = ""
            add(key, _text(record.get("label")), art, rank=rank, studs=studs)
    name = _text(fan.get("fan"))
    if name:
        watched = _plural(_number(fan.get("hours")), "hour")
        who = dict(id=_text(fan.get("fanId")), username=name)
        add("own fan", "Biggest fan", "fan_biggest", f"{name} · {watched}", rank=1, fan=who)
    return result
