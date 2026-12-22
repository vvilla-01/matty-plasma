"""One private press-to-dictate session. Qt owns capture, a disposable worker owns recognition."""

import json
from pathlib import Path

from PySide6.QtCore import Property, QObject, QProcess, QProcessEnvironment, QTimer, Signal, Slot
from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices, QtAudio

from .dictation_worker import LIBRARY, MODEL, RATE

_WORKER = Path(__file__).with_name("dictation_worker.py")
_MIC_ERROR = "Microphone unavailable. Check your audio input and microphone permission."
_ENGINE_ERROR = "Could not transcribe speech. Check the Matty dictation installation."


def microphone(parent):
    device = parent.input_device()
    if device is None:
        return None
    fmt = QAudioFormat()
    fmt.setSampleRate(RATE)
    fmt.setChannelCount(1)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    if device.isNull() or not device.isFormatSupported(fmt):
        return None
    return QAudioSource(device, fmt, parent)


class Dictation(QObject):
    changed = Signal()
    committed = Signal(str)
    notice = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.input_device = QMediaDevices.defaultAudioInput
        self._job = self._mic = self._input = None
        self._preview = ""
        self._result = None
        self._limit = QTimer(self, singleShot=True, interval=120000)
        self._limit.timeout.connect(self._expired)
        self._deadline = QTimer(self, singleShot=True, interval=15000)
        self._deadline.timeout.connect(lambda: self._fail("Dictation timed out. Try a shorter message."))

    listening = Property(bool, lambda self: self._mic is not None, notify=changed)
    busy = Property(bool, lambda self: self._job is not None, notify=changed)
    preview = Property(str, lambda self: self._preview, notify=changed)

    @Slot()
    def start(self):
        if self.busy:
            return
        if not Path(LIBRARY).is_file() or not Path(MODEL.decode(), "am", "final.mdl").is_file():
            self.notice.emit("Offline dictation is missing. Install the Matty RPM and its Vosk dependency.")
            return
        try:
            self._mic = microphone(self)
            if self._mic is not None:
                self._input = self._mic.start()
        except (RuntimeError, OSError):
            self._input = None
        if self._input is None or self._mic.state() == QtAudio.State.StoppedState:
            self._fail(_MIC_ERROR)
            return
        job = self._job = QProcess(self)
        # No model downloads, user configuration, credentials or session bus in the recognizer.
        env = QProcessEnvironment()
        env.insert("LC_ALL", "C.UTF-8")
        env.insert("OPENBLAS_NUM_THREADS", "1")
        job.setProcessEnvironment(env)
        job.setStandardErrorFile(QProcess.nullDevice())
        job.readyReadStandardOutput.connect(self._read)
        job.finished.connect(self._finished)
        job.errorOccurred.connect(self._error)
        job.start("/usr/bin/python3", ["-IB", str(_WORKER)])
        self._input.readyRead.connect(self._capture)
        self._mic.stateChanged.connect(self._state)
        self._limit.start()
        self.changed.emit()

    # The Qt 6.12 binding cannot marshal the legacy QAudio::State signal argument.
    @Slot()
    def _state(self):
        if (
            self._mic is not None
            and self.sender() is self._mic
            and self._mic.state() == QtAudio.State.StoppedState
        ):
            self._fail(_MIC_ERROR)

    def _capture(self):
        if self._input is None or self._job is None:
            return
        audio = self._input.readAll()
        if audio.size() and self._job.write(audio) != audio.size():
            self._fail(_ENGINE_ERROR)

    def _stop_mic(self):
        self._limit.stop()
        mic, self._mic = self._mic, None
        self._input = None
        if mic is not None:
            # Device loss can emit StoppedState from inside the backend's
            # disconnect callback. Never re-enter stop on that same stream.
            if mic.state() != QtAudio.State.StoppedState:
                mic.stop()
            mic.deleteLater()

    def _expired(self):
        self.finish()
        self.notice.emit("Dictation stopped at two minutes. Hold again to continue.")

    @Slot()
    def finish(self):
        if not self.listening:
            return
        self._capture()
        self._stop_mic()
        if self._job is not None:
            # Release the microphone immediately. Flush pending PCM through
            # the process pipe, then let the recognizer finalize its last word.
            self._job.closeWriteChannel()
            self._deadline.start()
            self.changed.emit()

    def _read(self):
        job = self.sender()
        if job is not self._job or job is None:
            return
        while job.canReadLine():
            try:
                reply = json.loads(bytes(job.readLine(65536)))
                if not isinstance(reply, dict) or len(reply) != 1:
                    raise ValueError
                key, value = next(iter(reply.items()))
                if not isinstance(value, str) or self._result is not None:
                    raise ValueError
                if key == "final" and not self.listening:
                    self._result = value.strip()
                elif key == "partial":
                    self._preview = value
                    self.changed.emit()
                    if self._job is not job:
                        return
                else:
                    raise ValueError
            except (ValueError, UnicodeError):
                self._fail(_ENGINE_ERROR)
                return

    def _error(self, *_):
        if self._job is not None and self.sender() is self._job:
            self._fail(_ENGINE_ERROR)

    def _finished(self, code, status):
        job = self.sender()
        if job is not self._job:
            return
        self._read()
        if job is not self._job:
            return
        if code or status != QProcess.NormalExit or self._result is None:
            self._fail(_ENGINE_ERROR)
            return
        result = self._result
        self.cancel()
        if result:
            self.committed.emit(result)
        else:
            self.notice.emit("No speech detected. Hold Record or F9 while speaking.")

    def _fail(self, message):
        self.cancel()
        self.notice.emit(message)

    @Slot()
    def cancel(self):
        job, self._job = self._job, None
        self._stop_mic()
        self._deadline.stop()
        self._result = None
        self._preview = ""
        if job is not None:
            if job.state() != QProcess.NotRunning:
                job.finished.connect(job.deleteLater)
                job.kill()
            else:
                job.deleteLater()
            self.changed.emit()

    def close(self):
        self.cancel()
        # A canceled child can still be exiting when the event loop stops.
        # Reap it here, never wait on the interactive key-release path.
        for job in self.findChildren(QProcess):
            if job.state() != QProcess.NotRunning:
                job.kill()
                job.waitForFinished(800)
