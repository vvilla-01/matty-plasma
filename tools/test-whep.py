#!/usr/bin/env python3
"""Opt-in local WebRTC loopback. Run on a development machine with working audio."""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QVideoSink

from matty.plugin import Plugin
from matty.whep import _gst


class LocalSite:
    allow_webrtc = True
    my_id = "leo"


def main():
    app = QGuiApplication([])
    Gst, rtc, sdp = _gst()
    from gi.repository import GObject

    Gst.ElementFactory.make("webrtcbin")
    ice = GObject.new(GObject.type_from_name("GstWebRTCNice"), name="remoteIce")
    ice.get_property("agent").set_property("upnp", False)
    server = Gst.ElementFactory.make_with_properties("webrtcbin", ["ice-agent"], [ice])
    server.set_property("bundle-policy", rtc.WebRTCBundlePolicy.MAX_BUNDLE)
    pipe = Gst.Pipeline.new(None)
    pipe.add(server)
    for src in (
        "audiotestsrc volume=0 is-live=true ! audioconvert ! audioresample ! opusenc ! "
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
    plugin = Plugin(LocalSite())
    count = 0
    sink = QVideoSink()

    def frame(video):
        nonlocal count
        if video.isValid() and video.width() == 320 and video.height() == 180:
            count += 1
            if count == 5:
                app.quit()

    def offer(body, handle, callback):
        plugin.player.attach(sink)
        assert handle == "test"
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

        def ready():
            local = server.get_property("local-description")
            callback(local.sdp.as_text().encode(), "", 200, {})

        QTimer.singleShot(1000, ready)

    try:
        sink.videoFrameChanged.connect(frame)
        plugin.offer = offer
        plugin.player.watch("Test pattern", "test")
        QTimer.singleShot(12000, app.quit)
        app.exec()
        if count < 5:
            raise RuntimeError(plugin.player.error or "Timed out waiting for VP8 frames")
        print(f"Received {count} local 320×180 VP8 frames with silent Opus audio.")
    finally:
        plugin.reset()
        pipe.set_state(Gst.State.NULL)


if __name__ == "__main__":
    main()
