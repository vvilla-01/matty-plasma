"""A settings file that an older Matty still reads after a newer one has saved it, and the other way round."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from matty.config import Config

SITE = {"version": 1, "servers": [{"name": "Example", "url": "https://example.invalid"}], "settings": {}}


class StepBackTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(Config, "settings_root", self.root))

    def saved(self, config):
        config.save()
        return json.loads(config.path.read_text())

    def test_only_a_setting_that_says_something_is_new_in_the_file(self):
        config = Config()
        config.load(dict(SITE, default=""))
        saved = self.saved(config)
        self.assertNotIn("messageSounds", saved["settings"])
        self.assertIn("activityBanners", saved["settings"])
        self.assertNotIn("messageSounds", json.loads(config.public())["settings"])
        config = Config()
        self.assertEqual((config.warning, config.settings["messageSounds"]), ("", "All"))
        config.settings["messageSounds"] = "Mentions"
        self.assertEqual(self.saved(config)["settings"]["messageSounds"], "Mentions")
        config = Config()
        self.assertEqual(config.settings["messageSounds"], "Mentions")
        config.settings["messageSounds"] = "All"
        self.assertNotIn("messageSounds", self.saved(config)["settings"])

    def test_notifying_about_everything_is_off_and_left_out_until_somebody_wants_it(self):
        config = Config()
        self.assertFalse(config.settings["notifyAll"])
        self.assertNotIn("notifyAll", self.saved(config)["settings"])
        config.settings["notifyAll"] = True
        self.assertTrue(self.saved(config)["settings"]["notifyAll"])
        self.assertTrue(Config().settings["notifyAll"])

    def test_the_default_is_kept_over_a_site_that_says_otherwise(self):
        defaults = self.root / "defaults.json"
        defaults.write_text(json.dumps(dict(SITE, settings={"messageSounds": "Off"})))
        config = Config(defaults)
        self.assertEqual(config.settings["messageSounds"], "Off")
        config.settings["messageSounds"] = "All"
        self.assertEqual(self.saved(config)["settings"]["messageSounds"], "All")
        self.assertEqual(Config(defaults).settings["messageSounds"], "All")

    def test_the_browser_for_youtube_needs_no_new_setting(self):
        config = Config()
        config.load(dict(SITE, default="", settings={"useVacuumTube": False}))
        self.assertEqual(config.settings["youTubeApp"], "Browser")
        self.assertEqual(self.saved(config)["settings"]["useVacuumTube"], False)
        for text in (config.path.read_text(), config.public()):
            self.assertNotIn("youTubeApp", json.loads(text)["settings"])
        config = Config()
        self.assertEqual((config.warning, config.settings["youTubeApp"]), ("", "Browser"))
        config.settings.update(youTubeApp="Automatic", useVacuumTube=True)
        self.assertNotIn("youTubeApp", self.saved(config)["settings"])
        self.assertEqual(Config().settings["youTubeApp"], "Automatic")
        config.settings["youTubeApp"] = "FreeTube"
        self.assertEqual(self.saved(config)["settings"]["youTubeApp"], "FreeTube")
        self.assertEqual(Config().settings["youTubeApp"], "FreeTube")

    def test_a_site_can_choose_the_app_and_a_person_another(self):
        defaults = self.root / "defaults.json"
        defaults.write_text(json.dumps(dict(SITE, settings={"youTubeApp": "OpenTubeX"})))
        config = Config(defaults)
        self.assertEqual(config.settings["youTubeApp"], "OpenTubeX")
        self.assertIn("youTubeApp", json.loads(config.public())["settings"])
        for app, on in (("Automatic", True), ("Browser", False), ("OpenTubeX", True)):
            config.settings.update(youTubeApp=app, useVacuumTube=on)
            config.save()
            self.assertEqual(Config(defaults).settings["youTubeApp"], app)
        # What an older Matty saved: the switch as it is by itself, or switched off.
        for on, app in ((True, "OpenTubeX"), (False, "Browser")):
            config.path.write_text(json.dumps(dict(SITE, settings={"useVacuumTube": on})))
            self.assertEqual(Config(defaults).settings["youTubeApp"], app)

    def write(self, content, mode=0o600):
        """Save this as the settings and return a new Config that has read them."""
        path = Config().path
        path.parent.mkdir(mode=0o700, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())
        path.chmod(mode)
        return Config()

    def test_what_a_newer_version_added_is_kept(self):
        later = {"name": "Later", "url": "https://later.invalid", "color": {"dark": "red"}}
        config = self.write(
            {
                "version": 1,
                "servers": [dict(later, url="https://later.invalid/"), *SITE["servers"]],
                "default": "https://example.invalid",
                "settings": {"theme": "OLED", "autoConnect": True, "remember": True, "glow": ["a", 2]},
                "rooms": {"one": [1]},
            }
        )
        config.set_logins(["https://later.invalid"])
        self.assertEqual(config.warning, "")
        self.assertEqual([s["name"] for s in config.servers], ["Later", "Example"])
        self.assertEqual((config.settings["theme"], config.default), ("OLED", "https://example.invalid"))
        self.assertNotIn("glow", config.settings)
        self.assertEqual(config.resume_sites, ["https://later.invalid"])
        config.settings["theme"] = "Dim"
        saved = self.saved(config)
        self.assertEqual((saved["settings"]["theme"], saved["settings"]["glow"]), ("Dim", ["a", 2]))
        self.assertEqual((saved["rooms"], saved["servers"][0]), ({"one": [1]}, later))
        for word in ("glow", "rooms", "dark"):
            self.assertNotIn(word, config.public().decode())
        self.assertEqual(self.saved(Config()), saved)
        config = Config()
        config.servers = config.servers[1:]
        self.assertEqual(self.saved(config)["servers"], SITE["servers"])
        self.assertEqual([p.name for p in config.path.parent.glob("settings*")], ["settings.json"])

    def test_a_value_that_is_not_accepted_leaves_the_others(self):
        content = dict(SITE, settings={"theme": "Dawn", "accent": "Red", "vimKeys": 1, "autoConnect": True})
        config = self.write(content)
        self.assertEqual(
            config.warning, "Cannot load theme, vimKeys from settings.json. The default applies."
        )
        self.assertEqual((config.settings["theme"], config.settings["vimKeys"]), ("System", False))
        self.assertEqual((config.settings["accent"], config.servers), ("Red", SITE["servers"]))
        self.assertFalse(config.settings["autoConnect"])
        self.assertEqual(self.saved(config)["settings"]["accent"], "Red")
        self.assertEqual(json.loads(Path(f"{config.path}.bad").read_text()), content)
        self.assertEqual(Config().warning, "")

    def test_a_file_that_cannot_be_used_is_set_aside_once(self):
        deep = b'{"settings": {"glow": ' + b"[" * 100000 + b"]" * 100000 + b"}}"
        surrogate = b'{"settings": {"glow": "\\ud800"}}'
        for content in (
            b"{broken",
            b"[]",
            dict(SITE, version=2),
            {"servers": [{"url": 5}]},
            deep,
            surrogate,
        ):
            with self.subTest(content=content[:20] if isinstance(content, bytes) else content):
                config = self.write(content, 0o640)
                self.assertTrue(config.warning.startswith("Cannot load settings.json."))
                self.assertFalse(config.servers or config.settings["autoConnect"])
                before, bad = config.path.read_bytes(), Path(f"{config.path}.bad")
                self.assertFalse(bad.exists())
                self.assertEqual(self.saved(config)["servers"], [])
                config.settings["theme"] = "Dim"
                config.save()
                self.assertEqual((bad.read_bytes(), bad.stat().st_mode & 0o777), (before, 0o640))
                self.assertEqual((Config().warning, Config().settings["theme"]), ("", "Dim"))
                bad.unlink()

    def test_a_file_stays_in_its_place_when_the_new_one_cannot_be_written(self):
        config = self.write(dict(SITE, settings={"theme": "Dawn"}))
        before, bad = config.path.read_bytes(), Path(f"{config.path}.bad")
        replace, moved = os.replace, []

        def only_the_first(*args, **kw):
            moved.append(args)
            if len(moved) == 2:
                raise OSError
            replace(*args, **kw)

        for name, failure in (("fsync", OSError), ("replace", only_the_first)):
            with self.subTest(name):
                with patch(f"os.{name}", side_effect=failure), self.assertRaises(OSError):
                    config.save()
                self.assertEqual([p.name for p in config.path.parent.iterdir()], ["settings.json"])
                self.assertEqual(config.path.read_bytes(), before)
                self.assertEqual(Config().servers, SITE["servers"])
        self.assertEqual(self.saved(config)["servers"], SITE["servers"])
        self.assertEqual(bad.read_bytes(), before)

    def test_only_a_file_of_ones_own_is_set_aside(self):
        config = self.write(SITE)
        elsewhere = self.root / "elsewhere.json"
        config.path.rename(elsewhere)
        config.path.symlink_to(elsewhere)
        config = Config()
        self.assertTrue(config.warning)
        with self.assertRaises(FileExistsError):
            config.save()
        self.assertTrue(config.path.is_symlink())
        config.path.unlink()
        # What an administrator wrote is refused whole, and the person's own file stays in its place.
        defaults = self.root / "defaults.json"
        defaults.write_text(json.dumps(dict(SITE, settings={"theme": "OLED", "glow": True})))
        self.write(SITE)
        config = Config(defaults)
        self.assertIn("defaults.json", config.warning)
        self.assertEqual(config.settings["theme"], "System")
        config.save()
        self.assertFalse(list(config.path.parent.glob("*.bad")))


if __name__ == "__main__":
    unittest.main()
