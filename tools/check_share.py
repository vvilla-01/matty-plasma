#!/usr/bin/env python3
"""Share into a running Matty, exercise review and draft uploads on an isolated bus."""

import json
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QT_FORCE_STDERR_LOGGING="1")

from PySide6.QtCore import QObject, Qt, QTimer, qInstallMessageHandler
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_session import Mattermost

from matty.__main__ import main

root = Path(__file__).resolve().parents[1]
original = QApplication.exec
errors = []
tv = "--bigscreen" in sys.argv


def log(kind, context, message):
    if ".qml:" in message or "polish()" in message:
        print(message, file=sys.stderr)
        errors.append(message)


def run(*_):
    window = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))
    context = QQmlEngine.contextForObject(window)
    client = context.contextProperty("client")
    share = context.contextProperty("share")
    a, b = Mattermost(), Mattermost()
    b.token = "second-session"

    def item(name):
        obj = window.findChild(QObject, name)
        assert obj is not None, name
        return obj

    def wait(check):
        for _ in range(240):
            if check():
                return
            QTest.qWait(25)
        raise AssertionError((client.error, client.site, window.activeFocusItem(), a.errors, b.errors))

    def ready():
        wait(lambda: item("shareReview").property("opened"))
        wait(lambda: window.activeFocusItem().objectName() == "shareCancelButton")

    def press(*keys):
        for key in keys:
            QTest.keyClick(window, key)
            QTest.qWait(110)

    def click(name):
        item(name).click()
        QTest.qWait(130)

    def forward(*args):
        with subprocess.Popen(
            [sys.executable, "-m", "matty", *args],
            cwd=root,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        ) as process:
            try:
                wait(lambda: process.poll() is not None)
                assert process.returncode == 0, process.stderr.read()
            finally:
                if process.poll() is None:
                    process.terminate()

    def execute():
        try:
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1280, 720)
            window.requestActivate()
            QTest.qWait(220)
            assert len(share.files) == 1 and not client.signedIn
            for flag in ("--desktop", "--bigscreen"):
                window.hide()
                forward(flag)
                wait(window.isVisible)
                assert client.bigscreen == tv and len(share.files) == 1
            print("PASS both layout switches restored the same window and preserved its pending share")
            for server, label in ((a, "Alpha"), (b, "Beta")):
                for uid in ("otto", "iris"):
                    server.overrides["GET", f"/users/{uid}/image"] = (404, {})
                server.overrides["POST", "/channels/members/me/view"] = (200, {})
                client.saveServer(label, server.url, "")
                client.login(server.url, "token", "", server.token, "")
                wait(lambda: client.site == server.url and client.online and client.posts)
                if server is a:
                    ready()
                    press(Qt.Key_Close if tv else Qt.Key_Escape)
                    assert not share.files and not a.uploaded
                    client.chooseServers()
            print("PASS share before sign-in, Cancel and Back without upload")
            forward("--share", str(doc))
            ready()
            assert not b.uploaded and len(share.files) == 1
            if tv:
                press(Qt.Key_Up, Qt.Key_Up, Qt.Key_Select)
            else:
                click("shareServer")
            assert item("shareChoices").property("currentIndex") == 1
            press(Qt.Key_Up, Qt.Key_Select)
            wait(lambda: client.site == a.url and client.online and client.channelId == "town")
            ready()
            if tv:
                press(Qt.Key_Up, Qt.Key_Select)
            else:
                click("shareRoom")
            assert item("shareChoices").property("currentIndex") == 0
            press(Qt.Key_Down, Qt.Key_Select)
            wait(lambda: client.channelId == "direct")
            ready()
            assert not a.uploaded and not b.uploaded
            client.draft("Unsent text")
            if tv:
                press(Qt.Key_Right, Qt.Key_Select)
            else:
                click("shareUploadButton")
            wait(lambda: client.attachments and client.attachments[0].get("id"))
            assert not share.files and not b.uploaded and b"test contents" in a.uploaded
            assert b'channel_id"\r\n\r\ndirect\r\n' in a.uploaded
            assert client.currentDraft() == "Unsent text"
            assert not any(method == "POST" and path == "/posts" for method, path, *_ in a.calls + b.calls)
            text = "<b>Meet at eight</b>\nhttps://example.invalid/watch?room=tv&start=0"
            forward("--share-text", text)
            ready()
            assert item("shareText").property("text") == text
            assert client.currentDraft() == "Unsent text"
            if tv:
                press(Qt.Key_Right, Qt.Key_Select)
            else:
                click("shareUploadButton")
            wait(lambda: not share.text)
            assert client.currentDraft() == "Unsent text\n" + text
            assert item("composer").property("text") == client.currentDraft()
            assert not any(method == "POST" and path == "/posts" for method, path, *_ in a.calls + b.calls)
            print("PASS reviewed plain text and URL appended to existing draft without sending")
            assert len(a.sockets) == len(b.sockets) == 1
            print(
                "PASS D-Bus handoff, server and channel selection, reviewed draft only",
                "TV" if tv else "desktop",
            )
        except Exception as exc:
            traceback.print_exc()
            errors.append(exc)
        finally:
            client.disconnectServer()
            a.close()
            b.close()
            QApplication.quit()

    QTimer.singleShot(240, execute)
    return original()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        for key in ("XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "HOME"):
            os.environ[key] = temp
        os.environ.pop("DISPLAY", None)
        os.environ.pop("WAYLAND_DISPLAY", None)
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={temp}/test-bus"
        doc = Path(temp, "Team plans.txt")
        doc.write_bytes(b"test contents")
        if not tv and "--desktop" not in sys.argv:
            sys.argv.append("--desktop")
        sys.argv.extend(("--share", str(doc)))
        Path(temp, "matty-plasma").mkdir()
        Path(temp, "matty-plasma/settings.json").write_text(
            json.dumps({"settings": {"remember": False, "autoConnect": False}})
        )
        # No service directories. The private test bus cannot start desktop services.
        config = Path(temp, "session.conf")
        config.write_text(
            "<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen>"
            '<policy context="default"><allow send_destination="*"/><allow receive_sender="*"/>'
            '<allow own="*"/></policy></busconfig>'
        )
        with subprocess.Popen(
            [
                "dbus-daemon",
                "--config-file=" + str(config),
                "--nofork",
                "--print-address",
                "--address=" + os.environ["DBUS_SESSION_BUS_ADDRESS"],
            ],
            stdout=subprocess.PIPE,
        ) as bus:
            try:
                assert bus.stdout.readline().startswith(b"unix:path=")
                qInstallMessageHandler(log)
                QApplication.exec = run
                result = main()
                sys.exit(result or int(bool(errors)))
            finally:
                bus.terminate()
