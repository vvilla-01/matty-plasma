"""Write down one held recording, in a process of its own and without a network.

Standard input starts with one line of JSON, the names that are likely to come
up. After it follows 16 kHz mono S16LE sound until the key is released. Each
line of the answer holds a "partial" draft or, once, the "final" text.
"""

import ctypes as C
import json
import math
import os
import re
import sys
import threading
import time
from pathlib import Path

MODEL = Path("/usr/share/matty-plasma-speech/parakeet-tdt_ctc-110m-en")
WORDS = Path(__file__).with_name("keypad-en.txt")
RATE = 16_000
LIMIT = 125 * RATE * 2
NAMES_LIMIT = 65_536
STEP = RATE * 4 // 5  # New sound for a new draft, 0.4 s.
HOP, WINDOW, SPECTRUM, BANDS = 160, 400, 512, 80
FRAME = 8 * HOP  # One row of the answer stands for 80 ms.
# A long recording is written down in parts, at pauses. The model reads each
# part as a whole, so its time and memory would grow with every new draft.
LONG, LONGEST = 12 * RATE // FRAME, 24 * RATE // FRAME
PAUSE = 8  # Rows without a letter. Ordinary speech has shorter gaps.
LATE = 8  # The model writes down a word only when it has heard enough of it.
WIDTH = 12  # Spellings kept while reading.
NEAR = 7.0  # Letters less likely than this are not tried.
UNKNOWN = -3.0  # For a word that is not in the list, which is often no word at all.
NAMED = 3.0  # For the name of a person or room on this server.
OURS = ("Matty", "Mattermost", "Mumble", "Twitch")


class Recording:
    """The sound so far. A thread fills it, so that recognition never holds up the microphone."""

    def __init__(self, source):
        self.source, self.sound = source, bytearray()
        self.ended = self.failed = False
        self.news = threading.Condition()
        self.run = None  # The options of a draft in progress, to end it early.
        threading.Thread(target=self._fill, daemon=True).start()

    def _fill(self):
        good = False
        try:
            while part := self.source.read1(65_536):
                with self.news:
                    self.sound += part
                    if len(self.sound) > LIMIT:
                        return
                    self.news.notify()
            good = len(self.sound) % 2 == 0
        finally:
            with self.news:
                self.ended, self.failed = True, not good
                if self.run is not None:
                    self.run.terminate = True
                self.news.notify()

    def grown(self, size):
        """Wait for this many bytes. False once the key is released."""
        with self.news:
            self.news.wait_for(lambda: self.ended or len(self.sound) >= size)
            if self.failed:
                raise ValueError("Invalid PCM length")
            return not self.ended

    def begin(self, options):
        with self.news:
            self.run = options
            return not (self.ended and options is not None)


class Speller:
    """Read the model's letters as words. Prefers real ones, and names from this server."""

    def __init__(self, tokens, words, names=()):
        self.tokens, self.words = tokens, words
        self.blank = len(tokens) - 1
        self.opens = [token.startswith("▁") for token in tokens]
        # Punctuation ends a word like a space does.
        self.marks = [not re.search(r"[\w'▁<]", token) for token in tokens]
        # A room called "The Lounge" must not put "the" into every sentence.
        self.names = {name.lower(): name for name in (*names, *OURS) if name.lower() not in _PLAIN}

    def judge(self, word):
        word = word.lower().strip("'")
        bare = word.removesuffix("'s")
        if word in self.names or bare in self.names:
            return NAMED
        if len(word) < 2 or word in self.words or bare in self.words or any(c.isdigit() for c in word):
            return 0.0
        return UNKNOWN

    def text(self, rows):
        """The likeliest text, by a search over the CTC output that joins equal spellings."""
        # Spelling: its chance ending in a gap and in a letter, points for words, unfinished word.
        beam = {(): (0.0, -math.inf, 0.0, "")}
        for row in rows:
            gap = float(row[self.blank])
            if gap > -0.001:
                beam = {key: (_either(a, b) + gap, -math.inf, *rest) for key, (a, b, *rest) in beam.items()}
                continue
            likely = (row > row.max() - NEAR).nonzero()[0]
            letters = [(int(i), float(row[i])) for i in likely if i != self.blank]
            found = {}

            def add(key, in_gap, in_letter, points, word, found=found):
                old = found.get(key)
                if old is not None:
                    in_gap, in_letter = _either(old[0], in_gap), _either(old[1], in_letter)
                found[key] = in_gap, in_letter, points, word

            for key, (in_gap, in_letter, points, word) in beam.items():
                both = _either(in_gap, in_letter)
                add(key, both + gap, -math.inf, points, word)
                for i, chance in letters:
                    before = both
                    if key and key[-1] == i:
                        # The same letter goes on. Only a gap makes it a second one.
                        add(key, -math.inf, in_letter + chance, points, word)
                        before = in_gap
                    if before == -math.inf:
                        continue
                    if self.opens[i] or self.marks[i]:
                        scored = points + (self.judge(word) if word else 0.0)
                        begun = self.tokens[i][1:] if self.opens[i] else ""
                    else:
                        scored, begun = points, word + self.tokens[i]
                    add((*key, i), -math.inf, before + chance, scored, begun)
            best = sorted(found.items(), key=lambda item: -_either(*item[1][:2]) - item[1][2])
            beam = dict(best[:WIDTH])

        def total(item):
            in_gap, in_letter, points, word = item[1]
            return _either(in_gap, in_letter) + points + (self.judge(word) if word else 0.0)

        key = max(beam.items(), key=total)[0]
        text = " ".join("".join(self.tokens[i] for i in key).replace("▁", " ").split())
        # A mark belongs to its word, once.
        text = re.sub(r" ?([.,?!])(?: ?\1)*", r"\1", text)
        return re.sub(r"[A-Za-z]+", self._written, text)

    def _written(self, match):
        """A rare name the way its owner writes it. Others can also be ordinary words."""
        name = self.names.get(match[0].lower(), match[0])
        # User names have no capitals, which says nothing about the real name.
        rare = name.lower() not in self.words and not name.islower()
        return name if name in OURS or rare else match[0]


def _either(a, b):
    """The logarithm of the sum of two chances."""
    if a < b:
        a, b = b, a
    return a + math.log1p(math.exp(b - a)) if b - a > -30 else a


# Words that a sentence often starts with, and that are never names.
_PLAIN = frozenset(
    """a about after all also although always an and any are as at back be because been before both but by
    can come could did do does don't even every for from get give go going good got great had has have he
    he's her here his how if in is isn't it it's its just let let's like look make maybe me more most my
    never no not now of off oh ok okay on once one only or our out over please put really right she she's
    should so some still such take tell thanks that that's the their them then there there's these they
    they're this those though through to today tomorrow tonight too try under until up very was we we'll
    we're we've well were what what's when where which while who why with without would yeah yep yes yesterday
    yet you you'll you're you've your""".split()
)


def joined(before, text):
    """The text as it continues an earlier line, which may have stopped within a sentence."""
    text = text.lstrip(" .,?!")
    before = before.rpartition("\n")[2]
    word = re.match(r"[A-Za-z']+", text)
    if word and re.search(r"[^\s.!?:\"“”()\[\]*_>-]\s*$", before) and word[0].lower() in _PLAIN:
        return text[0].lower() + text[1:]
    return text


def _bands(np):
    """The Slaney mel filters the model was trained with."""

    def mel(hertz):
        return hertz * 3 / 200 if hertz < 1000 else 15 + math.log(hertz / 1000) * 27 / math.log(6.4)

    points = np.linspace(0, mel(RATE / 2), BANDS + 2)
    edges = np.where(points < 15, points * 200 / 3, 1000 * np.exp(math.log(6.4) / 27 * (points - 15)))
    low, middle, high = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    bins = np.linspace(0, RATE / 2, SPECTRUM // 2 + 1)
    shape = np.minimum((bins - low) / (middle - low), (high - bins) / (high - middle))
    return (np.maximum(0, shape) * 2 / (high - low)).astype("f4").T


class Engine:
    def __init__(self):
        import numpy as np
        import onnxruntime as ort

        self.prepare(np)
        self.ort = ort
        ort.set_default_logger_severity(4)
        options = ort.SessionOptions()
        # Leave room for the interface and a playing video.
        options.intra_op_num_threads = max(1, min(4, len(os.sched_getaffinity(0)) // 2))
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.model = ort.InferenceSession(
            str(MODEL / "model.int8.onnx"), options, providers=["CPUExecutionProvider"]
        )

    def prepare(self, np):
        self.np, self.bands = np, _bands(np)
        self.window = np.pad(np.hanning(WINDOW), (SPECTRUM - WINDOW) // 2).astype("f4")

    def features(self, pcm):
        """Log mel bands, each with its own mean and spread, so a quiet microphone looks like a loud one."""
        np = self.np
        sound = np.frombuffer(pcm, "<i2").astype("f4") / 32768
        sound = np.append(sound[:1], sound[1:] - 0.97 * sound[:-1])
        sound = np.pad(sound, SPECTRUM // 2)
        frames = np.lib.stride_tricks.sliding_window_view(sound, SPECTRUM)[::HOP] * self.window
        power = np.abs(np.fft.rfft(frames, axis=1)).astype("f4") ** 2
        bands = np.log(power @ self.bands + 2**-24)
        bands = (bands - bands.mean(0)) / (bands.std(0, ddof=1) + 1e-5)
        return bands.T[None].astype("f4")

    def rows(self, pcm, recording=None):
        """The chance of each letter every 80 ms. None if the recording ended on the way."""
        if len(pcm) < 2 * FRAME:
            return self.np.empty((0, 0), "f4")
        bands = self.features(pcm)
        feeds = {"audio_signal": bands, "length": self.np.array([bands.shape[2]], "i8")}
        if recording is None:
            return self.model.run(None, feeds)[0][0]
        options = self.ort.RunOptions()
        options.log_severity_level = 4
        try:
            return self.model.run(None, feeds, options)[0][0] if recording.begin(options) else None
        except Exception:
            if options.terminate:
                return None
            raise
        finally:
            recording.begin(None)


def _pause(rows, blank):
    """The row to divide a long part at, or zero to go on."""
    if len(rows) < LONG:
        return 0
    runs, start = [], None
    # The last rows look silent even if a word has just begun.
    for i, silent in enumerate([*(rows[: len(rows) - LATE].argmax(1) == blank), False]):
        if silent and start is None:
            start = i
        elif not silent and start is not None:
            runs.append((i - start, (i + start) // 2))
            start = None
    # Not within the first seconds, which would leave a scrap without context.
    runs = [run for run in runs if run[1] > LONG // 3]
    pauses = [middle for length, middle in runs if length >= PAUSE]
    if pauses:
        return pauses[-1]
    return max(runs, default=(0, len(rows)))[1] if len(rows) >= LONGEST else 0


def _send(output, key, text):
    print(json.dumps({key: text}, separators=(",", ":")), file=output, flush=True)


def _names(line):
    names = json.loads(line)
    if not isinstance(names, list) or not all(isinstance(n, str) and n.isalpha() for n in names):
        raise ValueError("Invalid names")
    return names


def transcribe(source, output, engine=Engine):
    names = _names(source.readline(NAMES_LIMIT))
    recording = Recording(source)
    model = engine()
    tokens = [line.rsplit(" ", 1)[0] for line in (MODEL / "tokens.txt").read_text("utf-8").splitlines()]
    words = {word for line in WORDS.read_text("utf-8").splitlines() for word in line.split()[1:]}
    speller = Speller(tokens, words, names)
    finished = shown = ""
    start = seen = 0
    pause = STEP

    def together(text):
        return " ".join(filter(None, (finished, joined(finished, text))))

    while recording.grown(seen + pause):
        seen = len(recording.sound) & ~1
        began = time.monotonic()
        rows = model.rows(bytes(recording.sound[start:seen]), recording)
        if rows is None:
            break
        if middle := _pause(rows, speller.blank):
            part = speller.text(rows[:middle])
            # The model often writes the full stop only when the next sentence begins.
            mark = speller.text(rows).removeprefix(part)[:1]
            finished = together(part + mark if mark in ".,?!" else part)
            start += middle * FRAME * 2
            rows = rows[middle:]
        draft = together(speller.text(rows))
        if draft and draft != shown:
            _send(output, "partial", draft)
            shown = draft
        # A slow computer writes fewer drafts, and is free at least half of the time.
        pause = max(STEP, int((time.monotonic() - began) * RATE) * 4)
    recording.grown(LIMIT + 1)
    _send(output, "final", together(speller.text(model.rows(bytes(recording.sound[start:])))))


if __name__ == "__main__":
    try:
        # Native library diagnostics and crash dumps must not leak dictation.
        with open(os.devnull, "wb") as null:
            os.dup2(null.fileno(), 2)
        pr_set_dumpable = 4
        if len(sys.argv) != 1 or C.CDLL(None).prctl(pr_set_dumpable, C.c_ulong(0), 0, 0, 0) != 0:
            raise SystemExit(1)
        transcribe(sys.stdin.buffer, sys.stdout)
    except Exception:
        raise SystemExit(1) from None
