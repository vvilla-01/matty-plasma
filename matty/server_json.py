"""JSON from other computers. Qt converts nested values one inside the other, down to the end of its stack."""

import json
import re

LEVELS = 100
# Emoji and some scripts need the invisible joiners, so those stay.
CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\ud800-\udfff]")


def line(value, most, gap=""):
    """One line of text, without the characters that would change how the rest is shown."""
    return CONTROLS.sub(gap, value).strip()[:most].strip() if isinstance(value, str) else ""


def number(value):
    """A finite number that Qt and JavaScript can hold, or 0."""
    return value if type(value) in (int, float) and -(2**53) < value < 2**53 else 0


def loads(data):
    """Leave out what is nested deeper than any answer needs. ValueError if it is not JSON at all.

    Anyone can store such a value in a message. The rest of its page must still be shown.
    """
    try:
        value = json.loads(data)
    except RecursionError:
        raise ValueError("Too many levels") from None
    level = [value]
    for depth in range(1, LEVELS + 1):
        below = []
        for item in level:
            if type(item) in (dict, list):
                for key, child in item.items() if type(item) is dict else enumerate(item):
                    if type(child) in (dict, list):
                        if depth == LEVELS:
                            item[key] = None
                        else:
                            below.append(child)
        level = below
    return value
