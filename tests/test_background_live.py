"""Background WHEP lifecycle with local synthetic media only. No audio devices or sockets."""

import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
from PySide6.QtMultimedia import QVideoSink
from PySide6.QtWidgets import QApplication

from matty.whep import Player


class BackgroundLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.plugin = QObject()
        self.plugin.api = SimpleNamespace(allow_webrtc=True)
        self.player = Player(self.plugin)
        self.addCleanup(self.player.stop)

    def until(self, condition, timeout=4):
        deadline = time.monotonic() + timeout
        while not condition():
            self.app.processEvents()
            if time.monotonic() > deadline:
                self.fail(f"Timed out waiting for live playback. {self.player.error}")
            time.sleep(0.01)

    def test_stop_after_qml_released_video_output(self):
        sink = QVideoSink()
        self.player.attach(sink)
        sink.deleteLater()
        QCoreApplication.sendPostedEvents(sink, QEvent.Type.DeferredDelete)
        self.player.stop()
        self.assertIsNone(self.player.sink)

    def test_only_muted_and_hidden_live_session_expires(self):
        p = self.player
        p._open("First", handle="channel")
        p.audio = Mock()
        p.setBackgrounded(True)
        self.assertTrue(p.active)
        self.assertFalse(p.muted or p._idle.isActive())
        p.audio.set_property.assert_not_called()
        p.protectOutput()
        self.assertEqual(p._idle.interval(), 300000)
        self.assertEqual(p._idle.timerType(), Qt.PreciseTimer)
        self.assertTrue(p._idle.isActive())
        deadline = p._idle.timerId()
        # Switching sites behind the locked screen cannot extend the timeout.
        p.setBackgrounded(True)
        p.protectOutput()
        self.assertEqual(p._idle.timerId(), deadline)
        p.setBackgrounded(False)
        self.assertFalse(p._idle.isActive())
        self.assertTrue(p.muted)
        p.setBackgrounded(True)
        p.toggleMute()
        self.assertFalse(p._idle.isActive())
        self.assertTrue(p.active)
        p._idle.setInterval(25)
        p.interrupt()
        self.until(lambda: not p.active)
        self.assertFalse(p._idle.isActive() or p.live or p._ready)
        self.assertTrue(p.muted)

    def test_replacement_failure_and_clips_cancel_background_expiry(self):
        p = self.player
        p.setBackgrounded(True)
        p._open("First", handle="first")
        p.toggleMute()
        self.assertTrue(p._idle.isActive())
        serial = p._open("Second", handle="second")
        self.assertTrue(p._idle.isActive())
        p._failure(serial, "Offline")
        self.assertFalse(p._idle.isActive())
        p._open("Third", handle="third")
        self.assertTrue(p._idle.isActive())
        p._open("Clip", path="/video")
        self.assertFalse(p._idle.isActive())
        p.setBackgrounded(False)
        p.setBackgrounded(True)
        self.assertFalse(p._idle.isActive())
        p._expire_hidden()
        self.assertTrue(p.active and p.muted)
        self.assertEqual(p.title, "Clip")

    def test_disabling_webrtc_stops_even_a_hidden_unmuted_player(self):
        p = self.player
        p._open("Live", handle="channel")
        p.setBackgrounded(True)
        p.Gst = Mock()
        p.pipe = Mock()
        self.plugin.api.allow_webrtc = False
        p._poll()
        self.assertFalse(p.active or p._idle.isActive())
        self.assertIsNone(p.pipe)

    def test_hidden_negotiation_and_repeated_foregrounding_keep_audio_and_resume_video(self):
        try:
            import gi

            gi.require_version("Gst", "1.0")
            from gi.repository import Gst
        except (ValueError, ImportError):
            self.skipTest("GStreamer introspection unavailable")
        Gst.init(None)
        for element in (
            "videotestsrc",
            "vp8enc",
            "rtpvp8pay",
            "rtpvp8depay",
            "vp8dec",
            "decodebin",
            "videoconvert",
            "valve",
            "appsink",
            "audiotestsrc",
            "fakesink",
        ):
            if not Gst.ElementFactory.find(element):
                self.skipTest("Missing local fixture element " + element)
        p = self.player
        p.Gst = Gst
        p.setBackgrounded(True)
        serial = p._open("Live", handle="demo")
        p.pipe = pipe = Gst.Pipeline.new(None)
        p.pc = Mock()
        p.pc.get_property.return_value.value_nick = "connected"
        p.started = time.monotonic()
        # Build the production receive branch on a synthetic WebRTC source pad.
        pad = Gst.Pad.new("test", Gst.PadDirection.SRC)
        pad.set_active(True)
        pad.store_sticky_event(Gst.Event.new_stream_start("local-test"))
        caps = Gst.Caps.from_string(
            "application/x-rtp,media=video,encoding-name=VP8,payload=(int)96,clock-rate=(int)90000"
        )
        pad.store_sticky_event(Gst.Event.new_caps(caps))
        p._incoming(p.pc, pad, serial)
        self.assertFalse(p.error, p.error)
        branch = pad.get_peer()
        pad.unlink(branch)
        pad.set_active(False)
        src = Gst.parse_bin_from_description(
            "videotestsrc is-live=true ! video/x-raw,width=64,height=48,framerate=20/1 ! "
            "vp8enc deadline=1 keyframe-max-dist=10 ! rtpvp8pay pt=96",
            True,
        )
        audio = Gst.parse_bin_from_description(
            "audiotestsrc is-live=true wave=silence ! fakesink name=sound sync=true async=false", False
        )
        pipe.add(src)
        pipe.add(audio)
        self.assertEqual(src.get_static_pad("src").link(branch), Gst.PadLinkReturn.OK)
        sound = audio.get_by_name("sound")
        gate = p._video_gate
        self.assertIsNotNone(gate)
        frames = []

        def observe(*_):
            frames.append(True)
            return Gst.PadProbeReturn.OK

        gate.get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, observe)
        p.attach(Mock())
        p.ticker.start()
        self.assertNotEqual(pipe.set_state(Gst.State.PLAYING), Gst.StateChangeReturn.FAILURE)

        def audio_count():
            return sound.get_property("stats").get_value("rendered")

        for _ in range(2):
            self.until(lambda: gate.get_property("drop"))
            self.assertTrue(p.ready)
            self.assertFalse(p.muted)
            previous = audio_count()
            before = len(frames)
            shown = p.sink.setVideoFrame.call_count
            self.until(lambda: audio_count() >= previous + 12)
            self.assertEqual(len(frames), before)
            self.assertEqual(p.sink.setVideoFrame.call_count, shown)
            p.setBackgrounded(False)
            self.until(lambda: p.sink.setVideoFrame.call_count > shown)
            self.assertFalse(gate.get_property("drop") or p.error)
            self.assertEqual(p.serial, serial)
            self.assertTrue(p.sink.setVideoFrame.call_args.args[0].isValid())
            p.setBackgrounded(True)
        self.assertTrue(pipe.send_event(Gst.Event.new_eos()))
        self.until(lambda: p.error)
        self.assertIsNone(p.pipe)
