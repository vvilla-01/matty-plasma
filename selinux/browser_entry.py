#!/usr/bin/python3 -IB
"""Enter the browser domain before starting the private Qt WebEngine worker."""

import os
import re
import stat
import sys

import selinux

WORKER = "/usr/share/matty-plasma/tools/sso.py"


def main():
    enabled = selinux.is_selinux_enabled()
    if enabled < 0 or (
        enabled
        and (
            selinux.security_getenforce() != 1 or selinux.getcon()[1].split(":")[2] != "matty_plasma_sso_t"
        )
    ):
        return 1
    if len(sys.argv) != 1 or not all(stat.S_ISFIFO(os.fstat(fd).st_mode) for fd in (0, 1)):
        return 1
    if os.getuid() != os.geteuid() or os.getgid() != os.getegid():
        return 1

    # The SELinux transition sets AT_SECURE. In that initial process
    # secure_getenv ignores even the worker's own driver and PC/SC settings.
    # Run the packaged worker in the same domain and PID with fresh, fixed
    # arguments and no inherited loader, plugin, proxy or Chromium overrides.
    # Only the pipes carry the login request, player ticket and replies.
    env = {"PATH": "/usr/bin:/bin"}
    for key in (
        "LANG",
        "LC_ALL",
        "DISPLAY",
        "XAUTHORITY",
        "WAYLAND_DISPLAY",
        "XDG_SESSION_TYPE",
        "XDG_RUNTIME_DIR",
    ):
        if key in os.environ:
            env[key] = os.environ[key]
    sound = os.environ.get("PULSE_SERVER", "")
    if re.fullmatch(r"unix:/[^\s;,]+/matty-plasma-sound/[0-9]+-[0-9]+", sound):
        env["PULSE_SERVER"] = sound
    platform = os.environ.get("QT_QPA_PLATFORM")
    if platform in ("wayland", "wayland-egl", "xcb", "offscreen"):
        env["QT_QPA_PLATFORM"] = platform
    os.execve("/usr/bin/python3", ["/usr/bin/python3", "-IB", WORKER], env)


if __name__ == "__main__":
    sys.exit(main())
