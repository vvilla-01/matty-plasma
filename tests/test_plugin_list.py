"""Server plugins: the Matty Plugin is listed as itself, whatever the server calls it."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config

LISTED = [
    {"id": "ceo.villa.matty", "name": "Matty", "version": "4.13.0"},
    {"id": "com.github.manland.mattermost-plugin-gitlab", "name": "GitLab", "version": "1.9.0"},
]


class PluginList(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp))

    def rows(self, name, value="text"):
        """What the rows say, top to bottom. A Repeater's items are no children for findChildren."""
        sheet = self.win.findChild(QObject, "serverPlugins")
        code = """(function walk(item) {
            const found = item.objectName === "%s" ? [item.%s] : []
            return found.concat(...Array.from(item.children).map(walk))
        })(contentItem)"""
        expression = QQmlExpression(QQmlEngine.contextForObject(self.win), sheet, code % (name, value))
        found, _ = expression.evaluate()
        self.assertFalse(expression.hasError(), expression.error().toString())
        return found.toVariant() if hasattr(found, "toVariant") else found

    def look(self, mode, width):
        def answer(method, path, callback, *_, **__):
            if path == "/api/v4/plugins/webapp":
                callback(LISTED, "")

        def probe(win, client):
            self.win = win
            win.showNormal()
            win.resize(width, 800)
            client.demo()
            with patch.object(client.api, "request", side_effect=answer):
                client._demo = client.api.demo = False
                client.api.base = client._site = "https://example.invalid"
                client.api.token = "example"
                client.changed.emit()
                client.plugin._preview = False
                client.plugin._access.update(access="linked", configured=True, contract=4, name="Acme TV")
                client.plugin.changed.emit()
                self.assertEqual(client.plugin.name, "Acme TV")
                win.findChild(QObject, "profilePlugins").clicked.emit()
                QTest.qWait(500)
                self.assertEqual(self.rows("pluginName"), ["Matty Plugin", LISTED[1]["id"]])
                self.assertEqual(self.rows("pluginVersion"), ["4.13.0", "1.9.0"])
                self.assertEqual(self.rows("pluginNative", "visible"), [True, False])
                self.assertEqual(self.rows("pluginIcon", "visible"), [True, False])
                about = self.rows("pluginAbout")
                self.assertIn("live streams", about[0])
                self.assertEqual(about[1], "Standard integrations")
                self.assertNotIn("Acme TV", " ".join(about))
                # A long id wraps, so that its version still fits beside it.
                room = self.rows("pluginVersion", "parent.width - item.x - item.width")
                self.assertGreaterEqual(min(room), -1)
                client.disconnectServer()

        self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)

    def test_on_the_desktop(self):
        self.look("Desktop", 1100)

    def test_in_a_narrow_window(self):
        self.look("Desktop", 380)

    def test_on_a_tv(self):
        self.look("Bigscreen", 1280)


if __name__ == "__main__":
    unittest.main()
