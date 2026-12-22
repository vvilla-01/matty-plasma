"""Matty Plugin's per-session app check, independent of local release signatures."""

import re

from . import __version__

_VERSION = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")
_MESSAGES = {
    "app_unverified": "This server requires Android hardware attestation.",
    "app_outdated": "This server requires a newer version of Matty.",
    "app_policy_unknown": "Could not read the server’s app verification policy.",
}


def denial(app):
    """Return a refusal code for /access's app field. Older plugins omit it."""
    if app is None or app == {}:
        return ""
    if not isinstance(app, dict):
        return "app_policy_unknown"
    # The plugin applies its minimum even with app check off. Its plainVersion
    # removes build metadata and pre-release suffixes from the User-Agent.
    minimum = app.get("minimum", "")
    if minimum != "":
        if not isinstance(minimum, str) or not _VERSION.fullmatch(minimum):
            return "app_policy_unknown"
        version = __version__.partition("+")[0].partition("-")[0]
        if not _VERSION.fullmatch(version) or tuple(map(int, version.split("."))) < tuple(
            map(int, minimum.split("."))
        ):
            return "app_outdated"
    mode, state = app.get("check"), app.get("state", "none")
    if mode not in ("off", "report", "require") or state not in ("none", "verified", "unverified"):
        return "app_policy_unknown"
    return "app_unverified" if mode == "require" and state != "verified" else ""


def message(code):
    """Return fixed local text for app policy errors, including subsequent 403 responses."""
    return _MESSAGES.get(code, "") if isinstance(code, str) else ""
