import hashlib
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_rpm_repo", ROOT / "tools/build_rpm_repo.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

TOOLS = ("rpmbuild", "rpmsign", "rpmkeys", "createrepo_c", "gpg", "gpgv", "zstd")
BASE = "https://packages.example/matty-plasma/fedora/45/"
RELEASE = "https://packages.example/releases/download/v1.2.3/"
SPEC = """Name: matty-plasma
Version: 1.2.3
Release: {release}
Summary: Test
License: Unlicense
BuildArch: noarch
%description
Test
%package selinux
Summary: Test policy
%description selinux
Test
%files
%files selinux
"""


class BaseUrlTests(unittest.TestCase):
    def test_only_a_literal_https_directory_is_accepted(self):
        self.assertEqual(builder.https_base(BASE.rstrip("/")), BASE)
        for bad in (
            "http://packages.example/",
            "https://user@packages.example/",
            "https://packages.example/$releasever/",
            "https://packages.example/../x/",
            "https://packages.example/a//b/",
            "https://packages.example/?x=1",
            "https://packages.example/\nenabled=0",
            "https://a.example/ https://b.example/",
        ):
            with self.subTest(bad), self.assertRaises(ValueError):
                builder.https_base(bad)


@unittest.skipUnless(all(map(shutil.which, TOOLS)), "needs Fedora's RPM signing tools")
class SignedRepositoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name)
        home = cls.root / "gnupg"
        home.mkdir(mode=0o700)
        previous = os.environ.get("GNUPGHOME")
        os.environ["GNUPGHOME"] = str(home)
        cls.addClassCleanup(
            lambda: (
                os.environ.pop("GNUPGHOME")
                if previous is None
                else os.environ.__setitem__("GNUPGHOME", previous)
            )
        )
        cls.addClassCleanup(subprocess.run, ["gpgconf", "--kill", "all"], check=False)
        cls.run_quiet(
            "gpg",
            "--batch",
            "--passphrase",
            "",
            "--quick-generate-key",
            "Throwaway",
            "rsa3072",
            "sign",
            "never",
        )
        listing = cls.run_quiet("gpg", "--batch", "--with-colons", "--list-keys")
        cls.fingerprint = next(x.split(":")[9] for x in listing.splitlines() if x.startswith("fpr"))
        cls.pair = cls.make_pair("1.fc45")

    @staticmethod
    def run_quiet(*args):
        return subprocess.run(
            args, check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        ).stdout

    @classmethod
    def make_pair(cls, release):
        top = cls.root / release
        top.mkdir()
        source = top / "matty-plasma.spec"
        source.write_text(SPEC.format(release=release))
        cls.run_quiet("rpmbuild", "-bb", "--define", f"_topdir {top}", source)
        return tuple(top / f"RPMS/noarch/{name}-1.2.3-{release}.noarch.rpm" for name in builder.PACKAGES)

    def output(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Path(directory.name) / "out"

    def test_release_and_metadata_agree(self):
        out = self.output()
        before = [path.read_bytes() for path in self.pair]
        builder.build(self.pair, out, BASE, RELEASE, self.fingerprint)
        self.assertEqual([path.read_bytes() for path in self.pair], before)

        names = [path.name for path in self.pair]
        self.assertEqual({path.name for path in (out / "release").iterdir()}, {*names, "SHA256SUMS"})
        self.assertFalse(list((out / "repo").rglob("*.rpm")))
        primary = next((out / "repo/repodata").glob("*primary.xml.zst"))
        listing = self.run_quiet("zstd", "-dc", primary)
        self.assertEqual(listing.count(f'xml:base="{RELEASE}"'), 2)
        sums = (out / "release/SHA256SUMS").read_text().splitlines()
        for name, line in zip(names, sums, strict=True):
            digest = hashlib.sha256((out / "release" / name).read_bytes()).hexdigest()
            self.assertEqual(line, f"{digest}  {name}")
            self.assertIn(digest, listing)
            self.assertIn(f'href="{name}"', listing)

        config = (out / "repo/matty-plasma.repo").read_text().splitlines()
        for line in (
            "gpgcheck=1",
            "repo_gpgcheck=1",
            f"baseurl={BASE}",
            f"gpgkey=file:///etc/pki/rpm-gpg/{builder.KEY}",
        ):
            self.assertIn(line, config)
        for path in (out / "repo").rglob("*"):
            self.assertNotIn(b"PRIVATE KEY", path.read_bytes() if path.is_file() else b"")

    def test_signed_mixed_and_foreign_packages_are_refused(self):
        out = self.output()
        builder.build(self.pair, out, BASE, RELEASE, self.fingerprint)
        signed = tuple(out / "release" / path.name for path in self.pair)
        newer = self.make_pair("2.fc45")
        foreign = self.make_pair("1.fc44")
        for pair in (signed, (self.pair[0], newer[1]), self.pair[::-1], foreign):
            with self.subTest(pair=[path.name for path in pair]), self.assertRaises(ValueError):
                builder.build(pair, out.with_name("refused"), BASE, RELEASE, self.fingerprint)
            self.assertFalse(out.with_name("refused").exists())

    def test_an_unknown_key_stages_nothing(self):
        out = self.output()
        with self.assertRaises((ValueError, subprocess.CalledProcessError)):
            builder.build(self.pair, out, BASE, RELEASE, "A" * 40)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
