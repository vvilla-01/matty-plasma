"""Synthetic VA-API nodes and recording jobs. No device, display or codec required."""

import json
import os
import stat
import subprocess
import unittest
from contextlib import nullcontext
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from matty import decode_worker
from matty import recording_compression as rec
from matty import upload_acceleration as accel

NODE = "/dev/dri/renderD128"
GPU = (NODE, "i965")


class DeviceSelection(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(accel, "QUBES", False))
        self.node = SimpleNamespace(st_mode=stat.S_IFCHR, st_rdev=os.makedev(226, 128))
        self.access = Mock(side_effect=lambda path, mode: path == NODE and mode == os.R_OK | os.W_OK)
        fake_os = SimpleNamespace(
            environ={},
            R_OK=os.R_OK,
            W_OK=os.W_OK,
            makedev=os.makedev,
            access=self.access,
            lstat=Mock(return_value=self.node),
        )
        self.enterContext(patch.object(accel, "os", fake_os))
        self.label = self.enterContext(
            patch.object(Path, "read_bytes", return_value=b"user:r:matty_plasma_t:s0")
        )
        self.vendor = self.enterContext(patch.object(Path, "read_text", return_value="0x8086\n"))
        self.installed = {"i965", "iHD", "radeonsi"}
        self.enterContext(
            patch.object(
                Path,
                "is_file",
                lambda p: (
                    p in {Path("/usr/lib64/dri") / f"{driver}_drv_video.so" for driver in self.installed}
                ),
            )
        )

    def test_qubes_and_forced_software_skip_all_probes(self):
        with patch.object(accel, "QUBES", True):
            self.assertEqual(list(accel.render_nodes()), [])
        for value in ("1", "YES", "True"):
            accel.os.environ["LIBGL_ALWAYS_SOFTWARE"] = value
            self.assertEqual(list(accel.render_nodes()), [])
        self.label.assert_not_called()
        self.access.assert_not_called()

    def test_checks_only_render_nodes_and_requires_matching_device_number(self):
        self.assertEqual(list(accel.render_nodes()), [GPU])
        self.assertEqual(
            [c.args[0] for c in self.access.call_args_list],
            [f"/dev/dri/renderD{i}" for i in range(128, 192)],
        )
        self.vendor.reset_mock()
        for mode, major, minor in (
            (stat.S_IFLNK, 226, 128),
            (stat.S_IFREG, 226, 128),
            (stat.S_IFCHR, 1, 128),
            (stat.S_IFCHR, 226, 129),
        ):
            self.node.st_mode, self.node.st_rdev = mode, os.makedev(major, minor)
            self.assertEqual(list(accel.render_nodes()), [])
        accel.os.lstat.side_effect = FileNotFoundError()
        self.assertEqual(list(accel.render_nodes()), [])
        self.vendor.assert_not_called()

    def test_vendor_and_confinement_choose_only_installed_drivers(self):
        self.installed.remove("i965")
        self.assertEqual(list(accel.render_nodes()), [])
        self.label.side_effect = PermissionError()
        self.assertEqual(list(accel.render_nodes()), [])
        self.label.side_effect = None
        self.label.return_value = b"user:r:unconfined_t:s0"
        self.assertEqual(list(accel.render_nodes()), [(NODE, "iHD")])
        self.vendor.return_value = "0x1002"
        self.assertEqual(list(accel.render_nodes()), [(NODE, "radeonsi")])
        self.vendor.return_value = "0x10de"
        self.assertEqual(list(accel.render_nodes()), [])
        self.vendor.side_effect = PermissionError()
        self.assertEqual(list(accel.render_nodes()), [])


class EncoderSelection(unittest.TestCase):
    def setUp(self):
        self.src = self.enterContext(rec.memory_file())
        self.src.write(b"\x1aE\xdf\xa3")
        self.src.truncate(2 * rec.MIB)
        self.video = dict(
            codec_type="video",
            codec_name="ffv1",
            width=1920,
            height=1080,
            disposition={},
            avg_frame_rate="60/1",
        )
        self.audio = dict(codec_type="audio", codec_name="pcm_s16le", channels=2)
        self.streams = [self.video, self.audio]
        self.duration = 4
        self.nodes = self.enterContext(patch.object(rec, "render_nodes", side_effect=lambda: iter([GPU])))
        # Fedora's stand-in for libopenh264 can't encode.
        self.enterContext(patch.object(rec, "_software_encoder", ""))
        self.enterContext(patch.object(subprocess, "Popen", side_effect=self.launch))

    def compress(self, *, gpu=b"mp4", length=4, codecs=("h264", "aac"), software=(b"webm",), limit=rec.MIB):
        self.gpu, self.length, self.codecs = gpu, length, codecs
        self.software = iter(software)
        self.cancelled = Event()
        self.updates, self.encoders = [], []
        return rec.compress_recording(
            "private.mkv",
            self.src,
            self.cancelled,
            limit,
            lambda attempt, percent: self.updates.append((attempt, percent)),
        )

    def launch(self, argv, *, stdin, stdout, stderr, env, cwd, close_fds):
        # Exercise the real size, duration, cancellation and retry logic. Every
        # child must start with rewound input and a separate empty output.
        self.assertEqual(stdin.tell(), 0)
        self.assertEqual(os.fstat(stdout.fileno()).st_size, 0)
        self.assertTrue(close_fds)
        self.assertEqual(cwd, "/")
        self.assertFalse({"DISPLAY", "FFREPORT", "LIBVA_DRIVERS_PATH"} & env.keys())
        # Always through the helper, never FFmpeg in the application's own process.
        self.assertEqual(Path(argv[2]).name, "decode_worker.py")
        mode, program, argv = argv[3], argv[4], argv[5:]
        self.assertNotIn("private", " ".join(argv))
        self.assertEqual(argv[argv.index("-protocol_whitelist") + 1], "fd")
        self.assertEqual(argv[argv.index("-i") + 1], "fd:")
        device = "-vaapi_device" in argv
        self.assertEqual(mode, "encode" if device else "attachment")
        if device:
            self.gpu_device, program, argv = (program, argv[0]), "ffmpeg", argv[1:]
        child = Mock(returncode=0)
        child.poll.return_value = 0
        if program == "ffprobe":
            self.assertFalse(device)
            if stdin is self.src:
                streams, seconds = self.streams, self.duration
            else:
                gpu = argv[argv.index("-f") + 1] == "mov"
                names = self.codecs if gpu else ("vp9", "opus")
                streams = [{"codec_name": name} for name in names]
                seconds = self.length if gpu else self.duration
            stdout.write(json.dumps({"streams": streams, "format": {"duration": seconds}}).encode())
        else:
            self.assertEqual(program, "ffmpeg")
            self.assertIs(stdin, self.src)
            stdin.seek(0, os.SEEK_END)
            self.encoders.append(argv[argv.index("-c:v") + 1])
            if device:
                self.gpu_command = argv
                result = self.gpu
            else:
                self.software_command = argv
                result = next(self.software)
            if callable(result):
                result(child, stdout)
            else:
                stdout.write(result)
        return nullcontext(child)

    def test_hardware_encoding_is_isolated_and_returns_checked_mp4(self):
        with patch.dict(os.environ, FFREPORT="file=private", LIBVA_DRIVERS_PATH="/tmp", DISPLAY=":7"):
            self.assertEqual(self.compress(), ("private.mp4", "video/mp4", b"mp4"))
        self.assertEqual(self.encoders, ["h264_vaapi"])
        self.assertEqual(self.updates, [(0, 0)])
        self.assertEqual(self.gpu_device, GPU)
        with patch.object(decode_worker, "confine") as confine, patch.object(os, "execve") as execute:
            decode_worker.main(["encode", *GPU, "-nostdin"])
        self.assertEqual(confine.call_args.kwargs["device"], NODE)
        path, command, env = execute.call_args.args
        self.assertEqual((path, command), ("/usr/bin/ffmpeg", ["/usr/bin/ffmpeg", "-nostdin"]))
        self.assertEqual(
            env,
            {
                "LC_ALL": "C",
                "PATH": "/usr/bin",
                "LIBVA_DRIVERS_PATH": "/usr/lib64/dri",
                "LIBVA_DRIVER_NAME": "i965",
                "MESA_SHADER_CACHE_DISABLE": "true",
                "LIBVA_MESSAGING_LEVEL": "0",
            },
        )
        cmd = self.gpu_command
        for key, value in (
            ("-vaapi_device", NODE),
            ("-hwaccel", "none"),
            ("-c:a", "aac"),
            ("-map_metadata", "-1"),
            ("-map_metadata:s", "-1"),
            ("-map_chapters", "-1"),
        ):
            self.assertEqual(cmd[cmd.index(key) + 1], value)
        self.assertIn("fps=30", cmd[cmd.index("-vf") + 1])
        self.assertTrue(cmd[cmd.index("-vf") + 1].endswith("format=nv12,hwupload"))
        self.assertEqual(cmd[-3:], ["-f", "mp4", "fd:"])

    def test_the_encoder_opens_no_other_device_and_runs_no_other_program(self):
        with patch.object(decode_worker, "confine") as confine, patch.object(os, "execve") as execute:
            for args in (
                ["encode", "/dev/dri/card0", "i965", "-h"],
                ["encode", "/dev/video0", "i965", "-h"],
                ["encode", "/dev/dri/renderD128/../card0", "i965", "-h"],
                ["encode", NODE, "/tmp/evil", "-h"],
                ["attachment", "/bin/sh", "-c", "id"],
                ["attachment", "../../tmp/evil", "-h"],
            ):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    decode_worker.main(args)
            confine.assert_not_called()
            execute.assert_not_called()

    def test_bad_hardware_outputs_are_discarded_before_software_fallback(self):
        for options in (
            {"gpu": b""},
            {"gpu": bytes(rec.MIB + 1)},
            {"gpu": bytes(2 * rec.MIB), "limit": 2 * rec.MIB},
            {"length": 0},
            {"length": 3.5},
            {"length": 4.5},
            {"length": "NaN"},
            {"codecs": ["vp9", "aac"]},
            {"codecs": ["h264"]},
            {"codecs": ["h264", "aac", "aac"]},
        ):
            with self.subTest(options=tuple(options)):
                self.assertEqual(self.compress(**options), ("private.webm", "video/webm", b"webm"))
                self.assertEqual(self.encoders, ["h264_vaapi", "libvpx-vp9"])

    def test_failed_driver_preserves_both_software_quality_attempts(self):
        def fail(child, output):
            output.write(b"partial")
            child.returncode = 1
            child.poll.return_value = 1

        big = bytes(rec.MIB + 1)
        self.assertEqual(self.compress(gpu=fail, software=(big, b"smaller"))[2], b"smaller")
        self.assertEqual(self.updates, [(0, 0), (1, 0), (2, 0)])
        with self.assertRaises(rec.RecordingTooLarge):
            self.compress(gpu=fail, software=(big, big))
        self.assertEqual(self.encoders, ["h264_vaapi", "libvpx-vp9", "libvpx-vp9"])

    def fail(self, child, output):
        output.write(b"partial")
        child.returncode = 1
        child.poll.return_value = 1

    def test_software_h264_follows_the_gpu_in_the_same_container(self):
        for encoder in ("libopenh264", "libx264"):
            with patch.object(rec, "_software_encoder", encoder):
                self.assertEqual(
                    self.compress(gpu=self.fail, software=(b"mp4",)), ("private.mp4", "video/mp4", b"mp4")
                )
            self.assertEqual(self.encoders, ["h264_vaapi", encoder])
            self.assertEqual(self.updates, [(0, 0), (1, 0)])
            cmd = self.software_command
            for key, value in (
                ("-c:a", "aac"),
                ("-pix_fmt", "yuv420p"),
                ("-profile:v", "high"),
                ("-g", "60"),
                ("-map_metadata", "-1"),
                ("-map_metadata:s", "-1"),
                ("-b:v", self.gpu_command[self.gpu_command.index("-b:v") + 1]),
            ):
                self.assertEqual(cmd[cmd.index(key) + 1], value)
            self.assertEqual(cmd[-3:], ["-f", "mp4", "fd:"])
            # FFmpeg writes a broken file if it has to move the index in a descriptor.
            self.assertNotIn("-movflags", cmd)
            self.assertEqual("-crf" in cmd, encoder == "libx264")
            self.assertEqual("-rc_mode" in cmd, encoder == "libopenh264")
            # x264 keeps to its peak for as long as a video is busy, so that has to fit the budget.
            rate, peak = (int(cmd[cmd.index(key) + 1]) for key in ("-b:v", "-maxrate"))
            self.assertEqual(peak, rate if encoder == "libx264" else rate * 6 // 5)

    def test_vp9_takes_over_where_software_h264_fails(self):
        self.enterContext(patch.object(rec, "_software_encoder", "libopenh264"))
        self.nodes.side_effect = lambda: iter([])
        big = bytes(rec.MIB + 1)
        self.assertEqual(self.compress(software=(self.fail, b"webm"))[1:], ("video/webm", b"webm"))
        self.assertEqual(self.encoders, ["libopenh264", "libvpx-vp9"])
        self.assertEqual(self.updates, [(1, 0), (1, 0)])
        self.assertEqual(self.compress(software=(big, self.fail, b"webm"))[1], "video/webm")
        self.assertEqual(self.encoders, ["libopenh264", "libopenh264", "libvpx-vp9"])
        # Too large even at the reduced size. VP9 gets one last try there.
        self.assertEqual(self.compress(software=(big, big, b"webm"))[1], "video/webm")
        self.assertEqual(self.updates, [(1, 0), (2, 0), (2, 0)])
        with self.assertRaises(rec.RecordingTooLarge):
            self.compress(software=(big, big, big))
        with self.assertRaises(ValueError):
            self.compress(software=(self.fail, self.fail))

    def test_a_long_recording_that_fits_is_never_reduced(self):
        self.video.update(codec_name="h264", avg_frame_rate="30/1")
        self.audio.update(codec_name="aac")
        self.src.truncate(40 * rec.MIB)
        self.duration = self.length = 660
        with patch.object(rec, "_software_encoder", "libopenh264"):
            self.assertIsNone(self.compress(length=660, limit=100 * rec.MIB))
            self.assertEqual(self.encoders, [])
            # Over the limit there is no other way.
            result = self.compress(length=660, software=(b"mp4",), limit=30 * rec.MIB)
            self.assertEqual(result[1:], ("video/mp4", b"mp4"))
        self.assertEqual(self.updates, [(2, 0)])

    def test_software_that_takes_too_long_is_not_followed_by_something_slower(self):
        def endless(child, output):
            child.poll.return_value = None
            child.wait.side_effect = subprocess.TimeoutExpired("ffmpeg", 1)

        self.enterContext(patch.object(rec, "_software_encoder", "libopenh264"))
        self.nodes.side_effect = lambda: iter([])
        with patch.object(rec, "time") as clock:
            clock.monotonic.side_effect = iter(range(0, 100000, 500))
            with self.assertRaises(ValueError) as error:
                self.compress(software=(endless,))
        self.assertEqual(str(error.exception), rec.ERROR)
        self.assertEqual(self.encoders, ["libopenh264"])

    def test_the_reduced_attempt_always_has_a_lower_rate(self):
        for pixels in (160 * 120, 640 * 360, 1280 * 720, 1920 * 1080, 3840 * 2160):
            for size, limit, duration in ((2, 100, 0), (2, 100, 4), (300, 100, 60), (300, 50, 600)):
                sizes = size * rec.MIB, limit * rec.MIB, duration, 1
                first, _ = rec._h264_rates(*sizes, False, pixels)
                second, _ = rec._h264_rates(*sizes, True, pixels)
                with self.subTest(pixels=pixels, sizes=sizes):
                    self.assertGreaterEqual(second, 120000)
                    if first:
                        self.assertLess(second, first)

    def test_an_encoder_counts_only_if_it_really_encodes(self):
        tried = []

        def run(program, args, src, dest, cancelled, *limits):
            encoder = args[args.index("-c:v") + 1]
            tried.append(encoder)
            self.assertEqual(os.fstat(src.fileno()).st_size, 2 * 128 * 128 * 3 // 2)
            if encoder == works:
                dest.write(b"stream")
                return True
            raise ValueError(rec.ERROR)

        with patch.object(rec, "_run", side_effect=run):
            for works in ("libx264", "libopenh264", ""):
                self.assertEqual(rec._test_h264(Event()), works)
            stop = Event()
            stop.set()
            with self.assertRaises(ValueError), patch.object(rec, "_software_encoder", None):
                rec.software_h264(stop)
        self.assertEqual(tried[:3], ["libx264", "libx264", "libopenh264"])

    def test_stalled_driver_is_terminated_and_software_takes_over(self):
        def stall(child, output):
            self.stuck = child
            child.poll.return_value = None
            child.wait.side_effect = subprocess.TimeoutExpired("ffmpeg", 1)

        with patch.object(rec, "time") as clock:
            clock.monotonic.side_effect = iter(range(0, 1000, 30))
            self.assertEqual(self.compress(gpu=stall)[2], b"webm")
        self.stuck.terminate.assert_called_once()
        self.stuck.kill.assert_called_once()

    def test_cancelled_hardware_job_never_retries(self):
        def cancel(child, output):
            output.write(b"partial")
            self.cancelled.set()
            child.poll.return_value = None

        with self.assertRaises(ValueError):
            self.compress(gpu=cancel)
        self.assertEqual(self.encoders, ["h264_vaapi"])

    def test_small_video_and_unsupported_streams_avoid_device_discovery(self):
        self.video.update(width=640, height=360)
        self.assertEqual(self.compress()[1], "video/webm")
        self.video.update(width=1920, height=1080, color_transfer="smpte2084")
        self.assertIsNone(self.compress())
        self.nodes.assert_not_called()
