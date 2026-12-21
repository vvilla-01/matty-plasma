#!/usr/bin/env python3
"""Exercise message deletion in the local demo. Never connect to a server."""

import os
import sys
import tempfile
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import main

original = QApplication.exec
errors = []
tv = "--desktop" not in sys.argv


def run(*_):
    window = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))
    client = QQmlEngine.contextForObject(window).contextProperty("client")
    timeline = window.findChild(QObject, "timeline")

    def qml(code):
        expr = QQmlExpression(QQmlEngine.contextForObject(timeline), timeline, code)
        value, _ = expr.evaluate()
        if expr.hasError():
            raise AssertionError(expr.error().toString())
        return value

    def focus():
        return window.activeFocusItem().objectName()

    def press(key, delay=125):
        QTest.keyClick(window, key)
        QTest.qWait(delay)

    def wait_closed():
        # Let any deferred timeline rebuild finish before opening a new menu.
        QTest.qWait(270)
        # A desktop control can remain visible during its theme's exit animation.
        for _ in range(60):
            if not qml("remove.visible"):
                break
            QTest.qWait(25)
        assert not qml("remove.visible") and qml("remove.pending===null")

    def hp_ok(repeat):
        QApplication.sendEvent(
            window,
            QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0, "", repeat),
        )
        QTest.qWait(250)

    def ask():
        if tv:
            qml("chat.focusMessages()")
            press(Qt.Key_Select, 250)
            for _ in range(18):
                if focus() == "deleteMessageAction":
                    break
                press(Qt.Key_Down, 25)
            assert focus() == "deleteMessageAction", focus()
            press(Qt.Key_Select, 250)
            assert qml("remove.visible") and focus() == "tvCancelDelete", (qml("remove.visible"), focus())
        else:
            qml("remove.ask(client.posts[client.posts.length-1])")
            QTest.qWait(240)
            assert window.findChild(QObject, "desktopDelete").property("visible")
            assert not window.findChild(QObject, "tvDelete").property("visible")

    def execute():
        try:
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1280, 720)
            window.requestActivate()
            QTest.qWait(370)
            if tv:
                press(Qt.Key_Select, 340)
            assert client.isDemo and qml("chat.visible")
            post = dict(
                id="my-message",
                channel_id=client.channelId,
                user_id=client.myId,
                create_at=client.posts[-1]["create_at"] + 60000,
                message="Pizza at seven?",
            )
            client.updatePost(post)
            QTest.qWait(330)
            ask()
            if tv:
                press(Qt.Key_Right)
                assert focus() == "tvConfirmDelete", focus()
                for key in (Qt.Key_Select, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
                    for kind in (QEvent.KeyPress, QEvent.KeyRelease):
                        QApplication.sendEvent(window, QKeyEvent(kind, key, Qt.NoModifier, "", True))
                    QTest.qWait(75)
                    assert focus() == "tvConfirmDelete" and post["id"] in client.raw, focus()
                press(Qt.Key_Back, 250)
                assert not qml("remove.visible") and qml("chat.onTimeline"), (
                    focus(),
                    qml("chat.activeFocus"),
                    qml("ui.popupFocused"),
                    qml("remove.visible"),
                )
                ask()
                press(Qt.Key_Return, 220)
                assert post["id"] in client.raw and not qml("remove.visible") and qml("chat.onTimeline"), (
                    focus()
                )
                print("PASS — Cancel by default, Back, repeat protection and timeline focus")
            else:
                window.findChild(QObject, "desktopDelete").reject()
                wait_closed()
                assert post["id"] in client.raw and not qml("remove.visible")

            # A server edit or a move to another channel invalidates the prompt.
            ask()
            client.updatePost(dict(post, message="Eight instead?", edit_at=post["create_at"] + 60000))
            wait_closed()
            ask()
            client.selectChannel("gaming")
            wait_closed()
            client.selectChannel(post["channel_id"])
            QTest.qWait(300)
            qml("remove.confirm()")
            assert post["id"] in client.raw
            print("PASS — dismissed stale prompts after edits and channel changes")

            ask()
            # An unrelated arrival or a replaced menu target must never redirect Delete.
            other = dict(post, id="other-message", create_at=post["create_at"] + 120000)
            client.updatePost(other)
            QTest.qWait(230)
            qml("chat.target=client.posts[client.posts.length-1]")
            assert qml("remove.visible")
            if tv:
                press(Qt.Key_Down)
                press(Qt.Key_Up)
                assert focus() == "tvCancelDelete"
                press(Qt.Key_Down)
                assert focus() == "tvConfirmDelete"
                hp_ok(True)
                assert focus() == "tvConfirmDelete" and post["id"] in client.raw
                hp_ok(False)
                assert qml("chat.onTimeline"), focus()
            else:
                window.findChild(QObject, "desktopDelete").accept()
                wait_closed()
            assert post["id"] not in client.raw and other["id"] in client.raw
            print("PASS — confirmed deletion of one demo message")
            ask()
            client.disconnectServer()
            wait_closed()
            print("PASS — session teardown clears pending deletion")
        except Exception as exc:
            import traceback

            traceback.print_exc()
            errors.append(exc)
        finally:
            if client.signedIn:
                client.disconnectServer()
                QTest.qWait(260)
            QApplication.quit()

    QTimer.singleShot(280, execute)
    return original()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ["XDG_CACHE_HOME"] = os.environ["XDG_CONFIG_HOME"] = temp
        QApplication.exec = run
        sys.argv[1:] = ["--demo", "--bigscreen" if tv else "--desktop"]
        sys.exit(main() or int(bool(errors)))
