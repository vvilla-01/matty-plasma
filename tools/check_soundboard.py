#!/usr/bin/env python3
"""Exercise the soundboard, the keys of its sounds and the stream form in the real window, offline.

Give a folder to also keep pictures of each step there. --bigscreen checks the remote.
"""

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QTimer
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import main

execute = QApplication.exec
failed = []
NAMES = (
    ("Airhorn", "loudspeaker", 1400, "Mara"),
    ("Sad trombone", "trumpet", 3100, "Finn"),
    ("Rimshot", "drum_with_drumsticks", 900, "Iris"),
    ("Doorbell", "bell", 260, "Mara"),
    ("Crickets", "cricket", 4200, "Sofia"),
    ("Applause", "clap", 5200, "Sofia"),
    ("Level up", "arrow_up", 1100, "Zara"),
    ("Quack", "duck", 400, "Finn"),
    ("Dramatic reveal", "scream", 2600, "Mara"),
    ("Wrong answer", "x", 800, "Zara"),
    ("Cash register", "moneybag", 1300, "Iris"),
)


class Server:
    """Answers at once, as the plugin would."""

    def __init__(self):
        self.calls = []
        self.waiting = 0
        self.names = [(f"s{i}", *row) for i, row in enumerate(NAMES)]
        self.on = {"category": "game", "title": "Hades II", "media": {"ref": "igdb:113112"}}

    def request(self, method, path, callback, body=None, **options):
        route = path.partition("?")[0]
        self.calls.append((method, path, body))
        now = time.time() * 1000
        if path == "/sounds":
            doc = {
                "voice": {"in": True, "channel": "Game night", "can": True, "why": ""},
                "bot": {"ok": True},
                "cooldownUntil": self.waiting,
                "busyUntil": 0,
                "now": now,
                "v": "1",
                "sounds": [
                    dict(id=ident, name=name, emoji=dict(kind="system", name=emoji), ms=ms, owner=owner)
                    for ident, name, emoji, ms, owner in self.names
                ],
                "limits": {"left": 5, "cooldownMs": 10000},
            }
        elif route == "/sounds/play":
            self.waiting = now + 11400
            doc = {"startedAt": now, "endsAt": now + 1400, "cooldownUntil": self.waiting, "now": now}
        elif path == "/me/profile":
            title = body["motd"] if body else "A first trip to the surface"
            doc = {"available": True, "motd": title, "isPublic": True}
        elif path == "/nowplaying":
            if method != "GET":
                self.on = body and dict(body, media={"ref": body.get("media", "")})
            doc = {"nowPlaying": self.on}
        elif path == "/me?key=no":
            doc = {
                "media": {"movies": True, "games": True},
                "clipsStreamer": {"allowed": True, "downloads": True},
            }
        elif path == "/media/search":
            rows = [("igdb:113112", "Hades II", "2025"), ("igdb:113111", "Hades", "2020")]
            doc = {"results": [dict(ref=r, title=t, year=y, label="Game") for r, t, y in rows]}
        elif path == "/clips/streamer":
            doc = {"allowed": body.get("allow", True), "downloads": body.get("downloads", True)}
        else:
            return
        QTimer.singleShot(20, lambda: callback(doc, "", 200, {}))


class Keys:
    """In place of the connection to Plasma's portal."""

    def __init__(self, shortcuts):
        self.shortcuts = shortcuts
        self.configured = 0

    def bind(self, wanted, done):
        rows = [
            (name, {"description": about, "trigger_description": f"Meta+{i + 1}"})
            for i, (name, about) in enumerate(wanted.items())
        ]
        QTimer.singleShot(300, lambda: done(0, {"shortcuts": rows}))

    def configure(self):
        self.configured += 1

    def close(self):
        pass


def run(*_):
    window = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))
    context = QQmlEngine.contextForObject(window)
    client, plugin, shortcuts = map(context.contextProperty, ("client", "plugin", "shortcuts"))
    server = Server()
    tv = options.bigscreen

    def find(name):
        """What is shown by that name, in a popup and in a list as well.

        QML looks for it, because PySide aborts on some of the items that a search from here is handed.
        """
        root = window.contentItem().parentItem() or window.contentItem()
        look = """(function below(items) {
            for (const item of items) {
                const found = item.objectName === "%s" && item.visible ? item : below(item.children)
                if (found) return found
            }
            return null
        })(children)"""
        expression = QQmlExpression(context, root, look % name)
        found = expression.evaluate()[0]
        assert not expression.hasError(), expression.error().toString()
        assert found, f"{name} is not shown"
        return found

    def shot(name):
        if options.folder:
            QTest.qWait(150)
            assert window.grabWindow().save(str(options.folder / f"{name}-{'tv' if tv else 'desktop'}.png"))

    def focus():
        item = window.activeFocusItem()
        return item.objectName() if item else ""

    def press(key, name=None):
        QTest.keyClick(window, key)
        QTest.qWait(90)
        assert name is None or focus() == name, f"Expected focus on {name}, not {focus()!r}"

    def click(item, button=Qt.LeftButton):
        at = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QTest.mouseMove(window, at - QPoint(3, 3))
        QTest.qWait(30)
        QTest.mouseMove(window, at)
        QTest.qWait(30)
        QTest.mouseClick(window, button, Qt.NoModifier, at)
        QTest.qWait(90)

    def until(done, what):
        for _ in range(150):
            if done():
                return
            QTest.qWait(20)
        raise AssertionError(what)

    def unfold():
        opener = find("panelSoundboard")
        if tv:
            opener.forceActiveFocus(Qt.TabFocusReason)
            press(Qt.Key_Return)
        else:
            click(opener)

    def soundboard():
        unfold()
        until(lambda: plugin.soundboard.loaded, "The soundboard was not read")
        QTest.qWait(200)
        assert focus() == "sound0", focus()
        grid = find("soundboardGrid")
        assert grid.property("count") == len(NAMES)
        shot("soundboard")
        if tv:
            press(Qt.Key_Up, "soundboardSearch")
            press(Qt.Key_Down, "sound0")
            press(Qt.Key_Right, "sound1")
            columns = grid.property("columns")
            press(Qt.Key_Down, f"sound{1 + columns}")
            press(Qt.Key_Return)
            assert ("POST", f"/sounds/play?id=s{1 + columns}", None) in server.calls, server.calls
        else:
            click(find("sound1"))
            assert ("POST", "/sounds/play?id=s1", None) in server.calls, server.calls
        until(lambda: plugin.soundboard.phase["state"] == "playing", "The sound did not start")
        smooth("playing", 1)
        shot("playing")
        until(lambda: plugin.soundboard.phase["state"] == "waiting", "There is no wait after a sound")
        smooth("waiting", -1)
        # Closed and opened again halfway through the wait, it is where it would have been.
        index, before = grid.property("currentIndex"), plugin.soundboard.phase["part"]
        press(Qt.Key_Escape)
        QTest.qWait(300)
        assert focus() == "panelSoundboard", focus()
        unfold()
        QTest.qWait(300)
        smooth("waiting", -1)
        whole = find(f"sound{index}").width()
        assert find("soundboardPart").width() < whole * before, "The wait began again"
        grid.setProperty("currentIndex", index)
        count = len(server.calls)
        press(Qt.Key_Return)
        assert len(server.calls) == count and plugin.soundboard.said, plugin.soundboard.said
        shot("waiting")
        if not tv:
            keys(grid)
        place(grid)
        find("soundboardSearch").setProperty("text", "horn")
        QTest.qWait(100)
        assert grid.property("count") == 1
        press(Qt.Key_Escape)
        QTest.qWait(200)
        assert focus() == "panelSoundboard", focus()
        print("PASS — open, move, play, wait, search and close the soundboard")

    def smooth(state, way):
        """The bar moves on with the picture, not a few times a second."""
        bar, seen, told = find("soundboardPart"), [], []
        plugin.soundboard.moved.connect(lambda: told.append(1))
        begun = time.monotonic()
        while time.monotonic() - begun < 0.6:
            QTest.qWait(10)
            seen.append(bar.property("width"))
            assert plugin.soundboard.phase["state"] == state
        steps = [way * (b - a) for a, b in zip(seen, seen[1:])]
        far = seen[-1] - seen[0]
        assert min(steps) >= -0.5, f"The bar went back: {seen}"
        assert len(set(seen)) > 15, f"The bar stood still: {seen}"
        assert max(steps) < abs(far) / 4, f"The bar jumped: {seen}"
        assert len(told) < 3, f"The window was told {len(told)} times"

    def place(grid):
        """Somebody adds a sound at the front, and later takes the reader's own one away."""
        if tv:
            menu = None
            start = grid.property("currentIndex")
        else:
            start = 5
            click(find("sound5"), Qt.RightButton)
            menu = window.findChild(QObject, "soundKeyMenu")
            until(lambda: menu.property("opened"), "The menu did not open")
        server.names.insert(0, ("new", "Alarm", "bell", 900, "Mara"))
        plugin.soundboard.read()
        until(lambda: grid.property("count") == len(NAMES) + 1, "The new sound is not shown")
        QTest.qWait(100)
        assert grid.property("currentIndex") == start + 1, grid.property("currentIndex")
        if menu:
            assert menu.property("opened"), "The menu went away with its tile"
            press(Qt.Key_Escape)
            QTest.qWait(200)
            assert not menu.property("visible")
        assert focus() == f"sound{start + 1}", focus()
        del server.names[start + 1]
        plugin.soundboard.read()
        until(lambda: grid.property("count") == len(NAMES), "The deleted sound is still shown")
        QTest.qWait(100)
        assert focus() == f"sound{start + 1}", focus()
        print("PASS — the place in the list outlives a change of it")

    def keys(grid):
        click(find("sound0"), Qt.RightButton)
        QTest.qWait(150)
        shot("menu")
        click(find("soundKeySet"))
        assert shortcuts.asking == "s0", shortcuts.asking
        until(lambda: shortcuts.keys == {"s0": "Meta+1"}, "The key was not set")
        grid.setProperty("currentIndex", 2)
        QTest.mouseMove(window, find("sound2").mapToScene(QPointF(20, 60)).toPoint())
        QTest.qWait(100)
        click(find("soundKey2"))
        until(lambda: len(shortcuts.keys) == 2, "The second key was not set")
        shot("keys")
        click(find("soundKeysAll"))
        assert portal.configured == 1
        click(find("sound0"), Qt.RightButton)
        QTest.qWait(150)
        click(find("soundKeyRemove"))
        assert shortcuts.keys == {"s2": "Meta+2"}, shortcuts.keys
        grid.forceActiveFocus(Qt.TabFocusReason)
        print("PASS — set, change and remove a key")

    def stream():
        opener = find("panelYourStream")
        if tv:
            opener.forceActiveFocus(Qt.TabFocusReason)
            press(Qt.Key_Return)
        else:
            click(opener)
        until(lambda: plugin.myStream.titleKnown and not plugin.myStream.loading, "Nothing was read")
        QTest.qWait(200)
        title, playing = find("streamTitle"), find("streamPlaying")
        assert title.property("text") == "A first trip to the surface"
        assert playing.property("text") == "Hades II"
        assert title.hasActiveFocus(), "The title is where a keyboard starts, and a remote with number keys"
        shot("stream")
        title.setProperty("text", "Second try")
        playing.forceActiveFocus(Qt.TabFocusReason)
        if tv:
            playing.setProperty("text", "Hade")
            plugin.myStream.search("game", "Hade")
        else:
            press(Qt.Key_Backspace)
        until(lambda: plugin.myStream.suggestions, "There are no suggestions")
        QTest.qWait(100)
        shot("suggestions")
        if tv:
            press(Qt.Key_Down, "streamSuggestion0")
            press(Qt.Key_Down, "streamSuggestion1")
            press(Qt.Key_Return, "streamPlaying")
        else:
            click(find("streamSuggestion1"))
        assert playing.property("text") == "Hades"
        server.calls.clear()
        sheet = window.findChild(QObject, "streamEditor")
        if tv:
            find("streamKind").forceActiveFocus(Qt.TabFocusReason)
            for steps, kind in enumerate(("", "movie", "game")):
                # OK opens the list on what is set. From the top of it down to this one.
                for way in (Qt.Key_Return, Qt.Key_Up, Qt.Key_Up, *[Qt.Key_Down] * steps):
                    press(way)
                press(Qt.Key_Return, "streamKind")
                assert sheet.property("category") == kind, sheet.property("category")
                assert bool(kind) == playing.isVisible()
            # Another kind and back leaves only the words of a picked title.
            assert sheet.property("ref") == ""
            sheet.setProperty("ref", "igdb:113111")
        sheet.submitted.emit()
        until(lambda: not sheet.property("visible"), "The form did not close")
        # Each kind looks for its own titles on the way.
        sent = [call for call in server.calls if call[1] != "/media/search"]
        assert sent[:2] == [
            ("POST", "/me/profile", {"motd": "Second try", "isPublic": True}),
            ("POST", "/nowplaying", {"category": "game", "title": "Hades", "media": "igdb:113111"}),
        ], sent
        print("PASS — read, look up and save the stream's details")
        if tv:
            opener.forceActiveFocus(Qt.TabFocusReason)
            press(Qt.Key_Return)
        else:
            click(opener)
        until(
            lambda: sheet.property("opened") and plugin.myStream.titleKnown, "The form did not open again"
        )
        plugin._access["access"] = "letIn"
        plugin.myStream.clear()
        plugin.changed.emit()
        until(lambda: not sheet.property("visible"), "The form stayed without what it showed")
        QTest.qWait(200)
        assert not opener.isVisible() and window.activeFocusItem().isVisible(), focus()
        assert focus() not in ("", "panelYourStream"), focus()
        print("PASS — the form ends when the stream is not theirs any more")

    def test():
        nonlocal portal
        try:
            window.requestActivate()
            QTest.qWait(250)
            plugin._preview = False
            plugin._request = server.request
            snapshot = dict(plugin._snapshot, soundboard={"v": "1"})
            here = {"name": "You", "session": 9, "channel": 2, "userId": plugin.api.my_id}
            voice = snapshot["voice"]
            snapshot["voice"] = dict(voice, people=[*voice["people"], here])
            plugin._access["version"] = "4.11.1"
            plugin._update(snapshot)
            portal = Keys(shortcuts)
            shortcuts._session, shortcuts._ready = portal, True
            shortcuts._here = lambda: "sound-0123456789ab-"
            shortcuts.changed.emit()
            window.showPlugin("", "")
            QTest.qWait(100)
            plugin.selectSection(3)
            QTest.qWait(300)
            shot("voice")
            soundboard()
            stream()
        except Exception as error:
            failed.append(error)
        finally:
            QApplication.quit()

    portal = None
    QTimer.singleShot(300, test)
    return execute()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path)
    parser.add_argument("--bigscreen", action="store_true")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as config, patch.dict(os.environ, XDG_CONFIG_HOME=config):
        sys.argv[1:] = ["--demo", "--bigscreen" if options.bigscreen else "--desktop"]
        QApplication.exec = run
        status = main()
        if failed:
            raise failed[0]
        sys.exit(status)
