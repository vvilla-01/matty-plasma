"""The separate media processes: what they return, survive and are refused."""

import ast
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from array import array
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage

from matty import decode_worker, decoder, live
from matty.picture_encoding import avif_ready
from matty.picture_info import probe

MATTY = Path(__file__).resolve().parents[1] / "matty"


def encoded(kind="PNG", width=60, height=40, color=Qt.red):
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(color)
    out = QBuffer()
    out.open(QIODevice.WriteOnly)
    assert image.save(out, kind)
    return bytes(out.data())


class Decoding(unittest.TestCase):
    def setUp(self):
        self.decoder = decoder.Decoder(timeout=5)
        self.addCleanup(self.decoder.close)

    def test_pictures_arrive_as_plain_scaled_pixels(self):
        kinds = [("PNG", "png"), ("JPEG", "jpeg"), ("WEBP", "webp"), ("BMP", "bmp")]
        # Optional, from kf6-kimageformats.
        kinds += [("AVIF", "avif")] * avif_ready()
        for kind, name in kinds:
            data = encoded(kind)
            self.assertEqual(probe(data), (name, 60, 40))
            image = self.decoder.picture(data, (30, 30))
            self.assertEqual((image.width(), image.height()), (30, 20))
            self.assertGreater(image.pixelColor(15, 10).red(), 240)
        self.assertEqual(self.decoder.starts, 1)

    def test_broken_pictures_do_not_end_the_helper(self):
        good = encoded()
        for data in (
            b"",
            b"text",
            good[:50],
            good[:33] + b"\xff" * 40,
            encoded(width=5000, height=10)[:40],
        ):
            self.assertTrue(self.decoder.picture(data).isNull())
        self.assertTrue(self.decoder.picture(good, pixels=100).isNull())
        self.assertFalse(self.decoder.picture(good).isNull())
        self.assertEqual(self.decoder.starts, 1)

    def test_a_picture_made_to_look_endless_is_refused_at_once(self):
        begun = time.monotonic()
        self.assertIsNone(probe(b"\xff\xd8" + b"\xff" * (16 * 1024 * 1024)))
        self.assertLess(time.monotonic() - begun, 0.5)
        padded = encoded("JPEG")
        self.assertEqual(probe(padded[:2] + b"\xff" * 9 + padded[2:]), ("jpeg", 60, 40))

    def test_a_crash_or_hang_fails_one_picture_and_starts_a_fresh_helper(self):
        good = encoded()
        self.assertFalse(self.decoder.picture(good).isNull())
        self.decoder.process.send_signal(signal.SIGSEGV)
        self.decoder.process.wait(5)
        self.assertTrue(self.decoder.picture(good).isNull())
        self.assertFalse(self.decoder.picture(good).isNull())
        self.decoder.process.send_signal(signal.SIGSTOP)
        self.decoder.link.settimeout(0.2)
        self.assertTrue(self.decoder.picture(good).isNull())
        self.assertFalse(self.decoder.picture(good).isNull())
        self.assertEqual(self.decoder.starts, 3)

    def test_replies_are_checked_before_their_memory_is_used(self):
        size = 4 * 4 * 4
        loose = os.memfd_create("test", os.MFD_ALLOW_SEALING)
        fixed = decoder.sealed(bytes(size))
        self.addCleanup(os.close, loose)
        self.addCleanup(os.close, fixed)
        os.ftruncate(loose, size)
        reply = {"w": 4, "h": 4, "alpha": False}
        for box in ((4, 4), (400, 4), 16):
            self.assertEqual(decoder._pixels(reply, fixed, box).width(), 4)
        # An answer may not be larger than what was asked for.
        for box in ((4, 3), (3, 400), 15, 0):
            with self.subTest(box=box), self.assertRaises(ValueError):
                decoder._pixels(reply, fixed, box)
        with self.assertRaises(ValueError):
            decoder._pixels(reply, loose, 16)
        for change in (
            {"w": 5},
            {"h": -4},
            {"w": "4"},
            {"w": True},
            {"w": 65535, "h": 65535},
            {"alpha": 1},
        ):
            with self.assertRaises(ValueError):
                decoder._pixels(reply | change, fixed, 2**32)

    def test_video_frame_stops_on_request(self):
        stop = threading.Event()
        stop.set()
        fd = decoder.sealed(b"\x1a\x45\xdf\xa3" + bytes(5000))
        self.addCleanup(os.close, fd)
        self.assertTrue(decoder.video_frame(fd, "matroska", cancelled=stop).isNull())
        self.assertTrue(decoder.video_frame(fd, "concat").isNull())

    def test_live_memory_that_could_shrink_is_refused(self):
        peer = live.LivePeer.__new__(live.LivePeer)
        peer.pixels = None
        message = live.live_format({"w": 4, "h": 4, "matrix": 709, "full": False})
        fd = os.memfd_create("test", os.MFD_ALLOW_SEALING)
        self.addCleanup(os.close, fd)
        os.ftruncate(fd, 24 * 3)
        with self.assertRaises(ValueError):
            peer._layout(message, fd)
        from fcntl import F_ADD_SEALS, fcntl

        fcntl(fd, F_ADD_SEALS, live._FIXED)
        peer._layout(message, fd)
        peer.pixels.close()
        for change in ({"w": 0}, {"w": 16384, "h": 16384}, {"w": 4.0}, {"w": 400}):
            peer.pixels = None
            with self.assertRaises(ValueError):
                peer._layout(message | change, fd)

    def test_the_application_reads_encoded_pictures_nowhere_else(self):
        """Only pictures that Matty ships or has just encoded itself may meet a Qt decoder."""
        readers = {"QImageReader", "fromData", "loadFromData", "QMovie", "AnimatedImage", "QMediaPlayer"}
        readers.add("QSvgRenderer")
        found = set()
        for path in MATTY.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                name = getattr(node, "attr", getattr(node, "id", ""))
                if name in readers:
                    found.add((path.name, name))
        # The self-test only looks at a screenshot it made.
        allowed = {
            ("decode_worker.py", "QImageReader"),
            ("decode_worker.py", "QSvgRenderer"),
            ("play_worker.py", "QMediaPlayer"),
            ("selinux_smoke.py", "fromData"),
        }
        self.assertEqual(found, allowed)
        for path in MATTY.glob("qml/**/*.qml"):
            self.assertNotRegex(path.read_text(), r"\b(AnimatedImage|MediaPlayer|Video) \{", path.name)


class Confinement(unittest.TestCase):
    def confined(self, code, **limits):
        """Run a few lines after the limits apply. Threads need a process of their own."""
        script = (
            "import os, socket, subprocess, sys, ctypes\n"
            "from matty.confine import confine\n"
            f"confine(read=[p for p in sys.path if p.startswith('/')], **{dict(memory=2**31, output=2**20) | limits!r})\n"
            "def refused(call, *args, **kw):\n"
            "    try: call(*args, **kw)\n"
            "    except OSError: return\n"
            "    raise SystemExit(f'{call} {args} worked')\n" + code
        )
        result = subprocess.run(
            [sys.executable, "-BsP", "-c", script],
            env=os.environ | {"PYTHONPATH": str(MATTY.parent)},
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_no_files_programs_or_connections(self):
        secret = Path(self.enterContext(tempfile.TemporaryDirectory())) / "token"
        secret.write_text("secret")
        code = (
            f"refused(open, {str(secret)!r})\n"
            f"refused(open, {str(secret)!r}, 'w')\n"
            "refused(open, '/tmp/matty-new', 'w')\n"
            "refused(subprocess.Popen, ['/usr/bin/true'])\n"
            "refused(os.kill, os.getppid(), 0)\n"
            "refused(os.unshare, os.CLONE_NEWUSER)\n"
            "refused(open, f'/proc/{os.getppid()}/environ')\n"
            "open('/etc/passwd').read()\n"
        )
        kinds = "[(f, t) for f in (socket.AF_UNIX, socket.AF_INET, socket.AF_INET6) for t in (1, 2)]"
        self.confined(code + f"for kind in {kinds}: refused(socket.socket, *kind)\n")

    def test_a_helper_stays_one_process_and_leaves_others_alone(self):
        code = (
            "import resource, signal, threading\n"
            "refused(os.fork)\n"
            "thread = threading.Thread(target=print)\n"
            "thread.start()\n"
            "thread.join()\n"
            "libc = ctypes.CDLL(None, use_errno=True)\n"
            "refused(resource.prlimit, os.getppid(), resource.RLIMIT_CPU, (1, 1))\n"
            "refused(os.setpriority, os.PRIO_PROCESS, os.getppid(), 19)\n"
            "refused(os.sched_setscheduler, os.getppid(), os.SCHED_BATCH, os.sched_param(0))\n"
            "refused(socket.socketpair, socket.AF_UNIX, socket.SOCK_DGRAM)\n"
            # Anonymous memory needs no mapping, so no other limit would count it.
            "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n"
            "refused(os.ftruncate, os.memfd_create('large'), 2**20 + 1)\n"
            "kept = []\n"
            "try:\n"
            "    while len(kept) < 100: kept.append(os.memfd_create('many'))\n"
            "except OSError: pass\n"
            "assert len(kept) < 64\n"
        )
        for network in (False, True):
            self.confined(code, network=network, files=64)

    def test_helpers_end_with_the_application_but_not_with_a_thread_that_asked(self):
        code = (
            "import os, signal, threading, time\n"
            "from matty import decoder\n"
            "from test_decoder import encoded\n"
            "good = encoded()\n"
            "def ask(): assert not decoder.pictures.picture(good).isNull()\n"
            "for _ in range(2):\n"
            "    thread = threading.Thread(target=ask)\n"
            "    thread.start()\n"
            "    thread.join()\n"
            "assert decoder.pictures.starts == 1\n"
            # As a broken helper would, it ignores the closed connection.
            "helper = decoder.pictures.process\n"
            "helper.send_signal(signal.SIGSTOP)\n"
            "print(helper.pid, flush=True)\n"
            "os.kill(os.getpid(), signal.SIGKILL)\n"
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c", code],
            env=os.environ | {"PYTHONPATH": f"{MATTY.parent}:{MATTY.parent}/tests"},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)
        end = time.monotonic() + 5
        while Path(f"/proc/{int(result.stdout)}/cmdline").exists() and time.monotonic() < end:
            # Whoever adopted it may not collect it at once.
            state = Path(f"/proc/{int(result.stdout)}/stat").read_text().rpartition(")")[2].split()[0]
            if state == "Z":
                break
            time.sleep(0.02)
        else:
            self.assertLess(time.monotonic(), end, "The helper outlived the application.")

    def test_an_attachment_reaches_ffmpeg_with_the_same_limits(self):
        # Playlists name other files. FFmpeg must not be able to open them, whatever its options say.
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        secret = temp / "secret.wav"
        with wave.open(str(secret), "wb") as track:
            track.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            track.writeframes(bytes(16000))
        command, env = decoder.helper("matty-plasma-media", "decode_worker")
        options = ["-v", "error", "-nostdin", "-f", "wav", "-i"]
        results = []
        for source, target in (("fd:", "fd:"), (str(secret), "fd:"), ("fd:", str(temp / "new.wav"))):
            with open(secret, "rb") as stdin, tempfile.TemporaryFile() as out:
                result = subprocess.run(
                    [*command, "attachment", "ffmpeg", *options, source, "-f", "wav", target],
                    stdin=stdin,
                    stdout=out,
                    stderr=subprocess.PIPE,
                    env=env,
                    timeout=30,
                )
                results.append((result.returncode == 0, os.fstat(out.fileno()).st_size > 16000))
        self.assertEqual(results, [(True, True), (False, False), (False, False)])
        self.assertEqual([p.name for p in temp.iterdir()], ["secret.wav"])

    def test_one_device_is_all_that_can_be_opened_for_writing(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("device", "other"):
            (folder / name).write_text("")
        self.confined(
            f"open({str(folder / 'device')!r}, 'r+b').close()\n"
            f"refused(open, {str(folder / 'other')!r}, 'r+b')\n"
            f"refused(open, {str(folder / 'new')!r}, 'wb')\n"
            f"refused(os.unlink, {str(folder / 'device')!r})\n"
            "refused(socket.socket, socket.AF_INET, socket.SOCK_DGRAM)\n",
            device=str(folder / "device"),
        )

    def test_a_voice_call_connects_to_the_sound_server_and_no_other_socket(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("sound", "other"):
            listener = socket.socket(socket.AF_UNIX)
            self.addCleanup(listener.close)
            listener.bind(str(folder / name))
            listener.listen()
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)
        self.confined(
            "import ctypes\n"
            f"socket.socket(socket.AF_UNIX).connect({str(folder / 'sound')!r})\n"
            # Connecting out is allowed, waiting for others is not.
            f"socket.create_connection(('127.0.0.1', {listener.getsockname()[1]})).close()\n"
            "own = socket.socket()\n"
            "refused(own.listen)\n"
            # Landlock knows socket paths since version 9. Before that SELinux alone tells them apart.
            "if ctypes.CDLL(None).syscall(444, None, 0, 1) >= 9:\n"
            f"    refused(socket.socket(socket.AF_UNIX).connect, {str(folder / 'other')!r})\n",
            network=True,
            tcp=True,
            sound=str(folder / "sound"),
        )

    def test_a_live_stream_gets_datagrams_only(self):
        self.confined(
            "with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp: udp.bind(('127.0.0.1', 0))\n"
            "refused(socket.socket, socket.AF_INET, socket.SOCK_STREAM)\n"
            "refused(socket.socket, socket.AF_INET6, socket.SOCK_STREAM)\n"
            "refused(socket.socket, socket.AF_UNIX, socket.SOCK_STREAM)\n"
            "refused(socket.socket, socket.AF_NETLINK, socket.SOCK_RAW, 16)\n"
            "refused(subprocess.Popen, ['/usr/bin/true'])\n",
            network=True,
        )

    def test_limits_need_a_single_thread(self):
        stop = threading.Event()
        thread = threading.Thread(target=stop.wait)
        thread.start()
        try:
            from matty.confine import confine

            with self.assertRaises(RuntimeError):
                confine(memory=1, output=1)
        finally:
            stop.set()
            thread.join()

    def test_helpers_get_no_session_environment(self):
        with patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS="unix:path=/x", XDG_RUNTIME_DIR="/run/user/1"):
            _, env = decoder.helper("matty-plasma-media", "decode_worker")
        self.assertFalse(
            env.keys() - {"PATH", "HOME", "LC_ALL", "QT_QPA_PLATFORM", "LD_LIBRARY_PATH", "PYTHONPATH"}
        )

    def test_the_picture_helper_compiles_no_patterns(self):
        """SELinux refuses the memory for it, and would write that down at every start of the TV home."""

        class Stop(Exception):
            pass

        def pictures(_link):
            seen.append(os.environ.get("QT_ENABLE_REGEXP_JIT"))
            raise Stop

        seen = []
        with (
            patch.dict(os.environ),
            patch.object(decode_worker.socket, "socket"),
            patch.object(decode_worker.os, "dup", return_value=0),
            patch.object(decode_worker, "Pictures", pictures),
            self.assertRaises(Stop),
        ):
            os.environ.pop("QT_ENABLE_REGEXP_JIT", None)
            decode_worker.main(["pictures"])
        self.assertEqual(seen, ["0"])

    def test_live_messages_are_checked(self):
        heard = []
        peer = live.LivePeer.__new__(live.LivePeer)
        peer.event = lambda *event: heard.append(event)
        peer.once = set()
        peer._message({"op": "failed", "why": "<b>anything</b>"}, array("i"))
        self.assertEqual(heard, [("failed", live.STOPPED)])
        for text in ("GET / HTTP/1.1", "v=0\nz=\u00e9", "v=0\n" + "a" * 65536):
            with self.assertRaises(ValueError):
                peer._message({"op": "offer", "sdp": text}, array("i"))
