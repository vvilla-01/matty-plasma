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
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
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
        assert actual == name and item.isVisible() and item.isEnabled(), (
            f"Expected focus on visible, enabled {name!r}, got {item!r}"
        )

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

    def compact_player():
        QTest.keyClick(window, Qt.Key_J, Qt.ControlModifier)
        QTest.qWait(70)
        check("playbackResize")

    def twitch_card():
        plugin = QQmlEngine.contextForObject(window).contextProperty("plugin")
        original = plugin._snapshot
        streams = list(plugin.streams)
        streams[0] = dict(streams[0], source="twitch", twitchLogin="fixture")
        plugin._update(dict(original, twitchEmbed=False, streams=streams))
        QTest.qWait(100)
        press(Qt.Key_Down, "pluginCard0")
        tile = window.activeFocusItem()
        assert tile.property("watching")
        for item in tile.findChildren(QQuickItem):
            if item.isVisible():
                assert item.property("text") not in ("Open Twitch", "Open on Twitch", "Watch stream")
        press(Qt.Key_Up, "pluginTab0")
        plugin._update(original)
        QTest.qWait(100)

    def live_navigation():
        context = QQmlEngine.contextForObject(window)
        plugin = context.contextProperty("plugin")
        mumble = context.contextProperty("mumble")
        player = plugin.player
        # Use the normal player lifecycle without a WebRTC peer or a voice socket.
        player._open("Live", handle=plugin.streams[1]["handle"])
        QTest.qWait(100)
        check("playbackSurface")
        sink = player.sink
        # A streams refresh destroys the tile that held focus before full screen.
        plugin._update(dict(plugin._snapshot, streams=list(reversed(plugin.streams))))
        QTest.qWait(100)
        press(Qt.Key_Back, "pluginCard0")
        compact_player()
        plugin._update(dict(plugin._snapshot, streams=list(reversed(plugin.streams))))
        QTest.qWait(100)
        press(Qt.Key_Down, "pluginCard1")
        compact_player()
        press("OK", "playbackSurface")
        press(Qt.Key_Escape, "pluginCard1")
        compact_player()
        press(Qt.Key_Back, "pluginCard1")
        # Also enter with the remote alone, then descend through each bar.
        press(Qt.Key_Left, "pluginTab0")
        press(Qt.Key_Up, "pluginBack")
        press(Qt.Key_Up, "playbackResize")
        mumble._resuming = True
        mumble.changed.emit()
        press(Qt.Key_Up, "callChannels")
        press(Qt.Key_Down, "playbackResize")
        press(Qt.Key_Down, "pluginBack")
        press(Qt.Key_Down, "pluginTab0")
        press(Qt.Key_Down, "pluginCard1")
        compact_player()
        press(Qt.Key_Up, "callChannels")
        mumble.leave()
        QTest.qWait(70)
        check("pluginCard1")
        assert player.active and player.sink is sink
        compact_player()
        plugin._update(dict(plugin._snapshot, streams=[]))
        QTest.qWait(100)
        assert not player.active
        check("pluginTab0")
        print("PASS — live refresh, Back, full screen, mini-player, voice and stream ending")

    def up_next():
        times = QQmlEngine.contextForObject(window).contextProperty("plugin").freeTimes
        # A reader who is not counted is asked first. Then come the plans, and the calendar on its best day.
        press(Qt.Key_Down, "freeTimesHours")
        press(Qt.Key_Down, "planNew")
        press(Qt.Key_Down, "pluginCard0")
        press(Qt.Key_Down, "pluginCard1")
        press(Qt.Key_Select, "pluginCard1")
        press(Qt.Key_Down, f"freeDay{times.chosen}")
        while times.chosen > 7:
            press(Qt.Key_Left)
        while times.chosen < 7 or times.days[times.chosen]["state"] == "none":
            press(Qt.Key_Right)
        day = times.chosen
        press(Qt.Key_Down, "freeTimesPlan")
        press(Qt.Key_Up, f"freeDay{day}")
        press(Qt.Key_Select)
        QTest.qWait(300)
        check("planTitle")
        press(Qt.Key_Down, "planMovie")
        press(Qt.Key_Down, "planDay")
        press(Qt.Key_Right, "planTime")
        press(Qt.Key_Select, "timePickerGrid")
        press(Qt.Key_Back, "planTime")
        press(Qt.Key_Back)
        QTest.qWait(300)
        press(Qt.Key_Up, f"freeDay{day - 7}")
        press(Qt.Key_Up, "pluginCard1")
        press(Qt.Key_Up, "pluginCard0")
        press(Qt.Key_Up, "planNew")
        press(Qt.Key_Up, "freeTimesHours")
        press(Qt.Key_Select)
        QTest.qWait(300)
        # One evening of the week, and down to the button that saves it.
        check("week1part0")
        press(Qt.Key_Right, "week1part1")
        press(Qt.Key_Right, "week1part2")
        press(Qt.Key_Select, "week1part2")
        for day in (2, 3, 4, 5, 6, 0):
            press(Qt.Key_Down, f"week{day}part2")
        press(Qt.Key_Down, "pageSubmit")
        press(Qt.Key_Select)
        QTest.qWait(400)
        # The reader is counted now, and the calendar is where the way to their free times is.
        assert times.mine and times.thanks
        check(f"freeDay{times.chosen}")
        while times.chosen > 6:
            press(Qt.Key_Up)
        press(Qt.Key_Up, "freeTimesHours")
        press(Qt.Key_Up, "pluginCard1")
        press(Qt.Key_Up, "pluginCard0")
        press(Qt.Key_Up, "planNew")
        press(Qt.Key_Up, "pluginTab2")

    def test():
        try:
            window.requestActivate()
            QTest.qWait(250)
            QTest.keyClick(window, Qt.Key_L, Qt.ControlModifier)
            QTest.qWait(150)
            check("pluginTab0")
            twitch_card()
            press(Qt.Key_Down, "pluginCard0")
            press(Qt.Key_Down, "pluginCard1")
            press(Qt.Key_Right, "streamWatchers1")
            press(Qt.Key_Left, "pluginCard1")
            live_navigation()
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
            up_next()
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
            print("PASS — tabs, lists, clip order, voting, free times, plans, voice rooms and Back")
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
