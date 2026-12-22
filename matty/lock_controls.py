"""Call-only controls for the Plasma lock screen and its media shortcuts."""

import os
import time

from gi.repository import Gio, GLib
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from .desktop import APP_ID
from .session_access import program

SAVER = "org.freedesktop.ScreenSaver"
ROOT = "org.mpris.MediaPlayer2"
PLAYER = ROOT + ".Player"
PATH = "/org/mpris/MediaPlayer2"
DBUS = "org.freedesktop.DBus"
CONTROLLERS = {"/usr/libexec/kscreenlocker_greet", "/usr/bin/kded6"}
INTERFACES = {
    ROOT: {
        "CanQuit": "b",
        "CanRaise": "b",
        "HasTrackList": "b",
        "Identity": "s",
        "DesktopEntry": "s",
        "SupportedUriSchemes": "as",
        "SupportedMimeTypes": "as",
    },
    PLAYER: {
        "PlaybackStatus": "s",
        "Metadata": "a{sv}",
        "CanControl": "b",
        "CanPlay": "b",
        "CanPause": "b",
        "CanGoPrevious": "b",
        "CanGoNext": "b",
        "CanSeek": "b",
        "Position": "x",
        "MinimumRate": "d",
        "MaximumRate": "d",
        "Rate": "d",
        "Volume": "d",
    },
}
METHODS = {
    ROOT: {"Raise": "", "Quit": ""},
    PLAYER: {
        "PlayPause": "",
        "Pause": "",
        "Play": "",
        "Next": "",
        "Previous": "",
        "Stop": "",
        "Seek": "x",
        "SetPosition": "ox",
        "OpenUri": "s",
    },
}


def interface_xml(iface):
    xml = f'<interface name="{iface}">'
    for method, signature in METHODS[iface].items():
        xml += f'<method name="{method}">'
        xml += "".join(f'<arg direction="in" type="{t}"/>' for t in signature)
        xml += "</method>"
    for prop, sig in INTERFACES[iface].items():
        xml += f'<property name="{prop}" type="{sig}" access="read"/>'
    return xml + "</interface>"


def plasma_controller(bus, sender):
    """Filter direct media commands using the bus's unique sender and the kernel's executable link."""
    if not sender or not sender.startswith(":"):
        return False
    try:
        credentials = bus.call_sync(
            DBUS,
            "/org/freedesktop/DBus",
            DBUS,
            "GetConnectionCredentials",
            GLib.Variant("(s)", (sender,)),
            GLib.VariantType.new("(a{sv})"),
            Gio.DBusCallFlags.NO_AUTO_START,
            500,
            None,
        ).unpack()[0]
        pid = credentials.get("ProcessID")
        return (
            credentials.get("UnixUserID") == os.geteuid()
            and type(pid) is int
            and pid > 0
            and program(pid) in CONTROLLERS
        )
    except (GLib.Error, OSError):
        return False


class MediaRow:
    """No personal metadata, writable audio properties, launch or URI handling."""

    def __init__(self, bus, control, epoch):
        self.control = control
        self.bus = bus
        self.node = Gio.DBusNodeInfo.new_for_xml(
            "<node>" + interface_xml(ROOT) + interface_xml(PLAYER) + "</node>"
        )
        self.ids = []
        self.owner = 0
        self.last = None
        self.last_command = None
        try:
            for iface in self.node.interfaces:
                self.ids.append(bus.register_object(PATH, iface, self.receive, self.read, None))
            name = f"{ROOT}.MattyCall.instance{os.getpid()}_{epoch}"
            self.owner = Gio.bus_own_name_on_connection(
                bus, name, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, None, None
            )
        except Exception:
            self.close()
            raise

    def close(self):
        if self.owner:
            Gio.bus_unown_name(self.owner)
            self.owner = 0
        for registration in self.ids:
            self.bus.unregister_object(registration)
        self.ids.clear()

    def receive(self, connection, sender, path, iface, method, params, invocation):
        if (
            self.control.row is self
            and iface == PLAYER
            and method in ("Pause", "Play", "PlayPause", "Next", "Stop")
            and plasma_controller(connection, sender)
        ):
            if self.control.confirm and self.last_command != (sender, method):
                self.control.clear()
            self.last_command = (sender, method)
            self.control.command(method)
        invocation.return_value(GLib.Variant("()", ()))

    def read(self, connection, sender, path, iface, prop):
        title, hint, live, available = self.control.status()
        values = {
            "CanQuit": False,
            "CanRaise": False,
            "HasTrackList": False,
            "Identity": "Matty",
            "DesktopEntry": APP_ID,
            "SupportedUriSchemes": [],
            "SupportedMimeTypes": [],
            "PlaybackStatus": "Playing" if live else "Paused",
            "Metadata": {
                "mpris:trackid": GLib.Variant("o", "/ceo/villa/MattyPlasma/Voice"),
                "xesam:title": GLib.Variant("s", title),
                "xesam:artist": GLib.Variant("as", [hint]),
            },
            "CanControl": True,
            # Plasma gates its combined PlayPause action on CanPlay even
            # while playing. Pause must work without permission to unmute.
            "CanPlay": live or available,
            "CanPause": True,
            "CanGoNext": True,
            "CanGoPrevious": False,
            "CanSeek": False,
            "Position": 0,
            "MinimumRate": 1.0,
            "MaximumRate": 1.0,
            "Rate": 1.0,
            "Volume": 1.0,
        }
        return GLib.Variant(INTERFACES[iface][prop], values[prop])

    def update(self):
        state = self.control.status()
        if state != self.last:
            self.last = state
            props = {
                k: self.read(None, None, PATH, PLAYER, k) for k in ("PlaybackStatus", "Metadata", "CanPlay")
            }
            self.bus.emit_signal(
                None,
                PATH,
                "org.freedesktop.DBus.Properties",
                "PropertiesChanged",
                GLib.Variant("(sa{sv}as)", (PLAYER, props, [])),
            )


class ScreenWatcher:
    """Follow Plasma's login-session locker. Never start, inhibit or unlock it."""

    def __init__(self, update):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.update = update
        self.generation = 0
        self.subscription = self.bus.signal_subscribe(
            SAVER, SAVER, "ActiveChanged", None, None, Gio.DBusSignalFlags.NONE, self.signal
        )
        self.watch = Gio.bus_watch_name_on_connection(
            self.bus, SAVER, Gio.BusNameWatcherFlags.NONE, self.appeared, self.vanished
        )

    def signal(self, bus, sender, path, interface, signal, data):
        if (
            self.subscription
            and data.get_type_string() == "(b)"
            and path in ("/ScreenSaver", "/org/freedesktop/ScreenSaver")
        ):
            self.generation += 1
            self.update(data.unpack()[0])

    def appeared(self, bus, name, owner):
        self.generation += 1
        generation = self.generation

        def ready(bus, result):
            try:
                locked = bus.call_finish(result).unpack()[0]
            except GLib.Error:
                return
            if generation == self.generation and self.subscription:
                self.update(locked)

        bus.call(
            owner,
            "/ScreenSaver",
            SAVER,
            "GetActive",
            None,
            GLib.VariantType.new("(b)"),
            Gio.DBusCallFlags.NO_AUTO_START,
            2000,
            None,
            ready,
        )

    def vanished(self, *args):
        self.generation += 1
        if self.subscription:
            self.update(False)

    def close(self):
        self.bus.signal_unsubscribe(self.subscription)
        self.subscription = 0
        Gio.bus_unwatch_name(self.watch)


class CallControls(QObject):
    changed = Signal()
    unmuteAllowed = Property(bool, lambda self: self.allow, notify=changed)
    available = Property(
        bool, lambda self: self.call is not None and self.watcher is not None, notify=changed
    )

    def __init__(self, client, routing, inactive=False):
        super().__init__(client)
        self.client, self.routing = client, routing
        self.inactive = inactive or client.template
        self.watcher = self.row = self.call = None
        self.epoch = 0
        self.allow = self.locked = False
        self.confirm = ""
        self.since = 0
        self.timer = QTimer(self, singleShot=True, interval=4000)
        self.timer.timeout.connect(self.clear)
        routing.changed.connect(self.sync)
        client.prefs.connect(self.sync)
        self.sync()

    def sync(self):
        if self.inactive:
            return
        current = self.routing.call
        if not current.active or self.client.isDemo or not self.client.settings["lockControls"]:
            current = None
        if current is not self.call:
            self.close()
            self.call = current
            if current is not None:
                try:
                    self.watcher = ScreenWatcher(self.lock)
                except GLib.Error:
                    self.client.feedback.emit(
                        "The session bus is unavailable. Use Matty for call controls."
                    )
            self.changed.emit()
        if self.allow and not self.permitted():
            self.allow = False
            self.clear()
            self.changed.emit()
        if self.row:
            self.row.update()

    def close(self):
        if self.watcher:
            self.watcher.close()
            self.watcher = None
        self.lock(False)
        self.call = None
        self.allow = False

    def lock(self, locked):
        if self.locked == locked and (locked or not self.allow):
            return
        self.locked = locked
        self.clear()
        if self.row:
            self.row.close()
            self.row = None
        if locked and self.call and self.watcher:
            self.epoch += 1
            try:
                self.row = MediaRow(self.watcher.bus, self, self.epoch)
            except GLib.Error:
                self.client.feedback.emit("Could not publish lock screen call controls.")
        if not locked and self.allow:
            if self.call and getattr(self.call, "micPending", False):
                self.call.muteMicrophone()
            self.allow = False
            self.changed.emit()

    def permitted(self):
        c = self.call
        return bool(
            c
            and c.connected
            and not c.deafened
            and not c.restricted
            and not getattr(c, "holdMode", False)
            and not getattr(c, "reconnecting", False)
        )

    @Slot()
    def togglePermission(self):
        if not self.locked and self.call and self.watcher:
            if not self.allow and not self.permitted():
                self.client.feedback.emit("Connect with audio on and push to talk off first.")
                return
            self.allow = not self.allow
            self.changed.emit()

    def status(self):
        c = self.call
        live = bool(c and (not c.muted or getattr(c, "micPending", False)))
        available = self.allow and self.permitted() and not c.busy
        title = "Matty · Mic on" if live else "Matty · Mic off"
        label = "Next twice to leave"
        if c and getattr(c, "micPending", False):
            title = "Matty · Mic pending"
            label = "Pause to cancel"
        elif c and not c.connected:
            title = "Matty · Connecting"
        elif c and c.deafened:
            title = "Matty · Audio off"
        elif live:
            label = "Pause mutes · Next×2 ends"
        elif available:
            label = "Play×2 mic · Next×2 ends"
        if self.confirm == "leave":
            label = "Press again to leave"
        elif self.confirm == "mic":
            label = "Play again to unmute"
        return title, label, live, available

    def clear(self):
        self.confirm = ""
        self.timer.stop()
        if self.row:
            self.row.update()

    def confirmed(self, action):
        now = time.monotonic()
        if self.confirm == action and now - self.since < 4:
            if now - self.since < 0.35:
                return False
            self.clear()
            return True
        self.confirm, self.since = action, now
        self.timer.start()
        self.row.update()
        return False

    def command(self, method):
        c = self.call
        if not (
            self.locked
            and self.row
            and c
            and c.active
            and c is self.routing.call
            and self.client.settings["lockControls"]
        ):
            return
        if method in ("Next", "Stop"):
            if self.confirmed("leave"):
                c.leave()
        elif method == "Pause" or (
            method == "PlayPause" and (not c.muted or c.busy or getattr(c, "micPending", False))
        ):
            self.clear()
            c.muteMicrophone()
        elif (
            method in ("Play", "PlayPause")
            and c.muted
            and not getattr(c, "micPending", False)
            and self.allow
            and self.permitted()
            and not c.busy
        ):
            if self.confirmed("mic"):
                c.toggleMute()
