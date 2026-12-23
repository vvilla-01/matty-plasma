#!/usr/bin/python3 -IB
"""Matty's only connection to the sound server, in a domain of its own with nothing else to reach."""

import sys

import selinux

enabled = selinux.is_selinux_enabled()
if enabled < 0 or (enabled and selinux.getcon()[1].split(":")[2] != "matty_plasma_sound_t"):
    sys.exit(1)

sys.path.insert(0, "/usr/share/matty-plasma")
from matty.sound_filter import main  # noqa: E402

sys.exit(main())
