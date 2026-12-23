"""The real files helper with a portal that answers for the person."""

import json
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

from matty import appearance, files_worker
from matty.files import Files, receive, send
from matty.local_files import open_chosen

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("dbus-daemon"), "dbus-daemon is not installed")
class Helper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.temp / "home"
        (self.home / "Downloads").mkdir(parents=True)
        self.photo = self.home / "Holiday photo.jpg"
        self.photo.write_bytes(b"pixels")
        self.secret = self.home / ".secret"
        self.secret.write_bytes(b"key")
        config = self.temp / "session.conf"
        config.write_text(
            f"<busconfig><type>session</type><listen>unix:path={self.temp}/bus</listen>"
            '<policy context="default"><allow send_destination="*"/><allow receive_sender="*"/>'
            '<allow own="*"/></policy></busconfig>'
        )
        self.start(
            "dbus-daemon", f"--config-file={config}", "--nofork", "--print-address"
        ).stdout.readline()
        self.enterContext(
            patch.dict(
                os.environ,
                HOME=str(self.home),
                XDG_CONFIG_HOME=str(self.home / ".config"),
                XDG_CACHE_HOME=str(self.home / ".cache"),
                DBUS_SESSION_BUS_ADDRESS=f"unix:path={self.temp}/bus",
            )
        )
        offers = {
            "good": [str(self.photo)],
            "hidden": [str(self.photo), str(self.secret)],
            "gone": [str(self.home / "gone")],
            "none": [],
        }
        self.portal = self.start(
            sys.executable, "-B", str(ROOT / "tests/fake_portal.py"), json.dumps(offers)
        )
        for _ in range(2):
            self.assertIn("ready", self.shown())
        self.files = Files()
        self.addCleanup(self.stop)
        self.answers = []

    def start(self, *command):
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.kill)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.stdin.close)
        return process

    def stop(self):
        process = self.files.process
        self.files.close()
        if process:
            process.wait(10)

    def shown(self):
        """What the portal reports next."""
        return json.loads(self.portal.stdout.readline())

    def answer(self, code, *paths):
        self.portal.stdin.write((json.dumps([code, [Path(p).as_uri() for p in paths]]) + "\n").encode())
        self.portal.stdin.flush()

    def heard(self, *answer):
        self.answers.append(answer)

    def wait(self, count=1):
        until = time.monotonic() + 10
        while len(self.answers) < count:
            self.assertLess(time.monotonic(), until, "The helper did not answer.")
            self.app.processEvents()
            time.sleep(0.005)
        return self.answers.pop(0)

    def test_only_the_chosen_files_are_opened(self):
        self.files.choose("attachments", self.heard, str(self.home / "Downloads"))
        dialog = self.shown()
        self.assertEqual((dialog["method"], dialog["title"]), ("OpenFile", "Attach files to your message"))
        self.assertEqual(dialog["options"]["current_folder"], str(self.home / "Downloads") + "\0")
        self.assertEqual(self.files.dialogs, 1)
        self.files.choose("picture", self.heard)
        self.assertEqual(self.wait(), ([], files_worker.OCCUPIED))
        self.answer(0, self.photo)
        picked, error = self.wait()
        self.assertFalse(error or self.files.dialogs)
        self.assertEqual(
            [(f.name, f.folder, f.read()) for f in picked], [(self.photo.name, str(self.home), b"pixels")]
        )
        with self.assertRaises(OSError):
            os.write(picked[0].fd, b"x")
        link = self.home / "link.jpg"
        link.symlink_to(self.secret)
        for code, paths, message in (
            (1, [], ""),
            (2, [], files_worker.NO_DIALOG),
            (0, [link], "Links"),
            (0, [self.home], "Folders"),
            (0, [self.home / "gone"], "Could not open"),
        ):
            with self.subTest(paths=paths):
                self.files.choose("picture", self.heard)
                self.assertEqual(self.shown()["options"]["multiple"], False)
                self.answer(code, *paths)
                picked, error = self.wait()
                self.assertFalse(picked)
                self.assertIn(message, error)
                self.assertEqual(bool(message), bool(error))

    def test_the_application_cannot_name_a_file(self):
        self.files.names = [str(self.photo)], False
        self.assertEqual(self.files.argument(self.photo).read(), b"pixels")
        for path in (self.secret, "/etc/passwd", self.photo.name, ""):
            with self.assertRaises(ValueError):
                self.files.argument(path)
        for request in (
            {"op": "open", "path": str(self.secret)},
            {"op": "choose", "kind": "other"},
            {"op": "save", "kind": "attachment"},
            {"op": "ready"},
            {"op": 5},
            {"op": "received", "key": 3},
            {"op": "commit", "ticket": 99, "size": 0},
            {},
        ):
            with self.subTest(request=request):
                send(self.files.link, request | {"id": 77})
                answer = json.loads(receive(self.files.link)[0])
                self.assertEqual(answer["files"], [])
                self.assertTrue(answer["error"])
        self.assertEqual(self.files.argument(self.photo).name, self.photo.name)

    def test_offered_files_need_their_key(self):
        picked, problem = self.files.received("good")
        self.assertEqual(([f.read() for f in picked], problem), ([b"pixels"], ""))
        for key in ("wrong", "hidden", "gone", "none", ""):
            with self.subTest(key=key), self.assertRaises(ValueError) as refused:
                self.files.received(key)
            self.assertNotIn(".secret", str(refused.exception))

    def test_one_unusable_file_does_not_cost_the_others(self):
        notes = self.home / "notes.txt"
        notes.write_bytes(b"notes")
        gone = self.home / "gone.txt"
        for paths, message in (
            ([self.photo, gone, notes], "gone.txt: Could not"),
            ([gone, gone], "gone.txt"),
        ):
            self.files.choose("attachments", self.heard)
            self.shown()
            self.answer(0, *paths)
            picked, problem = self.wait()
            self.assertEqual([f.name for f in picked], [p.name for p in paths if p != gone])
            self.assertTrue(problem.startswith(message), problem)
        # A paste is all or nothing. A file dropped by hand may come from a hidden folder.
        picked, problem = self.files.received("hidden", dropped=True)
        self.assertEqual(([f.name for f in picked], problem), ([self.photo.name, ".secret"], ""))
        with (
            patch("os.stat", side_effect=PermissionError),
            self.assertRaisesRegex(ValueError, "Copy it to"),
        ):
            open_chosen(self.photo)

    def save(self, name="report.txt", target=None, kind="attachment"):
        self.files.save(kind, name, self.heard)
        dialog = self.shown()
        self.answer(0, target or self.home / name)
        return dialog, *self.wait()

    def test_a_saved_file_appears_complete_or_not_at_all(self):
        target = self.home / "report.txt"
        target.write_bytes(b"old")
        dialog, saving, error = self.save()
        self.assertEqual(
            (dialog["title"], dialog["options"]["current_name"]), ("Save attachment", "report.txt")
        )
        self.assertEqual(dialog["options"]["current_folder"], str(self.home / "Downloads") + "\0")
        self.assertFalse(error)
        data = os.urandom(3 * 1024 * 1024)
        saving.write(data)
        self.assertEqual(target.read_bytes(), b"old")
        saving.commit(self.heard)
        self.assertEqual(self.wait(), ("",))
        self.assertEqual(target.read_bytes(), data)
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        # Cancelled, forgotten, incomplete and cut off by a crash.
        for number in range(4):
            _, saving, _ = self.save()
            saving.write(b"partial")
            if number == 0:
                saving.cancel()
            elif number == 1:
                saving = None
            elif number == 2:
                saving.size += 1
                saving.commit(self.heard)
                self.assertEqual(self.wait(), (files_worker.FAILED,))
            else:
                os.close(saving.pipe)
                saving.pipe = -1
                self.stop()
            until = time.monotonic() + 5
            while list(self.home.glob(".matty-*")) and time.monotonic() < until:
                time.sleep(0.01)
            self.assertEqual(target.read_bytes(), data)
            self.assertFalse(list(self.home.glob(".matty-*")))

    def test_a_folder_that_disappears_still_ends_the_save(self):
        for remove in ("part", "folder"):
            folder = self.home / remove
            folder.mkdir()
            _, saving, _ = self.save(target=folder / "report.txt")
            saving.write(b"data")
            if remove == "part":
                next(folder.glob(".matty-*")).unlink()
            else:
                shutil.rmtree(folder)
            saving.commit(self.heard)
            self.assertEqual(self.wait(), (files_worker.FAILED,))
        self.assertEqual(
            self.save(target=self.home / "missing/report.txt")[1:], (None, files_worker.CLOSED)
        )

    def test_a_name_without_its_ending_gets_one_and_replaces_nothing(self):
        (self.home / "goal.mp4").write_bytes(b"first")
        for number in ("goal (1).mp4", "goal (2).mp4"):
            _, saving, _ = self.save(target=self.home / "goal", kind="clip")
            self.assertEqual(saving.name, number)
            saving.write(b"new")
            saving.commit(self.heard)
            self.assertEqual(self.wait(), ("",))
        self.assertEqual((self.home / "goal.mp4").read_bytes(), b"first")
        self.assertEqual((self.home / "goal (2).mp4").read_bytes(), b"new")
        _, saving, _ = self.save(target=self.home / "Settings.JSON", kind="settings")
        self.assertEqual(saving.name, "Settings.JSON")

    def test_saving_keeps_away_from_hidden_and_linked_files(self):
        link = self.home / "link.txt"
        link.symlink_to(self.photo)
        double = self.home / "double.txt"
        double.hardlink_to(self.photo)
        (self.home / ".config/autostart").mkdir(parents=True)
        for path, message in (
            (self.home / ".bash_login", files_worker.HIDDEN),
            (self.home / ".config/autostart/a.desktop", files_worker.HIDDEN),
            (link, files_worker.PROTECTED),
            (double, files_worker.PROTECTED),
            (self.home / "Downloads", files_worker.PROTECTED),
        ):
            with self.subTest(path=path):
                _, saving, error = self.save(target=path)
                self.assertIsNone(saving)
                self.assertEqual(error, message)
        self.assertEqual(self.photo.read_bytes(), b"pixels")
        self.assertFalse((self.home / ".bash_login").exists())

    def test_suggested_names_are_plain(self):
        for name, suffix, expected in (
            ("../../.bashrc", "", "_.._.bashrc"),
            (".profile", "", "profile"),
            ("  .  ", "", "Matty"),
            (None, ".mp4", "Matty.mp4"),
            ("a\u202egpj.exe", "", "a_gpj.exe"),
            ("clip.mp4", ".mp4", "clip.mp4"),
            ("evil.desktop", ".mp4", "evil.desktop.mp4"),
        ):
            self.assertEqual(files_worker.file_name(name, suffix), expected)
        self.assertLessEqual(len(files_worker.file_name("ü" * 900, ".mp4").encode()), 240)

    def test_only_a_tv_saves_clips_without_a_question(self):
        with self.assertRaises(ValueError):
            self.files.keep("clip-a.mp4")
        self.stop()
        self.files.names = [], True
        (self.home / "Downloads/clip-a.mp4").write_bytes(b"first")
        saving = self.files.keep("clip-a.mp4")
        saving.write(b"second")
        saving.commit(self.heard)
        self.assertEqual(self.wait(), ("",))
        script = self.files.keep("../../.config/autostart/a.desktop")
        script.cancel()
        self.stop()
        self.assertEqual(
            {path.name: path.read_bytes() for path in (self.home / "Downloads").iterdir()},
            {"clip-a.mp4": b"first", "clip-a (1).mp4": b"second"},
        )

    def test_a_dialog_ends_with_the_session_and_with_the_application(self):
        self.files.choose("attachments", self.heard)
        self.shown()
        self.files.dismiss()
        self.assertEqual(self.wait(), ([], ""))
        self.assertEqual(self.shown(), {"closed": True})
        self.files.choose("attachments", self.heard)
        self.shown()
        self.stop()
        self.assertEqual(self.shown(), {"closed": True})

    def test_a_lost_helper_fails_every_open_request(self):
        self.files.choose("attachments", self.heard)
        self.shown()
        self.files.process.kill()
        picked, error = self.wait()
        self.assertFalse(picked or self.files.dialogs)
        self.assertIn("stopped", error)
        self.files.process.wait(10)

    def test_a_message_that_a_wait_has_already_read_blocks_nothing(self):
        settings = self.home / ".config/kdeglobals"
        self.files.prepare()
        self.files.desktop()
        self.files.changed = lambda new: self.answers.append(new)
        self.files.listen()

        class Drop(QObject):
            came = Signal()

        def busy():
            # Both the news of the helper and the drop wait for the next round of the event loop.
            settings.write_text("[General]\nColorScheme=BreezeDark\n")
            self.assertTrue(select.select([self.files.link], [], [], 10)[0])
            drop.came.emit()

        drop = Drop()
        drop.came.connect(lambda: self.answers.append(self.files.received("good")), Qt.QueuedConnection)
        QTimer.singleShot(0, busy)
        signal.setitimer(signal.ITIMER_REAL, 20)  # Ends the process if the interface hangs.
        self.addCleanup(signal.setitimer, signal.ITIMER_REAL, 0)
        first, second = self.wait(2), self.wait()
        picked = first if isinstance(first, tuple) else second
        self.assertEqual([file.read() for file in picked[0]], [b"pixels"])

    def test_folders_and_appearance_without_the_rest_of_the_settings(self):
        config = self.home / ".config"
        self.files.prepare()
        self.assertTrue((config / "matty-plasma").is_dir() and (self.home / ".cache/matty-plasma").is_dir())
        (config / "kdeglobals").write_text(
            "[General]\nColorScheme=BreezeDark\nfont[$e]=$(touch /tmp/x)\n\n[Recent Files]\nFile1=/home/a/diary\n"
            "[Colors:View][Inactive]\nBackgroundNormal=1,2,3\n[$Version]\nupdate=1\n"
        )
        (config / "tokens").write_text("[General]\nsecret=1\n")
        settings = self.files.desktop()
        self.assertEqual(list(settings), ["kdeglobals"])
        self.assertEqual(
            settings["kdeglobals"],
            "[General]\nColorScheme=BreezeDark\n\n[Colors:View][Inactive]\nBackgroundNormal=1,2,3\n",
        )
        with patch.object(appearance, "desktop_files", self.files):
            with patch.dict(os.environ, XDG_CONFIG_DIRS=f"{config}/kdedefaults:/etc/xdg"):
                appearance.prepare()
                folder = self.home / ".cache/matty-plasma/desktop"
                self.assertEqual(os.environ["XDG_CONFIG_DIRS"], f"{folder}:{folder}/kdedefaults:/etc/xdg")
            self.assertIn("BreezeDark", (folder / "kdeglobals").read_text())
            appearance.follow()
        self.files.listen()
        replaced = config / "kdeglobals.new"
        replaced.write_text("[General]\nColorScheme=BreezeLight\n")
        replaced.rename(config / "kdeglobals")
        until = time.monotonic() + 10
        while "Light" not in (folder / "kdeglobals").read_text() and time.monotonic() < until:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertIn("BreezeLight", (folder / "kdeglobals").read_text())


class OpenFiles(unittest.TestCase):
    def test_a_folder_may_be_a_link_but_not_the_file(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "disk").mkdir()
        (root / "disk/a.txt").write_bytes(b"text")
        (root / "Documents").symlink_to("disk")
        file = open_chosen(root / "Documents/a.txt")
        self.assertEqual((file.folder, file.read()), (str(root / "Documents"), b"text"))
        (root / "disk/b.txt").symlink_to("a.txt")
        with self.assertRaises(ValueError):
            open_chosen(root / "Documents/b.txt")
