"""Decide when to move, dim or cover a still picture that could wear into an OLED panel."""

from itertools import count, cycle

from PySide6.QtCore import Property, QEvent, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

REACH = 4
STEP_MS = 60_000
DIM_MS = 5 * 60_000
REST_MS = 5 * 60_000
# A TV also goes dark for a moment about once an hour, as soon as nobody has touched it for a while.
HOUR_MS = 60 * 60_000
QUIET_MS = 60_000
BREAK_MS = 60_000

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
        self._on = self._rests = self._busy = self._playing = False
        self._stage = AWAKE
        self._dark = False
        self._position = self._held = None
        self._keys = set()
        self._pointer_held = False
        self._path = orbit()
        self._at, self._way = 0, 1
        self._orbit = QTimer(self, interval=STEP_MS)
        self._orbit.timeout.connect(self.step)
        self._dim = QTimer(self, singleShot=True, interval=DIM_MS)
        self._dim.timeout.connect(lambda: self._enter(DIMMED))
        self._rest = QTimer(self, singleShot=True, interval=REST_MS)
        self._rest.timeout.connect(lambda: self._enter(RESTING))
        self._hour = QTimer(self, singleShot=True, interval=HOUR_MS)
        self._hour.timeout.connect(self._begin_break)
        self._quiet = QTimer(self, singleShot=True, interval=QUIET_MS)
        self._quiet.timeout.connect(self._begin_break)
        self._break = QTimer(self, singleShot=True, interval=BREAK_MS)
        self._break.timeout.connect(self._end_break)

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
            self._count()
            self.wake()
            self.changed.emit()

    def _set_busy(self, busy):
        if busy != self._busy:
            self._busy = busy
            self.wake()
            self.changed.emit()

    def _set_playing(self, playing):
        if playing != self._playing:
            self._playing = playing
            self._listen()
            if playing:
                self._end_break()
            self.changed.emit()

    def _sync(self):
        if self._window is not None:
            # Installing again moves this filter ahead of the remote's. A key
            # that only wakes the screen must not reach a hidden control.
            self._window.removeEventFilter(self)
            if self._on:
                self._window.installEventFilter(self)
        self._held = None
        self._keys.clear()
        self._pointer_held = False
        if self._on:
            self._orbit.start()
        else:
            self._orbit.stop()
        self._count()
        self.wake()
        self.shifted.emit()

    def step(self):
        if not 0 <= self._at + self._way < len(self._path):
            self._way = -self._way
        self._at += self._way
        self.shifted.emit()

    def _count(self):
        """Count the hour to the next break anew."""
        if self._on and self._rests:
            self._hour.start()
        else:
            self._hour.stop()

    def _listen(self):
        """Wait for a moment without anyone at the remote."""
        if self._on and self._rests:
            self._quiet.start()
        else:
            self._quiet.stop()

    def _covered(self):
        return self._dark or self._stage == RESTING

    def _show(self, stage, dark):
        covered = self._covered()
        self._stage, self._dark = stage, dark
        if self._covered() and not covered:
            # Hover last ran minutes ago, so no item can hide a parked arrow.
            QGuiApplication.setOverrideCursor(Qt.BlankCursor)
        elif covered and not self._covered():
            QGuiApplication.restoreOverrideCursor()
            # The panel was dark just now, by the clock as well as by a break.
            self._count()
        self.changed.emit()

    def _enter(self, stage):
        if not self._on or self._busy or stage <= self._stage:
            return
        self._position = None
        # Nobody holds a key for this long. Its release must have been lost.
        self._keys.clear()
        if stage == DIMMED and self._rests:
            self._rest.start()
        self._show(stage, self._dark)

    def _begin_break(self):
        """Go dark once the hour is over and nobody is there to mind.

        A dimmed screen is on its way to the clock, which is as dark. While
        another window is in use, its keys never come here, so nobody can
        tell whether this is a quiet moment.
        """
        if (
            self._hour.isActive()
            or self._quiet.isActive()
            or not (self._on and self._rests and self._window.isActive())
            or self._playing
            or self._busy
            or self._keys
            or self._dark
            or self._stage != AWAKE
        ):
            return
        self._position = None
        self._break.start()
        self._show(self._stage, True)

    def _end_break(self):
        """Go back to what would be there without the break."""
        self._break.stop()
        if self._dark:
            self._show(self._stage, False)

    @Slot()
    def wake(self):
        self._rest.stop()
        self._break.stop()
        if self._on and not self._busy:
            self._dim.start()
        else:
            self._dim.stop()
        self._listen()
        if self._dark or self._stage != AWAKE:
            self._show(AWAKE, False)

    def _key(self, event):
        kind, key = event.type(), event.key()
        # A remote need not repeat a key that is held, say to talk or to dictate. Presses that
        # Matty sends on under another name are not spontaneous and have no release.
        if kind != QEvent.ShortcutOverride and event.spontaneous() and not event.isAutoRepeat():
            # Shift can change the name of a key before its release.
            code = event.nativeScanCode() or key
            if kind == QEvent.KeyPress:
                self._keys.add(code)
            else:
                self._keys.discard(code)
                self._listen()
        if self._held is not None and key == self._held:
            # Swallow the rest of the press that woke the screen, however long it is held.
            if kind == QEvent.KeyRelease and not event.isAutoRepeat():
                self._held = None
            event.accept()
            return True
        if kind == QEvent.KeyRelease:
            return False
        covered = self._covered() and key not in _SOUND_KEYS and not self._passes(key)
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
        self._pointer_held = self._covered() or (self._pointer_held and kind == QEvent.MouseButtonDblClick)
        self.wake()
        return self._pointer_held

    def _touch(self, event):
        kind = event.type()
        if kind == QEvent.TouchBegin:
            self._pointer_held = self._covered()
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
            covered = self._covered()
            self.wake()
            return covered
        if kind == QEvent.WindowActivate:
            self.wake()
        elif kind == QEvent.WindowDeactivate:
            self._held = None
            self._keys.clear()
            self._pointer_held = False
        return False

    on = Property(bool, lambda self: self._on, _set_on, notify=changed)
    rests = Property(bool, lambda self: self._rests, _set_rests, notify=changed)
    busy = Property(bool, lambda self: self._busy, _set_busy, notify=changed)
    playing = Property(bool, lambda self: self._playing, _set_playing, notify=changed)
    dimmed = Property(bool, lambda self: self._stage != AWAKE, notify=changed)
    resting = Property(bool, lambda self: self._covered(), notify=changed)
    inBreak = Property(bool, lambda self: self._dark and self._stage != RESTING, notify=changed)
    x = Property(int, lambda self: self._path[self._at][0] if self._on else 0, notify=shifted)
    y = Property(int, lambda self: self._path[self._at][1] if self._on else 0, notify=shifted)
