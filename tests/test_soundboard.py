"""The soundboard, against the plugin’s recorded answers."""

import copy
import json
import time
import unittest
from email.utils import formatdate
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from matty.plugin import PREFIX, Plugin

if __package__:
    from .test_plugin import Site, fixture
else:
    from test_plugin import Site, fixture


class Board(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Site()
        self.p = Plugin(self.api)
        self.board = self.p.soundboard
        self.told = []
        self.board.told.connect(self.told.append)
        self.snapshot = fixture("snapshot")
        self.snapshot["soundboard"] = {"v": "one"}
        self.sounds = fixture("sounds")
        self.start()

    def tearDown(self):
        self.p.reset()

    def start(self, access="linked"):
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), access=access, name="Game nights"))
        self.api.resolve("/streams", self.snapshot, etag='"s"')

    def news(self, **changes):
        self.snapshot = copy.deepcopy(self.snapshot) | changes
        self.p.event(PREFIX + "streams", {"payload": json.dumps(self.snapshot), "tag": "x"})

    def reads(self):
        return sum(call[1] == "/sounds" for call in self.api.calls)

    def shown(self):
        self.board.show(True)
        self.api.resolve("/sounds", self.sounds)

    def state(self):
        return self.board.phase["state"]

    def test_offered_only_to_a_linked_person_in_voice(self):
        self.assertTrue(self.board.available and self.board.offered)
        voice = copy.deepcopy(self.snapshot["voice"])
        voice["people"] = [p for p in voice["people"] if p.get("userId") != "u-bob"]
        here, self.snapshot["voice"] = self.snapshot["voice"], voice
        self.news()
        self.assertTrue(self.board.available)
        self.assertFalse(self.board.offered)
        self.board.play("0000000000000001")
        self.assertFalse([c for c in self.api.calls if "sounds" in c[1]])
        self.news(voice=here)
        self.assertTrue(self.board.offered)
        self.news(soundboard=None)
        self.assertFalse(self.board.available or self.board.offered)
        self.news(soundboard={"v": "two"})
        self.p.refresh()
        self.api.resolve("/access", dict(fixture("access"), access="letIn"))
        self.assertFalse(self.board.available)

    def test_sounds_are_read_when_shown_and_again_after_a_change(self):
        self.assertEqual(self.reads(), 0)
        self.shown()
        first, second = self.board.sounds
        self.assertEqual(
            (first["name"], first["symbol"], first["image"], first["length"]),
            ("Doorbell", "🔔", "", "0.3 s"),
        )
        self.assertEqual((second["image"], second["symbol"]), ("tromboneemoji0000000000000", ""))
        self.assertEqual(self.board.note, "Plays in Lounge")
        self.news(soundboard={"v": "one"})
        self.assertEqual(self.reads(), 0)
        self.news(soundboard={"v": "two"})
        self.assertEqual(self.reads(), 1)
        # A change during the read asks once more after it.
        self.news(soundboard={"v": "three"})
        self.assertEqual(self.reads(), 1)
        self.api.resolve("/sounds", self.sounds)
        self.assertEqual(self.reads(), 1)
        self.api.resolve("/sounds", dict(self.sounds, sounds=self.sounds["sounds"][:1]))
        self.assertEqual((self.reads(), len(self.board.sounds)), (0, 1))
        muted = copy.deepcopy(self.snapshot["voice"])
        for person in muted["people"]:
            person["muted"] = not person.get("muted")
        self.news(voice=muted)
        self.assertEqual(self.reads(), 1)
        self.board.show(False)
        self.api.resolve("/sounds", self.sounds)
        self.news(soundboard={"v": "four"})
        self.assertEqual(self.reads(), 0)

    def test_why_nothing_can_be_played(self):
        self.shown()
        for why, words in {
            "muted": "You’re muted. Unmute to play sounds.",
            "bot_cannot": "Game nights can’t play in Lounge. An admin needs to check its Mumble permissions.",
            "something_new": "Sounds can’t be played just now.",
        }.items():
            self.board.read()
            voice = dict(self.sounds["voice"], can=False, why=why)
            self.api.resolve("/sounds", dict(self.sounds, voice=voice))
            self.assertEqual((self.state(), self.board.note), ("off", words))
            self.board.play("0000000000000001")
            self.assertEqual(self.board.said, words)
        self.assertFalse(any("play" in c[1] for c in self.api.calls))
        # The list of sounds stays while the server gives none to somebody who left.
        self.board.read()
        self.api.resolve("/sounds", fixture("sounds-not-in-voice"))
        self.assertEqual(len(self.board.sounds), 2)
        self.assertIn("Join a voice channel", self.board.note)
        self.board.read()
        limits = dict(self.sounds["limits"], left=0)
        self.api.resolve("/sounds", dict(self.sounds, sounds=[], limits=limits))
        self.assertIn("can’t read its sounds", self.board.trouble)
        self.board.read()
        self.api.resolve("/sounds", {"code": "off", "error": "x"}, "The soundboard is off.", 404)
        self.assertEqual((self.board.sounds, self.board.trouble), ([], "The soundboard is off."))

    def test_play_wait_and_somebody_elses_sound(self):
        with patch("matty.soundboard.time.time", return_value=1000.0):
            self.shown()
        now = 5_000_000  # On the server's clock, which is not this computer's.
        clock = patch("matty.soundboard.time.time", return_value=1000.0)
        time_now = clock.start()
        self.addCleanup(clock.stop)
        ident = "0000000000000001"
        self.board.play(ident)
        self.board.play(ident)
        plays = [c for c in self.api.calls if c[0] == "POST"]
        self.assertEqual([c[1] for c in plays], ["/sounds/play?id=" + ident])
        self.assertEqual(self.board.pressed, ident)
        answer = {"startedAt": now, "endsAt": now + 2000, "cooldownUntil": now + 12000, "channel": "Lounge"}
        self.api.resolve("/sounds/play?id=" + ident, answer, date=formatdate(now / 1000, usegmt=True))
        self.assertEqual((self.state(), self.board.phase["id"]), ("playing", ident))
        time_now.return_value += 4
        self.assertEqual(self.state(), "waiting")
        self.assertEqual(self.board.note, "Ready again in 8 seconds")
        self.board.play(ident)
        self.assertEqual(self.board.said, "Ready again in 8 seconds.")
        time_now.return_value += 8
        self.assertEqual(self.state(), "ready")
        self.p.event(PREFIX + "sound", {"busyUntil": now + 12000 + 3000})
        self.assertEqual((self.state(), self.board.note), ("busy", "Another sound is playing"))
        self.p.event(PREFIX + "sound", {"payload": '{"busyUntil": 5}'})
        self.assertEqual(self.state(), "ready")
        self.assertEqual(self.reads(), 1)
        # A clock that is years off never blocks the board.
        self.p.event(PREFIX + "sound", {"busyUntil": now * 1000})
        self.assertEqual(self.state(), "ready")

    def test_refusals(self):
        self.shown()
        path = "/sounds/play?id=0000000000000003"
        for code, wait, said in (
            ("cooldown", 4200, "Ready again in 5 seconds."),
            ("too_many", 900, "That’s a lot of sounds this minute. Try again in 1 second."),
            ("gone", 0, "The sound has been deleted."),
        ):
            self.board.play("0000000000000003")
            refusal = {"code": code, "error": "x", "retryAfterMs": wait}
            self.api.resolve(path, refusal, "The sound has been deleted.", 429)
            self.assertEqual((self.board.said, self.board.pressed), (said, ""))
            self.api.resolve("/sounds", self.sounds)
        self.assertEqual(self.told, [])

    def test_unopened_board(self):
        """A shortcut plays without the board. The server knows whether it may."""
        self.shown()
        self.board.read()
        voice = dict(self.sounds["voice"], can=False, why="muted")
        self.api.resolve("/sounds", dict(self.sounds, voice=voice))
        self.board.show(False)
        self.board.play("0000000000000001")
        self.api.resolve("/sounds/play?id=0000000000000001", {"code": "muted"}, "You are muted.", 403)
        self.assertEqual(self.told, ["You are muted."])
        self.assertEqual((self.board.said, self.reads()), ("", 0))
        for wrong in ("", "../x", "a b", "x" * 65):
            self.board.play(wrong)
        self.assertFalse(any(c[0] == "POST" for c in self.api.calls))

    def test_answers_after_leaving_the_server_are_dropped(self):
        self.shown()
        self.board.play("0000000000000001")
        play = next(c for c in self.api.calls if c[0] == "POST")
        self.p.reset()
        play[4]({"startedAt": 1, "endsAt": time.time() * 1000 + 5000}, "", 200, {})
        self.assertEqual((self.board.pressed, self.board.sounds, self.state()), ("", [], "ready"))
        self.assertFalse(self.board.offered)

    def test_strange_rows(self):
        self.board.show(True)
        good = self.sounds["sounds"][0]
        rows = [
            None,
            {},
            dict(good, id="../etc"),
            dict(good, id=5),
            dict(good, name="\n"),
            dict(good, name=7),
        ]
        rows.append(dict(good, id="ok", ms="long", owner=None, emoji={"kind": "custom", "id": "../x"}))
        self.api.resolve("/sounds", dict(self.sounds, sounds=rows, cooldownUntil="soon", limits=[]))
        (sound,) = self.board.sounds
        self.assertEqual(
            (sound["id"], sound["length"], sound["image"], sound["owner"]), ("ok", "0.0 s", "", "")
        )
        self.assertEqual(self.state(), "ready")
        self.board.read()
        huge = int("9" * 400)
        rows = [dict(good, ms=huge), dict(good, id="nan", ms=float("nan"), name="Fam 👨\u200d👩\u200d👧")]
        self.api.resolve(
            "/sounds", dict(self.sounds, sounds=rows, cooldownUntil=huge, busyUntil=float("inf"))
        )
        self.assertEqual([s["length"] for s in self.board.sounds], ["0.0 s"] * 2)
        self.assertEqual(self.board.sounds[1]["name"], "Fam 👨\u200d👩\u200d👧")
        self.assertEqual(self.state(), "ready")
        self.p.event(PREFIX + "sound", {"busyUntil": huge})
        self.news(voice={"channels": [], "people": 5})
        self.assertFalse(self.board.offered)

    def test_sound_of_somebody_else_before_the_board_was_read(self):
        """Without an answer, the server's clock and what it allows are not known."""
        self.p.event(PREFIX + "sound", {"busyUntil": time.time() * 1000 + 5000})
        self.assertEqual((self.state(), self.board.loaded), ("ready", False))
        self.board.show(True)
        self.assertFalse(self.board.loaded)

    def test_unopened_board_knows_its_own_wait(self):
        path = "/sounds/play?id=0000000000000001"
        now = time.time() * 1000
        answer = {"startedAt": now, "endsAt": now + 1000, "cooldownUntil": now + 60000}
        self.board.play("0000000000000001")
        self.api.resolve(path, answer, date=formatdate(now / 1000, usegmt=True))
        self.assertEqual(self.state(), "playing")
        with patch("matty.soundboard.time.time", return_value=now / 1000 + 5):
            self.board.play("0000000000000001")
        self.assertRegex(self.told[-1], r"^Ready again in 5[4-6] seconds\.$")
        self.assertFalse(any(c[0] == "POST" for c in self.api.calls))

    def test_refused_wait_without_a_board(self):
        path = "/sounds/play?id=0000000000000001"
        self.board.play("0000000000000001")
        self.api.resolve(path, {"code": "cooldown", "retryAfterMs": 4200}, "Wait.", 429)
        self.assertEqual((self.told, self.board.loaded), (["Ready again in 5 seconds."], False))
        self.board.play("0000000000000001")
        self.assertEqual(len(self.told), 2)
        self.assertFalse(any(c[0] == "POST" for c in self.api.calls))

    def test_awaited_from_the_first_call_until_the_server_is_gone(self):
        here = self.snapshot["voice"]
        self.assertTrue(self.board.awaited)
        self.news(voice={"channels": [], "people": []})
        self.assertEqual((self.board.offered, self.board.awaited), (False, True))
        self.news(voice=here)
        self.assertTrue(self.board.offered)
        self.p.reset()
        self.assertFalse(self.board.awaited)


if __name__ == "__main__":
    unittest.main()
