"""One isolated Twitch player. The browser only sees a short-lived player ticket."""

import re
import weakref
from urllib.parse import urlsplit

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from .config import normalize
from .window_tie import lower

LOGIN = re.compile(r"[a-z0-9_]{1,25}")
PLAYER = "/plugins/ceo.villa.matty/api/v1/twitch/player?t="
TICKET = re.compile(r"([a-z0-9_]{1,25})\.[0-9]{1,15}\.[a-f0-9]{32}")
SITE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
WINDOW = re.compile(r"[A-Za-z0-9-]{1,64}")
VERSION = re.compile(r"(\d{1,8})\.(\d{1,8})\.(\d{1,8})(?:\+[a-zA-Z0-9.-]+)?", re.ASCII)


def site_host(base):
    """Only direct HTTPS. The plugin also accepts two loopback development names."""
    if not isinstance(base, str) or not base.startswith("https://") or len(base) > 3900:
        return ""
    try:
        if normalize(base) != base:
            return ""
        site = urlsplit(base)
        host = site.hostname
        if host in ("localhost", "127.0.0.1") and site.port != 0:
            return host
        if site.port is not None or not host or len(host) > 253:
            return ""
        labels = host.split(".")
        if not all(SITE.fullmatch(label) for label in labels):
            return ""
        # Reject numeric and hexadecimal IP aliases as well as ordinary IPs.
        if len(labels) < 2 or re.fullmatch(r"[0-9]+|0x[a-f0-9]+", labels[-1]):
            return ""
        return host
    except ValueError:
        return ""


def player_url(base, login, answer):
    """Rebuild the plugin route on our own server, never follow a returned URL."""
    if not isinstance(answer, dict) or not isinstance(login, str) or not LOGIN.fullmatch(login):
        return ""
    parent, path = answer.get("parent"), answer.get("url")
    if (
        not isinstance(parent, str)
        or not parent
        or not parent.isascii()
        or parent.lower() != site_host(base)
    ):
        return ""
    if not isinstance(path, str) or len(path) > 160 or not path.startswith(PLAYER):
        return ""
    ticket = TICKET.fullmatch(path[len(PLAYER) :])
    return base + path if ticket and ticket[1] == login else ""


def player_line(url, tv, below=""):
    """Revalidate both ends of the pipe. A ticket must never become a browser argument.

    below names Matty's window for the compositor, so that the player stays above it.
    """
    base, _, value = url.partition(PLAYER)
    if not site_host(base) or not TICKET.fullmatch(value):
        raise ValueError("Invalid Twitch player address.")
    if below:
        if tv or not WINDOW.fullmatch(below):
            raise ValueError("Invalid window name.")
        return b"PlayerOver " + f"{below} {url}\n".encode("ascii")
    # The first word names this exchange. Its helper answers and can be put away.
    return (b"PlayerTV " if tv else b"Player ") + url.encode("ascii") + b"\n"


def supports(plugin):
    version = VERSION.fullmatch(plugin.version)
    return bool(
        plugin.enabled
        and not plugin.demoMode
        and version
        and tuple(map(int, version.groups())) >= (4, 6, 0)
        and plugin.twitchEmbed
        and site_host(plugin.api.base)
    )


def listed(stream, login):
    return stream.get("source") == "twitch" and stream.get("twitchLogin") == login


def live(plugin, login):
    return any(listed(s, login) for s in plugin.streams)


class Twitch(QObject):
    """The player keeps its own window. Matty's window holds the controls that lead back to it."""

    changed = Signal()
    detailsChanged = Signal()
    returnRequested = Signal()
    active = Property(bool, lambda s: s._owner is not None, notify=changed)
    waiting = Property(bool, lambda s: s.active and s._browser is None, notify=changed)
    playing = Property(bool, lambda s: s._browser is not None, notify=changed)
    muted = Property(bool, lambda s: s._muted, notify=changed)
    login = Property(str, lambda s: s._login, notify=changed)
    site = Property(str, lambda s: s._owner.site if s._owner else "", notify=changed)
    title = Property(str, lambda s: str(s._stream().get("title") or s._login), notify=detailsChanged)
    picture = Property(str, lambda s: s._picture(), notify=detailsChanged)

    def __init__(self, client):
        super().__init__(client)
        self.client = weakref.proxy(client)
        self._owner = self._browser = self._tie = None
        self._login = ""
        self._muted = self._aside = self._hushed = False
        self._still = ""
        self._serial = 0
        self._timeout = QTimer(self, singleShot=True, interval=20000)
        self._timeout.timeout.connect(self._timeout_error)
        client.panelChanged.connect(self._check)
        client.prefs.connect(self._check)
        client.playbackChanged.connect(self._playback)
        client.accountEnded.connect(self._ended)

    def owns(self, plugin):
        return self._owner is not None and plugin is self._owner.plugin

    def _stream(self):
        if not self._owner:
            return {}
        return next((s for s in self._owner.plugin.streams if listed(s, self._login)), {})

    def _picture(self):
        """The still the server already offers for this stream. The player's own picture stays with it."""
        if not self._browser:
            return ""
        # Keep the last one while the next is on its way.
        self._still = self._owner.plugin.preview("stream", self._stream().get("handle", "")) or self._still
        return self._still

    def _ended(self, serial):
        if self._owner and self._owner.serial == serial:
            self.stop()

    def _playback(self):
        if self.active and self.client.playback.active:
            self.stop()

    def _timeout_error(self):
        if self.waiting:
            self._failed("The Twitch player request timed out. Select the stream to try again.")

    def _failed(self, message):
        self.stop()
        self.client.feedback.emit(message)

    def _enabled(self):
        settings = self.client.settings
        return settings["embedTwitch"] and not settings["disposableLinks"]

    def _foreground(self):
        window = getattr(self.client, "window", None)
        return self.client._active is self._owner and (
            window is None or (window.isVisible() and window.windowState() != Qt.WindowMinimized)
        )

    def _valid(self):
        owner = self._owner
        if not owner or not self._enabled() or owner.closed or self.client.template:
            return False
        p = owner.plugin
        api = p.api
        return bool(
            (self._browser or self._foreground())
            and api.epoch == self._epoch
            and api.base == owner.site
            and api.my_id
            and api.token
            and not api.offline
            and not api.demo
            and supports(p)
            and live(p, self._login)
        )

    def _check(self):
        if self.active and not self._valid():
            self.stop()

    def _snapshot(self):
        # Let the authenticated request finish handling an explicit 403 first.
        if self.waiting:
            QTimer.singleShot(0, self, self._check)
        else:
            self._check()
            self.detailsChanged.emit()

    def _told(self, letter):
        """What the player's window says about itself. See PlayerProcess.REPLIES."""
        if letter == "A":
            # Only once each time it was in front. Later ones could take the screen from another app.
            if not self._aside:
                self._aside = True
                self.returnRequested.emit()
        elif not self._hushed and self._muted != (letter == "M"):
            self._muted = letter == "M"
            self.changed.emit()

    @Slot()
    def present(self):
        if self._browser:
            self._aside = False
            self._browser.present()

    @Slot()
    def toggleMute(self):
        if self._hushed:
            self._muted = not self._muted
            self.changed.emit()
        elif self._browser:
            self._browser.unmute() if self._muted else self._browser.protectOutput()

    def hush(self, on):
        """Silent while someone dictates. Their own choice stays as it is, and can change meanwhile."""
        if not self._browser or self._hushed == on:
            return
        self._hushed = on
        if not self._muted:
            self._browser.protectOutput() if on else self._browser.unmute()

    @Slot(result=bool)
    def protectOutput(self):
        if not self.active:
            return False
        if self._hushed:
            self._muted = True
            self.changed.emit()
        elif self._browser:
            self._browser.protectOutput()
        else:
            # A pending ticket could otherwise open an external player that
            # has no connection to our mute controls.
            self.stop()
        return True

    @Slot()
    def stop(self):
        self._serial += 1
        self._timeout.stop()
        if self._owner:
            plugin = self._owner.plugin
            plugin.changed.disconnect(self._snapshot)
            plugin.cardsChanged.disconnect(self._snapshot)
            plugin.imagesChanged.disconnect(self.detailsChanged)
        self._owner = None
        self._login = ""
        self._muted = self._aside = self._hushed = False
        self._still = ""
        browser, self._browser = self._browser, None
        if browser:
            browser.close()
        tie, self._tie = self._tie, None
        if tie:
            tie.close()
        self.changed.emit()
        self.detailsChanged.emit()
        self.client._schedule_trim()

    def _outside(self, picked=False):
        url = "https://www.twitch.tv/" + self._login
        # The player's own button counts wherever Matty is. A late answer to a request does not.
        current = self._browser is not None or self._foreground()
        self.stop()
        if current and picked:
            # Its button says Twitch, also where another app takes such links.
            self.client.openLinkIn(url, "Browser")
        elif current:
            self.client.openLink(url)

    @Slot(str)
    def watch(self, login):
        c = self.client
        owner = c._active
        if (
            c.template
            or c.isDemo
            or not c.signedIn
            or not owner
            or owner.closed
            or owner.plugin is not c.plugin
            or owner.api.offline
            or owner.api.demo
            or not owner.api.token
            or owner.api.base != owner.site
            or not owner.api.my_id
            or not LOGIN.fullmatch(login)
            or not live(c.plugin, login)
        ):
            return
        if not self._enabled() or not supports(c.plugin):
            c.openLink("https://www.twitch.tv/" + login)
            return
        if self.owns(c.plugin) and self._login == login:
            # As with a native live stream, choosing it again brings it back.
            return self.stop() if self.waiting else self.present()
        self.stop()
        self._owner = owner
        self._epoch = owner.api.epoch
        self._login = login
        serial = self._serial
        plugin = owner.plugin
        plugin.changed.connect(self._snapshot)
        plugin.cardsChanged.connect(self._snapshot)
        plugin.imagesChanged.connect(self.detailsChanged)
        self._timeout.start()
        self.changed.emit()

        def finished(outside, error):
            if serial != self._serial:
                return
            if outside:
                return self._outside(picked=True)
            # Only a self-closing player should restore its workspace. Stop,
            # account changes and replacement playback leave focus alone, and
            # so does a player that was put away earlier.
            restore = not self._aside and c._active is owner and (c.bigscreen or self._foreground())
            self.stop()
            if restore:
                self.returnRequested.emit()
            if error:
                c.feedback.emit(error)

        def ticket(data, error, status, headers):
            if serial != self._serial or not self.waiting:
                return
            self._timeout.stop()
            code = data.get("code") if isinstance(data, dict) else None
            if status == 409 or (status == 403 and code in ("locked", "watch_only")):
                return self._outside()
            if error or status != 200:
                return self._failed("Could not start Twitch. Select the stream to try again.")
            if not self._valid():
                return self.stop()
            url = player_url(owner.site, login, data)
            if not url:
                return self._outside()
            if c.playback.active:
                c.playback.stop()
            c.pluginVideoRequested.emit()
            from .sso_process import PlayerProcess

            # On the desktop the player floats over Matty, which stays in use below it.
            self._tie = None if c.bigscreen else lower(getattr(c, "window", None))
            line = player_line(url, c.bigscreen, self._tie.name if self._tie else "")
            self._browser = PlayerProcess(line, finished, self._told)
            self._browser.show()
            self.changed.emit()
            self.detailsChanged.emit()

        plugin._request("POST", "/twitch/watch", ticket, {"login": login})
