#!/usr/bin/python3 -IB
"""One RPM GitLab browser. Never expose the session cookie on the command line."""

import os
import re
import stat
import sys
import tempfile

import selinux

enabled = selinux.is_selinux_enabled()
if enabled < 0 or (enabled and selinux.getcon()[1].split(":")[2] != "matty_plasma_sso_t"):
    sys.exit(1)
if len(sys.argv) != 1 or not all(stat.S_ISFIFO(os.fstat(fd).st_mode) for fd in (0, 1)):
    sys.exit(1)

sys.path.insert(0, "/usr/share/matty-plasma")


def browser(home):
    # Keep the compositor socket, but isolate all persistent browser state.
    os.environ.update(
        HOME=home,
        TMPDIR=home,
        XDG_CONFIG_HOME=home + "/config",
        XDG_CONFIG_DIRS="/etc/xdg",
        XDG_DATA_HOME=home + "/data",
        XDG_STATE_HOME=home + "/state",
        XDG_CACHE_HOME=home + "/cache",
        DBUS_SESSION_BUS_ADDRESS="unix:path=" + home + "/no-session-bus",
        GALLIUM_DRIVER="softpipe",
        MESA_SHADER_CACHE_DISABLE="true",
        QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --js-flags=--jitless",
    )
    for key in (
        "QTWEBENGINE_DISABLE_SANDBOX",
        "QTWEBENGINE_REMOTE_DEBUGGING",
        "SSLKEYLOGFILE",
        "GST_REGISTRY",
        "GST_REGISTRY_1_0",
        "MESA_SHADER_CACHE_DIR",
    ):
        os.environ.pop(key, None)
    if not os.environ.get("XDG_RUNTIME_DIR"):
        os.environ["XDG_RUNTIME_DIR"] = home

    from PySide6.QtCore import QCoreApplication, QSocketNotifier, Qt
    from PySide6.QtWidgets import QApplication

    from matty.sso_process import site_line

    line = sys.stdin.buffer.readline(4098)
    base = line[:-1].decode("ascii")
    if line != site_line(base):
        return 1, None

    from PySide6.QtWebEngineCore import QWebEnginePage

    from matty.sso import SignIn

    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(["matty-plasma-sso"])
    result = []
    win = SignIn(base, result.append, lambda _: None)
    notifier = QSocketNotifier(0, QSocketNotifier.Type.Read)

    def cancel(*_):
        notifier.setEnabled(False)
        win.close()

    def renderer_stopped(status, code):
        if status != QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus:
            app.exit(1)

    notifier.activated.connect(cancel)
    win.page().renderProcessTerminated.connect(renderer_stopped)
    win.show()
    status = app.exec()
    app.shutdown()
    if status or len(result) > 1:
        return 1, None
    if not result:
        return 2, None
    if not re.fullmatch(r"[!-~]{1,2048}", result[0]):
        return 1, None
    return 0, result[0]


def main():
    os.umask(0o077)
    # Reserve a non-inheritable result descriptor before starting WebEngine.
    # Qt, Chromium and their children cannot mix diagnostic output into the reply.
    with os.fdopen(os.dup(1), "wb") as channel, open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="matty-sso-") as home:
            status, token = browser(home)
        if token:
            channel.write(token.encode("ascii") + b"\n")
        return status


sys.exit(main())
