#!/usr/bin/env python3
"""Exercise automatic Plasma platform selection and remote-only typing without signing in."""

import os
import sys
import tempfile
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QT_FORCE_STDERR_LOGGING="1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import main
from matty.desktop import APP_ID

real = QApplication.exec
errors = []


def run(*_):
    win = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))

    def qml(code):
        e = QQmlExpression(QQmlEngine.contextForObject(win), win, code)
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
        QTest.qWait(110)

    def focus():
        return win.activeFocusItem().objectName() if win.activeFocusItem() else "(none)"

    def execute():
        try:
            win.requestActivate()
            QTest.qWait(200)
            assert QApplication.desktopFileName() == APP_ID
            assert not win.icon().pixmap(32).isNull()
            if "--desktop" in sys.argv:
                assert not qml("client.bigscreen") and win.visibility() != QQuickWindow.FullScreen
                print("PASS — desktop override in Bigscreen session")
                return
            assert qml("client.bigscreen") and win.visibility() == QQuickWindow.FullScreen
            win.setVisibility(QQuickWindow.Windowed)
            win.resize(1920, 1080)
            QTest.qWait(220)
            assert qml("setup.welcome"), focus()
            key(Qt.Key_Back)
            QTest.qWait(240)
            assert qml("quitTv.visible") and focus() == "tvStayButton", focus()
            key(Qt.Key_Right)
            assert focus() == "tvLeaveButton", focus()
            key(Qt.Key_Back)
            QTest.qWait(260)
            assert not qml("quitTv.visible") and focus() == "mainActionButton", focus()
            key("ok")
            QTest.qWait(160)
            assert focus() == "address", focus()
            # The number keys write, so no keyboard comes up. It is one press past the text.
            assert not qml("keyboard.visible")
            key(Qt.Key_Right)
            assert focus() == "entryKeyboard", focus()
            key("ok")
            QTest.qWait(150)
            assert qml("keyboard.visible") and focus() == "tvKeyboardKeys", focus()
            key(Qt.Key_Select)
            key(Qt.Key_Right)
            key("ok")
            assert qml("keyboard.field.text") == "qw", qml("keyboard.field.text")
            key(Qt.Key_Close)
            QTest.qWait(250)
            assert not qml("keyboard.visible") and focus() == "address", focus()
            qml('setup.login(client.saveServer("Home","chat.example.org",""))')
            QTest.qWait(150)
            pw = win.findChild(QObject, "loginSecret")
            pw.forceActiveFocus()
            key(Qt.Key_Right)
            key(Qt.Key_Select)
            key(Qt.Key_Select)
            assert pw.property("text") == "q", focus()
            assert win.findChild(QObject, "keyboardPreview").property("text") == "•"
            key(Qt.Key_Back)
            QTest.qWait(200)
            assert focus() == "loginSecret", focus()
            qml("setup.back();client.demo()")
            QTest.qWait(450)
            assert focus() == "homeResume", focus()
            key(Qt.Key_Back)
            QTest.qWait(240)
            assert focus() == "tvStayButton", focus()
            key(Qt.Key_Right)
            key(Qt.Key_Left)
            key("ok")
            QTest.qWait(260)
            assert not qml("quitTv.visible") and focus() == "homeResume", focus()
            qml("ui.openChannels()")
            QTest.qWait(260)
            assert focus() == "channel-lounge", focus()
            qml("ui.activeFocusItem.parent.forceActiveFocus()")
            QTest.qWait(120)
            assert focus() == "channel-lounge", focus()
            qml("sidebar.switchServer()")
            QTest.qWait(240)
            for _ in range(12):
                if qml("ui.activeFocusItem.text === 'Quit Matty'"):
                    break
                key(Qt.Key_Down)
            key("ok")
            QTest.qWait(240)
            assert focus() == "tvStayButton", focus()
            key(Qt.Key_Close)
            QTest.qWait(240)
            assert not qml("quitTv.visible") and focus() == "channel-lounge", focus()
            qml("ui.openHome()")
            QTest.qWait(220)
            key("ok")
            field = win.findChild(QObject, "composer")
            field.forceActiveFocus()
            key("ok")
            assert not qml("keyboard.visible") and focus() == "composer", focus()
            key(Qt.Key_Right)
            assert focus() == "chat-keyboard", focus()
            key("ok")
            assert qml("keyboard.visible") and focus() == "tvKeyboardKeys", focus()
            key(Qt.Key_Select)
            key(Qt.Key_Close)
            QTest.qWait(200)
            assert qml("client.currentDraft()") == "q", qml("client.currentDraft()")
            assert focus() == "composer", focus()
            qml('ui.search("people")')
            QTest.qWait(250)
            assert focus() == "finderQuery", focus()
            key(Qt.Key_Down)
            key(Qt.Key_Down)
            key(Qt.Key_Down)
            assert focus() == "finderResult-mara", focus()
            key(Qt.Key_Back)
            QTest.qWait(240)
            assert not qml("finder.visible")
            # Closing the window can hide it. Confirmed Quit must still exit.
            win.setProperty("canHide", True)
            qml("ui.openHome()")
            QTest.qWait(210)
            key(Qt.Key_Back)
            key(Qt.Key_Right)
            assert focus() == "tvLeaveButton", focus()
            key("ok")
            assert win.property("quitting"), "confirmed Quit was treated as a tray close"
            print(
                "PASS — Fedora TV auto mode, application icon, remote typing, masked credentials and chat draft"
            )
        except Exception as exc:
            import traceback

            traceback.print_exc()
            errors.append(exc)
        finally:
            QApplication.quit()

    QTimer.singleShot(300, execute)
    return real()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ.update(
            XDG_CONFIG_HOME=temp,
            XDG_CACHE_HOME=temp,
            PLASMA_PLATFORM="mediacenter",
            PLASMA_DEFAULT_SHELL="org.kde.plasma.bigscreen",
            QT_FILE_SELECTORS="mediacenter",
        )
        QApplication.exec = run
        result = main()
        sys.exit(result or int(bool(errors)))
