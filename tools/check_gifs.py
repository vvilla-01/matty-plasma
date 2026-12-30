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
from PySide6.QtCore import QBuffer, QIODevice, QObject, Qt, QTimer
from PySide6.QtGui import QImage
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_banner import GIF

from matty.__main__ import main
from matty.media import image_source

real = QApplication.exec
errors = []


def settled(check, timeout=5):
    """Wait for a picture from the separate decoder."""
    until = time.monotonic() + timeout
    while not check():
        if time.monotonic() > until:
            return False
        QTest.qWait(20)
    return True


def picture(width, height):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.blue)
    buffer = QBuffer()
    assert buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    return image_source(bytes(buffer.data()))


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
            # Python gets an object for every item it walks over. With all of the TV layout's items
            # PySide 6.12 aborts sooner or later, and the messages are all this needs.
            timeline = win.findChild(QQuickItem, "timeline")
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
                for c in cards(timeline):
                    v = c.property("readyGifs")
                    out.append(v.toVariant() if hasattr(v, "toVariant") else v)
                return out

            assert settled(lambda: len(state()) >= 2 and all(state()))

            def gifs(item):
                if item.property("gifReady") and item.property("playing") is not None:
                    yield item
                for c in item.childItems():
                    yield from gifs(c)

            settled(lambda: len(list(gifs(timeline))) == 3)
            active = list(gifs(timeline))
            assert len(active) == 3 and all(i.property("playing") for i in active)
            assert len([x for x in calls if "url=" in x]) == 1
            assert len([x for x in calls if "/files/xyz" in x]) == 1
            assert all(i.property("frameCount") > 1 for i in active)
            rows = list(cards(timeline))
            for row in rows:
                row.setProperty("pooled", True)
            QTest.qWait(40)
            assert all(i.property("paused") for i in active)
            frames = [(i.property("currentFrame"), i.height()) for i in active]
            QTest.qWait(180)
            assert frames == [(i.property("currentFrame"), i.height()) for i in active]
            for row in rows:
                row.setProperty("pooled", False)
            QTest.qWait(40)
            assert any(not i.property("paused") for i in active)
            if client.bigscreen:
                timeline.setProperty("currentIndex", 2)
                timeline.forceActiveFocus()
                QTest.keyClick(win, Qt.Key_Select)
                gallery = win.findChild(QObject, "attachmentGallery")
                assert settled(lambda: gallery.property("visible") and gallery.property("loaded"))
                assert not gallery.property("chrome") and gallery.property("postId") == "2"
                assert len([x for x in calls if "url=" in x]) == 1
                QTest.keyClick(win, Qt.Key_Back)
                QTest.qWait(200)
                assert not gallery.property("visible") and timeline.hasActiveFocus()
                print("PASS — OK opens a decoded inline GIF without overlays or another request")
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
                dict(id="pic", name="Camera.png", mime_type="image/png", width=140, height=70),
                dict(
                    id="film",
                    name="Video.mp4",
                    mime_type="video/mp4",
                    mini_preview=picture(20, 12).split(",")[1],
                ),
                dict(id="wide", name="Panorama.png", mime_type="image/png", width=400, height=20),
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

            post = next(card for card in cards(timeline) if card.property("galleryFiles"))
            items = list(walk(post))
            labels = " ".join(str(item.property("text") or "") for item in items)
            assert "Keep the caption" in labels and "Schedule.pdf" in labels and "Audio ·" in labels
            assert all(f["name"] not in labels for f in uploads[:4])
            tiles = [item for item in items if item.objectName().startswith("mediaTile-")]
            assert len(tiles) == 3
            assert [item.property("file")["name"] for item in tiles] == [
                "Camera.png",
                "Video.mp4",
                "Panorama.png",
            ]
            print("PASS — caption, document and original file metadata retained, media labels hidden")

            # The photo's dimensions are reversed and the video has none.
            # Check actual painted content, not just the layout's size hints.
            sizes = [(70, 140), (160, 90), (400, 20)]
            # The tiny picture comes back from the separate picture process.
            assert settled(
                lambda: abs(tiles[1].width() / tiles[1].height() - 20 / 12) < 0.01,
            )
            initial_height = tiles[2].height()
            for tile, size in zip(tiles, sizes, strict=True):
                media.ready.emit(tile.property("file")["preview"], picture(*size))
            assert settled(
                lambda: all(
                    abs(t.width() / t.height() - w / h) < 0.01
                    for t, (w, h) in zip(tiles, sizes, strict=True)
                ),
            )
            QTest.qWait(260)
            for tile, (w, h) in zip(tiles, sizes, strict=True):
                still = next(child for child in walk(tile) if child.property("path"))
                assert abs(tile.width() / tile.height() - w / h) < 0.01
                assert abs(still.property("paintedWidth") - tile.width()) < 1
                assert abs(still.property("paintedHeight") - tile.height()) < 1
            assert abs(tiles[0].height() - tiles[1].height()) < 1
            assert 0 < tiles[1].x() - tiles[0].width() < 15 * win.property("scale")
            assert abs(tiles[2].height() - initial_height) < 1
            tiles[2].openRequested.emit()
            QTest.qWait(80)
            gallery = win.findChild(QObject, "attachmentGallery")
            assert gallery and gallery.property("visible") and gallery.property("position") == 2
            print("PASS — uncropped portrait, video still and panorama fit their chat tiles")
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
