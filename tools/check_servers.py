#!/usr/bin/env python3
"""Exercise server switching on desktop and TV against two isolated Mattermost fixtures."""

import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

os.environ.update(
    QT_QPA_PLATFORM="offscreen",
    QT_QUICK_BACKEND="software",
    QT_FORCE_STDERR_LOGGING="1",
    DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent",
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer, qInstallMessageHandler
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_session import HELLO, Mattermost

from matty.__main__ import main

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
    a, b = Mattermost(), Mattermost()
    b.token = "second-session"

    def qml(code):
        expression = QQmlExpression(context, window, code)
        value, _ = expression.evaluate()
        assert not expression.hasError(), expression.error().toString()
        return value

    def item(name):
        obj = window.findChild(QObject, name)
        assert obj is not None, name
        return obj

    def wait(check):
        for _ in range(150):
            if check():
                return
            QTest.qWait(25)
        raise AssertionError((client.error, client.site, window.activeFocusItem(), a.errors, b.errors))

    def ready(server):
        wait(
            lambda: client.site == server.url and client.online and client.posts and not client.api.replies
        )
        QTest.qWait(220)
        assert server.messages["hello"]["message"] == client.posts[0]["message"]
        assert server.messages["hello"]["message"] in window.title()

    def keys(*values):
        for key in values:
            if key == "OK":
                for edge in (QEvent.KeyPress, QEvent.KeyRelease):
                    QCoreApplication.postEvent(
                        window, QKeyEvent(edge, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0)
                    )
            else:
                QTest.keyClick(window, key)
            QTest.qWait(300 if key in ("OK", Qt.Key_Close, Qt.Key_Select) else 70)

    def switcher():
        if tv:
            keys(Qt.Key_Left, Qt.Key_Left, Qt.Key_Left, Qt.Key_Up, Qt.Key_Up, "OK")
        else:
            QTest.keyClick(window, Qt.Key_S, Qt.ControlModifier | Qt.ShiftModifier)
        wait(lambda: item("serverSwitcher").property("opened"))

    def execute():
        try:
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1280, 720)
            window.requestActivate()
            QTest.qWait(220)
            # The isolated settings never touch a real wallet, including when a system default is configured.
            for server, label in ((a, "Alpha"), (b, "Beta")):
                server.messages["hello"] = dict(HELLO, message=label)
                for uid in ("otto", "iris"):
                    server.overrides["GET", f"/users/{uid}/image"] = (404, {})
                server.overrides["POST", "/channels/members/me/view"] = (200, {})
                client.saveServer(label, server.url, "")
                client.login(server.url, "token", "", server.token, "")
                ready(server)
                if tv and server is a:
                    assert qml("home.visible && !chat.visible") and not client.visibleChat
                    assert not any(path == "/channels/members/me/view" for _, path, *_ in a.calls)
                    keys("OK")
                    wait(lambda: client.visibleChat)
                qml("chat.append('" + label + " draft')")
                assert client.currentDraft() == label + " draft"
                if server is a:
                    client.chooseServers()
                    assert not client.signedIn and client.accounts[0]["online"]
            if tv:
                keys(Qt.Key_Close)
            switcher()
            assert item("connectedServers").property("currentIndex") == 1
            keys(Qt.Key_Up)
            a.broadcast(
                "posted", post=json.dumps(dict(HELLO, id="other", create_at=2000000)), mentions='["iris"]'
            )
            wait(lambda: client.alertCount == 1)
            assert item("serverAlerts").property("count") == 1
            assert item("connectedServers").property("currentIndex") == 0
            keys("OK" if tv else Qt.Key_Return)
            ready(a)
            assert client.currentDraft() == "Alpha draft"
            assert item("composer").property("text") == "Alpha draft"
            switcher()
            keys(Qt.Key_Down, Qt.Key_Down, "OK" if tv else Qt.Key_Space)
            wait(lambda: not client.signedIn)
            assert len(client.accounts) == 2
            if tv:
                keys(Qt.Key_Right, "OK")
                wait(lambda: item("confirmServerSignOut").property("opened"))
                keys(Qt.Key_Close, Qt.Key_Close)
            else:
                keys(Qt.Key_Escape)
            ready(a)
            assert all(len(s.sockets) == 1 and s.sockets[0].isValid() and not s.errors for s in (a, b))
            # Interrupt one local delivery. Retry via the real message actions
            # and check that composing another draft does not lose either.
            request = client._active.request
            sent = []

            def interrupted(method, path, callback, body=None):
                if method == "POST" and path == "/posts":
                    sent.append(body)
                    if len(sent) == 1:
                        QTimer.singleShot(60, lambda: callback(None, "Server unavailable", 503, {}))
                        return
                return request(method, path, callback, body)

            client._active.request = interrupted
            qml("chat.submit()")
            wait(lambda: client.posts[-1].get("sendError"))
            assert not item("composer").property("text")
            qml("chat.append('New draft')")
            qml("chat.focusMessages()")
            QTest.qWait(240)
            keys("OK" if tv else Qt.Key_Return)
            wait(lambda: item("failedDelivery").property("opened"))
            assert window.activeFocusItem().objectName() == "retryPostButton"
            keys("OK" if tv else Qt.Key_Space)
            wait(lambda: not client.sending and len(sent) == 2)
            assert sent[0] == sent[1] and sent[0]["message"] == "Alpha draft"
            assert client.posts[-1]["id"] == "mine"
            assert client.currentDraft() == item("composer").property("text") == "New draft"
            print("PASS retry from timeline, same pending ID, newer draft preserved")
            print(
                "PASS",
                "Bigscreen" if tv else "Desktop",
                "two live servers, alert focus, drafts, settings and Back",
            )
        except Exception as exc:
            traceback.print_exc()
            errors.append(exc)
        finally:
            client.disconnectServer()
            a.close()
            b.close()
            QApplication.quit()

    QTimer.singleShot(400, execute)
    return original()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = temp
        Path(temp, "matty-plasma").mkdir()
        Path(temp, "matty-plasma/settings.json").write_text(
            json.dumps({"settings": {"remember": False, "autoConnect": False}})
        )
        qInstallMessageHandler(log)
        QApplication.exec = run
        result = main()
        sys.exit(result or int(bool(errors)))
