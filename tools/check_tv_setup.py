#!/usr/bin/env python3
"""Real main-window startup, D-pad focus and settings using isolated demo data."""

import os
import sys
import tempfile
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QT_FORCE_STDERR_LOGGING="1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QObject, QPointF, Qt, QTimer
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import main

real = QApplication.exec
errors = []


def run(*_):
    window = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))
    client = QQmlEngine.contextForObject(window).contextProperty("client")

    def key(button, wait=75):
        QTest.keyClick(window, button)
        QTest.qWait(wait)

    def focused(name):
        item = window.activeFocusItem()
        assert item and item.objectName() == name, (name, item)
        top = item.mapToScene(QPointF(0, 0)).y()
        assert 0 <= top and top + item.height() <= window.height() + 1, (name, top)

    def qube_routes():
        key(Qt.Key_Left)
        focused("settingsPage0")
        for _ in range(3):
            key(Qt.Key_Down)
        focused("settingsPage3")
        key(Qt.Key_Right, 180)
        focused("option_confirmLinks")
        key(Qt.Key_Down)
        focused("option_disposableLinks")
        enabled = client.settings["disposableLinks"]
        if not enabled:
            key(Qt.Key_Select)

        dialog = window.findChild(QObject, "qubeDestination")

        def edit(route, initial):
            key(Qt.Key_Down, 170)
            focused("route_" + route)
            key(Qt.Key_Select)
            focused("qubeRouteMode")
            assert dialog.property("target") == initial

        def choose(way, steps=1):
            """OK opens the list of kinds, and OK again takes the one that the arrows came to."""
            focused("qubeRouteMode")
            key(Qt.Key_Select)
            for _ in range(steps):
                key(way)
            key(Qt.Key_Select)
            focused("qubeRouteMode")

        def commit(route, target):
            assert dialog.property("target") == target
            key(Qt.Key_Down)
            focused("pageSubmit")
            key(Qt.Key_Select, 180)
            focused("route_" + route)
            assert client.settings[route] == target

        edit("qubesWeb", "@dispvm")
        assert dialog.property("width") == window.width()
        choose(Qt.Key_Down)
        key(Qt.Key_Down)
        focused("qubeRouteName")
        field = window.activeFocusItem()
        for bad in ("", "dom0", "bad name", "a" * 32):
            field.setProperty("text", bad)
            assert field.property("text") == bad and not dialog.property("canSubmit")
        field.setProperty("text", "web-template")
        commit("qubesWeb", "@dispvm:web-template")
        key(Qt.Key_Select)
        focused("qubeRouteMode")
        assert dialog.property("target") == "@dispvm:web-template"
        choose(Qt.Key_Down)
        assert dialog.property("target") == "web-template"
        key(Qt.Key_Back, 180)
        focused("route_qubesWeb")
        assert client.settings["qubesWeb"] == "@dispvm:web-template"

        edit("qubesMedia", "")
        choose(Qt.Key_Down, 3)
        key(Qt.Key_Down)
        focused("qubeRouteName")
        field.setProperty("text", "player")
        commit("qubesMedia", "player")
        edit("qubesYouTube", "")
        choose(Qt.Key_Down)
        commit("qubesYouTube", "@dispvm")
        key(Qt.Key_Select)
        choose(Qt.Key_Up)
        commit("qubesYouTube", "")
        edit("qubesDocuments", "@dispvm")
        key(Qt.Key_Back, 180)
        focused("route_qubesDocuments")
        assert client.settings["qubesDocuments"] == ""
        for _ in range(4):
            key(Qt.Key_Up, 150)
        focused("option_disposableLinks")
        if not enabled:
            key(Qt.Key_Select)
        assert client.settings["disposableLinks"] == enabled
        assert client.settings["qubesMedia"] == "player"
        print("PASS — TV Qubes destinations, inheritance, validation, Save and Back")

    def avif_switch():
        """The row that is only there while the server tries out AVIF, between two others."""
        plugin = client.plugin
        assert not window.findChild(QObject, "option_avifPhotos").isVisible()

        def pictures(avif):
            plugin._snapshot = dict(plugin._snapshot, pictures={"types": ["image/webp"], "avif": avif})
            plugin.cardsChanged.emit()
            QTest.qWait(150)

        pictures(True)
        focused("chooseReaction")
        hint = window.findChild(QObject, "avifHint")
        assert hint.isVisible()
        key(Qt.Key_Up)
        if client.avifReady:
            focused("option_avifPhotos")
            key(Qt.Key_Select)
            assert client.settings["avifPhotos"]
            client._avif_sent(900 * 1024, 600 * 1024, 1.24)
            assert "600 KiB as AVIF (33% smaller), 1.2 s longer to make." in hint.property("text")
            key(Qt.Key_Up)
        else:
            assert "kf6-kimageformats" in hint.property("text")
        focused("option_sendGifsImmediately")
        key(Qt.Key_Down)
        if client.avifReady:
            focused("option_avifPhotos")
        # The test can end at any moment, also while somebody is on its row.
        pictures(False)
        assert not hint.isVisible()
        focused("chooseReaction")
        key(Qt.Key_Up)
        focused("option_sendGifsImmediately")
        key(Qt.Key_Down)
        focused("chooseReaction")
        print("PASS — the AVIF switch comes and goes with the server's test")

    def execute():
        try:
            window.requestActivate()
            QTest.qWait(250)
            focused("mainActionButton")
            key(Qt.Key_Select)
            focused("address")
            key(Qt.Key_Back)
            focused("mainActionButton")
            key(Qt.Key_Down)
            focused("demoButton")
            key(Qt.Key_Down)
            focused("settingsButton")
            key(Qt.Key_Select, 350)
            focused("choice_mode")
            key(Qt.Key_Up, 260)
            focused("choice_mode")
            key(Qt.Key_Left)
            focused("settingsPage0")
            rail = window.activeFocusItem()
            origin = rail.mapToScene(QPointF())
            for direction, page in ((Qt.Key_Down, 1), (Qt.Key_Up, 0)):
                key(direction, 22)
                focused(f"settingsPage{page}")
                assert rail.mapToScene(QPointF()) == origin, "Settings navigation moved"
            key(Qt.Key_Right, 180)
            focused("choice_mode")
            key(Qt.Key_Down)
            focused("choice_theme")
            before = client.settings["theme"]
            original_bg = window.property("bg")
            key(Qt.Key_Right)
            assert client.settings["theme"] == before
            key(Qt.Key_Left)
            focused("settingsPage0")
            key(Qt.Key_Right)
            key(Qt.Key_Down)
            key(Qt.Key_Select)
            key(Qt.Key_Right)
            focused("choice_theme")
            assert client.settings["theme"] == before
            preview = window.property("theme")
            assert preview != before and window.property("bg") != original_bg
            key(Qt.Key_Back)
            focused("choice_theme")
            assert window.property("theme") == client.settings["theme"] == before
            assert window.property("bg") == original_bg
            key(Qt.Key_Select)
            key(Qt.Key_Right)
            assert window.property("theme") == preview and client.settings["theme"] == before
            key(Qt.Key_Select)
            assert window.property("theme") == client.settings["theme"] == preview
            key(Qt.Key_Select)
            key(Qt.Key_Left)
            key(Qt.Key_Select)
            assert client.settings["theme"] == before
            for name in ("accent", "members", "colorNames", "notifications"):
                key(Qt.Key_Down)
                focused(("choice_" if name == "accent" else "option_") + name)
            key(Qt.Key_Up)
            focused("option_colorNames")
            before = client.settings["colorNames"]
            key(Qt.Key_Right)
            assert client.settings["colorNames"] == before
            qube_routes()
            for _ in range(25):
                if window.activeFocusItem().objectName() == "option_voiceSounds":
                    break
                key(Qt.Key_Down, 40)
            focused("option_voiceSounds")
            before = client.settings["voiceSounds"]
            key(Qt.Key_Select)
            assert client.settings["voiceSounds"] != before
            for name in (
                "navigationSounds",
                "normalizeMedia",
                "lockControls",
                *(
                    []
                    if client.settings["disposableLinks"]
                    else ["embedTwitch", "youTubeApp", "useSpotify"]
                ),
                "showThreadReplies",
                "compactMessages",
                "linkPreviews",
                "showTyping",
                "sendTyping",
                "enterToSend",
                "sendGifsImmediately",
            ):
                key(Qt.Key_Down, 90)
                if name == "youTubeApp":
                    focused("choice_youTubeApp")
                    hint = window.findChild(QObject, "youTubeHint")
                    assert hint.isVisible() and "VacuumTube" in hint.property("text")
                    # Left from the first choice is the last one, the browser.
                    for press in (Qt.Key_Select, Qt.Key_Left, Qt.Key_Select):
                        key(press)
                    assert client.settings["youTubeApp"] == "Browser"
                    for press in (Qt.Key_Select, Qt.Key_Right, Qt.Key_Select):
                        key(press)
                    assert client.settings["youTubeApp"] == "Automatic"
                    continue
                focused("option_" + name)
                if name == "useSpotify":
                    hint = window.findChild(QObject, "spotifyHint")
                    assert hint.isVisible() and "Spotify" in hint.property("text")
                previous = client.settings[name]
                key(Qt.Key_Select)
                assert client.settings[name] != previous
                key(Qt.Key_Select)
            key(Qt.Key_Down)
            focused("chooseReaction")
            key(Qt.Key_Select, 300)
            key(Qt.Key_Back, 300)
            focused("chooseReaction")
            avif_switch()
            key(Qt.Key_Back, 350)
            focused("settingsButton")
            key(Qt.Key_Up)
            key(Qt.Key_Select, 300)
            assert client.isDemo and client.signedIn
            client.disconnectServer()
            QTest.qWait(150)
            # Populate fixtures while the add-server form is open. Back
            # should select the default server instead of quitting the app.
            focused("mainActionButton")
            key(Qt.Key_Select)
            focused("address")
            for i in range(10):
                client.saveServer("Example " + str(i), f"https://chat{i}.example.org", "")
            key(Qt.Key_Back)
            QTest.qWait(170)
            focused("server9")
            key(Qt.Key_Up)
            focused("server8")
            key(Qt.Key_Right)
            key(Qt.Key_Left)
            focused("server8")
            key(Qt.Key_Select)
            focused("loginMethod")
            key(Qt.Key_Right)
            key(Qt.Key_Down)
            focused("loginSecret")
            key(Qt.Key_Back)
            focused("server8")
            print("PASS — TV startup, preferences, demo, server list, sign-in choices and Back")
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
        sys.argv[1:] = ["--bigscreen"]
        QApplication.exec = run
        result = main()
        sys.exit(result or int(bool(errors)))
