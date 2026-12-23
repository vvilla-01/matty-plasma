"""Synthetic session boundaries, no devices or real account data."""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from matty import voice_peer
from matty.__main__ import protect_session
from matty.voice import voice_command
from matty.voice_peer import sound_socket
from matty.whep import playback_answer

SITE = "https://mattermost.example"
DESCRIPTION = b"v=0\r\nm=video 9 UDP/TLS/RTP/SAVPF 96\r\n"
CANDIDATE = b"a=candidate:1 1 UDP 1 10.1.2.3 5000 typ host\r\n"


class MediaBoundaries(unittest.TestCase):
    def test_portal_startup_watches_registration_before_protection(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
        from PySide6.QtDBus import QDBusPendingCallWatcher
        from PySide6.QtWidgets import QApplication

        class Pending(QObject):
            finished = Signal(QObject)

            def isFinished(self):
                return False

        self.qt = QApplication.instance() or QApplication([])
        app = Mock()
        app.platformName.return_value = "wayland"
        events = []
        first, registry = Pending(), Pending()
        complete = Mock()
        complete.isFinished.return_value = True

        def dispatch(target, kind):
            self.assertIs(target, app)
            self.assertEqual(kind, QEvent.Type.MetaCall)
            events.append("queued")
            app.findChildren.return_value = [complete, first, registry]
            QTimer.singleShot(0, lambda: first.finished.emit(first))
            QTimer.singleShot(15, registered)

        def registered():
            events.append("registered")
            registry.finished.emit(registry)

        app.sendPostedEvents.side_effect = dispatch
        with (
            patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS="unix:path=/mock"),
            patch("PySide6.QtDBus.QDBusConnection") as dbus,
            patch("matty.__main__.disable_dumping", side_effect=lambda: events.append("protect")),
        ):
            protect_session(app)
            self.assertEqual(events, ["queued", "registered", "protect"])
            app.findChildren.assert_called_once_with(
                QDBusPendingCallWatcher, options=Qt.FindDirectChildrenOnly
            )
            complete.finished.connect.assert_not_called()
            dbus.sessionBus.assert_not_called()

    def test_portal_is_optional_and_stalled_reply_does_not_prevent_protection(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        self.qt = QApplication.instance() or QApplication([])
        app = Mock()
        app.platformName.return_value = "xcb"
        with (
            patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS="unix:path=/mock"),
            patch("matty.__main__.disable_dumping") as protect,
            patch("PySide6.QtCore.QTimer", wraps=QTimer) as timer,
        ):
            app.findChildren.return_value = []
            protect_session(app)
            timer.assert_not_called()
            stalled = Mock()
            stalled.isFinished.return_value = False
            app.findChildren.return_value = [stalled]
            protect_session(app)
            self.assertEqual(timer.call_args.kwargs["interval"], 500)
            del os.environ["DBUS_SESSION_BUS_ADDRESS"]
            protect_session(app)
            self.assertEqual(app.sendPostedEvents.call_count, 2)
            self.assertEqual(protect.call_count, 3)

    def test_portal_startup_error_still_disables_dumping(self):
        app = Mock()
        app.platformName.return_value = "wayland"
        app.sendPostedEvents.side_effect = RuntimeError("Qt error")
        with (
            patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS="unix:path=/mock"),
            patch("matty.__main__.disable_dumping") as protect,
            self.assertRaises(RuntimeError),
        ):
            protect_session(app)
        protect.assert_called_once_with()

    def test_only_the_sound_server_reaches_the_voice_helper(self):
        with patch.dict(
            os.environ,
            PULSE_SERVER="unix:/mock",
            XDG_RUNTIME_DIR="/run/mock",
            GST_REGISTRY="/private/mock.bin",
            HTTP_PROXY="http://proxy.example",
            MATTY_TEST_TOKEN="synthetic",
            DBUS_SESSION_BUS_ADDRESS="unix:/mock",
        ):
            command, env = voice_command()
            self.assertEqual(env.value("PULSE_SERVER"), "unix:/mock")
            self.assertEqual(sound_socket(env.value("PULSE_SERVER")), "/mock")
            hidden = "GST_REGISTRY HTTP_PROXY MATTY_TEST_TOKEN DBUS_SESSION_BUS_ADDRESS XDG_RUNTIME_DIR"
            for key in hidden.split():
                self.assertFalse(env.contains(key))
            self.assertNotIn("--tcp", command)
            self.assertEqual(voice_command(tcp=True)[0], [*command, "--tcp"])
            del os.environ["PULSE_SERVER"]
            self.assertEqual(voice_command()[1].value("PULSE_SERVER"), "unix:/run/mock/pulse/native")
        # Never a server on another computer.
        for server in ("tcp:sound.example", "sound.example", ""):
            self.assertEqual(sound_socket(server), "")
        with (
            patch.dict(os.environ, PULSE_SERVER="tcp:sound.example"),
            patch.object(voice_peer, "load_gst"),
            patch.object(voice_peer, "confine", side_effect=AssertionError("Started")),
            patch.object(voice_peer, "send") as sent,
        ):
            voice_peer.main([])
        sent.assert_called_once_with(error=voice_peer.ELSEWHERE)

    def test_playback_accepts_local_server_only_for_loopback_ice(self):
        answer = DESCRIPTION + CANDIDATE.replace(b"10.1.2.3", b"127.0.0.1")
        self.assertIn("127.0.0.1", playback_answer(answer, "http://127.0.0.1:8000"))
        with self.assertRaises(ValueError):
            playback_answer(answer, SITE)

    def test_playback_only_passes_valid_udp_addresses(self):
        for other in (
            CANDIDATE.replace(b"UDP", b"TCP"),
            *(
                CANDIDATE.replace(b"10.1.2.3", address)
                for address in (
                    b"fe80::1",
                    b"::1",
                    b"::ffff:127.0.0.1",
                    b"0.0.0.0",
                    b"169.254.1.1",
                    b"224.0.0.1",
                )
            ),
        ):
            self.assertEqual(
                playback_answer(DESCRIPTION + other + CANDIDATE, SITE), (DESCRIPTION + CANDIDATE).decode()
            )
            with self.assertRaises(ValueError):
                playback_answer(DESCRIPTION + other, SITE)

    def test_bad_or_unexpected_playback_description(self):
        for answer in (
            DESCRIPTION + CANDIDATE * 129,
            DESCRIPTION + CANDIDATE + b"m=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n",
            DESCRIPTION + CANDIDATE + b"\x00",
            DESCRIPTION + CANDIDATE.replace(b"5000", b"65536"),
            DESCRIPTION + CANDIDATE.replace(b"10.1.2.3", b"remote.example"),
        ):
            with self.assertRaises(ValueError):
                playback_answer(answer, SITE)

    @unittest.skipUnless(sys.platform == "linux", "Linux process attribute")
    def test_dumping_is_disabled_in_a_separate_process(self):
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import ctypes; from matty.process_security import disable_dumping; "
                "disable_dumping(); raise SystemExit(ctypes.CDLL(None).prctl(3, 0, 0, 0, 0))",
            ],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
            timeout=10,
        )
