#!/usr/bin/env python3
"""Check GIF presentation in the real chat timeline with local fixture responses."""

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QT_FORCE_STDERR_LOGGING="1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from PySide6.QtCore import Qt, QTimer
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_banner import GIF

from matty.__main__ import main

real = QApplication.exec
errors = []


def run(*_):
    win = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))
    context = QQmlEngine.contextForObject(win)

    def execute():
        try:
            win.requestActivate()
            win.setVisibility(QQuickWindow.Visibility.Windowed)
            win.resize(1290, 820)
            QTest.qWait(250)
            client = context.contextProperty("client")
            media = context.contextProperty("media")
            if client.bigscreen:
                assert win.property("tvLanding")
                QTest.keyClick(win, Qt.Key.Key_Select)
                QTest.qWait(200)
                assert not win.property("tvLanding")
            calls = []

            def mock(method, path, callback, *args, **kwargs):
                calls.append(path)
                if "/image?" in path and "url=" in path or path.endswith("/files/xyz"):
                    QTimer.singleShot(100, lambda: callback(GIF, "", 200, {}))
                return None

            client.api.request = mock
            client._got_config({"HasImageProxy": "true"}, "")
            client.api.demo = client._demo = False
            client._site = client.api.base = "https://chat.example.org"
            client.config.settings["remoteGifs"] = True
            client.config.settings["autoplayGifs"] = True
            client._preferences()
            client.changed.emit()
            url = "https://media3.giphy.com/media/xyz/giphy.gif?cid=1"
            key = media.gifKey(url)
            assert key.startswith("proxy:")

            client.raw = {}
            for i, (text, metadata) in enumerate(
                [
                    ("Look ![GIF](" + url + ") and https://example.org", {}),
                    (
                        "https://chat.example.org/api/v4/files/xyz",
                        {
                            "files": [
                                dict(
                                    id="xyz",
                                    name="Animation.gif",
                                    mime_type="image/gif",
                                    width=90,
                                    height=90,
                                )
                            ]
                        },
                    ),
                    (url, {"embeds": [{"type": "opengraph", "url": url, "data": {"title": "GIF title"}}]}),
                ]
            ):
                client.raw[str(i)] = dict(
                    id=str(i),
                    user_id="mara",
                    channel_id=client.channelId,
                    create_at=int(time.time() * 1000) + i,
                    message=text,
                    metadata=metadata,
                )
            client._render()
            QTest.qWait(550)

            def cards(item):
                if item.property("readyGifs") is not None:
                    yield item
                for c in item.childItems():
                    yield from cards(c)

            def state():
                out = []
                for c in cards(win.contentItem()):
                    v = c.property("readyGifs")
                    out.append(v.toVariant() if hasattr(v, "toVariant") else v)
                return out

            assert len(state()) >= 2 and all(state())

            def gifs(item):
                if item.property("gifReady") and item.property("playing") is not None:
                    yield item
                for c in item.childItems():
                    yield from gifs(c)

            active = list(gifs(win.contentItem()))
            assert len(active) == 3 and all(i.property("playing") for i in active)
            assert len([x for x in calls if "url=" in x]) == 1
            assert len([x for x in calls if "/files/xyz" in x]) == 1
            assert all(i.property("frameCount") > 1 for i in active)
            client.config.settings["autoplayGifs"] = False
            client._preferences()
            QTest.qWait(250)
            assert all(not i.property("playing") for i in active)
            assert all(state())
            client.config.settings["remoteGifs"] = False
            client._preferences()
            QTest.qWait(380)
            assert any(not item for item in state())
            client.api.demo = client._demo = True
            print("PASS — animated GIF uploads and proxy links, label removal, pause and opt-out")

            uploads = [
                dict(id="pic", name="Camera.png", mime_type="image/png"),
                dict(id="film", name="Video.mp4", mime_type="video/mp4"),
                dict(id="song", name="Recording.ogg", mime_type="audio/ogg", size=32000),
                dict(id="doc", name="Schedule.pdf", mime_type="application/pdf"),
            ]
            client.raw = {
                "mixed": dict(
                    id="mixed",
                    user_id="mara",
                    channel_id=client.channelId,
                    create_at=int(time.time() * 1000),
                    message="Keep the caption",
                    metadata={"files": uploads},
                )
            }
            client._render()
            QTest.qWait(420)

            def walk(item):
                if item.isVisible():
                    yield item
                    for child in item.childItems():
                        yield from walk(child)

            post = next(card for card in cards(win.contentItem()) if card.property("galleryFiles"))
            items = list(walk(post))
            labels = " ".join(str(item.property("text") or "") for item in items)
            assert "Keep the caption" in labels and "Schedule.pdf" in labels and "Audio ·" in labels
            assert all(f["name"] not in labels for f in uploads[:3])
            tiles = [item for item in items if item.objectName().startswith("mediaTile-")]
            assert len(tiles) == 2
            assert [item.property("file")["name"] for item in tiles] == ["Camera.png", "Video.mp4"]
            print("PASS — caption, document and original file metadata retained, media labels hidden")
        except Exception as e:
            import traceback

            traceback.print_exc()
            errors.append(e)
        finally:
            QApplication.quit()

    QTimer.singleShot(300, execute)
    return real()


with tempfile.TemporaryDirectory() as temp:
    os.environ["XDG_CONFIG_HOME"] = temp
    QApplication.exec = run
    sys.argv[1:] = ["--demo", "--bigscreen" if "--bigscreen" in sys.argv else "--desktop"]
    result = main()
    sys.exit(result or int(bool(errors)))
