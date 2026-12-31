"""Whole videos in the separate process: controls, sound, positions and hostile answers."""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from array import array
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtMultimedia import QtVideo, QVideoSink
from PySide6.QtWidgets import QApplication

from matty import film, live
from matty.decoder import sealed
from matty.film import Film, FilmPeer
from matty.raw_video import PLANES, pack, rows, unpack


def plain(seconds, luma=lambda i: 16 + i):
    """A tiny uncompressed video whose brightness counts its ten pictures per second."""
    frames = (b"FRAME\n" + bytes([luma(i)]) * 1024 + bytes([128]) * 512 for i in range(seconds * 10))
    return b"YUV4MPEG2 W32 H32 F10:1 Ip A1:1 C420\n" + b"".join(frames)


def pause(ms=10):
    # Unlike QTest.qWait, an event loop lets the thread reading the helper run.
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class FilmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.film = Film()
        self.sink = QVideoSink()
        self.film.videoSink = self.sink
        self.addCleanup(self.film.close)
        self.problems = []
        self.film.failed.connect(self.problems.append)

    def test_opening_does_not_look_like_a_pause(self):
        states = []
        self.film.changed.connect(lambda: states.append(self.film.playing))
        self.open(plain(1))
        self.film.play()
        self.until(lambda: self.film.ready)
        self.assertEqual(set(states), {True})

    def until(self, check, seconds=8):
        end = time.monotonic() + seconds
        while not check():
            self.assertLess(time.monotonic(), end, self.problems)
            pause()

    def open(self, data):
        fd = sealed(data)
        try:
            self.film.open(fd)
        finally:
            os.close(fd)

    def luma(self):
        frame = self.sink.videoFrame()
        if not frame.isValid():
            return -1
        frame.map(frame.MapMode.ReadOnly)
        try:
            return frame.bits(0)[0]
        finally:
            frame.unmap()

    def test_controls_and_positions(self):
        f = self.film
        self.open(plain(4))
        self.until(lambda: f.ready and self.luma() == 16)  # The first picture, still paused.
        self.assertFalse(f.playing)
        self.assertEqual(f.duration, 4000)
        self.assertTrue(f.seekable)
        f.play()
        self.until(lambda: f.position >= 500)
        f.pause()
        pause(200)
        at = f.position
        pause(250)
        self.assertEqual(f.position, at)
        f.seek(2000)
        self.assertEqual(f.position, 2000)  # At once, for the slider.
        self.until(lambda: abs(self.luma() - 36) <= 1)
        self.assertFalse(f.playing)
        for target in range(100, 1100, 100):  # Dragging sends one request at a time.
            f.position = target
        self.assertLessEqual(f._turn, 2)
        self.until(lambda: abs(self.luma() - 26) <= 1)
        f.play()
        f.seek(3700)
        self.until(lambda: f.ended)
        self.assertFalse(f.playing)
        self.assertEqual(f.position, 4000)
        f.play()
        self.until(lambda: f.playing and 200 < f.position < 1500)
        self.assertFalse(f.ended or self.problems)
        process = f.peer.process
        f.close()
        self.assertFalse(f.ready or f.playing or f.position or self.sink.videoFrame().isValid())
        self.until(lambda: process.returncode is not None, 3)

    def test_rests_from_the_end_until_another_picture_is_there(self):
        f = self.film
        self.open(plain(1))
        f.play()
        self.until(lambda: f.ended)
        pause(200)  # Its last pictures may come after the end.
        self.assertTrue(f.resting)
        last = self.luma()
        seen = []
        f.changed.connect(lambda: seen.append((f.resting, self.luma())))
        f.play()
        self.assertTrue(f.playing and f.resting and not f.ended)
        self.until(lambda: not f.resting)
        self.assertEqual({luma for resting, luma in seen if resting}, {last})
        self.assertLess(seen[-1][1], last)
        self.until(lambda: f.ended)
        f.seek(500)  # Paused, to look at one picture.
        self.assertTrue(f.resting)
        self.until(lambda: not f.resting)
        self.assertLess(self.luma(), last)
        f.play()
        self.until(lambda: f.ended)
        f.seek(5000)  # Skipping on at the end goes nowhere, not back to its last picture.
        pause(300)
        self.assertTrue(f.resting and f.ended and not f.playing)
        f.seek(900)
        f.play()
        self.until(lambda: f.ended)
        f._seekable = False  # Plays again from its start, without a seek.
        f.play()
        self.until(lambda: not f.resting)
        f.close()
        self.assertFalse(f.resting or self.problems)

    def test_does_not_rest_where_only_the_sound_goes_on(self):
        movie = Path(self.enterContext(tempfile.TemporaryDirectory())) / "short-picture.mkv"
        inputs = ["-f", "lavfi", "-i", "color=red:s=64x36:r=10:d=1", "-f", "lavfi", "-i", "sine=f=330:d=4"]
        codecs = ["-c:v", "libvpx-vp9", "-c:a", "libopus"]
        subprocess.run(["ffmpeg", "-v", "error", *inputs, *codecs, str(movie)], check=True, timeout=10)
        f = self.film
        self.open(movie.read_bytes())
        self.until(lambda: f.ready)
        f.seek(3500)
        f.play()
        self.until(lambda: f.ended)
        self.assertTrue(f.resting)
        f.seek(2000)
        f.play()
        self.until(lambda: not f.resting)
        self.assertTrue(f.playing and not f.ended)

    def test_unreadable_videos_and_a_stopped_helper_are_reported_once(self):
        self.open(b"\0\0\0\x18ftypisom" + b"garbage" * 2000)
        self.film.play()
        self.until(lambda: self.problems)
        self.assertEqual(self.problems, [live.REASONS["play"]])
        self.assertIsNone(self.film.peer)
        self.problems.clear()
        self.open(plain(4))
        self.film.play()
        self.until(lambda: self.film.position > 100)
        self.film.peer.process.kill()
        self.until(lambda: self.problems)
        self.assertEqual(self.problems, [live.STOPPED])

    def test_an_earlier_video_cannot_answer_for_the_next(self):
        self.open(plain(1))
        old = self.film.peer
        self.open(plain(2))
        self.film._hear(old, "loaded", {"duration": 1, "seekable": True, "sound": False})
        self.film._hear(old, "failed", "old")
        self.assertFalse(self.film.ready or self.problems)
        self.until(lambda: self.film.ready)
        self.assertEqual(self.film.duration, 2000)

    def test_one_sound_output_at_a_time(self):
        f = self.film
        samples, end = os.pipe()
        self.addCleanup(os.close, samples)
        self.addCleanup(os.close, end)
        peer = Mock(sound=samples)
        f.peer, f.Gst = peer, Mock()
        f.play()
        with patch.object(film, "sound", side_effect=lambda *_: Mock()) as sound:
            f._hear(peer, "loaded", {"duration": 4000, "seekable": True, "sound": True})
            first = f.pipe
            f._hear(peer, "sought", {"turn": 0})  # Nobody asked for another position.
            self.assertIs(f.pipe, first)
            f.seek(1000)
            first.set_state.assert_called_with(f.Gst.State.NULL)
            for _ in range(3):
                f._hear(peer, "sought", {"turn": 1})
            self.assertEqual(sound.call_count, 2)
            second = f.pipe
            f._listen()
            second.set_state.assert_called_with(f.Gst.State.NULL)
        self.assertIsNot(f.pipe, second)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Making a video with sound requires ffmpeg")
    def test_sound_is_leveled_muted_and_optional(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "loud.webm"
        command = "ffmpeg -v error -f lavfi -i color=s=32x32:r=10:d=6 -f lavfi -i".split()
        tone = ["sine=frequency=440:duration=6", "-af", "volume=6", "-c:v", "libvpx", "-c:a", "libopus"]
        subprocess.run([*command, *tone, str(path)], check=True, timeout=20)
        f = self.film
        real = film.sound
        with patch.object(film, "sound", lambda Gst, fd: real(Gst, fd, "fakesink name=output sync=true")):
            f.muted = True
            self.open(path.read_bytes())
            f.play()
            self.until(lambda: f.volume < 0.5)
            self.assertTrue(f._volume.get_property("mute"))
            f.muted = False
            self.assertFalse(f._volume.get_property("mute"))
            f.set_normalization(False)
            self.assertEqual(f.volume, 1)
            f.pause()
            pause(100)
            self.assertIsNotNone(f.pipe)  # Keeps the samples it has not played yet.
            f.seek(3000)
            self.assertIsNone(f.pipe)
            f.play()
            self.until(lambda: f.pipe and f.position > 3300)
        # No sound output at all. The picture goes on.
        with patch.object(film, "sound", side_effect=RuntimeError):
            f.seek(1000)
            self.until(lambda: 1200 < f.position < 2500)
        self.assertFalse(self.problems)
        self.assertIsNone(f.pipe)


class Messages(unittest.TestCase):
    def test_every_layout_survives_padding(self):
        for name in PLANES:
            with self.subTest(name):
                packed = position = 0
                planes = rows(name, 33, 7)
                size = sum(row * count for row, count in planes)
                target = bytearray(size)
                for row, count in planes:
                    pitch = row + 5
                    source = bytes(range(1, 252)) * (pitch * count // 251 + 1)
                    end = pack(target, packed, source, pitch, row, count)
                    back = bytearray(pitch * count)
                    position = unpack(back, pitch, target, packed, row, count)
                    self.assertEqual(position, end)
                    for y in range(count):
                        self.assertEqual(back[y * pitch :][:row], source[y * pitch :][:row])
                    packed = end
                self.assertEqual(packed, size)

    def test_layouts_and_positions_are_checked(self):
        good = {
            "op": "video",
            **{"w": 32, "h": 32, "pixels": "Format_YUV420P", "view": [0, 0, 32, 32]},
            **{"space": "ColorSpace_BT709", "transfer": "nonsense", "range": 3, "light": "bright"},
            **{"rotation": [90, 45], "mirror": [True, False]},
        }
        live.video_format(good)
        for change in (
            {"w": 0},
            {"w": 1},
            {"h": 1},
            {"w": True, "h": 16777217},
            {"h": 2.0},
            {"w": 16384, "h": 16384},
            {"pixels": "Format_Jpeg"},
            {"pixels": "__class__"},
            {"view": [0, 0, 33, 32]},
            {"view": [-1, 0, 8, 8]},
            {"view": [0, 0, 8.5, 8]},
        ):
            with self.subTest(change), self.assertRaises((KeyError, ValueError)):
                live.video_format(good | change)
        peer = FilmPeer.__new__(FilmPeer)
        peer.event = Mock()
        peer.once = set()
        with patch.object(
            peer, "_layout", lambda message, fd: setattr(peer, "format", live.video_format(message))
        ):
            peer._message(good, array("i", [0]))
        self.assertEqual(peer.format.rotation(), QtVideo.Rotation.Clockwise90)
        self.assertTrue(peer.format.isMirrored())
        self.assertEqual(peer.rotation, QtVideo.Rotation.None_)
        for value in (-1, 2**60, 1.5, "1", None, True):
            with self.subTest(value), self.assertRaises(ValueError):
                peer._message({"op": "at", "ms": value, "turn": 0}, array("i"))
        peer.event.assert_not_called()
        peer._message({"op": "failed", "why": "<b>anything</b>"}, array("i"))
        peer.event.assert_called_once_with("failed", live.REASONS["play"])
        message = {"op": "loaded", "duration": 5, "seekable": 1, "sound": True, "more": [[]] * 999}
        peer._message(message, array("i"))
        peer.event.assert_called_with("loaded", {"duration": 5, "seekable": False, "sound": True})
        with self.assertRaises(ValueError):
            peer._message(message, array("i"))

    def test_qt_never_sees_a_size_it_cannot_divide(self):
        """One row of pixels has no row of color. Qt would end the whole application."""
        for name in PLANES:
            for width, height in ((64, 1), (1, 64), (1, 1)):
                with self.subTest(name, size=(width, height)), self.assertRaises(ValueError):
                    live.video_format({"w": width, "h": height, "pixels": name})
            for width, height in ((2, 2), (5, 7), (65, 49)):
                with self.subTest(name, size=(width, height)):
                    form = live.video_format({"w": width, "h": height, "pixels": name})
                    size = sum(row * count for row, count in rows(name, width, height))
                    self.assertTrue(live.picture(form, bytes([90]) * size).isValid())

    def test_a_flood_of_messages_leaves_time_for_the_interface(self):
        script = (
            "import socket\n"
            "link = socket.socket(fileno=0)\n"
            'while True: link.send(b\'{"op":"at","ms":1,"turn":0}\')\n'
        )
        heard = []
        real = live.start
        with patch.object(live, "start", lambda _, **kw: real([sys.executable, "-c", script], **kw)):
            peer = FilmPeer(lambda *event: heard.append(event), None)
        time.sleep(1.5)
        begun = time.monotonic()
        peer.close()
        self.assertLess(time.monotonic() - begun, 0.5)
        self.assertTrue(live._RATE <= len(heard) <= 3 * live._RATE, len(heard))


if __name__ == "__main__":
    unittest.main()
