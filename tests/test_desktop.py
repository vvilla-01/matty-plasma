"""Public config, per-user state, plugin UI validation and direct Mumble."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from matty.config import Config, address, normalize, validate
from matty.extra_admin import roles_for, session_row, update_info
from matty.extras import Extras, sensitive_command, valid_submission
from matty.formatting import markdown
from matty.mumble import Mumble, Opus, number, parse_number, pb
from matty.network import Transport
from matty.storage import History


class Offline(unittest.TestCase):
    def test_allowed_hosts(self):
        self.assertEqual(normalize("Example.org:443/mattermost/"), "https://example.org/mattermost")
        self.assertEqual(normalize("http://[::1]:9090"), "http://[::1]:9090")
        for value in (
            "http://example.org",
            "https://user:password@host",
            "https://site?access_token=A",
            "//bad",
            "file:///tmp/test",
            "site/../bar",
        ):
            with self.assertRaises(ValueError):
                normalize(value)

    def test_settings_export(self):
        pin = "ab" * 32
        server = dict(name="Team", url="chat.example.org", mumble="voice.example.org:64738", sha256=pin)
        data = validate({"servers": [server], "settings": {"mode": "Bigscreen", "confirmLinks": True}})
        self.assertEqual(data["servers"][0]["sha256"], pin)
        self.assertEqual(address(server["mumble"]), ("voice.example.org", 64738))
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, XDG_CONFIG_HOME=temp):
            cfg = Config(template=True)
            cfg.load(data)
            cfg.save()
            self.assertFalse(cfg.path.exists())
            path = Path(temp) / "export.json"
            cfg.save(path)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(Config(path, True).default, "https://chat.example.org")
            self.assertNotIn("password", path.read_text())

    def test_protected_export_is_checked_before_replace(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "defaults.json"
            path.write_bytes(b"untouched")
            cfg = Config(template=True)
            with (
                patch.object(Path, "read_bytes", return_value=b"user:role:matty_plasma_t:s0"),
                patch("os.getxattr", return_value=b"user:object_r:user_home_t:s0") as label,
            ):
                with self.assertRaisesRegex(FileExistsError, "new filename"):
                    cfg.save(path)
                self.assertEqual(path.read_text(), "untouched")
                label.return_value = b"user:object_r:matty_plasma_export_t:s0"
                cfg.save(path)
                self.assertIn("servers", path.read_text())
                alias = path.with_suffix(".link")
                alias.symlink_to(path)
                with self.assertRaises(FileExistsError):
                    cfg.save(alias)
                self.assertTrue(alias.is_symlink())

    def test_secrets_and_duplicates_rejected(self):
        server = {"name": "Community", "url": "https://chat.example.org"}
        for data in (
            {"servers": [dict(server, token="x")]},
            {"servers": [server, server]},
            {"servers": [dict(server, mumble="s:p@voice.example.org")]},
            {"servers": [dict(server, mumble="voice", sha256="ABC")]},
            {"settings": {"password": "x"}},
            {"settings": {"autoConnect": 1}},
        ):
            with self.assertRaises(ValueError):
                validate(data)

    def test_cache_integrity_isolation_and_wipe(self):
        site = "https://chat.example.org"
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, XDG_CACHE_HOME=temp):
            h = History(site, "me", "aa" * 32)
            h.put(
                "channel",
                [dict(id="p", message="a private message", user_id="friend", create_at=123)],
                {"friend": {"username": "tom", "email": "a@example.org"}},
            )
            self.assertNotIn(b"a private message", h.path("channel").read_bytes())
            self.assertEqual(h.directory.parent.stat().st_mode & 0o077, 0)
            self.assertEqual(h.directory.stat().st_mode & 0o077, 0)
            self.assertEqual(h.path("channel").stat().st_mode & 0o177, 0)
            self.assertEqual(h.get("channel")["people"]["friend"], {"username": "tom"})
            self.assertEqual(History(site, "me", "bb" * 32).get("channel"), {})
            self.assertEqual(History(site, "other", "aa" * 32).get("channel"), {})
            h.path("channel").write_bytes(h.path("channel").read_bytes()[:-1])
            self.assertEqual(h.get("channel"), {})
            History.wipe(site)
            self.assertFalse(h.path("channel").exists())


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_markdown_does_not_load_resources(self):
        html = markdown(
            "**Bold** :rocket: @friend ![URL](https://tracker.example/image) <img src='file:///example'>"
        )
        self.assertIn("🚀", html)
        self.assertIn("matty:@friend", html)
        self.assertNotIn("<img", html)

    def test_forms_and_commands(self):
        fields, errors = valid_submission(
            [{"name": "amount", "subtype": "number"}, {"name": "enable", "type": "bool"}],
            {"amount": "NaN", "enable": True},
        )
        self.assertIn("amount", errors)
        self.assertTrue(fields["enable"])
        self.assertTrue(sensitive_command("/say Bearer test"))
        self.assertTrue(sensitive_command("/say 0f8fad5b-d9cb-469f-a165-70867728950e"))
        self.assertFalse(sensitive_command("/help"))

    def test_integration_dialog(self):
        api = Transport(offline=True)
        api.my_id = "me"
        extra = Extras(api)
        valid = {"url": "https://example.org/callback", "dialog": {"elements": [{"name": "title"}]}}
        extra.event("open_dialog", {"dialog": json.dumps(valid)})
        self.assertEqual(extra.state["form"], valid["dialog"])
        extra.reset()
        valid["dialog"]["elements"].append({"name": "title"})
        extra.event("open_dialog", {"dialog": json.dumps(valid)})
        self.assertFalse(extra.state["form"])

    def test_account_permissions_and_session_privacy(self):
        self.assertEqual(roles_for("system_user system_admin", False), "system_user")
        self.assertNotIn("token", session_row(dict(id="s", token="private")))
        update = update_info(
            {
                "running": "4.5.0",
                "latest": "4.7.0",
                "enabled": True,
                "newer": True,
                "url": "https://foreign.invalid",
            }
        )
        self.assertFalse(update["link"])

    def test_mumble_offline_and_deaf(self):
        api = Transport(offline=True)
        api.my_id = "me"
        voice = Mumble(api, playback=False)
        voice.join("host", "alice", "password", "")
        self.assertFalse(voice.active)
        self.assertFalse(voice.password)
        self.assertTrue(voice.muted)

    def test_mumble_roster_and_moderation(self):
        voice = Mumble(Transport(offline=True), playback=False)
        for msg in (
            pb.ChannelState(channel_id=0, name="Root"),
            pb.ChannelState(channel_id=2, parent=0, name="Gaming"),
        ):
            voice._receive(7, msg.SerializeToString())
        voice._receive(9, pb.UserState(session=123, name="Alice", channel_id=2).SerializeToString())
        voice._receive(5, pb.ServerSync(session=123).SerializeToString())
        self.assertEqual(voice.channels[1]["people"][0]["name"], "Alice")
        self.assertEqual(voice.label, "Gaming")
        voice._receive(9, pb.UserState(session=123, mute=True).SerializeToString())
        self.assertTrue(voice.restricted)
        voice.toggleMute()
        self.assertTrue(voice.muted)
        voice.leave()

    def test_mumble_voice_packets(self):
        for value in (0, 1, 127, 128, 16383, 16384, 2097151, 2097152, 268435455, 268435456, 0xFFFFFFFF):
            block = number(value)
            self.assertEqual(parse_number(block, 0), (value, len(block)))
        encoded = Opus(True).convert(bytes(1920))
        self.assertEqual(len(Opus().convert(encoded)), 1920)
        with self.assertRaises(ValueError):
            Opus(True).convert(b"incomplete")
