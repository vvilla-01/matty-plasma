"""How high KDE makes the toolbar at the top of a window, such as the one of its file manager.

The height follows from the size of the icons, the margins of the style and the font. No QML type
says it, and a toolbar of Qt's knows it without being shown.
"""

from PySide6.QtCore import Property, QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QLineEdit, QToolBar

# Room for Matty's own buttons where another style has lower toolbars.
LEAST = 40


def measure():
    bar = QToolBar()
    bar.addAction(QIcon(), "")
    # The file manager has its address between the buttons. With a large font that is what counts.
    bar.addWidget(QLineEdit(bar))
    return max(LEAST, bar.sizeHint().height())


class Toolbar(QObject):
    changed = Signal()

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self._height = 0
        app.fontChanged.connect(self._look)

    def _look(self, *_):
        if self._height:  # A television never asks.
            old, self._height = self._height, measure()
            if old != self._height:
                self.changed.emit()

    @Property(int, notify=changed)
    def height(self):
        self._height = self._height or measure()
        return self._height
