#!/usr/bin/python3 -IB
"""Enter the domain that may read and save the person's files, before starting the worker that asks them."""

import os
import re
import sys

import selinux

WORKER = "/usr/share/matty-plasma/matty/files_worker.py"
# The login session, its folders and its language. Nothing that names other code.
KEPT = re.compile(
    "HOME|USER|LOGNAME|LANG|LANGUAGE|LC_[A-Z]+|XDG_(?:CONFIG_HOME|CONFIG_DIRS|CACHE_HOME|RUNTIME_DIR"
    "|CURRENT_DESKTOP|SESSION_TYPE|SESSION_DESKTOP)|DESKTOP_SESSION|KDE_FULL_SESSION|KDE_SESSION_VERSION"
    "|PLASMA_PLATFORM|PLASMA_DEFAULT_SHELL|QT_FILE_SELECTORS|QT_QPA_PLATFORM|WAYLAND_DISPLAY|DISPLAY"
    "|XAUTHORITY|QT_SCALE_FACTOR|QT_SCREEN_SCALE_FACTORS|QT_SCALE_FACTOR_ROUNDING_POLICY"
)


def environment(env):
    kept = {name: value for name, value in env.items() if KEPT.fullmatch(name)}
    address = env.get("DBUS_SESSION_BUS_ADDRESS", "")
    # Never a program to start or a remote host, which GLib would also accept.
    if re.fullmatch(r"unix:(?:path|abstract)=[^\s;,]+(?:,guid=[0-9a-f]+)?", address):
        kept["DBUS_SESSION_BUS_ADDRESS"] = address
    # For the picker on a TV: one still page, drawn without the graphics driver.
    return kept | {
        "PATH": "/usr/bin",
        # Python loads OpenSSL for random names. The system's settings for connections do not matter here.
        "OPENSSL_CONF": "/dev/null",
        "QT_QUICK_BACKEND": "software",
        "QT_QUICK_CONTROLS_STYLE": "Basic",
        "QT_QPA_PLATFORMTHEME": "generic",
        "QT_XCB_NO_MITSHM": "1",
        "QV4_FORCE_INTERPRETER": "1",
        "QT_ENABLE_REGEXP_JIT": "0",
        "QML_DISABLE_DISK_CACHE": "1",
    }


def main():
    enabled = selinux.is_selinux_enabled()
    if enabled < 0 or (enabled and selinux.getcon()[1].split(":")[2] != "matty_plasma_files_t"):
        return 1
    # The transition sets AT_SECURE, and GLib then ignores the bus address.
    os.execve(
        "/usr/bin/python3", ["/usr/bin/python3", "-IB", WORKER, *sys.argv[1:]], environment(os.environ)
    )


if __name__ == "__main__":
    sys.exit(main())
