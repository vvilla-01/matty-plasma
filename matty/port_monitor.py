"""Exec the PulseAudio route listener with its lifetime tied to the GUI."""

import ctypes
import os
import signal
import sys


def follow_parent(parent_pid):
    # Run after QProcess has exec'd a fresh interpreter. A Python callback
    # between fork and exec can deadlock the multithreaded GUI.
    pr_set_pdeathsig = 1
    if ctypes.CDLL(None).prctl(pr_set_pdeathsig, signal.SIGTERM, 0, 0, 0) != 0:
        raise SystemExit(1)
    # The parent could have disappeared before prctl armed the signal.
    if os.getppid() != parent_pid:
        raise SystemExit(1)
    os.execv("/usr/bin/pactl", ["/usr/bin/pactl", "subscribe"])


if __name__ == "__main__":
    follow_parent(int(sys.argv[1]))
