"""Editing one's own stream: what is asked of the server, and what never is."""

import unittest

from PySide6.QtWidgets import QApplication

from matty.my_stream import SECRET
from matty.plugin import Plugin

if __package__:
    from .test_plugin import Site, fixture
else:
    from test_plugin import Site, fixture

TOKEN = "0f8fad5b-d9cb-469f-a165-70867728950e"
PLAYING = {"category": "game", "title": "Hades II", "media": {"ref": "igdb:113112", "kind": "game"}}


class Form(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Site()
        self.p = Plugin(self.api)
        self.mine = self.p.myStream
        self.notices, self.saves, self.fills = [], [], []
        self.p.notice.connect(self.notices.append)
        self.mine.saved.connect(lambda: self.saves.append(1))
        self.mine.opened.connect(lambda: self.fills.append(1))

    def tearDown(self):
        self.p.reset()

    def start(self, version="4.11.1", access="linked"):
        self.p.start()
        self.api.resolve("/access", dict(fixture("access"), access=access, version=version))
        snapshot = fixture("snapshot")
        snapshot["clips"]["enabled"] = True
        self.api.resolve("/streams", snapshot, etag='"s"')
        self.api.calls.clear()

    def opened(self, public=True, playing=PLAYING, clips=None):
        self.start()
        self.mine.show()
        self.api.resolve(
            "/me/profile", {"available": True, "message": "", "motd": "Tuesday run", "isPublic": public}
        )
        self.api.resolve("/nowplaying", {"nowPlaying": playing})
        me = dict(fixture("me-linked-no-key"), media={"movies": False, "games": True, "igdb": True})
        self.api.resolve(
            "/me?key=no", me | {"clipsStreamer": clips or {"allowed": True, "downloads": True}}
        )
        self.assertEqual((self.fills, self.api.calls), ([1], []))

    def form(self, **changes):
        filled = {
            "title": self.mine.title,
            "category": self.mine.category,
            "playing": self.mine.playing,
            "ref": self.mine.playingRef,
        }
        return filled | self.mine.clips | changes

    def test_only_what_changed_is_sent(self):
        self.opened()
        self.assertEqual((self.mine.title, self.mine.playing), ("Tuesday run", "Hades II"))
        self.assertEqual(self.mine.clips, {"allowed": True, "downloads": True})
        self.mine.save(self.form())
        self.assertEqual((self.api.calls, self.saves, self.notices), ([], [1], []))
        self.mine.save(self.form(title="  Wednesday\nrun ", allowed=False))
        self.assertTrue(self.mine.busy)
        self.mine.save(self.form(title="Twice"))
        self.assertEqual(len(self.api.calls), 1)
        body = {"motd": "Wednesday run", "isPublic": True}
        sent = self.api.resolve("/me/profile", {"available": True, **body})
        self.assertEqual((sent[0], sent[2]), ("POST", body))
        sent = self.api.resolve("/clips/streamer", {"allowed": False})
        self.assertEqual((sent[0], sent[2]), ("PUT", {"allow": False}))
        self.assertEqual((self.saves, self.notices), ([1, 1], ["Your stream is updated."]))
        self.assertFalse(self.mine.busy)
        self.api.resolve("/streams", fixture("snapshot"))
        self.assertEqual(self.api.calls, [])

    def test_the_chat_is_offered_from_a_plugin_that_has_it(self):
        self.opened()
        self.assertFalse(self.mine.chatKnown)
        self.mine.save(self.form(chat=False))
        self.assertEqual((self.api.calls, self.saves), ([], [1]))
        self.mine.show()
        self.api.resolve("/me/profile", {"available": True, "motd": "", "isPublic": True})
        self.api.resolve("/nowplaying", {"nowPlaying": PLAYING})
        self.api.resolve("/me?key=no", fixture("me-stream-chat"))
        self.assertTrue(self.mine.chatKnown and self.mine.chat)
        self.mine.save(self.form(chat=True))
        self.assertEqual(self.api.calls, [])
        self.mine.save(self.form(chat=False))
        sent = self.api.resolve("/me/stream-chat", {"on": False})
        self.assertEqual((sent[0], sent[2]), ("PUT", {"on": False}))
        self.assertFalse(self.mine.chat)

    def test_joined_emoji_survive(self):
        self.opened()
        self.mine.save(self.form(title="Family 👨\u200d👩\u200d👧\u202e run"))
        self.assertEqual(self.api.calls[0][2]["motd"], "Family 👨\u200d👩\u200d👧 run")

    def test_form_ends_with_what_was_read(self):
        self.opened()
        self.assertTrue(self.mine.shown)
        self.p.reset()
        self.assertEqual((self.mine.shown, self.mine.title), (False, ""))

    def test_what_is_on(self):
        self.opened()
        self.mine.save(self.form(playing="Hades"))
        sent = self.api.resolve("/nowplaying", {"nowPlaying": {"category": "game", "title": "Hades"}})
        # The form sends the picked title only with its own words.
        self.assertEqual(sent[2], {"category": "game", "title": "Hades", "media": "igdb:113112"})
        self.mine.save(self.form(category="movie", playing="", ref=""))
        self.assertEqual(self.mine.problem, "Say what is on, or choose Nothing.")
        self.mine.save(self.form(category="movie", playing="x" * 81, ref=""))
        self.assertIn("80", self.mine.problem)
        self.api.calls.clear()
        self.mine.save(self.form(category="", playing="left over"))
        sent = self.api.resolve("/nowplaying", {"nowPlaying": None})
        self.assertEqual((sent[0], sent[2]), ("DELETE", None))
        self.assertEqual((self.mine.category, self.mine.playing), ("", ""))

    def test_hidden_stream_is_listed_again(self):
        self.opened(public=False)
        self.assertTrue(self.mine.hidden)
        self.mine.save(self.form())
        sent = self.api.resolve("/me/profile", {"available": True, "motd": "Tuesday run", "isPublic": True})
        self.assertEqual(sent[2], {"motd": "Tuesday run", "isPublic": True})
        self.assertFalse(self.mine.hidden)

    def test_a_secret_is_never_sent(self):
        self.opened()
        for changes in ({"title": f" Bearer {TOKEN}"}, {"playing": TOKEN}):
            self.mine.save(self.form(**changes))
            self.assertEqual(self.mine.problem, SECRET)
        self.mine.search("game", TOKEN)
        self.mine.save(self.form(title="é" * 201))
        self.assertIn("200", self.mine.problem)
        self.assertEqual(self.api.calls, [])

    def test_failure_keeps_the_rest_for_another_try(self):
        self.opened()
        self.mine.save(self.form(title="New", downloads=False))
        self.api.resolve("/me/profile", None, "Broadcast Box did not answer.", 502)
        self.assertEqual((self.mine.problem, self.saves), ("Broadcast Box did not answer.", []))
        self.assertEqual((self.mine.title, self.mine.busy), ("Tuesday run", False))
        self.mine.save(self.form(title="New", downloads=False))
        self.api.resolve("/me/profile", {"available": True, "motd": "New", "isPublic": True})
        self.api.resolve("/clips/streamer", None, "Not now.", 500)
        self.assertEqual((self.mine.title, self.mine.problem), ("New", "Not now."))
        self.mine.save(self.form(title="New", downloads=False))
        self.assertEqual([c[1] for c in self.api.calls], ["/clips/streamer"])

    def test_older_server_is_never_asked_for_the_key(self):
        for version in ("4.10.0", "4.9.0", "", "dev"):
            self.start(version)
            self.mine.show()
            self.assertEqual([c[1] for c in self.api.calls], ["/me/profile", "/nowplaying"], version)
            self.assertEqual(self.mine.clips, {})
        self.start(access="letIn")
        self.mine.show()
        self.assertEqual(self.api.calls, [])

    def test_title_that_cannot_be_read(self):
        self.start()
        self.mine.show()
        self.api.resolve(
            "/me/profile", {"available": False, "message": "Link your stream first.", "motd": ""}
        )
        self.api.resolve("/nowplaying", {"nowPlaying": {"category": "opera", "title": 5}})
        self.api.resolve("/me?key=no", None, "HTTP 500", 500)
        self.assertEqual((self.mine.titleKnown, self.mine.onKnown), (False, True))
        self.assertEqual(self.mine.problem, "Link your stream first.")
        self.mine.save({"title": "Ignored", "category": "", "playing": "", "ref": "", "allowed": False})
        self.assertEqual(self.api.calls, [])

    def test_suggestions(self):
        self.opened()
        self.mine.search("movie", "Quantum")
        self.mine.search("game", "h")
        self.assertEqual(self.api.calls, [])
        self.mine.search("game", "had")
        self.mine.search("game", "hades")
        old, new = self.api.calls
        self.assertEqual(new[2], {"kind": "game", "q": "hades"})
        rows = [
            {"ref": "igdb:113112", "title": "Hades", "label": "Game", "year": "2020"},
            {"ref": "https://x", "title": "Bad"},
            {"ref": "steam:5", "title": "\n"},
            None,
        ]
        new[4]({"results": rows}, "", 200, {})
        old[4]({"results": rows * 2}, "", 200, {})
        self.assertEqual(
            self.mine.suggestions, [{"ref": "igdb:113112", "title": "Hades", "about": "Game · 2020"}]
        )
        self.mine.hide()
        self.assertEqual((self.mine.suggestions, self.mine.titleKnown), ([], False))


if __name__ == "__main__":
    unittest.main()
