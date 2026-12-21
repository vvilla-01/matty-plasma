"""Translate keys delivered to the Bigscreen window. No device or global input access."""

import re
from bisect import bisect_left
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, Slot
from PySide6.QtGui import QGuiApplication, QInputMethodEvent, QKeyEvent
from PySide6.QtQuick import QQuickItem

from .keypad_words import KEYS, SHORT_FORMS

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
    "are.you": "going doing free",
    "are.we": "still going playing",
    "can.you": "hear send see",
    "can.we": "meet talk play",
    "could.you": "please send check",
    "did.you": "get see hear",
    "do.you": "want have know",
    "do.we": "need have want",
    "what.are": "you we they",
    "how.do": "i you we",
    "you.want": "to me a",
    "want.to": "go play watch",
    "need.to": "go get check",
    "i.don't": "know think have",
    "i.can't": "hear see find",
    "i.just": "got saw sent",
    "just.got": "back home your",
    "i.think": "i we it's",
    "i.have": "to a been",
    "i.can": "hear see do",
    "i.need": "to a some",
    "i.want": "to a you",
    "i'm.going": "to home out",
    "i'm.not": "sure going feeling",
    "i'll.be": "there back right",
    "i.would": "like love have",
    "will.be": "there late back",
    "be.there": "in soon at",
    "there.in": "a the about",
    "in.a": "minute bit few",
    "a.few": "minutes days more",
    "have.a": "good great nice",
    "have.to": "go get do",
    "get.back": "to home from",
    "you.hear": "me us",
    "hear.me": "now clearly okay",
    "join.us": "on in for",
    "join.me": "in on for",
    "on.mumble": "now tonight later",
    "the.voice": "channel chat room",
    "the.clip": "from you is",
    "watch.the": "clip stream game",
    "the.live": "stream channel feed",
    "live.stream": "is on now",
    "play.a": "game video clip",
    "play.the": "game clip video",
    "what.game": "are do should",
    "what.time": "is are do",
    "let's.play": "a again tonight",
    "see.the": "video clip screen",
    "my.mic": "is working again",
    "the.audio": "is sounds works",
    "audio.is": "working back fine",
    "the.video": "is looks works",
    "it.works": "now for fine",
    "it.is": "working a the",
    "is.it": "working still a",
    "it's.not": "working a the",
    "turn.the": "volume mic sound",
    "the.volume": "down up is",
    "thanks.for": "the letting your",
    "thank.you": "for so very",
    "you.for": "the your helping",
    "for.the": "help update first",
    "get.the": "message link app",
    "send.me": "the a your",
    "me.the": "link clip file",
    "send.you": "the a my",
    "the.link": "to is for",
    "are.going": "to home out",
    "let.you": "know in go",
    "know.if": "you i we",
    "talk.later": "tonight today then",
    "see.if": "you i we",
    "on.the": "way phone server",
    "at.the": "same moment end",
    "in.the": "morning same chat",
    "i": "think am don't",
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
    "thanks": "for again everyone",
    "sounds": "good great like",
    "no": "problem worries thanks",
    "good": "morning night luck",
    "happy": "birthday holidays new",
    "what": "time do is",
    "join": "us the voice",
    "join.the": "call channel game",
    "voice": "channel chat call",
    "call": "me you us",
    "playing": "tonight now with",
    "testing": "the my this",
    "testing.the": "mic audio stream",
    "on.voice": "now tonight later",
    "join.voice": "now tonight chat",
    "voice.channel": "now tonight is",
    "the.server": "is was again",
    "the.stream": "is now tonight",
    "i.hear": "you it the",
    "can.hear": "you me it",
    "hear.you": "now clearly fine",
    "your.mic": "is sounds was",
    "is.muted": "again now still",
    "i.missed": "the your it",
    "you.online": "now tonight later",
    "you.still": "there playing online",
    "still.there": "now today too",
    "send.the": "link clip file",
    "share.the": "link clip screen",
    "join.you": "in later now",
    "what.channel": "are is should",
    "game.night": "tonight is on",
    "on.our": "way meeting server",
    "on.your": "way phone screen",
    "the.meeting": "is today tomorrow",
    "i'll.join": "you in later",
    "you.join": "the us now",
    "let's.meet": "at up tomorrow",
    "are.free": "to tonight tomorrow",
    "you.free": "tonight tomorrow now",
    "we.can": "meet play try",
    "what.about": "you tomorrow tonight",
    "to.watch": "the a it",
    "it.working": "now yet again",
    "see.it": "now too yet",
    "got.it": "thanks now working",
    "the": "way same first",
    "the.app": "is crashed works",
    "it.crashed": "again when after",
    "is.working": "now again fine",
    "is.back": "online now again",
    "my.connection": "is dropped works",
    "the.connection": "is dropped works",
    "voice.chat": "is now tonight",
    "can't.hear": "you anything the",
    "can't.see": "you the it",
    "join.mumble": "now tonight later",
    "in.mumble": "now tonight already",
    "on.mute": "again now still",
    "my.headset": "is works stopped",
    "the.headphones": "are work sound",
    "mic.works": "now again fine",
    "can.anyone": "hear help see",
    "is.anyone": "online playing here",
    "anyone.else": "want having playing",
    "does.anyone": "know want have",
    "anyone.want": "to a another",
    "anyone.playing": "tonight now later",
    "mute.your": "mic microphone audio",
    "turn.down": "the your my",
    "turn.up": "the your my",
    "watch.this": "clip video stream",
    "watching.the": "stream game clip",
    "missed.the": "stream call meeting",
    "the.replay": "is from was",
    "new.emoji": "is for looks",
    "new.channel": "is for called",
    "group.chat": "is with now",
    "on.friday": "night at morning",
    "next.week": "at on instead",
    "this.weekend": "at or instead",
    "see.you.tomorrow": "at morning then",
    "how.are.you": "doing today feeling",
    "who.are.you": "playing talking with",
    "where.are.you": "now going playing",
    "when.are.you": "free coming leaving",
    "what.are.you": "doing playing watching",
    "why.are.you": "still not going",
    "what.are.we": "playing doing watching",
    "when.can.you": "join play talk",
    "when.can.we": "meet play talk",
    "what.do.you": "think want mean",
    "how.do.you": "know feel get",
    "where.do.you": "want live work",
    "why.don't.you": "join try come",
    "how.was.your": "day meeting trip",
    "how.is.your": "day mic connection",
    "what.time.is": "it the your",
    "what.time.are": "you we they",
    "what.time.do": "you we they",
    "did.you.get": "my the it",
    "did.you.see": "the that my",
    "can.you.see": "my the it",
    "can.you.send": "me the a",
    "do.you.have": "a the time",
    "you.want.to": "play join watch",
    "i.don't.know": "if what why",
    "i.don't.think": "so i we",
    "i.think.i": "can will need",
    "i.want.to": "play go watch",
    "i.need.to": "go get leave",
    "i.have.to": "go leave get",
    "i'm.on.my": "way phone computer",
    "turn.on.the": "mic camera sound",
    "turn.off.the": "mic camera sound",
    "back.in.a": "minute bit second",
    "be.there.in": "a about ten",
}

# Sparse contexts include uncommon devices and dates. Supply plausible
# continuations without moving a specific phrase such as "see you later".
_FOLLOW_UPS = {
    word: choices.split()
    for words, choices in (
        ("monday tuesday wednesday thursday friday saturday sunday", "at night morning"),
        ("tomorrow yesterday today", "at morning afternoon"),
        ("morning afternoon evening night midnight lunch dinner", "at tomorrow then"),
        ("seconds minutes hours days weeks months years", "ago later left"),
        ("meeting class practice training", "at starts tomorrow"),
        ("home here there outside office town station", "at now soon"),
        (
            "headset mic microphone webcam camera audio video bluetooth keyboard keypad remote controller "
            "laptop tv phone screen pc computer volume wifi connection",
            "is works fine",
        ),
        (
            "stream clip song film show movie book game post photo message picture file gif replay app server "
            "channel chat room link feed profile password emoji plugin",
            "is from was",
        ),
        ("text call ping tell email notify dm invite ask remind", "me you them"),
        ("hi hey hello yo", "there how everyone"),
        ("yes yeah yup yep ok okay sure alright", "i will thanks"),
        ("going coming leaving arriving heading driving walking moving", "to home back"),
        (
            "typing writing playing watching working looking getting feeling talking waiting checking reading "
            "trying doing listening streaming running thinking uploading downloading editing studying sending "
            "joining saying eating asking hearing",
            "the with it",
        ),
        ("speak talk meet hang", "with to later"),
        ("everyone anyone everybody anybody someone somebody", "is was wants"),
        (
            "happy good sad sleepy tired late hungry bored sick pretty awesome excited angry surprised sorry "
            "scared busy ready fine",
            "to about for",
        ),
        ("why where what when how who", "do are is"),
        (
            "play watch share get open send check try join read use see update change download install copy "
            "find hear finish fix buy do need like have start cancel stop mute restart",
            "the a it",
        ),
    )
    for word in words.split()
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
        # chat or emoji search. Explicit commits below still use the real Qt editor.
        enabled = not remote and not field.property("readOnly")
        flag = QQuickItem.Flag.ItemAcceptsInputMethod
        if bool(field.flags() & flag) != enabled:
            field.setFlag(flag, enabled)
            if field.hasActiveFocus():
                QGuiApplication.inputMethod().update(Qt.ImEnabled)
        if remote and field.hasActiveFocus():
            QGuiApplication.inputMethod().hide()

    def _row(self, key):
        prefix = key + " "
        start = bisect_left(self._context, prefix)
        if start < len(self._context) and self._context[start].startswith(prefix):
            return self._context[start].split()[1:]
        return []

    def _suggestions(self, preceding, *, next_word=False):
        context = preceding[-63:].lower().replace("’", "'").split()[-3:]
        if not context or any(not re.fullmatch("[a-z]+(?:'[a-z]+)?", w) for w in context):
            return []
        context = [SHORT_FORMS.get(w, w) for w in context]
        if self._context is None:
            try:
                self._context = (
                    Path(__file__).with_name("keypad-context.txt").read_text("ascii").splitlines()
                )
            except (OSError, UnicodeError):
                self._context = []
        if next_word:
            return self._continuations(context)
        # Exact spellings keep the established ordering for the typed digits.
        context = context[-2:]
        options = []
        for i in range(len(context)):
            key = ".".join(context[i:])
            options.extend(_CHAT.get(key, "").split())
            options.extend(self._row(key))
        return list(dict.fromkeys(options))

    def _continuations(self, context):
        # Blend evidence instead of letting a rare pair fill the entire strip.
        # Weights and smoothing were selected on the validation partition.
        if len(context) == 3:
            specific = _CHAT.get(".".join(context))
            if specific:
                return specific.split()
            context = context[-2:]
        phrase = ".".join(context)
        keys = [(phrase, 1.0)]
        if len(context) == 2:
            keys.extend([(context[-1], 0.35), ("^" + context[0], 0.04)])
        scores = {}
        for key, weight in keys:
            chat = self._row(key if key.startswith("^") else "+" + key)
            counts = {}
            for entry in chat:
                word, _, value = entry.partition(":")
                if value.isdigit():
                    counts[word] = int(value)
            total = 5 + sum(counts.values())
            for word, count in counts.items():
                scores[word] = scores.get(word, 0) + weight * count / total
            # A skip row contains word:count pairs, never plain spellings.
            if key.startswith("^"):
                continue
            for index, word in enumerate(self._row(key)[:5], 1):
                scores[word] = scores.get(word, 0) + weight * 0.32 / (total**0.5 * index)
            for index, word in enumerate(_CHAT.get(key, "").split(), 1):
                scores[word] = scores.get(word, 0) + weight * 0.05 / index

        last = context[-1]
        for index, word in enumerate(_FOLLOW_UPS.get(last, ()), 1):
            scores[word] = scores.get(word, 0) + 0.006 / index
        # Prefer words that save several presses when their scores are close.
        for word in scores:
            if len(word.replace("'", "")) >= 4:
                scores[word] *= 1.25

        # Always lead with curated Matty phrases such as "can you hear".
        preferred = _CHAT.get(phrase, "").split()
        lead = preferred if len(context) == 2 else preferred[:1]
        ranked = dict.fromkeys(lead + sorted(scores, key=scores.get, reverse=True))
        # Fill sparse strips with common conversational starters/connectors.
        if len(last) > 1 and len(ranked) < 3:
            fallback = ("i", "you", "and")
            if len(context) == 2 and context[0] in {"my", "your", "our", "the", "a", "an", "this", "that"}:
                fallback = ("is", "and", "for")
            for word in fallback:
                if word != last:
                    ranked.setdefault(word)
        return list(ranked)

    @Slot(str, result="QStringList")
    def nextWords(self, preceding):
        return self._suggestions(preceding, next_word=True)[:3]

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
                if preceding:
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
                    # Preserve every exact spelling ahead of longer completions.
                    # Even two digits can narrow an expected word to one press.
                    if len(digits) >= 2:
                        # The strip may contain a useful match across a name,
                        # such as "call Taylor later". Keep it available while typing.
                        completions = dict.fromkeys([*self.nextWords(preceding), *options[:12]])
                        more = [
                            word
                            for word in completions
                            if len(word.replace("'", "")) >= len(digits) + 2
                            and word.translate(KEYS).startswith(digits)
                        ]
                        if more:
                            exact = [word for word in matches if len(word.replace("'", "")) == len(digits)]
                            matches = list(dict.fromkeys([*exact, *more[:2], *matches]))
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
