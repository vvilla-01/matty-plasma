"""Session descriptions the way GStreamer reads them. No Qt or GStreamer imports."""

import re

# GStreamer skips spaces before a line and after its equals sign. A check that
# looks at the plain text would then miss a candidate or a media section.
_LINE = re.compile(r"s=[^\x00-\x1f\x7f]*|[a-z]=[^\s\x00-\x1f\x7f][^\x00-\x1f\x7f]*")


def checked_offer(text):
    """An offer from a helper, which the application passes on to a server. ValueError for anything else."""
    if (
        not isinstance(text, str)
        or not text.isascii()
        or len(text) > 65536
        or not re.match(r"v=0\r?\n", text)
    ):
        raise ValueError("Invalid offer")
    return text


def answer_lines(text):
    """Split an answer into lines that mean what they look like. ValueError for any other."""
    if not isinstance(text, str) or len(text) > 65536:
        raise ValueError("Invalid answer")
    lines = [line for line in re.split(r"\r?\n", text) if line]
    if not all(len(line) <= 4096 and _LINE.fullmatch(line) for line in lines):
        raise ValueError("Invalid answer")
    return lines
