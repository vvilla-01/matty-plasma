#!/usr/bin/python3 -IB
"""Check Matty's Fedora install and user state without reading file contents or changing labels."""

import argparse
import os
import stat
import sys
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

try:
    import selinux
except ImportError:
    raise SystemExit("Missing python3-libselinux. Use Fedora's /usr/bin/python3.") from None

APP = "ceo.villa.MattyPlasma"
AUTOSTART = Path("/etc/xdg/autostart") / (APP + ".desktop")
NAME = "matty-plasma"
HELPERS = {
    name: Path("/usr/libexec/matty-plasma-" + name)
    for name in ("sso", "media", "live", "voice", "encode", "bus", "wallet", "files", "sound")
}
VIDEO_SERVICE = Path("/usr/share/dbus-1/services") / (APP + ".VacuumTube.service")
VIDEO_HELPER = Path("/usr/libexec/matty-plasma-vacuumtube")
QUBES_SERVICE = Path("/usr/share/dbus-1/services") / (APP + ".Qubes.service")
QUBES_HELPER = Path("/usr/libexec/matty-plasma-qubes")
FLAGS = os.O_PATH | os.O_NOFOLLOW
ICONS = (16, 22, 24, 32, 48, 64, 96, 128, 256, 512)


@contextmanager
def descriptor(path):
    """Pin each component, including the final entry. Never resolve a user-provided symlink."""
    if path.anchor != "/" or ".." in path.parts:
        raise ValueError("expected an absolute path without parent traversal")
    fd = os.open("/", FLAGS)
    try:
        for name in path.parts[1:]:
            child = os.open(name, FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


class Check:
    def __init__(self, policy, prefix):
        self.policy = policy
        self.prefix = prefix
        self.tree = prefix / "share" / NAME
        self.required = {
            self.tree / name for name in ("matty/__init__.py", "matty/__main__.py", "matty/qml/Main.qml")
        }
        self.types = Counter()
        self.failures = self.links = 0

    def fail(self, path, reason):
        self.failures += 1
        print(f"FAIL {str(path)!r} — {reason}")

    def inspect(self, path, fd, owner, kind, recursive=False):
        info = os.fstat(fd)
        mode = info.st_mode
        is_dir = stat.S_ISDIR(mode)
        link = stat.S_ISLNK(mode)
        runtime = self.tree / "runtime"
        if link:
            if runtime not in path.parents or self.prefix == Path("/usr"):
                return self.fail(path, "unexpected symbolic link")
            self.links += 1
        elif not (is_dir or stat.S_ISREG(mode)):
            return self.fail(path, "unexpected file type")
        if stat.S_ISREG(mode):
            self.required.discard(path)
        if info.st_uid != owner:
            self.fail(path, f"owner UID {info.st_uid}, expected {owner}")
        private = kind == "config" or kind == "history" or path.suffix == ".enc"
        if not link:
            forbidden = 0o6022
            if private:
                forbidden |= 0o077 if is_dir else 0o177
                if not is_dir and info.st_nlink != 1:
                    self.fail(path, "private file has multiple hard links")
            if mode & forbidden:
                self.fail(path, f"unsafe mode {stat.S_IMODE(mode):04o}")
            if (kind == "launcher" or kind in HELPERS) and not mode & stat.S_IXUSR:
                self.fail(path, "launcher is not executable by owner")
        # Use the policy's rules for this lexical path and object class. Comparing
        # only the type permits the SELinux user field to vary by login.
        expected = selinux.selabel_lookup_raw(self.policy, str(path), mode)[1].split(":")[2]
        actual = selinux.fgetfilecon_raw(fd)[1].split(":")[2]
        self.types[actual] += 1
        if actual != expected:
            self.fail(path, f"SELinux type {actual}, expected {expected}")
        if self.prefix == Path("/usr"):
            required = None
            if kind == "launcher":
                required = "matty_plasma_exec_t"
            elif kind in HELPERS:
                required = f"matty_plasma_{kind}_exec_t"
            elif path == self.tree or self.tree in path.parents:
                required = "matty_plasma_ro_t"
            elif kind in {"config", "cache", "history", "qt"} and owner != 0:
                required = "matty_plasma_data_t"
            if required and actual != required:
                self.fail(path, f"Matty policy requires {required}, found {actual}")
        if is_dir and recursive:
            listing = os.open(".", os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=fd)
            try:
                for name in sorted(os.listdir(listing)):
                    child_kind = kind
                    if kind == "cache":
                        child_kind = (
                            "qt"
                            if name in {"qmlcache", "registry.bin"}
                            or name.startswith(("qtpipelinecache-", "qtshadercache-", "mesa_shader_cache"))
                            else "history"
                        )
                    self.path(path / name, owner, child_kind, tree=True, parent=fd)
            finally:
                os.close(listing)

    def path(self, path, owner, kind="asset", *, tree=False, optional=False, parent=None):
        try:
            if parent is None:
                with descriptor(path) as fd:
                    if tree != stat.S_ISDIR(os.fstat(fd).st_mode):
                        raise ValueError("expected a directory" if tree else "expected a regular file")
                    self.inspect(path, fd, owner, kind, tree)
            else:
                fd = os.open(path.name, FLAGS, dir_fd=parent)
                try:
                    self.inspect(path, fd, owner, kind, tree)
                finally:
                    os.close(fd)
        except FileNotFoundError as e:
            if optional and e.filename is not None:
                print(f"Absent optional path {str(path)!r}")
            else:
                self.fail(path, "missing file or SELinux rule")
        except (OSError, ValueError, TypeError, IndexError, AttributeError) as e:
            self.fail(path, str(e))

    def run(self):
        uid = os.geteuid()
        owner = 0 if self.prefix == Path("/usr") else uid
        share = self.prefix / "share"
        self.path(self.prefix / "bin" / NAME, owner, "launcher")
        if self.prefix == Path("/usr"):
            for kind, helper in HELPERS.items():
                self.path(helper, owner, kind)
            self.path(VIDEO_SERVICE, owner)
            self.path(VIDEO_HELPER, owner)
            self.path(QUBES_SERVICE, owner)
            self.path(QUBES_HELPER, owner)
            self.path(AUTOSTART, owner)
        self.path(self.tree, owner, tree=True)
        for missing in sorted(self.required):
            self.fail(missing, "missing required application file")
        for launcher in (APP, APP + ".Linked"):
            self.path(share / "applications" / (launcher + ".desktop"), owner)
        self.path(share / "metainfo" / (APP + ".metainfo.xml"), owner)
        self.path(share / "knotifications6" / (NAME + ".notifyrc"), owner)
        icons = share / "icons/hicolor"
        self.path(icons / "scalable/apps" / (APP + ".svg"), owner)
        for size in ICONS:
            self.path(icons / f"{size}x{size}" / "apps" / (APP + ".png"), owner)
        self.path(Path("/etc/xdg") / NAME / "defaults.json", 0, optional=True)
        for key, fallback, kind in (
            ("XDG_CONFIG_HOME", ".config", "config"),
            ("XDG_CACHE_HOME", ".cache", "cache"),
        ):
            root = Path(os.environ.get(key) or Path.home() / fallback)
            self.path(root / NAME, uid, kind, tree=True, optional=True)
            if kind == "cache":
                self.path(root / APP, uid, "qt", tree=True, optional=True)
        print(
            "Checked types",
            ", ".join(f"{key} ({value})" for key, value in sorted(self.types.items())) or "none",
        )
        print(
            f"Checked {self.types.total()} entries including {self.links} runtime symlinks. Findings {self.failures}."
        )
        return int(bool(self.failures))

    def manifest(self):
        """Look up deployed paths without accessing the installed files or staging directory."""
        self.required.add(Path("/usr/bin") / NAME)
        self.required.update(HELPERS.values())
        self.required.update((VIDEO_SERVICE, VIDEO_HELPER, QUBES_SERVICE, QUBES_HELPER))
        self.required.add(AUTOSTART)
        for line in sys.stdin:
            mode, name = line.rstrip("\n").split("\t", 1)
            mode, path = int(mode), Path(name)
            if (
                (Path("/usr") not in path.parents and path != AUTOSTART)
                or (path == AUTOSTART and not stat.S_ISREG(mode))
                or ".." in path.parts
                or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode))
                or mode & 0o6022
            ):
                raise ValueError(f"unexpected RPM entry or unsafe permissions {name!r}")
            expected = selinux.selabel_lookup_raw(self.policy, name, mode)[1].split(":")[2]
            self.types[expected] += 1
            if stat.S_ISREG(mode):
                self.required.discard(path)
        if self.required:
            raise ValueError("incomplete Matty RPM manifest")
        print(f"Expected types for {self.types.total()} RPM paths", dict(self.types))
        print("Manifest only. Installed labels and ownership were not inspected.")
        return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--rpm-manifest",
        action="store_true",
        help="Read decimal mode and installed path, tab-separated, from stdin. Check policy mappings only.",
    )
    group.add_argument(
        "--system",
        action="store_true",
        help="Check /usr instead of ~/.local. User state is always the calling user's.",
    )
    args = parser.parse_args()
    try:
        if selinux.is_selinux_enabled() != 1:
            raise RuntimeError("SELinux is disabled or unavailable")
        enforcing = selinux.security_getenforce()
        policy = selinux.selinux_getpolicytype()[1]
        print("SELinux", "enforcing" if enforcing == 1 else "not enforcing", "policy", policy)
        if enforcing != 1 or policy != "targeted":
            raise RuntimeError("expected enforcing mode and targeted policy")
        handle = selinux.selabel_open(selinux.SELABEL_CTX_FILE, None, 0)
        try:
            check = Check(
                handle, Path("/usr") if args.system or args.rpm_manifest else Path.home() / ".local"
            )
            return check.manifest() if args.rpm_manifest else check.run()
        finally:
            selinux.selabel_close(handle)
    except (RuntimeError, OSError, ValueError) as exc:
        print("FAIL", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
