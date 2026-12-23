"""A place for the sockets of Matty's filters. No Qt, for helpers in domains of their own."""

import os
import socket
import stat
from pathlib import Path


def folder(runtime, name):
    """A private directory in that of the login session, without the sockets of earlier runs."""
    info = os.lstat(runtime)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError
    path = Path(runtime) / name
    path.mkdir(0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError
    for old in path.iterdir():
        with socket.socket(socket.AF_UNIX) as probe:
            try:
                probe.connect(str(old))
            except ConnectionRefusedError:
                old.unlink(missing_ok=True)
            except OSError:
                pass
    return path
