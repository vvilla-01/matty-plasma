#!/usr/bin/python3 -IB
"""Installed, isolated entry point. The kernel transitions on this file only."""

import os
import sys
from contextlib import suppress
from pathlib import Path

import selinux

enabled = selinux.is_selinux_enabled()
if enabled < 0 or (enabled and selinux.getcon()[1].split(":")[2] != "matty_plasma_t"):
    sys.exit("Matty could not enter its SELinux domain. Check matty-plasma-selinux and the launcher label.")
if enabled and selinux.security_getenforce() != 1:
    sys.exit("Matty requires enforcing mode when SELinux is enabled.")

# Use packaged Qt, QML and multimedia code. Do not inherit debug capture
# destinations, plugin search overrides or a scanner from the login shell.
os.environ["PATH"] = "/usr/bin:/bin"
for key in (
    "SSLKEYLOGFILE",
    "QML_IMPORT_PATH",
    "QML2_IMPORT_PATH",
    "QML_DISK_CACHE_PATH",
    "QT_PLUGIN_PATH",
    "QT_QPA_PLATFORM_PLUGIN_PATH",
    "QT_DEBUG_PLUGINS",
    "QTWEBENGINE_REMOTE_DEBUGGING",
    "QTWEBENGINE_DISABLE_SANDBOX",
    "QTWEBENGINE_CHROMIUM_FLAGS",
    "GST_DEBUG",
    "GST_DEBUG_FILE",
    "GST_DEBUG_DUMP_DOT_DIR",
    "GST_TRACERS",
    "GST_PLUGIN_SCANNER",
    "GST_PLUGIN_SCANNER_1_0",
    "GST_PLUGIN_PATH",
    "GST_PLUGIN_PATH_1_0",
    "GST_PLUGIN_SYSTEM_PATH",
    "GST_PLUGIN_SYSTEM_PATH_1_0",
    "GST_PLUGIN_LOADING_WHITELIST",
):
    os.environ.pop(key, None)
os.environ["GST_PLUGIN_SYSTEM_PATH_1_0"] = "/usr/lib64/gstreamer-1.0"

# The system app and Breeze icons are installed under /usr. Avoid probing or
# trying to update the separate Flatpak export caches in a Plasma session.
data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
os.environ["XDG_DATA_DIRS"] = (
    ":".join(
        path
        for path in data_dirs.split(":")
        if path and not path.rstrip("/").endswith("/flatpak/exports/share")
    )
    or "/usr/local/share:/usr/share"
)

# Native Wayland needs no Xwayland cookie. Do not grant the whole session's
# writable temporary-file type to open one Xauthority file.
platform = os.environ.get("QT_QPA_PLATFORM", "").split(":")[0]
if os.environ.get("WAYLAND_DISPLAY") and (
    platform == "wayland" or (not platform and os.environ.get("XDG_SESSION_TYPE") == "wayland")
):
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland")
    for key in ("DISPLAY", "XAUTHORITY", "SESSION_MANAGER"):
        os.environ.pop(key, None)

# Use the interpreters for QML and regular expressions.
os.environ["QV4_FORCE_INTERPRETER"] = "1"
os.environ["QT_ENABLE_REGEXP_JIT"] = "0"
# Avoid writable shared-memory files created by the X server, including
# virtual X servers in an app qube. Wayland has its own buffer transport.
os.environ["QT_XCB_NO_MITSHM"] = "1"
# The GStreamer ORC fallback uses precompiled routines.
os.environ["ORC_CODE"] = "backup"

# Keep video decoding independent of the desktop's Intel iHD SysV segments.
# FFmpeg and GStreamer's scanner both probe codecs before playing a video.
# Use software codecs and retain the normal Qt Quick GPU rendering path.
os.environ.update(
    QT_FFMPEG_DECODING_HW_DEVICE_TYPES=",",
    QT_FFMPEG_ENCODING_HW_DEVICE_TYPES=",",
    LIBVA_DRIVERS_PATH="/usr/share/matty-plasma/no-va-drivers",
    GST_DISABLE_UDMABUF="1",
    QT_FORCE_STDERR_LOGGING="1",
)
# The scanner also enumerates Vulkan drivers. Mesa's software Vulkan
# driver opens /dev/udmabuf independently of GStreamer's own allocator.
# Keep hardware drivers available and preserve any existing exclusions.
disabled = os.environ.get("VK_LOADER_DRIVERS_DISABLE", "")
os.environ["VK_LOADER_DRIVERS_DISABLE"] = (disabled + "," if disabled else "") + "lvp_icd*"

# llvmpipe compiles shaders into writable/executable memory. On a headless
# guest or app qube without a usable GPU use Qt's raster scene graph.
if (
    os.environ.get("LIBGL_ALWAYS_SOFTWARE", "").lower() in {"1", "true", "yes"}
    or os.environ.get("QT_QUICK_BACKEND", "").lower() == "software"
    or Path("/run/qubes").exists()
    or not any(os.access(f"/dev/dri/renderD{i}", os.R_OK | os.W_OK) for i in range(128, 192))
):
    # Qt Multimedia can still create an offscreen GL context for YUV
    # conversion (video thumbnails and raster playback). Mesa's llvmpipe
    # needs execmem even here. Use its non-JIT softpipe driver instead.
    os.environ.update(
        QT_QUICK_BACKEND="software",
        LIBGL_ALWAYS_SOFTWARE="1",
        GALLIUM_DRIVER="softpipe",
    )

# Sound goes through a filter for this protocol. PipeWire's own is out of reach.
os.environ["QT_AUDIO_BACKEND"] = "pulseaudio"

# Keep the plugin scanner's writable registry out of the shared GStreamer cache.
cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
# KNotifications probes the writable data directory. Keep that probe
# inside Matty's private label instead of requesting writes to ~/.local/share.
os.environ["XDG_DATA_HOME"] = str(cache / "matty-plasma/share")
os.environ["MESA_SHADER_CACHE_DIR"] = str(cache / "matty-plasma")
os.environ["GST_REGISTRY"] = str(cache / "matty-plasma" / "registry.bin")
os.environ["GST_REGISTRY_1_0"] = os.environ["GST_REGISTRY"]
# Files in the shared temporary folders have names that other programs could expect.
os.environ["TMPDIR"] = str(cache / "matty-plasma/tmp")
sys.path.insert(0, "/usr/share/matty-plasma")
from matty.command_line import arguments, named_files, tv_layout  # noqa: E402
from matty.files import desktop_files  # noqa: E402
from matty.session_access import restrict  # noqa: E402

args = arguments()
desktop_files.names = named_files(args), tv_layout(args)
restrict()
with suppress(OSError):
    os.mkdir(os.environ["TMPDIR"], 0o700)
from matty.__main__ import main  # noqa: E402

# Preserve personal Matty settings at the same path while giving KConfig
# its own writable root and a copy of the desktop's colors and fonts.
if not args.self_test_selinux:
    from matty import appearance
    from matty.config import Config

    os.umask(0o077)
    try:
        appearance.prepare()
    except (OSError, ValueError) as exc:
        print(f"Matty continues without the desktop's colors: {exc}", file=sys.stderr)
        os.environ["XDG_CONFIG_DIRS"] = "/etc/xdg"
    appearance.follow()
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    Config.settings_root = config
    os.environ["XDG_CONFIG_HOME"] = str(config / "matty-plasma/kde")

sys.exit(main(args))
