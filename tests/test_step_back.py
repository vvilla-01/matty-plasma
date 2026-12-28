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

    def test_the_default_is_kept_over_a_site_that_says_otherwise(self):
        defaults = self.root / "defaults.json"
        defaults.write_text(json.dumps(dict(SITE, settings={"messageSounds": "Off"})))
        config = Config(defaults)
        self.assertEqual(config.settings["messageSounds"], "Off")
        config.settings["messageSounds"] = "All"
        self.assertEqual(self.saved(config)["settings"]["messageSounds"], "All")
        self.assertEqual(Config(defaults).settings["messageSounds"], "All")


if __name__ == "__main__":
    unittest.main()
