"""Project Matty board records into bounded profile rows with local artwork."""

from datetime import datetime

COINS = ("streamed", "snooped", "podium", "thumbs", "channel")
MAX_ROWS = 64
MAX_BESIDE = 8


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
                result.append(datetime.strptime(value, "%Y-%m").strftime("%b %Y"))
            except ValueError:
                continue
    return result


def _coin(family, tier):
    """The coin of an achievement, and the studs that mark the tiers past the last picture."""
    tier = min(8, max(1, tier))
    studs = tier - 5 if tier >= 7 else 0
    return f"ach_{family if family in COINS else 'channel'}_{5 if studs else tier}", studs


def beside(rows):
    """The awards somebody shows next to their name, in the server's order.

    One without a picture here, such as a kind from a newer plugin, is left out.
    It is never drawn as another award.
    """
    result = []
    for row in _items(rows, MAX_BESIDE):
        kind, rank, studs = row.get("kind"), _number(row.get("rank")), 0
        art = {"snooper": "snoop_alltime_1", "clipper": "clip_best", "fan": "fan_biggest"}.get(
            kind if isinstance(kind, str) else "", ""
        )
        if kind in ("alltime", "month", "past") and rank in (1, 2, 3):
            art = f"stream_{'monthly' if kind == 'month' else kind}_{rank}"
        elif kind == "ach" and _text(row.get("family")) and _number(row.get("tier")):
            art, studs = _coin(row["family"], row["tier"])
        if art:
            result.append(dict(art=art, studs=studs, label=_text(row.get("label"))))
    return result


def profile_awards(rows, labels, fan):
    """Use server order, with short, individually focusable lines on a television."""
    result = []

    def add(title, art="", detail="", *, rank=0, dates=(), compact=False, studs=0):
        if not title or len(result) >= MAX_ROWS:
            return
        pages = [", ".join(dates[i : i + 3]) for i in range(0, len(dates), 3)]
        result.append(
            dict(
                title=title,
                art=art,
                pages=pages or ([detail] if detail else []),
                count=len(dates),
                rank=rank,
                compact=compact,
                studs=studs,
            )
        )

    for row in _items(rows):
        if len(result) == MAX_ROWS:
            break
        title = _text(row.get("title"))
        if not title:
            continue
        kind = row.get("kind")
        rank = _number(row.get("rank"))
        place = rank if rank in (1, 2, 3) else 1
        if kind == "board":
            board = _text(row.get("id"))
            art = {
                "alltime": f"stream_alltime_{place}",
                "month": f"stream_monthly_{place}",
                "snooper": "snoop_alltime_1",
            }.get(board, "")
            duration = _duration(_number(row.get("seconds")))
            time = " ".join(filter(None, (duration, _text(row.get("doing")))))
            add(title, art, " · ".join(filter(None, (_text(row.get("board")), time))), rank=rank)
        elif kind == "clipper":
            votes = _plural(_number(row.get("upvotes")), "upvote")
            clips = _plural(_number(row.get("clips")), "clip")
            add(title, "clip_best", f"All time · {votes} on {clips}", rank=rank)
        elif kind == "fan":
            add(title, "fan_biggest", _plural(_number(row.get("hours")), "hour") + " watching", rank=rank)
        elif kind == "achievements":
            add(title)
            for step in _items(row.get("steps"), 12):
                art, studs = _coin(step.get("id"), _number(step.get("tier")))
                add(_text(step.get("name")), art, compact=True, studs=studs)
        elif kind == "months":
            add(title, f"stream_monthly_{place}", rank=rank, dates=_months(row.get("gold")))
            for tally in _items(row.get("tallies"), 2):
                podium = _number(tally.get("rank"))
                dates = _months(tally.get("months"))
                if podium in (2, 3) and dates:
                    add(
                        "Runner-up" if podium == 2 else "Third place",
                        f"stream_monthly_{podium}",
                        rank=podium,
                        dates=dates,
                        compact=True,
                    )
        else:
            add(title, rank=rank)
    if not result:
        for record in _items(labels):
            add(_text(record.get("label")))
    name = _text(fan.get("fan"))
    if name:
        hours = _plural(_number(fan.get("hours")), "hour")
        add("Biggest fan", "fan_biggest", f"{name} · {hours}", rank=1)
    return result
