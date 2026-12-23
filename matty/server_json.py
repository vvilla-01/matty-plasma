"""JSON from other computers. Qt converts nested values one inside the other, down to the end of its stack."""

import json

LEVELS = 100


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
