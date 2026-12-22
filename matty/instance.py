"""Own one interactive Matty session for the lifetime of this process."""

import fcntl
import os
import signal
import time

from .config import private_directory

_SHUTDOWN_SECONDS = 10


def claim(directory):
    # Lock the stable directory inode, never settings.json (atomically replaced
    # on save). No PID file to race, follow, delete, or recover after a crash.
    private_directory(directory, create=True)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return False
    except OSError:
        os.close(fd)
        raise
    # Deliberately keep this non-inheritable descriptor until the kernel closes
    # it on exit, including through Qt and Python finalization after app.exec().
    return True


def reclaim(directory, started):
    """Retry only after a failed handoff, while the previous process exits."""
    try:
        # The old process drops its bus name before waiting for native
        # workers. Its lock lives through process exit. Include time already
        # spent forwarding in the same budget as the shutdown watchdog.
        until = started + _SHUTDOWN_SECONDS
        while not claim(directory):
            if time.monotonic() >= until:
                return False
            time.sleep(0.05)
    except OSError:
        return False
    return True


def bound_shutdown():
    # Last resort for a native driver/Qt teardown deadlock, even if a thread
    # holds the Python GIL. Only arm once the real event loop commits to quit.
    # SIGALRM's default disposition terminates without a core dump.
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.alarm(_SHUTDOWN_SECONDS)
