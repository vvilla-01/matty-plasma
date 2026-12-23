#!/usr/bin/python3 -IB
"""Compresses one attached recording for Matty on a graphics device, without files, accounts or connections."""

import sys

import selinux

enabled = selinux.is_selinux_enabled()
if (
    len(sys.argv) < 5
    or sys.argv[1] != "encode"
    or enabled < 0
    or (enabled and selinux.getcon()[1].split(":")[2] != "matty_plasma_encode_t")
):
    sys.exit(1)

sys.path.insert(0, "/usr/share/matty-plasma")
from matty.decode_worker import main  # noqa: E402

sys.exit(main(sys.argv[1:]))
