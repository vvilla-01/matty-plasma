"""Opt into a local VA-API render node only for the isolated upload encoder."""

import os
import stat
from pathlib import Path

from .config import QUBES

DRIVER_DIR = Path("/usr/lib64/dri")


def _driver(vendor, confined):
    if vendor == "0x8086":
        # iHD can attach to session-owned System V IPC. Keep the existing
        # confinement boundary, including on hosts with more than one driver.
        choices = ("i965",) if confined else ("i965", "iHD")
    elif vendor == "0x1002":
        choices = ("radeonsi",)
    else:
        return None
    return next((d for d in choices if (DRIVER_DIR / f"{d}_drv_video.so").is_file()), None)


def render_nodes():
    if QUBES or os.environ.get("LIBGL_ALWAYS_SOFTWARE", "").lower() in {"1", "yes", "true"}:
        return
    try:
        label = Path("/proc/self/attr/current").read_bytes().split(b":")
        confined = label[2:3] == [b"matty_plasma_t"]
    except OSError:
        confined = True
    # Do not enumerate card, input, display or capture devices.
    for index in range(128, 192):
        node = f"/dev/dri/renderD{index}"
        if not os.access(node, os.R_OK | os.W_OK):
            continue
        try:
            info = os.lstat(node)
            if not stat.S_ISCHR(info.st_mode) or info.st_rdev != os.makedev(226, index):
                continue
            vendor = Path(f"/sys/class/drm/renderD{index}/device/vendor").read_text().strip()
            driver = _driver(vendor, confined)
            if driver:
                yield node, driver
        except OSError:
            continue


def driver_environment(driver):
    # No inherited plugin paths, HOME, tokens, FFREPORT or display connection.
    return {
        "LIBVA_DRIVERS_PATH": str(DRIVER_DIR),
        "LIBVA_DRIVER_NAME": driver,
        "MESA_SHADER_CACHE_DISABLE": "true",
        "LIBVA_MESSAGING_LEVEL": "0",
    }
