#!/usr/bin/env python3
"""Use the actual chat and remote menu with local Matty Plugin responses."""

import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import main
from matty.plugin import BASE

root = Path(__file__).resolve().parents[1]
original = QApplication.exec
errors = []
tv = "--bigscreen" in sys.argv


def run(*_):
    window = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))
    context = QQmlEngine.contextForObject(window)
    client = context.contextProperty("client")
    plugin = client.plugin
    clip = json.loads((root / "tests/fixtures/plugin/clip-top.json").read_text())
    ident = clip["id"]
    plan = "00000000000000d4"
    calls = []

    def mock(method, path, callback, body=None, **options):
        assert path.startswith(BASE + "/")
        route = path[len(BASE) :]
        calls.append((route, body))
        if route == "/clips/cards?ids=" + ident:
            data = {"cards": {ident: dict(clip, title="Last one standing")}}
        elif route.startswith("/clips/thumb?id="):
            assert options["media"] and options["raw"]
            data = (root / "data/icons/512.png").read_bytes()
        elif route == "/clips/vote?id=" + ident:
            data = dict(voted=body["up"], upvotes=1)
        elif route.startswith("/media/image?ref=tmdb%3Amovie%3A949&size="):
            assert options["media"] and options["raw"]
            data = (root / "data/icons/512.png").read_bytes()
        elif route == "/schedule/join":
            data = {"ok": True}
        elif route == "/streams":
            data = dict(
                plugin._snapshot,
                schedule=[dict(plugin.plans[0], joined=[{"userId": client.myId, "who": "You"}])],
            )
        elif route == "/clips/clip?id=" + ident:
            data = clip
        elif route == "/clips/video?id=" + ident:
            QTimer.singleShot(50, lambda: callback(None, "Expired", 410, {}))
            return
        else:
            raise AssertionError(route)
        QTimer.singleShot(50, lambda: callback(data, "", 200, {}))

    def press(*keys):
        for key in keys:
            post = key == Qt.Key_Select and window.findChild(QObject, "timeline").hasActiveFocus()
            QTest.keyClick(window, key)
            QTest.qWait(550 if post else 240)

    def check(code):
        expression = QQmlExpression(context, window, code)
        ok, undefined = expression.evaluate()
        assert not expression.hasError(), expression.error().toString()
        assert ok and not undefined, (code, window.activeFocusItem())

    def cards(item):
        if item.objectName() in ("planCard", "sharedPostCard") and item.isVisible():
            yield item
        for child in item.childItems():
            yield from cards(child)

    def execute():
        try:
            select, up, down = Qt.Key_Select, Qt.Key_Up, Qt.Key_Down
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1280, 720)
            window.requestActivate()
            QTest.qWait(250)
            plugin.api.request = mock
            plugin._preview = False
            media = dict(ref="tmdb:movie:949", kind="movie", title="Heat", overview="A last robbery.")
            plugin._snapshot["schedule"][0].update(id=plan, media=media)
            plugin.cardsChanged.emit()
            client.raw = {}
            for i, (kind, key) in enumerate((("plan", plan), ("clip", ident))):
                client.raw[str(i)] = dict(
                    id=str(i),
                    channel_id=client.channelId,
                    user_id="mara",
                    create_at=int(time.time() * 1000) + i,
                    message="Fallback",
                    type="custom_villanet_" + kind,
                    props={"villanet_" + kind + "_id": key},
                )
            client._render()
            QTest.qWait(300)
            if tv:
                check("ui.tvLanding")
                assert not calls, calls
                press(select)
            QTest.qWait(450)
            shown = list(cards(window.contentItem()))
            assert len(shown) == 2, (shown, calls)
            assert plugin.sharedClip(ident)["title"] == "Last one standing", calls
            # The first picture also starts the process that decodes it.
            for _ in range(100):
                if plugin.sharedPoster(ident):
                    break
                QTest.qWait(50)
            assert plugin.sharedPoster(ident)
            assert len(calls) == 3, calls
            if tv:
                press(select)
                check("ui.activeFocusItem.objectName==='sharedPostOpen'")
                press(down)
                check("ui.activeFocusItem.objectName==='sharedPostChange'")
                press(select)
                assert not plugin.sharedClip(ident)["voted"]
                press(up, select)
                check("ui.activeFocusItem.objectName==='tvPlanJoinButton'")
                press(select)
                QTest.qWait(200)
                assert plugin.plans[0]["attending"], calls
                press(Qt.Key_Back)
                press(down, select, select)
                assert plugin.sharedClip(ident)["state"] == "gone", calls
                plugin.player.stop()
                print("PASS remote vote, plan page and attendance, direct clip playback and deletion")
            client.raw = {}
            client._render()
            QTest.qWait(250)
            assert not plugin._shared.visible, plugin._shared.visible
            print("PASS shared post titles, authenticated thumbnail and delegate release")
        except Exception as exc:
            traceback.print_exc()
            errors.append(exc)
        finally:
            plugin._preview = True
            QApplication.quit()

    QTimer.singleShot(280, execute)
    return original()


with tempfile.TemporaryDirectory() as temp:
    os.environ["XDG_CONFIG_HOME"] = temp
    QApplication.exec = run
    sys.argv[1:] = ["--demo", "--bigscreen" if tv else "--desktop"]
    result = main()
    sys.exit(result or int(bool(errors)))
