#!/usr/bin/python3 -IB
"""Carries one voice call for Matty, in a domain with sound and a network but no files, accounts or desktop."""

import os
import sys

import selinux

enabled = selinux.is_selinux_enabled()
if (
    sys.argv[1:] not in ([], ["--tcp"])
    or enabled < 0
    or (enabled and selinux.getcon()[1].split(":")[2] != "matty_plasma_voice_t")
):
    sys.exit(1)

sys.path.insert(0, "/usr/share/matty-plasma")
from matty.voice_peer import main  # noqa: E402

main(sys.argv[1:])
# Skip destructors. A stuck network thread must not keep this process alive.
os._exit(0)
