"""Verification evidence must remain independent and bound to the current session."""

import base64
import hashlib
import os
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QObject, Qt, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_plugin import FIXTURES, Site, fixture

from matty import release
from matty.__main__ import _window
from matty.config import Config
from matty.extra_admin import Admin
from matty.plugin import Plugin


def access(check="report", state="none", release_state="signed", **extra):
    return dict(
        fixture("access"),
        version="4.0.0",
        access="linked",
        app=dict(check=check, state=state, **extra),
        release=dict(state=release_state, version="4.0.0"),
    )


class VerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Site()
        self.panel = Plugin(self.api)
        self.addCleanup(self.panel.reset)

    def grant(self, *args, **kwargs):
        self.panel.refresh()
        self.api.resolve("/access", access(*args, **kwargs))
        return self.panel.verificationReport

    def wait(self):
        self.assertTrue(QThreadPool.globalInstance().waitForDone(4000))
        self.app.processEvents()

    def test_companion_fixtures_and_admin_revocation(self):
        self.panel.refresh()
        self.api.resolve("/access", fixture("access-app-verified"))
        self.api.resolve("/release", fixture("release-unsigned"))
        self.wait()
        self.assertTrue(self.panel.enabled)
        self.assertEqual(self.panel.verificationReport["sessionState"], "verified")
        self.assertEqual(self.panel.verificationReport["releaseState"], "unsigned")
        self.api.base, self.api.token = "https://example.invalid", "token"
        admin = Admin(self.api)
        admin.watch_plugin(self.panel)
        admin._is_admin = True
        admin._change(update={"ready": True, "latest": "4.7.0"})
        admin.installUpdate("4.7.0")
        self.api.resolve("/streams", fixture("refusal-app-outdated"), "Denied", 403)
        self.assertEqual(admin.adminInfo["update"], {})
        self.assertFalse(admin.adminInfo["installing"])
        self.grant()
        # A later grant must not resume the old bundle download.
        self.api.resolve("/admin/update/bundle", b"test", **{"x-matty-update-version": "4.7.0"})
        self.assertTrue(self.panel.enabled)
        admin.watch_plugin(None)

    def test_signed_plugin_does_not_authorize_the_app(self):
        folder = FIXTURES / "verify"
        keys = Path(self.enterContext(tempfile.TemporaryDirectory()))
        pins = {}
        doc = dict(state="signed", version="4.0.0", manifest=(folder / "manifest.txt").read_text())
        for alg in ("mldsa87", "rsa"):
            pem = (folder / f"throwaway-{alg}.pem").read_text()
            (keys / f"matty-{alg}.pem").write_text(pem)
            pins[alg] = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
            doc[alg] = base64.b64encode((folder / f"manifest.{alg}.sig").read_bytes()).decode()
        with patch.object(release, "PINS", keys), patch.object(release, "DIGESTS", pins):
            self.grant("require")
            self.api.resolve("/release", doc)
            self.wait()
            status = self.panel.verificationReport
            self.assertEqual(status["releaseState"], "verified")
            self.assertEqual(status["sessionState"], "blocked")
            self.assertFalse(self.panel.enabled or self.panel.bannersAvailable)
            self.panel.unlink()
            self.panel.link("test")
            self.assertEqual(self.api.calls, [])
            for alg in pins:
                self.grant("require", "verified")
                self.api.resolve("/release", dict(doc, **{alg: ""}))
                self.wait()
                status = self.panel.verificationReport
                self.assertEqual(status["releaseState"], "failed")
                self.assertEqual(status["sessionState"], "verified")
                self.assertTrue(self.panel.enabled)

    def test_report_and_development_are_distinct_from_verified(self):
        for mode, verdict, label in [
            ("report", "none", "pending"),
            ("report", "unverified", "failed"),
            ("off", "none", "off"),
            ("require", "verified", "development"),
        ]:
            status = self.grant(mode, verdict, "unsigned", development=True)
            self.assertEqual(status["sessionState"], label)
            self.assertTrue(self.panel.enabled)
            self.api.resolve("/release", {"state": "unsigned", "version": "4.0.0"})
            self.wait()
            self.assertEqual(self.panel.verificationReport["releaseState"], "unsigned")
        self.assertFalse(any("/app/" in call[1] for call in self.api.calls))

    def test_stale_worker_and_http_replies(self):
        self.grant()
        first = self.panel._release_ticket
        self.panel._check(False)
        self.api.resolve("/access", access(release_state="altered"))
        self.api.resolve("/release", {"state": "signed"})
        self.panel.releaseResult.emit(first, "verified", "wrong")
        self.assertEqual(self.panel.verificationReport["releaseState"], "failed")
        self.grant()
        second = self.panel._release_ticket
        self.grant()
        self.panel.releaseResult.emit(second, "verified", "stale")
        self.assertEqual(self.panel.verificationReport["releaseState"], "checking")
        third = self.panel._release_ticket
        self.panel.refresh()
        self.api.resolve("/access", None, "Missing", 404)
        self.panel.releaseResult.emit(third, "verified", "stale")
        self.assertFalse(self.panel.available)
        self.assertEqual(self.panel.verificationReport["releaseState"], "unavailable")
        self.panel.reset()
        self.panel.releaseResult.emit(third, "verified", "stale")
        self.assertEqual(self.panel.verificationReport["sessionState"], "unavailable")

    def test_refusal_precedes_outstanding_grant_and_revokes_routes(self):
        self.grant("require", "verified")
        self.panel.refresh()
        self.api.resolve("/streams", fixture("refusal-app-unverified"), "Denied", 403)
        self.api.resolve("/access", access("require", "verified"))
        self.assertFalse(self.panel.busy or self.panel.enabled or self.panel.bannersAvailable)
        self.assertTrue(self.panel.appBlocked)
        self.assertEqual(self.panel.verificationReport["sessionState"], "blocked")
        status = self.grant("off", minimum="100.0.0")
        self.assertEqual(status["sessionState"], "outdated")
        self.assertIn("100.0.0", status["policy"])
        self.assertFalse(self.panel.enabled or self.panel.bannersAvailable)
        self.grant("report")
        self.assertTrue(self.panel.enabled)

    def test_unknown_membership_and_fresh_policy_are_independent(self):
        self.grant("require", "verified")
        self.panel.refresh()
        self.api.resolve("/access", dict(access("require", "verified"), access="unknown"))
        self.assertTrue(self.panel.enabled)
        self.panel.refresh()
        self.api.resolve("/access", dict(access("require", "none"), access="unknown"))
        self.assertFalse(self.panel.enabled)
        self.assertEqual(self.panel.verificationReport["sessionState"], "blocked")

    def test_unknown_required_policy_does_not_retain_a_pass(self):
        self.grant("require", "verified")
        self.panel.refresh()
        self.api.resolve("/access", None, "No response", 503)
        self.assertFalse(self.panel.enabled or self.panel.bannersAvailable)
        self.assertEqual(self.panel.verificationReport["sessionState"], "unavailable")
        self.grant("report")
        self.panel.refresh()
        self.api.resolve("/access", {"code": "app_outdated"}, "Denied", 403)
        self.assertFalse(self.panel.enabled or self.panel.bannersAvailable)
        self.assertIn("newer", self.panel.error)
        self.assertFalse(self.panel._retry.isActive())

    def test_malformed_and_mismatched_release_announcements(self):
        for app in (["bad"], {"check": ["unexpected"]}, {"minimum": "1.2.3", "check": "bad"}):
            self.panel.refresh()
            self.api.resolve(
                "/access", dict(access(), app=app, release={"state": "signed", "version": "4.0.1"})
            )
            self.assertFalse(self.panel.enabled)
            self.assertEqual(self.panel.verificationReport["releaseState"], "failed")
            self.assertEqual(self.api.calls, [])
        self.assertEqual(release.check_release({"state": "signed"}, "4.0.0", "unsigned")[0], "failed")
        self.assertEqual(
            release.check_release({"state": "unsigned", "version": "4.0.1"}, "4.0.0")[0], "failed"
        )

    def test_bigscreen_settings_and_plugin_entry(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home))

        def probe(win, client):
            def tap(key, modifier=Qt.NoModifier):
                QTest.keyClick(win, key, modifier)
                QTest.qWait(120)

            win.showNormal()
            win.resize(1280, 720)
            win.requestActivate()
            client.demo()
            QTest.qWait(480)
            tap(Qt.Key_Comma, Qt.ControlModifier)
            tap(Qt.Key_Left)
            for _ in range(7):
                tap(Qt.Key_Down)
            tap(Qt.Key_Right)
            self.assertEqual(win.activeFocusItem().objectName(), "recheckVerification")
            self.assertEqual(win.findChild(QObject, "verifyApp").property("verdict"), "unsigned")
            self.assertEqual(win.findChild(QObject, "verifyServer").property("verdict"), "unavailable")
            with patch.object(client.plugin, "refresh") as refresh:
                tap(Qt.Key_Select)
                refresh.assert_not_called()
            tap(Qt.Key_Left)
            self.assertEqual(win.activeFocusItem().objectName(), "settingsPage7")
            tap(Qt.Key_Back)
            tap(Qt.Key_L, Qt.ControlModifier)
            client.plugin.selectSection(5)
            QTest.qWait(300)
            shortcut = win.findChild(QObject, "pluginVerification")
            self.assertTrue(shortcut.isVisible())
            shortcut.forceActiveFocus()
            tap(Qt.Key_Select)
            QTest.qWait(200)
            self.assertEqual(win.activeFocusItem().objectName(), "recheckVerification")
            tap(Qt.Key_Back)
            self.assertTrue(shortcut.hasActiveFocus())

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
