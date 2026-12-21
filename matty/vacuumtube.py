"""Validate and canonicalize links before handing them to VacuumTube."""

import re
from urllib.parse import parse_qs

from PySide6.QtCore import QUrl

from .formatting import _media_link, _web
from .player_bridge import Player


def destination(url: QUrl) -> str:
    """Rebuild the link from the same IDs and time offsets as the message cards."""
    if not url.isValid() or url.scheme() not in ("https", "http"):
        return ""
    parts = _web(bytes(url.toEncoded()).decode("ascii"))
    if not parts:
        return ""
    query = parse_qs(parts.query, keep_blank_values=True)
    if any(len(query.get(key, ())) > 1 for key in ("v", "list")):
        return ""
    if parts.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com") and parts.port in (
        None,
        443 if parts.scheme == "https" else 80,
    ):
        path = parts.path.rstrip("/")
        if not path or re.fullmatch(
            r"/(?:@[A-Za-z0-9._-]{1,30}|channel/UC[A-Za-z0-9_-]{22})(?:/(?:videos|shorts|streams|playlists))?",
            path,
        ):
            return "https://www.youtube.com" + (path or "/")
    media = _media_link(parts)
    if not media or media[0] != "YouTube":
        return ""
    _, kind, target = media
    if kind == "Shorts":
        return "https://www.youtube.com/watch?v=" + target.rsplit("/", 1)[1]
    return target.replace("https://music.youtube.com/", "https://www.youtube.com/", 1)


player = Player("", destination)
available = player.available
checking = player.checking
launch = player.launch
