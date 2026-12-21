"""Keep a parked pointer out of Qt Quick's hover path during TV navigation."""

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer


class TvPointer(QObject):
    def __init__(self, window):
        super().__init__(window)
        self._idle = QTimer(self, singleShot=True, interval=2500)
        self._idle.timeout.connect(self._clear)
        self._position = None
        window.tvChanged.connect(self._sync)
        self._sync()

    def _sync(self):
        window = self.parent()
        self._position = None
        self._idle.stop()
        if window.property("tv"):
            window.installEventFilter(self)
            self._clear()
        else:
            window.removeEventFilter(self)

    def _clear(self):
        # Qt Quick replays the last position as items appear or scroll beneath
        # it. Leaving the scene clears both that position and existing hover
        # handlers, including delayed tooltips. Never move the system cursor.
        QCoreApplication.sendEvent(self.parent(), QEvent(QEvent.Leave))

    def eventFilter(self, window, event):
        kind = event.type()
        if kind == QEvent.Leave:
            self._idle.stop()
        elif kind in (QEvent.WindowDeactivate, QEvent.Hide):
            self._position = None
            self._clear()
        elif kind in (QEvent.KeyPress, QEvent.ShortcutOverride):
            if self._idle.isActive():
                self._clear()
        elif kind == QEvent.Enter:
            # A compositor can put its hidden pointer at the centre on entry.
            # Use this position as the baseline for detecting actual movement.
            self._position = event.position()
            if self._idle.isActive():
                self._clear()
            return True
        elif kind in (
            QEvent.MouseMove,
            QEvent.MouseButtonPress,
            QEvent.MouseButtonDblClick,
            QEvent.MouseButtonRelease,
            QEvent.Wheel,
        ):
            pos = event.position()
            if kind == QEvent.MouseMove and not event.buttons():
                if self._position is None:
                    self._position = pos
                # Stationary events and small jitters must not keep hover alive.
                if (pos - self._position).manhattanLength() < 3:
                    return not self._idle.isActive()
            self._position = pos
            # Never time out in the middle of a click or drag.
            if event.buttons():
                self._idle.stop()
            else:
                self._idle.start()
        return False
