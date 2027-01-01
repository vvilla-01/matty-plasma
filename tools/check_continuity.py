#!/usr/bin/env python3
"""Exercise the real window, player and decoder against two local Mattermost servers."""

import json
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

os.environ.update(
    QT_QPA_PLATFORM="offscreen",
    QT_QUICK_BACKEND="software",
    QT_FORCE_STDERR_LOGGING="1",
    DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent",
    PULSE_SERVER="unix:/nonexistent",
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from PySide6.QtCore import QEventLoop, QObject, QPointF, Qt, QTimer, qInstallMessageHandler
from PySide6.QtGui import QColor
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_session import Mattermost

from matty.__main__ import main
from matty.plugin import BASE

original = QApplication.exec
errors = []
tv = "--bigscreen" in sys.argv


def log(kind, context, message):
    if ".qml:" in message or "polish()" in message:
        print(message, file=sys.stderr)
        errors.append(message)


def sample(path):
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x90:rate=12",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=450:sample_rate=48000",
            "-af",
            "volume=5",
            "-c:a",
            "libopus",
            "-t",
            "25",
            "-c:v",
            "libvpx-vp9",
            "-deadline",
            "realtime",
            "-cpu-used",
            "8",
            "-threads",
            "2",
            "-movflags",
            "+faststart",
            path,
        ],
        check=True,
        timeout=30,
    )
    return path.read_bytes()


def picture(color, size="160x90", kind="mjpeg"):
    """A JPEG, or a GIF of two frames, in one color."""
    source = f"color={color}:size={size}:rate=5"
    command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source]
    command += ["-frames:v", "2" if kind == "gif" else "1", "-f", kind, "-"]
    return subprocess.run(command, check=True, timeout=30, capture_output=True).stdout


class Site(Mattermost):
    def __init__(self, name, clip, color):
        super().__init__()
        self.token = name + "-test-session"
        self.name = name
        self.clip = clip
        self.color = color
        self.thumb, self.cover = picture(color), picture(color, kind="gif")
        self.overrides["POST", "/channels/members/me/view"] = (200, {})
        for uid in ("otto", "iris"):
            self.overrides["GET", f"/users/{uid}/image"] = (404, {})

    def _dispatch(self, method, path, body, headers):
        if headers.get("authorization") != "Bearer " + self.token:
            self.errors.append("Mismatched server credentials")
            return 401, {}
        if path == BASE + "/access":
            return 200, dict(name=self.name, access="linked", contract=4, configured=True, version="4.7.0")
        if path == BASE + "/streams":
            return 200, {
                "configured": True,
                "streams": [dict(handle="local", title=self.name, thumbnailVersion="1")],
            }
        if path == BASE + "/release":
            return 404, {}
        if path == BASE + "/accounts":
            return 200, {}
        if path == BASE + "/clips":
            return 200, {"clips": [dict(id="same", title=self.name + " clip", leadMs=2300, thumb="1")]}
        if path == BASE + "/clips/thumb":
            return 200, self.thumb
        if path == BASE + "/channel/thumbnail":
            return 200, self.cover
        if path in (BASE + "/clips/video", "/files/movie"):
            return 200, self.clip
        return super()._dispatch(method, path, body, headers)


def run(*_):
    window = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))
    context = QQmlEngine.contextForObject(window)
    client = context.contextProperty("client")
    media = context.contextProperty("media")
    clip = sample(Path(os.environ["XDG_CACHE_HOME"]) / "fixture.mp4")
    a, b = Site("Alpha", clip, "red"), Site("Beta", clip, "blue")

    def qml(code):
        e = QQmlExpression(context, window, code)
        value, _ = e.evaluate()
        assert not e.hasError(), e.error().toString()
        return value

    def wait(check):
        # Run the normal Qt dispatcher while the FFmpeg audio thread finishes.
        # Blocking waits in PySide can hold Python's lock across end-of-media.
        loop = QEventLoop()
        for _ in range(220):
            QTimer.singleShot(20, loop.quit)
            loop.exec()
            if check():
                return
        raise AssertionError(
            (
                client.site,
                client.error,
                client.playback.title,
                client.playback.error,
                client.playback.position,
                window.activeFocusItem(),
                a.errors,
                b.errors,
            )
        )

    def ready(server):
        wait(
            lambda: (
                client.site == server.url
                and client.online
                and client.posts
                and client.plugin.enabled
                and not client.api.replies
            )
        )
        assert qml("plugin.name") == server.name
        assert context.contextProperty("voice") is client.voice

    def painted(name):
        """The color a visible item has on screen, away from the badges on top of it."""
        rows = [window.contentItem()]
        while rows:
            item = rows.pop()
            if item.objectName() == name and item.isVisible():
                at = item.mapToScene(QPointF(item.width() / 6, item.height() / 3))
                return window.grabWindow().pixelColor(at.toPoint())
            rows += item.childItems()

    def pictures(server):
        qml("ui.showPlugin()")
        want = QColor(server.color)
        for section in (0, 1):
            client.plugin.selectSection(section)
            wait(
                lambda: (
                    (color := painted("pluginPicture0"))
                    and all(abs(x - y) < 12 for x, y in zip(color.getRgb(), want.getRgb(), strict=True))
                )
            )
        qml("ui.back()")
        qml("ui.showNav=false")
        wait(lambda: qml("chat.visible"))

    def execute():
        try:
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1280, 720)
            window.requestActivate()
            QTest.qWait(170)
            for server in (b, a):
                client.saveServer(server.name, server.url, "")
                client.login(server.url, "token", "", server.token, "")
                ready(server)
            for server in (a, b, a):
                client.activateServer(server.url)
                ready(server)
                pictures(server)
            print("PASS stream and clip pictures of each server")
            qml("chat.append('draft on Alpha')")
            owner = client.plugin
            owner.selectSection(1)
            wait(lambda: owner.clips)
            owner.playClip("same")
            player = owner.player
            assert client.playback is player and player.active
            routes = context.contextProperty("audioRoutes")
            assert qml("ui.audioActive") and routes.devices
            routes.protect()
            assert player.muted
            # Switch synchronously before the loopback download can complete.
            client.activateServer(b.url)
            ready(b)
            wait(lambda: player.position > 100 and player.sink and player.sink.videoFrame().isValid())
            assert qml("playback.player === client.playback && playback.expanded")
            assert player.media.position - player.position == 2300
            assert client.playbackSite == a.url and player.title == "Alpha clip"
            assert player.media.muted and not client.playback.protectOutput()
            assert client.settings["normalizeMedia"]
            wait(lambda: 0 < player.media.volume < 0.75)
            client.setting("normalizeMedia", False)
            assert player.media.volume == 1 and player.media.muted
            client.setting("normalizeMedia", True)
            wait(lambda: 0 < player.media.volume < 0.75)
            assert player.media.muted
            player.toggleMute()
            assert not player.media.muted
            sink, decoder, serial = player.sink, player.media, player.serial
            start = player.position
            client.chooseServers()
            wait(lambda: player.position > start + 200)
            assert not client.signedIn and qml("playback.visible")
            client.returnToPlayback()
            ready(a)
            wait(lambda: qml("ui.showingPlugin && plugin.section===1"))
            assert client.plugin is owner and player.media is decoder and player.sink is sink
            assert client.currentDraft() == "draft on Alpha" and qml("chat.visible") is False
            qml("ui.back()")
            QTest.qWait(120)
            if qml("ui.narrow"):
                # Back from the TV panel focuses the channel list.
                assert qml("ui.showNav && !ui.showingPlugin")
                qml("ui.showNav=false")
            wait(lambda: qml("chat.visible"))
            assert window.findChild(QObject, "composer").property("text") == "draft on Alpha"
            assert client.playback.protectOutput() and player.media.muted
            player.togglePause()
            wait(lambda: player.paused)
            at = player.position
            client.activateServer(b.url)
            ready(b)
            QTest.qWait(280)
            assert (
                player.serial == serial
                and player.muted
                and player.paused
                and abs(player.position - at) < 100
            )
            player.togglePause()
            wait(lambda: player.position > at + 150)
            print(
                "PASS clip in flight, same decoder and video sink, Setup, return to source, mute and pause"
            )
            client.plugin.selectSection(1)
            wait(lambda: client.plugin.clips)
            client.plugin.playClip("same")
            wait(lambda: client.playback.title == "Beta clip" and client.playback.position > 50)
            assert not player.active and client.playbackSite == b.url
            qml("playback.minimize()")
            assert qml("playback.expanded && ui.activeFocusItem.objectName==='playbackSurface'")
            p = client.playback
            if tv:
                QTest.keyClick(window, Qt.Key_Menu)
            else:
                QTest.keyClick(window, Qt.Key_S, Qt.ControlModifier | Qt.ShiftModifier)
            wait(lambda: qml("sidebar.menuOpen && playback.expanded"))
            QTest.keyClick(window, Qt.Key_Escape)
            wait(lambda: not qml("sidebar.menuOpen"))
            assert window.activeFocusItem().objectName() == "playbackSurface"
            QTest.keyClick(window, Qt.Key_Down)
            assert window.activeFocusItem().objectName() == "playbackPause"
            QTest.keyClick(window, Qt.Key_Up)
            if not tv:
                # A card has its bar between the picture and the buttons.
                assert window.activeFocusItem().objectName() == "clipSeek"
                QTest.keyClick(window, Qt.Key_Up)
            assert window.activeFocusItem().objectName() == "playbackSurface"
            p.seek(p.duration - 350)
            wait(lambda: p.ended)
            assert window.findChild(QObject, "clipEndPrompt").property("text") == "Replay"
            QTest.keyClick(window, Qt.Key_Select)
            wait(lambda: not p.ended and 0 < p.position < 3000)
            assert p.media.position - p.position == 2300
            QTest.keyClick(window, Qt.Key_Back)
            wait(lambda: not p.active and not qml("playback.visible || playback.expanded"))
            assert p.replayId == "same" and not owner.player.replayId
            assert p.media is p.sink is None
            print("PASS uncluttered clip, trim offset, replay, Back, server isolation and cleanup")
            # Start a live session without a WebRTC peer, then switch away
            # while full screen. Same handles on both servers are intentional.
            p._open("Beta live", handle="local")
            if not tv:
                wait(lambda: qml("playback.open && !playback.expanded"))
                qml("playback.expand()")
            wait(lambda: qml("playback.expanded"))
            sink = p.sink
            client.activateServer(a.url)
            ready(a)
            assert p.active and p.sink is sink and client.playbackSite == b.url
            assert qml("playback.visible && !playback.expanded && !ui.activityOrigin")
            qml("ui.showPlugin()")
            client.plugin.selectSection(0)
            wait(lambda: window.activeFocusItem().objectName() == "pluginTab0")
            QTest.keyClick(window, Qt.Key_J, Qt.ControlModifier)
            wait(lambda: window.activeFocusItem().objectName() == "playbackResize")
            QTest.keyClick(window, Qt.Key_Down)
            assert window.activeFocusItem().objectName() == "pluginTab0"
            QTest.keyClick(window, Qt.Key_J, Qt.ControlModifier)
            QTest.keyClick(window, Qt.Key_Select)
            wait(lambda: qml("playback.expanded"))
            if tv:
                QTest.keyClick(window, Qt.Key_Menu)
                wait(lambda: qml("sidebar.menuOpen && !playback.expanded"))
                QTest.keyClick(window, Qt.Key_Escape)
                wait(lambda: not qml("sidebar.menuOpen"))
                assert window.activeFocusItem().objectName() == "pluginTab0"
                QTest.keyClick(window, Qt.Key_J, Qt.ControlModifier)
                QTest.keyClick(window, Qt.Key_Select)
                wait(lambda: qml("playback.expanded"))
            p.stop()
            wait(lambda: not qml("playback.expanded || playback.visible || ui.popupFocused"))
            assert window.activeFocusItem().objectName() == "pluginTab0"
            QTest.keyClick(window, Qt.Key_Right)
            assert window.activeFocusItem().objectName() == "pluginTab1"
            qml("ui.back()")
            qml("ui.showNav=false")
            wait(lambda: qml("chat.visible"))
            print("PASS live docking on server switch and focus after background owner stops")
            qml(
                'chat.viewer.present([{id:"movie",name:"Clip",size:0,video:true},{id:"other",name:"Private"}],0,"hello")'
            )
            assert qml("ui.audioActive") and routes.devices
            routes.protect()
            assert qml("chat.viewer.audio.muted")
            client.activateServer(b.url)
            ready(b)
            wait(lambda: qml("chat.viewer.docked && chat.viewer.moviePlayer.position>150"))
            assert qml(
                "chat.viewer.files.length===1 && !chat.viewer.ownWorkspace && attachmentPlayback.visible"
            )
            assert window.findChild(QObject, "attachmentTitle").property("text").endswith(" · Video")
            assert qml("chat.viewer.audio.muted && !chat.viewer.protectOutput()")
            wait(lambda: qml("chat.viewer.audio.volume < 0.75"))
            client.setting("normalizeMedia", False)
            assert qml("chat.viewer.audio.muted && chat.viewer.audio.volume === 1")
            client.setting("normalizeMedia", True)
            wait(lambda: qml("chat.viewer.audio.volume < 0.75 && chat.viewer.audio.muted"))
            print("PASS normalized background clip and gallery audio across sites, toggle and mute")
            qml("attachmentPlayback.focusControls()")
            QTest.keyClick(window, Qt.Key_Left)
            assert window.activeFocusItem().objectName() == "attachmentMute"
            QTest.keyClick(window, Qt.Key_Select)
            assert not qml("chat.viewer.audio.muted")
            assert qml("ui.audioActive") and routes.devices
            routes.protect()
            assert qml("chat.viewer.audio.muted")
            fd = media.fd
            at = qml("chat.viewer.moviePlayer.position")
            qml("chat.viewer.restore()")
            wait(lambda: qml("chat.viewer.visible && chat.viewer.moviePlayer.position") > at + 100)
            assert qml("chat.viewer.audio.muted")
            if tv:
                for _ in range(10):
                    if window.activeFocusItem().objectName() == "galleryMute":
                        break
                    QTest.keyClick(window, Qt.Key_Down)
                assert window.activeFocusItem().objectName() == "galleryMute"
                QTest.keyClick(window, Qt.Key_Select)
                assert not qml("chat.viewer.audio.muted")
            print("PASS headset loss during clip and attachment loading, docking and remote unmute")
            if tv:
                QTest.keyClick(window, Qt.Key_Menu)
            else:
                QTest.keyClick(window, Qt.Key_S, Qt.ControlModifier | Qt.ShiftModifier)
            wait(lambda: qml("sidebar.menuOpen && chat.viewer.docked"))
            QTest.keyClick(window, Qt.Key_Escape)
            wait(lambda: not qml("sidebar.menuOpen"))
            client.activateServer(a.url)
            ready(a)
            assert (
                media.fd == fd and qml("chat.viewer.ownWorkspace && chat.viewer.moviePlayer.position") > at
            )
            client.activateServer(b.url)
            ready(b)
            qml("ui.focusActivity()")
            assert window.activeFocusItem().objectName() == "attachmentExpand"
            client.signOutServer(a.url)
            wait(lambda: media.fd is None and not qml("chat.viewer.movie"))
            assert not qml("ui.focusInActivity") and window.activeFocusItem().isVisible()
            assert client.site == b.url and client.online
            for server in (a, b):
                assert len(server.sockets) == 1 and not server.errors, server.errors
                assert sum(r[1] == BASE + "/clips/video" for r in server.calls) == 1
                assert sum(r[1] == "/files/movie" for r in server.calls) == int(server is a)
            print(
                "PASS explicit replacement, colliding IDs, attachment in flight, docking, owner logout and isolation"
            )
        except Exception as exc:
            traceback.print_exc()
            errors.append(exc)
        finally:
            client.disconnectServer()
            a.close()
            b.close()
            QApplication.quit()

    QTimer.singleShot(230, execute)
    return original()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = temp
        Path(temp, "matty-plasma").mkdir()
        Path(temp, "matty-plasma/settings.json").write_text(
            json.dumps({"settings": {"remember": False, "autoConnect": False}})
        )
        qInstallMessageHandler(log)
        QApplication.exec = run
        result = main()
        sys.exit(result or int(bool(errors)))
