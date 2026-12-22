"""Decode one bounded stream of 16 kHz mono S16LE audio in an isolated process."""

import ctypes as C
import json
import os
import sys
import time
from contextlib import ExitStack

LIBRARY = "/usr/lib64/libvosk.so"
MODEL = b"/usr/share/matty-plasma-speech/vosk-model-small-en-us-0.15"
RATE = 16_000
LIMIT = 125 * RATE * 2
CHUNK = RATE * 2 // 8  # 125 ms


def _library():
    lib = C.CDLL(LIBRARY)
    ptr, string, integer = C.c_void_p, C.c_char_p, C.c_int
    for name, result, args in (
        ("vosk_set_log_level", None, [integer]),
        ("vosk_model_new", ptr, [string]),
        ("vosk_model_free", None, [ptr]),
        ("vosk_recognizer_new", ptr, [ptr, C.c_float]),
        ("vosk_recognizer_free", None, [ptr]),
        ("vosk_recognizer_accept_waveform", integer, [ptr, string, integer]),
        ("vosk_recognizer_result", string, [ptr]),
        ("vosk_recognizer_partial_result", string, [ptr]),
        ("vosk_recognizer_final_result", string, [ptr]),
    ):
        function = getattr(lib, name)
        function.argtypes = args
        function.restype = result
    lib.vosk_set_log_level(-1)
    return lib


def _text(data, key="text"):
    return " ".join(json.loads(data)[key].split())


def _send(output, key, text):
    print(json.dumps({key: text}, separators=(",", ":")), file=output, flush=True)


def _decode(lib, recognizer, source, output):
    # Vosk endpoints finish one utterance, not the held button's entire draft.
    finished = ""
    previous = ""
    next_update = 0
    size = 0
    while pcm := source.read(CHUNK):
        size += len(pcm)
        if size > LIMIT or len(pcm) % 2:
            raise ValueError("Invalid PCM length")
        status = lib.vosk_recognizer_accept_waveform(recognizer, pcm, len(pcm))
        if status == 1:
            utterance = _text(lib.vosk_recognizer_result(recognizer))
            finished = (finished + " " + utterance).strip()
            draft = finished
        elif status == 0:
            if time.monotonic() < next_update:
                continue
            partial = _text(lib.vosk_recognizer_partial_result(recognizer), "partial")
            draft = (finished + " " + partial).strip()
        else:
            raise RuntimeError("Audio decoding failed")
        if draft and draft != previous:
            _send(output, "partial", draft)
            previous = draft
            next_update = time.monotonic() + 0.15
    tail = _text(lib.vosk_recognizer_final_result(recognizer))
    return (finished + " " + tail).strip()


def transcribe(source, output):
    lib = _library()
    with ExitStack() as cleanup:
        model = lib.vosk_model_new(MODEL)
        if not model:
            raise RuntimeError("Cannot load speech model")
        cleanup.callback(lib.vosk_model_free, model)
        recognizer = lib.vosk_recognizer_new(model, RATE)
        if not recognizer:
            raise RuntimeError("Cannot start speech recognizer")
        cleanup.callback(lib.vosk_recognizer_free, recognizer)
        final = _decode(lib, recognizer, source, output)
    _send(output, "final", final)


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
