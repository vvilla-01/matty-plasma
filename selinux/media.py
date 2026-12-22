#!/usr/bin/python3 -IB
"""Decodes pictures and video frames for Matty, in a domain without files, accounts or connections."""

import sys

import selinux

enabled = selinux.is_selinux_enabled()
if enabled < 0 or (enabled and selinux.getcon()[1].split(":")[2] != "matty_plasma_media_t"):
    sys.exit(1)

sys.path.insert(0, "/usr/share/matty-plasma")
from matty.decode_worker import main  # noqa: E402

sys.exit(main(sys.argv[1:]))
