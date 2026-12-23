"""The helper between Matty and the desktop wallet, with an entry store in memory and a real one."""

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from matty import computer_key, wallet, wallet_worker

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://chat.example"

FAKE = """
import sys, time
sys.path.insert(0, {root!r})
from matty import wallet_worker
class Entries(dict):
    def get(self, name):
        if name == "locked":
            time.sleep(60)
        if name == "broken":
            raise RuntimeError("Entry of another program")
        return super().get(name, "")
    save = dict.__setitem__
    def forget(self, name):
        self.pop(name, None)
wallet_worker.Entries = Entries
sys.exit(wallet_worker.main())
"""

# Runs where the wallet belongs to a private bus. The launcher's part is the first line.
REAL = """
import json, os, subprocess, sys, time
sys.path.insert(0, {root!r})
from matty import wallet
from gi.repository import Gio
subprocess.run(["gnome-keyring-daemon", "--unlock", "--components=secrets"], input=b"test",
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
direct = wallet.Entries()
# Saved by an earlier version, which reached the wallet itself.
wallet.Wallet().save("https://chat.example", {{"token": "earlier"}})
Secret = direct.secret
other = Secret.Schema.new("com.example.Mail", Secret.SchemaFlags.NONE,
                          {{"site": Secret.SchemaAttributeType.STRING}})
Secret.password_store_sync(other, {{"site": "https://mail.example"}}, None, "Mail", "someone else's", None)
wallet.HELPER = {helper!r}
wallet.start_helper()
del os.environ["DBUS_SESSION_BUS_ADDRESS"]
mine = wallet.Wallet()
assert type(mine.entries) is wallet.Helper
assert wallet.check_helper() == "ready"
assert mine.get("https://chat.example") == {{"token": "earlier"}}
assert mine.get("https://mail.example") == {{}}
mine.forget("https://mail.example")
# A computer key of an earlier version keeps its fingerprint, and so its approval.
from matty import computer_key
key = computer_key.Key()
direct.save("https://chat.example#computer:u1", key.pack())
assert mine.computer("https://chat.example", "u1").public == key.public
assert mine.computer("https://chat.example", "u2").public != key.public
mine.forget("https://chat.example")
assert mine.get("https://chat.example") == {{}}
assert Secret.password_lookup_sync(other, {{"site": "https://mail.example"}}, None) == "someone else's"
"""


class WalletHelper(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.temp / "helper"

    def script(self, command):
        self.path.write_text(f"#!/bin/sh\nexec {command}\n")
        self.path.chmod(0o755)
        return str(self.path)

    def helper(self):
        (self.temp / "fake.py").write_text(FAKE.format(root=str(ROOT)))
        started = []
        real = subprocess.Popen
        with (
            patch.object(wallet, "HELPER", self.script(f"{sys.executable} -B {self.temp}/fake.py")),
            patch("subprocess.Popen", side_effect=lambda *a, **k: started.append(real(*a, **k))),
        ):
            helper = wallet.Helper()
        self.process = started[0]
        self.addCleanup(self.process.wait, 10)
        self.addCleanup(helper.link.close)
        return helper

    def test_sessions_pass_through_the_helper_once_it_runs(self):
        with patch.object(wallet, "_helper", self.helper()), patch.object(wallet, "Entries") as direct:
            saved = wallet.Wallet()
            self.assertEqual(saved.get(SITE), {})
            saved.save(SITE, {"token": "ü" * 2000})
            self.assertEqual(wallet.Wallet().get(SITE), {"token": "ü" * 2000})
            saved.forget(SITE)
            self.assertEqual(saved.get(SITE), {})
            direct.assert_not_called()

    def test_refused_requests_say_nothing_and_leave_the_helper_running(self):
        helper = self.helper()
        for request in (
            ("list", SITE),
            ("get", ""),
            ("get", "a\nb"),
            ("get", {"xdg:schema": "org.kde.KWallet.Password"}),
            ("get", "x" * 5000),
            ("save", SITE, None),
            ("get", "broken"),
        ):
            with self.subTest(request=request), self.assertRaisesRegex(RuntimeError, "^The wallet refused"):
                helper.ask(*request)
        with self.assertRaises(ValueError):
            helper.save(SITE, "x" * wallet.LIMIT)
        for message in (b"[", b"{}", b"[1]", b"x" * (wallet.LIMIT + 1)):
            helper.link.send(message)
        helper.save(SITE, "text")
        self.assertEqual(helper.get(SITE), "text")

    def test_the_key_of_this_computer_signs_but_never_leaves_the_helper(self):
        helper = self.helper()
        with patch.object(wallet, "_helper", helper):
            key = wallet.Wallet().computer(SITE, "u1")
            self.assertEqual(wallet.Wallet().computer(SITE, "u1").public, key.public)
            self.assertNotEqual(wallet.Wallet().computer(SITE, "u2").public, key.public)
        parts = (SITE, "u1", "A" * 44, "0" * 64)
        serialization.load_der_public_key(key.public).verify(
            key.sign(*parts), computer_key.message(*parts), ec.ECDSA(hashes.SHA256())
        )
        name = computer_key.entry(SITE, "u1")
        for request in (
            ("get", name),
            ("save", name, "{}"),
            ("forget", name),
            ("public", SITE),
            ("sign", SITE, json.dumps(parts)),
            ("sign", computer_key.entry(SITE, "u3"), json.dumps(parts)),
            ("sign", name, json.dumps((*parts[:3], "anything else"))),
            ("sign", name, json.dumps("text")),
        ):
            with self.subTest(request=request), self.assertRaisesRegex(RuntimeError, "^The wallet refused"):
                helper.ask(*request)
        self.assertEqual(helper.ask("public", name), base64.b64encode(key.public).decode())

    def test_a_late_answer_never_belongs_to_the_next_request(self):
        helper = self.helper()
        helper.save(SITE, "right")
        helper.link.send(json.dumps([helper.number + 1, "get", "other", ""]).encode())
        helper.number += 1  # Interrupted while it waited.
        self.assertEqual(helper.get(SITE), "right")

    def test_the_helper_ends_with_matty_even_while_the_wallet_is_locked(self):
        helper = self.helper()
        helper.get(SITE)
        helper.link.send(json.dumps([9, "get", "locked", ""]).encode())
        with self.assertRaises(subprocess.TimeoutExpired):
            self.process.wait(0.3)
        helper.link.close()
        self.process.wait(10)

    def test_a_missing_or_stopped_helper_never_leads_back_to_the_wallet(self):
        for command in (None, "/bin/false"):
            with self.subTest(command=command), patch.object(wallet, "_helper", None):
                path = self.script(command) if command else "/nonexistent"
                with patch.object(wallet, "HELPER", path), patch.object(wallet, "Entries") as direct:
                    wallet.start_helper()
                    for call in (
                        lambda w: w.get(SITE),
                        lambda w: w.save(SITE, {}),
                        lambda w: w.forget(SITE),
                    ):
                        with self.assertRaises(OSError):
                            call(wallet.Wallet())
                    direct.assert_not_called()
                wallet._helper.link.close()

    def test_requests_from_two_threads_get_their_own_answers(self):
        helper = self.helper()
        wrong = []

        def use(name):
            for number in range(50):
                helper.save(name, f"{name} {number}")
                if helper.get(name) != f"{name} {number}":
                    wrong.append(name)

        threads = [Thread(target=use, args=(name,)) for name in ("a", "b")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(wrong, [])

    @unittest.skipUnless(
        shutil.which("gnome-keyring-daemon") and shutil.which("dbus-run-session"),
        "gnome-keyring is not installed",
    )
    def test_only_mattys_entries_in_a_real_wallet(self):
        helper = self.script(f"{sys.executable} -B {ROOT}/matty/wallet_worker.py")
        script = REAL.format(root=str(ROOT), helper=helper)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "DBUS_"))}
        self.temp.chmod(0o700)
        result = subprocess.run(
            ["dbus-run-session", "--", sys.executable, "-B", "-c", script],
            env=env | {"HOME": str(self.temp), "XDG_RUNTIME_DIR": str(self.temp)},
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class Entry(unittest.TestCase):
    """The packaged entry point, whose environment comes from the application."""

    def setUp(self):
        try:
            import selinux  # noqa: F401
        except ImportError:
            self.skipTest("python3-libselinux is not installed")
        from importlib.util import module_from_spec, spec_from_file_location

        spec = spec_from_file_location("matty_wallet_entry", ROOT / "selinux/wallet.py")
        self.entry = module_from_spec(spec)
        spec.loader.exec_module(self.entry)

    def test_only_a_local_bus_address_gets_through(self):
        good = "unix:path=/run/user/1000/bus,guid=0123abcd"
        env = {
            "DBUS_SESSION_BUS_ADDRESS": good,
            "PYTHONPATH": "/tmp",
            "GI_TYPELIB_PATH": "/tmp",
            "LD_PRELOAD": "/tmp/x.so",
            "SECRET_BACKEND": "file",
            "SECRET_SERVICE_BUS_NAME": "org.example",
            "HOME": "/tmp",
        }
        self.assertEqual(
            self.entry.environment(env),
            {
                "PATH": "/usr/bin",
                "HOME": "/",
                "LC_ALL": "C.UTF-8",
                "DBUS_SESSION_BUS_ADDRESS": good,
                "OPENSSL_CONF": "/dev/null",
            },
        )
        for address in (
            "",
            "unixexec:path=/bin/sh",
            "unix:path=/run/user/1000/bus;unixexec:path=/bin/sh",
            "tcp:host=127.0.0.1,port=1",
            "autolaunch:",
            good + "\n",
        ):
            with self.subTest(address=address), self.assertRaises(ValueError):
                self.entry.environment({"DBUS_SESSION_BUS_ADDRESS": address})

    def test_the_worker_starts_isolated(self):
        with (
            patch.object(sys, "argv", ["matty-plasma-wallet"]),
            patch("selinux.is_selinux_enabled", return_value=0),
            patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/1/bus"),
            patch("os.execve") as run,
        ):
            self.entry.main()
            program, command, env = run.call_args.args
            self.assertEqual([program, command[1]], ["/usr/bin/python3", "-IB"])
            self.assertEqual(ROOT / "matty" / Path(command[2]).name, Path(wallet_worker.__file__))
            self.assertEqual(env["HOME"], "/")
            run.reset_mock()
            with (
                patch("selinux.is_selinux_enabled", return_value=1),
                patch("selinux.getcon", return_value=[0, "u:r:matty_plasma_t:s0"]),
            ):
                self.assertEqual(self.entry.main(), 1)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
