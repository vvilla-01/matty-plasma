"""The offline transcript protocol does not need a microphone or a Qt session."""

import io
import itertools
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from matty import dictation_worker as worker


class DictationWorkerTests(unittest.TestCase):
    def setUp(self):
        self.lib = Mock()
        self.lib.vosk_model_new.return_value = 31
        self.lib.vosk_recognizer_new.return_value = 72
        self.accept = self.lib.vosk_recognizer_accept_waveform
        self.accept.return_value = 0
        self.partial = self.lib.vosk_recognizer_partial_result
        self.partial.return_value = b'{"partial":""}'
        self.final = self.lib.vosk_recognizer_final_result
        self.final.return_value = b'{"text":""}'
        self.output = io.StringIO()

    def run_audio(self, data, clock=None):
        with patch.object(worker, "_library", return_value=self.lib), patch.object(worker, "time") as timer:
            timer.monotonic.side_effect = itertools.count() if clock is None else clock
            worker.transcribe(io.BytesIO(data), self.output)
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    def test_endpoints_keep_previous_words_but_replace_partial_words(self):
        self.accept.side_effect = [0, 0, 1, 0, 0]
        self.partial.side_effect = [
            b'{"partial":"meet"}',
            b'{"partial":"meet"}',
            b'{"partial":"at too"}',
            b'{"partial":"at two"}',
        ]
        self.lib.vosk_recognizer_result.return_value = b'{"text":" meet  me "}'
        self.final.return_value = b'{"text":"at two"}'
        block = bytes(worker.CHUNK)
        result = self.run_audio(block * 4 + b"\x00\x01")
        self.assertEqual(
            result,
            [
                {"partial": "meet"},
                {"partial": "meet me"},
                {"partial": "meet me at too"},
                {"partial": "meet me at two"},
                {"final": "meet me at two"},
            ],
        )
        self.accept.assert_called_with(72, b"\x00\x01", 2)
        self.lib.vosk_recognizer_new.assert_called_once_with(31, 16_000)
        self.assertEqual(
            self.lib.mock_calls[-2:], [call.vosk_recognizer_free(72), call.vosk_model_free(31)]
        )

    def test_throttle_queued_audio_without_losing_the_last_word(self):
        self.partial.return_value = b'{"partial":"how"}'
        self.final.return_value = b'{"text":"how soon"}'
        result = self.run_audio(bytes(worker.CHUNK * 4), itertools.repeat(5.0))
        self.assertEqual(result, [{"partial": "how"}, {"final": "how soon"}])
        self.assertEqual(self.accept.call_count, 4)
        self.partial.assert_called_once()

    def test_silence_has_no_interim_and_one_empty_final(self):
        self.assertEqual(worker.LIMIT, 125 * 16_000 * 2)
        self.assertEqual(self.run_audio(bytes(worker.LIMIT)), [{"final": ""}])

    def test_odd_trailing_byte_and_oversize_stream_are_rejected(self):
        for size in (worker.CHUNK + 1, worker.LIMIT + 2):
            with self.subTest(size=size), self.assertRaises(ValueError):
                self.run_audio(bytes(size))
        self.final.assert_not_called()
        self.assertEqual(self.output.getvalue(), "")

    def test_decoder_failure_never_commits_partial_as_final(self):
        self.partial.return_value = b'{"partial":"not done"}'
        self.accept.side_effect = [0, -1]
        with self.assertRaises(RuntimeError):
            self.run_audio(bytes(worker.CHUNK * 2))
        self.assertEqual(json.loads(self.output.getvalue()), {"partial": "not done"})
        self.final.assert_not_called()
        self.lib.vosk_recognizer_free.assert_called_once_with(72)
        self.lib.vosk_model_free.assert_called_once_with(31)

    def test_missing_model_never_calls_native_recognizer_with_null(self):
        self.lib.vosk_model_new.return_value = None
        with self.assertRaises(RuntimeError):
            self.run_audio(b"")
        self.lib.vosk_recognizer_new.assert_not_called()
        self.lib.vosk_model_free.assert_not_called()
        self.assertEqual(self.output.getvalue(), "")

    def test_failed_recognizer_releases_model_and_emits_nothing(self):
        self.lib.vosk_recognizer_new.return_value = None
        with self.assertRaises(RuntimeError):
            self.run_audio(b"")
        self.lib.vosk_model_free.assert_called_once_with(31)
        self.lib.vosk_recognizer_free.assert_not_called()
        self.assertEqual(self.output.getvalue(), "")

    @unittest.skipUnless(
        Path(worker.LIBRARY).is_file() and Path(worker.MODEL.decode()).is_dir(),
        "Optional Fedora Vosk library and Matty speech model required",
    )
    def test_installed_engine_keeps_silence_and_errors_private(self):
        for pcm, ok in ((bytes(32_000), True), (b"x", False)):
            with self.subTest(valid=ok):
                result = subprocess.run(
                    [sys.executable, "-IB", worker.__file__],
                    input=pcm,
                    capture_output=True,
                    timeout=30,
                )
                self.assertEqual(result.returncode == 0, ok)
                self.assertEqual(result.stderr, b"")
                self.assertEqual(result.stdout, b'{"final":""}\n' if ok else b"")
