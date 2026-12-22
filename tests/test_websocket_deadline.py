"""Drive the socket callbacks and timers directly. No real network or sleeps."""

import json
import os
import unittest
from unittest.mock import Mock, patch

from PySide6.QtWidgets import QApplication

from matty.network import Transport


def emit(signal, *args):
    signal.connect.call_args.args[0](*args)


class WebSocketDeadlineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch("matty.network.QNetworkAccessManager"))
        self.factory = self.enterContext(patch("matty.network.QWebSocket", side_effect=self.socket))
        self.api = Transport()
        self.addCleanup(self.api.reset)
        self.api.base = "https://example.invalid/team"
        self.api.my_id, self.api.token = "iris", "synthetic"
        self.states, self.events = [], []
        self.reject = Mock()
        self.api.connection.connect(self.states.append)
        self.api.realtime.connect(lambda name, data: self.events.append(name))
        self.api.rejected.connect(self.reject)

    def socket(self, parent):
        ws = Mock()
        ws.isValid.return_value = True

        def opened(url):
            self.assertTrue(parent.handshake.isActive())
            ws.requestUrl.return_value = url

        ws.open.side_effect = opened
        return ws

    def start(self):
        self.api.listen()
        return self.api.socket

    def test_silent_upgrade_retries_once_even_without_disconnect_signal(self):
        ws = self.start()
        self.assertTrue(self.api.handshake.isSingleShot())
        self.assertEqual(self.api.handshake.interval(), 20000)
        self.api.handshake.timeout.emit()
        self.assertIsNone(self.api.socket)
        ws.abort.assert_called_once()
        ws.deleteLater.assert_called_once()
        self.assertTrue(self.api.retry_timer.isActive())
        self.assertFalse(self.api.handshake.isActive())
        self.api.retry_timer.timeout.emit()
        replacement = self.api.socket
        self.assertIsNot(replacement, ws)
        self.assertFalse(self.api.retry_timer.isActive())
        emit(ws.connected)
        emit(ws.errorOccurred)
        emit(ws.disconnected)
        emit(ws.textMessageReceived, '{"seq_reply":1,"status":"OK"}')
        ws.sendTextMessage.assert_not_called()
        self.assertIs(self.api.socket, replacement)
        self.assertTrue(self.api.handshake.isActive())
        self.assertEqual(self.states, [False])
        self.reject.assert_not_called()

    def test_pong_events_and_typing_do_not_complete_authentication(self):
        ws = self.start()
        emit(ws.connected)
        auth = json.loads(ws.sendTextMessage.call_args.args[0])
        self.assertEqual(
            auth, {"seq": 1, "action": "authentication_challenge", "data": {"token": "synthetic"}}
        )
        emit(ws.pong)
        emit(ws.textMessageReceived, '{"event":"posted","data":{}}')
        emit(ws.textMessageReceived, '{"seq_reply":true,"status":"OK"}')
        emit(ws.textMessageReceived, '{"seq_reply":2,"status":"OK"}')
        self.api.send("user_typing", {})
        self.api.check_connection()
        ws.sendTextMessage.assert_called_once()
        ws.ping.assert_not_called()
        self.assertFalse(self.events)
        self.assertFalse(self.states)
        self.assertTrue(self.api.handshake.isActive())
        ws.abort.side_effect = lambda: emit(ws.disconnected)
        self.api.handshake.timeout.emit()
        self.assertEqual(self.states, [False])
        self.assertEqual(self.api.retry, 2)
        self.reject.assert_not_called()

    def test_backoff_caps_and_only_authenticated_connection_resets_it(self):
        for delay in (1, 2, 4, 8, 16, 32, 60, 60):
            ws = self.start()
            emit(ws.connected)
            self.api.handshake.timeout.emit()
            self.assertEqual(self.api.retry_timer.interval(), delay * 1000)
        ws = self.start()
        emit(ws.connected)
        emit(ws.textMessageReceived, '{"seq_reply":1,"status":"OK"}')
        self.assertFalse(self.api.handshake.isActive())
        self.assertTrue(self.api.ping.isActive())
        self.api._handshake_timeout()
        self.api.send("user_typing", {})
        self.assertEqual(json.loads(ws.sendTextMessage.call_args.args[0])["seq"], 2)
        emit(ws.textMessageReceived, '{"event":"posted","data":{}}')
        self.assertEqual(self.events, ["posted"])
        self.api.check_connection()
        self.api.probe.timeout.emit()
        self.assertEqual(self.states[-2:], [True, False])
        self.assertEqual(self.api.retry_timer.interval(), 1000)
        self.assertFalse(self.api.ping.isActive())
        self.assertFalse(self.api.probe.isActive())

    def test_explicit_rejection_revalidates_but_timeout_does_not(self):
        ws = self.start()
        emit(ws.connected)
        emit(ws.textMessageReceived, '{"seq_reply":1,"status":"FAIL"}')
        self.reject.assert_called_once()
        self.assertTrue(self.api.retry_timer.isActive())
        self.assertFalse(self.api.handshake.isActive())
        self.assertEqual(self.api.token, "synthetic")

    def test_reset_after_loss_or_during_handshake_never_resurrects_session(self):
        first = self.start()
        self.api.connection.connect(lambda online: self.api.reset())
        emit(first.errorOccurred)
        emit(first.disconnected)
        self.assertFalse(self.api.retry_timer.isActive())
        self.api.base = "https://other.invalid"
        self.api.my_id, self.api.token = "iris", "another"
        second = self.start()
        self.api.reset()
        self.assertFalse(self.api.handshake.isActive())
        emit(second.disconnected)
        self.api._handshake_timeout()
        self.assertEqual(self.states, [False])
        self.assertFalse(self.api.retry_timer.isActive())
