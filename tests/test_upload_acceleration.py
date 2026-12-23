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
                if callable(self.gpu):
                    self.gpu(child, stdout)
                else:
                    stdout.write(self.gpu)
            else:
                stdout.write(next(self.software))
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
