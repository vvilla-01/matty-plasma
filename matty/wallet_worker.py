"""Reads, saves and deletes Matty's entries in the desktop wallet for the application.

The application may be under someone else's control. It chooses the name and
the text of an entry. The schema, the label and the wallet are fixed here, and
there is no request that lists entries or names another program's. The keys that
prove this computer to a server stay here. The application gets signatures only.
"""

import base64
import json
import os
import select
import socket
import sys
from pathlib import Path
from threading import Thread

if not __package__:
    # Started by the packaged helper, isolated from other module directories.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from matty import computer_key
from matty.process_security import disable_dumping
from matty.wallet import LIMIT, Entries

SERVICE = "org.freedesktop.secrets"


def check():
    """Whether this process may talk to the wallet. Opens nothing and asks nobody."""
    from gi.repository import Gio, GLib

    try:
        Gio.bus_get_sync(Gio.BusType.SESSION, None).call_sync(
            SERVICE,
            "/",
            "org.freedesktop.DBus.Peer",
            "Ping",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            5000,
            None,
        )
    except GLib.Error as exc:
        missing = ("ServiceUnknown", "NameHasNoOwner")
        if (Gio.DBusError.get_remote_error(exc) or "").rpartition(".")[2] not in missing:
            raise
        return "missing"
    return "ready"


def reply(entries, action, name, text):
    if action == "check":
        return check()
    if not (
        isinstance(name, str) and 0 < len(name) <= 4096 and name.isprintable() and isinstance(text, str)
    ):
        raise ValueError
    computer = computer_key.MARK in name
    if computer != (action in ("public", "sign")):
        raise ValueError
    match action:
        case "public":
            return base64.b64encode(computer_key.saved(entries, name).public).decode()
        case "sign":
            # The key was made by the request for its public half, or the server never saw it.
            return base64.b64encode(
                computer_key.Key.unpack(entries.get(name)).sign(*json.loads(text))
            ).decode()
        case "get":
            return entries.get(name)
        case "save":
            entries.save(name, text)
        case "forget":
            entries.forget(name)
        case _:
            raise ValueError
    return ""


def end_with(link):
    """Also ends a request that still waits for somebody to unlock the wallet."""
    poll = select.poll()
    poll.register(link, 0)
    poll.poll()
    os._exit(0)


def main():
    disable_dumping()
    with socket.socket(fileno=os.dup(0)) as link:
        Thread(target=end_with, args=(link,), daemon=True).start()
        entries = None
        while data := link.recv(LIMIT + 1):
            number = None
            try:
                number, action, name, text = json.loads(data)
                entries = entries or Entries()
                answer = json.dumps([number, True, reply(entries, action, name, text)]).encode()
                if len(answer) > LIMIT:
                    raise ValueError
            except Exception:
                # No details. They could name other entries.
                answer = json.dumps([number, False, ""]).encode()
            link.send(answer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
