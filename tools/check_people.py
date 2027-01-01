#!/usr/bin/env python3
"""Exercise the actual Bigscreen channel roster, profiles and status picker offline."""

import os
import sys
import tempfile
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QT_FORCE_STDERR_LOGGING="1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer, qInstallMessageHandler
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import main

original = QApplication.exec
errors = []


def log(kind, context, message):
    if ".qml:" in message or "polish()" in message:
        print(message, file=sys.stderr)
        errors.append(message)


def run(*_):
    win = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))
    context = QQmlEngine.contextForObject(win)
    client = context.contextProperty("client")

    def qml(code):
        e = QQmlExpression(context, win, code)
        v, _ = e.evaluate()
        if e.hasError():
            raise AssertionError(e.error().toString())
        return v

    def key(k):
        if k == "ok":
            QCoreApplication.postEvent(
                win, QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0)
            )
        else:
            QTest.keyClick(win, k)
        QTest.qWait(130)

    def obj(name):
        item = win.findChild(QObject, name)
        assert item is not None, name
        return item

    def popup(name, opened=True):
        item = obj(name)
        for _ in range(120):
            if item.property("opened" if opened else "visible") == opened:
                QTest.qWait(45)
                return item
            QTest.qWait(25)
        raise AssertionError(f"{name} did not finish its transition")

    def focus():
        return win.activeFocusItem().objectName() if win.activeFocusItem() else "(none)"

    def execute():
        try:
            win.requestActivate()
            win.setVisibility(QQuickWindow.Windowed)
            win.resize(1280, 720)
            client.users["mara"]["timezone"] = {"manualTimezone": "Asia/Kathmandu"}
            client.users["mara"]["props"] = {"customStatus": '{"emoji":"coffee","text":"Private break"}'}
            client.users["noah"]["delete_at"] = 1
            client.plugin._snapshot["people"]["mara"].update(badge="live", voice="muted")
            client.plugin._deafened["mara"] = True
            client._people()
            client.plugin._notify()
            QTest.qWait(430)
            if qml("home.visible"):
                key("ok")
            for edge in (QEvent.KeyPress, QEvent.KeyRelease):
                QCoreApplication.sendEvent(
                    win, QKeyEvent(edge, Qt.Key_unknown, Qt.NoModifier, 397, 0x10081185, 0)
                )
            QTest.qWait(120)
            assert focus() == "chat-pins", focus()
            for step in ("chat-find", "chat-members", "chat-details"):
                key(Qt.Key_Right)
                assert focus() == step and obj(step).property("labelled"), focus()
            key(Qt.Key_Left)
            assert focus() == "chat-members"
            key("ok")
            popup("memberPane")
            assert focus().startswith("memberEntry-"), focus()
            assert obj("channelRoster").property("count") == 5
            assert not qml("finder.visible")
            key(Qt.Key_Down)
            key(Qt.Key_Down)
            assert qml("ui.activeFocusItem.modelData.id") == "mara"
            client.receive("status_change", {"user_id": "finn", "status": "away"})
            QTest.qWait(240)
            assert focus() == "memberEntry-mara", focus()
            client.receive("status_change", {"user_id": "finn", "status": "online"})
            QTest.qWait(240)
            assert focus() == "memberEntry-mara", focus()
            assert qml("ui.activeFocusItem.summary") == "Streaming Hades II"
            key(Qt.Key_Select)
            popup("profileSheet")
            assert "Kathmandu" in obj("profileClock").property("text")
            assert obj("profileLiveLine").property("text") == "Streaming Hades II · 7 watching"
            assert obj("profileVoice").property("title") == "In voice, deafened"
            key(Qt.Key_Close)
            popup("profileSheet", False)
            assert focus().startswith("memberEntry-"), focus()
            key(Qt.Key_Down)
            assert "Coffee break" in qml("ui.activeFocusItem.summary")
            assert qml("ui.activeFocusItem.inGame")
            key(Qt.Key_Right)
            assert focus() == "memberSearch", focus()
            key("ok")
            popup("memberPane", False)
            assert qml("finder.visible")
            key(Qt.Key_Back)
            QTest.qWait(260)
            qml("ui.profile(client.me)")
            popup("profileSheet")
            qml("extraUI.editStatus()")
            sheet = popup("statusSheet")
            obj("chooseStatusEmoji").forceActiveFocus()
            key("ok")
            picker = popup("statusEmojiPicker")
            assert picker.property("z") > sheet.property("z")
            assert not picker.property("allowGifs")
            assert picker.findChild(QObject, "expressionGrid").hasActiveFocus()
            key(Qt.Key_Up)
            assert focus() == "expressionQuery", focus()
            # The number keys write here, and the keyboard only comes when asked for.
            assert not obj("tvKeyboard").property("visible")
            key(Qt.Key_Menu)
            keyboard = popup("tvKeyboard")
            assert keyboard.property("z") > picker.property("z")
            key(Qt.Key_Back)
            popup("tvKeyboard", False)
            for letter in "ROCKET":
                QTest.keyClick(win, getattr(Qt, "Key_" + letter))
            QTest.qWait(140)
            key(Qt.Key_Down)
            key(Qt.Key_Select)
            popup("statusEmojiPicker", False)
            assert obj("statusEmojiName").property("text") == "rocket"
            key(Qt.Key_Back)
            popup("statusSheet", False)
            key(Qt.Key_Back)
            popup("profileSheet", False)
            assert not errors, "QML diagnostics"
            print(
                "PASS — channel roster, live activity, profile clock, search and status emoji with remote keys"
            )
        except Exception as exc:
            import traceback

            traceback.print_exc()
            errors.append(exc)
        finally:
            QApplication.quit()

    QTimer.singleShot(300, execute)
    return original()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = temp
        qInstallMessageHandler(log)
        QApplication.exec = run
        sys.argv[1:] = ["--demo", "--bigscreen"]
        sys.exit(main() or int(bool(errors)))
