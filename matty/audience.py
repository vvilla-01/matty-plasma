"""Who is watching a stream, as far as the server says. The counts are those of Android's StreamFacts.kt."""

from .server_json import line

NAMED = 3  # Nobody takes in more names than that at a glance.


def _count(value):
    return max(0, value) if type(value) is int else 0


def _people(stream, me):
    """Whom the server names, the reader first and then the earliest."""
    rows = stream.get("watchers")
    people = {}
    for row in rows if isinstance(rows, list) else []:
        uid, who = (row.get("userId"), row.get("who")) if isinstance(row, dict) else ("", "")
        name = " ".join(line(who, 128, " ").split())[:64]
        if name and isinstance(uid, str) and uid:
            people.setdefault(uid, {"id": uid, "name": name, "me": uid == me})
    return sorted(people.values(), key=lambda person: not person["me"])


def _lines(people, count):
    """Who it is, in ever fewer words."""
    if count == 1 and people and people[0]["me"]:
        return ["Only you"]
    names = ["You" if person["me"] else person["name"] for person in people]
    lines = []
    for named in range(min(NAMED, len(names)), 0, -1):
        said, rest = names[:named], count - named
        last = f"{rest} more" if rest else said.pop()
        lines.append(f"{', '.join(said)} and {last}" if said else last)
    return lines


def audience(stream, me=""):
    """How many watch a stream, and who they are.

    The server counts open players, and somebody may have two. So where it names people, it
    is people that count: those, and as many as it says it can't name. It names nobody while
    its admins have that off, and never on Twitch, whose viewers only Twitch knows.
    """
    viewers = _count(stream.get("viewers"))
    people = _people(stream, me) if viewers and stream.get("source") != "twitch" else []
    more = _count(stream.get("others")) if people else 0
    count = len(people) + more if people else viewers
    # The end of the shortest wording, which stays whole when the name before it is cut.
    rest = f" and {count - 1} more" if people and count > 1 else ""
    return {"count": count, "people": people, "more": more, "lines": _lines(people, count), "rest": rest}
