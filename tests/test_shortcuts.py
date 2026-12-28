"""Keys for sounds, with the shortcut portal on a private bus."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from matty.shortcuts import ELSEWHERE, MISSING, UNIT, Shortcuts, _tag

ROOT = Path(__file__).resolve().parents[1]


class Board:
    def __init__(self):
        self.offered, self.names, self.played = False, None, []

    def play(self, sound):
        self.played.append(sound)


class Desk(QObject):
    """What Matty's client has to do with it."""

    boardChanged, panelChanged, accountChanged = Signal(), Signal(), Signal()
    template = False

    def __init__(self):
        super().__init__()
        self._accounts = {
            site: SimpleNamespace(
                site=site,
                user={"id": "iris"},
                panel_running=True,
                plugin=SimpleNamespace(soundboard=Board()),
            )
            for site in ("https://one.test", "https://two.test")
        }
        self.servers = list(self._accounts)
        self._active, self.other = self._accounts.values()

    def board(self, account, **changes):
        vars(account.plugin.soundboard).update(changes)
        self.boardChanged.emit()


class ShortcutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        config = self.temp / "session.conf"
        config.write_text(
            f"<busconfig><type>session</type><listen>unix:path={self.temp}/bus</listen>"
            '<policy context="default"><allow send_destination="*"/><allow receive_sender="*"/>'
            '<allow own="*"/></policy></busconfig>'
        )
        bus = self.run_beside("dbus-daemon", f"--config-file={config}", "--nofork", "--print-address")
        bus.stdout.readline()
        address = f"unix:path={self.temp}/bus"
        self.enterContext(patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS=address))
        self.named = self.enterContext(patch("matty.shortcuts._named", return_value=True))
        self.desk = Desk()
        self.mine, self.theirs = self.desk._active, self.desk.other
        self.keys = Shortcuts(self.desk)
        self.addCleanup(self.keys.close)

    def run_beside(self, *command):
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.kill)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.stdin.close)
        return process

    def plasma(self, *options, **kept):
        self.portal = self.run_beside(
            sys.executable, "-B", str(ROOT / "tests/fake_shortcuts.py"), json.dumps(kept), *options
        )
        os.set_blocking(self.portal.stdout.fileno(), False)
        self.said("ready")

    def name(self, account, sound):
        return f"sound-{_tag(account)}-{sound}"

    def until(self, done):
        end = time.monotonic() + 10
        while not (value := done()):
            self.assertLess(time.monotonic(), end, "Nothing happened.")
            self.app.processEvents()
            time.sleep(0.005)
        return value

    def said(self, what):
        """What Plasma saw next, which has to be this."""
        line = json.loads(self.until(self.portal.stdout.readline))
        self.assertEqual(list(line), [what], line)
        return line[what]

    def quiet(self):
        end = time.monotonic() + 0.2
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertFalse(self.portal.stdout.readline())

    def person(self, *does):
        self.portal.stdin.write((json.dumps(does) + "\n").encode())
        self.portal.stdin.flush()

    def begin(self, **kept):
        self.plasma(**kept)
        self.desk.board(self.mine, offered=True)

    def test_nothing_is_asked_before_the_reader_is_in_voice(self):
        horn = self.name(self.mine, "horn")
        self.plasma(**{horn: ["Play “Horn”", "Meta+1"]})
        self.desk.board(self.mine, names={"horn": "Horn"})
        self.assertFalse(self.keys.offered)
        self.quiet()
        self.desk.board(self.mine, offered=True)
        self.assertEqual(self.said("bound"), [horn])
        self.until(lambda: self.keys.keys)
        self.assertEqual((self.keys.offered, self.keys.keys), (True, {"horn": "Meta+1"}))
        self.person("press", horn)
        self.until(lambda: self.mine.plugin.soundboard.played)
        self.assertEqual(self.mine.plugin.soundboard.played, ["horn"])
        # Out of voice, Plasma has nobody to tell of a key.
        self.desk.board(self.mine, offered=False)
        self.assertEqual((self.keys.offered, self.keys.keys, self.keys._session), (False, {}, None))
        self.desk.board(self.mine, offered=True)
        self.assertEqual(self.said("bound"), [horn])

    def test_a_new_key_and_its_removal(self):
        horn, drum = self.name(self.mine, "horn"), self.name(self.mine, "drum")
        self.begin()
        self.until(lambda: self.keys.offered)
        self.keys.assign("horn", "Horn")
        self.assertEqual(self.keys.asking, "horn")
        self.assertEqual(self.said("dialog"), ["Play “Horn”"])
        self.keys.assign("drum", "Drum")  # One dialog at a time.
        self.person("choose", "Meta+1")
        self.assertEqual(self.said("bound"), [horn])
        self.until(lambda: not self.keys.asking)
        self.assertEqual(self.keys.keys, {"horn": "Meta+1"})
        self.keys.assign("drum", "Drum\n" * 40)
        self.assertEqual(len(self.said("dialog")[0]), 64 + len("Play “”"))
        self.person("choose", "Meta+2")
        self.assertEqual(self.said("bound"), sorted([horn, drum]))
        self.until(lambda: len(self.keys.keys) == 2)
        self.person("change", horn, "Ctrl+F5")
        self.until(lambda: self.keys.keys["horn"] == "Ctrl+F5")
        self.keys.configure()
        self.assertTrue(self.said("settings"))
        self.keys.remove("horn")
        self.assertEqual(self.said("bound"), [drum])
        self.assertEqual(self.keys.keys, {"drum": "Meta+2"})
        self.until(lambda: not self.keys._busy)
        self.person("press", horn)
        self.person("press", "sound-nonsense")
        self.person("press", drum)
        self.until(lambda: self.mine.plugin.soundboard.played)
        self.assertEqual(self.mine.plugin.soundboard.played, ["drum"])
        self.quiet()

    def test_a_dialog_without_a_key_can_be_opened_again(self):
        horn, drum = self.name(self.mine, "horn"), self.name(self.mine, "drum")
        self.begin()
        self.until(lambda: self.keys.offered)
        for bound in ([], [drum]):
            self.keys.assign("horn", "Horn")
            self.said("dialog")
            self.person("choose", "")
            self.assertEqual(self.said("bound"), sorted([*bound, horn]))
            self.assertEqual(self.said("bound"), bound)
            self.until(lambda: not self.keys._busy)
            self.assertEqual((self.keys.asking, "horn" in self.keys.keys), ("", False))
            if not bound:
                self.keys.assign("drum", "Drum")
                self.said("dialog")
                self.person("choose", "Meta+2")
                self.assertEqual(self.said("bound"), [drum])
                self.until(lambda: self.keys.keys)
        # The reader took the key away in System Settings. Then Plasma has to forget the name first.
        self.person("change", drum, "")
        self.until(lambda: not self.keys.keys)
        self.keys.assign("drum", "Drum")
        self.assertEqual(self.said("bound"), [])
        self.assertEqual(self.said("dialog"), ["Play “Drum”"])
        self.person("choose", "Meta+3")
        self.assertEqual(self.said("bound"), [drum])
        self.until(lambda: self.keys.keys == {"drum": "Meta+3"})

    def test_a_failure_of_the_portal_takes_no_key_away(self):
        horn = self.name(self.mine, "horn")
        self.begin(**{horn: ["Play “Horn”", "Meta+1"]})
        self.said("bound")
        self.until(lambda: self.keys.offered and not self.keys._busy)
        self.keys.assign("drum", "Drum")
        self.said("dialog")
        self.person("fail")
        self.until(lambda: self.keys.trouble)
        self.assertEqual((self.keys.trouble, self.keys.offered, self.keys.asking), (MISSING, False, ""))
        self.quiet()
        # It is tried again with the next call.
        self.desk.boardChanged.emit()
        self.quiet()
        self.desk.board(self.mine, offered=False)
        self.assertEqual(self.keys.trouble, "")

    def test_plasma_reads_no_markup_in_a_name(self):
        self.begin()
        self.until(lambda: self.keys.offered)
        self.keys.assign("horn", '<img src="http://203.0.113.9/a">&lt;')
        self.assertEqual(self.said("dialog"), ['Play “‹img src="http://203.0.113.9/a"›＆lt;”'])

    def test_only_a_matty_that_the_portal_can_name_asks_for_keys(self):
        for unit, named in (
            ("app-ceo.villa.MattyPlasma@dd6c9a4e3fb944ad.service", True),
            ("app-ceo.villa.MattyPlasma@autostart.service", True),
            ("app-ceo.villa.MattyPlasma-4711.scope", True),
            ("app-ceo.villa.MattyPlasma.Autostart@autostart.service", False),
            ("app-org.kde.konsole-4711.scope", False),
            ("dbus-:1.2-ceo.villa.MattyPlasma.Push@0.service", False),
        ):
            self.assertEqual(bool(UNIT.fullmatch(unit)), named, unit)
        self.named.return_value = False
        self.plasma(**{self.name(self.mine, "horn"): ["Play “Horn”", "Meta+1"]})
        self.desk.board(self.mine, offered=True)
        self.assertEqual((self.keys.trouble, self.keys.offered), (ELSEWHERE, False))
        self.quiet()
        self.desk.board(self.mine, offered=False)
        self.assertEqual(self.keys.trouble, "")

    def test_no_portal(self):
        for options in (("broken",), None):
            if options:
                self.plasma(*options)
            else:
                self.portal.kill()
                self.portal.wait()
            self.desk.board(self.mine, offered=True)
            self.until(lambda: self.keys.trouble)
            self.assertFalse(self.keys.offered)
            self.keys.assign("horn", "Horn")
            self.keys.configure()
            self.desk.board(self.mine, offered=False)

    def test_portal_restarts(self):
        horn = self.name(self.mine, "horn")
        kept = {horn: ["Play “Horn”", "Meta+1"]}
        self.keys._retry.setInterval(50)
        self.begin(**kept)
        self.said("bound")
        self.until(lambda: self.keys.offered and not self.keys._busy)
        self.person("end")
        self.said("bound")
        self.until(lambda: self.keys.offered and not self.keys._busy)
        self.keys._retry.setInterval(700)
        self.portal.kill()
        self.until(lambda: not self.keys.offered)
        self.portal.wait()
        self.plasma(**kept)
        self.said("bound")

    def test_sounds_that_changed_and_logins_that_ended(self):
        horn, drum = self.name(self.mine, "horn"), self.name(self.mine, "drum")
        there, gone = self.name(self.theirs, "horn"), "sound-0123456789ab-horn"
        kept = {name: ["Play “Horn”", "Meta+1"] for name in (horn, drum, there, gone, "junk")}
        self.theirs.user = {}
        self.begin(**kept)
        # An unknown login can be that of a server that did not answer yet.
        self.assertEqual(self.said("bound"), sorted([horn, drum, there, gone]))
        self.until(lambda: self.keys.offered and not self.keys._busy)
        self.desk.board(self.mine, offered=False)
        self.theirs.user = {"id": "iris"}
        self.desk.board(self.mine, offered=True, names={"horn": "Airhorn"})
        self.assertEqual(self.said("bound"), sorted([horn, drum, there]))
        self.assertEqual(self.said("bound"), sorted([horn, there]))
        self.until(lambda: not self.keys._busy)
        self.assertEqual(self.keys._held[horn], "Play “Airhorn”")
        self.assertEqual(self.keys.keys, {"horn": "Meta+1"})
        # A sound of the other server does nothing while the reader is only in voice here.
        self.person("press", there)
        self.person("press", horn)
        self.until(lambda: self.mine.plugin.soundboard.played)
        self.assertEqual(self.theirs.plugin.soundboard.played, [])
        self.desk.board(self.theirs, offered=True)
        self.person("press", there)
        self.until(lambda: self.theirs.plugin.soundboard.played)
        self.assertEqual(len(self.mine.plugin.soundboard.played), 1)
        self.quiet()


if __name__ == "__main__":
    unittest.main()
