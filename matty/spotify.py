"""Build a Spotify URI only from a supported, validated web link."""

from PySide6.QtCore import QUrl

from .formatting import _media_link, _web
from .player_bridge import Player


def destination(url: QUrl) -> str:
    if not url.isValid() or url.scheme() not in ("http", "https"):
        return ""
    media = _media_link(_web(bytes(url.toEncoded()).decode("ascii")))
    if not media or media[0] != "Spotify":
        return ""
    _, kind, ident = media[2].rsplit("/", 2)
    return f"spotify:{kind}:{ident}"


player = Player("Spotify", destination)
available = player.available
checking = player.checking
launch = player.launch
