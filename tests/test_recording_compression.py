"""Synthetic, in-memory screen recordings and voice clips. No devices or network."""

import json
import os
import subprocess
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from matty import recording_compression

FFMPEG = "/usr/bin/ffmpeg"
FFPROBE = "/usr/bin/ffprobe"
MIB = 1024 * 1024


def memory_file():
    return os.fdopen(os.memfd_create("matty-recording-test"), "w+b")


def fixture(source, *encoding):
    with memory_file() as dest:
        subprocess.run(
            [
                FFMPEG,
                "-v",
                "error",
                "-nostdin",
                "-filter_threads",
                "1",
                "-f",
                "lavfi",
                "-i",
                source,
                *encoding,
                "-threads",
                "1",
                "fd:",
            ],
            env={"LANG": "C"},
            stdin=subprocess.DEVNULL,
            stdout=dest,
            check=True,
            timeout=30,
        )
        dest.seek(0)
        return dest.read()


def compress(name, data, cancelled=None, **options):
    with memory_file() as src:
        src.write(data)
        src.seek(0)
        try:
            return recording_compression.compress_recording(name, src, cancelled or Event(), **options)
        finally:
            src.seek(0)
            if src.read() != data:
                raise AssertionError("The original recording was modified")


class RecordingSafetyTests(unittest.TestCase):
    def test_playlists_and_mislabeled_files_never_start_a_codec(self):
        samples = (
            ("screen.webm", b"#EXTM3U\n#EXTINF:4,\nsegment.ts\n"),
            ("recording.mp4", b"ffconcat version 1.0\nfile 'other.mov'\n"),
            ("memo.wav", b"RIFF....WEBP"),
            ("stream.mkv", b"<MPD><Period/></MPD>"),
        )
        with patch("subprocess.Popen", side_effect=AssertionError("Unsupported recording reached FFmpeg")):
            for name, prefix in samples:
                with self.subTest(name=name):
                    self.assertIsNone(compress(name, prefix + bytes(MIB)))


@unittest.skipUnless(
    Path(FFMPEG).is_file() and Path(FFPROBE).is_file(), "Optional FFmpeg and ffprobe are unavailable"
)
class RecordingCompressionTests(unittest.TestCase):
    def setUp(self):
        # As on Fedora without Cisco's library. H.264 has tests of its own below.
        self.enterContext(patch.object(recording_compression, "_software_encoder", ""))

    @classmethod
    def setUpClass(cls):
        cls.screen = fixture(
            "testsrc2=s=640x360:r=20:d=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=330:sample_rate=48000:duration=3",
            "-metadata",
            "title=private-room",
            "-metadata:s:a:0",
            "title=private-audio",
            "-c:v",
            "ffv1",
            "-c:a",
            "pcm_s16le",
            "-f",
            "matroska",
        )
        cls.wav = fixture(
            "sine=frequency=330:sample_rate=48000:duration=7", "-ac", "2", "-c:a", "pcm_s16le", "-f", "wav"
        )

    def assert_recording(self, result, source, name, mime, codecs, seconds):
        self.assertGreater(len(source), MIB)
        self.assertIsNotNone(result)
        actual_name, actual_mime, data = result
        self.assertEqual((actual_name, actual_mime), (name, mime))
        self.assertIsInstance(data, bytes)
        self.assertLessEqual(len(data) * 8, len(source) * 7)
        with memory_file() as output:
            output.write(data)
            output.seek(0)
            probe = subprocess.run(
                [
                    FFPROBE,
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "fd",
                    "-show_entries",
                    "packet=stream_index,pts_time,duration_time:stream=codec_name,index",
                    "-of",
                    "json",
                    "-i",
                    "fd:",
                ],
                env={"LANG": "C"},
                stdin=output,
                stdout=subprocess.PIPE,
                check=True,
                timeout=30,
            )
        info = json.loads(probe.stdout)
        self.assertCountEqual([s["codec_name"] for s in info["streams"]], codecs)
        # A capped encoder can return success with a playable but truncated
        # file. Inspect the final packet of every track, not just the header.
        for stream in info["streams"]:
            end = max(
                float(p["pts_time"]) + float(p.get("duration_time", 0))
                for p in info["packets"]
                if p["stream_index"] == stream["index"]
            )
            self.assertAlmostEqual(end, seconds, delta=0.1, msg=stream["codec_name"])
        return data

    def test_screen_keeps_sound_and_drops_personal_metadata(self):
        result = compress("desk.mkv", self.screen)
        output = self.assert_recording(result, self.screen, "desk.webm", "video/webm", ["vp9", "opus"], 3)
        for secret in (b"private-room", b"private-audio"):
            self.assertIn(secret, self.screen)
            self.assertNotIn(secret, output)
        self.assertLess(len(output), MIB)
        with patch("subprocess.Popen", side_effect=AssertionError("Small output was recompressed")):
            self.assertIsNone(compress("desk.webm", output))

    def test_lossless_audio_to_ogg_opus(self):
        flac = fixture(
            "anoisesrc=seed=49:sample_rate=48000:d=9", "-sample_fmt", "s32", "-c:a", "flac", "-f", "flac"
        )
        for name, data, seconds in (("memo.wav", self.wav, 7), ("memo.flac", flac, 9)):
            with self.subTest(name=name):
                result = compress(name, data)
                self.assert_recording(result, data, "memo.ogg", "audio/ogg", ["opus"], seconds)

    def test_portrait_60fps_silent_screen(self):
        raw = fixture("testsrc2=s=160x240:r=60:d=1", "-c:v", "rawvideo", "-f", "avi")
        result = compress("phone.avi", raw)
        self.assert_recording(result, raw, "phone.webm", "video/webm", ["vp9"], 1)
        probe = subprocess.run(
            [
                FFPROBE,
                "-v",
                "error",
                "-show_entries",
                "stream=width,height,avg_frame_rate",
                "-of",
                "json",
                "pipe:0",
            ],
            input=result[2],
            capture_output=True,
            check=True,
            timeout=10,
        )
        self.assertEqual(
            json.loads(probe.stdout)["streams"], [{"width": 160, "height": 240, "avg_frame_rate": "30/1"}]
        )

    def test_oversize_conversion_is_never_sent_truncated(self):
        with self.assertRaisesRegex(ValueError, "32 KiB upload limit"):
            compress("large.mkv", self.screen, limit=32768)

    def test_second_attempt_discards_the_oversized_first_output(self):
        encode = recording_compression._encode
        updates = []
        attempts = []

        def overflow_once(src, kind, video, bitrate, dest, cancelled, **options):
            attempts.append(bitrate)
            if len(attempts) == 1:
                # Model a size guard firing with a partial file and consumed input.
                src.seek(0, os.SEEK_END)
                dest.write(b"discarded first attempt")
                dest.truncate(MIB + 1)
                return False
            return encode(src, kind, video, bitrate, dest, cancelled, **options)

        with patch.object(recording_compression, "_encode", side_effect=overflow_once):
            result = compress(
                "desk.mkv",
                self.screen,
                limit=MIB,
                progress=lambda attempt, percent: updates.append((attempt, percent)),
            )
        self.assertEqual(len(attempts), 2)
        self.assertLess(attempts[1], attempts[0])
        output = self.assert_recording(result, self.screen, "desk.webm", "video/webm", ["vp9", "opus"], 3)
        self.assertLessEqual(len(output), MIB)
        self.assertNotIn(b"discarded first attempt", output)
        self.assertEqual({attempt for attempt, _ in updates}, {1, 2})
        self.assertTrue(all(-1 <= percent <= 100 for _, percent in updates))

    def software_h264(self):
        """What this computer has. Fedora's own packages have none that works."""
        encoder = recording_compression._test_h264(Event())
        if not encoder:
            self.skipTest("No software H.264 encoder works here")
        recording_compression._software_encoder = encoder

    def test_screen_becomes_h264_in_mp4_with_sound_and_without_tags(self):
        self.software_h264()
        result = compress("desk.mkv", self.screen)
        output = self.assert_recording(result, self.screen, "desk.mp4", "video/mp4", ["h264", "aac"], 3)
        for secret in (b"private-room", b"private-audio", b"x264 - core"):
            self.assertNotIn(secret, output)
        self.assertLess(len(output), MIB)
        # Efficient enough to be left alone the next time.
        self.assertIsNone(compress("desk.mp4", output))
        small = compress("desk.mkv", self.screen, limit=200 * 1024)
        self.assertEqual(small[1], "video/mp4")
        self.assertLessEqual(len(small[2]), 200 * 1024)

    def test_portrait_60fps_silent_screen_as_h264(self):
        self.software_h264()
        raw = fixture("testsrc2=s=360x640:r=60:d=1", "-c:v", "rawvideo", "-f", "avi")
        result = compress("phone.avi", raw)
        self.assert_recording(result, raw, "phone.mp4", "video/mp4", ["h264"], 1)
        probe = subprocess.run(
            [
                FFPROBE,
                "-v",
                "error",
                "-show_entries",
                "stream=width,height,avg_frame_rate,has_b_frames",
                "-of",
                "json",
                "pipe:0",
            ],
            input=result[2],
            capture_output=True,
            check=True,
            timeout=10,
        )
        [stream] = json.loads(probe.stdout)["streams"]
        self.assertEqual((stream["width"], stream["height"]), (360, 640))
        self.assertEqual((stream["avg_frame_rate"], stream["has_b_frames"]), ("30/1", 0))

    def test_an_encoder_that_is_only_listed_is_not_used(self):
        with patch.object(recording_compression, "_software_encoder", None):
            with patch.object(recording_compression, "_test_h264", return_value="") as test:
                for _ in range(2):
                    result = compress("desk.mkv", self.screen)
                    self.assertEqual(result[:2], ("desk.webm", "video/webm"))
                test.assert_called_once()

    def test_low_bitrate_video_and_alpha_pass_through(self):
        for attrs in ({"pix_fmt": "rgba"}, {"tags": {"ALPHA_MODE": "1"}}, {"codec_name": "vp9"}):
            video = {
                "codec_type": "video",
                "codec_name": "rawvideo",
                "width": 640,
                "height": 360,
                "disposition": {},
                **attrs,
            }
            with (
                patch("matty.recording_compression._probe", return_value=([video], 90)),
                patch("matty.recording_compression._encode") as encoder,
            ):
                self.assertIsNone(compress("sample.mkv", self.screen))
                encoder.assert_not_called()

    def test_efficient_opus_is_reencoded_only_if_the_server_limit_requires_it(self):
        opus = fixture(
            "sine=frequency=110:sample_rate=48000:duration=34",
            "-c:a",
            "libopus",
            "-b:a",
            "256k",
            "-vbr",
            "off",
            "-f",
            "ogg",
        )
        self.assertGreater(len(opus), MIB)
        with patch.object(recording_compression, "_encode") as encoder:
            self.assertIsNone(compress("already.ogg", opus, limit=2 * MIB))
            encoder.assert_not_called()
        result = compress("already.ogg", opus, limit=MIB)
        output = self.assert_recording(result, opus, "already.ogg", "audio/ogg", ["opus"], 34)
        self.assertLessEqual(len(output), MIB)

    def test_encoder_failure_cannot_silently_send_original(self):
        launch = subprocess.Popen
        attempted = []

        def fail_encoder(command, **options):
            if "ffmpeg" in command:
                attempted.append(True)
                raise OSError("Synthetic encoder failure")
            return launch(command, **options)

        with patch("subprocess.Popen", side_effect=fail_encoder):
            with self.assertRaises(ValueError):
                compress("memo.wav", self.wav)
        self.assertTrue(attempted)

    def test_cancel_before_start(self):
        cancelled = Event()
        cancelled.set()
        with patch("subprocess.Popen", side_effect=AssertionError("Cancelled work started a codec")):
            with self.assertRaises(ValueError):
                compress("desk.mkv", self.screen, cancelled)

    def test_cancel_during_progress_never_retries_or_returns_a_partial_file(self):
        cancelled = Event()
        attempts = set()

        def stop(attempt, percent):
            attempts.add(attempt)
            cancelled.set()

        with self.assertRaises(ValueError):
            compress("desk.mkv", self.screen, cancelled, limit=MIB, progress=stop)
        self.assertEqual(attempts, {1})
