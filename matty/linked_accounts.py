"""The reader's own Twitch, Steam and Hytale accounts, connected to the server they are signed in to.

The reader signs in with their own browser, where the service knows them already. Matty is never
in between: it opens the address that the server made, and the server's page hands the answer
back through an address that only Matty opens (SCHEME). That answer is worth nothing by itself.
The server takes it only from the session that asked for it, and Matty hands on only the answer
to a sign-in that it started here, and only to the server whose page gave it back. Matty itself
never logs or saves an answer, its code or its state, or puts one into an error or a notice.
docs/security.md says where the desktop can keep the address that brought it.
"""

import re
import time
from collections import namedtuple
from urllib.parse import parse_qs, quote, unquote, urlsplit

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from .server_json import line

SCHEME = "ceo.villa.mattyplasma"
# The server's page writes itself in front of what the service said (from).
LINK = re.compile(
    re.escape(SCHEME) + r":/(twitch|steam|hytale)\?from=([A-Za-z0-9\-._~%]{1,2048})"
    r"&([A-Za-z0-9\-._~!$&'()*+,;=:@/?%]{1,7168})"
)
LINK_MOST = 10_000  # Longer than any address that LINK takes.
# What KDE's opener writes out in an address, as people read it: spaces and letters beyond ASCII.
READABLE = re.compile(r"[ \u0080-\ud7ff\ue000-\U0010ffff]+")
STATE = re.compile(r"[0-9a-f]{64}")
KEYLESS = (4, 11)  # From this version the server leaves the stream key out when asked.
BROWSER = (4, 16)  # From this version it can hand a sign-in back from the reader's browser.
LASTS = 600  # Seconds the server keeps a sign-in for.
CALLBACK = "/plugins/ceo.villa.matty/api/v1/{}/callback"
ADDRESS_MOST = 8192

# home: where its sign-in begins, a host and a path. Without a path it is any one there or at a host under it.
# back: the parameter that says where it ends.
Service = namedtuple("Service", "title home back prompt shows keeps gone")
SERVICES = {
    "twitch": Service(
        "Twitch",
        ("id.twitch.tv", "/oauth2/authorize"),
        "redirect_uri",
        "Show when you are live on Twitch",
        "Everyone who can open {name} here sees which Twitch channel is yours. While you are live on "
        "Twitch, everyone here sees your title, category, viewers and picture. Your time live on Twitch "
        "counts on the airtime boards.",
        " and your Twitch hours",
        "Twitch is disconnected, and your Twitch hours are off the boards.",
    ),
    "steam": Service(
        "Steam",
        ("steamcommunity.com", "/openid/login"),
        "openid.return_to",
        "Show your Steam status and game",
        "Everyone who can open {name} here sees your Steam name, whether you are online, and your game "
        "if your Steam profile is public.",
        "",
        "Steam is disconnected. {name} has deleted your Steam ID and name.",
    ),
    "hytale": Service(
        "Hytale",
        ("hytale.com", ""),
        "redirect_uri",
        "Show your Hytale name",
        "Everyone who can open {name} here sees the Hytale username you pick, so friends can find you "
        "in the game.",
        "",
        "Hytale is disconnected. {name} has deleted your Hytale username and profile ID.",
    ),
}
STATES = {"online": "Online", "busy": "Busy", "away": "Away", "offline": "Offline"}
ODD = "The server’s answer could not be read, so nothing was opened."
LATE = "That took longer than ten minutes. Press Connect to start again."
NOT_OURS = (
    "Matty is not waiting for this sign-in, so it connected nothing. To connect an account, "
    "press Connect in Connected accounts."
)

Pending = namedtuple("Pending", "service state url until")


def _map(value):
    return value if isinstance(value, dict) else {}


def reaches(version, least):
    """Whether a version of the plugin is at least this one, given as (major, minor)."""
    numbers = re.match(r"(\d{1,8})\.(\d{1,8})", version)
    return bool(numbers) and tuple(map(int, numbers.groups())) >= least


def encoded(link):
    """An address from the browser as the server's page wrote it, whichever opener handed it on."""
    # Encoding makes no address shorter, so one that is longer than this never matches.
    if not isinstance(link, str) or len(link) > LINK_MOST:
        return ""
    return READABLE.sub(lambda part: quote(part[0]), link)


def opened(link):
    """The service, the page that gave it back and what the service said, of an address from the browser."""
    match = LINK.fullmatch(encoded(link))
    return (match[1], unquote(match[2]), match[3]) if match else None


def _only(query, name):
    values = parse_qs(query, keep_blank_values=True).get(name, [])
    return values[0] if len(values) == 1 else ""


def _place(address):
    """What has to be the same for two addresses to be one place: all but the query. Or nothing."""
    try:
        url = urlsplit(address)
        port = url.port
        # A server may write its own name with other letters. Matty has it as the network does.
        host = (url.hostname or "").encode("idna").decode("ascii")
    except ValueError:
        return None
    if url.scheme not in ("https", "http") or not host or url.username is not None or url.fragment:
        return None
    return url.scheme, host, port or (443 if url.scheme == "https" else 80), url.path


def _starts(start, home):
    """Whether a sign-in begins at the service itself, by the web's own port."""
    host, path = home
    if not start or start[0] != "https" or start[2] != 443:
        return False
    return start[1::2] == home if path else start[1] == host or start[1].endswith("." + host)


def _shown(address):
    url = urlsplit(address)
    return url.netloc + url.path.partition("/plugins/")[0].rstrip("/")


def begin(service, answer, base):
    """The address to open and the state in it. ValueError with a sentence where nothing may be opened.

    The sign-in has to end at the server that was asked. It could otherwise be one for somebody
    else's account on another server, and Matty would hand the reader's answer to whoever began it.
    """
    known = SERVICES[service]
    answer = _map(answer)
    url = answer.get("url")
    if (
        answer.get("returnTo") != SCHEME
        or not isinstance(url, str)
        or len(url) > ADDRESS_MOST
        or not re.fullmatch(r"[!-~]+", url)
        or "\\" in url
    ):
        raise ValueError(ODD)
    if not _starts(_place(url), known.home):
        raise ValueError(ODD)
    back = _only(urlsplit(url).query, known.back)
    ends, path = _place(back), CALLBACK.format(service)
    if not ends or not ends[3].endswith(path):
        raise ValueError(ODD)
    if ends != _place(base + path):
        theirs, here = _shown(back), _shown(base)
        raise ValueError(
            f"This server names {theirs} as its address, and you are signed in at {here}. "
            f"{known.title} can only be connected at the server’s own address, so nothing was opened. "
            f"Sign in to Matty at {theirs}, or connect it there in a browser."
        )
    # Steam sends back the address it was given, with the state in it.
    state = _only(urlsplit(back if service == "steam" else url).query, "state")
    if not STATE.fullmatch(state):
        raise ValueError(ODD)
    return url, state


class LinkedAccounts(QObject):
    changed = Signal()
    browse = Signal(str)  # An address to open in the reader's browser.
    returned = Signal()  # The reader is back from it.
    said = Signal(str)  # What became of a sign-in while its page is not open.
    rested = Signal()  # Nothing is awaited any more.

    def __init__(self, plugin):
        super().__init__(plugin)
        self.plugin = plugin
        self._ticket = self._try = 0
        self._late = QTimer(self, singleShot=True)
        self._late.timeout.connect(self._ran_out)
        self._pending = None
        self._finishing = set()  # The answers that the server has now. Also without the page.
        self._handed = None  # The last answer that was handed on, by its service and state.
        self._forget()
        plugin.changed.connect(self.changed)

    def _forget(self):
        self._ticket += 1  # Answers about what was shown are too late now.
        self._shown = False
        self._me = None
        self._problem = self._told = ""
        self._working = {}  # What is done about a service right now.

    def clear(self):
        """The server is gone, or what the reader may do there."""
        self._finishing = set()
        self._drop_pending()
        self._forget()
        self.changed.emit()

    shown = Property(bool, lambda self: self._shown, notify=changed)
    loading = Property(
        bool, lambda self: self._shown and self._me is None and not self._problem, notify=changed
    )
    problem = Property(str, lambda self: self._problem, notify=changed)
    told = Property(str, lambda self: self._told, notify=changed)
    # The service whose sign-in is open in the browser.
    waiting = Property(str, lambda self: self._pending.service if self._pending else "", notify=changed)

    @property
    def awaited(self):
        """Whether an answer comes back here, from the browser or then from the server."""
        return bool(self._pending or self._finishing)

    @Property(str, notify=changed)
    def waitingTitle(self):
        return SERVICES[self._pending.service].title if self._pending else ""

    @Property(bool, notify=changed)
    def canConnect(self):
        return self.plugin.access == "linked" and reaches(self.plugin.version, BROWSER)

    @Property(str, notify=changed)
    def note(self):
        """Why nothing can be connected here, if that is so."""
        version = self.plugin.version
        if self.plugin.access != "linked":
            return "Connecting an account is for people who have linked their stream."
        if not reaches(version, BROWSER):
            return (
                f"To connect accounts from Matty, this server needs Matty Plugin 4.16.0. It has {version}. "
                "Until then, connect them on the server’s website."
                + (" They show here as well." if reaches(version, KEYLESS) else "")
            )
        if self._me is not None and not self._rows():
            return "This server has no accounts to connect."
        return ""

    @Property(bool, notify=changed)
    def outdated(self):
        """Whether the reader could connect one here if the server were newer."""
        return self.plugin.access == "linked" and not reaches(self.plugin.version, BROWSER)

    @Property(str, notify=changed)
    def website(self):
        return self.plugin.api.base

    def _held(self, service, me=None):
        """The reader's own document about one service. Nothing of one that an admin keeps them from."""
        held = _map(_map(self._me if me is None else me).get(service))
        return {} if held.get("blocked") is True else held

    def _name(self, service, me=None):
        """Their name there, None while nothing is connected."""
        held = self._held(service, me)
        if service == "twitch":
            login = line(held.get("login"), 60)
            return (line(held.get("displayName"), 120) or login) if login else None
        return line(held.get("name"), 120) if held.get("connected") is True else None

    def _line(self, service, held):
        if held.get("live") is True:
            return "Live now"
        if held.get("available") is not True:
            return SERVICES[service].title + " is switched off here"
        if service != "steam":
            return ""
        if held.get("hidden") is True:
            return "Your profile is private, so people here see you as offline"
        steam = self.plugin.steam_of(self.plugin.api.my_id)
        if steam.get("inGame") is True:
            game = line(steam.get("game"), 120)
            return f"Playing {game}" if game else "In a game"
        return STATES.get(steam.get("state"), "")

    def _rows(self):
        rows = []
        for service, known in SERVICES.items():
            held, name = self._held(service), self._name(service)
            row = dict(
                service=service,
                title=known.title,
                name=name or "",
                step="",
                working=self._working.get(service, ""),
            )
            if name is not None:
                about = " · ".join(filter(None, (name, self._line(service, held))))
                row |= dict(about=about or "Connected", step="disconnect")
            elif self.plugin.access != "linked" or not held:
                continue
            elif held.get("available") is True:
                able = self.canConnect
                row |= dict(about=known.prompt if able else "Not connected", step="connect" if able else "")
            elif _map(self._me).get("isAdmin") is True:
                problem = (
                    line(held.get("problem"), 300) or known.title + " is not set up on this server yet."
                )
                row |= dict(about="Not available: " + problem)
            else:
                continue
            rows.append(row)
        return rows

    rows = Property("QVariantList", _rows, notify=changed)

    @Property("QVariantList", notify=changed)
    def lost(self):
        """Accounts of the reader's that somebody else connected since, until they have seen it."""
        rows = []
        for service, known in SERVICES.items():
            lost = self._held(service).get("lost")
            if not isinstance(lost, dict):
                continue
            name = line(lost.get("login" if service == "twitch" else "name"), 120)
            whose = f"Your {known.title} account {name}" if name else f"Your {known.title} account"
            rows.append(
                dict(
                    service=service,
                    words=f"{whose} was connected to another Mattermost account. If that was not you, tell an admin.",
                )
            )
        return rows

    @Slot(str, result=str)
    def shows(self, service):
        """What connecting it shows, and to whom."""
        return SERVICES[service].shows.format(name=self.plugin.name) if service in SERVICES else ""

    @Slot(str, result=str)
    def warning(self, service):
        """What disconnecting it does."""
        if service not in SERVICES:
            return ""
        known, name = SERVICES[service], self._name(service)
        whose = f"Your {known.title} account, {name}," if name else f"Your {known.title} account"
        return f"{whose} is connected to {self.plugin.name}. Disconnecting removes it{known.keeps}."

    # Reading.

    @Slot()
    def show(self):
        plugin = self.plugin
        self._forget()
        if plugin.available and not plugin.demoMode and not plugin.appBlocked:
            self._shown = True
            self._read()
        self.changed.emit()

    @Slot()
    def hide(self):
        """The page is gone. A sign-in in the browser goes on without it."""
        self._forget()
        self.changed.emit()

    def heard(self):
        """The server says that something about the reader changed."""
        if self._shown:
            self._read()

    def _read(self, then=None):
        """then gets what was read, or None. It is told even if the page is gone by then."""
        # An older server would send the stream key along, and Matty never asks for that.
        if not reaches(self.plugin.version, KEYLESS):
            self._me = {}
            return
        ticket = self._ticket

        def read(data, error, *_):
            me = None if error else {name: _map(data).get(name) for name in (*SERVICES, "isAdmin")}
            if ticket == self._ticket:
                if me is not None:
                    self._me = me
                    if self._pending and self._name(self._pending.service) is not None:
                        self._drop_pending()  # Done somewhere else meanwhile.
                elif self._me is None:
                    self._problem = error
            if then:
                then(me)
            self.changed.emit()

        self.plugin._request("GET", "/me?key=no", read, lasting=True)

    # Connecting.

    @Slot(str)
    def start(self, service):
        """Ask the server for a sign-in, and open it in the reader's browser."""
        if service not in SERVICES or not self._shown or service in self._working or not self.canConnect:
            return
        self._handed = None
        self._drop_pending()
        self._problem = self._told = ""
        self._working[service] = "Opening your browser…"
        self._try += 1
        ticket, attempt = self._ticket, self._try

        def started(data, error, *_):
            if ticket != self._ticket:
                return
            self._working.pop(service, None)
            if attempt == self._try:
                try:
                    if error:
                        raise ValueError(error)
                    url, state = begin(service, data, self.plugin.api.base)
                except ValueError as exc:
                    self._problem = str(exc)
                else:
                    self._pending = Pending(service, state, url, time.monotonic() + LASTS)
                    self._late.start(LASTS * 1000)
                    self.browse.emit(url)
            self.changed.emit()

        self.plugin._request("POST", f"/{service}/app-connect", started, {"returnTo": SCHEME}, lasting=True)
        self.changed.emit()

    @Slot()
    def reopen(self):
        """The reader closed the browser's page."""
        if self._pending:
            self.browse.emit(self._pending.url)

    @Slot()
    def cancel(self):
        """The reader changed their mind. What still comes back is not theirs any more."""
        self._try += 1
        self._drop_pending()
        self.changed.emit()

    def _drop_pending(self):
        self._late.stop()
        self._pending = None
        if not self.awaited:
            self.rested.emit()

    def _ran_out(self):
        self._drop_pending()
        self._problem = LATE
        self.changed.emit()

    def finish(self, service, source, query, here=True):
        """The answer came back from the browser. False if it is not to the sign-in that is waited for.

        source is the page that gave it back. Another server's is refused even with the right state:
        this server chose the state, and could have taken one that waits there for somebody else.
        here is whether the reader looks at this server now, and can be shown its page.
        """
        state, ends = _only(query, "state"), _place(source)
        if not ends or ends != _place(self.plugin.api.base + CALLBACK.format(service)):
            return False
        if self._handed == (service, state):
            return True  # The browser's page has a button too. Once was enough.
        pending = self._pending
        # The clock of a computer that slept can be ahead of the timer.
        if (
            not pending
            or pending.service != service
            or time.monotonic() > pending.until
            or state != pending.state
        ):
            return False
        answer = object()
        self._finishing.add(answer)
        self._handed = service, state
        self._drop_pending()
        if here and not self._shown:
            self.show()
        title = SERVICES[service].title
        ticket = None
        if self._shown:
            ticket = self._ticket
            self._problem = self._told = ""
            self._working[service] = "Connecting…"

        def tell(words, worked):
            self._finishing.discard(answer)
            if ticket != self._ticket:
                self.said.emit(words)  # The page is gone, so say it where the reader is now.
            else:
                self._working.pop(service, None)
                if worked:
                    self._told = words
                else:
                    self._problem = words
            self.changed.emit()
            if not self.awaited:
                self.rested.emit()

        def finished(data, error, status, *_):
            def settled(me):
                name = None if me is None else self._name(service, me)
                if name is not None:
                    tell(f"{title} is connected as {name}." if name else f"{title} is connected.", True)
                elif error or me is not None:
                    tell(error or "The server did not say whether it worked. Try again in a moment.", False)
                else:
                    tell(f"{title} is connected.", True)

            if error and status and _map(data).get("code") != "expired":
                tell(error, False)
            else:
                # Without an answer, or when it was used already, it may have worked all the same.
                self._read(settled)

        self.plugin._request("POST", f"/{service}/app-finish", finished, {"query": query}, lasting=True)
        self.changed.emit()
        if here:
            self.returned.emit()
        return True

    # Taking it back.

    def _act(self, service, method, path, done):
        if service not in SERVICES or not self._shown or service in self._working:
            return
        self._problem = self._told = ""
        self._working[service] = "Working…"
        ticket = self._ticket

        def answered(data, error, *_):
            if ticket != self._ticket:
                return
            self._working.pop(service, None)
            if error:
                self._problem = error
            else:
                self._told = done
                self._read()
            self.changed.emit()

        self.plugin._request(method, f"/{service}/{path}", answered, lasting=True)
        self.changed.emit()

    @Slot(str)
    def remove(self, service):
        done = SERVICES[service].gone.format(name=self.plugin.name) if service in SERVICES else ""
        self._act(service, "DELETE", "link", done)

    @Slot(str)
    def dismiss(self, service):
        self._act(service, "POST", "notice", "")


def deliver(client, link):
    """Matty was opened with an address from the browser. Hand it to the account that waits for it."""
    answer = opened(link)
    if answer and any(plugin.linkedAccounts.finish(*answer, here) for plugin, here in client.panels()):
        return True
    client.feedback.emit(NOT_OURS)
    return False
