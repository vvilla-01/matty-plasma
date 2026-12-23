"""Matty's own entries in the desktop wallet. Never fall back to plaintext storage.

An open wallet gives every entry to any program that can reach it. The packaged
application cannot. It asks a small helper in an SELinux domain of its own,
which reads, saves and deletes nothing but the entries stored under Matty's name.
It signs with the keys that prove this computer and never gives them out.
"""

import base64
import json
import socket
import subprocess
from threading import Lock

HELPER = "/usr/libexec/matty-plasma-wallet"
LIMIT = 65536
# Set once the launcher has started the helper. A source checkout has none.
_helper = None


class Entries:
    """The wallet itself, through its Secret Service API."""

    def __init__(self):
        import gi

        gi.require_version("Secret", "1")
        from gi.repository import Secret

        self.secret = Secret
        self.schema = Secret.Schema.new(
            "ceo.villa.MattyPlasma", Secret.SchemaFlags.NONE, {"site": Secret.SchemaAttributeType.STRING}
        )

    def get(self, name):
        return self.secret.password_lookup_sync(self.schema, {"site": name}, None) or ""

    def save(self, name, text):
        if not self.secret.password_store_sync(
            self.schema,
            {"site": name},
            self.secret.COLLECTION_DEFAULT,
            "Matty Plasma · " + name,
            text,
            None,
        ):
            raise RuntimeError("The wallet could not save this session.")

    def forget(self, name):
        self.secret.password_clear_sync(self.schema, {"site": name}, None)


class Helper:
    """The same entries, for a process that cannot reach the wallet."""

    def __init__(self):
        self.lock = Lock()
        self.number = 0
        self.link, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with theirs:
            try:
                subprocess.Popen(
                    [HELPER], stdin=theirs, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd="/"
                )
            except OSError:
                pass  # Each request then fails, as with a wallet that is missing.

    def ask(self, action, name="", text=""):
        """Wait for the answer, which can take until somebody has unlocked the wallet."""
        with self.lock:
            self.number += 1
            message = json.dumps([self.number, action, name, text]).encode()
            if len(message) > LIMIT:
                raise ValueError("Too large for the wallet.")
            self.link.send(message)
            number = None
            # Skip the answer to a request that was interrupted.
            while number != self.number:
                answer = self.link.recv(LIMIT)
                if not answer:
                    raise OSError("The wallet helper stopped.")
                number, done, result = json.loads(answer)
        if not done:
            raise RuntimeError("The wallet refused this request.")
        return result

    def get(self, name):
        return self.ask("get", name)

    def save(self, name, text):
        self.ask("save", name, text)

    def forget(self, name):
        self.ask("forget", name)


class HelpersKey:
    """A computer key that stays with the helper."""

    def __init__(self, helper, name):
        self.helper, self.name = helper, name
        self.public = base64.b64decode(helper.ask("public", name))

    def sign(self, *parts):
        return base64.b64decode(self.helper.ask("sign", self.name, json.dumps(parts)))


def start_helper():
    """Call this while the process can still reach the login session."""
    global _helper
    _helper = Helper()


def check_helper():
    """For the installed self-test. "ready", "missing" if this login has no wallet, or an exception."""
    if _helper is None:
        raise RuntimeError("Only the packaged application has a wallet helper.")
    return _helper.ask("check")


class Wallet:
    def __init__(self):
        self.entries = _helper or Entries()

    def get(self, site):
        return json.loads(self.entries.get(site) or "{}")

    def save(self, site, obj):
        self.entries.save(site, json.dumps(obj))

    def forget(self, site):
        self.entries.forget(site)

    def computer(self, site, uid):
        """The key that proves this computer to one server and account."""
        from . import computer_key

        name = computer_key.entry(site, uid)
        if isinstance(self.entries, Helper):
            return HelpersKey(self.entries, name)
        return computer_key.saved(self.entries, name)
