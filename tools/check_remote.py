#!/usr/bin/env python3
"""Navigate the real Bigscreen demo with only a D-pad, OK and Back."""

import os
import sys
import tempfile
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QObject, QPoint, Qt, QTimer
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import main

original = QApplication.exec
errors = []


def run(*_):
    window = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))

    def check(expression):
        test = QQmlExpression(QQmlEngine.contextForObject(window), window, expression)
        value, undefined = test.evaluate()
        if test.hasError():
            raise AssertionError(test.error().toString())
        assert not undefined and value, (expression, window.activeFocusItem())

    def press(*keys):
        for key in keys:
            post = key == ok and window.findChild(QObject, "timeline").hasActiveFocus()
            QTest.keyClick(window, key)
            QTest.qWait(550 if post else 310 if key in (ok, back) else 60)

    left, right, up, down, ok, back = (
        Qt.Key_Left,
        Qt.Key_Right,
        Qt.Key_Up,
        Qt.Key_Down,
        Qt.Key_Select,
        Qt.Key_Back,
    )

    def execute():
        try:
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1280, 720)
            window.requestActivate()
            QTest.qWait(300)
            check("client.isDemo && client.bigscreen && home.visible && !chat.visible")
            check("ui.activeFocusItem.objectName==='homeResume'")
            press(up, right, right)
            check("ui.activeFocusItem.objectName==='homeSettings'")
            press(down, down, right, right, ok)
            check("ui.showingPlugin && plugin.section===0")
            press(back)
            check("home.visible && ui.activeFocusItem.objectName==='homeLive'")
            press(right, ok)
            check("ui.showingPlugin && plugin.section===1")
            press(back, right, ok)
            check("ui.showingPlugin && plugin.section===3")
            press(back, up, down, ok)
            check("sidebar.visible && ui.activeFocusItem.objectName==='channel-lounge'")
            press(back)
            check("home.visible && ui.activeFocusItem.objectName==='homeChannels'")
            press(down)
            check("ui.activeFocusItem.objectName==='homeRoom0'")
            press(up, up, ok)
            check("chat.activeFocus && chat.visible")
            press(back)
            check("home.visible")
            press(ok)
            check("chat.activeFocus")
            print("PASS — TV home, shortcuts, unread rail, restored focus and Back")
            press(ok)
            check("chat.menuOpen")
            first_action = window.activeFocusItem()
            QTest.mouseMove(window, QPoint(window.width() // 2, window.height() // 2))
            QTest.qWait(120)
            assert window.activeFocusItem() == first_action
            press(down)
            press(ok)
            check("ui.activeFocusItem.objectName==='quickReaction0'")
            press(down)
            check(
                "ui.activeFocusItem.objectName==='reactionUser' && ui.activeFocusItem.modelData.group.ids.length===2"
            )
            press(up, right, ok)
            check("!chat.menuOpen && chat.activeFocus")
            check("client.posts[client.posts.length-1].reacts.some(r=>r.ids.includes(client.myId))")
            print("PASS — remote quick reactions, who reacted and return to timeline")
            press(ok)
            press(back)
            check("!chat.menuOpen && chat.activeFocus")
            press(left, left)
            check("ui.activeFocusItem.objectName==='sidebarSearch'")
            press(left)
            check("ui.activeFocusItem.objectName==='team-north'")
            press(down, down, down)
            check("ui.activeFocusItem.objectName==='workspaceSettings'")
            press(ok)
            check("preferences.visible")
            press(back, right)
            check("ui.activeFocusItem.objectName==='sidebarSearch' && !finder.visible")
            press(right)
            check("ui.activeFocusItem.objectName==='channel-lounge'")
            press(up)
            check("ui.activeFocusItem.objectName==='channel-lounge'")
            press(left, down, down, down, down, ok)
            check("ui.showingPlugin")
            press(back)
            check("!ui.showingPlugin && ui.activeFocusItem.objectName==='channel-lounge'")
            press(left)
            check("ui.activeFocusItem.objectName==='sidebarSearch'")
            press(ok)
            check("finder.visible")
            press(back, up, ok)
            check("sidebar.menuOpen")
            press(back, back)
            check("!sidebar.menuOpen && ui.activeFocusItem.objectName==='channel-lounge'")
            press(back, right)
            check("ui.activeFocusItem.objectName==='composer'")
            press(back, left, down, ok)
            check("client.channelId==='announcements' && chat.activeFocus")
            press(left, left, left, down, ok)
            check("client.teamId==='lab'")
            press(left, up)
            check("ui.activeFocusItem.objectName==='category-general'")
            press(ok)
            check("client.sidebarRows[0].folded && !client.sidebarRows.some(c=>c.id==='design')")
            press(ok, down, ok, Qt.Key_Menu, right, right, right, ok)
            check("ui.activeFocusItem.objectName==='channelMute'")
            press(ok)
            check("client.channel.muted")
            press(back, back, left, left, left, up, up, ok)
            check("finder.visible && finder.mode==='direct' && client.results.length===3")
            print(
                "PASS — Bigscreen message actions, settings, Matty, search, workspace, composer and teams"
            )
        except Exception as exc:
            import traceback

            traceback.print_exc()
            errors.append(exc)
        finally:
            QApplication.quit()

    QTimer.singleShot(350, execute)
    return original()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = temp
        QApplication.exec = run
        sys.argv[1:] = ["--demo", "--bigscreen"]
        sys.exit(main() or int(bool(errors)))
