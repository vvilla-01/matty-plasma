"""The oldest Mattermost a plugin bundle asks for, read without unpacking it to the disk."""

import json
import re
import zlib

_VERSION = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")
_BLOCK = 512
_UNPACKED = 512 * 1024 * 1024
_PLUGIN_JSON = 4 * 1024 * 1024


class _Unpacked:
    """A gzip file's content, a piece at a time and never more than a limit in all."""

    def __init__(self, data, limit):
        self.gzip = zlib.decompressobj(wbits=zlib.MAX_WBITS | 16)
        self.data = data
        self.left = limit
        self.ready = b""

    def take(self, size, keep=True):
        """The next size bytes, or only pass over them. Raises ValueError when there are fewer."""
        if size > self.left:
            raise ValueError("Too large")
        self.left -= size
        parts = []
        while size:
            if not self.ready:
                self.ready = self.gzip.decompress(self.data, 1 << 20)
                self.data = self.gzip.unconsumed_tail
                if not self.ready:
                    raise ValueError("Cut short")
            part, self.ready = self.ready[:size], self.ready[size:]
            size -= len(part)
            if keep:
                parts.append(part)
        return b"".join(parts)


def _text(field):
    return field.partition(b"\0")[0].decode("utf-8", "replace")


def _plugin_json(unpacked):
    while True:
        header = unpacked.take(_BLOCK)
        name = _text(header[:100])
        if not name:
            return None
        size = int(_text(header[124:136]).strip() or "x", 8)
        if size < 0:
            return None
        if header[156:157] in (b"0", b"\0") and name.removeprefix("./").partition("/")[2] == "plugin.json":
            return unpacked.take(size) if size <= _PLUGIN_JSON else None
        unpacked.take(-(-size // _BLOCK) * _BLOCK, keep=False)


def version(value):
    """Three numbers to compare, or None. A pre-release counts as its release."""
    value = value.strip().partition("-")[0] if isinstance(value, str) else ""
    return tuple(map(int, value.split("."))) if _VERSION.fullmatch(value) else None


def minimum(data, limit=_UNPACKED):
    """min_server_version of the plugin.json in a bundle, or "" when it names none that reads.

    Mattermost looks at it only after it has taken the running plugin away.
    """
    try:
        raw = _plugin_json(_Unpacked(data, limit))
        plugin = json.loads(raw) if raw else None
    except (ValueError, zlib.error, RecursionError):
        return ""
    value = plugin.get("min_server_version") if isinstance(plugin, dict) else None
    return value.strip() if isinstance(value, str) and _VERSION.fullmatch(value.strip()) else ""
