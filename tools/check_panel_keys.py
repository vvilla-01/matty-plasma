#!/usr/bin/env python3
"""Exercise the actual Bigscreen window and remote filter in offline demo mode."""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import main

execute = QApplication.exec
failed = []


def run(*_):
    window = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))

    def check(name):
        item = window.activeFocusItem()
        actual = item.objectName() if item else None
        assert actual == name, f"Expected focus on {name!r}, got {item!r}"

    def press(key, name=None):
        if key == "OK":
            QCoreApplication.postEvent(
                window, QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0)
            )
        else:
            QTest.keyClick(window, key)
        QTest.qWait(220 if key in (Qt.Key_Back, Qt.Key_Select, "OK") else 70)
        if name:
            check(name)

    def test():
        try:
            window.requestActivate()
            QTest.qWait(250)
            QTest.keyClick(window, Qt.Key_L, Qt.ControlModifier)
            QTest.qWait(150)
            check("pluginTab0")
            press(Qt.Key_Down, "pluginCard0")
            press(Qt.Key_Down, "pluginCard1")
            press(Qt.Key_Right, "pluginCard1")
            press(Qt.Key_Left, "pluginTab0")
            press(Qt.Key_Right, "pluginTab1")
            press(Qt.Key_Down, "pluginOrder")
            press("OK", "pluginOrder")
            press(Qt.Key_Down, "pluginOrder")
            press(Qt.Key_Select, "pluginOrder")
            assert window.activeFocusItem().property("currentIndex") == 1
            press(Qt.Key_Down, "pluginCard0")
            press(Qt.Key_Down, "pluginCard1")
            press(Qt.Key_Right)
            assert window.activeFocusItem().property("text") == "7"
            press("OK", "pluginCard1")
            press(Qt.Key_Right)
            assert window.activeFocusItem().property("text") == "8"
            press(Qt.Key_Left, "pluginCard1")
            press(Qt.Key_Left, "pluginTab1")
            press(Qt.Key_Right, "pluginTab2")
            press(Qt.Key_Down, "pluginCard0")
            press(Qt.Key_Down, "pluginCard1")
            press(Qt.Key_Select, "pluginCard1")
            press(Qt.Key_Left, "pluginTab2")
            press(Qt.Key_Right, "pluginTab3")
            press(Qt.Key_Down, "voiceRoom0")
            press(Qt.Key_Down, "voiceRoom2")
            press(Qt.Key_Up, "voiceRoom0")
            press(Qt.Key_Up, "pluginTab3")
            press(Qt.Key_Right, "pluginTab4")
            press(Qt.Key_Down, "pluginOrder")
            press(Qt.Key_Select, "pluginOrder")
            press(Qt.Key_Back, "pluginOrder")
            press(Qt.Key_Up, "pluginTab4")
            press(Qt.Key_Back)
            assert not window.property("showingPlugin")
            print("PASS — tabs, lists, clip order, voting, plans, voice rooms and Back")
        except Exception as error:
            failed.append(error)
        finally:
            QApplication.quit()

    QTimer.singleShot(300, test)
    return execute()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as config, patch.dict(os.environ, XDG_CONFIG_HOME=config):
        sys.argv[1:] = ["--demo", "--bigscreen"]
        QApplication.exec = run
        status = main()
        if failed:
            raise failed[0]
        sys.exit(status)
