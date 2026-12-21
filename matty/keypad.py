"""Translate keys delivered to the Bigscreen window. No device or global input access."""

import re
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
    Qt.Key_Left: "left",
    Qt.Key_Asterisk: "*",
    Qt.Key_NumberSign: "#",
    **{int(Qt.Key_0) + i: str(i) for i in range(10)},
}

# Disambiguate common phrases using only the word just before the cursor.
# A hint can promote an exact dictionary match, never insert a new spelling.
_PHRASES = {
    "home": {"at", "back", "come", "coming", "drive", "get", "getting", "go", "going", "heading", "stay"},
    "good": {"all", "feel", "looks", "pretty", "really", "so", "sounds", "very"},
    "gone": {"already", "been", "he's", "she's", "they're", "we're"},
    "am": {"i"},
    "on": {"come", "get", "hop", "hold", "later", "log", "play", "right", "turn", "us", "work", "working"},
    "go": {"can", "could", "let's", "should", "to", "will", "would"},
    "fine": {"am", "i'm", "it's", "is", "doing", "sounds", "that's"},
    "it's": {"think", "maybe", "because", "and", "if", "but"},
    "well": {"as", "doing", "very", "going", "really"},
    "room": {"voice", "chat", "the", "a", "my", "this", "that"},
    "food": {"the", "good", "some", "any", "get", "order"},
    "them": {"ask", "let", "see", "talk", "tell", "with"},
    "saw": {"i", "we", "just", "you", "they"},
    "time": {"what", "the", "any", "some", "next", "this", "that", "last"},
    "in": {"be", "check", "join", "jump", "log", "sign", "still", "back", "meet", "see", "stay"},
    "of": {"all", "because", "both", "kind", "lot", "one", "out", "part", "rest", "some", "sort"},
    "us": {"call", "for", "give", "help", "join", "let", "meet", "see", "tell", "with"},
    "he": {"can", "did", "does", "how", "is", "was", "where", "will"},
    "my": {"check", "in", "on", "with"},
    "to": {"about", "able", "going", "have", "need", "try", "want"},
    "bar": {"the", "a"},
    "car": {"my", "your"},
    "book": {"a", "the", "this"},
}

# Frequent conversational follow-ups supplement the more general English
# corpus. These are suggestions only, never automatic insertions.
_CHAT = {
    "hi": "there everyone how",
    "hello": "there everyone world",
    "hey": "there everyone how",
    "how": "are do is",
    "how.are": "you things we",
    "how.is": "it everyone the",
    "are.you": "there ready free",
    "can.you": "hear see join",
    "you.hear": "me us",
    "i": "am can will",
    "i.am": "going here testing",
    "i'm": "going here testing",
    "i.will": "be join call",
    "let": "me us",
    "let.me": "know see check",
    "me.know": "when if what",
    "let's": "go play meet",
    "on.my": "way phone computer",
    "at": "home work the",
    "go": "home to ahead",
    "going": "to home on",
    "going.to": "be the work",
    "be.right": "back there",
    "right": "now back away",
    "see": "you if the",
    "see.you": "later soon at",
    "talk.to": "you me them",
    "thank": "you goodness",
    "thank.you": "for so very",
    "thanks": "for again everyone",
    "sounds": "good great like",
    "no": "problem worries thanks",
    "good": "morning night luck",
    "happy": "birthday holidays new",
    "what": "time do is",
    "what.time": "is are do",
    "join": "us the voice",
    "join.the": "call channel game",
    "voice": "channel chat call",
    "call": "me you us",
    "in.the": "morning chat channel",
    "playing": "tonight now with",
    "testing": "the my this",
    "the": "same other first",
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
        self._context = None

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

    def _suggestions(self, preceding):
        context = preceding[-42:].lower().replace("’", "'").split()[-2:]
        if not context or any(not re.fullmatch("[a-z]+(?:'[a-z]+)?", w) for w in context):
            return []
        if self._context is None:
            try:
                self._context = (
                    Path(__file__).with_name("keypad-context.txt").read_text("ascii").splitlines()
                )
            except (OSError, UnicodeError):
                self._context = []
        # Back off from the last two words to the last word. Using sorted
        # read-only rows avoids building a second copy of the vocabulary.
        options = []
        for i in range(len(context)):
            key = ".".join(context[i:])
            options.extend(_CHAT.get(key, "").split())
            start = bisect_left(self._context, key + " ")
            if start < len(self._context) and self._context[start].startswith(key + " "):
                options.extend(self._context[start].split()[1:])
        return list(dict.fromkeys(options))

    @Slot(str, result="QStringList")
    def nextWords(self, preceding):
        return self._suggestions(preceding)[:3]

    @Slot(str, result="QStringList")
    @Slot(str, str, result="QStringList")
    def words(self, digits, preceding=""):
        """Rank locally. Never retain queries, drafts or the preceding word."""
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
                matches = row.split()[1:]
                if preceding and len(matches) > 1:
                    prior = preceding.lower().split()[-1] if preceding.strip() else ""
                    options = self._suggestions(preceding)

                    # Longer completions never displace a complete match.
                    def score(word):
                        if len(word.replace("'", "")) != len(digits):
                            return 100
                        if prior in _PHRASES.get(word, ()):
                            return -1
                        return options.index(word) if word in options else 100

                    matches.sort(key=score)
                return matches + [digits]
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
