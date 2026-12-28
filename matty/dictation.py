"""One private press-to-dictate session. Qt owns capture, a disposable worker owns recognition."""

import array
import json
import re
from importlib.util import find_spec
from pathlib import Path

from PySide6.QtCore import Property, QObject, QProcess, QProcessEnvironment, QTimer, Signal, Slot
from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices, QtAudio

from .dictation_worker import MODEL, RATE, joined

_WORKER = Path(__file__).with_name("dictation_worker.py")
_MIC_ERROR = "Microphone unavailable. Check your audio input and microphone permission."
_ENGINE_ERROR = "Could not transcribe speech. Check the Matty dictation installation."
_SILENT = 40  # Of 32768. Even a quiet room is louder on a microphone that works.
_NAME = re.compile(r"[^\W\d_]{3,20}")
_NAMES = 400


def spoken_names(client):
    """The people and rooms that someone may well mention here, as single words."""
    people = [
        m.get(key) for m in client.members for key in ("nickname", "first_name", "last_name", "username")
    ]
    rooms = [room.get("display_name") for room in client.channels]
    names = {}
    for text in (*rooms, *people):
        for name in _NAME.findall(text or ""):
            if name.isascii():
                # The first spelling with a capital wins. User names have none.
                if names.get(name.lower(), "").islower() or name.lower() not in names:
                    names[name.lower()] = name
    return list(names.values())[:_NAMES]


class Hush:
    """Keeps Matty's own playback silent while the microphone is open.

    On a TV the loudspeakers are often louder than the person who speaks.
    """

    def __init__(self, client):
        self.client, self.silent = client, ()

    def __call__(self, on):
        # The same players again, even if another account plays something by now.
        for player in self.silent:
            player.hush(False)
        self.silent = (self.client.playback, self.client.twitch) if on else ()
        for player in self.silent:
            player.hush(True)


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
    source = QAudioSource(device, fmt, parent)
    # Qt keeps 250 ms by default and drops the rest without a word whenever
    # the interface is busy for longer, which happens on a TV computer.
    source.setBufferSize(4 * RATE * fmt.bytesPerFrame())
    return source


class _Take:
    """One press of the key, with a recognizer of its own."""

    def __init__(self, job):
        self.job, self.preview, self.result = job, "", None
        self.loudest = 0
        self.over = False


class Dictation(QObject):
    changed = Signal()
    committed = Signal(str)
    notice = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.input_device = QMediaDevices.defaultAudioInput
        self.names = list  # Asked for words that the recognizer should expect.
        self.hush = lambda on: None  # Told when Matty's own playback should be silent.
        # Oldest first. Only the last one can still have the microphone. Who
        # presses again while an earlier text is being finished loses nothing.
        self._takes = []
        self._mic = self._input = None
        self._hearing = False
        # People let go of the button while they still say the last word.
        self._tail = QTimer(self, singleShot=True, interval=350)
        self._tail.timeout.connect(self._finish)
        self._limit = QTimer(self, singleShot=True, interval=120000)
        self._limit.timeout.connect(self._expired)
        self._deadline = QTimer(self, singleShot=True, interval=15000)
        self._deadline.timeout.connect(lambda: self._fail("Dictation timed out. Try a shorter message."))

    listening = Property(bool, lambda self: self.capturing and not self._tail.isActive(), notify=changed)
    capturing = Property(bool, lambda self: self._mic is not None, notify=changed)
    # The first sound can take a moment, above all from a Bluetooth microphone.
    hearing = Property(bool, lambda self: self._hearing, notify=changed)
    busy = Property(bool, lambda self: bool(self._takes), notify=changed)
    preview = Property(
        str, lambda self: " ".join(take.preview for take in self._takes if take.preview), notify=changed
    )

    @Slot()
    def start(self):
        if self.capturing:
            # Pressed again before the microphone closed, so the recording goes on.
            if self._tail.isActive():
                self._tail.stop()
                self.changed.emit()
            return
        if not Path(MODEL, "model.int8.onnx").is_file() or find_spec("onnxruntime") is None:
            self.notice.emit(
                "Offline dictation is missing. Install the Matty RPM and its python3-onnxruntime dependency."
            )
            return
        try:
            self._mic = microphone(self)
            if self._mic is not None:
                self._input = self._mic.start()
        except (RuntimeError, OSError):
            self._input = None
        if self._input is None or self._mic.state() == QtAudio.State.StoppedState:
            self._stop_mic()
            self.notice.emit(_MIC_ERROR)
            return
        job = QProcess(self)
        self._takes.append(_Take(job))
        # No model downloads, user configuration, credentials or session bus in the recognizer.
        env = QProcessEnvironment()
        env.insert("LC_ALL", "C.UTF-8")
        env.insert("OPENBLAS_NUM_THREADS", "1")
        # For a build of ONNX Runtime that reports how it is used. Fedora 45's does not.
        env.insert("ORT_DISABLE_TELEMETRY", "1")
        job.setProcessEnvironment(env)
        job.setStandardErrorFile(QProcess.nullDevice())
        job.readyReadStandardOutput.connect(self._read)
        job.finished.connect(self._finished)
        job.errorOccurred.connect(self._error)
        job.start("/usr/bin/python3", ["-IB", str(_WORKER)])
        job.write(json.dumps(self.names()).encode() + b"\n")
        self._input.readyRead.connect(self._capture)
        self._mic.stateChanged.connect(self._state)
        self._limit.start()
        self.hush(True)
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
        if self._input is None or not self._takes:
            return
        take = self._takes[-1]
        audio = self._input.readAll()
        if not audio.size():
            return
        if take.loudest <= _SILENT and audio.size() % 2 == 0:
            samples = array.array("h", audio.data())
            take.loudest = max(take.loudest, max(samples), -min(samples))
        if take.job.write(audio) != audio.size():
            self._fail(_ENGINE_ERROR)
        elif not self._hearing:
            self._hearing = True
            self.changed.emit()

    def _stop_mic(self):
        self._limit.stop()
        self._tail.stop()
        mic, self._mic = self._mic, None
        self._input = None
        self._hearing = False
        if mic is not None:
            self.hush(False)
            # Device loss can emit StoppedState from inside the backend's
            # disconnect callback. Never re-enter stop on that same stream.
            if mic.state() != QtAudio.State.StoppedState:
                mic.stop()
            mic.deleteLater()

    def _expired(self):
        self._finish()
        self.notice.emit("Dictation stopped at two minutes. Hold again to continue.")

    @Slot()
    def finish(self):
        if self.listening:
            self._tail.start()
            self.changed.emit()

    def _finish(self):
        if self._mic is None:
            return
        self._capture()
        self._stop_mic()
        if self._takes:
            # Flush pending PCM through the process pipe, then let the
            # recognizer finalize its last word.
            self._takes[-1].job.closeWriteChannel()
            self._deadline.start()
            self.changed.emit()

    def _sender(self):
        job = self.sender()
        return next((take for take in self._takes if take.job is job), None)

    def _read(self):
        self._listen(self._sender())

    def _listen(self, take):
        while take in self._takes and take.job.canReadLine():
            try:
                reply = json.loads(bytes(take.job.readLine(65536)))
                if not isinstance(reply, dict) or len(reply) != 1:
                    raise ValueError
                key, value = next(iter(reply.items()))
                if not isinstance(value, str) or take.result is not None:
                    raise ValueError
                if key == "final" and (self._mic is None or take is not self._takes[-1]):
                    take.result = take.preview = value.strip()
                elif key == "partial":
                    take.preview = value
                else:
                    raise ValueError
            except (ValueError, UnicodeError):
                self._fail(_ENGINE_ERROR)
                return
            self.changed.emit()

    def _error(self, *_):
        if self._sender() is not None:
            self._fail(_ENGINE_ERROR)

    def _finished(self, code, status):
        take = self._sender()
        self._listen(take)
        if take not in self._takes:
            return
        if code or status != QProcess.NormalExit or take.result is None:
            self._fail(_ENGINE_ERROR)
            return
        take.over = True
        # In the order in which they were spoken.
        while self._takes and self._takes[0].over:
            take = self._takes.pop(0)
            take.job.deleteLater()
            if len(self._takes) == (1 if self.capturing else 0):
                self._deadline.stop()
            self.changed.emit()
            if take.result:
                self.committed.emit(take.result)
            elif take.loudest <= _SILENT:
                self.notice.emit(
                    "The microphone is silent. Choose another under Settings → Voice and video."
                )
            else:
                self.notice.emit("No speech detected. Hold Record or F9 while speaking.")

    def _fail(self, message):
        self.cancel()
        self.notice.emit(message)

    @Slot()
    def cancel(self):
        takes, self._takes = self._takes, []
        self._stop_mic()
        self._deadline.stop()
        for take in takes:
            if take.job.state() != QProcess.NotRunning:
                take.job.finished.connect(take.job.deleteLater)
                take.job.kill()
            else:
                take.job.deleteLater()
        if takes:
            self.changed.emit()

    @Slot(str, str, str, result=str)
    def fitted(self, before, text, after):
        """The transcript as it belongs between the parts of a draft that surround the cursor."""
        # Other lines are not part of the sentence.
        before, after = before.rpartition("\n")[2], after.partition("\n")[0]
        text = joined(before, text)
        if re.match(r"\s*[a-z.,!?;:]", after):
            text = text.rstrip(".,")  # The sentence goes on.
        space = " " if re.search(r"\S$", before) else ""
        return space + text + (" " if re.match(r"[^\s.,!?;:]", after) else "")

    def close(self):
        self.cancel()
        # A canceled child can still be exiting when the event loop stops.
        # Reap it here, never wait on the interactive key-release path.
        for job in self.findChildren(QProcess):
            if job.state() != QProcess.NotRunning:
                job.kill()
                job.waitForFinished(800)
