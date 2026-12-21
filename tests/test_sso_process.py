"""Real QProcess pipes with a synthetic browser. No sign-in service or network."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QApplication

from matty.client import Client
from matty.config import Config
from matty.extras import Extras
from matty.network import Transport
from matty.plugin import Plugin
from matty.sso_process import FAILURE, SignIn, site_line
from matty.voice import Voice

SITE = "https://example.invalid/team"


class SSOProcessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=directory))
        self.program = Path(directory) / "browser"
        self.enterContext(patch("matty.sso_process.HELPER", str(self.program)))
        self.events = []

    def script(self, body):
        self.program.write_text(
            "#!/usr/bin/python3 -IB\n"
            "import os, sys\n"
            "assert len(sys.argv)==1\n"
            "assert sys.stdin.buffer.readline()==b'https://example.invalid/team\\n'\n" + body
        )
        self.program.chmod(0o700)

    def until(self, condition):
        end = time.monotonic() + 5
        while not condition():
            self.app.processEvents()
            if time.monotonic() >= end:
                self.fail("Timed out waiting for the synthetic browser")
            time.sleep(0.005)
        for _ in range(10):
            self.app.processEvents()
            time.sleep(0.002)

    def run_flow(self):
        flow = SignIn(
            SITE,
            lambda value: self.events.append(("ok", value)),
            lambda value: self.events.append(("error", value)),
        )
        flow.show()
        self.until(lambda: flow.done)
        return flow

    def test_shutdown_reaps_even_a_previously_closed_unresponsive_helper(self):
        self.script("import time\nsys.stdin.buffer.read()\ntime.sleep(30)\n")
        flow = SignIn(SITE, self.events.append, self.events.append)
        flow.show()
        self.until(lambda: not flow.line)
        flow.close()
        flow.shutdown()
        self.assertEqual(flow.worker.state(), QProcess.NotRunning)
        self.assertEqual(self.events, [])

    def test_https_only(self):
        for url in (
            "https://user:pass@example.invalid",
            "http://127.0.0.1",
            SITE + "\n",
            SITE + "?query",
            SITE + "/../escape",
            SITE + "x" * 4096,
        ):
            with self.subTest(url=url[:80]), self.assertRaises(ValueError):
                site_line(url)

    def test_private_pipe_and_single_success(self):
        self.script("print('diagnostic', file=sys.stderr)\nos.write(1, b'one-')\nos.write(1, b'time\\n')\n")
        self.run_flow()
        self.assertEqual(self.events, [("ok", "one-time")])

    def test_browser_close(self):
        self.script("sys.exit(2)")
        self.run_flow()
        self.assertEqual(self.events, [("error", "Sign-in cancelled.")])

    def test_missing_browser(self):
        self.run_flow()
        self.assertEqual(self.events, [("error", FAILURE)])

    def test_crash_and_bad_output_fail_once(self):
        for body in (
            "os.write(1, b'partial\\n'); os.kill(os.getpid(), 9)",
            "print('should-never-be-accepted'); sys.exit(1)",
            "print('first'); print('second')",
            "print('too long')",
            "print('a'*4096)",
            "os.write(1, b'no-newline')",
        ):
            with self.subTest(body=body):
                self.events.clear()
                self.script(body)
                self.run_flow()
                self.assertEqual(self.events, [("error", FAILURE)])

    def client(self):
        self.enterContext(patch("matty.client.__file__", "/usr/share/matty-plasma/matty/client.py"))
        api = Transport()
        plugin = Plugin(api)
        voice = Voice(api)
        plugin.voice = voice
        client = Client(Config(), api, plugin, voice, Extras(api))
        self.addCleanup(client.disconnectServer)
        return client

    def test_login_handoff(self):
        self.script("print('synthetic-cookie')")
        client = self.client()
        with patch.object(client.api, "request") as send:
            client.login(SITE, "gitlab", "", "", "")
            self.until(lambda: send.called)
            self.assertEqual(client.api.token, "synthetic-cookie")
            send.assert_called_once_with("GET", "/api/v4/users/me", client._accept, None)
            self.assertIsNone(client.sso)

    def test_browser_crash_allows_another_login(self):
        self.script("os.kill(os.getpid(), 9)")
        client = self.client()
        with patch.object(client.api, "request") as send:
            client.login(SITE, "gitlab", "", "", "")
            self.until(lambda: not client.busy)
            self.assertEqual(client.error, FAILURE)
            self.assertIsNone(client.sso)
            self.assertFalse(client.api.token)
            send.assert_not_called()
            client.login(SITE, "token", "", "synthetic-token", "")
            send.assert_called_once_with("GET", "/api/v4/users/me", client._accept, None)

    def test_cancel_and_disconnect_discard_late_results(self):
        self.script("sys.stdin.buffer.read(); print('obsolete-cookie')")
        client = self.client()
        for stop in (client.cancel, client.disconnectServer):
            with self.subTest(stop=stop.__name__), patch.object(client.api, "request") as send:
                client.login(SITE, "gitlab", "", "", "")
                flow = client.sso
                self.until(lambda: flow.worker.state() == QProcess.Running)
                finished = []
                flow.worker.finished.connect(lambda *_: finished.append(True))
                stop()
                self.until(lambda: finished)
                self.assertFalse(client.busy or client.api.token or client.error)
                send.assert_not_called()
