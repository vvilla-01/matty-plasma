"""Stands in for Plasma's shortcut portal on a private bus. The test plays the person, one line at a time."""

import json
import os
import sys

from gi.repository import Gio, GLib

PATH = "/org/freedesktop/portal/desktop"
KEYS = "org.freedesktop.portal.GlobalShortcuts"
XML = f"""<node>
<interface name="org.freedesktop.host.portal.Registry">
<method name="Register"><arg type="s" direction="in"/><arg type="a{{sv}}" direction="in"/></method></interface>
<interface name="{KEYS}">
<method name="CreateSession"><arg type="a{{sv}}" direction="in"/><arg type="o" direction="out"/></method>
<method name="ListShortcuts"><arg type="o" direction="in"/><arg type="a{{sv}}" direction="in"/>
<arg type="o" direction="out"/></method>
<method name="BindShortcuts"><arg type="o" direction="in"/><arg type="a(sa{{sv}})" direction="in"/>
<arg type="s" direction="in"/><arg type="a{{sv}}" direction="in"/><arg type="o" direction="out"/></method>
<method name="ConfigureShortcuts"><arg type="o" direction="in"/><arg type="s" direction="in"/>
<arg type="a{{sv}}" direction="in"/></method>
</interface></node>"""
NODE = Gio.DBusNodeInfo.new_for_xml(XML)
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
# What Plasma remembers: {name: [what it does, the key]}. An empty key is remembered as well.
kept = json.loads(sys.argv[1])
owner = session = dialog = None


def said(**what):
    print(json.dumps(what), flush=True)


def rows():
    text = GLib.Variant
    return [
        (name, {"description": text("s", about), "trigger_description": text("s", key)})
        for name, (about, key) in kept.items()
    ]


def signal(path, interface, member, kind, *values):
    bus.emit_signal(owner, path, interface, member, GLib.Variant(kind, values))


def respond(token, code=0, **results):
    request = f"{PATH}/request/{owner[1:].replace('.', '_')}/{token}"
    signal(request, "org.freedesktop.portal.Request", "Response", "(ua{sv})", code, results)


def listed():
    return {"shortcuts": GLib.Variant("a(sa{sv})", rows())}


def bind(token, sent, chosen):
    known = dict(kept)
    kept.clear()
    for name, about in sent.items():
        kept[name] = [about, known[name][1] if name in known else chosen]
    said(bound=sorted(kept))
    if not chosen and set(sent) - set(known) and not set(sent) & set(known):
        respond(token, 1)  # As Plasma does, although it now remembers the name.
    else:
        respond(token, **listed())


def called(_, sender, path, interface, method, values, call):
    global owner, session, dialog
    args = values.unpack()
    if method == "Register":
        said(app=args[0])
        call.return_value(None)
        return
    if "broken" in sys.argv:
        call.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", "No such interface")
        return
    if method == "ConfigureShortcuts":
        call.return_value(None)
        said(settings=args[0] == session)
        return
    owner, token = sender, args[-1]["handle_token"]
    call.return_value(GLib.Variant("(o)", (f"{PATH}/request/{sender[1:].replace('.', '_')}/{token}",)))
    if method == "CreateSession":
        session = f"{PATH}/session/{sender[1:].replace('.', '_')}/{args[0]['session_handle_token']}"
        respond(token, session_handle=GLib.Variant("s", session))
    elif method == "ListShortcuts":
        respond(token, **listed())
    else:
        sent = {name: about["description"] for name, about in args[1]}
        if new := sorted(set(sent) - set(kept)):
            dialog = token, sent
            said(dialog=[sent[name] for name in new])
        else:
            bind(token, sent, "")


def person(source, condition):
    lines = os.read(0, 65536).splitlines()
    for line in lines:
        act(*json.loads(line))
    if not lines:
        loop.quit()
    return bool(lines)


def act(does, *what):
    if does == "choose":
        bind(*dialog, *what)
    elif does == "fail":
        respond(dialog[0], 2)
    elif does == "press":
        signal(PATH, KEYS, "Activated", "(osta{sv})", session, *what, 5, {})
    elif does == "change":
        kept[what[0]][1] = what[1]
        signal(PATH, KEYS, "ShortcutsChanged", "(oa(sa{sv}))", session, rows())
    elif does == "end":
        signal(session, "org.freedesktop.portal.Session", "Closed", "(a{sv})", {})


loop = GLib.MainLoop()
for interface in NODE.interfaces:
    bus.register_object(PATH, interface, called)
Gio.bus_own_name_on_connection(
    bus,
    "org.freedesktop.portal.Desktop",
    Gio.BusNameOwnerFlags.NONE,
    lambda *_: said(ready=True),
    lambda *_: sys.exit(1),
)
GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, person)
loop.run()
