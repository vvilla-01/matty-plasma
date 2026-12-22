"""Decide when to move, dim or cover a still picture that could wear into an OLED panel."""

from itertools import count, cycle

from PySide6.QtCore import Property, QEvent, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

REACH = 4
STEP_MS = 60_000
DIM_MS = 5 * 60_000
REST_MS = 5 * 60_000

AWAKE, DIMMED, RESTING = range(3)

_PRESSES = (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick, QEvent.TabletPress)
_RELEASES = (QEvent.MouseButtonRelease, QEvent.TabletRelease)
_TOUCHES = (QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd, QEvent.TouchCancel)
_KEYS = (QEvent.ShortcutOverride, QEvent.KeyPress, QEvent.KeyRelease)
# These act on sound that keeps going behind the rest screen, so they still work there.
_SOUND_KEYS = {
    Qt.Key_MediaPlay,
    Qt.Key_MediaPause,
    Qt.Key_MediaTogglePlayPause,
    Qt.Key_MediaStop,
    Qt.Key_VolumeUp,
    Qt.Key_VolumeDown,
    Qt.Key_VolumeMute,
    Qt.Key_MicMute,
}


def orbit(reach=REACH):
    """Visit every offset in a square once, spiralling out from the centre one unit at a time.

    Equal time at each offset spreads the wear evenly. Starting in the centre
    means that turning protection on does not move the picture.
    """
    x = y = 0
    path = [(x, y)]
    turns = cycle(((1, 0), (0, 1), (-1, 0), (0, -1)))
    for length in count(1):
        for _ in range(2):
            dx, dy = next(turns)
            for _ in range(length):
                x, y = x + dx, y + dy
                if max(abs(x), abs(y)) > reach:
                    return path
                path.append((x, y))


class BurnIn(QObject):
    changed = Signal()
    shifted = Signal()

    def __init__(self, parent=None, *, passes=None):
        super().__init__(parent)
        self._passes = passes or (lambda key: False)
        self._window = None
        self._on = self._rests = self._busy = False
        self._stage = AWAKE
        self._position = self._held = None
        self._pointer_held = False
        self._path = orbit()
        self._at, self._way = 0, 1
        self._orbit = QTimer(self, interval=STEP_MS)
        self._orbit.timeout.connect(self.step)
        self._dim = QTimer(self, singleShot=True, interval=DIM_MS)
        self._dim.timeout.connect(lambda: self._enter(DIMMED))
        self._rest = QTimer(self, singleShot=True, interval=REST_MS)
        self._rest.timeout.connect(lambda: self._enter(RESTING))

    def watch(self, window):
        self._window = window
        self._sync()

    def close(self):
        self._set_on(False)
        self._window = None

    def _set_on(self, on):
        if on != self._on:
            self._on = on
            self._sync()
            self.changed.emit()

    def _set_rests(self, rests):
        if rests != self._rests:
            self._rests = rests
            self.wake()
            self.changed.emit()

    def _set_busy(self, busy):
        if busy != self._busy:
            self._busy = busy
            self.wake()
            self.changed.emit()

    def _sync(self):
        if self._window is not None:
            # Installing again moves this filter ahead of the remote's. A key
            # that only wakes the screen must not reach a hidden control.
            self._window.removeEventFilter(self)
            if self._on:
                self._window.installEventFilter(self)
        self._held = None
        self._pointer_held = False
        if self._on:
            self._orbit.start()
        else:
            self._orbit.stop()
        self.wake()
        self.shifted.emit()

    def step(self):
        if not 0 <= self._at + self._way < len(self._path):
            self._way = -self._way
        self._at += self._way
        self.shifted.emit()

    def _enter(self, stage):
        if not self._on or self._busy or stage <= self._stage:
            return
        self._stage = stage
        self._position = None
        if stage == RESTING:
            # Hover last ran minutes ago, so no item can hide a parked arrow.
            QGuiApplication.setOverrideCursor(Qt.BlankCursor)
        elif self._rests:
            self._rest.start()
        self.changed.emit()

    @Slot()
    def wake(self):
        self._rest.stop()
        if self._on and not self._busy:
            self._dim.start()
        else:
            self._dim.stop()
        if self._stage != AWAKE:
            if self._stage == RESTING:
                QGuiApplication.restoreOverrideCursor()
            self._stage = AWAKE
            self.changed.emit()

    def _key(self, event):
        kind, key = event.type(), event.key()
        if self._held is not None and key == self._held:
            # Swallow the rest of the press that woke the screen, however long it is held.
            if kind == QEvent.KeyRelease and not event.isAutoRepeat():
                self._held = None
            event.accept()
            return True
        if kind == QEvent.KeyRelease:
            return False
        covered = self._stage == RESTING and key not in _SOUND_KEYS and not self._passes(key)
        if kind == QEvent.ShortcutOverride:
            # Accepting it here turns a shortcut into a plain key press.
            if covered:
                event.accept()
            else:
                # A shortcut may take the key from here without any key press.
                self.wake()
            return covered
        self._held = key if covered else None
        self.wake()
        return covered

    def _pointer(self, event):
        kind = event.type()
        if kind in (QEvent.MouseMove, QEvent.TabletMove):
            if self._pointer_held:
                return True
            # A parked pointer or a remote's receiver can jitter by a pixel or two.
            pos = event.position()
            if self._position is None:
                self._position = pos
            if (pos - self._position).manhattanLength() >= 3:
                self._position = pos
                self.wake()
            return False
        if kind in _RELEASES:
            held, self._pointer_held = self._pointer_held, False
            self.wake()
            return held
        self._pointer_held = self._stage == RESTING or (
            self._pointer_held and kind == QEvent.MouseButtonDblClick
        )
        self.wake()
        return self._pointer_held

    def _touch(self, event):
        kind = event.type()
        if kind == QEvent.TouchBegin:
            self._pointer_held = self._stage == RESTING
        held = self._pointer_held
        if kind in (QEvent.TouchEnd, QEvent.TouchCancel):
            self._pointer_held = False
        self.wake()
        if held:
            # Qt turns a refused touch into a click.
            event.accept()
        return held

    def eventFilter(self, window, event):
        if window is not self._window or not self._on:
            return False
        kind = event.type()
        if kind in _KEYS:
            return self._key(event)
        if kind in (QEvent.MouseMove, QEvent.TabletMove) or kind in _PRESSES or kind in _RELEASES:
            held = self._pointer(event)
            if held:
                # Qt turns a refused pen event into a click.
                event.accept()
            return held
        if kind in _TOUCHES:
            return self._touch(event)
        if kind == QEvent.Wheel:
            covered = self._stage == RESTING
            self.wake()
            return covered
        if kind == QEvent.WindowActivate:
            self.wake()
        elif kind == QEvent.WindowDeactivate:
            self._held = None
            self._pointer_held = False
        return False

    on = Property(bool, lambda self: self._on, _set_on, notify=changed)
    rests = Property(bool, lambda self: self._rests, _set_rests, notify=changed)
    busy = Property(bool, lambda self: self._busy, _set_busy, notify=changed)
    dimmed = Property(bool, lambda self: self._stage != AWAKE, notify=changed)
    resting = Property(bool, lambda self: self._stage == RESTING, notify=changed)
    x = Property(int, lambda self: self._path[self._at][0] if self._on else 0, notify=shifted)
    y = Property(int, lambda self: self._path[self._at][1] if self._on else 0, notify=shifted)
