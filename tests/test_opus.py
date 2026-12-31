"""Voices of other people are decoded in a process of their own, with the same result."""

import math
import os
import signal
import socket
import struct
import time
import unittest
from itertools import count
from unittest.mock import Mock, patch

from matty.opus import HEADER, MISSES, SPEAKERS, Opus, Voice, Voices


def packets(pitch, number=8):
    encoder = Opus(True)
    for start in range(0, number * 960, 960):
        samples = (int(9000 * math.sin(math.tau * pitch * n / 48000)) for n in range(start, start + 960))
        yield encoder.convert(struct.pack("<960h", *samples))


class HelperDecoding(unittest.TestCase):
    def setUp(self):
        self.voices = Voices()
        self.voices.wait = 10  # Only a call may drop packets.
        self.addCleanup(self.voices.stop)
        self.start()

    def start(self):
        self.voices.started = -60.0
        self.voices.start()
        first, deadline = Voice(self.voices), time.monotonic() + 20
        packet = next(packets(300))
        while not first.convert(packet):
            self.assertLess(time.monotonic(), deadline, "The voice helper did not start")
            time.sleep(0.02)

    def test_each_speaker_sounds_as_in_the_application(self):
        speakers = [(Voice(self.voices), Opus(), packets(pitch)) for pitch in (220, 440, 880)]
        for _ in range(8):
            for remote, local, source in speakers:
                packet = next(source)
                frame = remote.convert(packet)
                self.assertEqual(len(frame), 1920)
                self.assertEqual(frame, local.convert(packet))

    def test_broken_packets_and_many_speakers_do_no_harm(self):
        voice = Voice(self.voices)
        good = next(packets(440))
        for packet in (b"\xff" * 1275, os.urandom(1275), good[:3], bytes(8192)):
            voice.convert(packet)
        self.assertEqual(voice.convert(bytes(8193)), b"")
        crowd = [Voice(self.voices) for _ in range(SPEAKERS + 5)]
        self.assertTrue(all(len(one.convert(good)) == 1920 for one in crowd))
        del crowd
        self.assertEqual(len(voice.convert(good)), 1920)

    def test_a_late_answer_never_belongs_to_another_speaker(self):
        one, other = Voice(self.voices), Voice(self.voices)
        good = next(packets(440))
        self.voices.number += 1  # Sent, then given up on.
        self.voices.link.send(HEADER.pack(self.voices.number, other.id) + good)
        self.assertEqual(one.convert(good), Opus().convert(good))

    def test_a_crash_costs_one_packet_and_not_the_call(self):
        voice, good = Voice(self.voices), next(packets(440))
        os.kill(self.voices.process.pid, signal.SIGKILL)
        self.voices.process.wait()
        self.voices.started = time.monotonic()  # However long the first start took.
        with patch("subprocess.Popen", side_effect=AssertionError("Restarted at once")):
            self.assertEqual(voice.convert(good), b"")
            self.assertEqual(voice.convert(good), b"")
        self.start()
        self.assertEqual(len(voice.convert(good)), 1920)


class Deadline(unittest.TestCase):
    """The window waits for an answer only for a moment."""

    def setUp(self):
        self.voices = v = Voices()
        v.link, self.helper = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        v.link.settimeout(1)  # Never longer, whatever happens.
        self.addCleanup(self.helper.close)
        self.addCleanup(v.stop)
        self.process = v.process = Mock()
        v.ready, v.started = True, float("inf")  # No other helper starts.
        self.voice = Voice(v)

    def answer(self, number):
        self.helper.send(HEADER.pack(number, self.voice.id) + b"ok")

    def test_answers_to_other_packets_share_the_deadline(self):
        for number in range(100, 120):
            self.answer(number)
        with patch("matty.opus.time.monotonic", side_effect=count(step=0.01)):
            self.assertEqual(self.voice.convert(b"packet"), b"")
        self.voices.link.setblocking(False)
        self.assertTrue(self.voices.link.recv(64))  # Some were not even looked at.

    def test_silence_replaces_the_helper(self):
        v = self.voices
        v.wait = 0.001
        for _ in range(MISSES - 1):
            self.assertEqual(self.voice.convert(b"packet"), b"")
        self.answer(v.number + 1)
        self.assertEqual(self.voice.convert(b"packet"), b"ok")
        for _ in range(MISSES - 1):
            self.assertEqual(self.voice.convert(b"packet"), b"")
        self.process.kill.assert_not_called()  # It answered in between.
        self.assertEqual(self.voice.convert(b"packet"), b"")
        self.process.kill.assert_called_once_with()
        self.assertIsNone(v.link)
        v.started = -60.0
        with patch("matty.decoder.start"):
            v.start()
        self.assertEqual(v.missed, 0)  # The next one is not blamed for it.


if __name__ == "__main__":
    unittest.main()
