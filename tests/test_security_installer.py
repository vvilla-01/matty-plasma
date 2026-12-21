"""Unprivileged installer checks with deterministic RPM metadata and real SHA-256 files."""

import hashlib
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

INSTALLER = Path(__file__).resolve().parents[1] / "tools/install_confined.sh"
DIGESTS = "    Header SHA256 digest: OK\n    Payload SHA256 digest: OK\n"


class InstallerChecks(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = self.root / "source/tools/install_confined.sh"
        self.script.parent.mkdir(parents=True)
        source = INSTALLER.read_text()
        self.build = re.search(r"^default_build=(\S+)$", source, re.M)[1]
        self.assertRegex(self.build, r"^[\d.]+-\d+\.fc45$")
        # Only the copy sees fixture commands. No RPM database or installed
        # packages are required to run the regression suite from a source tarball.
        self.script.write_text(source.replace("export PATH=", 'export PATH="$PWD/bin":', 1))
        (self.root / "bin").mkdir()
        for name, body in (
            ("rpm", '[[ $1 == -qp && $2 == --qf ]] && cat "$4.header"'),
            ("rpmkeys", '[[ $1 == --nosignature && $2 == -Kv ]] && cat "$3.digests"'),
        ):
            command = self.root / "bin" / name
            command.write_text("#!/bin/bash\n" + body + "\n")
            command.chmod(0o700)
        self.app, self.policy = self.pair(self.build)
        self.sums = self.root / "SHA256SUMS"

    def pair(self, build):
        paths = []
        for name in ("matty-plasma", "matty-plasma-selinux"):
            path = self.root / f"{name}-{build}.noarch.rpm"
            path.write_bytes(name.encode())
            path.with_suffix(".rpm.header").write_text(
                f"{build} 12345 unsigned {name} noarch matty-plasma-{build}.src.rpm 0"
            )
            path.with_suffix(".rpm.digests").write_text(DIGESTS)
            paths.append(path)
        return paths

    def check(self, *files, valid=True):
        result = subprocess.run(
            ["/usr/bin/bash", self.script, "--check-only", *files],
            cwd=self.root,
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode == 0, valid, result.stderr + result.stdout)
        if valid:
            self.assertIn("RPM metadata and digests verified", result.stdout)
        return result.stdout

    @staticmethod
    def line(path):
        return f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"

    def test_default_manifest_is_optional_but_both_records_must_match_exactly(self):
        self.check()
        app, policy = map(self.line, (self.app, self.policy))
        self.sums.write_text(app + policy + "0" * 64 + "  unrelated.rpm\n")
        self.assertIn("match SHA256SUMS", self.check())
        for text in (app, policy, app + policy * 2, app + policy.replace(".rpm", ".rpm.old")):
            with self.subTest(text=text):
                self.sums.write_text(text)
                self.check(valid=False)
        self.sums.write_text(app + policy)
        self.policy.write_bytes(b"changed")
        self.check(valid=False)

    def test_default_rejects_mismatched_metadata_even_for_verified_files(self):
        self.sums.write_text(self.line(self.app) + self.line(self.policy))
        header = self.policy.with_suffix(".rpm.header")
        original = header.read_text()
        for old, new in (
            ("matty-plasma-selinux", "matty-plasma"),
            ("noarch", "x86_64"),
            (".src.rpm", ".nosrc.rpm"),
            ("12345", "12346"),
            ("unsigned", "signed"),
        ):
            with self.subTest(field=old):
                header.write_text(original.replace(old, new))
                self.check(valid=False)
        header.write_text(original)
        for path in (self.app, self.policy):
            header = path.with_suffix(".rpm.header")
            header.write_text(header.read_text().replace(self.build, "1.2.3-7.fc45"))
        self.check(valid=False)

    def test_header_and_payload_must_verify_for_each_package(self):
        for path in (self.app, self.policy):
            report = path.with_suffix(".rpm.digests")
            for section in ("Header", "Payload"):
                with self.subTest(path=path, section=section):
                    report.write_text(DIGESTS.replace(section + " SHA256", section + " SHA1"))
                    self.check(valid=False)
            report.write_text(DIGESTS)

    def test_explicit_matched_custom_build_needs_no_release_manifest(self):
        self.sums.write_text(self.line(self.app) + self.line(self.policy))
        app, policy = self.pair("1.2.3-7.fc45")
        self.check(app, policy)
        self.check(app, self.policy, valid=False)
        self.check(policy, app, valid=False)
        alias = self.root / "alias.rpm"
        alias.symlink_to(app)
        self.check(alias, policy, valid=False)
