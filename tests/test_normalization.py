"""Playback normalization without network, microphone or speaker access."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication

from matty.config import Config
from matty.normalization import PlaybackGain
from matty.whep import Player


class PlaybackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_template_default_and_offline_opt_out(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "defaults.json"
            cfg = Config(path, True)
            self.assertIs(cfg.settings["normalizeMedia"], True)
            cfg.settings["normalizeMedia"] = False
            cfg.save(path)
            self.assertIs(Config(path, True).settings["normalizeMedia"], False)

    def test_attenuation_holds_through_silence_then_recovers_slowly(self):
        gain = PlaybackGain()
        self.assertEqual(gain.update(0.06, 0.1), 1.0)
        loud = gain.update(0.5, 0.2)
        self.assertAlmostEqual(loud, 0.25, delta=0.005)
        for level in (0, 0.001, float("nan"), float("inf")):
            self.assertEqual(gain.update(level, 0.2), loud)
        self.assertLess(loud, gain.update(0.05, 0.1))
        self.assertLess(gain.value, 0.35)
        for _ in range(50):
            gain.update(0.01, 0.25)
        self.assertTrue(0.99 < gain.value <= 1)

    def test_live_audio_recovers_on_opt_out_without_unmuting(self):
        try:
            import gi

            gi.require_version("Gst", "1.0")
            from gi.repository import Gst
        except (ValueError, ImportError):
            self.skipTest("GStreamer bindings unavailable")
        Gst.init(None)
        if not all(Gst.ElementFactory.find(x) for x in ("audiotestsrc", "level", "volume")):
            self.skipTest("GStreamer sound test elements unavailable")
        plugin = QObject()
        plugin.api = SimpleNamespace(allow_webrtc=True)
        player = Player(plugin)
        self.addCleanup(player.stop)
        player._open("Levels", handle="channel")
        player.Gst = Gst
        player.pipe = pipe = Gst.parse_launch(
            "audiotestsrc is-live=true volume=0.85 ! audio/x-raw,channels=2 ! "
            "level name=meter interval=80000000 ! volume name=vol ! fakesink"
        )
        player._meter = pipe.get_by_name("meter")
        player.audio = output = pipe.get_by_name("vol")
        player.pc = Mock()
        player.started = time.monotonic()
        player.protectOutput()
        pipe.set_state(Gst.State.PLAYING)

        def leveled():
            deadline = time.monotonic() + 4
            while output.get_property("volume") > 0.3:
                player._poll()
                self.assertFalse(player.error)
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.01)
            self.assertTrue(output.get_property("mute"))
            self.assertGreater(output.get_property("volume"), 0.15)

        leveled()
        player.set_normalization(False)
        self.assertFalse(player._meter.get_property("post-messages"))
        self.assertEqual(output.get_property("volume"), 1)
        self.assertTrue(output.get_property("mute"))
        player.set_normalization(True)
        leveled()
        player.stop()
        self.assertEqual(player._gain.value, 1)
        self.assertIsNone(player._meter)
