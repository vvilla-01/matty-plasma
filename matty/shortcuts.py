"""Keys for sounds. Plasma holds them, so they also work while a game is in front.

Plasma asks for each key in a dialog of its own and keeps it with Matty's other
settings in System Settings. Matty is only told that one of its keys was
pressed. It asks for them while the reader is in voice and lets go of them after.

The portal takes the program's name from the systemd unit that Plasma's menu
started it in. Matty must not be able to state a name itself: it could then
listen to the keys of any other program, or remove them.
"""

import hashlib
import os
import re
from weakref import ref

from gi.repository import Gio, GLib
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from .server_json import line

APP = "ceo.villa.MattyPlasma"
PORTAL, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
KEYS = "org.freedesktop.portal.GlobalShortcuts"
REQUEST, SESSION = "org.freedesktop.portal.Request", "org.freedesktop.portal.Session"
NAME = re.compile(r"sound-([0-9a-f]{12})-([a-zA-Z0-9_-]{1,64})")
# As the portal reads it.
UNIT = re.compile(
    rf"app-(?:[a-zA-Z0-9]+-)?{re.escape(APP)}(?:(?:@[a-zA-Z0-9]*)?\.service|-[a-zA-Z0-9]*\.scope)"
)
MISSING = "Plasma’s shortcut service isn’t available here."
ELSEWHERE = "To use shortcuts, quit Matty and start it from Plasma’s application menu."
WAIT = 60000  # The portal can start with the first call, on a computer that is busy.
AGAIN = 5000


def _named():
    """Whether the portal will know that this is Matty."""
    try:
        with open("/proc/self/cgroup") as file:
            groups = file.read().split("/")
    except OSError:
        return False
    return any(UNIT.fullmatch(group.strip()) for group in groups)


def _tag(account):
    """Which login a key belongs to. Sounds on different servers can have the same ID."""
    login = f"{account.site}\n{account.user.get('id', '')}"
    return hashlib.sha256(login.encode()).hexdigest()[:12]


def _rows(results):
    """The keys as the portal lists them: {name: (what it does, the key in words)}."""
    listed = results.get("shortcuts")
    if not isinstance(listed, list):
        return {}
    return {
        name: (line(about.get("description"), 200), line(about.get("trigger_description"), 60))
        for name, about in listed
    }


class _Session:
    """One connection to the portal. Everything ends with it, also a dialog that is still open."""

    def __init__(self, owner):
        self.owner = ref(owner)
        self.bus = self.path = None
        self.open, self.count = True, 0
        self.waiting = {}
        flags = Gio.DBusConnectionFlags
        Gio.DBusConnection.new_for_address(
            os.environ.get("DBUS_SESSION_BUS_ADDRESS", ""),
            flags.AUTHENTICATION_CLIENT | flags.MESSAGE_BUS_CONNECTION,
            None,
            None,
            self._connected,
        )

    def close(self):
        self.open = False
        self.waiting.clear()
        if self.bus:
            bus, self.bus = self.bus, None
            bus.close(None, None)

    def _lost(self, *_):
        if self.open and (owner := self.owner()):
            owner._lost()

    def _failed(self):
        if self.open and (owner := self.owner()):
            owner._failed()

    def _connected(self, _, result):
        try:
            bus = Gio.DBusConnection.new_for_address_finish(result)
        except GLib.Error:
            self._failed()
            return
        if not self.open:
            bus.close(None, None)
            return
        self.bus = bus
        bus.connect("closed", self._lost)
        none = Gio.DBusSignalFlags.NONE
        bus.signal_subscribe(PORTAL, REQUEST, "Response", None, None, none, self._response)
        bus.signal_subscribe(PORTAL, KEYS, None, PATH, None, none, self._signal)
        bus.signal_subscribe(PORTAL, SESSION, "Closed", None, None, none, self._closed)
        bus.signal_subscribe(
            "org.freedesktop.DBus",
            "org.freedesktop.DBus",
            "NameOwnerChanged",
            "/org/freedesktop/DBus",
            PORTAL,
            none,
            self._moved,
        )
        token = GLib.Variant("s", "matty")
        self.ask("CreateSession", (), self._created, session_handle_token=token)

    def _created(self, code, results):
        path = results.get("session_handle")
        if code or not isinstance(path, str) or not GLib.Variant.is_object_path(path):
            self._failed()
            return
        self.path = path
        self.ask("ListShortcuts", (self.path,), self._listed)

    def _listed(self, code, results):
        if owner := self.owner():
            owner._opened(_rows(results))

    def bind(self, wanted, done):
        rows = [(name, {"description": GLib.Variant("s", about)}) for name, about in wanted.items()]
        self.ask("BindShortcuts", (self.path, rows, ""), done)

    def configure(self):
        args = GLib.Variant("(osa{sv})", (self.path, "", {}))
        self._call(KEYS, "ConfigureShortcuts", args, lambda *_: None)

    def ask(self, method, args, done, **options):
        """A call whose answer comes as a signal, after any dialog."""
        self.count += 1
        token = f"matty{self.count}"
        kinds = {"CreateSession": "(a{sv})", "ListShortcuts": "(oa{sv})"}.get(method, "(oa(sa{sv})sa{sv})")
        options["handle_token"] = GLib.Variant("s", token)
        path = f"{PATH}/request/{self.bus.get_unique_name()[1:].replace('.', '_')}/{token}"
        self.waiting[path] = done

        def called(value):
            if value is None and self.waiting.pop(path, None):
                self._failed()

        self._call(KEYS, method, GLib.Variant(kinds, (*args, options)), called)

    def _call(self, interface, method, args, done):
        def answered(bus, result):
            try:
                value = bus.call_finish(result).unpack()
            except GLib.Error:
                value = None
            if self.open and self.bus:
                done(value)

        self.bus.call(
            PORTAL, PATH, interface, method, args, None, Gio.DBusCallFlags.NONE, WAIT, None, answered
        )

    def _response(self, bus, sender, path, interface, member, args):
        done = self.waiting.pop(path, None)
        if done and self.open and args.get_type_string() == "(ua{sv})":
            done(*args.unpack())

    def _signal(self, bus, sender, path, interface, member, args):
        owner, values = self.owner(), args.unpack()
        if not owner or not self.open or not values or values[0] != self.path:
            return
        if member == "Activated" and args.get_type_string() == "(osta{sv})":
            owner._pressed(values[1])
        elif member == "ShortcutsChanged" and args.get_type_string() == "(oa(sa{sv}))":
            owner._told(_rows({"shortcuts": values[1]}))

    def _closed(self, bus, sender, path, *_):
        if path == self.path:
            self._lost()

    def _moved(self, bus, sender, path, interface, member, args):
        name, before, after = args.unpack()
        if before and self.path:
            self._lost()


class Shortcuts(QObject):
    changed = Signal()

    def __init__(self, client, inactive=False):
        super().__init__(client)
        self.client = client
        self.inactive = inactive or client.template
        self._session = None
        self._ready = self._busy = False
        self._trouble = ""
        self._wanted, self._held, self._words = {}, {}, {}
        self._new = None  # A sound that is to get a key, as (name, what it does).
        self._retry = QTimer(self, singleShot=True, interval=AGAIN)
        self._retry.timeout.connect(self.follow)
        client.boardChanged.connect(self.follow)
        client.panelChanged.connect(self.changed)
        client.accountChanged.connect(self.changed)

    offered = Property(bool, lambda self: self._ready, notify=changed)
    trouble = Property(str, lambda self: self._trouble, notify=changed)
    asking = Property(str, lambda self: self._asking(), notify=changed)
    keys = Property("QVariantMap", lambda self: self._keys(), notify=changed)

    def _boards(self):
        """The soundboards that can be used now, by login."""
        return {
            _tag(a): a.plugin.soundboard
            for a in self.client._accounts.values()
            if a.panel_running and a.user and a.plugin.soundboard.offered
        }

    def _here(self):
        account = self.client._active
        return f"sound-{_tag(account)}-" if account and account.user else None

    def _asking(self):
        """The sound that Plasma's dialog is open for."""
        here = self._here()
        return (
            self._new[0].removeprefix(here) if self._new and here and self._new[0].startswith(here) else ""
        )

    def _keys(self):
        here = self._here()
        return {
            name.removeprefix(here): key
            for name, key in self._words.items()
            if here and name.startswith(here)
        }

    # Following the soundboards.

    @Slot()
    def follow(self):
        if self.inactive:
            return
        boards = self._boards()
        if not boards:
            if self._session or self._trouble or self._retry.isActive():
                self.close()
            return
        if not self._session and not self._retry.isActive() and not self._trouble:
            if not _named():
                self._trouble = ELSEWHERE
                self.changed.emit()
                return
            self._session = _Session(self)
        for tag, board in boards.items():
            self._learn(tag, board.names)
        self._bind()

    def _learn(self, tag, names):
        """A sound was renamed or removed on the server."""
        if names is None or not self._ready:
            return
        for name in list(self._wanted):
            owner, sound = NAME.fullmatch(name).groups()
            if owner == tag and sound not in names:
                del self._wanted[name]
            elif owner == tag:
                self._wanted[name] = self._about(names[sound])

    def close(self):
        """Nobody is in voice. Plasma lets go of the keys and remembers them."""
        self._retry.stop()
        session, self._session = self._session, None
        if session:
            session.close()
        self._ready = self._busy = False
        self._trouble, self._new = "", None
        self._wanted, self._held, self._words = {}, {}, {}
        self.changed.emit()

    def _lost(self):
        if self._ready:
            self.close()
            self._retry.start()
        else:
            self._failed()

    def _failed(self):
        self.close()
        self._trouble = MISSING
        self.changed.emit()

    # Answers of the portal.

    def _opened(self, rows):
        logins = {_tag(a) for a in self.client._accounts.values() if a.user}
        everybody = len(logins) == len(self.client.servers)

        def kept(name):
            match = NAME.fullmatch(name)
            return match and (match[1] in logins or not everybody)

        self._ready = True
        self._held = {name: about for name, (about, _) in rows.items()}
        self._wanted = {name: about for name, about in self._held.items() if about and kept(name)}
        self._told(rows)
        # They do nothing before they are asked for.
        self._send() if self._wanted else self._bind()
        self.follow()

    def _bind(self):
        if not self._ready or self._busy:
            return
        if self._new and self._new[0] not in self._held:
            self._wanted[self._new[0]] = self._new[1]
        elif self._new:
            self._wanted.pop(self._new[0], None)
        if self._wanted != self._held:
            self._send()

    def _send(self):
        self._busy = True
        sent = dict(self._wanted)

        def bound(code, results):
            if code > 1:  # Not an answer of the person. Then nothing may be taken from them.
                self._failed()
                return
            self._busy, self._held = False, sent
            if not code:
                self._told(_rows(results))
            if self._new and self._new[0] in sent:
                # Plasma also remembers that no key was chosen, and would not ask a second time.
                if self._new[0] not in self._words:
                    self._wanted.pop(self._new[0], None)
                self._new = None
            self._bind()
            self.changed.emit()

        self._session.bind(sent, bound)

    def _told(self, rows):
        """Which keys they are now. The reader can also change them in System Settings."""
        self._words = {name: rows[name][1] for name in self._held if name in rows and rows[name][1]}
        self.changed.emit()

    def _pressed(self, name):
        match = NAME.fullmatch(name)
        board = self._boards().get(match[1]) if match and name in self._held else None
        if board:
            board.play(match[2])

    # What the reader asks for.

    @staticmethod
    def _about(name):
        # Plasma's dialog would read markup in the name of a sound, and load a picture from it.
        return f"Play “{line(name, 64).translate({38: '＆', 60: '‹', 62: '›'})}”"

    @Slot(str, str)
    def assign(self, sound, name):
        """Plasma asks for the key."""
        here = self._here()
        if not here or not self._ready or self._new or not NAME.fullmatch(here + sound):
            return
        self._new = (here + sound, self._about(name or sound))
        self._bind()
        self.changed.emit()

    @Slot(str)
    def remove(self, sound):
        here = self._here()
        if here and self._wanted.pop(here + sound, None):
            self._words.pop(here + sound, None)
            self._bind()
            self.changed.emit()

    @Slot()
    def configure(self):
        """Matty's page of the shortcuts in System Settings."""
        if self._ready:
            self._session.configure()
