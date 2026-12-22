"""Exercise the broker with in-memory D-Bus messages and fake Qubes processes."""

import fcntl
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from data import qubes

URL = "https://example.org/a%20b?q=one&next=%E2%9C%93#part"


class QubesBroker(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.root)))
        self.broker = qubes.Broker()
        self.bus = Mock()
        self.credentials = {
            "UnixUserID": os.getuid(),
            "LinuxSecurityLabel": b"user_u:user_r:matty_plasma_bus_t:s0\0",
        }
        self.bus.call_sync.return_value.unpack.return_value = (self.credentials,)
        self.enabled = self.enterContext(patch.object(qubes.selinux, "is_selinux_enabled", return_value=1))
        self.query = self.enterContext(patch.object(subprocess, "run"))
        self.launch = self.enterContext(patch.object(subprocess, "Popen"))
        self.launch.return_value.wait.return_value = 0
        self.real_ready = qubes.ready
        self.enterContext(patch.object(qubes, "ready", return_value=True))
        self.enterContext(patch.object(qubes.GLib, "idle_add", lambda function, *args: function(*args)))
        self.jobs = []

        def thread(target, args):
            return SimpleNamespace(start=lambda: self.jobs.append(lambda: target(*args)))

        self.enterContext(patch.object(qubes.threading, "Thread", thread))

    def call(self, target="@dispvm", value=URL, *, method="OpenURL", files=(), handle=0, run=True):
        invocation = Mock()
        fds = qubes.Gio.UnixFDList.new()
        for fd in files:
            fds.append(fd)
        invocation.get_message.return_value.get_unix_fd_list.return_value = fds if files else None
        params = (
            qubes.GLib.Variant("(ssh)", (target, value, handle))
            if method == "OpenFile"
            else qubes.GLib.Variant("(ss)", (target, value))
        )
        self.broker.receive(self.bus, ":1.7", "/Qubes", qubes.SERVICE, method, params, invocation)
        if run and self.jobs:
            self.jobs.pop(0)()
        return invocation

    def result(self, invocation):
        invocation.return_value.assert_called_once()
        return invocation.return_value.call_args.args[0].unpack()[0]

    def memory(self, data=b"document", seals=qubes.SEALS):
        fd = os.memfd_create("test-qubes", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        self.addCleanup(os.close, fd)
        if isinstance(data, int):
            os.ftruncate(fd, data)
        else:
            os.write(fd, data)
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, seals)
        return fd

    def test_api_and_validation(self):
        service = Path(qubes.__file__).with_name(qubes.SERVICE + ".service")
        self.assertEqual(
            service.read_text().splitlines(),
            [
                "[D-BUS Service]",
                "Name=" + qubes.SERVICE,
                "Exec=/usr/bin/python3 -IB /usr/libexec/matty-plasma-qubes",
            ],
        )
        interface = qubes.Gio.DBusNodeInfo.new_for_xml(qubes.XML).interfaces[0]
        self.assertEqual(interface.name, "ceo.villa.MattyPlasma.Qubes")
        self.assertEqual(
            {m.name: "".join(a.signature for a in m.in_args) for m in interface.methods},
            {"OpenURL": "ss", "OpenFile": "ssh"},
        )
        for bad in (
            "",
            "@dispvm:",
            "@dispvm:@dispvm:a",
            "@adminvm",
            "@default",
            "@anyvm",
            "Dom0",
            "@dispvm:DOMAIN-0",
            "NONE",
            "default",
            "@dispvm:session-DM",
            "a" * 32,
            "-help",
            "1bad",
            "a+b",
            "a:b",
            "a/b",
            "a b",
            "a\n",
            "aé",
            "bad;cmd",
        ):
            with self.subTest(target=bad):
                self.assertFalse(self.result(self.call(bad)))
        for bad in (
            "https://",
            "http:///missing",
            "https://u:pw@server/",
            "https://@server",
            "https://user%40host/",
            "https://host:99999",
            "https://[::1",
            "https://host:0",
            "https://host:",
            "https://example..org",
            "https://example.org%2f@elsewhere.org",
            "https://host\\@bad",
            "file:///etc/passwd",
            "ftp://example.org",
            "javascript:alert()",
            " https://host",
            URL + "\n",
            URL + "%00",
            URL + "%0a",
            URL + "%7f",
            URL + "%80",
            URL + "%E2%80%A8",
            URL + "%xx",
            URL + "é",
            URL + "a" * 8192,
        ):
            with self.subTest(url=bad):
                self.assertFalse(self.result(self.call(value=bad)))
        self.assertFalse(self.result(self.call(method="Run")))
        self.launch.assert_not_called()

    def test_sender_credentials(self):
        del self.credentials["LinuxSecurityLabel"]
        self.assertFalse(self.result(self.call()))
        self.credentials["LinuxSecurityLabel"] = b"user_u:user_r:matty_plasma_sso_t:s0"
        self.assertFalse(self.result(self.call()))
        self.enabled.return_value = -1
        self.assertFalse(self.result(self.call()))
        self.enabled.return_value = 0
        self.assertTrue(self.result(self.call()))
        self.credentials["UnixUserID"] += 1
        self.assertFalse(self.result(self.call()))
        self.launch.assert_called_once()

    def test_no_rpc_when_template_unknown_or_missing(self):
        with (
            patch.object(os, "stat", return_value=SimpleNamespace(st_mode=stat.S_IFSOCK)),
            patch.object(os, "access", return_value=True) as installed,
            patch.object(qubes, "ready", self.real_ready),
        ):
            self.query.return_value.returncode = 0
            for kind in (b"TemplateVM\n", b"AdminVM", b"", b"other"):
                self.query.return_value.stdout = kind
                self.assertFalse(self.result(self.call()))
            self.query.return_value.stdout = b"AppVM\n"
            self.query.return_value.returncode = 1
            self.assertFalse(self.result(self.call()))
            self.query.return_value.returncode = 0
            self.query.side_effect = FileNotFoundError
            self.assertFalse(self.result(self.call()))
            self.query.side_effect = None
            installed.return_value = False
            self.assertFalse(self.result(self.call()))
            self.launch.assert_not_called()
            installed.return_value = True
            self.assertTrue(self.result(self.call()))
            self.assertEqual(self.query.call_args.args[0], ["/usr/bin/qubesdb-read", "/type"])

    def test_fixed_url_commands_and_early_failures(self):
        self.assertTrue(self.result(self.call(value="http://[2001:db8::1]:8080/hello")))
        for target in ("@dispvm", "@dispvm:web-dvm", "work_1.mail", "Z" * 31):
            self.assertTrue(self.result(self.call(target)))
            self.assertEqual(self.launch.call_args.args[0], ["/usr/bin/qvm-open-in-vm", "--", target, URL])
            self.assertFalse(self.launch.call_args.kwargs.get("shell"))
            self.assertTrue(self.launch.call_args.kwargs["close_fds"])
        self.launch.return_value.wait.return_value = 126
        self.assertFalse(self.result(self.call()))
        self.launch.side_effect = FileNotFoundError
        self.assertFalse(self.result(self.call()))
        self.assertFalse(self.broker.pending)

    def test_only_one_sealed_nonempty_memfd_and_no_other_descriptors(self):
        fd = self.memory()
        self.assertFalse(self.result(self.call(files=(fd,))))
        for files, handle in (((), 0), ((fd, fd), 0), ((fd,), -1), ((fd,), 1)):
            self.assertFalse(
                self.result(self.call(value="pdf", method="OpenFile", files=files, handle=handle))
            )
        for suffix in ("", ".pdf", "PDF", "exe", "sh", "desktop", "svg", "html", "a/b", "../pdf", "pdf\n"):
            self.assertFalse(self.result(self.call(value=suffix, method="OpenFile", files=(fd,))))
        regular = self.enterContext(tempfile.TemporaryFile())
        regular.write(b"plain")
        regular.flush()
        bad = [self.memory(0), self.memory(128 * 1024 * 1024 + 1), regular.fileno()]
        for seal in (fcntl.F_SEAL_WRITE, fcntl.F_SEAL_SHRINK, fcntl.F_SEAL_GROW, fcntl.F_SEAL_SEAL):
            bad.append(self.memory(seals=qubes.SEALS ^ seal))
        for other in bad:
            self.assertFalse(self.result(self.call(value="pdf", method="OpenFile", files=(other,))))
        self.launch.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_private_stage_lives_until_reader_exits_and_queued_reply_only_once(self):
        fd = self.memory()
        invocation = self.call("@dispvm:docs", "pdf", method="OpenFile", files=(fd,), run=False)
        invocation.return_value.assert_not_called()
        self.launch.assert_not_called()

        def wait(timeout=None):
            args = self.launch.call_args.args[0]
            self.assertEqual(args[:-1], ["/usr/bin/qvm-open-in-vm", "--view-only", "--", "@dispvm:docs"])
            path = Path(args[-1])
            self.assertEqual(path.parent.parent, self.root)
            self.assertEqual(path.name, "attachment.pdf")
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            self.assertEqual(path.read_bytes(), b"document")
            self.assertEqual(len(self.broker.pending), 1)
            if timeout is not None:
                self.assertEqual(timeout, 15)
                raise subprocess.TimeoutExpired(args, timeout)
            self.assertTrue(self.result(invocation))
            self.assertEqual(list(self.broker.pending.values()), [None])
            return 0

        self.launch.return_value.wait.side_effect = wait
        self.jobs.pop(0)()
        self.assertTrue(self.result(invocation))
        self.assertFalse(self.broker.pending)
        self.assertEqual(list(self.root.iterdir()), [])
        self.launch.return_value.kill.assert_not_called()

    def test_normal_reader_exit_and_policy_denial_clean_up_staged_copy(self):
        fd = self.memory(b"video")
        for status in (0, 126):
            self.launch.return_value.wait.return_value = status
            result = self.result(self.call("media", "mp4", method="OpenFile", files=(fd,)))
            self.assertEqual(result, status == 0)
            args = self.launch.call_args.args[0]
            self.assertEqual(args[:-1], ["/usr/bin/qvm-open-in-vm", "--view-only", "--", "media"])
            self.assertEqual(Path(args[-1]).name, "attachment.mp4")
            self.assertEqual(list(self.root.iterdir()), [])
            self.assertFalse(self.broker.pending)
        self.assertEqual(os.lseek(fd, 0, os.SEEK_CUR), 5)

    def test_unavailable_runtime_and_failure_cleanup(self):
        fd = self.memory()
        for runtime in ("", "relative", str(self.root / "missing")):
            with patch.dict(os.environ, XDG_RUNTIME_DIR=runtime):
                self.assertFalse(self.result(self.call(value="epub", method="OpenFile", files=(fd,))))
        self.root.chmod(0o755)
        self.assertFalse(self.result(self.call(value="epub", method="OpenFile", files=(fd,))))
        self.launch.assert_not_called()
        self.root.chmod(0o700)
        self.launch.side_effect = OSError
        self.assertFalse(self.result(self.call(value="epub", method="OpenFile", files=(fd,))))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_bound_outstanding_requests(self):
        first = self.call(run=False)
        second = self.call(run=False)
        self.assertFalse(self.result(self.call(run=False)))
        self.assertEqual(len(self.jobs), 2)
        for job in self.jobs:
            job()
        self.assertTrue(self.result(first))
        self.assertTrue(self.result(second))
        self.assertFalse(self.broker.pending)
