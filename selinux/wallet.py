#!/usr/bin/python3 -IB
"""Enter the wallet domain before starting the worker that holds Matty's place in the desktop wallet."""

import os
import re
import sys

import selinux

WORKER = "/usr/share/matty-plasma/matty/wallet_worker.py"


def environment(env):
    """Nothing that could load other code or name another wallet. Only a socket of this login."""
    address = env.get("DBUS_SESSION_BUS_ADDRESS", "")
    # Never a program to start or a remote host, which GLib would also accept.
    if not re.fullmatch(r"unix:(?:path|abstract)=[^\s;,]+(?:,guid=[0-9a-f]+)?", address):
        raise ValueError
    return {
        "PATH": "/usr/bin",
        # GLib looks the home directory up in the user database if none is given.
        "HOME": "/",
        "LC_ALL": "C.UTF-8",
        "DBUS_SESSION_BUS_ADDRESS": address,
        # Signing needs none of the system's settings for connections.
        "OPENSSL_CONF": "/dev/null",
    }


def main():
    enabled = selinux.is_selinux_enabled()
    if (
        len(sys.argv) != 1
        or enabled < 0
        or (enabled and selinux.getcon()[1].split(":")[2] != "matty_plasma_wallet_t")
    ):
        return 1
    try:
        env = environment(os.environ)
    except ValueError:
        return 1
    # The transition sets AT_SECURE, and GLib then ignores the bus address.
    os.execve("/usr/bin/python3", ["/usr/bin/python3", "-IB", WORKER], env)


if __name__ == "__main__":
    sys.exit(main())
