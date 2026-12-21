"""Only transport and reachability changes should affect existing sessions."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QNetworkInformation as Info
from PySide6.QtWidgets import QApplication

from matty.connectivity import Connectivity
from matty.network import Transport

Route = Info.TransportMedium
State = Info.Reachability


class Network(QObject):
    transportMediumChanged = Signal(object)
    reachabilityChanged = Signal(object)
    medium = Route.Ethernet
    reach = State.Online

    def transportMedium(self):
        return self.medium

    def reachability(self):
        return self.reach


class TestConnectivity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.network = Network()
        self.load = self.enterContext(patch("matty.connectivity.network_info", return_value=self.network))
        self.client = c = QObject()
        c.template = c.isDemo = False
        c.api = SimpleNamespace(offline=False)
        c.restoreTimer = Mock()
        c.restoreTimer.isActive.return_value = False
        c.retryNow = Mock()
        self.routing = SimpleNamespace(call=Mock(active=True))
        c._accounts = {
            name: Mock(
                api=Mock(offline=False, demo=False), closed=False, user={"id": "user"}, rate_limited=False
            )
            for name in ("first", "parked", "waiting", "limited", "closed")
        }
        c._accounts["waiting"].user = {}
        c._accounts["limited"].user = {}
        c._accounts["limited"].rate_limited = True
        c._accounts["closed"].closed = True

    def watch(self):
        self.monitor = Connectivity(self.client, self.routing)
        self.addCleanup(self.monitor.close)

    def report(self, medium, reach):
        self.network.medium = medium
        self.network.reach = reach
        self.network.transportMediumChanged.emit(medium)
        self.network.reachabilityChanged.emit(reach)
        self.assertTrue(self.monitor.settle.isActive())
        self.monitor.settle.stop()
        self.monitor.check()

    def test_loss_then_return_probes_every_open_account_without_changing_server(self):
        self.watch()
        c = self.client
        self.report(Route.Unknown, State.Disconnected)
        self.routing.call.network_changed.assert_called_once_with(False, False)
        c._accounts["first"].api.check_connection.assert_not_called()
        self.report(Route.Unknown, State.Disconnected)
        self.report(Route.WiFi, State.Site)
        self.report(Route.WiFi, State.Online)
        self.assertEqual(self.routing.call.network_changed.call_count, 2)
        self.routing.call.network_changed.assert_called_with(True, False)
        for key in ("first", "parked"):
            c._accounts[key].api.check_connection.assert_called_once()
        c._accounts["closed"].api.check_connection.assert_not_called()
        c._accounts["waiting"].authenticate.assert_called_once()
        c._accounts["limited"].authenticate.assert_not_called()
        c.retryNow.assert_not_called()

    def test_first_report_and_unknown_do_not_switch_or_reset_a_call(self):
        self.network.reach = State.Unknown
        self.watch()
        self.report(Route.WiFi, State.Online)
        self.report(Route.Unknown, State.Unknown)
        self.report(Route.WiFi, State.Local)
        self.routing.call.network_changed.assert_not_called()
        self.report(Route.Ethernet, State.Online)
        self.routing.call.network_changed.assert_called_once_with(True, True)
        self.monitor.close()
        self.network.transportMediumChanged.emit(Route.WiFi)
        self.assertFalse(self.monitor.settle.isActive())

    def test_template_and_offline_do_not_load_the_backend(self):
        self.client.template = True
        self.watch()
        self.client.template = False
        self.client.api.offline = True
        self.watch()
        self.load.assert_not_called()

    def test_pending_login_accelerates_and_idle_voice_stays_idle(self):
        self.watch()
        self.routing.call.active = False
        self.client.restoreTimer.isActive.return_value = True
        self.report(Route.WiFi, State.Online)
        self.client.retryNow.assert_called_once()
        self.routing.call.network_changed.assert_not_called()

    def test_socket_probe_uses_existing_transport_and_stops_on_reset(self):
        api = Transport()
        api.base, api.my_id, api.token = "https://test.invalid", "user", "synthetic"
        api.listen = Mock()
        api.retry_timer.start(60000)
        api.check_connection()
        api.listen.assert_called_once()
        self.assertFalse(api.retry_timer.isActive())
        api.socket = sock = Mock()
        api.ping.start()
        api.check_connection()
        api.check_connection()
        sock.ping.assert_called_once()
        self.assertTrue(api.probe.isActive())
        api.reset()
        self.assertFalse(api.probe.isActive())
        api.check_connection()
        api.listen.assert_called_once()
        api._probe_timeout()
        sock.abort.assert_called_once()
