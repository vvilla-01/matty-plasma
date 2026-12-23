"""Stands in for the desktop's portal on a private bus. The first argument says what the person does."""

import json
import sys

from gi.repository import Gio, GLib

XML = """<node>
<interface name="org.freedesktop.portal.FileChooser">
<method name="OpenFile"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
<method name="SaveFile"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
</interface>
<interface name="org.freedesktop.portal.FileTransfer">
<method name="RetrieveFiles"><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="as" direction="out"/></method></interface>
<interface name="org.freedesktop.portal.Request"><method name="Close"/></interface>
</node>"""
NODE = Gio.DBusNodeInfo.new_for_xml(XML)
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)


def said(**what):
    print(json.dumps(what), flush=True)


def chooser(_, sender, path, interface, method, values, call):
    parent, title, options = values.unpack()
    handle = (
        f"/org/freedesktop/portal/desktop/request/{sender[1:].replace('.', '_')}/{options['handle_token']}"
    )
    options["current_folder"] = bytes(options.get("current_folder", b"")).decode()
    bus.register_object(handle, NODE.lookup_interface("org.freedesktop.portal.Request"), closed)
    call.return_value(GLib.Variant("(o)", (handle,)))
    # Answers come from the test, one line each: a response code and the files.
    answers[handle] = sender
    said(method=method, title=title, options=options)  # Last, because the test may close or answer at once.


def closed(_, sender, path, *rest):
    said(closed=True)
    answers.pop(path)
    rest[-1].return_value(None)


def answer(source, condition):
    line = sys.stdin.readline()
    if not line:
        loop.quit()
        return False
    code, uris = json.loads(line)
    handle, sender = answers.popitem()
    results = {"uris": GLib.Variant("as", uris)} if uris is not None else {}
    bus.emit_signal(
        sender,
        handle,
        "org.freedesktop.portal.Request",
        "Response",
        GLib.Variant("(ua{sv})", (code, results)),
    )
    return True


def transfer(_, sender, path, interface, method, values, call):
    key, options = values.unpack()
    if key not in transfers:
        call.return_dbus_error("org.freedesktop.DBus.Error.AccessDenied", "Invalid key " + key)
    else:
        call.return_value(GLib.Variant("(as)", (transfers[key],)))


answers = {}
transfers = json.loads(sys.argv[1])
loop = GLib.MainLoop()
bus.register_object(
    "/org/freedesktop/portal/desktop", NODE.lookup_interface("org.freedesktop.portal.FileChooser"), chooser
)
bus.register_object(
    "/org/freedesktop/portal/documents",
    NODE.lookup_interface("org.freedesktop.portal.FileTransfer"),
    transfer,
)
names = ["org.freedesktop.portal.Desktop", "org.freedesktop.portal.Documents"]
for name in names:
    Gio.bus_own_name_on_connection(
        bus, name, Gio.BusNameOwnerFlags.NONE, lambda *_: said(ready=True), lambda *_: sys.exit(1)
    )
GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, answer)
loop.run()
