"""Plugin session enforcement without a network, wallet, microphone or distributor."""

import unittest
from unittest.mock import Mock, patch

from PySide6.QtNetwork import QNetworkReply
from PySide6.QtWidgets import QApplication

from matty import __version__, policy
from matty.extra_admin import Admin
from matty.network import Transport
from matty.push import BASE, Push
from matty.voice import Voice

SITE = "https://chat.invalid/team"
REQUIRED = {"check": "require", "state": "none"}


class AppPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_require_checks_the_session_and_not_the_release(self):
        for app in (None, {}, {"check": "off"}, {"check": "report", "state": "unverified"}):
            self.assertEqual(policy.denial(app), "")
        for state in ("none", "unverified"):
            self.assertEqual(policy.denial(dict(REQUIRED, state=state, signed=True)), "app_unverified")
        self.assertEqual(policy.denial(dict(REQUIRED, state="verified")), "")
        for bad in (False, [], "require", {"check": "optional"}, dict(REQUIRED, state=[])):
            self.assertEqual(policy.denial(bad), "app_policy_unknown")

    @patch("matty.policy.__version__", "0.10.2-test+local")
    def test_numeric_minimum_precedes_verification_even_when_off(self):
        for mode in ("off", "report", "require"):
            app = dict(REQUIRED, check=mode, minimum="0.10.3")
            self.assertEqual(policy.denial(app), "app_outdated")
            for minimum in ("0.10.2", "0.9.14"):
                self.assertEqual(policy.denial(dict(app, minimum=minimum, state="verified")), "")
            for minimum in ("latest", "0.010.2", "0.11", "1.2.3-beta", False, None, [], "9" * 5000):
                self.assertEqual(policy.denial(dict(app, minimum=minimum)), "app_policy_unknown")

    def test_identification_and_refusal_are_plugin_and_session_scoped(self):
        api = Transport()
        self.addCleanup(api.reset)
        api.base, api.token, api.http = SITE, "example", Mock()
        events = []
        api.appRefused.connect(events.append)
        for path, status, code, stale in (
            (BASE + "/voice/join", 403, "app_unverified", False),
            (BASE + "/me/push", 403, "app_outdated", False),
            (BASE + "/admin/update", 403, "locked", False),
            (BASE + "/access", 200, "app_unverified", False),
            (BASE + "/access", 403, "app_unverified", False),
            (BASE + "/release?version=4", 403, "app_outdated", False),
            (BASE + "/streams", 403, "app_unverified", True),
            ("/plugins/example/api/v1/test", 403, "app_unverified", False),
            ("/api/v4/users/me", 403, "app_outdated", False),
        ):
            events.clear()
            api.request("GET", path, lambda *_: events.append("done"))
            req = api.http.sendCustomRequest.call_args.args[0]
            plugin = path.startswith(BASE + "/")
            agent = (
                f"Matty/{__version__} (Linux; KDE Plasma)"
                if plugin
                else f"MattyPlasma/{__version__} (Linux; KDE) Mattermost/Matty"
            )
            self.assertEqual(bytes(req.rawHeader("User-Agent")), agent.encode())
            reply = api.http.sendCustomRequest.return_value
            reply.rawHeaderPairs.return_value = []
            reply.bytesAvailable.return_value = 32
            reply.attribute.return_value = status
            reply.error.return_value = QNetworkReply.NetworkError.NoError
            reply.property.return_value = False
            reply.readAll.return_value = ('{"code":"' + code + '"}').encode()
            if stale:
                api.epoch += 1
            reply.finished.connect.call_args.args[0]()
            denied = path in (BASE + "/voice/join", BASE + "/me/push")
            self.assertEqual(events, [] if stale else [code, "done"] if denied else ["done"])

    def test_voice_drops_on_refusal_and_still_leaves(self):
        api = Mock(base=SITE, my_id="me", token="example", demo=False, offline=False, allow_webrtc=True)
        voice = Voice(api)
        self.addCleanup(voice.reset)
        voice.sounds = False
        access = dict(contract=4, access="linked", voice={"talk": "on"})
        rooms = {"voice": {"connected": True, "channels": [{"id": 2}]}}
        voice.roster(dict(access, app=dict(REQUIRED, minimum="999.0.0")), rooms)
        self.assertFalse(voice.canJoin)
        voice.roster(access, rooms)
        self.assertTrue(voice.canJoin)
        with patch.object(voice, "_start"):
            voice.join(2)
        voice._session = 12
        voice._connected = True
        refreshed = Mock()
        voice.refreshRequested.connect(refreshed)
        voice.toggleMute()
        callback = api.request.call_args.args[2]
        callback({"code": "app_unverified"}, "Denied", 403, {})
        self.assertFalse(voice.active or voice.canJoin)
        self.assertEqual(api.request.call_args.args[1], BASE + "/voice/leave")
        refreshed.assert_called_once()

    def test_denial_prevents_push_registration_and_admin_bundle_install(self):
        cfg = Mock(template=False, warning=False, settings={"remember": True, "notifications": True})
        push = Push(cfg, inactive=True)
        self.addCleanup(push.close)
        push.bus = Mock()
        account = Mock(site=SITE, closed=False, cached=True)
        push.subscribe(account, "org.unifiedpush.Distributor.example")
        with patch("matty.push.Wallet") as wallet:
            account.api.request.call_args.args[2]({"app": REQUIRED, "push": {"state": "on"}}, "")
            wallet.assert_not_called()
        self.assertEqual(push.statuses[SITE], policy.message("app_unverified"))
        push.bus.request.assert_not_called()
        api = account.api
        api.demo = False
        admin = Admin(api)
        admin._is_admin = True
        admin._change(update={"ready": True, "latest": "4.7.0"})
        admin.loadUpdate(True)
        api.request.call_args.args[2]({"code": "app_outdated"}, "Denied", 403, {})
        self.assertEqual(admin.adminInfo["updateError"], policy.message("app_outdated"))
        self.assertEqual(admin.adminInfo["update"], {})

    def test_push_refusal_reaches_only_the_session_that_registered(self):
        push = Push(Mock(template=False), inactive=True)
        self.addCleanup(push.close)
        account = Mock(closed=False)
        account.api.token, account.api.epoch = "example", 2
        push.client = Mock(_accounts={SITE: account})
        with patch.object(Transport, "request"):
            push.send(SITE, "example", "POST", "/test", {}, {})
        transport = next(iter(push.requests))
        transport.appRefused.emit("app_unverified")
        account.api.appRefused.emit.assert_called_once_with("app_unverified")
        account.api.epoch += 1
        transport.appRefused.emit("app_unverified")
        account.api.epoch -= 1
        push.client._accounts[SITE] = Mock(closed=False)
        transport.appRefused.emit("app_unverified")
        account.api.appRefused.emit.assert_called_once()
        push.client._accounts[SITE].api.appRefused.emit.assert_not_called()
