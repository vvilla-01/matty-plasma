#!/usr/bin/python3 -IB
"""One private RPM browser per GitLab login or Twitch player."""

import os
import re
import stat
import sys
import tempfile
from contextlib import suppress

import selinux

enabled = selinux.is_selinux_enabled()
if enabled < 0 or (
    enabled
    and (selinux.security_getenforce() != 1 or selinux.getcon()[1].split(":")[2] != "matty_plasma_sso_t")
):
    sys.exit(1)
if len(sys.argv) != 1 or not all(stat.S_ISFIFO(os.fstat(fd).st_mode) for fd in (0, 1)):
    sys.exit(1)

sys.path.insert(0, "/usr/share/matty-plasma")


def browser(home, channel):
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
        DBUS_SYSTEM_BUS_ADDRESS="unix:path=" + home + "/no-system-bus",
        # Both views reject client certificates. Keep NSS/OpenSC from probing
        # the user's smart-card daemon when loading the system trust store.
        PCSCLITE_CSOCK_NAME=home + "/no-pcsc",
        # The parent passes only display and locale settings. Keep Qt's
        # diagnostics on the helper's private stderr, away from journald.
        QT_FORCE_STDERR_LOGGING="1",
        # Chromium probes video devices even with --disable-gpu. As in the
        # main launcher, avoid iHD's shared SysV semaphore and lavapipe's
        # /dev/udmabuf allocator. Use the software media path in this domain.
        LIBVA_DRIVERS_PATH="/usr/share/matty-plasma/no-va-drivers",
        VK_LOADER_DRIVERS_DISABLE="lvp_icd*",
        GST_DISABLE_UDMABUF="1",
        QT_FFMPEG_DECODING_HW_DEVICE_TYPES=",",
        QT_FFMPEG_ENCODING_HW_DEVICE_TYPES=",",
        QT_QUICK_BACKEND="software",
        LIBGL_ALWAYS_SOFTWARE="1",
        GALLIUM_DRIVER="softpipe",
        MESA_SHADER_CACHE_DISABLE="true",
        QV4_FORCE_INTERPRETER="1",
        QT_ENABLE_REGEXP_JIT="0",
        QT_XCB_NO_MITSHM="1",
        ORC_CODE="backup",
        # Chromium still enumerates the Intel render node during GPU process startup.
        QTWEBENGINE_CHROMIUM_FLAGS=f"--disable-gpu --js-flags=--jitless --render-node-override={home}/no-render-node",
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
    # libpulse must only connect to the sound filter. Its automatic
    # discovery otherwise tries to change the shared login directory.
    os.environ.setdefault("PULSE_SERVER", "unix:/run/matty-plasma-no-sound")

    from PySide6.QtCore import QCoreApplication, QSocketNotifier, Qt
    from PySide6.QtWidgets import QApplication

    from matty.process_security import disable_dumping
    from matty.sso_process import site_line

    # Do not let a buffered read swallow a mute command queued alongside
    # the initial player ticket before the socket notifier is installed.
    line = sys.stdin.buffer.raw.readline(4160)
    # Matty up to 0.40.0 says Twitch and keeps running while an update replaces
    # this helper. It has no way back to a player that was put away.
    old = line.startswith((b"Twitch ", b"TwitchTV "))
    if old:
        line = line.replace(b"Twitch", b"Player", 1)
    player = line.startswith((b"Player ", b"PlayerTV ", b"PlayerOver "))
    if player:
        from matty.twitch import player_line

        tv = line.startswith(b"PlayerTV ")
        url, below = line.partition(b" ")[2][:-1].decode("ascii"), ""
        if line.startswith(b"PlayerOver "):
            below, _, url = url.partition(" ")
        if line != player_line(url, tv, below):
            return 1, None
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] += " --disable-quic --disable-background-networking"
    else:
        base = line[:-1].decode("ascii")
        if line != site_line(base):
            return 1, None

    from PySide6.QtWebEngineCore import QWebEnginePage

    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(["matty-plasma-sso"])
    result = []
    if player:
        from matty.twitch_view import TwitchWindow

        def tell(letter):
            # Matty accepts these letters and nothing else. Its end closes first when it quits.
            with suppress(OSError):
                channel.write(letter.encode("ascii"))
                channel.flush()

        app.setDesktopFileName("ceo.villa.MattyPlasma")
        win = TwitchWindow(url, tv, None if old else tell, below)
        commands = {ord("M"): win.protectOutput, ord("U"): win.unmute, ord("S"): win.present}
    else:
        from matty.sso import SignIn

        win = SignIn(base, result.append, lambda _: None)
    # Chromium needs its normal /proc ownership while creating its user
    # namespace. Protect the helper before showing UI or dispatching callbacks.
    disable_dumping()
    notifier = QSocketNotifier(0, QSocketNotifier.Type.Read)

    def command(*_):
        if player:
            data = os.read(0, 256)
            if data and not data.strip(bytes(commands)):
                for letter in data:
                    commands[letter]()
                return
        # EOF, any other input or an interrupted login closes the helper.
        notifier.setEnabled(False)
        (win.finish if player else win.close)()

    def renderer_stopped(status, code):
        if status != QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus:
            app.exit(1)

    notifier.activated.connect(command)
    win.page().renderProcessTerminated.connect(renderer_stopped)
    win.show()
    status = app.exec()
    outside = player and win.outside
    app.shutdown()
    if status or len(result) > 1:
        return 1, None
    if player:
        return (3 if outside else 0), None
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
            status, token = browser(home, channel)
        if token:
            channel.write(token.encode("ascii") + b"\n")
        return status


sys.exit(main())
