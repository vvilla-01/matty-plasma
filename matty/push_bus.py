"""UnifiedPush DBUS_0.3 connector. Use a private, short activation when the GUI is closed."""

import re

from gi.repository import Gio, GLib

from .desktop import APP_ID

SERVICE = APP_ID + ".Push"
PATH = "/org/unifiedpush/Connector"
IFACE = "org.unifiedpush.Connector2"
DISTRIBUTOR = "org.unifiedpush.Distributor2"
BUS = "org.freedesktop.DBus"
XML = (
    f'<node><interface name="{IFACE}">'
    + "".join(
        f'<method name="{method}"><arg type="a{{sv}}" direction="in"/><arg type="a{{sv}}" direction="out"/></method>'
        for method in ("Message", "NewEndpoint", "Unregistered")
    )
    + "</interface></node>"
)


def provider(name):
    return (
        isinstance(name, str)
        and len(name) <= 255
        and bool(
            re.fullmatch(
                r"org\.unifiedpush\.Distributor\.[a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)*", name
            )
        )
    )


class Connector:
    def __init__(self, handle):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.handle = handle
        self.node = Gio.DBusNodeInfo.new_for_xml(XML)
        self.identifier = self.bus.register_object(PATH, self.node.interfaces[0], self.receive, None, None)
        self.owner = Gio.bus_own_name_on_connection(
            self.bus, SERVICE, Gio.BusNameOwnerFlags.NONE, None, None
        )

    def close(self):
        Gio.bus_unown_name(self.owner)
        self.bus.unregister_object(self.identifier)

    def daemon(self, method, params=None):
        answer = self.bus.call_sync(
            BUS, "/org/freedesktop/DBus", BUS, method, params, None, Gio.DBusCallFlags.NONE, 1500, None
        )
        return answer.unpack()[0]

    def names(self):
        return sorted(name for name in self.daemon("ListNames") if provider(name))

    def receive(self, connection, sender, path, interface, method, params, invocation):
        reply = {}
        try:
            if params.get_size() <= 8192 and interface == IFACE:
                fields = params.get_child_value(0)
                data = fields.unpack()
                token = data.get("token")
                if isinstance(token, str) and 1 <= len(token) <= 100:

                    def sender_matches(name):
                        return (
                            provider(name)
                            and self.daemon("GetNameOwner", GLib.Variant("(s)", (name,))) == sender
                        )

                    if (
                        method != "Message"
                        or fields.lookup_value("message", GLib.VariantType.new("ay")) is not None
                    ):
                        if self.handle(token, sender_matches, method, data):
                            mid = data.get("id")
                            if method == "Message" and isinstance(mid, str) and len(mid) <= 100:
                                reply["id"] = GLib.Variant("s", mid)
        except Exception:
            # Unknown or malformed deliveries must not leak the registration in diagnostics.
            pass
        invocation.return_value(GLib.Variant("(a{sv})", (reply,)))

    def request(self, name, method, fields, done):
        if not provider(name):
            raise ValueError
        params = GLib.Variant("(a{sv})", ({k: GLib.Variant("s", v) for k, v in fields.items()},))

        def ready(bus, result):
            try:
                reply = bus.call_finish(result).unpack()[0]
            except GLib.Error:
                reply = {}
            done(reply)

        self.bus.call(
            name,
            "/org/unifiedpush/Distributor",
            DISTRIBUTOR,
            method,
            params,
            GLib.VariantType.new("(a{sv})"),
            Gio.DBusCallFlags.NO_AUTO_START,
            10000,
            None,
            ready,
        )

    def notify(self, title, text):
        name = "org.freedesktop.Notifications"
        params = GLib.Variant(
            "(susssasa{sv}i)",
            (
                "Matty",
                0,
                APP_ID,
                title,
                text,
                [],
                {"desktop-entry": GLib.Variant("s", APP_ID), "category": GLib.Variant("s", "im.received")},
                -1,
            ),
        )
        self.bus.call(
            name,
            "/org/freedesktop/Notifications",
            name,
            "Notify",
            params,
            None,
            Gio.DBusCallFlags.NONE,
            3000,
            None,
            None,
        )
