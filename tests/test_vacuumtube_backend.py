"""Check the VacuumTube and Spotify bridge without playing real media."""

import os
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QUrl

from data import vacuumtube as broker
from matty import vacuumtube as tube
from matty.formatting import SPOTIFY_KINDS

VIDEO = "abc123_X-Yz"
WATCH = "https://www.youtube.com/watch?v=" + VIDEO
PLAYLIST = "https://www.youtube.com/playlist?list=PLFgquLnL59alCl_2TQvOiD5Vgm1hCaGSI"


class VacuumTube(unittest.TestCase):
    def test_only_supported_links_get_canonical_destinations(self):
        for source, expected in (
            ("https://youtu.be/" + VIDEO + "?si=tracking&t=1m5s", WATCH + "&t=65s"),
            ("https://youtube.com/shorts/" + VIDEO, WATCH),
            ("https://www.youtube-nocookie.com/embed/" + VIDEO + "?start=10", WATCH + "&t=10s"),
            ("https://m.youtube.com/live/" + VIDEO, WATCH),
            ("https://music.youtube.com/watch?v=" + VIDEO, WATCH),
            (PLAYLIST + "&utm=tracking", PLAYLIST),
            ("https://www.youtu.be/" + VIDEO, WATCH),
            ("https://m.youtube.com/@matty/videos?si=ref", "https://www.youtube.com/@matty/videos"),
            ("https://youtube.com/", "https://www.youtube.com/"),
        ):
            self.assertEqual(tube.destination(QUrl(source)), expected)
        for source in (
            WATCH.replace("www.", "user@"),
            WATCH.replace(".com/", ".com.example/"),
            WATCH.replace(".com/", ".com:8443/"),
            WATCH + "&v=" + VIDEO,
            WATCH[:-1],
            "https://youtube.com/@test/redirect",
            "https://youtube.com:1234/@test",
            "https://youtube.com/redirect?q=" + WATCH,
            "file:///tmp/clip",
        ):
            self.assertEqual(tube.destination(QUrl(source)), "")

    def test_lookup_is_async_deduplicated_and_refreshable(self):
        with (
            patch.object(tube.player, "_request", return_value=True) as request,
            patch.object(tube.player, "_present", False),
            patch.object(tube.player, "_checking", False),
            patch.object(tube.player, "_callbacks", []),
            patch.object(tube.player, "_expires", 0),
        ):
            notify = Mock()
            self.assertFalse(tube.available(notify))
            self.assertFalse(tube.available(notify, refresh=True))
            self.assertTrue(tube.checking())
            request.assert_called_once()
            notify.assert_not_called()
            request.call_args.args[2](True)
            notify.assert_called_once()
            self.assertTrue(tube.available())
            self.assertFalse(tube.checking())
            self.assertFalse(tube.launch(QUrl("https://example.org")))
            request.assert_called_once()
            self.assertTrue(tube.launch(QUrl(WATCH + "&si=tracking")))
            self.assertEqual(request.call_args.args[:2], ("Launch", [WATCH]))
            tube.available(notify, refresh=True)
            request.call_args.args[2](False)
            self.assertEqual(notify.call_count, 2)
            self.assertFalse(tube.launch(QUrl(WATCH)))

    def test_broker_checks_uid_and_selinux_credentials(self):
        bus = Mock()
        fields = {"UnixUserID": os.getuid()}
        bus.call_sync.return_value.unpack.return_value = (fields,)
        with patch.object(broker.selinux, "is_selinux_enabled", return_value=1) as enabled:
            self.assertFalse(broker.allowed(bus, ":1.2"))
            fields["LinuxSecurityLabel"] = b"user_u:user_r:matty_plasma_bus_t:s0"
            self.assertTrue(broker.allowed(bus, ":1.2"))
            fields["LinuxSecurityLabel"] = b"user_u:user_r:other_t:s0"
            self.assertFalse(broker.allowed(bus, ":1.2"))
            enabled.return_value = 0
            self.assertTrue(broker.allowed(bus, ":1.2"))
            fields["UnixUserID"] += 1
            self.assertFalse(broker.allowed(bus, ":1.2"))

    def test_broker_does_its_own_validation_and_uses_fixed_arguments(self):
        with (
            patch.object(broker.subprocess, "run") as query,
            patch.object(broker.subprocess, "Popen") as run,
        ):
            for bad in (
                "--command=sh",
                "https://example.org",
                WATCH + "&si=tracking",
                WATCH + "&t=86401s",
                WATCH + "\n",
                WATCH + ";x",
                PLAYLIST + "/../",
            ):
                self.assertFalse(broker.launch(bad))
            query.assert_not_called()
            run.assert_not_called()
            query.return_value.returncode = 0
            query.return_value.stdout = b"app/rocks.shy.VacuumTube.Other/x86_64/stable"
            self.assertFalse(broker.launch(WATCH))
            run.assert_not_called()
            query.return_value.stdout = b"app/rocks.shy.VacuumTube/x86_64/stable"
            run.return_value.wait.return_value = 0
            for target in (
                WATCH,
                WATCH + "&t=86400s",
                PLAYLIST,
                "https://www.youtube.com/@matty/videos",
                "https://www.youtube.com/",
            ):
                self.assertTrue(broker.launch(target))
                self.assertEqual(
                    run.call_args.args[0], ["/usr/bin/flatpak", "run", "rocks.shy.VacuumTube", "--", target]
                )
                self.assertFalse(run.call_args.kwargs.get("shell"))


class SpotifyBroker(unittest.TestCase):
    song = "spotify:track:4uLU6hMCjMI75M1A2tKUQC"

    def setUp(self):
        self.allowed = self.enterContext(patch.object(broker, "allowed", return_value=True))
        self.query = self.enterContext(patch.object(broker.subprocess, "run"))
        self.query.return_value.returncode = 0
        self.query.return_value.stdout = b"app/com.spotify.Client/x86_64/stable\n"
        self.run = self.enterContext(patch.object(broker.subprocess, "Popen"))
        self.run.return_value.wait.return_value = 0

    def call(self, method, uri=None):
        params = broker.GLib.Variant("()", ()) if uri is None else broker.GLib.Variant("(s)", (uri,))
        invocation = Mock()
        broker.receive(None, ":1.2", "/VacuumTube", broker.SERVICE, method, params, invocation)
        invocation.return_value.assert_called_once()
        return invocation.return_value.call_args.args[0].unpack()[0]

    def test_exact_dbus_signatures_and_credential_gate(self):
        node = broker.Gio.DBusNodeInfo.new_for_xml(broker.XML)
        interface = node.interfaces[0]
        self.assertEqual(interface.name, broker.SERVICE)
        self.assertEqual(
            {
                method.name: (
                    "".join(a.signature for a in method.in_args),
                    "".join(a.signature for a in method.out_args),
                )
                for method in interface.methods
            },
            {
                "Available": ("", "b"),
                "Launch": ("s", "b"),
                "SpotifyAvailable": ("", "b"),
                "SpotifyLaunch": ("s", "b"),
            },
        )
        self.allowed.return_value = False
        self.assertFalse(self.call("SpotifyAvailable"))
        self.assertFalse(self.call("SpotifyLaunch", self.song))
        self.assertEqual(self.allowed.call_count, 2)
        self.query.assert_not_called()
        self.run.assert_not_called()

    def test_spotify_canonical_objects_only(self):
        self.assertTrue(self.call("SpotifyAvailable"))
        self.assertEqual(
            self.query.call_args.args[0], ["/usr/bin/flatpak", "info", "--show-ref", "com.spotify.Client"]
        )
        self.run.assert_not_called()
        for kind in SPOTIFY_KINDS:
            uri = self.song.replace("track", kind)
            self.assertTrue(self.call("SpotifyLaunch", uri))
            self.assertEqual(
                self.run.call_args.args[0], ["/usr/bin/flatpak", "run", "com.spotify.Client", uri]
            )
            self.assertFalse(self.run.call_args.kwargs.get("shell"))
        self.assertEqual(self.run.call_count, 8)

    def test_validation_precedes_probe_and_services_do_not_cross(self):
        for invalid in (
            "",
            WATCH,
            "https://open.spotify.com/track/" + self.song[-22:],
            "--command=sh",
            self.song.replace("track", "user"),
            self.song.replace("track", "TRACK"),
            self.song[:-1],
            self.song + "a",
            self.song[:-1] + "é",
            self.song[:-1] + "_",
            self.song + "?si=tracking",
            self.song + ":extra",
            self.song + "\n",
            self.song + " --command=sh",
            self.song + "x" * 150,
        ):
            self.assertFalse(self.call("SpotifyLaunch", invalid), invalid)
        self.assertFalse(self.call("Launch", self.song))
        self.query.assert_not_called()
        self.run.assert_not_called()
        for ref in (
            b"app/rocks.shy.VacuumTube/x86_64/stable",
            b"app/com.spotify.Client.Other/x86_64/stable",
        ):
            self.query.return_value.stdout = ref
            self.assertFalse(self.call("SpotifyAvailable"))
            self.assertFalse(self.call("SpotifyLaunch", self.song))
        self.run.assert_not_called()
        self.query.side_effect = FileNotFoundError()
        self.assertFalse(self.call("SpotifyAvailable"))
