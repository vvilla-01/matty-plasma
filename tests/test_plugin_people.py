"""Matty Plugin 4.8: member access, levels, profile looks and the stream address."""

import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from test_plugin import Site, fixture

from matty import looks
from matty.plugin import BOARDS, PREFIX, Plugin


class PeopleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Site()
        self.p = Plugin(self.api)
        self.addCleanup(self.p.reset)

    def open(self, access, snapshot):
        self.p.start()
        self.api.resolve("/access", access)
        self.api.resolve("/streams", snapshot)

    def paths(self):
        return [call[1] for call in self.api.calls]

    def test_member_may_do_only_what_the_server_lists(self):
        doc = fixture("access-everybody")
        self.open(doc, fixture("snapshot"))
        self.assertTrue(self.p.member and self.p.canVote and self.p.canJoin)
        self.assertNotEqual(self.p.access, "linked")
        self.p.reset()
        self.open(dict(doc, can=["vote", "publish"]), fixture("snapshot"))
        self.assertTrue(self.p.canVote)
        self.assertFalse(self.p.canJoin)
        plan = self.p.plans[0]
        if not plan["attending"]:
            self.p.join(plan["id"], True)
            self.assertFalse([path for path in self.paths() if "/schedule" in path])
        for broken in (None, "vote", {"vote": True}):
            self.p.reset()
            self.open(dict(doc, can=broken), fixture("snapshot"))
            self.assertFalse(self.p.canVote or self.p.canJoin)

    def test_stream_address_is_shown_only_when_safe(self):
        self.open(fixture("access-whip"), fixture("snapshot"))
        self.assertEqual(self.p.streamAddress, "https://tv.example.com/api/whip")
        for bad in (
            "http://tv.example.com/api/whip",
            "https://user:pass@tv.example.com/whip",
            "https://tv.example.com/whip?key=1",
            "https://tv.example.com/whip#a",
            "https://tv.example.com/a b",
            "https://",
            "javascript:alert(1)",
            7,
        ):
            self.assertEqual(looks.stream_address(bad), "")

    def test_levels_follow_the_snapshot(self):
        snapshot = fixture("snapshot-levels")
        self.open(dict(fixture("access"), access="linked"), snapshot)
        self.assertEqual(self.p.level("lvbob000000000000000000001", True), -1)  # Not read yet.
        self.api.resolve("/levels", fixture("levels"), etag='"l"')
        self.assertEqual(self.p.level("lvbob000000000000000000001", True), 3)
        self.assertEqual(self.p.level("somebody", True), 0)
        self.assertEqual(self.p.level("a-bot", False), -1)
        self.p.profile("u-bob")
        self.api.resolve("/levels/person?id=u-bob", fixture("levels-person"))
        card = self.p.rankCard("u-bob")
        self.assertEqual((card["level"], card["place"], card["needed"]), (3, 1, 295))
        self.assertAlmostEqual(card["progress"], 125 / 295)
        self.p._update({key: value for key, value in snapshot.items() if key != "levels"})
        self.assertFalse(self.p.levelsOn)
        self.assertEqual(self.p.level("lvbob000000000000000000001", True), -1)
        self.assertEqual(self.p.rankCard("u-bob"), {})

    def test_looks_are_validated_and_reread_on_change(self):
        snapshot = fixture("snapshot")
        self.open(dict(fixture("access"), access="linked"), snapshot)
        people = dict(
            fixture("looks")["people"],
            odd={"name": "red", "background": "url(x)", "text": "#ffffff"},
            blind={"background": "#808080"},
        )
        self.api.resolve("/looks", {"version": snapshot["looks"]["version"], "people": people}, etag='"k"')
        bob = self.p.look("boblook0000000000000000000")
        self.assertEqual((bob["background"], bob["text"]), ("#1d2b4f", "#ffffff"))
        dave = self.p.look("davelook000000000000000000")
        self.assertTrue(dave["picture"] and dave["animated"])
        self.assertEqual(len(dave["crop"]), 4)
        self.assertNotIn("background", self.p.look("odd"))
        self.assertEqual(self.p.look("blind"), {})
        with patch("matty.plugin.random.randrange", return_value=0):
            self.p._update(dict(snapshot, looks={"version": "0" * 16}))
        self.assertTrue(self.p._people_timer.isActive())
        self.p._people_timer.timeout.emit()
        self.assertIn("/looks", self.paths())

    def test_a_look_picture_may_be_webp(self):
        entry = fixture("looks")["people"]["davelook000000000000000000"]
        for kind, known in (("webp", True), ("jpeg", True), ("avif", False), ("png", False)):
            picture = {"v": entry["picture"]["v"], "type": kind}
            self.assertEqual("picture" in looks.look(dict(entry, picture=picture)), known, kind)

    def test_save_look_sends_colors_and_keeps_the_servers_sentence(self):
        self.open(dict(fixture("access"), access="linked"), fixture("snapshot"))
        self.api.resolve("/looks", fixture("looks"))
        self.p.saveLook({"name": "red"})
        self.assertTrue(self.p.lookError)
        self.assertNotIn("/me/look", self.paths())
        self.p.saveLook({"name": "#F2C14E", "background": "", "accent": ""})
        # What a plugin before 4.11.1 says of a background no text can be read on.
        refusal = {"error": "No text can be read on that background.", "code": "bad_look"}
        call = self.api.resolve("/me/look", refusal, refusal["error"], 400)
        self.assertEqual(call[0], "PUT")
        self.assertEqual(call[2], {"name": "#f2c14e", "background": None, "accent": None})
        self.assertEqual(self.p.lookError, refusal["error"])
        self.p.saveLook({"name": "#f2c14e", "background": "#1d2b4f"})
        self.api.resolve("/me/look", fixture("look-saved"))
        self.assertEqual(self.p.lookError, "")
        self.assertIn("/looks", self.paths())

    def test_a_moved_background_keeps_the_one_chosen(self):
        moved = looks.look(fixture("look-moved"))
        self.assertEqual(
            (moved["background"], moved["chosenBackground"], moved["text"]),
            ("#163d79", "#1b4a92", "#ffffff"),
        )

    def test_chat_board_and_banner_are_independent(self):
        self.open(dict(fixture("access"), access="linked"), fixture("snapshot-levels"))
        self.p.selectSection(BOARDS)
        self.api.resolve("/boards", fixture("boards-chat"))
        self.assertGreater(self.p.boards["chatTotal"], 0)
        self.assertIn("xp", self.p.boards["chat"][0])

    def test_websocket_snapshot_turns_looks_off(self):
        self.open(dict(fixture("access"), access="linked"), fixture("snapshot"))
        self.api.resolve("/looks", fixture("looks"))
        self.assertTrue(self.p.looksOn)
        self.p.event(PREFIX + "streams", fixture("event-streams"))
        if "looks" not in self.p._snapshot:
            self.assertEqual(self.p.look("boblook0000000000000000000"), {})


if __name__ == "__main__":
    unittest.main()
