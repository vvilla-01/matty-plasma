"""Levels and profile looks from Matty Plugin 4.8. The server works out every level and colour."""

import re
from urllib.parse import urlsplit

COLOR = re.compile(r"#[0-9a-f]{6}")
VERSION = re.compile(r"[0-9a-f]{16}")
PARTS = ("name", "background", "accent")
_DRAWN = (*PARTS, "nameOnDark", "nameOnLight", "accentOnDark", "accentOnLight", "text", "chosenBackground")


def _count(value):
    return value if type(value) is int and 0 <= value < 2**53 else 0


def levels(people):
    """Everybody's level by user ID. Drop entries this client can't draw."""
    if not isinstance(people, dict):
        return {}
    return {uid: level for uid, level in people.items() if type(level) is int and 0 <= level < 1_000_000}


def look(entry):
    """One person's look with only #rrggbb colours and a well-formed picture reference."""
    if not isinstance(entry, dict):
        return {}
    result = {
        key: entry[key] for key in _DRAWN if isinstance(entry.get(key), str) and COLOR.fullmatch(entry[key])
    }
    picture = entry.get("picture")
    if (
        isinstance(picture, dict)
        and picture.get("type") in ("webp", "jpeg", "gif")
        and isinstance(picture.get("v"), str)
        and VERSION.fullmatch(picture["v"])
    ):
        result["picture"] = picture
    # Words on a background or a picture are drawn in the server's text colour.
    # Without it nothing says they can be read, so leave the row plain.
    if "text" not in result:
        result.pop("background", None)
        result.pop("picture", None)
    return result


def rank(card):
    """What the rank card shows, or an empty map for an answer that isn't one."""
    if not isinstance(card, dict) or type(card.get("level")) is not int or card["level"] < 0:
        return {}
    xp, needed = _count(card.get("levelXP")), _count(card.get("nextXP"))
    return {
        "level": card["level"],
        "xp": xp,
        "needed": needed,
        "progress": min(1.0, xp / needed) if needed else 0.0,
        "place": _count(card.get("rank")),
        "messages": _count(card.get("messages")),
    }


def stream_address(value):
    """The WHIP address to show: https, a host, no credentials and nothing after the path."""
    if (
        not isinstance(value, str)
        or not value.isascii()
        or len(value) > 2048
        or re.search(r"[\s\\]", value)
    ):
        return ""
    try:
        url = urlsplit(value)
        valid = url.scheme == "https" and url.hostname and url.port != 0
    except ValueError:
        return ""
    if not valid or "@" in url.netloc or "?" in value or "#" in value:
        return ""
    return value
