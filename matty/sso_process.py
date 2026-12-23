"""One private pipe exchange per isolated RPM browser process."""

import re

from PySide6.QtCore import QCoreApplication, QObject, QProcess, QProcessEnvironment, QTimer

from .config import normalize

HELPER = "/usr/libexec/matty-plasma-sso"
FAILURE = "GitLab sign-in stopped. Check Qt WebEngine and the installed Matty policy, or use another sign-in method."


def site_line(base):
    if len(base) > 4096 or not base.startswith("https://") or normalize(base) != base:
        raise ValueError("GitLab sign-in needs a valid HTTPS server address.")
    return base.encode("ascii") + b"\n"


class _Browser(QObject):
    def __init__(self, line, accept, cancel):
        self.line = line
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
        # Do not forward wallet, session bus, proxy credentials or arbitrary
        # application variables into a web renderer.
        source = QProcessEnvironment.systemEnvironment()
        env = QProcessEnvironment()
        env.insert("PATH", "/usr/bin:/bin")
        for key in (
            "LANG",
            "LC_ALL",
            "DISPLAY",
            "XAUTHORITY",
            "WAYLAND_DISPLAY",
            "XDG_SESSION_TYPE",
            "XDG_RUNTIME_DIR",
            "QT_QPA_PLATFORM",
            "PULSE_SERVER",
        ):
            if source.contains(key):
                env.insert(key, source.value(key))
        self.worker.setProcessEnvironment(env)

        app.aboutToQuit.connect(self.shutdown)

    def shutdown(self):
        # A normal close gives WebEngine time to observe EOF asynchronously.
        # Once the event loop stops its kill timer will no longer be delivered.
        self.close()
        if self.worker.state() != QProcess.NotRunning and not self.worker.waitForFinished(1500):
            self.worker.kill()
            self.worker.waitForFinished(500)

    def show(self):
        self.worker.start(HELPER, [])

    def _started(self):
        line, self.line = self.line, b""
        if not self.done and self.worker.write(line) != len(line):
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
        self.line = b""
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


class SignIn(_Browser):
    def __init__(self, base, accept, cancel):
        super().__init__(site_line(base), accept, cancel)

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


class PlayerProcess(_Browser):
    """A player never returns data, including URLs. Only fixed exit codes are accepted."""

    def __init__(self, line, done):
        super().__init__(line, done, None)
        self._mute_on_start = False

    def _started(self):
        super()._started()
        if self._mute_on_start:
            self.protectOutput()

    def protectOutput(self):
        if self.done:
            return
        if self.line:
            # The ticket must be the first message even if the device
            # disappears before QProcess has finished starting.
            self._mute_on_start = True
        elif self.worker.write(b"M") != 1:
            self._fail()

    def _fail(self):
        if not self.done:
            done = self.accept
            self.close()
            done(False, "Twitch player unavailable. Use Open on Twitch or check the installed Matty RPM.")

    def _finished(self, code, status):
        self.deleteLater()
        if self.done:
            return
        self._read()
        if self.done:
            return
        if status != QProcess.NormalExit or code not in (0, 3) or self.reply:
            return self._fail()
        done = self.accept
        self.close()
        done(code == 3, "")
