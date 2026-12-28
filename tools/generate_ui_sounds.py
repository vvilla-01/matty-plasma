#!/usr/bin/env python3
"""Rebuild Matty's original interface cues with the Python standard library."""

import argparse
import math
import struct
import wave
from pathlib import Path

RATE = 48000
DEST = Path(__file__).resolve().parents[1] / "matty" / "sounds"

# Peak level, length in ms, then (onset ms, initial Hz, settled Hz, gain).
# The navigation tap stays below the other cues. The toggles bend smoothly,
# while entering/leaving a panel uses two distinct notes in opposite directions.
SCORE = {
    "move": (0.044, 56, [(0, 616, 493.88, 1)]),
    "open": (0.071, 194, [(0, 401, 392, 0.8), (51, 598, 587.33, 1)]),
    "back": (0.066, 178, [(0, 598, 587.33, 0.8), (46, 401, 392, 1)]),
    "on": (0.067, 125, [(0, 450, 739.99, 1)]),
    "off": (0.063, 125, [(0, 730, 440, 1)]),
    "confirm": (0.080, 252, [(0, 398, 392, 0.7), (43, 501, 493.88, 0.8), (86, 795, 783.99, 1)]),
}


# A new message has to be heard from behind other windows, so it is a little louder
# than the call sounds. Two notes, a fourth apart, in the timbre of the other cues.
MESSAGE = {"new": (0.19, 460, [(0, 890, 880, 0.75), (96, 1185, 1174.66, 1)])}


def render(name, score=SCORE):
    peak, duration, notes = score[name]
    samples = [0.0] * (duration * RATE // 1000)
    for onset, start, end, gain in notes:
        first = onset * RATE // 1000
        length = (len(samples) - first - 1) / RATE
        for i in range(first, len(samples)):
            t = (i - first) / RATE
            # Integrate an exponential pitch glide. A short, soft overtone
            # gives the attack a wooden quality even through small TV speakers.
            phase = math.tau * (end * t + (start - end) * 0.014 * (1 - math.exp(-t / 0.014)))
            tone = math.sin(phase) + 0.19 * math.exp(-60 * t) * math.sin(2.01 * phase)
            ramp = min(1.0, t / 0.005, (length - t) / 0.024)
            envelope = math.sin(ramp * math.pi / 2) ** 2 * math.exp(-3.9 * t / length)
            samples[i] += gain * envelope * tone
    scale = peak * 32767 / max(map(abs, samples))
    return struct.pack(f"<{len(samples)}h", *(round(x * scale) for x in samples))


def write(path, pcm):
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        stream.writeframes(pcm)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", type=Path, help="Also write a preview in score order")
    args = parser.parse_args()
    cues = {key: render(key) for key in SCORE}
    for key, pcm in cues.items():
        write(DEST / f"ui_{key}.wav", pcm)
    cues["message"] = render("new", MESSAGE)
    write(DEST / "message_new.wav", cues["message"])
    if args.demo:
        pause = bytes(RATE * 2 * 420 // 1000)
        write(args.demo, pause.join(cues.values()) + pause)
