"""Dolphin can offer local files. The chat user must confirm the destination."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtDBus import QDBusMessage

from matty.paste import MAX_FILES
from matty.share import Share, selection
from matty.upload_limits import MAX_UPLOAD


class ShareTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.home / "Project notes.txt"
        self.file.write_bytes(b"test notes")
        self.payload = selection([self.file])
        self.client = Mock(composerBusy=False, attachments=[])
        self.client._can_upload.return_value = True
        self.client._paste_context.return_value = (1, 21, "https://server", "me", "room", "")
        self.share = Share()
        self.share.bind(self.client, Mock())

    def test_another_owner_of_the_name_is_never_replaced_or_offered_anything(self):
        for answer, status in (([True], 1), ([], 1), ([False], None)):
            with self.subTest(answer=answer), patch("matty.share.QDBusConnection") as connection:
                bus = connection.sessionBus.return_value
                bus.registerService.return_value = False
                bus.call.return_value.type.return_value = QDBusMessage.ReplyMessage
                bus.call.return_value.arguments.return_value = answer
                with patch("builtins.print"):
                    self.assertEqual(Share().start(), status)
                bus.unregisterObject.assert_called_once()
                (message, *_), _ = bus.call.call_args
                self.assertEqual(message.member(), "NameHasOwner")

    def test_receive_never_reads_or_uploads(self):
        with patch("matty.share.snapshot", side_effect=AssertionError):
            self.assertTrue(self.share.offer(self.payload))
            self.assertFalse(self.share.attach())
            self.assertTrue(self.share.review())
            self.share.cancel()
            self.assertFalse(self.share.attach())
        self.client._upload_bytes.assert_not_called()
        self.assertFalse(self.share.files)

    def test_confirm_can_only_upload_once(self):
        self.share.offer(self.payload)
        self.assertEqual(self.share.files[0]["name"], self.file.name)
        self.assertEqual(self.share.files[0]["folder"], str(self.home))
        self.assertEqual(self.share.files[0]["size"], self.file.stat().st_size)
        self.assertTrue(self.share.review())
        self.assertTrue(self.share.attach())
        self.assertFalse(self.share.attach())
        self.assertFalse(self.share.files)
        self.client._upload_bytes.assert_called_once_with(self.file.name, b"test notes")
        self.client.send.assert_not_called()

    def test_cannot_redirect_across_thread_channel_login_or_site(self):
        self.share.offer(self.payload)
        for i in range(6):
            self.assertTrue(self.share.review())
            context = list(self.client._paste_context.return_value)
            context[i] = "changed"
            self.client._paste_context.return_value = tuple(context)
            self.assertFalse(self.share.attach())
            self.assertTrue(self.share.files)
        self.client._upload_bytes.assert_not_called()

    def test_no_upload_without_real_session(self):
        self.client._can_upload.return_value = False
        self.share.offer(self.payload)
        self.assertFalse(self.share.review())
        self.assertFalse(self.share.attach())
        self.client._upload_bytes.assert_not_called()

    def test_reject_replacement_and_over_capacity(self):
        self.share.offer(self.payload)
        self.assertTrue(self.share.review())
        other = self.home / "Changes.txt"
        other.write_bytes(b"test")
        self.assertFalse(self.share.offer(selection([other])))
        self.assertEqual(self.share.files[0]["name"], self.file.name)
        self.client.attachments = [{}] * MAX_FILES
        self.assertFalse(self.share.attach())
        self.assertTrue(self.share.files)
        self.client._upload_bytes.assert_not_called()

    def test_modified_or_symlinked_files_stop_whole_batch(self):
        other = self.home / "Other.txt"
        for action in ("modify", "replace"):
            other.write_bytes(b"signed")
            self.share.offer(selection([self.file, other]))
            self.share.review()
            if action == "modify":
                other.write_bytes(b"modified")
            else:
                other.unlink()
                other.symlink_to(self.file)
            self.assertFalse(self.share.attach())
            self.client._upload_bytes.assert_not_called()
            self.assertFalse(self.share.files)

    def test_unsupported_selections(self):
        fifo = self.home / "fifo"
        os.mkfifo(fifo)
        link = self.home / "link"
        link.symlink_to(self.file)
        large = self.home / "large"
        with large.open("wb") as target:
            target.truncate(MAX_UPLOAD + 1)
        for values in (
            [],
            [self.file] * (MAX_FILES + 1),
            [link],
            [fifo],
            [large],
            [self.home],
            ["/proc/self/status"],
            ["/home/user/.ssh/config"],
            ["https://example.com/photo"],
            ["/home/user/picture\u202e.exe"],
            ["//server/file"],
            ["file:///tmp/test"],
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                selection(values)

    def test_untrusted_messages_have_no_privileged_actions(self):
        for payload in [
            "f" * 70_000,
            "{",
            "[]",
            "false",
            json.dumps({"method": "send"}),
            json.dumps([["/etc/file", [0] * 4]]),
            json.dumps([["../other", [0] * 5]]),
            json.dumps([["/home/user/.gnupg/secret", [0] * 5]]),
            json.dumps([["/tmp/file", [0, False, 0, 0, 0]]]),
            json.dumps([["/tmp/file", [0, 0, MAX_UPLOAD + 1, 0, 0]]]),
        ]:
            self.assertFalse(self.share.offer(payload))
        self.assertFalse(self.share.files)
        self.client._upload_bytes.assert_not_called()

    def test_confined_paths_stay_local_to_the_user_home(self):
        with (
            patch.object(Path, "read_bytes", return_value=b"user_u:r:matty_plasma_t:s0"),
            patch.object(Path, "home", return_value=self.home),
        ):
            self.assertEqual(selection([self.file]), self.payload)
            with self.assertRaises(ValueError):
                selection(["/etc/hosts"])

    def test_text_share_preserves_plain_markup_and_draft_without_uploading(self):
        value = "<b>Game night</b>\r\nhttps://example.invalid/a?room=45&open=0"
        self.client.currentDraft.return_value = "Original draft  "
        self.client._contains_credential.return_value = False
        self.assertTrue(self.share.offer(json.dumps({"text": value})))
        self.assertFalse(self.share.attach())
        self.assertTrue(self.share.review())
        self.client.draft.assert_not_called()
        self.assertTrue(self.share.attach())
        self.assertFalse(self.share.attach())
        self.client.draft.assert_called_once_with("Original draft\n" + value.replace("\r\n", "\n"))
        self.client._upload_bytes.assert_not_called()
        self.client.send.assert_not_called()

    def test_reject_text_secrets_and_unsafe_input_before_preview(self):
        for text in (
            "   ",
            "a" * 16001,
            "\x00image",
            "/settings theme",
            "Authorization: Basic dG9rZW4=",
            "See Bearer test",
            "https://a:b@example.invalid/",
            "https://example.invalid/?access_token=secret",
            "https://example.invalid/#token%3Ddemo",
            "hello\u202ebye",
            "secret=private",
            "MMAUTHTOKEN=session",
            "865ce51a-222b-400a-a3c1-3cc84500ffa3",
            "-----BEGIN PRIVATE KEY-----",
        ):
            with self.subTest(text=text[:40]):
                self.assertFalse(self.share.offer(json.dumps({"text": text})))
        self.assertFalse(self.share.text)
        self.client.draft.assert_not_called()

    def test_credential_checks_at_review_and_confirmation(self):
        self.client.currentDraft.return_value = ""
        payload = json.dumps({"text": "the session value"})
        self.client._contains_credential.return_value = True
        self.assertTrue(self.share.offer(payload))
        self.assertFalse(self.share.review())
        self.assertFalse(self.share.text)
        self.client._contains_credential.return_value = False
        self.assertTrue(self.share.offer(payload))
        self.assertTrue(self.share.review())
        self.client._contains_credential.return_value = True
        self.assertFalse(self.share.attach())
        self.client.draft.assert_not_called()

    def test_changed_text_destination_and_cancel(self):
        self.client._contains_credential.return_value = False
        self.assertTrue(self.share.offer(json.dumps({"text": "New note"})))
        self.assertTrue(self.share.review())
        self.client._paste_context.return_value = (2, 1, "other", "user", "room", "")
        self.assertFalse(self.share.attach())
        self.assertTrue(self.share.review())
        self.share.cancel()
        self.assertFalse(self.share.attach())
        self.client.draft.assert_not_called()
