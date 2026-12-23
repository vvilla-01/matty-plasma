"""Cross-qube routing, stale decisions and view-only file transport."""

import fcntl
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QUrl

from data import qubes as broker
from matty import qubes
from matty.config import DEFAULTS, Config, validate

if __package__:
    from . import test_session as fixture
else:
    import test_session as fixture


class Routes(unittest.TestCase):
    def test_offline_round_trip_and_guards(self):
        routes = dict(
            qubesWeb="@dispvm:browser-x", qubesMedia="media", qubesYouTube="@dispvm", qubesDocuments=""
        )
        with tempfile.TemporaryDirectory() as area:
            path = Path(area) / "defaults.json"
            template = Config(template=True)
            template.load(validate({"settings": routes}))
            path.write_bytes(template.public())
            exported = json.loads(path.read_text())
            restored = Config(path, template=True)
            for key, route in routes.items():
                self.assertEqual(exported["settings"][key], route)
                self.assertEqual(restored.settings[key], route)
        for target in (
            "@dispvm:",
            "dom0",
            "@dispvm:DOM0",
            "Domain-0",
            "default",
            "x-dm",
            "@adminvm",
            "--",
            "a\nb",
            "a" * 32,
            "0x",
            "a b",
            "../work",
            None,
            True,
        ):
            with self.subTest(target=target), self.assertRaises(ValueError):
                validate({"settings": {"qubesWeb": target}})
            if isinstance(target, str):
                self.assertFalse(broker.valid_target(target))
        self.assertEqual(broker.SUFFIXES, qubes.MEDIA | qubes.DOCUMENTS)
        self.assertEqual(broker.MAX_FILE, qubes.LIMIT)

    def test_default_inheritance_and_no_host_confusion(self):
        settings = dict(DEFAULTS, disposableLinks=True)

        def route(url):
            return qubes.url_target(settings, QUrl(url, QUrl.ParsingMode.StrictMode))

        video = "https://youtu.be/fjEtMxir3xI?t=90"
        self.assertEqual(route(video), "@dispvm")
        settings["qubesWeb"] = "browser"
        self.assertEqual(route(video), "browser")
        self.assertEqual(qubes.destination(settings, "qubesDocuments"), "@dispvm")
        settings["qubesMedia"] = "@dispvm:player"
        self.assertEqual(route(video), "@dispvm:player")
        settings["qubesYouTube"] = "video"
        for link in (
            video,
            "https://music.youtube.com/watch?v=YT",
            "https://www.youtube.com/@channel",
            "https://youtube.com/shorts/x",
        ):
            self.assertEqual(route(link), "video")
        for host in ("open.spotify.com", "www.twitch.tv", "clips.twitch.tv"):
            self.assertEqual(route("https://" + host + "/id"), "@dispvm:player")
        for link in (
            "https://youtube.com.evil.example",
            "https://evil.example/?host=youtu.be",
            "https://youtube.com:8080/",
            "https://example.org/news.pdf",
        ):
            self.assertEqual(route(link), "browser")
        for link in (
            "https://a@youtube.com",
            "file:///tmp/file",
            "javascript:alert(1)",
            "https://",
            "https://a.invalid/" + "x" * 8192,
        ):
            self.assertFalse(route(link))
        settings["disposableLinks"] = False
        self.assertFalse(route(video))

    def test_transfer_seals_data_and_uses_no_file_path(self):
        with patch("matty.qubes._request", return_value=True) as call:
            self.assertTrue(qubes.send_file("@dispvm", "pdf", b"view only", None))
            method, (target, suffix, handle), _ = call.call_args.args
            self.assertEqual((method, target, suffix), ("OpenFile", "@dispvm", "pdf"))
            fd = handle.fileDescriptor()
            self.assertEqual(os.pread(fd, 9, 0), b"view only")
            self.assertEqual(fcntl.fcntl(fd, fcntl.F_GET_SEALS) & broker.SEALS, broker.SEALS)
            with self.assertRaises(PermissionError):
                os.pwrite(fd, b"test", 0)


class Transfer(unittest.TestCase):
    make_client = fixture.SessionTests.make_client
    tearDown = fixture.SessionTests.tearDown
    until = fixture.SessionTests.until
    login = fixture.SessionTests.login

    @classmethod
    def setUpClass(cls):
        fixture.SessionTests.setUpClass()
        cls.app = fixture.SessionTests.app

    def setUp(self):
        fixture.SessionTests.setUp(self)
        self.files = [
            dict(id="file1", name="Paper.PDF", mime_type="application/pdf"),
            dict(id="file2", name="voice.ogg", mime_type="audio/ogg", size=5),
        ]
        self.server.messages["hello"] = dict(
            fixture.HELLO, metadata={"files": self.files}, file_ids=["file1", "file2"]
        )
        self.client.settings.update(
            disposableLinks=True, confirmLinks=False, qubesDocuments="@dispvm:reader", qubesMedia="other"
        )
        self.login()
        self.prompts = []
        self.q = self.client.qubes
        self.q.confirmFile.connect(lambda *args: self.prompts.append(args))
        self.transfer = self.enterContext(patch("matty.qubes.send_file", return_value=True))

    def test_attachment_confirmation_download_and_target(self):
        self.q.ask("hello", "file1")
        self.assertIn("reader", self.prompts[0][0])
        self.assertFalse(any(row[1] == "/files/file1" for row in self.server.calls))
        self.q.cancel()
        self.q.accept()
        self.transfer.assert_not_called()
        self.q.ask("hello", "file1")
        self.q.accept()
        self.until(lambda: not self.client.api.replies)
        self.transfer.assert_called_once_with(
            "@dispvm:reader", "pdf", b"example attachment", self.q._result
        )
        self.q.ask("hello", "file2")
        self.assertIn("keep a copy", self.prompts[-1][1])
        with patch.object(self.client, "req") as fetch:
            self.q.accept()
            fetch.call_args.args[2](b"audio", "")
        self.transfer.assert_called_with("other", "ogg", b"audio", self.q._result)

    def test_deny_unrelated_changed_and_stale_attachments(self):
        c = self.client
        self.q.ask("hello", "unrelated")
        self.q.ask("elsewhere", "file1")
        self.q.ask("hello", "../../file1")
        media = c.raw["hello"]["metadata"]["files"][1]
        media["name"] = "evil.desktop"
        self.q.ask("hello", "file2")
        media.update(name="music.mp3", mime_type="application/pdf")
        self.q.ask("hello", "file2")
        self.assertFalse(self.prompts)
        with patch.object(c, "req") as fetch:
            self.q.ask("hello", "file1")
            c.settings["qubesDocuments"] = "changed"
            self.q.accept()
            fetch.assert_not_called()
            self.q.ask("hello", "file1")
            self.q.accept()
            late = fetch.call_args.args[2]
            c.settings["disposableLinks"] = False
            late(b"private", "")
            c.settings["disposableLinks"] = True
            self.q.ask("hello", "file1")
            self.q.accept()
            late = fetch.call_args.args[2]
            c.selectChannel("direct")
            late(b"private", "")
        self.transfer.assert_not_called()

    def test_broker_failure_never_falls_back_to_local_handlers(self):
        url = "https://www.youtube.com/watch?v=fjEtMxir3xI&t=30"
        with (
            patch("matty.qubes._request", return_value=False) as bridge,
            patch("matty.client.QDesktopServices.openUrl") as local,
            patch("matty.vacuumtube.available") as player,
        ):
            self.client.openPostLink(url)
            bridge.assert_called_once_with("OpenURL", ["other", url], self.q._result)
            player.assert_not_called()
            local.assert_not_called()
            self.assertIn("Qubes", self.feedback[-1])
            bridge.reset_mock()
            self.client.launch("https://secret@www.youtube.com")
            self.client._template = True
            self.client.launch(url)
            self.q.ask("hello", "file1")
            self.assertFalse(self.prompts)
            bridge.assert_not_called()
            self.client._template = False
