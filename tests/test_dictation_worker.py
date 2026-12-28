"""The offline transcript protocol does not need a microphone or a Qt session."""

import importlib.util
import io
import json
import math
import queue
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from matty import dictation_worker as worker

TOKENS = ["<unk>", "▁hey", "▁fin", "▁thin", "▁Kai", "n", "to", "do", ".", "▁", "▁The", "▁the", "<blk>"]
ENGINE = importlib.util.find_spec("onnxruntime") is not None
if ENGINE:
    import numpy as np


def heard(*rows):
    """Rows of the model's answer. Each names its letters and their chances, and the gap gets the rest."""
    table = np.full((len(rows), len(TOKENS)), 1e-9)
    for line, row in zip(table, rows, strict=True):
        for token, chance in row.items():
            line[TOKENS.index(token)] = chance
        line[-1] = max(1e-9, 1 - sum(row.values()))
    return np.log(table).astype("f4")


GAP = {}


@unittest.skipUnless(ENGINE, "ONNX Runtime required")
class SpellerTests(unittest.TestCase):
    def setUp(self):
        self.words = {"hey", "fin", "thin", "do", "the"}

    def text(self, rows, *names):
        return worker.Speller(TOKENS, self.words, names).text(heard(*rows))

    def test_a_letter_counts_once_until_a_gap(self):
        self.assertEqual(self.text([{"▁fin": 1}, {"▁fin": 1}, GAP, {"n": 1}, {"n": 1}]), "finn")
        self.assertEqual(self.text([{"▁fin": 1}, {"n": 1}, GAP, {"n": 1}]), "finnn")
        self.assertEqual(self.text([GAP] * 3), "")
        self.assertEqual(self.text([]), "")

    def test_real_words_win_a_close_call(self):
        rows = [{"▁hey": 1}, GAP, {"▁the": 0.9}, {"do": 0.6}]
        # "thedo" is no word, so the gap that was almost as likely is taken.
        self.assertEqual(self.text(rows), "hey the")
        self.assertEqual(self.text([{"▁hey": 1}, GAP, {"▁the": 0.9}, {"do": 0.999}]), "hey thedo")

    def test_names_from_the_server_win_and_keep_their_spelling(self):
        rows = [{"▁Kai": 1}, {"to": 0.3, "do": 0.6}]
        self.assertEqual(self.text(rows), "Kaido")
        self.assertEqual(self.text(rows, "KaiTo"), "KaiTo")
        self.assertEqual(self.text([{"▁hey": 1}, {"▁thin": 0.8, "▁fin": 0.2}], "Fin"), "hey fin")
        # A user name says nothing about capitals, and a room called "The Lounge" nothing about "the".
        self.assertEqual(self.text(rows, "kaito"), "Kaito")
        self.assertEqual(self.text([{"▁hey": 1}, {"▁fin": 0.6, "▁the": 0.4}], "The"), "hey fin")

    def test_marks_follow_their_word_without_a_space(self):
        self.assertEqual(self.text([{"▁hey": 1}, {"▁": 1}, {".": 1}, {"▁The": 1}]), "hey. The")
        self.assertEqual(self.text([{"▁hey": 1}, {".": 1}, {"▁": 1}, {".": 1}]), "hey.")

    def test_equal_spellings_add_up(self):
        # Neither way to say "hey" is the single likeliest path, but together they are.
        rows = [{"▁hey": 0.55}, {"▁hey": 0.55}]
        best = worker.Speller(TOKENS, self.words)
        self.assertEqual(best.text(heard(*rows)), "hey")
        self.assertAlmostEqual(worker._either(math.log(0.25), math.log(0.5)), math.log(0.75))
        self.assertEqual(worker._either(-math.inf, -2.0), -2.0)
        self.assertEqual(worker._either(-math.inf, -math.inf), -math.inf)


@unittest.skipUnless(ENGINE, "ONNX Runtime required")
class FeatureTests(unittest.TestCase):
    def test_tones_reach_their_bands_at_any_volume(self):
        engine = object.__new__(worker.Engine)
        engine.prepare(np)
        time = np.arange(worker.RATE // 2) / worker.RATE
        tones = np.concatenate([np.sin(2 * np.pi * hertz * time) for hertz in (300, 1000, 4000)])
        noise = np.random.default_rng(1).normal(0, 0.001, tones.size)
        loud, quiet = (
            engine.features(((tones + noise) * volume).astype("<i2").tobytes()) for volume in (16_000, 160)
        )
        self.assertEqual(loud.shape[:2], (1, 80))
        for bands in (loud, quiet):
            parts = [part.mean(1) for part in np.array_split(bands[0], 3, axis=1)]
            # The bands of the Slaney scale around 300, 1000 and 4000 Hz.
            for part, band in enumerate((7, 26, 62)):
                self.assertEqual(int(np.argmax([p[band] for p in parts])), part, band)


class JoinedTests(unittest.TestCase):
    def test_a_sentence_goes_on_in_lower_case(self):
        for before, text, result in (
            ("", "See you there.", "See you there."),
            ("on my way.", "See you there.", "See you there."),
            ("on my way", "And I'm early.", "and I'm early."),
            ("I think ", "I'll go.", "I'll go."),
            ("ask", "Taylor.", "Taylor."),
            ("really? ", "The best", "The best"),
            ("", ". The best", "The best"),
            ("> ", "The best", "The best"),
            ("One\n", "The best", "The best"),
            ("One\nand ", "The best", "the best"),
        ):
            with self.subTest(before=before, text=text):
                self.assertEqual(worker.joined(before, text), result)


class Slow(io.RawIOBase):
    """A pipe that delivers one part at a time, when the test says so."""

    def __init__(self, *names):
        self.parts = queue.Queue()
        self.line = json.dumps(names).encode() + b"\n"

    def readline(self, limit=-1):
        return self.line

    def read1(self, size):
        return self.parts.get(timeout=5)


@unittest.skipUnless(ENGINE, "ONNX Runtime required")
class ProtocolTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        (folder / "tokens.txt").write_text("".join(f"{t} {i}\n" for i, t in enumerate(TOKENS)), "utf-8")
        words = folder / "words.txt"
        words.write_text("439 hey\n346 fin\n843 the\n", "utf-8")
        self.enterContext(patch.multiple(worker, MODEL=folder, WORDS=words))
        self.output = io.StringIO()
        self.asked = []

    def answer(self, rows):
        """An engine that gives each of these in turn, and the last one from then on."""
        rows, test = list(rows), self

        class Engine:
            def rows(self, pcm, recording=None):
                test.asked.append((len(pcm), recording is not None))
                return rows.pop(0) if len(rows) > 1 else rows[0]

        return Engine

    def lines(self):
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    def test_drafts_while_speaking_and_the_final_text_from_all_of_it(self):
        source = Slow("Finn")
        hey, both = heard({"▁hey": 1}), heard({"▁hey": 1}, GAP, {"▁fin": 1}, {"n": 0.4})
        engine = self.answer([hey, hey, both, both])
        thread = threading.Thread(target=worker.transcribe, args=(source, self.output, engine))
        thread.start()
        for turn in range(1, 4):
            source.parts.put(bytes(worker.STEP))
            for _ in range(500):
                if len(self.asked) >= turn:
                    break
                threading.Event().wait(0.01)
        source.parts.put(bytes(100))
        source.parts.put(b"")
        thread.join(5)
        self.assertFalse(thread.is_alive())
        # A draft that did not change is not sent again.
        self.assertEqual(self.lines(), [{"partial": "hey"}, {"partial": "hey Finn"}, {"final": "hey Finn"}])
        self.assertEqual(
            self.asked, [(worker.STEP * n, True) for n in (1, 2, 3)] + [(3 * worker.STEP + 100, False)]
        )

    def test_a_short_recording_needs_no_draft(self):
        source = io.BytesIO(b"[]\n" + bytes(3200))
        worker.transcribe(source, self.output, self.answer([heard({"▁hey": 1})]))
        self.assertEqual(self.lines(), [{"final": "hey"}])

    def test_a_long_recording_is_divided_at_a_pause(self):
        # The gap at the end is no pause: the next word may have begun.
        speaker = heard(*[{"▁hey": 1}, GAP] * 80, *[GAP] * 10, {".": 1}, {"▁The": 1}, *[GAP] * 12)
        source = Slow()
        engine = self.answer([speaker, heard({"▁the": 1})])
        thread = threading.Thread(target=worker.transcribe, args=(source, self.output, engine))
        thread.start()
        source.parts.put(bytes(len(speaker) * worker.FRAME * 2))
        for _ in range(500):
            if self.output.getvalue():
                break
            threading.Event().wait(0.01)
        source.parts.put(b"")
        thread.join(5)
        # The full stop came only after the pause, and still belongs before it.
        text = " ".join(["hey"] * 80) + ". "
        self.assertEqual(self.lines(), [{"partial": text + "The"}, {"final": text + "the"}])
        middle = (159 + 170) // 2
        self.assertEqual(self.asked[-1], ((len(speaker) - middle) * worker.FRAME * 2, False))

    def test_where_to_divide(self):
        blank = len(TOKENS) - 1
        said, gap = heard({"▁hey": 1}), heard(GAP)

        def rows(*lengths):
            return np.concatenate(
                [said if n % 2 == 0 else gap for n, size in enumerate(lengths) for _ in range(size)]
            )

        self.assertEqual(worker._pause(rows(100, 20), blank), 0)
        self.assertEqual(worker._pause(rows(160, 4), blank), 0)
        self.assertEqual(worker._pause(rows(100, 20, 40), blank), 110)
        self.assertEqual(worker._pause(rows(10, 40, 200), blank), 0)
        # Without any pause, the longest gap has to do.
        self.assertEqual(worker._pause(rows(100, 2, 50, 4, 100, 1, 50), blank), 154)
        self.assertEqual(worker._pause(rows(worker.LONGEST), blank), worker.LONGEST)

    def test_invalid_sound_and_names_leave_no_text(self):
        engine = self.answer([heard({"▁hey": 1})])
        for data in (
            b"[]\n" + bytes(worker.STEP + 1),
            b"[]\n" + bytes(worker.LIMIT + 2),
            b"{}\n",
            b'["a b"]\n',
            b"[3]\n",
            b"",
        ):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                worker.transcribe(io.BytesIO(data), self.output, engine)
        self.assertNotIn("final", self.output.getvalue())

    def test_a_failed_model_never_commits_a_draft(self):
        class Engine:
            def rows(self, pcm, recording=None):
                raise RuntimeError

        with self.assertRaises(RuntimeError):
            worker.transcribe(io.BytesIO(b"[]\n" + bytes(worker.STEP)), self.output, Engine)
        self.assertEqual(self.output.getvalue(), "")

    def test_the_end_of_the_recording_stops_a_draft(self):
        source, options = Slow(), type("Options", (), {"terminate": False})()
        recording = worker.Recording(source)
        self.assertTrue(recording.begin(options))
        source.parts.put(bytes(2))
        self.assertTrue(recording.grown(2))
        self.assertFalse(options.terminate)
        source.parts.put(b"")
        self.assertFalse(recording.grown(4))
        self.assertTrue(options.terminate)
        self.assertFalse(recording.begin(options))

    @unittest.skipUnless(
        (Path("/usr/share/matty-plasma-speech/parakeet-tdt_ctc-110m-en") / "model.int8.onnx").is_file(),
        "Matty speech model required",
    )
    def test_installed_engine_keeps_silence_and_errors_private(self):
        noise = np.random.default_rng(4).normal(0, 300, 24_000).astype("<i2").tobytes()
        for pcm, ok in (
            (bytes(32_000), True),
            (noise, True),
            (b"", True),
            (bytes(300), True),
            (b"x", False),
        ):
            with self.subTest(size=len(pcm)):
                result = subprocess.run(
                    [sys.executable, "-IB", worker.__file__],
                    input=b'["Finn"]\n' + pcm,
                    capture_output=True,
                    timeout=60,
                )
                self.assertEqual(result.returncode == 0, ok)
                self.assertEqual(result.stderr, b"")
                self.assertEqual(result.stdout, b'{"final":""}\n' if ok else b"")
