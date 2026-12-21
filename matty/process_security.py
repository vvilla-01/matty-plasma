"""Linux crash privacy for processes holding sign-in or message data."""

import ctypes
import sys


def disable_dumping():
    # RLIMIT_CORE alone does not cover piped core handlers such as systemd-coredump.
    if sys.platform == "linux":
        pr_set_dumpable = 4
        if ctypes.CDLL(None).prctl(pr_set_dumpable, ctypes.c_ulong(0), 0, 0, 0) != 0:
            raise SystemExit("Cannot disable crash dumps for this Matty session.")
