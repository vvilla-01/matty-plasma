"""Loopback REST completes before the account's first live WebSocket."""

import unittest
from unittest.mock import patch

if __package__:
    from . import test_session as fixture
else:
    import test_session as fixture


class FirstConnection(unittest.TestCase):
    make_client = fixture.SessionTests.make_client
    until = fixture.SessionTests.until
    tearDown = fixture.SessionTests.tearDown

    @classmethod
    def setUpClass(cls):
        fixture.SessionTests.setUpClass()
        cls.app = fixture.SessionTests.app

    def setUp(self):
        fixture.SessionTests.setUp(self)
        c, server = self.client, self.server
        # Delay only the initial socket. The eventual handshake and all
        # timeline and membership requests use the loopback transport.
        with patch.object(fixture.Transport, "listen"):
            c.login(server.url, "token", "", server.token, "")
            self.until(lambda: c.posts and not c.api.replies)
        self.owner = c._active
        self.assertFalse(c.online)
        self.assertEqual(self.count("/channels/town/posts"), 1)

    def count(self, route):
        return sum(path == route for _, path, *_ in self.server.calls)

    def connect_socket(self):
        self.owner.api.listen()
        self.until(lambda: self.owner.online and not self.client.api.replies)
        self.assertEqual(self.count("/users/me"), 1)
        self.assertEqual(self.owner.api.token, self.server.token)
        self.assertIs(self.client._accounts[self.server.url], self.owner)

    def park(self):
        self.client.chooseServers()
        # Remove the ordinary switch refresh so only reconnect can trigger it.
        self.owner.refresh.stop()
        self.assertFalse(self.owner.active)

    def test_clean_first_success_does_not_reload_timeline(self):
        self.connect_socket()
        self.assertEqual(self.count("/channels/town/posts"), 1)
        self.assertEqual(self.count("/users/me/teams/dev/channels"), 1)

    def test_clean_first_success_does_not_resync_background(self):
        self.park()
        self.connect_socket()
        self.assertFalse(self.owner.refresh.isActive())
        self.assertEqual(self.count("/users/me/teams"), 1)

    def test_failed_attempts_catch_up_active_posts_once(self):
        self.owner.api.connection.emit(False)
        self.owner.api.connection.emit(False)
        self.server.messages["hello"] = dict(fixture.HELLO, message="Changed while offline")
        self.connect_socket()
        self.assertEqual(self.client.posts[0]["message"], "Changed while offline")
        self.assertEqual(self.count("/channels/town/posts"), 2)

    def test_failure_follows_account_to_background_and_only_refreshes_membership(self):
        self.owner.api.connection.emit(False)
        self.park()
        self.server.channels.append(dict(fixture.CHANNELS[0], id="newplace"))
        self.connect_socket()
        self.until(lambda: "newplace" in self.owner.channels and not self.owner.api.replies)
        self.assertIsNone(self.client._active)
        self.assertEqual(self.count("/users/me/teams/dev/channels"), 2)
        self.assertEqual(self.count("/channels/town/posts"), 1)
