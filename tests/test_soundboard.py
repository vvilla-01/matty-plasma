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
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0):
            self.shown()
        now = 5_000_000  # On the server's clock, which is not this computer's.
        clock = patch("matty.soundboard.time.clock_gettime", return_value=1000.0)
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

    def test_a_wait_of_a_second_is_one_whatever_the_clocks_say(self):
        clock = patch("matty.soundboard.time.clock_gettime", return_value=1000.0)
        local = clock.start()
        self.addCleanup(clock.stop)
        ident = "0000000000000001"
        # Two hours off, with a plugin that says what time it has, and with one that does not.
        for tells, ahead in ((True, 7_200_000), (True, -900_000), (False, 7_200_000), (False, 0)):

            def at(ms=0, offset=ahead):
                return local.return_value * 1000 + offset + ms

            def told(tells=tells, at=at):
                return {"now": at()} if tells else {}

            # Up to 4.12.0 the answer's date has to do, which has whole seconds.
            date = formatdate(at() // 1000, usegmt=True)
            sounds = {k: v for k, v in self.sounds.items() if k != "now"} | told()
            with self.subTest(tells=tells, ahead=ahead):
                self.board.show(True)
                self.api.resolve("/sounds", sounds, date=date)
                self.board.play(ident)
                times = {"startedAt": at(), "endsAt": at(2000), "cooldownUntil": at(3000)}
                self.api.resolve("/sounds/play?id=" + ident, times | told(), date=date)
                self.assertEqual(self.state(), "playing")
                self.assertAlmostEqual(self.board.phase["left"], 2000, delta=1)
                self.assertEqual(self.board._tick.interval(), 1000)
                local.return_value += 2
                self.p.event(PREFIX + "sound", {"busyUntil": at(250)} | told())
                self.assertEqual((self.state(), self.board.note), ("waiting", "Ready again in 1 second"))
                self.assertAlmostEqual(self.board.phase["part"], 1, delta=0.01)
                local.return_value += 0.99
                self.assertEqual(self.state(), "waiting")
                local.return_value += 0.02
                self.assertEqual(self.state(), "ready")
                self.assertEqual(self.reads(), 0)
                self.board.show(False)

    def test_the_clock_wakes_only_for_what_changes(self):
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0) as local:
            self.shown()
            self.assertFalse(self.board._tick.isActive())
            now = self.sounds["now"]
            self.board.read()
            self.api.resolve("/sounds", dict(self.sounds, cooldownUntil=now + 2400))
            self.assertEqual(
                (self.board.note, self.board._tick.interval()), ("Ready again in 3 seconds", 400)
            )
            local.return_value += 0.4
            self.board._tick.timeout.emit()
            self.assertEqual(
                (self.board.note, self.board._tick.interval()), ("Ready again in 2 seconds", 1000)
            )
            local.return_value += 2
            self.board._tick.stop()
            self.board._tick.timeout.emit()
            self.assertEqual((self.state(), self.board._tick.isActive()), ("ready", False))

    def test_a_sound_from_another_device_is_a_wait_here_too(self):
        """The event tells it, so nothing is asked. It is on no tile, whatever was played here before."""
        ident = "0000000000000001"
        limits = dict(self.sounds["limits"], cooldownMs=1000)
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0) as local:
            self.board.show(True)
            self.api.resolve("/sounds", dict(self.sounds, now=5000, limits=limits))
            self.board.play(ident)
            times = {"startedAt": 5000, "endsAt": 6000, "cooldownUntil": 7000, "now": 5000}
            self.api.resolve("/sounds/play?id=" + ident, times)
            local.return_value += 60
            self.p.event(PREFIX + "sound", {"busyUntil": 67250, "cooldownUntil": 68000, "now": 65000})
            phase = {"state": "waiting", "id": "", "part": 1, "left": 3000}
            self.assertEqual(self.board.phase, phase)
            local.return_value += 1
            # They moved to another channel, and the server stopped it.
            self.p.event(PREFIX + "sound", {"busyUntil": 66250, "cooldownUntil": 67000, "now": 66000})
            self.assertEqual(self.board.phase, dict(phase, left=1000))
            local.return_value += 1
            self.assertEqual(self.state(), "ready")
            self.p.event(PREFIX + "sound", {"busyUntil": 69250, "cooldownUntil": 0, "now": 67000})
            self.assertEqual((self.state(), self.reads()), ("busy", 0))

    def test_the_tiles_wait_for_the_answer_to_a_press(self):
        ident = "0000000000000001"
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0):
            self.board.show(True)
            self.api.resolve("/sounds", dict(self.sounds, now=5000))
            self.board.play(ident)
            self.p.event(PREFIX + "sound", {"busyUntil": 7250, "cooldownUntil": 8000, "now": 5000})
            self.assertEqual(self.state(), "ready")
            times = {"startedAt": 5000, "endsAt": 7000, "cooldownUntil": 8000, "now": 5000}
            self.api.resolve("/sounds/play?id=" + ident, times)
            self.assertEqual((self.state(), self.board.phase["left"]), ("playing", 2000))

    def test_an_old_plugin_tells_of_a_sound_before_the_first_board(self):
        """Nothing told its clock yet, so the board is read once more."""
        sounds = {k: v for k, v in self.sounds.items() if k != "now"}
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0):
            self.board.show(True)
            self.p.event(PREFIX + "sound", {"busyUntil": 11250})
            self.api.resolve("/sounds", sounds, date=formatdate(5, usegmt=True))
            self.assertEqual((self.state(), self.reads()), ("ready", 1))
            self.api.resolve("/sounds", dict(sounds, busyUntil=11250), date=formatdate(5, usegmt=True))
            self.assertEqual((self.state(), self.reads()), ("busy", 0))

    def test_an_old_plugin_stops_a_sound_early(self):
        """Its event does not say when it was said, and came quicker than the answer to the press."""
        ident = "0000000000000001"
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0) as local:
            self.shown()
            self.board.play(ident)
            local.return_value += 0.04
            times = {"startedAt": 5000, "endsAt": 9000, "cooldownUntil": 10000}
            self.api.resolve("/sounds/play?id=" + ident, times)
            local.return_value += 0.985
            self.p.event(PREFIX + "sound", {"busyUntil": 6250})
            local.return_value += 0.02
            self.assertEqual(self.state(), "waiting")
            self.assertAlmostEqual(self.board.phase["left"], 995, delta=1)

    def test_own_sound_that_the_server_stopped(self):
        ident = "0000000000000001"
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0) as local:
            self.shown()
            self.board.play(ident)
            times = {"startedAt": 5000, "endsAt": 9000, "cooldownUntil": 10000, "now": 5000}
            self.api.resolve("/sounds/play?id=" + ident, times)
            self.p.event(PREFIX + "sound", {"busyUntil": 9250, "now": 5000})
            self.assertEqual((self.state(), self.reads()), ("playing", 0))
            local.return_value += 1
            # They were muted after a second of it.
            self.p.event(PREFIX + "sound", {"busyUntil": 6250, "now": 6000})
            self.assertEqual((self.state(), self.board.phase["left"]), ("waiting", 1000))
            self.assertEqual(self.reads(), 1)

    def test_the_date_cuts_nothing_short(self):
        ident = "0000000000000001"
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0):
            self.shown()
            self.board.play(ident)
            times = {"startedAt": 5000, "endsAt": 9000, "cooldownUntil": 10000}
            self.api.resolve("/sounds/play?id=" + ident, times)
            self.board.read()
            sounds = {k: v for k, v in self.sounds.items() if k != "now"} | {"cooldownUntil": 10000}
            self.api.resolve("/sounds", sounds, date=formatdate(5, usegmt=True))
            self.p.event(PREFIX + "sound", {"busyUntil": 9250})
            self.assertEqual((self.state(), self.board.phase["left"]), ("playing", 4000))
            self.assertEqual(self.reads(), 0)

    def test_words_that_overtook_each_other(self):
        """The events and the answers come by two ways. Either can be held up."""
        ident = "0000000000000001"
        path = "/sounds/play?id=" + ident
        times = {"startedAt": 5000, "endsAt": 7000, "cooldownUntil": 8000, "now": 5000}
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0) as local:
            self.board.show(True)
            self.api.resolve("/sounds", dict(self.sounds, now=5000))
            self.board.read()
            self.board.play(ident)
            local.return_value += 0.9
            self.api.resolve(path, {name: value + 900 for name, value in times.items()})
            # The end of the sound before this one, told 900 ms ago.
            local.return_value += 0.1
            self.p.event(PREFIX + "sound", {"busyUntil": 5250, "now": 5000})
            self.assertEqual(self.state(), "playing")
            self.assertAlmostEqual(self.board.phase["left"], 1900, delta=1)
            # The board that was asked for first is from before the sound began.
            local.return_value += 0.1
            self.api.resolve("/sounds", dict(self.sounds, now=5890))
            self.assertEqual((self.state(), self.reads()), ("playing", 1))
            # One that took long does not make the wait longer.
            local.return_value += 2
            self.api.resolve("/sounds", dict(self.sounds, now=6200, cooldownUntil=8900))
            self.assertEqual((self.state(), self.board.note), ("waiting", "Ready again in 1 second"))
            self.assertAlmostEqual(self.board.phase["left"], 800, delta=1)
            local.return_value += 0.81
            self.assertEqual(self.state(), "ready")

    def test_a_sound_stopped_before_its_answer_came(self):
        ident = "0000000000000001"
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0) as local:
            self.board.show(True)
            self.api.resolve("/sounds", dict(self.sounds, now=5000))
            self.board.play(ident)
            local.return_value += 0.3
            self.p.event(PREFIX + "sound", {"busyUntil": 5550, "now": 5300})
            local.return_value += 0.05
            times = {"startedAt": 5020, "endsAt": 7020, "cooldownUntil": 8020, "now": 5020}
            self.api.resolve("/sounds/play?id=" + ident, times)
            self.assertEqual(self.state(), "waiting")
            self.assertAlmostEqual(self.board.phase["left"], 950, delta=1)

    def test_own_sound_stopped_while_the_board_is_closed(self):
        ident = "0000000000000001"
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0) as local:
            self.board.show(True)
            self.api.resolve("/sounds", dict(self.sounds, now=5000))
            self.board.play(ident)
            times = {"startedAt": 5000, "endsAt": 9000, "cooldownUntil": 10000, "now": 5000}
            self.api.resolve("/sounds/play?id=" + ident, times)
            self.board.read()
            self.api.resolve("/sounds", dict(self.sounds, now=5000, cooldownUntil=10000))
            self.board.show(False)
            local.return_value += 1
            self.p.event(PREFIX + "sound", {"busyUntil": 6250, "now": 6000})
            self.assertEqual((self.state(), self.board.phase["left"], self.reads()), ("waiting", 1000, 0))
            local.return_value += 1
            self.assertEqual(self.state(), "ready")

    def test_the_clock_of_the_server_is_set(self):
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0) as local:
            self.board.show(True)
            self.api.resolve("/sounds", dict(self.sounds, now=9_000_000, busyUntil=9_005_000))
            self.assertEqual(self.state(), "busy")
            for now in (5_000_000, 12_000_000):
                local.return_value += 1
                self.board.read()
                self.api.resolve("/sounds", dict(self.sounds, now=now, busyUntil=0))
                self.assertEqual(self.state(), "ready")
                self.p.event(PREFIX + "sound", {"busyUntil": now + 2000, "now": now})
                self.assertEqual((self.state(), self.board.phase["left"]), ("busy", 2000))

    def test_the_bar_is_right_again_after_standby(self):
        """A timer stands still in standby. So it never waits for long."""
        ident = "0000000000000001"
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0) as local:
            self.board.show(True)
            self.api.resolve("/sounds", dict(self.sounds, now=5000))
            self.board.play(ident)
            times = {"startedAt": 5000, "endsAt": 11000, "cooldownUntil": 12000, "now": 5000}
            self.api.resolve("/sounds/play?id=" + ident, times)
            self.assertEqual(self.board._tick.interval(), 1000)
            local.return_value += 3600
            self.board._tick.timeout.emit()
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
            self.sounds["now"] += 1000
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
        with patch("matty.soundboard.time.clock_gettime", return_value=1000.0) as local:
            self.p.event(PREFIX + "sound", {"busyUntil": 6000})
            self.assertEqual((self.state(), self.board.loaded), ("ready", False))
            self.board.show(True)
            self.assertFalse(self.board.loaded)
            # A plugin after 4.12.0 says what time it has with the sound.
            local.return_value += 0.1
            self.p.event(PREFIX + "sound", {"busyUntil": 5000, "now": 2000})
            # The board was read a moment before that.
            self.api.resolve("/sounds", dict(self.sounds, now=1990))
            self.assertEqual((self.state(), self.board.phase["left"]), ("busy", 3000))
            local.return_value += 3
            self.p.event(PREFIX + "sound", {"busyUntil": 5000, "now": 5000})
            self.assertEqual(self.state(), "ready")

    def test_unopened_board_knows_its_own_wait(self):
        path = "/sounds/play?id=0000000000000001"
        now, local = time.time() * 1000, time.clock_gettime(time.CLOCK_BOOTTIME)
        answer = {"startedAt": now, "endsAt": now + 1000, "cooldownUntil": now + 60000}
        self.board.play("0000000000000001")
        self.api.resolve(path, answer, date=formatdate(now / 1000, usegmt=True))
        self.assertEqual(self.state(), "playing")
        with patch("matty.soundboard.time.clock_gettime", return_value=local + 5):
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
