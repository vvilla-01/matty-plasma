"""Background WHEP lifecycle with local synthetic media only. No audio devices or sockets."""

import os
import subprocess
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
from PySide6.QtMultimedia import QVideoFrameFormat, QVideoSink
from PySide6.QtWidgets import QApplication

from matty import live_worker
from matty.live import LivePeer, live_format, live_output, picture, sound, video_format
from matty.whep import Player, _sound_counters


class InThread:
    """Stands in for the helper process, with the same descriptors and the real helper code."""

    def __init__(self, case, Gst, caps):
        self.case, self.Gst, self.caps = case, Gst, caps

    def __call__(self, command, *, stdin, stdout, **_):
        from gi.repository import GstVideo

        self.link = stdin.dup()
        self.output = os.dup(stdout)
        self.live = live = live_worker.Live(self.link, (self.Gst, Mock(), Mock(), GstVideo))
        live.pipe = self.Gst.Pipeline.new(None)
        live.pc = Mock()
        live.pc.get_property.return_value.value_nick = "connected"
        self.branch = self.case.receive(self.Gst, live, self.caps)
        self.thread = threading.Thread(target=live.run, daemon=True)
        return self

    def wait(self, timeout=None):
        self.thread.join(timeout)
        if self.thread.is_alive():
            raise subprocess.TimeoutExpired("helper", timeout)
        self.link.close()
        return 0

    def kill(self):
        self.live.stopped.set()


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

    def test_dictation_leaves_the_own_mute_choice_alone(self):
        p = self.player
        p._open("First", handle="channel")
        p.audio = audio = Mock()
        changed = Mock()
        p.changed.connect(changed)
        p.hush(True)
        audio.set_property.assert_called_once_with("mute", True)
        self.assertFalse(p.muted)
        # The headphones are unplugged in the meantime.
        self.assertTrue(p.protectOutput())
        p.hush(False)
        audio.set_property.assert_called_with("mute", True)
        p.toggleMute()
        audio.set_property.assert_called_with("mute", False)
        self.assertEqual(changed.call_count, 2)
        p.hush(True)
        p.toggleMute()
        p.toggleMute()
        audio.set_property.assert_called_with("mute", True)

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
        p.peer = peer = Mock()
        self.plugin.api.allow_webrtc = False
        p._poll()
        self.assertFalse(p.active or p._idle.isActive())
        self.assertIsNone(p.pipe or p.peer)
        peer.close.assert_called_once_with()

    def test_dynamic_sinks_redistribute_latency_once_per_batch(self):
        kind = SimpleNamespace(ERROR=1, EOS=2, ELEMENT=4, LATENCY=8, ASYNC_DONE=16)
        latency = SimpleNamespace(type=kind.LATENCY)

        def gst():
            gst = Mock(MessageType=kind, MSECOND=1_000_000)
            gst.Query.new_latency.return_value.parse_latency.return_value = (True, 210_000_000, 0)
            return gst

        with self.subTest("application"):
            p = self.player
            p._open("Live", handle="channel")
            p.Gst, p.pipe, p.peer = gst(), Mock(), Mock()
            p.started = time.monotonic()
            pop = p.pipe.get_bus.return_value.pop_filtered
            pop.side_effect = [latency, latency, None, None]
            p._poll()
            p._poll()
            self.assertTrue(pop.call_args.args[0] & kind.LATENCY)
            p.pipe.recalculate_latency.assert_called_once_with()
            # Pictures wait for the sound server's own buffer.
            p.peer.tell.assert_called_once_with("delay", ms=210)
        with self.subTest("helper"):
            live = live_worker.Live(Mock(), (gst(), Mock(), Mock(), Mock()))
            live.pipe, live.pc = Mock(), Mock()
            live.pc.get_property.return_value.value_nick = "connected"
            pop = live.pipe.get_bus.return_value.pop_filtered
            pop.side_effect = [latency, latency, None, None]
            live.bus()
            live.bus()
            live.pipe.recalculate_latency.assert_called_once_with()

    def test_queued_picture_cannot_cross_a_live_session_change(self):
        p = self.player
        old = p._open("First", handle="channel")
        p._picture_ready.emit(old)
        serial = p._open("Second", handle="other")
        p.peer = Mock()
        p.attach(Mock())
        p._latest = frame = object()
        self.app.processEvents()
        self.assertIs(p._latest, frame)
        p.sink.setVideoFrame.assert_not_called()
        p._picture_ready.emit(serial)
        self.app.processEvents()
        p.sink.setVideoFrame.assert_called_once_with(frame)
        self.assertIsNone(p._latest)

    def gst(self, *elements):
        try:
            import gi

            gi.require_version("Gst", "1.0")
            gi.require_version("GstVideo", "1.0")
            from gi.repository import Gst
        except (ValueError, ImportError):
            self.skipTest("GStreamer introspection unavailable")
        Gst.init(None)
        for element in elements:
            if not Gst.ElementFactory.find(element):
                self.skipTest("Missing local fixture element " + element)
        return Gst

    def test_padded_live_i420_survives_sample_release_with_correct_colors(self):
        Gst = self.gst("videotestsrc", "appsink")
        from gi.repository import GstVideo

        pipe = Gst.parse_launch(
            "videotestsrc num-buffers=1 pattern=red ! "
            "video/x-raw,format=I420,width=162,height=94,colorimetry=bt709 ! "
            "appsink name=screen sync=false wait-on-eos=false"
        )
        try:
            pipe.set_state(Gst.State.PLAYING)
            sample = pipe.get_by_name("screen").emit("try-pull-sample", 2 * Gst.SECOND)
            self.assertIsNotNone(sample)
            info = GstVideo.VideoInfo.new_from_caps(sample.get_caps())
            self.assertGreater(info.stride[0], info.width)
            told = []
            pictures = live_worker.Pictures(lambda message, fd=None: told.append(message))
            pictures.put(sample, GstVideo, threading.Event())
            del sample
        finally:
            pipe.set_state(Gst.State.NULL)
        layout, shown = told
        self.assertEqual(shown, {"op": "frame", "slot": 0})
        with memoryview(pictures.map) as pixels:
            frame = picture(video_format(live_format(layout)), pixels[: pictures.size])
        self.assertEqual(frame.pixelFormat(), QVideoFrameFormat.PixelFormat.Format_YUV420P)
        self.assertEqual(frame.surfaceFormat().colorSpace(), QVideoFrameFormat.ColorSpace.ColorSpace_BT709)
        image = frame.toImage()
        self.assertEqual((image.width(), image.height()), (162, 94))
        for x, y in ((0, 0), (111, 32), (161, 93)):
            color = image.pixelColor(x, y)
            self.assertGreater(color.red(), 220)
            self.assertLess(max(color.blue(), color.green()), 35)

    def receive(self, Gst, live, caps):
        """Build the production receive branch on a synthetic WebRTC source pad."""
        pad = Gst.Pad.new("test", Gst.PadDirection.SRC)
        pad.set_active(True)
        pad.store_sticky_event(Gst.Event.new_stream_start("local-test"))
        pad.store_sticky_event(Gst.Event.new_caps(Gst.Caps.from_string(caps)))
        live.incoming(live.pc, pad)
        self.assertFalse(live.failed)
        branch = pad.get_peer()
        pad.unlink(branch)
        pad.set_active(False)
        return branch

    def play(self, Gst, caps):
        """Start the player on a helper that receives only the given media."""
        worker = InThread(self, Gst, caps)
        p = self.player
        p.Gst = Gst
        serial = p._open("Live", handle="demo")
        with patch("matty.live.subprocess.Popen", worker):
            p._start_peer(serial)
        self.assertIsInstance(p.peer, LivePeer)
        self.addCleanup(worker.live.stop)
        return worker

    def test_relay_reports_slew_without_disabling_drift_tracking(self):
        Gst = self.gst("rtpbin", "pulsesink", "fakesink")
        peer = Gst.Bin.new(None)
        rtp = Gst.ElementFactory.make("rtpbin", "rtpbin")
        peer.add(rtp)
        live_worker.smooth_reports(peer)
        self.assertEqual(rtp.get_property("ts-offset-smoothing-factor"), 8)
        self.assertEqual(rtp.get_property("min-ts-offset"), 12_000_000)
        self.assertEqual(rtp.get_property("max-ts-offset-adjustment"), 50_000)
        self.assertEqual(rtp.get_property("buffer-mode").value_nick, "slave")
        self.assertEqual(rtp.get_property("rtcp-sync").value_nick, "always")
        output = Gst.Bin.new(None)
        output.connect("element-added", live_output)
        pulse = Gst.ElementFactory.make("pulsesink")
        output.add(pulse)  # NULL state, no connection to a sound device.
        self.assertEqual(pulse.get_property("slave-method").value_nick, "none")
        self.assertTrue(pulse.get_property("sync"))
        output.add(Gst.ElementFactory.make("fakesink"))

    def test_timing_is_opt_in_and_does_not_log_stream_names(self):
        Gst = self.gst("audiorate", "queue", "rtpjitterbuffer")
        self.assertIsNone(self.player._timing)
        self.app.setProperty("mattyLiveTiming", True)
        try:
            player = Player(self.plugin)
        finally:
            self.app.setProperty("mattyLiveTiming", False)
        self.addCleanup(player.stop)
        player.Gst = Gst
        player.pipe = Gst.parse_launch("queue name=pcm ! audiorate name=private")
        player.started = time.monotonic()
        player.handle = "private-handle"
        helper = Gst.parse_launch("queue name=pcm ! audiorate name=private rtpjitterbuffer name=secret")
        counters = live_worker.timing_counters(helper, Gst)
        self.assertIn("samples_drop", counters)
        self.assertIn("rtpjitterbuffer_num-lost", counters)
        self.assertIn("output_drop", _sound_counters(player.pipe, Gst))
        self.assertTrue(all(type(v) is int for v in counters.values()))
        with patch("builtins.print") as output:
            player._print_timing(counters)
            self.assertNotIn("private", str(output.call_args))
            self.assertNotIn("secret", str(output.call_args))
            self.assertIn("samples_add=0", output.call_args.args)
            self.assertIn("output_add=0", output.call_args.args)
            player._timing.start()
            output.side_effect = BrokenPipeError()
            player._print_timing(counters)
            self.assertFalse(player._timing.isActive())

    def test_forwarding_variation_cannot_move_the_music_beat(self):
        Gst = self.gst("appsrc", "appsink", "audiorate", "opusdec", "rtpopusdepay")
        live = live_worker.Live(Mock(), (Gst, Mock(), Mock(), Mock()))
        live.pipe, live.pc = Gst.Pipeline.new(None), Mock()
        with patch("matty.live_worker._SOUND", "fakesink"):
            self.receive(
                Gst,
                live,
                "application/x-rtp,media=audio,encoding-name=OPUS,payload=(int)111,clock-rate=(int)48000",
            )
        # Isolate the installed PCM stage and feed the same continuous tone
        # timeline under alternating early/late sender clock corrections.
        pace = live.pipe.get_by_name("pace")
        pace.get_parent().remove(pace)
        pipe = Gst.Pipeline.new(None)
        src, sink = Gst.ElementFactory.make("appsrc"), Gst.ElementFactory.make("appsink")
        for element in (src, pace, sink):
            pipe.add(element)
        src.set_property("format", Gst.Format.TIME)
        src.set_property(
            "caps",
            Gst.Caps.from_string("audio/x-raw,format=S16LE,channels=2,rate=48000,layout=interleaved"),
        )
        sink.set_property("sync", False)
        self.assertTrue(src.link(pace) and pace.link(sink))
        origin = 7 * Gst.SECOND
        try:
            pipe.set_state(Gst.State.PLAYING)
            for i, jitter in enumerate((0, 7, 10, 4, -6, -12, -9, 0) * 5):
                samples = bytes([i]) * (960 * 4)
                packet = Gst.Buffer.new_wrapped(samples)
                packet.pts = origin + (20 * i + jitter) * Gst.MSECOND
                packet.duration = 20 * Gst.MSECOND
                packet.set_flags(Gst.BufferFlags.RESYNC)
                self.assertEqual(src.emit("push-buffer", packet), Gst.FlowReturn.OK)
                frame = sink.emit("try-pull-sample", Gst.SECOND).get_buffer()
                self.assertEqual(frame.pts, origin + 20 * i * Gst.MSECOND)
                self.assertEqual(frame.extract_dup(0, frame.get_size()), samples)
            self.assertEqual((pace.get_property("add"), pace.get_property("drop")), (0, 0))
        finally:
            pipe.set_state(Gst.State.NULL)

    def test_clocked_opus_continues_during_a_slow_gui_update(self):
        Gst = self.gst("audiotestsrc", "opusenc", "rtpopuspay", "rtpopusdepay", "opusdec", "fakesink")
        p = self.player
        worker = self.play(
            Gst, "application/x-rtp,media=audio,encoding-name=OPUS,payload=(int)111,clock-rate=(int)48000"
        )
        pipe = worker.live.pipe
        source = Gst.parse_bin_from_description(
            "audiotestsrc is-live=true wave=silence ! audio/x-raw,rate=48000,channels=2 ! "
            "opusenc inband-fec=true packet-loss-percentage=5 ! rtpopuspay pt=111",
            True,
        )
        pipe.add(source)
        self.assertEqual(source.get_static_pad("src").link(worker.branch), Gst.PadLinkReturn.OK)
        decoder = pipe.get_by_name("speech")
        self.assertTrue(decoder.get_property("plc") and decoder.get_property("use-inband-fec"))
        self.assertEqual(int(pipe.get_by_name("pcm").get_property("leaky")), 0)
        pipe.get_by_name("output").set_property("fd", worker.output)
        self.assertNotEqual(pipe.set_state(Gst.State.PLAYING), Gst.StateChangeReturn.FAILURE)
        worker.thread.start()

        def output(Gst, fd):
            return sound(Gst, fd, "fakesink name=sound sync=true async=false")

        with patch("matty.whep.sound", output):
            self.until(lambda: p.ready and p.pipe)
        self.assertEqual(int(p.pipe.get_by_name("pcm").get_property("leaky")), 0)
        sink = p.pipe.get_by_name("sound")

        def rendered():
            return sink.get_property("stats").get_value("rendered")

        self.until(lambda: rendered() >= 5)
        before = rendered()
        time.sleep(0.25)  # No Qt event processing during this interval.
        self.assertGreaterEqual(rendered(), before + 4)
        self.assertFalse(p.error, p.error)

    def test_hidden_negotiation_and_repeated_foregrounding_keep_audio_and_resume_video(self):
        Gst = self.gst(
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
        )
        p = self.player
        p.setBackgrounded(True)
        worker = self.play(
            Gst, "application/x-rtp,media=video,encoding-name=VP8,payload=(int)96,clock-rate=(int)90000"
        )
        branch, live = worker.branch, worker.live
        pipe, serial = live.pipe, p.serial
        src = Gst.parse_bin_from_description(
            "videotestsrc is-live=true ! video/x-raw,width=64,height=48,framerate=60/1 ! "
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
        gate = live.gate
        self.assertIsNotNone(gate)
        frames = []

        def observe(*_):
            frames.append(True)
            return Gst.PadProbeReturn.OK

        gate.get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, observe)
        p.attach(Mock())
        self.assertNotEqual(pipe.set_state(Gst.State.PLAYING), Gst.StateChangeReturn.FAILURE)
        worker.thread.start()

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
            # Only the GStreamer clock drives frames, even if the bus timer is stopped.
            p.ticker.stop()
            shown = p.sink.setVideoFrame.call_count
            self.until(lambda: p.sink.setVideoFrame.call_count >= shown + 6)
            p.ticker.start()
            p.setBackgrounded(True)
        reader = p.peer.reader
        self.assertTrue(pipe.send_event(Gst.Event.new_eos()))
        self.until(lambda: p.error)
        self.assertIsNone(p.peer or p.pipe)
        self.assertFalse(reader.is_alive())
        self.assertIsNone(worker.wait(2) or None)
