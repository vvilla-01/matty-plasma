"""One private pipe exchange with the RPM's sandboxed GitLab browser."""

import re

from PySide6.QtCore import QCoreApplication, QObject, QProcess, QTimer

from .config import normalize

HELPER = "/usr/libexec/matty-plasma-sso"
FAILURE = "GitLab sign-in stopped. Check Qt WebEngine and the installed Matty policy, or use another sign-in method."


def site_line(base):
    if len(base) > 4096 or not base.startswith("https://") or normalize(base) != base:
        raise ValueError("GitLab sign-in needs a valid HTTPS server address.")
    return base.encode("ascii") + b"\n"


class SignIn(QObject):
    def __init__(self, base, accept, cancel):
        self.line = site_line(base)
        app = QCoreApplication.instance()
        super().__init__(app)
        self.accept = accept
        self.cancel = cancel
        self.done = False
        self.reply = b""
        self.worker = worker = QProcess(self)
        worker.setStandardErrorFile(QProcess.nullDevice())
        flags = QProcess.UnixProcessFlag
        worker.setUnixProcessParameters(flags.CloseFileDescriptors | flags.DisableCoreDumps)
        worker.started.connect(self._started)
        worker.readyReadStandardOutput.connect(self._read)
        worker.errorOccurred.connect(self._error)
        worker.finished.connect(self._finished)
        app.aboutToQuit.connect(self.close)

    def show(self):
        self.worker.start(HELPER, [])

    def _started(self):
        if not self.done and self.worker.write(self.line) != len(self.line):
            self._fail()

    def _read(self):
        if self.done:
            return
        self.reply += bytes(self.worker.read(2050))
        if len(self.reply) > 2049:
            self._fail()

    def close(self):
        if self.done:
            return
        self.done = True
        self.reply = b""
        self.accept = self.cancel = None
        # The helper observes EOF on its private input and closes its profile.
        self.worker.closeWriteChannel()
        if self.worker.state() == QProcess.NotRunning:
            self.deleteLater()
        else:
            QTimer.singleShot(2000, self.worker, self.worker.kill)

    def _fail(self):
        if not self.done:
            cancel = self.cancel
            self.close()
            cancel(FAILURE)

    def _error(self, error):
        self._fail()

    def _finished(self, code, status):
        self.deleteLater()
        if self.done:
            return
        self._read()
        if self.done:
            return
        if status != QProcess.NormalExit:
            return self._fail()
        if code == 0 and re.fullmatch(rb"[!-~]{1,2048}\n", self.reply):
            accept, token = self.accept, self.reply[:-1].decode("ascii")
            self.close()
            accept(token)
        elif code == 2 and not self.reply:
            cancel = self.cancel
            self.close()
            cancel("Sign-in cancelled.")
        else:
            self._fail()
