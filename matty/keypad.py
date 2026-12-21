"""Translate keys delivered to the Bigscreen window. No device or global input access."""

from bisect import bisect_left
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, Slot
from PySide6.QtGui import QGuiApplication, QInputMethodEvent, QKeyEvent
from PySide6.QtQuick import QQuickItem

# Qt may leave the RC-6 special buttons unmapped. Scan codes below are XKB
# keycodes (Linux input-event codes plus eight), not infrared scan codes.
_XKB = {
    182: Qt.Key_Escape,
    360: Qt.Key_Select,
    363: Qt.Key_Clear,
    366: Qt.Key_Info,
    370: Qt.Key_Guide,
    373: Qt.Key_Guide,
    406: Qt.Key_Red,
    407: Qt.Key_Green,
    408: Qt.Key_Yellow,
    409: Qt.Key_Blue,
    410: Qt.Key_ChannelUp,
    411: Qt.Key_ChannelDown,
    176: Qt.Key_AudioRewind,
    216: Qt.Key_AudioForward,
}
_XF86 = {
    0x1008FF55: Qt.Key_Clear,
    0x1008FFA3: Qt.Key_Red,
    0x1008FFA4: Qt.Key_Green,
    0x1008FFA5: Qt.Key_Yellow,
    0x1008FFA6: Qt.Key_Blue,
    0x1008FF3E: Qt.Key_AudioRewind,
    0x1008FF97: Qt.Key_AudioForward,
}
_ACTIONS = {
    Qt.Key_ChannelUp: "previous",
    Qt.Key_ChannelDown: "next",
    Qt.Key_Guide: "guide",
    Qt.Key_Info: "info",
    Qt.Key_Red: "home",
    Qt.Key_Green: "write",
    Qt.Key_Yellow: "emoji",
    Qt.Key_Blue: "search",
    Qt.Key_Clear: "clear",
    Qt.Key_Backspace: "erase",
    Qt.Key_Delete: "delete",
    Qt.Key_Select: "accept",
    Qt.Key_Return: "accept",
    Qt.Key_Enter: "accept",
    Qt.Key_Right: "right",
    Qt.Key_Asterisk: "*",
    Qt.Key_NumberSign: "#",
    **{int(Qt.Key_0) + i: str(i) for i in range(10)},
}


def translated(event):
    key, symbol = event.key(), event.nativeVirtualKey()
    scan = event.nativeScanCode()
    if 0x10081000 <= symbol <= 0x100813FF:
        scan = symbol - 0x10081000 + 8
    if 520 <= scan <= 531:
        return (
            (int(Qt.Key_0) + scan - 520) if scan < 530 else (Qt.Key_Asterisk, Qt.Key_NumberSign)[scan - 530]
        )
    if key in (Qt.Key_Close, Qt.Key_Back, Qt.Key_Cancel, Qt.Key_Exit):
        return Qt.Key_Escape
    if key in (Qt.Key_unknown, 0) or scan in (360, 373, 182):
        return _XF86.get(symbol, _XKB.get(scan, key))
    return key


class Keypad(QObject):
    def __init__(self):
        super().__init__()
        self._index = None

    @Slot(QQuickItem, bool)
    def remoteEditor(self, field, remote):
        # Advertise ImEnabled=false to the platform while the TV remote edits
        # the composer. Explicit commits below still use the real Qt editor.
        enabled = not remote and not field.property("readOnly")
        flag = QQuickItem.Flag.ItemAcceptsInputMethod
        if bool(field.flags() & flag) != enabled:
            field.setFlag(flag, enabled)
            if field.hasActiveFocus():
                QGuiApplication.inputMethod().update(Qt.ImEnabled)
        if remote and field.hasActiveFocus():
            QGuiApplication.inputMethod().hide()

    @Slot(str, result="QStringList")
    def words(self, digits):
        """Look up one sequence without reading chat history or retaining queries."""
        if not 1 <= len(digits) <= 20 or any(d not in "23456789" for d in digits):
            return []
        if self._index is None:
            try:
                self._index = Path(__file__).with_name("keypad-en.txt").read_text("ascii").splitlines()
            except (OSError, UnicodeError):
                self._index = []
        start = bisect_left(self._index, digits)
        if start < len(self._index):
            row = self._index[start]
            if row.startswith(digits + " "):
                return row.split()[1:] + [digits]
        return [digits]

    @Slot(QObject, str, int)
    def replace(self, field, text, count):
        # A single edit lets Qt handle selections, validators and UTF-16 offsets,
        # and avoids deleting an unrelated character between two QML updates.
        edit = QInputMethodEvent()
        edit.setCommitString(text, -count, count)
        QCoreApplication.sendEvent(field, edit)

    @Slot(QObject)
    def backspace(self, field):
        QCoreApplication.sendEvent(field, QKeyEvent(QEvent.KeyPress, Qt.Key_Backspace, Qt.NoModifier))

    def filter(self, win, event):
        if event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            win.tvKey("finish", False)
            return False
        key = translated(event)
        action = _ACTIONS.get(key, "finish")
        if event.modifiers() & Qt.ShiftModifier and action not in ("#", "*"):
            action = "finish"
        if win.tvKey(action, event.isAutoRepeat()):
            return True
        if key == event.key():
            return False
        if key == Qt.Key_Select:
            # A raw XF86OK has no matching Qt Select release. ItemDelegate
            # consumes Select until release, whereas Return activates on press.
            item = win.activeFocusItem()
            if not item or item.property("cursorPosition") is None:
                key = Qt.Key_Return
            if event.isAutoRepeat():
                return True
        # A normalized key passes back through the normal Qt focus and popup
        # handling. It has no native scan code, so it cannot be translated twice.
        text = action if len(action) == 1 else ""
        normalized = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, text, event.isAutoRepeat())
        QCoreApplication.sendEvent(win, normalized)
        return True
