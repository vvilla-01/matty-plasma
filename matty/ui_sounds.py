"""Short local navigation cues, independent of voice and media playback."""

from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtMultimedia import QMediaDevices, QSoundEffect

_CUES = {
    name: QUrl.fromLocalFile(str(Path(__file__).parent / "sounds" / f"ui_{name}.wav"))
    for name in ("move", "open", "back", "on", "off", "confirm")
}


class UiSounds(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._effects = {}
        self._device = None
        self._pending = None
        self._playing = None
        self._last = ""
        self._when = 0.0

    @Slot(str)
    def play(self, name):
        if name not in _CUES:
            return
        now = monotonic()
        # A held arrow should stay quiet between steps. Moving focus as a
        # panel opens should not add a second tap on top of its chime.
        if self._last and name == "move" and now - self._when < 0.150:
            return
        if name == self._last and now - self._when < 0.115:
            return
        device = QMediaDevices.defaultAudioOutput()
        if self._device is not None and (device.isNull() or self._device != device.id()):
            self.stop()
        if device.isNull():
            return
        self._last, self._when = name, now
        self._device = device.id()
        self._pending = None
        if name not in self._effects:
            effect = self._effects[name] = QSoundEffect(device, self)
            effect.statusChanged.connect(self._ready)
            # The bundled samples are already attenuated to their final levels.
            effect.setSource(_CUES[name])
        self._pending = self._effects[name]
        self._ready()

    @Slot()
    def _ready(self):
        # Calling play() while Qt is decoding would queue a stale cue. Keep
        # just the newest request and discard late first loads or reroutes.
        effect = self._pending
        if effect is None or effect.status() == QSoundEffect.Status.Loading:
            return
        self._pending = None
        if effect.status() != QSoundEffect.Status.Ready or monotonic() - self._when > 0.090:
            return
        if QMediaDevices.defaultAudioOutput().id() != self._device:
            self.stop()
            return
        if self._playing is not None and self._playing.isPlaying():
            self._playing.stop()
        self._playing = effect
        effect.play()

    @Slot()
    def stop(self):
        self._pending = self._playing = self._device = None
        self._last = ""
        self._when = 0.0
        for effect in self._effects.values():
            effect.stop()
            effect.deleteLater()
        self._effects.clear()
