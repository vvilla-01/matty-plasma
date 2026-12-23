import base64
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from matty import __version__, selfcheck


class SelfCheckTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = self.root / "usr/share/matty-plasma"
        self.release = self.app / "release"
        self.files = [
            self.root / "usr/bin/matty-plasma",
            self.root / "usr/libexec/matty-plasma-sso",
            self.root / "usr/libexec/matty-plasma-bus",
            self.root / "usr/libexec/matty-plasma-encode",
            self.root / "usr/libexec/matty-plasma-files",
            self.root / "usr/libexec/matty-plasma-live",
            self.root / "usr/libexec/matty-plasma-media",
            self.root / "usr/libexec/matty-plasma-qubes",
            self.root / "usr/libexec/matty-plasma-sound",
            self.root / "usr/libexec/matty-plasma-vacuumtube",
            self.root / "usr/libexec/matty-plasma-voice",
            self.root / "usr/libexec/matty-plasma-wallet",
            self.app / "matty/__init__.py",
            self.app / "matty/__main__.py",
            self.app / "matty/selfcheck.py",
            self.app / "matty/release.py",
            self.app / "matty/pins/matty-rsa.pem",
            self.app / "matty/pins/matty-mldsa87.pem",
            self.app / "matty/qml/Chat.qml",
            self.app / "tools/sso.py",
        ]
        for path in self.files:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"test")
        self.manifest = selfcheck.generate_manifest(self.root)

    def add_release(self):
        self.release.mkdir()
        (self.release / "manifest.txt").write_bytes(self.manifest)
        (self.release / "manifest.rsa.sig").write_bytes(b"R" * 512)
        (self.release / "manifest.mldsa87.sig").write_bytes(b"M" * 4627)

    def state(self):
        return selfcheck.check_payload(self.root)[0]

    def test_exact_bytes_and_cli(self):
        digest = hashlib.sha256(b"test").hexdigest()
        paths = sorted(str(path.relative_to(self.root)) for path in self.files)
        expected = (
            "matty-release-manifest 1\nproduct ceo.villa.matty\nkind plasma\n"
            f"version {__version__}\nplatform linux-noarch\nfiles {len(paths)}\n"
            + "".join(f"{digest} 4 {path}\n" for path in paths)
        )
        self.assertEqual(self.manifest, expected.encode("ascii"))
        tool = Path(__file__).resolve().parents[1] / "tools/plasma_manifest.py"
        cmd = [sys.executable, "-IB", tool]
        self.assertEqual(subprocess.check_output([*cmd, "generate", self.root]), self.manifest)
        self.assertNotEqual(subprocess.run([*cmd, "verify", self.root], capture_output=True).returncode, 0)

    def test_unsigned_and_wrong_signatures(self):
        self.assertEqual(self.state(), "unsigned")
        with patch.object(selfcheck, "check_payload") as check:
            self.assertEqual(selfcheck.check_local()[0], "unsigned")
            check.assert_not_called()
        self.add_release()
        self.assertEqual(self.state(), "failed")
        with patch.object(selfcheck, "_verify", return_value=True) as verify:
            self.assertEqual(self.state(), "verified")
            verify.assert_called_once_with(
                {"rsa": base64.b64encode(b"R" * 512), "mldsa87": base64.b64encode(b"M" * 4627)},
                self.manifest,
                selfcheck.PINS,
                selfcheck.DIGESTS,
            )
        with patch.object(selfcheck, "_verify", side_effect=PermissionError()):
            self.assertEqual(self.state(), "unavailable")

    @patch.object(selfcheck, "_verify", return_value=True)
    def test_valid_signatures_require_exact_contents_and_version(self, verify):
        self.add_release()
        for path in self.files:
            with self.subTest(path=path):
                path.write_bytes(b"TEST")
                self.assertEqual(self.state(), "failed")
                path.unlink()
                self.assertEqual(self.state(), "failed")
                path.write_bytes(b"test")
        extra = self.app / "extra.py"
        extra.touch()
        self.assertEqual(self.state(), "failed")
        extra.unlink()
        with patch.object(selfcheck, "__version__", "999.0.0"):
            self.assertEqual(self.state(), "failed")
        (self.release / "manifest.txt").write_bytes(self.manifest.replace(b"kind plasma", b"kind plugin"))
        self.assertEqual(self.state(), "failed")

    @patch.object(selfcheck, "_verify", return_value=True)
    def test_release_must_be_complete_and_bounded(self, verify):
        self.add_release()
        extra = self.release / "extra.py"
        extra.touch()
        self.assertEqual(self.state(), "failed")
        extra.unlink()
        manifest = self.release / "manifest.txt"
        with manifest.open("wb") as file:
            file.truncate(1024**2 + 1)
        self.assertEqual(self.state(), "failed")
        manifest.unlink()
        self.assertEqual(self.state(), "failed")
        manifest.symlink_to(self.files[0])
        self.assertEqual(self.state(), "failed")
        verify.assert_not_called()

    @patch.object(selfcheck, "_verify", return_value=True)
    def test_no_links_or_special_files(self, verify):
        self.add_release()
        for path in (self.files[0], self.app / "matty", self.root / "usr/libexec", self.release):
            with self.subTest(path=path):
                target = self.root / "other"
                path.rename(target)
                path.symlink_to(target)
                self.assertEqual(self.state(), "failed")
                path.unlink()
                target.rename(path)
        os.mkfifo(self.app / "fifo")
        self.assertEqual(self.state(), "failed")


if __name__ == "__main__":
    unittest.main()
