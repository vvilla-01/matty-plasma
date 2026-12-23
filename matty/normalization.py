"""Playback-only level matching. Never touch the microphone or system mixer."""

from math import exp, isfinite


class PlaybackGain:
    """Quick attenuation and slow recovery, shared by videos and live playback."""

    TARGET = 0.125  # Roughly -18 dBFS RMS. Leave quieter sources at their original level.
    FLOOR = 0.003  # Hold through pauses instead of turning up background noise.

    def __init__(self):
        self.value = 1.0

    def update(self, rms, seconds):
        if not isfinite(rms) or rms < self.FLOOR or not 0 < seconds <= 1:
            return self.value
        goal = min(1.0, self.TARGET / rms)
        tau = 0.035 if goal < self.value else 2.0
        self.value = goal + (self.value - goal) * exp(-seconds / tau)
        return self.value
