#!/usr/bin/env python3
"""Exercise Bigscreen post shortcuts with HP MCE input, a stub broker and a local video."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

os.environ.update(
    QT_QPA_PLATFORM="offscreen",
    QT_QUICK_BACKEND="software",
    DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent",
    PULSE_SERVER="unix:/nonexistent",
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_media import png

from matty import spotify, vacuumtube
from matty.__main__ import _window
from matty.config import Config


def movie(folder):
    path = Path(folder) / "post.webm"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x90:rate=10",
            "-t",
            "8",
            "-c:v",
            "libvpx",
            "-threads",
            "1",
            str(path),
        ],
        check=True,
        timeout=10,
    )
    return path.read_bytes()


def check(win, client, video):
    timeline = win.findChild(QObject, "timeline")
    actions = win.findChild(QObject, "messageActions")
    sheet = win.findChild(QObject, "messageLinks")
    gallery = win.findChild(QObject, "attachmentGallery")

    def wait(condition):
        deadline = time.monotonic() + 5
        while not condition():
            assert time.monotonic() < deadline, (win.activeFocusItem(), gallery.property("problem"))
            QTest.qWait(20)

    def ok():
        for edge in QEvent.KeyPress, QEvent.KeyRelease:
            QCoreApplication.sendEvent(
                win, QKeyEvent(edge, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0)
            )

    client.demo()
    win.showNormal()
    win.resize(1280, 720)
    win.requestActivate()
    wait(lambda: win.activeFocusItem() and win.activeFocusItem().objectName() == "homeResume")
    ok()
    pid = client.posts[-1]["id"]
    wait(lambda: timeline.property("okTarget") == pid)

    def post(text, **metadata):
        client.raw[pid].update(message=text, metadata=metadata)
        client._render()
        QTest.qWait(150)
        assert timeline.property("okTarget") == pid
        assert not actions.property("visible") and not sheet.property("visible")
        return client.posts[-1]

    one, two = "https://example.test/one", "https://example.test/two"
    with patch.object(client, "openLink") as opened:
        post(f"@leo [Read this]({one})")
        ok()
        wait(lambda: opened.called)
        opened.assert_called_once_with(one, direct_player=True)
        assert not actions.property("visible") and not sheet.property("visible")
        print("PASS one OK follows the Markdown destination alongside a mention")

        opened.reset_mock()
        post(f"{one} {two}")
        ok()
        wait(lambda: sheet.property("opened"))
        choices = win.findChild(QObject, "messageLinkChoices")
        assert choices.hasActiveFocus() and choices.property("count") == 2
        opened.assert_not_called()
        QTest.keyClick(win, Qt.Key_Down)
        ok()
        wait(lambda: not sheet.property("visible") and timeline.hasActiveFocus())
        opened.assert_called_once_with(two, direct_player=True)
        print("PASS multiple links wait for the remote selection and return focus")

    calls = []

    def broker(method, args, done, _limit=0):
        calls.append((method, args))
        QTimer.singleShot(40, lambda: done(True))
        return True

    url = "https://youtu.be/fjEtMxir3xI?t=90&si=tracking"
    watch = "https://www.youtube.com/watch?v=fjEtMxir3xI&t=90s"
    card = post(url, embeds=[dict(type="opengraph", url=url, data=dict(title="Local example"))])
    assert not card["parts"] and card["linkCard"]["url"] == watch and card["links"] == [watch]

    with (
        patch.object(client, "_demo", False),
        patch.dict(client._settings, confirmLinks=True, disposableLinks=False, youTubeApp="VacuumTube"),
        patch.object(vacuumtube.player, "_request", broker),
        patch("matty.client.QDesktopServices.openUrl") as browser,
    ):
        ok()
        wait(lambda: len(calls) >= 2)
        QTest.qWait(100)
        assert calls == [("Available", []), ("Launch", [watch])], calls
        assert timeline.hasActiveFocus()
        point = QQmlExpression(
            QQmlEngine.contextForObject(win),
            timeline,
            """(function find(item) {
                if (item.card?.provider === "YouTube")
                    return item.mapToItem(null, item.width/2, item.height/2)
                for (const child of item.children) {
                    const hit = find(child)
                    if (hit) return hit
                }
                return null
            })(this.currentItem)""",
        )
        center, _ = point.evaluate()
        assert center and not point.hasError(), point.error().toString()
        QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, center.toPoint())
        wait(lambda: len(calls) >= 3)
        QTest.qWait(100)
        assert calls[2:] == [("Launch", [watch])], calls
        browser.assert_not_called()
    print("PASS both OK and mouse click send a YouTube preview’s hidden destination to VacuumTube")
    timeline.forceActiveFocus(Qt.TabFocusReason)

    calls.clear()
    track = "4uLU6hMCjMI75M1A2tKUQC"
    share = f"https://open.spotify.com/track/{track}"
    snippet = f'<iframe src="https://open.spotify.com/embed/track/{track}?theme=0" width="420" height="152"></iframe>'
    card = post(snippet, embeds=[dict(type="opengraph", url=share, data=dict(title="A sample track"))])
    assert not card["parts"] and card["links"] == [share]
    assert (
        card["linkCard"]["compact"] and card["linkCard"]["dark"] and card["linkCard"]["embedWidth"] == 420
    )
    with (
        patch.object(client, "_demo", False),
        patch.dict(client._settings, confirmLinks=True, disposableLinks=False, useSpotify=True),
        patch.object(spotify.player, "_request", broker),
        patch("matty.client.QDesktopServices.openUrl") as browser,
    ):
        ok()
        wait(lambda: len(calls) >= 2)
        QTest.qWait(120)
        assert calls == [("SpotifyAvailable", []), ("SpotifyLaunch", ["spotify:track:" + track])], calls
        browser.assert_not_called()
    print("PASS one OK routes a compact dark embed to Spotify without sharing markup")

    def request(method, path, callback, *args, **kwargs):
        if path == "/api/v4/files/movie/preview":
            QTimer.singleShot(20, lambda: callback(png(), "", 200, {}))
        elif path == "/api/v4/files/movie":
            QTimer.singleShot(60, lambda: callback(video, "", 200, {}))

    media = QQmlEngine.contextForObject(win).contextProperty("media")
    player = media._player
    prior = win.visibility()
    overlays = []

    def observe():
        if gallery.property("visible") and gallery.property("chrome"):
            overlays.append(player.position)

    gallery.visibleChanged.connect(observe)
    gallery.chromeChanged.connect(observe)
    with patch.object(client.api, "demo", False), patch.object(client.api, "request", request):
        post(
            "Uploaded video",
            files=[
                dict(
                    id="movie",
                    name="post.webm",
                    mime_type="video/webm",
                    size=len(video),
                    has_preview_image=True,
                )
            ],
        )
        ok()
        wait(lambda: player.position > 200 and player.videoSink.videoFrame().isValid())
        assert win.visibility() == QQuickWindow.FullScreen and gallery.property("visible")
        assert gallery.property("movie") and gallery.property("postId") == pid
        assert player.playing and not gallery.property("chrome") and not overlays, overlays
        QTest.keyClick(win, Qt.Key_Back)
        wait(lambda: not gallery.property("visible") and timeline.property("okTarget") == pid)
        QTest.qWait(300)
        assert win.visibility() == prior and not gallery.property("docked")
        assert not player.playing and media.fd is None
    print("PASS uploaded video plays full screen from one OK without overlays and Back stops it")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        os.environ.update(HOME=folder, XDG_CONFIG_HOME=folder, XDG_CACHE_HOME=folder)
        data = movie(folder)
        app = QApplication([])
        sys.exit(_window(app, Config(), "Bigscreen", probe=lambda win, client: check(win, client, data)))
