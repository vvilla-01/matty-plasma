#!/usr/bin/python3 -IB
"""Installed, isolated entry point. The kernel transitions on this file only."""

import os
import sys
from pathlib import Path

import selinux

enabled = selinux.is_selinux_enabled()
if enabled < 0 or (enabled and selinux.getcon()[1].split(":")[2] != "matty_plasma_t"):
    sys.exit("Matty could not enter its SELinux domain. Check matty-plasma-selinux and the launcher label.")

# Use the interpreters for QML and regular expressions.
os.environ["QV4_FORCE_INTERPRETER"] = "1"
os.environ["QT_ENABLE_REGEXP_JIT"] = "0"
# Avoid writable shared-memory files created by the X server, including
# virtual X servers in an app qube. Wayland has its own buffer transport.
os.environ["QT_XCB_NO_MITSHM"] = "1"
# The GStreamer ORC fallback uses precompiled routines.
os.environ["ORC_CODE"] = "backup"

# llvmpipe compiles shaders into writable/executable memory. On a headless
# guest or app qube without a usable GPU use Qt's raster scene graph.
if (
    os.environ.get("LIBGL_ALWAYS_SOFTWARE", "").lower() in {"1", "true", "yes"}
    or Path("/run/qubes").exists()
    or not any(os.access(f"/dev/dri/renderD{i}", os.R_OK | os.W_OK) for i in range(128, 192))
):
    os.environ.setdefault("QT_QUICK_BACKEND", "software")

# Do not let libpulse try to secure (chmod) a shared session directory.
runtime = os.environ.get("XDG_RUNTIME_DIR")
if runtime and (Path(runtime) / "pulse/native").is_socket():
    os.environ.setdefault("PULSE_SERVER", "unix:" + runtime + "/pulse/native")

# Keep the plugin scanner's writable registry out of the shared GStreamer cache.
cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
os.environ["MESA_SHADER_CACHE_DIR"] = str(cache / "matty-plasma")
os.environ["GST_REGISTRY"] = str(cache / "matty-plasma" / "registry.bin")
os.environ["GST_REGISTRY_1_0"] = os.environ["GST_REGISTRY"]
sys.path.insert(0, "/usr/share/matty-plasma")
from matty.__main__ import main  # noqa: E402

# Preserve personal Matty settings at the same path while giving KConfig
# its own writable root and retaining read-only access to the KDE theme.
if "--self-test-selinux" not in sys.argv:
    from matty.config import Config

    os.umask(0o077)
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    Config.settings_root = config
    os.environ["XDG_CONFIG_HOME"] = str(config / "matty-plasma/kde")
    os.environ["XDG_CONFIG_DIRS"] = str(config) + ":" + (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg")

sys.exit(main())
