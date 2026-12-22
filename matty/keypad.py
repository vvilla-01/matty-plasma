"""Translate keys delivered to the Bigscreen window. No device or global input access."""

import re
from bisect import bisect_left, bisect_right
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, Slot
from PySide6.QtGui import QGuiApplication, QInputMethodEvent, QKeyEvent
from PySide6.QtQuick import QQuickItem

from .keypad_words import CHAT_EXPANSIONS, KEYS, SHORT_FORMS, SHORT_PRONOUNS, SMS_STYLE, TOPICS

# Qt may leave the RC-6 special buttons unmapped. Scan codes below are XKB
# keycodes (Linux input-event codes plus eight), not infrared scan codes.
_XKB = {
    175: Qt.Key_MediaRecord,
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
# HP RC1804911/06. A receiver can send these as Qt-unknown XF86 keysyms or
# as native XKB codes. DVD Menu is distinct from Plasma's Menu shortcut.
_MCE = {397: "options", 394: "recent", 385: "recent", 374: "search"}
_XF86 = {
    0x1008FF1C: Qt.Key_MediaRecord,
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

# The next-word strip can offer a conversational continuation without
# changing the spelling ranking after the user enters the full digits.
_CONTINUATIONS = {
    **_CHAT,
    "talk.to.you": "later soon tomorrow",
    "see.you.in": "the a chat",
    "see.you.at": "the home work",
    "see.you.on": "friday mumble monday",
    "be.back.in": "a ten five",
    "back.in.the": "chat morning game",
    "i'll.be.back": "in soon later",
    "give.me.a": "minute second call",
    "give.me": "a the your",
    "me.a": "minute call message",
    "i'm.on": "my the mumble",
    "i.am.on": "my the mumble",
    "my.way": "home to back",
    "on.my.way": "home to back",
    "what's.going": "on to",
    "what's.the": "plan name best",
    "how.about": "you tomorrow tonight",
    "what.about.the": "meeting game server",
    "do.you.know": "if how when",
    "do.you.think": "we i you",
    "i.was": "just going wondering",
    "i.was.just": "about wondering checking",
    "i.was.going": "to home out",
    "would.you": "like mind be",
    "would.you.like": "to a some",
    "you.like.to": "join play watch",
    "did.you.want": "to me a",
    "are.you.coming": "to over tonight",
    "will.you.be": "there home able",
    "i.should.be": "able there back",
    "let.me.check": "the if with",
    "i.can.join": "in now later",
    "can.i.join": "you the now",
    "can.you.join": "us the now",
    "can.you.hear": "me us anything",
    "are.you.on": "mumble your the",
    "anyone.on": "mumble voice tonight",
    "anyone.in": "voice the mumble",
    "who.is": "online playing coming",
    "is.there.a": "way problem meeting",
    "want.to.join": "us the me",
    "join.the.voice": "channel chat room",
    "in.the.voice": "channel chat room",
    "join.the.call": "now later again",
    "on.the.call": "now with today",
    "in.the.chat": "now earlier today",
    "change.the": "channel settings volume",
    "the.channel": "is name settings",
    "the.new": "channel version update",
    "the.server.is": "down back online",
    "the.game": "is tonight again",
    "start.the": "game stream call",
    "save.the": "clip file changes",
    "share.this": "clip link with",
    "watch.the.stream": "tonight now later",
    "where.is.the": "link meeting channel",
    "push.to": "talk the",
    "to.talk": "to about later",
    "test.the": "mic audio connection",
    "the.mic": "is working again",
    "my.mic.is": "muted working on",
    "your.mic.is": "muted working on",
    "mic.is": "muted working on",
    "video.is": "working lagging frozen",
    "the.video.is": "working lagging frozen",
    "the.audio.is": "working back delayed",
    "the.stream.is": "live starting lagging",
    "the.call": "is started ended",
    "the.call.is": "starting over muted",
    "is.your.mic": "working muted on",
    "is.your": "mic phone connection",
    "who.can": "join help play",
    "where.do.we": "meet go start",
    "can.you.play": "tonight now tomorrow",
    "what.time.can": "you we i",
    "send.me.the": "link clip file",
    "turn.on": "the your my",
    "turn.off": "the your my",
    "screen.share": "is working now",
    "share.my": "screen link location",
    "share.your": "screen link location",
    "can.you.check": "the if your",
    "can.you.please": "send check help",
    "still.not": "working sure ready",
    "not.working": "for now again",
    "try.to": "get find join",
    "try.again": "later now tomorrow",
    "it.keeps": "crashing disconnecting freezing",
    "my.internet": "is connection went",
    "the.internet": "is connection went",
    "the.update": "is fixed works",
    "no.sound": "from on after",
    "i.can.see": "you the it",
    "thanks.for.the": "help update invite",
    "thanks.for.your": "help time message",
    "happy.new": "year",
    "have.a.nice": "day weekend evening",
    "have.a.good": "day night weekend",
    "have.a.great": "day weekend time",
    "get.some": "sleep food rest",
    "what.time.will": "you we it",
    "i.am.free": "now tomorrow tonight",
    "i'm.free": "now tomorrow tonight",
    "see.you.later": "tonight today then",
    "how.are.we": "doing getting meeting",
    "are.you.doing": "now tonight later",
    "are.you.playing": "tonight now with",
    "when.are.we": "playing meeting leaving",
    "where.are.we": "meeting going playing",
    "where.can.i": "find get see",
    "where.can.we": "meet find play",
    "how.can.i": "help join get",
    "how.can.we": "join get fix",
    "how.do.i": "join get find",
    "who.wants.to": "play join watch",
    "anyone.want.to": "play join watch",
    "does.anyone.have": "a the time",
    "have.you": "seen tried heard",
    "have.you.tried": "the restarting it",
    "want.to.play": "a tonight now",
    "i'm.about.to": "leave join start",
    "we.need.to": "get go check",
    "do.you.need": "a help me",
    "can.you.help": "me us with",
    "will.you": "be join come",
    "should.be": "there able fine",
    "should.we": "meet play start",
    "let's.go": "to home now",
    "can.we.play": "tonight now later",
    "i'll.call": "you back later",
    "i'll.send": "you it the",
    "send.me.a": "link clip message",
    "share.the.clip": "with in here",
    "the.clip.is": "ready saved up",
    "post.the": "link clip file",
    "i'll.let": "you them everyone",
    "i'll.let.you": "know in go",
    "let.me.know": "when if what",
    "me.know.when": "you we it's",
    "be.right.back": "in just after",
    "be.right.there": "in just after",
    "good.morning": "everyone how all",
    "good.night": "everyone see sleep",
    "good.evening": "everyone how all",
    "can't.wait": "to for until",
    "can't.wait.to": "see play join",
    "i'm.sorry": "for about i",
    "sorry.for": "the being missing",
    "sorry.i": "was missed can't",
    "thank.you.so": "much for very",
    "happy.birthday": "to my bro",
    "take.care": "of and see",
    "see.you.next": "week time weekend",
    "see.you.this": "weekend evening afternoon",
    "i'm.almost": "there ready done",
    "i'm.running": "late out to",
    "i.am.running": "late out to",
    "i'll.be.there": "in soon at",
    "running.a": "little bit test",
    "a.little": "late bit more",
    "a.bit": "late later more",
    "i'll.be.home": "soon in late",
    "what.time.should": "we i you",
    "is.everyone": "ready online here",
    "can't.connect": "to right again",
    "connect.to.the": "server call channel",
    "the.voice.channel": "is now for",
    "the.voice.chat": "is now for",
    "i.can.hear": "you it the",
    "my.headphones": "are stopped work",
    "your.headphones": "are working still",
    "keep.getting": "the an a",
    "add.me.to": "the your this",
    "the.group": "chat call is",
    "invite.me": "to please when",
    "to.the.voice": "channel chat room",
    "in.this": "channel chat group",
    "this.channel": "is for has",
    "join.this": "channel call game",
    "can.we.move": "to the this",
    "send.a": "message clip link",
    "got.to.go": "now to home",
    "going.to.the": "store office gym",
    "i.think.we": "should can need",
    "are.you.going": "to home out",
    "see.you.soon": "at in then",
    "what.are.the": "plans rules chances",
    "what.channel.is": "the it this",
    "your.mic.sounds": "good better quiet",
    "is.anyone.else": "having getting playing",
    "can.someone": "help send check",
    "can.someone.send": "me the a",
    "thanks.so": "much for again",
    "thanks.so.much": "for everyone again",
    "turn.your": "mic camera volume",
    "let's.play.a": "game round match",
    "see.you.after": "work lunch class",
    "want.to.watch": "the a it",
    "good.to": "know hear see",
    "nice.to": "meet see hear",
    "i'm.trying.to": "join get find",
    "i'm.having": "trouble a the",
    "trouble.with": "the my audio",
    "having.trouble": "with joining connecting",
    "wifi.is": "down slow working",
    "you're.on": "mute the my",
    "you.are.on": "mute the my",
    "you.can.join": "us the now",
    "the.private": "channel group message",
    "the.public": "channel server group",
    "this.server": "is has was",
    "the.room": "is name now",
    "the.invite": "link is to",
    "the.invite.link": "is for in",
    "the.chat": "is room window",
    "voice.is": "working lagging back",
    "the.category": "is for name",
    "your.camera": "is looks works",
    "my.camera": "is stopped works",
    "can't.join": "the voice right",
    "join.the.channel": "now later again",
    "add.a": "reaction channel member",
    "new.message": "from in is",
    "that.was": "fun great close",
    "right.after": "the lunch work",
    "that.sounds": "good great like",
    "let's.do": "it that this",
    "we.should": "meet play go",
    "we.should.be": "able there ready",
    "we.should.play": "tonight again together",
    "i'm.busy": "right now today",
    "i.am.busy": "right now today",
    "heading.to": "the work bed",
    "heading.home": "now soon after",
    "what.time.does": "it the your",
    "all.the": "best time way",
    "good.luck.with": "the your that",
    "i.love": "you it this",
    "i.love.you": "too so more",
    "my.audio": "is keeps works",
    "the.mic.is": "muted working off",
    "have.you.seen": "the this my",
    "how.about.you": "tonight tomorrow then",
    "no.problem": "at see thanks",
    "by.the.way": "i did are",
    "you.should": "try join come",
    "have.to.go": "now to back",
    "on.the.way": "home to back",
    "are.you.at": "home work the",
    "i.am.at": "home work the",
    "i'm.at": "home work the",
}

# Let the wider model choose the second and third alternatives for broad
# grammatical prompts. Keep the specific voice and playback suggestions.
_FLEXIBLE = frozenset(
    "i.was i.have i.need i.want i.think i.would i.just i.don't i'm.not "
    "i'm.going we.can you.want want.to need.to have.to have.a get.back be.there will.be "
    "are.going is.it it.is do.you do.we did.you could.you are.we how.do would.you "
    "on.the at.the in.the in.a me.a thanks.for thank.you you.for know.if get.the".split()
)


def _chat_words(context):
    expanded = []
    for word in context:
        if word in CHAT_EXPANSIONS:
            expanded.extend(CHAT_EXPANSIONS[word])
        else:
            expanded.append(SHORT_FORMS.get(word, word))
    return expanded[-3:]


_WORD = re.compile("[a-z]+(?:'[a-z]+)?")


@lru_cache(maxsize=256)
def _weights(payload):
    # This cache sees only published count lists from the packaged index.
    # No lookup keys, typed words, preceding text or digits reach it.
    pairs = (x.partition(":") for x in payload.split())
    counts = [(word, int(value)) for word, _, value in pairs if value.isdigit()]
    total = 8 + sum(count for _, count in counts)
    # Discount sparse repeats before blending them with general English.
    return total, tuple((w, (n - 0.5) / total) for w, n in counts)


def scan_code(event):
    symbol = event.nativeVirtualKey()
    if 0x10081000 <= symbol <= 0x100813FF:
        return symbol - 0x10081000 + 8
    return event.nativeScanCode()


def translated(event):
    key, symbol = event.key(), event.nativeVirtualKey()
    scan = scan_code(event)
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
        self._dictation_key = None

    def dictation(self, win, event):
        """Pair a foreground Record/F9 press with one release, even if the editor changes focus."""
        kind = event.type()
        if kind not in (QEvent.KeyPress, QEvent.KeyRelease):
            if self._dictation_key is not None and kind in (
                QEvent.FocusOut,
                QEvent.WindowDeactivate,
                QEvent.Hide,
                QEvent.Close,
            ):
                self._dictation_key = None
                win.dictationKey("cancel")
            return False
        key = event.key()
        if key in (0, Qt.Key_unknown):
            key = translated(event)
        if key not in (Qt.Key_MediaRecord, Qt.Key_F9):
            return False
        if self._dictation_key is not None:
            if key != self._dictation_key:
                return False
            # Qt can generate repeating release/press pairs while the button is down.
            if kind == QEvent.KeyRelease and not event.isAutoRepeat():
                self._dictation_key = None
                win.dictationKey("release" if win.isActive() else "cancel")
            return True
        if (
            kind != QEvent.KeyPress
            or event.isAutoRepeat()
            or event.modifiers() != Qt.NoModifier
            or not win.isActive()
        ):
            return False
        # Transport Record is separate from the remote's red colour key and Recorded TV.
        if key == Qt.Key_MediaRecord and (
            not win.property("tv") or win.property("controller") not in ("HP MCE", "TV remote")
        ):
            return False
        self._dictation_key = key
        if win.dictationKey("press"):
            return True
        self._dictation_key = None
        return False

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

    _BLOCK = 2048

    def _spellings(self, digits):
        # Keep the 3 MiB sorted file as one string. A sparse index of the
        # first complete key after each 2 KiB boundary replaces 162k strings
        # and a long splitlines() pause on the first press.
        if self._index is None:
            try:
                self._index = "\n" + Path(__file__).with_name("keypad-en.txt").read_text("ascii")
            except (OSError, UnicodeError):
                self._index = ""
            self._blocks = []
            for offset in range(0, len(self._index), self._BLOCK):
                start = self._index.find("\n", offset) + 1
                if not start or start == len(self._index):
                    break
                self._blocks.append(self._index[start : self._index.find(" ", start)])
        # A row can start just before a boundary and finish in the next block.
        limit = bisect_right(self._blocks, digits) * self._BLOCK
        start = self._index.find("\n" + digits + " ", max(0, limit - self._BLOCK), limit + len(digits) + 2)
        if start == -1:
            return []
        start += len(digits) + 2
        end = self._index.find("\n", start)
        return self._index[start : end if end != -1 else None].split()

    def _row(self, key):
        prefix = key + " "
        start = bisect_left(self._context, prefix)
        if start < len(self._context) and self._context[start].startswith(prefix):
            return self._context[start].split()[1:]
        return []

    @staticmethod
    def _prior(preceding):
        context = preceding[-63:].lower().replace("’", "'").split()[-3:]
        if not context or any(not _WORD.fullmatch(w) for w in context):
            return []
        return context

    def _load_context(self):
        if self._context is None:
            try:
                self._context = (
                    Path(__file__).with_name("keypad-context.txt").read_text("ascii").splitlines()
                )
            except (OSError, UnicodeError):
                self._context = []
            # Keep the aggregates encoded until needed, including on the
            # first word when only a handful of the rows can contribute.
            self._counts = {}
            for line in self._context:
                if line.startswith(("+", "!", "^", "@")):
                    key, _, payload = line.partition(" ")
                    self._counts[key] = payload

    def _continuations(self, context, *, strip=False):
        # Each key type contributes aggregate evidence. An opening phrase
        # can differ from one in mid-sentence. Use the topic across related
        # devices, weekdays or other words with little direct evidence.
        phrase = ".".join(context)
        if len(context) == 3 and phrase in _CONTINUATIONS:
            return _CONTINUATIONS[phrase].split()
        pair = ".".join(context[-2:])
        preferred = _CONTINUATIONS.get(pair, "").split()
        lead = preferred[:1] if len(context) == 1 or pair in _FLEXIBLE else preferred
        # A complete curated strip never needs the statistical index.
        if strip and len(lead) == 3:
            return lead
        self._load_context()
        last = context[-1]
        keys = [("+" + pair, 1.0)]
        if len(context) < 3:
            keys.append(("!" + phrase, 0.45))
        if len(context) > 1:
            keys.extend([("+" + last, 0.35), ("^" + context[-2], 0.025)])
        topic, hints = TOPICS.get(last, (None, ()))
        if topic:
            keys.append((topic, 0.025))

        scores = {}
        for key, weight in keys:
            total, counts = _weights(self._counts.get(key, ""))
            for word, value in counts:
                scores[word] = scores.get(word, 0) + weight * value
            if key[0] == "+":
                for index, word in enumerate(self._row(key[1:])[:5], 1):
                    scores[word] = scores.get(word, 0) + weight * 0.30 / (total**0.5 * index)
                for index, word in enumerate(_CONTINUATIONS.get(key[1:], "").split(), 1):
                    scores[word] = scores.get(word, 0) + weight * 0.05 / index

        for index, word in enumerate(hints, 1):
            scores[word] = scores.get(word, 0) + 0.006 / index
        # Only use generic fillers when they outweigh weak evidence.
        if len(last) > 1:
            fallback = ("i", "you", "and")
            if len(context) > 1 and context[-2] in {"my", "your", "our", "the", "a", "an", "this", "that"}:
                fallback = ("is", "and", "for")
            for index, word in enumerate(fallback, 1):
                if word != last:
                    scores[word] = scores.get(word, 0) + 0.003 / index
        # Discount echoes and prefer words that save several presses.
        if last in scores:
            scores[last] *= 0.1
        for word in scores:
            if len(word.replace("'", "")) >= 4:
                scores[word] *= 1.25

        return list(dict.fromkeys(lead + sorted(scores, key=scores.get, reverse=True)))

    @Slot(str, result="QStringList")
    def nextWords(self, preceding):
        context = self._prior(preceding)
        if not context:
            return []
        words = self._continuations(_chat_words(context), strip=True)[:3]
        # Mirror short pronouns only with recent shorthand. Spelling one
        # of them out immediately restores ordinary suggestions.
        if "you" not in context and "your" not in context and not SMS_STYLE.isdisjoint(context):
            words = [SHORT_PRONOUNS.get(w, w) for w in words]
        return words

    @Slot(str, result="QStringList")
    @Slot(str, str, result="QStringList")
    def words(self, digits, preceding=""):
        """Rank locally. Never retain queries, drafts or the preceding word."""
        if not 1 <= len(digits) <= 20 or any(d not in "23456789" for d in digits):
            return []
        matches = self._spellings(digits)
        raw = self._prior(preceding) if preceding and matches else []
        if not raw:
            return matches + [digits]
        self._load_context()
        context = [SHORT_FORMS.get(w, w) for w in raw]

        # Exact spellings keep the established ordering for the typed digits.
        options = []
        for i in range(min(2, len(context)), 0, -1):
            key = ".".join(context[-i:])
            options.extend(_CHAT.get(key, "").split())
            options.extend(self._row(key))

        prior = raw[-1]

        def score(word):
            if len(word.replace("'", "")) != len(digits):
                return 100
            if prior in _PHRASES.get(word, ()):
                return -1
            return options.index(word) if word in options else 100

        matches.sort(key=score)
        if len(digits) >= 2:
            # First try the visible strip, then contextual alternatives.
            # Fill gaps with common two-digit completions. A specific prompt
            # still takes priority over a generic completion like "today".
            chat = _chat_words(raw)
            possible = dict.fromkeys([*self._continuations(chat), *options[:20]])
            more = [
                word
                for word in possible
                if len(word.replace("'", "")) >= len(digits) + 2 and word.translate(KEYS).startswith(digits)
            ]
            if len(digits) == 2 and len(more) < 2:
                prompt = ".".join(chat)
                if prompt not in _CONTINUATIONS or (not more and prompt in _FLEXIBLE):
                    more.extend(w for w in self._row("#" + digits) if w not in more)
            if more:
                exact = [word for word in matches if len(word.replace("'", "")) == len(digits)]
                matches = list(dict.fromkeys([*exact, *more[:2], *matches]))
        return matches + [digits]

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
        if key == Qt.Key_MediaRecord:
            # An unclaimed raw Record press must not be re-sent as a second start request.
            return False
        action = _ACTIONS.get(key, "finish")
        # Profile-specific bindings only apply inside this Bigscreen window.
        # Keep standard Qt shortcuts, navigation and Back in every profile.
        profile = win.property("controller")
        if profile == "HP MCE":
            action = _MCE.get(scan_code(event), action)
        if key == Qt.Key_F6 or (key == Qt.Key_TopMenu and profile == "HP MCE"):
            action = "options"
        if action == "options" and not event.modifiers() & Qt.ShiftModifier:
            if event.isAutoRepeat():
                return True
            # Gallery uses Info for its chrome. Menu can switch workspaces.
            if win.property("mediaSurface"):
                key = Qt.Key_Info
            elif win.tvKey("info", False):
                return True
            else:
                key = Qt.Key_Menu
            action = "finish"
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
