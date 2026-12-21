"""Playback-only level matching. Never touch the microphone or system mixer."""

from math import exp, isfinite, sqrt

from PySide6.QtCore import QObject, Qt, Slot
from PySide6.QtMultimedia import QAudioBuffer, QAudioBufferOutput, QAudioFormat
from shiboken6 import isValid


class PlaybackGain:
    """Quick attenuation and slow recovery, shared by Qt and live playback."""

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


class QtNormalizer(QObject):
    """Meter only the decoded audio of one Qt media player."""

    def __init__(self, player, enabled):
        super().__init__(player)
        # Retain the QML player wrapper while using its child audio output.
        self.player = player
        fmt = QAudioFormat()
        fmt.setSampleFormat(QAudioFormat.Int16)
        fmt.setSampleRate(24000)
        fmt.setChannelCount(2)
        self.meter = QAudioBufferOutput(fmt, self)
        self.meter.audioBufferReceived.connect(self._samples, Qt.QueuedConnection)
        player.sourceChanged.connect(self._reset)
        self.enabled = enabled
        self.gain = PlaybackGain()
        if not player.source().isEmpty():
            self._reset()

    def set_enabled(self, enabled):
        if self.enabled == enabled:
            return
        self.enabled = enabled
        self._reset()

    @Slot()
    def _reset(self):
        # Detach when the source closes. The buffer output must never have
        # to detach itself from a partially destroyed QMediaPlayer.
        player = self.player
        player.setAudioBufferOutput(self.meter if self.enabled and not player.source().isEmpty() else None)
        self.gain = PlaybackGain()
        output = player.audioOutput()
        if output and isValid(output):
            output.setVolume(1.0)

    @Slot(QAudioBuffer)
    def _samples(self, buffer):
        if not self.enabled or not buffer.isValid() or not 0 < buffer.duration() <= 1_000_000:
            return
        player = self.player
        output = player.audioOutput()
        if (
            not output
            or not isValid(output)
            or player.source().isEmpty()
            or buffer.format() != self.meter.format()
        ):
            return
        # The format is fixed regardless of the incoming codec. No PCM data is retained.
        samples = memoryview(buffer.constData()).cast("h")
        if not samples:
            return
        rms = sqrt(sum(x * x for x in samples) / len(samples)) / 32768
        gain = self.gain.update(rms, buffer.duration() / 1_000_000)
        if abs(output.volume() - gain) >= 0.002:
            output.setVolume(gain)
