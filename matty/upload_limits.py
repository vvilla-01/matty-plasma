"""Separate server upload policy from local input and decoder budgets."""

MIB = 1024 * 1024
MAX_UPLOAD = 256 * MIB
MAX_RECORDING = 1024 * MIB
DEFAULT_TARGET = 100 * MIB
LARGE_FILE = 8 * MIB


def server_limit(value):
    """Mattermost client config normally returns MaxFileSize as a decimal byte count."""
    if isinstance(value, str) and 0 < len(value) <= 20 and value.isascii() and value.isdecimal():
        value = int(value)
    return value if type(value) is int and 0 < value < 2**63 else None


def effective_limit(server_bytes):
    return min(MAX_UPLOAD, server_bytes or MAX_UPLOAD)


def size_text(size):
    if size < 1024:
        return f"{size} bytes"
    if size < MIB:
        return f"{size / 1024:g} KiB"
    return f"{size / MIB:g} MiB"


def over_limit(limit):
    return f"This file exceeds the {size_text(limit)} upload limit."
