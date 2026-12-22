#!/usr/bin/env python3
"""Exercise the actual QML window with isolated settings, including the remote filter."""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QT_FORCE_STDERR_LOGGING="1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import main

real = QApplication.exec
errors = []
restore = "--restore" in sys.argv
if restore:
    sys.argv.remove("--restore")
panel = "--panel" in sys.argv
if panel:
    sys.argv.remove("--panel")


def run(*_):
    win = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))

    def qml(code):
        expr = QQmlExpression(QQmlEngine.contextForObject(win), win, code)
        value, undefined = expr.evaluate()
        if expr.hasError():
            raise AssertionError(expr.error().toString())
        return value

    def execute():
        try:
            win.requestActivate()
            QTest.qWait(250)
            if restore:
                c = QQmlEngine.contextForObject(win).contextProperty("client")
                site = c.saveServer("Example", "https://example.org", "")
                with patch("matty.client.Wallet") as wallet, patch.object(c.api, "request") as send:
                    wallet.return_value.get.return_value = {"token": "test"}
                    c.login(site, "wallet", "", "", "")
                    send.call_args.args[2](None, "Service unavailable", 503, {})
                    QTest.qWait(250)
                    assert qml("restore.visible && client.retrying")
                    QTest.keyClick(win, Qt.Key_Escape)
                    QTest.qWait(300)
                    assert not qml("restore.visible || client.retrying || client.busy")
                    assert not c.restoreTimer.isActive() and not c.api.token
                    assert send.call_count == 1
                print("PASS — cancel saved-session retries")
            elif panel:
                context = QQmlEngine.contextForObject(win).engine().rootContext()
                c = context.contextProperty("client")
                m = context.contextProperty("mumble")
                assert not c.signedIn and not c.template
                host = "voice.example.org:64738"
                site = c.saveServer("Example", "https://example.org", "", host, "")
                with (
                    patch.object(c.api, "request"),
                    patch.object(m, "join") as join,
                    patch.object(c.voice, "join") as bridge,
                ):
                    c.demo()
                    c.api.demo = c._demo = False
                    c.api.base = c._site = site
                    c.api.token = "test"
                    c._online = True
                    c.config.settings["allowWebRTC"] = False
                    c._preferences()
                    c.changed.emit()
                    c.userData.emit()
                    c.plugin._access["voice"] = {"talk": "on"}
                    c.plugin._roster()
                    win.setVisibility(QQuickWindow.Visibility.Windowed)
                    win.resize(1380, 870)
                    win.requestActivate()
                    QTest.qWait(250)
                    assert qml("routing.direct && routing.canJoin && !client.settings.allowWebRTC")
                    if "--bigscreen" in sys.argv:
                        qml("ui.openChannels()")
                        QTest.qWait(150)
                        qml(
                            "sidebar.moveFocus(sidebar.conversations.findIndex(c=>c.type==='V' && c.room.number===2))"
                        )
                        QTest.qWait(80)
                        QTest.keyClick(win, Qt.Key_Select)
                    else:
                        qml("ui.panelVoice(2)")
                    QTest.qWait(350)
                    assert win.activeFocusItem().objectName() == "voiceJoin2", win.activeFocusItem()

                    def navigate(key, target):
                        QTest.keyClick(win, key)
                        QTest.qWait(80)
                        item = win.activeFocusItem()
                        assert (
                            item and item.objectName() == target and item.isEnabled() and item.isVisible()
                        ), (target, item)

                    qml("pluginPanel.firstFocus()")
                    assert win.activeFocusItem().objectName() == "pluginTab3"
                    navigate(Qt.Key_Down, "voiceJoin0")
                    navigate(Qt.Key_Down, "voiceJoin2")
                    if c.bigscreen:
                        navigate(Qt.Key_Left, "panelVoiceSettings")
                        # A participant refresh rebuilds the delegates while
                        # the selector is in the left column.
                        c.voice._channels = [dict(row) for row in reversed(c.voice.channels)]
                        c.voice.rosterChanged.emit()
                        QTest.qWait(100)
                        navigate(Qt.Key_Right, "voiceJoin2")
                        navigate(Qt.Key_Up, "pluginTab3")
                        rooms = c.voice._channels
                        c.voice._channels = []
                        c.voice.rosterChanged.emit()
                        QTest.qWait(80)
                        navigate(Qt.Key_Down, "panelVoiceSettings")
                        navigate(Qt.Key_Up, "pluginTab3")
                        c.voice._channels = list(reversed(rooms))
                        c.voice.rosterChanged.emit()
                        QTest.qWait(80)
                        navigate(Qt.Key_Down, "voiceJoin0")
                        navigate(Qt.Key_Up, "pluginTab3")
                        navigate(Qt.Key_Down, "voiceJoin0")
                        navigate(Qt.Key_Down, "voiceJoin2")
                    join.assert_not_called()
                    bridge.assert_not_called()
                    print("PASS — Voice opens on Join and navigation does not start a call")
                    if "--bigscreen" in sys.argv:
                        QCoreApplication.postEvent(
                            win,
                            QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0),
                        )
                    else:
                        QTest.keyClick(win, Qt.Key_Return)
                    QTest.qWait(150)
                    room = {"number": 2, "name": "Game night", "parent": None}
                    join.assert_called_once_with(host, c.me["username"], "", "", room)
                    m.credentialsNeeded.emit(2, "Game night", c.me["username"])
                    QTest.qWait(350)
                    assert (
                        qml("voiceLogin.visible") and win.activeFocusItem().objectName() == "voicePassword"
                    ), win.activeFocusItem()
                    win.activeFocusItem().setProperty("text", "separate")
                    QTest.keyClick(win, Qt.Key_Return)
                    QTest.qWait(300)
                    join.assert_called_with(host, c.me["username"], "separate", "", room)
                    bridge.assert_not_called()
                    assert not qml("voiceLogin.visible")
                    if c.bigscreen:
                        # Simulate the wait between attempts without a socket or microphone.
                        m.destination = room
                        m._resuming = True
                        m.changed.emit()
                        qml("directPane.open()")
                        QTest.qWait(350)
                        assert win.activeFocusItem().objectName() == "directVoiceLeaveButton"
                        QTest.keyClick(win, Qt.Key_Up)
                        QTest.qWait(100)
                        assert win.activeFocusItem().objectName() == "voiceCloseButton"
                        QTest.keyClick(win, Qt.Key_Down)
                        QTest.qWait(100)
                        QTest.keyClick(win, Qt.Key_Select)
                        QTest.qWait(250)
                        assert not m.active
                        qml("directPane.close()")
                        print("PASS — remote focus and cancel during muted reconnect")
                    c.disconnectServer()
                    QTest.qWait(150)
                print("PASS — panel direct Mumble, remote join and separate credentials", sys.argv[1:])
            elif "--template" in sys.argv:

                def field(name):
                    return win.findChild(QObject, name)

                qml('setup.stage="edit"')
                field("address").setProperty("text", "https://example.org")
                field("serverName").setProperty("text", "Example")
                field("useDirectVoice").setProperty("checked", True)
                field("voiceAddress").setProperty("text", "voice.example.org:64738")
                field("voicePin").setProperty("text", "aa" * 32)
                qml("setup.submit(false)")
                assert qml("client.servers[0].sha256") == "aa" * 32
                assert qml("client.servers[0].mumble") == "voice.example.org:64738"
                assert not qml("client.signedIn")
                qml("ui.settings()")
                QTest.qWait(300)
                assert qml("preferences.visible")
                QTest.keyClick(win, Qt.Key_Escape)
                QTest.qWait(350)
                assert not qml("preferences.visible")
                print("PASS — offline template editor")
            elif "--demo" in sys.argv:
                win.setVisibility(QQuickWindow.Visibility.Windowed)
                win.resize(1380, 840)
                QTest.qWait(350)
                assert qml("client.posts.length") > 3
                if "--bigscreen" in sys.argv:
                    assert qml("home.visible")
                    QTest.keyClick(win, Qt.Key_Select)
                    QTest.qWait(150)
                    QTest.keyClick(win, Qt.Key_Left)
                    QTest.qWait(150)
                    QTest.keyClick(win, Qt.Key_Down)
                    QTest.keyClick(win, Qt.Key_Return)
                    QTest.qWait(200)
                    assert qml("client.channelId") == "announcements", qml("client.channelId")
                    qml('client.selectChannel("lounge")')
                    QTest.qWait(80)
                qml('chat.enter();chat.append("Local :rocket: `:wave:`")')
                QTest.qWait(100)
                expected = "Local :rocket: `:wave:`"
                assert qml("emojiEditor.message()") == expected
                assert qml("client.currentDraft()") == expected
                assert (
                    QQmlEngine.contextForObject(win).contextProperty("emojiEditor").doc.toPlainText()
                    == "Local \ufffc `:wave:`"
                )
                qml("chat.submit()")
                QTest.qWait(200)
                assert qml("client.posts[client.posts.length-1].message") == expected
                qml('client.thread("lounge2")')
                QTest.qWait(120)
                assert qml("client.posts.length") == 3
                qml("ui.back(); ui.showPlugin()")
                QTest.qWait(120)
                for tab in range(6):
                    qml(f"plugin.selectSection({tab})")
                    QTest.qWait(80)
                qml("ui.back(); ui.directVoice()")
                QTest.qWait(350)
                assert qml("directPane.visible") and not qml("mumble.active")
                qml("directPane.close();ui.profile(client.members[0])")
                QTest.qWait(450)
                qml("client.disconnectServer()")
                QTest.qWait(300)
                assert not qml("client.signedIn")
                print("PASS — chat, threads, panel, voice, profile and disconnect", sys.argv[1:])
            else:
                qml('setup.login(client.saveServer("Home","chat.example.org",""))')
                QTest.qWait(300)
                assert qml("setup.auth")
                qml("setup.back()")
                assert qml("setup.list")
                print("PASS — local save and sign-in form")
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
        os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = temp
        QApplication.exec = run
        result = main()
        sys.exit(result or int(bool(errors)))
