"""The media picker for a remote control, in the files helper's domain.

It fills the screen and gives the helper only the files that the person
attached. The application chooses colors and size, and learns nothing else.
"""

import json
import math
import os
import re
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Property, QCoreApplication, QEvent, QObject, QTimer, QUrl, Slot
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtQml import QQmlApplicationEngine, QQmlPropertyMap

from matty import __version__
from matty.desktop import APP_ID, application_icon
from matty.keypad import translated
from matty.media_picker import MediaPicker

COLORS = ("bg", "line", "accent", "fg", "subtle", "muted", "tint", "panel")
QML = Path(__file__).with_name("qml") / "TvPicker.qml"
# An OLED television must not keep this picture for hours.
IDLE_MS = 10 * 60_000


def style(values):
    """Nothing but colors and a size. They come from the application."""
    scale = values["scale"]
    if type(scale) not in (int, float) or not math.isfinite(scale) or not 0.25 <= scale <= 8:
        raise ValueError("Invalid scale")
    colors = {name: values[name] for name in COLORS}
    for color in colors.values():
        if not isinstance(color, str) or not re.fullmatch("#(?:[0-9a-fA-F]{2}){3,4}", color):
            raise ValueError("Invalid color")
    # A see-through page would show what the application draws behind it.
    colors["bg"] = "#" + colors["bg"][-6:]
    return {"scale": scale, **colors}


class Client(QObject):
    def __init__(self, library, done):
        super().__init__()
        self._library, self._done = library, done

    mediaPicker = Property(QObject, lambda self: self._library, constant=True)
    bigscreen = Property(bool, lambda self: True, constant=True)

    @Slot(bool)
    def finish(self, other):
        self._done(other)


class Input(QObject):
    """Remote controls send OK and Exit as keys that Qt does not know. Also notices a forgotten picker."""

    def __init__(self, parent, done):
        super().__init__(parent)
        self.timer = QTimer(self, singleShot=True, interval=IDLE_MS)
        self.timer.timeout.connect(done)
        self.timer.start()

    def eventFilter(self, target, event):
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.MouseMove, QEvent.Type.TouchBegin):
            self.timer.start()
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            key = int(translated(event))
            if key != event.key():
                usual = QKeyEvent(event.type(), key, event.modifiers(), "", event.isAutoRepeat())
                QCoreApplication.sendEvent(target, usual)
                return True
        return False


def run(app, order, probe=None):
    """The chosen files, and whether the person asked for the desktop's own dialog."""
    order = json.loads(order)
    taken = order["taken"]
    if type(taken) is not int or not 0 <= taken <= 10:
        raise ValueError("Invalid count")
    chosen, other = [], False
    library = MediaPicker(taken)
    library.attached.connect(lambda items: chosen.extend(items))

    def finish(wants_dialog=False):
        nonlocal other
        other = wants_dialog and not chosen
        app.quit()

    client = Client(library, finish)
    ui = QQmlPropertyMap()
    for name, value in style(order["style"]).items():
        ui.insert(name, value)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("client", client)
    engine.rootContext().setContextProperty("ui", ui)
    engine.load(QUrl.fromLocalFile(str(QML)))
    if not engine.rootObjects():
        raise RuntimeError("Could not open the media picker.")
    window = engine.rootObjects()[0]
    keys = Input(window, finish)
    window.installEventFilter(keys)
    app.lastWindowClosed.connect(finish)
    if probe:
        probe(window, library)
    else:
        app.exec()
    window.removeEventFilter(keys)
    library.shutdown()
    del engine
    return {"files": [[str(item.path), item.expected] for item in chosen], "other": other}


def main():
    result = os.dup(0)
    QGuiApplication.setDesktopFileName(APP_ID)
    app = QGuiApplication([APP_ID])
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName("Matty")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(application_icon())
    data = json.dumps(run(app, sys.argv[1])).encode()
    while data:
        data = data[os.write(result, data) :]
    return 0


if __name__ == "__main__":
    sys.exit(main())
