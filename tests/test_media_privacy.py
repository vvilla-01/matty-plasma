"""Verify attachment privacy on small synthetic recordings without starting a GUI."""

import json
import subprocess
import unittest
from pathlib import Path
from threading import Event

from test_recording_compression import FFMPEG, FFPROBE, MIB, fixture, memory_file

from matty.upload_preparation import prepare_upload

SINE = "sine=frequency=440:sample_rate=48000:duration=1"
TITLE = ("-metadata", "title=private-title")
ART = (
    "-f",
    "lavfi",
    "-i",
    "color=c=red:s=16x16:r=1:d=1",
    "-map",
    "0:a:0",
    "-map",
    "1:v:0",
    "-c:v",
    "png",
    "-disposition:v:0",
    "attached_pic",
    "-metadata:s:v:0",
    "title=private-cover",
)


def samples(data):
    """Return each stream's encoded sample hashes, independent of container tags."""
    with memory_file() as src:
        src.write(data)
        src.seek(0)
        probe = subprocess.run(
            [
                FFPROBE,
                "-v",
                "error",
                "-protocol_whitelist",
                "fd",
                "-show_data_hash",
                "sha256",
                "-show_entries",
                "stream=codec_name,index:packet=stream_index,data_hash:format=duration",
                "-of",
                "json",
                "-i",
                "fd:",
            ],
            env={"LANG": "C"},
            stdin=src,
            stdout=subprocess.PIPE,
            check=True,
            timeout=15,
        )
    info = json.loads(probe.stdout)
    tracks = {
        stream["codec_name"]: [
            p["data_hash"] for p in info["packets"] if p["stream_index"] == stream["index"]
        ]
        for stream in info["streams"]
    }
    return tracks, float(info["format"]["duration"])


class UploadPrivacyTests(unittest.TestCase):
    def test_preserve_document(self):
        body = b"Budget notes\n"
        self.assertEqual(
            prepare_upload("Budget notes.txt", body, Event()), ("Budget notes.txt", "text/plain", body)
        )

    def test_reject_mislabeled_media_and_playlists(self):
        for name, body in (
            ("memo.wav", b"private notes"),
            ("music.ogg", b"not an audio stream"),
            ("stream.webm", b"#EXTM3U\n#EXTINF:4,\nsegment.ts\n"),
            ("join.mp4", b"ffconcat version 1.0\nfile 'other.mov'\n"),
            ("notes.txt", b"fLaC\x00private-title"),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                prepare_upload(name, body, Event())


@unittest.skipUnless(
    Path(FFMPEG).is_file() and Path(FFPROBE).is_file(), "Optional FFmpeg and ffprobe are unavailable"
)
class RecordingPrivacyTests(unittest.TestCase):
    def check_clean(self, data, extension, mime, codecs, *, artwork=False):
        self.assertLess(len(data), MIB)
        self.assertIn(b"private-title", data)
        if artwork:
            self.assertIn(b"private-cover", data)
            self.assertIn(b"\x89PNG", data)
        name, actual_mime, out = prepare_upload("private-filename." + extension, data, Event(), limit=MIB)
        self.assertRegex(name, rf"^[0-9a-f]{{32}}\.{extension}$")
        self.assertEqual(actual_mime, mime)
        self.assertNotIn(b"private-", out)
        if artwork:
            self.assertNotIn(b"\x89PNG", out)
        before, duration = samples(data)
        after, length = samples(out)
        self.assertAlmostEqual(duration, 1, delta=0.08)
        self.assertAlmostEqual(length, duration, delta=0.08)
        self.assertCountEqual(after, codecs)
        for codec in codecs:
            self.assertTrue(before[codec])
            self.assertEqual(after[codec], before[codec], codec)
        return name

    def test_webm_keeps_picture_and_sound_without_stream_or_global_tags(self):
        data = fixture(
            "testsrc2=s=160x96:r=10:d=1",
            "-f",
            "lavfi",
            "-i",
            SINE,
            *TITLE,
            "-metadata:s:a:0",
            "artist=private-artist",
            "-c:v",
            "libvpx-vp9",
            "-deadline",
            "realtime",
            "-c:a",
            "libopus",
            "-f",
            "webm",
        )
        self.assertIn(b"private-artist", data)
        self.check_clean(data, "webm", "video/webm", ["vp9", "opus"])

    def test_audio_only_ogg(self):
        data = fixture(SINE, *TITLE, "-c:a", "libopus", "-f", "ogg")
        self.check_clean(data, "ogg", "audio/ogg", ["opus"])

    def test_wav_gets_a_new_name_for_each_upload(self):
        data = fixture(SINE, *TITLE, "-c:a", "pcm_s16le", "-f", "wav")
        first = self.check_clean(data, "wav", "audio/wav", ["pcm_s16le"])
        second, _, _ = prepare_upload("private-filename.wav", data, Event(), limit=MIB)
        self.assertRegex(second, r"^[0-9a-f]{32}\.wav$")
        self.assertNotEqual(first, second)

    def test_flac_drops_private_cover_art(self):
        data = fixture(SINE, *ART, *TITLE, "-c:a", "flac", "-f", "flac")
        self.check_clean(data, "flac", "audio/flac", ["flac"], artwork=True)

    def test_mp3_drops_id3_and_private_cover_art(self):
        encoders = subprocess.run(
            [FFMPEG, "-v", "error", "-encoders"],
            env={"LANG": "C"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            check=True,
            timeout=10,
        )
        if b"libmp3lame" not in encoders.stdout.split():
            self.skipTest("Optional libmp3lame fixture encoder is unavailable")
        data = fixture(SINE, *ART, *TITLE, "-c:a", "libmp3lame", "-f", "mp3")
        self.check_clean(data, "mp3", "audio/mpeg", ["mp3"], artwork=True)
