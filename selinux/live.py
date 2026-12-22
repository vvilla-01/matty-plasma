#!/usr/bin/python3 -IB
"""Receives and decodes one live stream for Matty, in a domain with UDP but no files, accounts or sound."""

import os
import sys

import selinux

enabled = selinux.is_selinux_enabled()
if (
    len(sys.argv) != 1
    or enabled < 0
    or (enabled and selinux.getcon()[1].split(":")[2] != "matty_plasma_live_t")
):
    sys.exit(1)

sys.path.insert(0, "/usr/share/matty-plasma")
from matty.live_worker import main  # noqa: E402

# Skip destructors. A stuck network thread must not keep this process alive.
os._exit(main())
