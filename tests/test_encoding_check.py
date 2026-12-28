"""Private encoding proof uses the real selection path and never starts a session."""

import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from chosen import Chosen

from matty import encoding_check
from matty.__main__ import main


class EncodingCheck(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, HOME=str(self.home)))
        self.clip = self.home / "private meeting.mp4"
        self.clip.write_bytes(b"synthetic-video")
        self.before = self.clip.read_bytes()
        Chosen(self)
        self.domain = self.enterContext(patch.object(encoding_check, "_check_domain"))
        self.prepare = self.enterContext(patch.object(encoding_check, "prepare_upload"))
        self.software = self.enterContext(
            patch.object(encoding_check, "software_h264", return_value="libopenh264")
        )
        self.output = StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(redirect_stderr(self.output))

    def test_scoped_cli_returns_success_only_for_verified_hardware(self):
        self.enterContext(patch.object(sys, "argv", ["matty-plasma", "--check-encoding", str(self.clip)]))
        with (
            patch("matty.__main__._application", side_effect=AssertionError("app must stay offline")),
            patch("matty.__main__.disable_dumping"),
        ):
            for attempts, mime, status in (
                ([0], "video/mp4", 0),
                ([0, 1], "video/webm", 2),
                ([1, 2], "video/mp4", 2),
                ([], "video/mp4", 2),
            ):
                with self.subTest(attempts=attempts):

                    def run(name, source, stop, progress):
                        self.assertEqual(source.name, self.clip.name)
                        self.assertEqual(source.read(), self.before)
                        for attempt in attempts:
                            progress(attempt, 0)
                            progress(attempt, 60)
                        return name, mime, b"discard this"

                    self.prepare.side_effect = run
                    self.assertEqual(main(), status)
        self.assertEqual(self.domain.call_count, 8)
        self.assertEqual(self.clip.read_bytes(), self.before)
        self.assertEqual(list(self.home.iterdir()), [self.clip])
        self.assertEqual(self.output.getvalue().count("PASS GPU"), 1)
        self.assertEqual(self.output.getvalue().count("H.264 works with libopenh264."), 2)
        self.assertEqual(self.output.getvalue().count("No GPU test."), 1)
        self.assertNotIn("private meeting", self.output.getvalue())

    def test_the_missing_encoder_is_named_only_if_it_was_looked_for_and_fails(self):
        for mime, encoder, said in (
            ("video/webm", "", "No software H.264 encoder works here"),
            ("video/webm", "libx264", "H.264 works with libx264."),
            ("audio/ogg", "", "No GPU test."),
        ):

            def run(name, source, stop, progress):
                progress(1, 0)
                return name, mime, b"output"

            self.prepare.side_effect = run
            self.software.return_value = encoder
            self.assertEqual(encoding_check.check_encoding(self.clip), 2)
            self.assertIn(said, self.output.getvalue().splitlines()[-1])

    def test_enforcement_is_checked_before_reading_any_file(self):
        self.domain.side_effect = RuntimeError("Expected matty_plasma_t")
        with patch.object(encoding_check, "desktop_files") as opened:
            self.assertEqual(encoding_check.check_encoding(self.clip), 1)
            opened.argument.assert_not_called()
        self.prepare.assert_not_called()

    def test_skips_links_and_replaced_inputs_and_rejects_mixed_modes(self):
        link = self.home / "linked.mp4"
        link.symlink_to(self.clip)
        self.assertEqual(encoding_check.check_encoding(link), 1)
        self.prepare.assert_not_called()

        def replace(name, source, stop, progress):
            self.clip.write_bytes(b"new")
            progress(0, 0)
            return name, "video/mp4", b"output"

        self.prepare.side_effect = replace
        self.assertEqual(encoding_check.check_encoding(self.clip), 1)
        self.assertNotIn("PASS GPU", self.output.getvalue())
        for arg in ("--demo", "--autostart", "--bigscreen", "--template", "--self-test-selinux"):
            with (
                patch.object(sys, "argv", ["matty-plasma", "--check-encoding", str(self.clip), arg]),
                self.assertRaises(SystemExit) as exc,
            ):
                main()
            self.assertEqual(exc.exception.code, 2)
