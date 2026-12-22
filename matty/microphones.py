"""Local input preference shared by dictation, direct Mumble and the voice bridge."""

import hashlib
import re
from collections import Counter

from PySide6.QtCore import Property, QObject, Signal
from PySide6.QtMultimedia import QMediaDevices


def input_key(device):
    # Descriptions can change or collide. Do not write hardware names to settings.
    return hashlib.sha256(bytes(device.id())).hexdigest()


class Microphones(QObject):
    optionsChanged = Signal()

    def __init__(self, client, routing, dictation):
        super().__init__(client)
        self.client, self.routing, self.dictation = client, routing, dictation
        self._selected = client.settings["microphone"]
        self._monitor = None
        client.prefs.connect(self._settings)
        client.panelChanged.connect(self._bind)
        self._bind()
        routing.mumble.input_device = dictation.input_device = self.device

    def _bind(self):
        # A parked account can retain its bridge after switching servers.
        self.client.voice.microphone_source = self.pulse_source

    def _inputs(self):
        if self.client.template:
            return {}
        if self._monitor is None:
            self._monitor = QMediaDevices(self)
            self._monitor.audioInputsChanged.connect(self._changed)
        return {input_key(d): d for d in self._monitor.audioInputs() if not d.isNull() and bytes(d.id())}

    @Property("QVariantList", notify=optionsChanged)
    def options(self):
        inputs = self._inputs()
        names = {
            key: " ".join(d.description().split())[:110] or self.tr("Microphone")
            for key, d in inputs.items()
        }
        counts = Counter(names.values())
        choices = [{"key": "", "name": self.tr("System default")}]
        for key, name in names.items():
            if counts[name] > 1:
                name += " · " + key[:6]
            choices.append({"key": key, "name": name})
        if self._selected and self._selected not in inputs:
            choices.append({"key": self._selected, "name": self.tr("Selected microphone unavailable")})
        return choices

    def _stop(self, reason):
        call = self.routing.call
        listening = self.dictation.listening
        if listening:
            self.dictation.cancel()
        muted = call.active and call.muteMicrophone()
        if listening or muted:
            self.client.feedback.emit(reason)

    def _settings(self):
        key = self.client.settings["microphone"]
        if key != self._selected:
            self._selected = key
            self._stop(self.tr("Microphone changed. Capture stopped."))
            self.optionsChanged.emit()

    def _changed(self):
        if self._selected and self._selected not in self._inputs():
            self._stop(self.tr("Selected microphone disconnected. Capture stopped."))
        self.optionsChanged.emit()

    def close(self):
        if self._monitor is not None:
            self._monitor.audioInputsChanged.disconnect(self._changed)
            self._monitor.deleteLater()
            self._monitor = None

    def device(self):
        if self.client.template:
            return None
        if not self._selected:
            return QMediaDevices.defaultAudioInput()
        return self._inputs().get(self._selected)

    def pulse_source(self):
        if self.client.template:
            return None
        if not self._selected:
            return ""
        device = self.device()
        if device is None:
            return None
        # Fedora's Pulse backend uses the source name as the Qt input ID.
        source = bytes(device.id())
        if not re.fullmatch(rb"[A-Za-z0-9._-]{1,255}", source) or source.isdigit():
            return None
        return source.decode("ascii")
