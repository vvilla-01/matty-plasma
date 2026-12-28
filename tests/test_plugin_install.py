"""Install of a newer Matty Plugin: the bundle's own word on which Mattermost it needs."""

import gzip
import io
import json
import tarfile
import unittest

from PySide6.QtCore import QCoreApplication
from test_plugin import Site

from matty import plugin_bundle
from matty.extra_admin import MAT, MM, Admin


def bundle(plugin, before=100_000):
    """A bundle as the plugin packs one: its files in one folder, plugin.json after the big ones."""
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        folder = tarfile.TarInfo("ceo.villa.matty")
        folder.type = tarfile.DIRTYPE
        tar.addfile(folder)
        files = {
            "server/dist/plugin-linux-amd64": bytes(before),
            "webapp/plugin.json": b'{"min_server_version": "99.0.0"}',
        }
        if plugin is not None:
            files["plugin.json"] = plugin if isinstance(plugin, bytes) else json.dumps(plugin).encode()
        for name, content in files.items():
            entry = tarfile.TarInfo("ceo.villa.matty/" + name)
            entry.size = len(content)
            tar.addfile(entry, io.BytesIO(content))
    return packed.getvalue()


NEEDS = bundle({"id": "ceo.villa.matty", "version": "4.13.0", "min_server_version": "12.2.0"})


class Server(Site):
    base, token = "https://example.invalid", "token"

    def request(self, method, path, callback, body=None, **options):
        self.calls.append((method, path, body, options, callback))


class MinimumTests(unittest.TestCase):
    def test_minimum_of_a_bundle(self):
        self.assertEqual(plugin_bundle.minimum(NEEDS), "12.2.0")
        self.assertEqual(
            plugin_bundle.minimum(bundle({"min_server_version": "12.2.0"}, 3_000_000)), "12.2.0"
        )

    def test_nothing_that_reads(self):
        header = bytearray(512)
        header[:11] = b"plugin.json"
        for data in (
            b"",
            b"test",
            NEEDS[: len(NEEDS) // 2],
            gzip.compress(b""),
            gzip.compress(bytes(header)),
            gzip.compress(bytes(1024)),
            bundle(None),
            bundle(b"no json"),
            bundle(b"[" * 200_000),
            bundle([]),
            bundle({"min_server_version": 12}),
            bundle({"min_server_version": "later"}),
        ):
            self.assertEqual(plugin_bundle.minimum(data), "")

    def test_only_so_much_is_unpacked(self):
        large = bundle({"min_server_version": "12.2.0"}, 3_000_000)
        self.assertEqual(plugin_bundle.minimum(large, 2_000_000), "")

    def test_versions(self):
        self.assertLess(plugin_bundle.version("12.2.0"), plugin_bundle.version("12.10.0-rc1"))
        for value in (None, "", "12.2", "of the moment", 12):
            self.assertIsNone(plugin_bundle.version(value))


class InstallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def installing(self, data):
        self.api = Server()
        self.admin = Admin(self.api)
        self.admin._is_admin = True
        self.admin._change(update={"ready": True, "latest": "4.13.0"})
        self.told = []
        self.admin.notice.connect(self.told.append)
        self.admin.installUpdate("4.13.0")
        self.api.resolve(MAT + "/admin/update/bundle", data, **{"x-matty-update-version": "4.13.0"})

    def paths(self):
        return [call[1] for call in self.api.calls]

    def test_an_older_mattermost_keeps_its_plugin(self):
        self.installing(NEEDS)
        self.api.resolve(MM + "/config/client?format=old", {"Version": "12.1.4"})
        self.assertEqual(self.paths(), [])
        told = "Matty Plugin 4.13.0 needs Mattermost 12.2.0 or newer. Update Mattermost first."
        self.assertEqual(self.told, [told])
        self.assertEqual(
            (self.admin.adminInfo["installing"], self.admin.adminInfo["updateError"]), ("", told)
        )

    def test_a_mattermost_that_takes_it_or_does_not_say_gets_the_same_bytes(self):
        for config in ({"Version": "12.2.0"}, {"Version": "13.0.0"}, {"Version": "?"}, {}, None):
            self.installing(NEEDS)
            self.api.resolve(MM + "/config/client?format=old", config, "" if config else "No answer")
            self.assertEqual(self.paths(), [MM + "/plugins"])
            self.assertIn(NEEDS, self.api.calls[0][2])

    def test_a_bundle_that_names_none_goes_on_at_once(self):
        self.installing(bundle({}))
        self.assertEqual(self.paths(), [MM + "/plugins"])

    def test_nothing_goes_on_once_the_plugin_refuses_this_app(self):
        self.installing(NEEDS)
        self.admin._update_epoch += 1
        self.api.resolve(MM + "/config/client?format=old", {"Version": "12.2.0"})
        self.assertEqual(self.paths(), [])


if __name__ == "__main__":
    unittest.main()
