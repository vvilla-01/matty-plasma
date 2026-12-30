"""Validate and canonicalize YouTube links before handing them to FreeTube."""

from . import vacuumtube
from .player_bridge import Player

destination = vacuumtube.page
player = Player("FreeTube", destination)
available = player.available
checking = player.checking
launch = player.launch
