"""The long-lived route subscriber must go away even after a Qt crash."""

import os
import signal
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from matty.audio_routes import PortWatcher
from matty.port_monitor import follow_parent


class PortMonitorTests(unittest.TestCase):
    def test_only_subscription_needs_the_parent_death_guard(self):
        watcher = PortWatcher(None)
        watcher.socket = Path("/run/user/example/pulse/native")
        long_lived = watcher.process(["subscribe"])
        self.assertEqual(long_lived.program(), sys.executable)
        isolated, entry, owner = long_lived.arguments()
        self.assertEqual(isolated, "-IB")
        self.assertEqual(Path(entry), Path(__file__).resolve().parents[1] / "matty" / "port_monitor.py")
        self.assertEqual(int(owner), os.getpid())
        query = watcher.process(["get-default-sink"])
        self.assertEqual(query.program(), "/usr/bin/pactl")
        self.assertEqual(query.arguments(), ["get-default-sink"])

    def test_orphan_or_failed_guard_never_executes(self):
        with patch("matty.port_monitor.ctypes.CDLL") as libc, patch("matty.port_monitor.os.execv") as run:
            prctl = libc.return_value.prctl
            prctl.return_value = -1
            with self.assertRaises(SystemExit):
                follow_parent(os.getppid())
            prctl.return_value = 0
            with self.assertRaises(SystemExit):
                follow_parent(-1)
            run.assert_not_called()
            follow_parent(os.getppid())
            prctl.assert_called_with(1, signal.SIGTERM, 0, 0, 0)
            run.assert_called_once_with("/usr/bin/pactl", ["/usr/bin/pactl", "subscribe"])
