#!/usr/bin/env python3
"""Opt-in local WebRTC loopback. Run on a development machine with working audio."""

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from check_mumble import Workspace, workspace
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QVideoSink
from PySide6.QtTest import QTest

from matty.live_worker import load
from matty.plugin import BASE


class LiveSite(Workspace):
    def _dispatch(self, method, path, body, headers):
        if path == BASE + "/whep":
            try:
                assert headers.get("authorization") == "Bearer " + self.token
                return 200, self.answer(body, headers.get("x-stream-handle"))
            except Exception as exc:
                self.errors.append(str(exc))
                return 400, {"message": "Invalid offer"}
        if path == BASE + "/streams":
            return 200, {"configured": True, "streams": [{"handle": "test", "title": "Test pattern"}]}
        return super()._dispatch(method, path, body, headers)


def main():
    app = QGuiApplication([])
    Gst, rtc, sdp, _ = load(
        extra=(
            "audiotestsrc",
            "videotestsrc",
            "videoconvertscale",
            "volume",
            "level",
            "autodetect",
            "pulseaudio",
            "rawparse",
        )
    )
    from gi.repository import GObject

    Gst.ElementFactory.make("webrtcbin")
    ice = GObject.new(GObject.type_from_name("GstWebRTCNice"), name="remoteIce")
    ice.set_property("ice-tcp", False)
    ice.get_property("agent").set_property("upnp", False)
    server = Gst.ElementFactory.make_with_properties("webrtcbin", ["ice-agent"], [ice])
    server.set_property("bundle-policy", rtc.WebRTCBundlePolicy.MAX_BUNDLE)
    pipe = Gst.Pipeline.new(None)
    pipe.add(server)
    for src in (
        "audiotestsrc volume=0 is-live=true ! audioconvert ! audioresample ! "
        "audio/x-raw,channels=2,rate=48000 ! opusenc ! "
        "rtpopuspay pt=111 ! application/x-rtp,media=audio,encoding-name=OPUS,payload=(int)111,"
        "clock-rate=(int)48000 ! queue",
        "videotestsrc is-live=true ! video/x-raw,width=320,height=180,framerate=12/1 ! "
        "vp8enc deadline=1 keyframe-max-dist=10 ! rtpvp8pay pt=96 ! "
        "application/x-rtp,media=video,encoding-name=VP8,payload=(int)96,clock-rate=(int)90000 ! queue",
    ):
        branch = Gst.parse_bin_from_description(src, True)
        pipe.add(branch)
        branch.link(server)
    pipe.set_state(Gst.State.PLAYING)
    alpha, beta = LiveSite(), LiveSite()
    beta.token = "other-local-session"
    client = workspace()
    client.setting("allowWebRTC", True)
    for site in (beta, alpha):
        client.login(site.url, "token", "", site.token, "")
        for _ in range(250):
            QTest.qWait(15)
            if client.online and client.posts and client.plugin.streams:
                break
        assert client.online and client.posts and client.plugin.streams
    plugin = client.plugin
    count = 0
    sink = QVideoSink()

    def frame(video):
        nonlocal count
        if video.isValid() and video.width() == 320 and video.height() == 180:
            count += 1
            if count == 5:
                client.activateServer(alpha.url)
            elif count == 10:
                client.chooseServers()
            elif count == 15:
                client.activateServer(beta.url)
            elif count == 20:
                app.quit()

    def offer(body, handle):
        assert client.site == beta.url and plugin.api.base == alpha.url
        assert handle == "test"
        assert plugin.player.peer.process.poll() is None
        assert b"a=candidate:" not in body  # Broadcast Box receives a candidate-free offer.
        assert body.count(b"a=recvonly") == 2
        assert body.count(b"m=video") == body.count(b"m=audio") == 1
        msg = sdp.SDPMessage.new_from_text(body.decode())[1]
        remote = rtc.WebRTCSessionDescription.new(rtc.WebRTCSDPType.OFFER, msg)
        promise = Gst.Promise.new()
        server.emit("set-remote-description", remote, promise)
        promise.wait()
        promise = Gst.Promise.new()
        server.emit("create-answer", None, promise)
        promise.wait()
        reply = promise.get_reply()
        answer = reply.get_value("answer")
        promise = Gst.Promise.new()
        server.emit("set-local-description", answer, promise)
        promise.wait()

        QTest.qWait(1000)
        local = server.get_property("local-description")
        return local.sdp.as_text().encode()

    try:
        sink.videoFrameChanged.connect(frame)
        alpha.answer = offer
        plugin.player.opening.connect(lambda: plugin.player.attach(sink))
        plugin.watch("test")
        assert plugin.player.protectOutput()
        peer = plugin.player.peer
        client.activateServer(beta.url)
        QTimer.singleShot(12000, app.quit)
        app.exec()
        if count < 20:
            raise RuntimeError(plugin.player.error or "Timed out waiting for VP8 frames")
        assert client.site == beta.url and client.playbackSite == alpha.url
        assert client.playback.peer is peer and client.playback.sink is sink
        assert client.playback.audio is not None, "Missing stereo Opus audio branch"
        assert client.playback.audio.get_property("mute")
        client.playback.toggleMute()
        assert not client.playback.audio.get_property("mute")
        assert client.playback.protectOutput() and not client.playback.protectOutput()
        assert client.playback.audio.get_property("mute") and client.playback.peer is peer
        print("PASS live stream muted before negotiation and after switching servers")
        assert not alpha.errors and not beta.errors, (alpha.errors, beta.errors)
        assert [sum(call[1] == BASE + "/whep" for call in site.calls) for site in (alpha, beta)] == [1, 0]
        client.setting("allowWebRTC", False)
        assert not plugin.player.active and plugin.player.pipe is None and plugin.player.peer is None
        assert peer.process.wait(2) is not None
        print(
            f"PASS {count} VP8 frames with silent Opus, one owner-authenticated offer and one pipeline through four switches, privacy override"
        )
    finally:
        client.disconnectServer()
        alpha.close()
        beta.close()
        pipe.set_state(Gst.State.NULL)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = temp
        main()
