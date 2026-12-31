"""Public, offline configuration, and the private settings of one user."""

import json
import os
import re
import stat
from pathlib import Path
from secrets import token_hex
from urllib.parse import urlsplit, urlunsplit

from .emoji import EMOJI
from .local_files import Opened
from .reactions import valid_pins

QUBES = Path("/var/run/qubes").exists() or Path("/usr/bin/qubesdb-read").exists()
QUBE_ROUTES = ("qubesWeb", "qubesMedia", "qubesYouTube", "qubesDocuments")
DEFAULTS = {
    "mode": "Auto",
    "controller": "Auto",
    "vimKeys": False,
    "tvKeypad": "Predictive",
    "theme": "System",
    "accent": "System",
    # Applies while the OLED theme is on. Other themes leave the picture alone.
    "burnInProtection": True,
    "notifications": True,
    "notifyAllDms": True,
    "notifyAll": False,
    "activityBanners": True,
    "messageSounds": "All",
    "previews": not QUBES,
    "stayOpen": False,
    "confirmLinks": True,
    "disposableLinks": QUBES,
    **dict.fromkeys(QUBE_ROUTES, ""),
    # youTubeApp says which app. This is what an older Matty knows of it, on or off.
    "useVacuumTube": True,
    "youTubeApp": "Automatic",
    "useOpenTubeX": True,
    "useSpotify": True,
    "allowWebRTC": not QUBES,
    "voiceSounds": True,
    "navigationSounds": True,
    "normalizeMedia": True,
    "lockControls": not QUBES,
    "cache": False,
    "preload": False,
    "keepOutbox": False,
    "embedTwitch": False,
    "colorNames": True,
    "showThreadReplies": True,
    "showTyping": True,
    "sendTyping": True,
    "linkPreviews": True,
    "compactMessages": False,
    "enterToSend": True,
    "sendGifsImmediately": False,
    "doubleTapReaction": "heart",
    "quickReactions": [],
    "members": True,
    "autoplayGifs": True,
    "remoteGifs": not QUBES,
    "remember": not QUBES,
    "autoConnect": not QUBES,
}
# Saved only where they differ, and never exported.
# avifPhotos belongs to the server's AVIF test. streamShare is how much of the room beside the
# channel list a live stream takes, in thousandths. 0 leaves it to Matty.
PERSONAL = {"startMinimized": False, "microphone": "", "avifPhotos": False, "streamShare": 0}
# Newer than Matty 0.41.0, which refuses a whole file, with its list of servers, for one
# setting it does not know. Written only where they say something, for a step back to it.
# 0.45.0 knows all of them but notifyAll.
NEWER = ("messageSounds", "useOpenTubeX", "notifyAll")
CHOICES = {
    "controller": ("Auto", "HP MCE", "TV remote", "Keyboard"),
    "tvKeypad": ("Predictive", "Multi-tap", "Digits", "Off"),
    "mode": ("Auto", "Desktop", "Bigscreen"),
    "theme": ("System", "Light", "Dim", "OLED"),
    "accent": ("System", "Blue", "Red"),
    "messageSounds": ("All", "Mentions", "Off"),
    "youTubeApp": ("Automatic", "VacuumTube", "OpenTubeX", "FreeTube", "Browser"),
}


def youtube_app(base, use):
    """The app for YouTube where only the older switch says something, on top of other settings."""
    if use == base["useVacuumTube"]:
        return base["youTubeApp"]
    return "Automatic" if use else "Browser"


def valid_qube_target(value):
    """Empty inherits a route. Only the two disposable forms accept an @ directive."""
    if not isinstance(value, str):
        return False
    if value in ("", "@dispvm"):
        return True
    name = value.removeprefix("@dispvm:")
    return bool(
        re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,30}", name)
        and name.lower() not in ("dom0", "domain-0", "default", "none")
        and not name.lower().endswith("-dm")
    )


def normalize(value):
    """Only accept HTTPS site roots or explicit loopback development servers."""
    value = value.strip().rstrip("/")
    if not value or any(c.isspace() or ord(c) < 32 or c in "\\?#@" for c in value):
        raise ValueError("Enter a server address without credentials, spaces, query or fragment.")
    parsed = urlsplit(value if "://" in value else "https://" + value)
    host = parsed.hostname
    if not host or not re.fullmatch(r"[a-zA-Z0-9._:\-]+", host):
        raise ValueError("Enter a valid server name or IP address.")
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and host in ("127.0.0.1", "localhost", "::1")
    ):
        raise ValueError("Use HTTPS for this server.")
    if (
        not re.fullmatch(r"[/A-Za-z0-9_.~\-]*", parsed.path)
        or ".." in parsed.path.split("/")
        or "." in parsed.path.split("/")
    ):
        raise ValueError("Invalid server path.")
    netloc = "[" + host + "]" if ":" in host else host
    if parsed.port is not None and (parsed.scheme, parsed.port) not in (("https", 443), ("http", 80)):
        netloc += f":{parsed.port}"
    return urlunsplit((parsed.scheme, netloc, parsed.path, "", ""))


def address(value):
    if not value or not re.fullmatch(r"[a-zA-Z0-9._:\[\]-]+", value):
        raise ValueError("Use a Mumble hostname or host:port.")
    uri = urlsplit("//" + value)
    if not uri.hostname or uri.port == 0:
        raise ValueError("Invalid Mumble address.")
    return uri.hostname, uri.port or 64738


def fingerprint(text):
    pin = re.sub(r"[:\s]", "", text).lower()
    if pin and not re.fullmatch("[0-9a-f]{64}", pin):
        raise ValueError("Use a SHA-256 certificate fingerprint (64 hex digits).")
    return pin


def validate(data, *, private=False):
    allowed = {"servers", "default", "settings", "version"}
    if private:
        allowed.update(("accountReactions", "accountFavorites"))
    if not isinstance(data, dict) or set(data) - allowed or data.get("version", 1) != 1:
        raise ValueError("Unknown configuration format.")
    if not isinstance(data.get("servers", []), list) or not isinstance(data.get("settings", {}), dict):
        raise ValueError("Expected a server list and settings object.")
    clean = {"version": 1, "servers": [], "settings": {}}
    seen = set()
    for server in data.get("servers", []):
        if (
            not isinstance(server, dict)
            or not {"name", "url"} <= set(server)
            or set(server) - {"name", "url", "mumble", "sha256"}
            or not all(isinstance(v, str) for v in server.values())
        ):
            raise ValueError("Expected name and url, with optional mumble and sha256.")
        name = server["name"].strip()
        url = normalize(server["url"])
        if not name or len(name) > 80 or url in seen or not name.isprintable():
            raise ValueError("Use a unique server address and a short display name.")
        seen.add(url)
        entry = {"name": name, "url": url}
        if server.get("mumble"):
            address(server["mumble"])
            entry["mumble"] = server["mumble"]
            entry["sha256"] = fingerprint(server.get("sha256", ""))
        elif server.get("sha256"):
            raise ValueError("A certificate pin requires a Mumble address.")
        clean["servers"].append(entry)
    default = data.get("default", "")
    if not isinstance(default, str) or (default and normalize(default) not in seen):
        raise ValueError("The default must be on the server list.")
    clean["default"] = normalize(default) if default else next(iter(s["url"] for s in clean["servers"]), "")
    settings = data.get("settings", {})
    for key, v in settings.items():
        if key == "collapsed":
            if type(v) is not bool or "showThreadReplies" in settings:
                raise ValueError("Invalid or conflicting thread settings.")
            # Older clients saved the grouped default on every personal save.
            # Let it inherit the new default, including any site override.
            # Public defaults and an old inline preference are explicit.
            if private and v:
                continue
            key, v = "showThreadReplies", not v
        if (
            (key not in DEFAULTS and not (private and key in PERSONAL))
            or type(v) is not type(DEFAULTS.get(key, PERSONAL.get(key)))
            or (key == "microphone" and v and not re.fullmatch("[0-9a-f]{64}", v))
            or (key == "streamShare" and not 0 <= v < 1000)
            or (key in QUBE_ROUTES and not valid_qube_target(v))
            or (key in CHOICES and v not in CHOICES[key])
            or (key == "doubleTapReaction" and v and v not in EMOJI)
            or (key == "quickReactions" and not valid_pins(v))
        ):
            raise ValueError("Unknown or invalid setting: " + str(key))
        clean["settings"][key] = v
    if private:
        overrides = data.get("accountReactions", {})
        if not isinstance(overrides, dict) or any(
            not isinstance(key, str)
            or not re.fullmatch("[0-9a-f]{128}", key)
            or not valid_pins(pins, account=True)
            for key, pins in overrides.items()
        ):
            raise ValueError("Invalid account reaction defaults.")
        clean["accountReactions"] = overrides
        favorites = data.get("accountFavorites", {})
        if not isinstance(favorites, dict) or any(
            not isinstance(key, str)
            or not re.fullmatch("[0-9a-f]{128}", key)
            or not isinstance(ident, str)
            or not re.fullmatch("[a-zA-Z0-9]{1,128}", ident)
            for key, ident in favorites.items()
        ):
            raise ValueError("Invalid account favorite reactions.")
        clean["accountFavorites"] = favorites
    return clean


def private_directory(directory, *, levels=1, create=False):
    """Validate Matty's own components below the configured XDG root, in order."""
    root = directory.parents[levels - 1]
    if create:
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
    for part in directory.relative_to(root).parts:
        root = root / part
        if create:
            root.mkdir(mode=0o700, exist_ok=True)
        info = root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise PermissionError("Matty requires folders owned and writable only by your account.")


def _owned_file(info):
    return stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and info.st_nlink == 1


def read_regular(path, limit, *, private_levels=0):
    """Bound the actual read, including when a file changes after the size check."""
    if private_levels:
        private_directory(path.parent, levels=private_levels)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Choose a regular file, without links.")
    if private_levels and (not _owned_file(info) or info.st_mode & 0o022):
        raise PermissionError("Matty requires files owned and writable only by your account.")
    if info.st_size > limit:
        raise ValueError("File too large.")
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_NOCTTY
    with os.fdopen(os.open(path, flags), "rb") as stream:
        current = os.fstat(stream.fileno())
        if not os.path.samestat(info, current) or current.st_ctime_ns != info.st_ctime_ns:
            raise ValueError("File changed before opening.")
        data = stream.read(info.st_size + 1)
        if len(data) != info.st_size or os.fstat(stream.fileno()).st_ctime_ns != info.st_ctime_ns:
            raise ValueError("File changed while reading.")
        return data


def unlink_private(path, *, levels=1):
    try:
        private_directory(path.parent, levels=levels)
        path.unlink(missing_ok=True)
    except FileNotFoundError:
        pass


def read(path, *, private=False):
    """path is also a file that the person opened, which has no name to open again."""
    if isinstance(path, Opened):
        raw = path.read(256000)
    else:
        raw = read_regular(path, 256000, private_levels=1 if private else 0)
    try:
        return validate(json.loads(raw.decode("utf-8")), private=private)
    except RecursionError as exc:
        raise ValueError("Configuration is too deeply nested.") from exc


def atomic(path, content):
    private_directory(path.parent, create=True)
    # Keep creation, rename and cleanup relative to the same directory descriptor.
    directory = os.open(path.parent, os.O_DIRECTORY | os.O_PATH | os.O_NOFOLLOW)
    try:
        try:
            target = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            target = None
        if target and not _owned_file(target):
            raise FileExistsError("Choose a new filename. This file is linked or protected.")
        name = ".matty-" + token_hex(16)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        fd = os.open(name, flags, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, path.name, src_dir_fd=directory, dst_dir_fd=directory)
        except BaseException:
            os.unlink(name, dir_fd=directory)
            raise
    finally:
        os.close(directory)


class Config:
    # The RPM launcher separates KConfig's writable directory from desktop settings.
    settings_root = None

    def __init__(self, path=None, template=False):
        self.path = (
            self.settings_root or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        ) / "matty-plasma/settings.json"
        self.template = template
        self.warning = ""
        self.settings = dict(DEFAULTS, quickReactions=[], **PERSONAL)
        self.account_reactions = {}
        self.account_favorites = {}
        self.servers = []
        self.default = ""
        paths = [Path("/etc/xdg/matty-plasma/defaults.json")]
        if path:
            paths.append(path)
        if not template:
            paths.append(self.path)
        for file in paths:
            # What the last of them, the one that is saved, is laid over.
            self.inherited = self.settings.copy()
            try:
                self.load(read(file, private=file == self.path))
            except FileNotFoundError:
                continue
            except (OSError, ValueError) as e:
                self.warning = f"Cannot load {file.name}. {e}"
        if self.warning:
            self.settings["autoConnect"] = False
        if not (self.settings["remember"] and self.settings["autoConnect"]):
            self.settings["startMinimized"] = False

    @property
    def resume_file(self):
        return self.path.with_name("last-session")

    @property
    def dismissed_file(self):
        return self.path.with_name("dismissed-notifications")

    def _logins(self):
        # One normalized URL per line. A 0.5 last-session file is already a
        # single-entry list. This private marker is never exported as defaults.
        if self.template:
            return []
        try:
            text = read_regular(self.resume_file, 256000, private_levels=1).decode("utf-8")
        except (OSError, ValueError):
            return []
        known = {s["url"] for s in self.servers}
        return list(dict.fromkeys(url for url in text.splitlines() if url in known))

    @property
    def resume_sites(self):
        if (
            self.template
            or self.warning
            or not (self.settings["remember"] and self.settings["autoConnect"])
        ):
            return []
        return self._logins()

    @property
    def resume_site(self):
        return next(iter(self.resume_sites), "")

    def set_logins(self, sites):
        if self.template:
            return
        known = {s["url"] for s in self.servers}
        ordered = dict.fromkeys(site for site in sites if site in known)
        if ordered and self.settings["remember"]:
            atomic(self.resume_file, "\n".join(ordered).encode("utf-8"))
        else:
            unlink_private(self.resume_file)

    def last_login(self, site):
        self.set_logins([site])

    def clear_login(self, site=None):
        self.set_logins([url for url in self._logins() if url != site] if site else [])

    def load(self, data):
        new = data["settings"]
        if "youTubeApp" not in new and "useVacuumTube" in new:
            self.settings["youTubeApp"] = youtube_app(self.settings, new["useVacuumTube"])
        self.settings.update(new)
        if "accountReactions" in data:
            self.account_reactions = data["accountReactions"]
        if "accountFavorites" in data:
            self.account_favorites = data["accountFavorites"]
        self.default = data["default"]
        self.servers = data["servers"]

    def _data(self, personal):
        settings = self.settings.copy()
        for key, default in PERSONAL.items():
            if not personal or settings[key] == default:
                del settings[key]
        for key in NEWER:
            if settings[key] == DEFAULTS[key] == self.inherited[key]:
                del settings[key]
        # The older switch says enough for the browser and for the app that Matty picks.
        if all(
            youtube_app(base, settings["useVacuumTube"]) == settings["youTubeApp"]
            for base in (DEFAULTS, self.inherited)
        ):
            del settings["youTubeApp"]
        data = {"version": 1, "servers": self.servers, "default": self.default, "settings": settings}
        if personal and self.account_reactions:
            data["accountReactions"] = self.account_reactions
        if personal and self.account_favorites:
            data["accountFavorites"] = self.account_favorites
        data = validate(data, private=personal)
        return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()

    def public(self):
        """What an export holds: servers and settings, nothing about an account."""
        return self._data(False)

    def save(self):
        data = self._data(not self.template)
        if not self.template:
            atomic(self.path, data)
