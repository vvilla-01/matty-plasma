"""Independent, display-only evidence for the app, plugin and current session."""

import re
import weakref

from PySide6.QtCore import Property, QObject, QThreadPool, Signal, Slot
from shiboken6 import isValid

from . import attest, policy


def background_check(owner, signal, ticket, check):
    """Run file I/O and OpenSSL outside the UI thread, without retaining a closed account."""
    target = weakref.ref(owner)

    def work():
        state, detail = check()
        receiver = target()
        if receiver is not None and isValid(receiver):
            getattr(receiver, signal).emit(ticket, state, detail)

    QThreadPool.globalInstance().start(work)


class BuildCheck(QObject):
    """One local file check for the window, shared by every account."""

    changed = Signal()
    completed = Signal(int, str, str)
    state = Property(str, lambda s: s._state, notify=changed)
    detail = Property(str, lambda s: s._detail, notify=changed)

    def __init__(self, parent):
        super().__init__(parent)
        self._state, self._detail = "", ""
        self.completed.connect(self._finish)
        self.refresh()

    @Slot()
    def refresh(self):
        if self._state == "checking":
            return
        from .selfcheck import check_local

        self._state, self._detail = "checking", "Checking the installed files…"
        self.changed.emit()
        background_check(self, "completed", 0, check_local)

    @Slot(int, str, str)
    def _finish(self, _ticket, state, detail):
        self._state, self._detail = state, detail
        self.changed.emit()


def session_result(app, refusal):
    """Only /access can report success. Local signatures never replace a server verdict."""
    if refusal:
        if refusal == "app_outdated":
            return "outdated", policy.message(refusal)
        return "blocked", policy.message(refusal)
    if not app:
        return "unavailable", "This plugin did not report an app check."
    if app.get("check") == "off":
        return "off", "This server has turned off app verification."
    if app.get("state") == "verified":
        if app.get("development") is True:
            return "development", "The server accepted a development session."
        return "verified", "The server accepted this sign-in session."
    if app.get("state") == "unverified":
        return "failed", "The server did not verify this session."
    if app.get("desktop") not in attest.MODES:
        return "pending", "This server does not verify computers. An administrator can turn that on."
    return "pending", "This computer has not proved itself to the server yet."


def report(access, status, release, refusal, proof=None):
    """Never use server text for a badge, a status label or instructions.

    `serverReason` is the server's own sentence. The panel shows it as a quotation.
    """
    proof = proof or {}
    version = access.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,9}){2}", version):
        version = ""
    if status != "current":
        text = {
            "preview": "Offline preview. No server was contacted.",
            "disconnected": "Sign in to check a server.",
            "absent": "Matty Plugin is not installed.",
            "unsupported": "Matty Plugin 4 or later is required.",
            "checking": "Reading the server’s policy…",
        }.get(status, "Could not refresh the server’s policy.")
        state = "checking" if status == "checking" else "unavailable"
        verdict, detail = (
            session_result({}, refusal) if refusal in ("app_outdated", "app_unverified") else (state, text)
        )
        return dict(
            sessionState=verdict,
            sessionDetail=detail,
            policy="",
            releaseState=state,
            releaseDetail="No current plugin manifest.",
            version="",
            serverReason="",
            fingerprint="",
            canProve=False,
        )
    app = access.get("app")
    app = app if isinstance(app, dict) else {}
    state, detail = session_result(app, refusal)
    if state != "verified":
        if proof.get("busy"):
            state, detail = "checking", "Proving this computer to the server…"
        elif proof.get("problem") and app.get("check") != "off":
            detail += " " + proof["problem"]
    # Why it refused this attempt says more than its last verdict.
    reason = proof.get("reason") or attest.reason(app)
    mode = app.get("check")
    labels = {"off": "Off", "report": "Report only", "require": "Required"}
    label = labels.get(mode, "") if isinstance(mode, str) else ""
    minimum = app.get("minimum")
    if isinstance(minimum, str) and re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,9}){2}", minimum):
        label += ("  ·  " if label else "") + "Minimum " + minimum
    return dict(
        sessionState=state,
        sessionDetail=detail,
        policy=label,
        releaseState=release[0],
        releaseDetail=release[1],
        version=version,
        serverReason=reason if state not in ("verified", "off") else "",
        fingerprint=proof.get("fingerprint", ""),
        canProve=bool(proof.get("ready")) and state in ("blocked", "failed", "pending"),
    )
