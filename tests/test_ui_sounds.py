"""Reproduce the cue pack and drive its asynchronous player without audio hardware."""

import math
import struct
import unittest
import wave
from unittest.mock import Mock, patch

from PySide6.QtMultimedia import QSoundEffect

from matty import ui_sounds
from tools import generate_ui_sounds as score

Status = QSoundEffect.Status


class Cues(unittest.TestCase):
    def test_quiet_distinct_pcm_files(self):
        names = {"move", "open", "back", "on", "off", "confirm"}
        self.assertEqual(set(score.SCORE), names)
        self.assertEqual(set(ui_sounds._CUES), names)
        levels = {}
        samples = set()
        for name, url in ui_sounds._CUES.items():
            with self.subTest(name=name), wave.open(url.toLocalFile()) as audio:
                self.assertEqual(
                    (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()), (48000, 1, 2)
                )
                count = audio.getnframes()
                self.assertLessEqual(count, 48000 * (0.070 if name == "move" else 0.280))
                pcm = audio.readframes(count)
                self.assertEqual(pcm, score.render(name))
                samples.add(pcm)
                frames = struct.unpack(f"<{count}h", pcm)
                self.assertEqual((frames[0], frames[-1]), (0, 0))
                self.assertLess(max(map(abs, frames)), 0.09 * 32767)
                rms = math.sqrt(sum(x * x for x in frames) / count) / 32767
                self.assertGreater(rms, 0.006)
                self.assertLess(rms, 0.029)
                levels[name] = rms
        self.assertEqual(len(samples), 6)
        self.assertEqual(min(levels, key=levels.get), "move")


class Player(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(ui_sounds, "monotonic", return_value=0.0))
        outputs = self.enterContext(patch.object(ui_sounds, "QMediaDevices"))
        self.device = outputs.defaultAudioOutput.return_value
        self.device.id.return_value = b"tv"
        self.device.isNull.return_value = False
        self.effects = []
        factory = self.enterContext(patch.object(ui_sounds, "QSoundEffect"))
        factory.Status = Status
        factory.side_effect = self.make_effect
        self.player = ui_sounds.UiSounds()
        self.addCleanup(self.player.stop)

    def make_effect(self, device, parent):
        self.assertIs(device, self.device)
        self.assertIs(parent, self.player)
        effect = Mock()
        effect.status.return_value = Status.Loading
        self.effects.append(effect)
        return effect

    def ready(self, effect):
        effect.status.return_value = Status.Ready
        effect.statusChanged.connect.call_args.args[0]()

    def test_reuse_and_suppress_repeated_navigation(self):
        self.player.play("move")
        tap = self.effects[0]
        self.ready(tap)
        for i in range(1, 12):
            self.clock.return_value = i * 0.01
            self.player.play("move")
        tap.play.assert_called_once()
        self.clock.return_value = 0.170
        self.player.play("move")
        self.assertEqual(len(self.effects), 1)
        self.assertEqual(tap.play.call_count, 2)
        self.player.play("open")
        self.ready(self.effects[1])
        self.player.play("open")
        self.player.play("move")
        self.effects[1].play.assert_called_once()
        self.assertEqual(tap.play.call_count, 2)

    def test_newest_only_and_no_stale_load_after_stop(self):
        self.player.play("open")
        self.player.play("back")
        first, second = self.effects
        self.ready(first)
        first.play.assert_not_called()
        self.ready(second)
        second.play.assert_called_once()
        self.player.play("off")
        self.clock.return_value += 0.30
        self.ready(self.effects[2])
        self.effects[2].play.assert_not_called()
        self.player.play("confirm")
        self.player.stop()
        self.ready(self.effects[3])
        self.effects[3].play.assert_not_called()
        for effect in self.effects:
            effect.stop.assert_called()
            effect.deleteLater.assert_called_once()

    def test_default_change_absent_output_and_invalid_name(self):
        self.player.play("../other")
        self.device.isNull.return_value = True
        self.player.play("on")
        self.assertFalse(self.effects)
        self.device.isNull.return_value = False
        self.player.play("on")
        self.device.id.return_value = b"headphones"
        self.ready(self.effects[0])
        self.effects[0].play.assert_not_called()
        self.player.play("on")
        self.ready(self.effects[1])
        self.effects[1].play.assert_called_once()
        self.device.id.return_value = b"speakers"
        self.player.play("off")
        self.effects[1].stop.assert_called_once()
        self.ready(self.effects[2])
        self.effects[2].play.assert_called_once()
