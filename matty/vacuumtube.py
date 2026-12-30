"""Validate and canonicalize links before handing them to VacuumTube."""

import re
from urllib.parse import parse_qs

from PySide6.QtCore import QUrl

from .formatting import _media_link, _web
from .player_bridge import Player

# Every address that a channel on YouTube has had.
_CHANNEL = re.compile(
    r"/(?:channel/UC[A-Za-z0-9_-]{22}|(?:@|c/|user/)[A-Za-z0-9._%-]{1,270})"
    r"(?:/(?:about|community|featured|live|playlists|podcasts|releases|shorts|streams|videos))?"
)
# Neither app plays the endless mixes, which start with RD. RDCL is a list that YouTube Music made.
_PLAYLIST = re.compile(r"(?!RD(?!CL))[A-Za-z0-9_-]{13,64}")


def _split(url):
    """A web address in its parts, its query, and its path where the site is YouTube's own."""
    if not url.isValid() or url.scheme() not in ("https", "http"):
        return None, {}, None
    parts = _web(bytes(url.toEncoded()).decode("ascii"))
    if not parts:
        return None, {}, None
    query = parse_qs(parts.query, keep_blank_values=True)
    if any(len(query.get(key, ())) > 1 for key in ("v", "list")):
        return None, {}, None
    own = parts.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com") and parts.port in (
        None,
        443 if parts.scheme == "https" else 80,
    )
    return parts, query, parts.path.rstrip("/") if own else None


def destination(url: QUrl) -> str:
    """Rebuild the link from the same IDs and time offsets as the message cards."""
    parts, _, path = _split(url)
    if not parts:
        return ""
    if path is not None:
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


def page(url: QUrl) -> str:
    """The same for OpenTubeX and FreeTube.

    They know more addresses of channels, and go on with the playlist that a video was
    opened from. They have no place for the bare front page.
    """
    _, query, path = _split(url)
    if path and _CHANNEL.fullmatch(path):
        # "lb" names one post of the channel, which would be lost.
        return "" if "lb" in query else "https://www.youtube.com" + path
    target = destination(url)
    if "/watch?" in target and _PLAYLIST.fullmatch(listed := query.get("list", [""])[0]):
        return target + "&list=" + listed
    return "" if target == "https://www.youtube.com/" else target


player = Player("", destination)
available = player.available
checking = player.checking
launch = player.launch
