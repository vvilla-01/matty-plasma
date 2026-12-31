"""A settings file that Matty 0.41.0 still reads after a newer Matty has saved it."""

import json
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


if __name__ == "__main__":
    unittest.main()
