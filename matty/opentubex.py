"""Validate and canonicalize links before handing them to OpenTubeX."""

from PySide6.QtCore import QUrl

from . import vacuumtube, video_sites
from .formatting import _web
from .player_bridge import Player


def site(url: QUrl) -> video_sites.Found | None:
    """The link on one of the other sites that OpenTubeX plays, without YouTube."""
    if not url.isValid() or url.scheme() not in ("https", "http"):
        return None
    return video_sites.find(_web(bytes(url.toEncoded()).decode("ascii")))


def destination(url: QUrl) -> str:
    if target := vacuumtube.page(url):
        return target
    found = site(url)
    return found.url if found else ""


player = Player("OpenTubeX", destination)
available = player.available
checking = player.checking
launch = player.launch
