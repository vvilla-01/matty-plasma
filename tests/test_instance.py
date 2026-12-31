"""One owner through startup and teardown, including a missing or stalled bus."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtDBus import QDBusMessage

from matty.instance import claim, reclaim
from matty.linked_accounts import NOT_OURS, SCHEME
from matty.share import Share

LINK = f"{SCHEME}:/steam?from=https%3A%2F%2Fchat.example.com%2Fback&state=a-state&openid.sig=a%2Bb%3D"


class Starting(QObject):
    feedback = Signal(str)
    openChat = Signal()
    startupFallback = Signal()
    changed = Signal()
    retrying = busy = signedIn = False
    error = ""


class InstanceTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, XDG_ACTIVATION_TOKEN=""))
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.profile = self.home / "matty-plasma"
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def test_owner_crash_and_atomic_settings_replacement(self):
        run = [
            sys.executable,
            "-c",
            "from matty.instance import claim; from pathlib import Path; import sys; "
            "assert claim(Path(sys.argv[1])); print('ready', flush=True); sys.stdin.read()",
            str(self.profile),
        ]
        for _ in range(2):
            with subprocess.Popen(run, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as owner:
                try:
                    self.assertEqual(owner.stdout.readline(), b"ready\n")
                    self.assertFalse(claim(self.profile))
                    new = self.profile / "pending"
                    new.write_text("{}")
                    new.replace(self.profile / "settings.json")
                    self.assertFalse(claim(self.profile))
                finally:
                    owner.kill()
        self.assertEqual(os.listdir(self.profile), ["settings.json"])

    def test_refuses_linked_directory(self):
        self.profile.symlink_to(self.home)
        with self.assertRaises(PermissionError):
            claim(self.profile)

    def test_relaunch_waits_for_exiting_owner_without_extending_the_watchdog(self):
        # A normal launch may land after the old bus name is gone but
        # before its native playback and media workers release the lock.
        with (
            patch("matty.instance.claim", side_effect=[False, False, True]),
            patch("matty.instance.time") as clock,
        ):
            clock.monotonic.side_effect = [101, 103]
            self.assertTrue(reclaim(self.profile, 100))
            self.assertEqual(clock.sleep.call_count, 2)
        with patch("matty.instance.claim", return_value=False), patch("matty.instance.time") as clock:
            clock.monotonic.side_effect = [109.99, 110.04]
            self.assertFalse(reclaim(self.profile, 100))
            clock.sleep.assert_called_once()

    def test_retired_receiver_refuses_late_requests_during_unregistration(self):
        bus, share, show = self.bus(), Share(), Mock()
        self.assertIsNone(share.start())
        share.bind(Mock(), show)

        def late_request(*_):
            self.assertFalse(share._receiver.Activate())
            self.assertFalse(share._receiver.ActivateWithToken("kwin-late"))
            self.assertFalse(share._receiver.Offer('{"text":"private"}'))
            self.assertFalse(share._receiver.Finish(LINK, ""))

        bus.unregisterService.side_effect = late_request
        share.retire()
        late_request()
        bus.unregisterService.assert_not_called()
        share.close()
        share.close()
        bus.unregisterService.assert_called_once()
        show.assert_not_called()
        self.assertFalse(share.text)

    def bus(self):
        bus = self.enterContext(patch("matty.share.QDBusConnection")).sessionBus.return_value
        bus.isConnected.return_value = True
        return bus

    def test_no_bus_never_creates_a_second_window(self):
        bus = self.bus()
        bus.isConnected.return_value = False
        self.assertEqual(Share().start(primary=False), 1)
        self.assertEqual(Share().start(primary=False, background=True), 0)
        self.assertIsNone(Share().start(primary=True))
        bus.registerService.assert_not_called()
        bus.call.assert_not_called()

    def test_stalled_owner_never_gets_a_second_window_or_repeated_offer(self):
        bus = self.bus()
        bus.call.return_value = QDBusMessage.createError("org.freedesktop.DBus.Error.NoReply", "timeout")
        for text, method in ((None, "Activate"), ("shared text", "Offer")):
            bus.call.reset_mock()
            self.assertEqual(Share().start(text=text, primary=False), 1)
            bus.call.assert_called_once()
            self.assertEqual(bus.call.call_args.args[0].member(), method)
        bus.registerObject.assert_not_called()

    def test_startup_race_and_background_launch(self):
        bus = self.bus()
        self.assertEqual(Share().start(primary=False, background=True), 0)
        bus.call.assert_not_called()
        reply = Mock()
        reply.type.return_value = QDBusMessage.ReplyMessage
        reply.arguments.return_value = [True]
        bus.call.side_effect = [
            QDBusMessage.createError("org.freedesktop.DBus.Error.NameHasNoOwner", "starting"),
            reply,
        ]
        self.assertEqual(Share().start(primary=False), 0)
        self.assertEqual(bus.call.call_count, 2)
        bus.registerService.assert_not_called()

    def test_wayland_activation_token_is_for_launch_only_and_older_owners_still_work(self):
        bus = self.bus()
        os.environ["XDG_ACTIVATION_TOKEN"] = "kwin-test-2"
        reply = Mock()
        reply.type.return_value = QDBusMessage.ReplyMessage
        reply.arguments.return_value = [True]
        bus.call.side_effect = [
            QDBusMessage.createError("org.freedesktop.DBus.Error.UnknownMethod", "previous RPM"),
            reply,
            reply,
        ]
        self.assertEqual(Share().start(primary=False), 0)
        self.assertEqual(Share().start(primary=False, text="hello"), 0)
        launch, fallback, offer = [c.args[0] for c in bus.call.call_args_list]
        self.assertEqual((launch.member(), launch.arguments()), ("ActivateWithToken", ["kwin-test-2"]))
        self.assertEqual((fallback.member(), fallback.arguments()), ("Activate", []))
        self.assertEqual((offer.member(), offer.arguments()), ("Offer", ['{"text": "hello"}']))

    def test_the_end_of_a_sign_in_goes_to_the_matty_that_runs(self):
        bus = self.bus()
        bus.call.return_value.type.return_value = QDBusMessage.ReplyMessage
        bus.call.return_value.arguments.return_value = [True]
        for token in ("kwin-test-3", ""):
            os.environ["XDG_ACTIVATION_TOKEN"] = token
            self.assertEqual(Share().start(link=LINK, primary=False), 0)
            sent = bus.call.call_args.args[0]
            self.assertEqual((sent.member(), sent.arguments()), ("Finish", [LINK, token]))
        # KDE's opener writes a space out. What goes on is the address as the server's page wrote it.
        spaced = LINK + "&openid.error=Not%20now"
        self.assertEqual(Share().start(link=QUrl(spaced).toString(), primary=False), 0)
        self.assertEqual(bus.call.call_args.args[0].arguments(), [spaced, ""])
        # Matty of the previous RPM runs still. It did not start a sign-in, so nothing is tried again.
        bus.call.reset_mock()
        bus.call.return_value = QDBusMessage.createError("org.freedesktop.DBus.Error.UnknownMethod", "old")
        with patch("builtins.print"):
            self.assertEqual(Share().start(link=LINK, primary=False), 1)
        bus.call.assert_called_once()
        for link in ("", LINK.replace("steam", "gitlab"), "https://example.com/?a=b", LINK + "\n"):
            with patch("builtins.print") as said:
                self.assertEqual(Share().start(link=link), 1)
            self.assertNotIn("a-state", str(said.call_args))
        bus.registerService.assert_not_called()

    def test_only_an_answer_from_a_sign_in_is_taken(self):
        share, show = Share(), Mock()
        client = Mock()
        plugin = client.panels.return_value = [(Mock(), True)]
        own = plugin[0][0].linkedAccounts
        for link, token in ((LINK, "a b"), (LINK, "a" * 513), ("", ""), (LINK.replace(":/", "://"), "")):
            self.assertFalse(share._receiver.Finish(link, token))
        # Before the window is up it waits for it.
        self.assertTrue(share._receiver.Finish(LINK, "kwin-test-4"))
        own.finish.assert_not_called()
        share.bind(client, show)
        answer = "https://chat.example.com/back", "state=a-state&openid.sig=a%2Bb%3D"
        own.finish.assert_called_once_with("steam", *answer, True)
        show.assert_called_once_with(token="kwin-test-4")
        share.bind(client, show)
        own.finish.assert_called_once()
        self.assertTrue(share._receiver.Finish(LINK, ""))
        self.assertEqual(own.finish.call_count, 2)
        client.feedback.emit.assert_not_called()
        # Started by the browser alone: whoever began the sign-in is gone.
        own.finish.return_value = False
        self.bus()
        share = Share()
        self.assertIsNone(share.start(link=LINK))
        client, said = Starting(), []
        client.feedback.connect(said.append)
        share.bind(client, show)
        # Opening the first of several servers takes away what was said before.
        self.assertEqual(said, [])
        client.changed.emit()
        self.assertEqual(said, [])
        client.openChat.emit()
        client.startupFallback.emit()
        client.error = "Offline."
        client.changed.emit()
        self.assertEqual(said, [NOT_OURS])
        # Or the only server's session has ended.
        self.bus()
        share = Share()
        self.assertIsNone(share.start(link=LINK))
        client.error = ""
        share.bind(client, show)
        client.busy, client.error = True, "Session expired."
        client.changed.emit()
        self.assertEqual(said, [NOT_OURS])
        client.busy = False
        client.changed.emit()
        client.openChat.emit()
        self.assertEqual(said, [NOT_OURS] * 2)

    def test_pending_token_activates_once_and_malformed_input_is_rejected(self):
        share, show = Share(), Mock()
        for invalid in ("", "value\n", "a" * 513, "a b"):
            self.assertFalse(share._receiver.ActivateWithToken(invalid))
        self.assertTrue(share._receiver.ActivateWithToken("kwin-test-1"))
        share.bind(Mock(), show)
        share.bind(Mock(), show)
        show.assert_called_once_with(token="kwin-test-1")
        self.assertTrue(share._receiver.Activate())
        show.assert_called_with(token="")

    def test_disappearing_owner_requires_a_new_lock_and_never_replays_shares(self):
        bus = self.bus()
        bus.call.return_value = QDBusMessage.createError("org.freedesktop.DBus.Error.NoReply", "gone")
        recover = Mock(return_value=True)
        self.assertEqual(Share().start(text="hello", primary=False, recover=recover), 1)
        recover.assert_not_called()
        bus.registerService.assert_not_called()
        self.assertIsNone(Share().start(primary=False, recover=recover))
        recover.assert_called_once_with()
        bus.registerService.assert_called_once()

    def test_unrelated_service_never_receives_share(self):
        bus = self.bus()
        bus.registerService.return_value = False
        self.assertEqual(Share().start(text="private text"), 1)
        bus.unregisterObject.assert_called_once()
        # Only the bus itself is asked, about the name.
        (((message, *_), _),) = bus.call.call_args_list
        self.assertEqual((message.service(), message.member()), ("org.freedesktop.DBus", "NameHasOwner"))
