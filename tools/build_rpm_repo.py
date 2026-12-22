#!/usr/bin/python3 -IB
"""Stage a signed Fedora 45 Matty release locally. Never publish or generate keys.

The output has two directories. release/ holds the signed RPMs for a GitHub release.
repo/ holds the small signed metadata that DNF reads, which points at that release.
"""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

PACKAGES = ("matty-plasma", "matty-plasma-selinux")
KEY = "RPM-GPG-KEY-matty-plasma"


def https_base(value):
    # DNF expands variables and parses lists. Allow only a literal HTTPS directory.
    url = urlsplit(value)
    if not (
        re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/[A-Za-z0-9._~/-]*)?", value)
        and url.port != 0
        and all(
            re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
            for label in url.hostname.split(".")
        )
        and not {".", ".."}.intersection(url.path.split("/"))
        and "//" not in url.path
    ):
        raise ValueError("use a literal HTTPS base URL without credentials, variables, query or fragment")
    return value.rstrip("/") + "/"


def run(*args):
    return subprocess.check_output(args, text=True, env={**os.environ, "LC_ALL": "C"})


def copy_pair(sources, release_dir, rpmkeys):
    query = "%{NAME} %{EVR} %{ARCH} %{SOURCERPM} %|OPENPGP?{signed}:{unsigned}|"
    packages = []
    release = None
    for source, name in zip(sources, PACKAGES, strict=True):
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"expected a regular RPM file for {name}")
        copy = release_dir / f"{name}.rpm"
        shutil.copyfile(source, copy)
        # Check the bytes we will sign, independently of the caller's filenames.
        checks = run(*rpmkeys, "--nosignature", "-Kv", copy)
        if not all(
            re.search(rf"^ +{part} SHA(256|384|512) digest: OK$", checks, re.M)
            for part in ("Header", "Payload")
        ):
            raise ValueError(f"missing verified header or payload digest for {name}")
        header = run("rpm", "-qp", "--qf", query, copy)
        match = re.fullmatch(
            rf"{name} ([0-9][A-Za-z0-9.~^+]*-[0-9][A-Za-z0-9.]*\.fc45) noarch matty-plasma-\1\.src\.rpm unsigned",
            header,
        )
        if not match or (release is not None and release != match[1]):
            raise ValueError(f"expected unsigned {name} from the same Fedora 45 noarch build")
        release = match[1]
        packages.append(copy.rename(release_dir / f"{name}-{release}.noarch.rpm"))
    return packages


def build(sources, output, base_url, packages_url, fingerprint):
    base = https_base(base_url)
    packages_base = https_base(packages_url)
    if not re.fullmatch(r"[0-9A-F]{40}(?:[0-9A-F]{24})?", fingerprint):
        raise ValueError("provide a full primary OpenPGP fingerprint in hexadecimal")
    if output.exists() or output.is_symlink():
        raise ValueError("choose a new output directory")

    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".matty-build-") as directory:
        work = Path(directory)
        staged = work / "staged"
        repo = staged / "repo"
        release_dir = staged / "release"
        repo.mkdir(parents=True)
        release_dir.mkdir()
        db = work / "rpmdb"
        db.mkdir()
        rpmkeys = ("rpmkeys", "--define", "_keyring rpmdb", "--dbpath", db)
        packages = copy_pair(sources, release_dir, rpmkeys)

        # Only the requested certificate may validate the staged files.
        key = repo / KEY
        key.write_text(run("gpg", "--batch", "--armor", "--export", fingerprint), encoding="ascii")
        run(*rpmkeys, "--import", key)
        imported = run(*rpmkeys, "--list").splitlines()
        if len(imported) != 1 or imported[0].split()[0].upper() != fingerprint:
            raise ValueError("exported key does not match the requested primary fingerprint")
        keyring = work / "verify.gpg"
        run("gpg", "--batch", "--dearmor", "--output", keyring, key)
        run("rpmsign", "--define", "_openpgp_sign gpg", "--key-id", fingerprint, "--addsign", *packages)
        for package in packages:
            result = run(*rpmkeys, "-Kv", package)
            if not re.search(
                r"^ +Header OpenPGP .* signature, key fingerprint: [a-fA-F0-9]+: OK$", result, re.M
            ):
                raise ValueError(f"missing verified signature for {package.name}")
            print(f"Verified {package.name}")

        sums = "".join(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in packages
        )
        (release_dir / "SHA256SUMS").write_text(sums, encoding="ascii")
        run(
            "createrepo_c",
            "--checksum",
            "sha256",
            "--baseurl",
            packages_base,
            "--outputdir",
            repo,
            release_dir,
        )
        # The key is read from the computer, never from the site. With an https gpgkey,
        # an unattended update would accept whatever key the site offers next.
        config = repo / "matty-plasma.repo"
        config.write_text(
            f"""[matty-plasma]
name=Matty Plasma for Fedora 45
baseurl={base}
enabled=1
includepkgs={",".join(PACKAGES)}
gpgkey=file:///etc/pki/rpm-gpg/{KEY}
gpgcheck=1
repo_gpgcheck=1
sslverify=1
skip_if_unavailable=1
""",
            encoding="ascii",
        )
        for path in (repo / "repodata/repomd.xml", config):
            run("gpg", "--batch", "--local-user", fingerprint, "--armor", "--detach-sign", path)
            run("gpgv", "--homedir", work, "--keyring", keyring, str(path) + ".asc", path)
        for item in (staged, *staged.rglob("*")):
            item.chmod(0o755 if item.is_dir() else 0o644)
        staged.rename(output)
    print(f"Staged {output} for {base} and {packages_base} with key {fingerprint}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="HTTPS directory containing repodata/")
    parser.add_argument("--packages-url", required=True, help="HTTPS directory that will serve the RPMs")
    parser.add_argument("--fingerprint", required=True, help="full primary GnuPG fingerprint")
    parser.add_argument("--output", required=True, type=Path, help="new directory in a trusted parent")
    parser.add_argument("app", type=Path)
    parser.add_argument("policy", type=Path)
    args = parser.parse_args()
    try:
        build(
            (args.app, args.policy),
            args.output.absolute(),
            args.base_url,
            args.packages_url,
            args.fingerprint.upper(),
        )
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Repository build failed. {error}\n")


if __name__ == "__main__":
    main()
