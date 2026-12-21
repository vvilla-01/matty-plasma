"""Represent emoji as one editable Qt document object, preserving the original shortcode."""

import base64
import re
from collections import OrderedDict

from PySide6.QtCore import QBuffer, QIODevice, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import (
    QFont,
    QGuiApplication,
    QImage,
    QPainter,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextImageFormat,
)
from shiboken6 import isValid

from .emoji import EMOJI

ALIAS = int(QTextFormat.Property.UserProperty) + 21
INSTANCE = ALIAS + 1
POST_PATH = r"/[A-Za-z0-9_-]{1,64}/pl/[a-z0-9]{26}"
TAG_NAME = r"[^\W\d_][\w.-]{1,126}\w"
# Keep links, escapes and code literal, even if they contain complete shortcodes.
TOKENS = re.compile(
    r"(?m)^[ \t]{0,3}(?P<fence>`{3,}+|~{3,}+)[^\n]*\n[\s\S]*?"
    r"(?:^[ \t]{0,3}(?P=fence)[`~]*[ \t]*(?:\n|$)|\Z)"
    r"|^(?:    |\t)[^\n]*|\\.|(?<!`)(?P<ticks>`++)(?:[^\n]|\n(?![ \t]*\n))*?(?<!`)(?P=ticks)(?!`)"
    r"|!?\[[^\[\]\n]*\](?:\([^\n)]*\)|\[[^\]\n]*\]|:)|\]\([^\n)]*\)|(?i:https?://|mailto:|www\.)[^\s<>]+"
    rf"|(?<![\w/])(?P<post>{POST_PATH})(?=$|[\s)\]>,!;:]|\.(?:\s|$))"
    rf"|(?<![\w/#])#(?P<tag>{TAG_NAME})(?![\w.-]*\w)"
    r"|:(?P<name>[\w+-]{1,128}):|(?<![\w/])(?P<mention>[@~]\w(?:[\w.-]*\w)?)"
)


def units(text):
    """Qt text cursors address UTF-16 code units."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def raw_text(doc, start=0, end=None):
    if end is None:
        end = doc.characterCount() - 1
    cur = QTextCursor(doc)
    cur.setPosition(start)
    cur.setPosition(end, QTextCursor.KeepAnchor)
    text = cur.selectedText().replace("\u2029", "\n").replace("\u2028", "\n")
    if "\ufffc" not in text:
        return text
    parts = []
    last = 0
    pos = start
    for m in re.finditer("\ufffc", text):
        string = text[last : m.start()]
        pos += units(string) + 1
        cur.setPosition(pos)
        parts.append(string)
        parts.append(cur.charFormat().property(ALIAS) or "\ufffc")
        last = m.end()
    return "".join(parts) + text[last:]


class EmojiEditor(QObject):
    imageAvailable = Signal(str)

    def __init__(self, media):
        super().__init__()
        self.media = media
        self.client = media.client
        self.wrapper = self.doc = None
        self.px = 20
        self._instance = 0
        self.thumbs = OrderedDict()
        self.timer = QTimer(self, singleShot=True, interval=0)
        self.timer.timeout.connect(self.refresh)
        media.ready.connect(self._available)
        self.client.sessionEnded.connect(self._clear)
        self.client.emojiChanged.connect(self.schedule)

    @Slot(QObject, int)
    def attach(self, quick_document, px):
        self.wrapper = quick_document
        self.doc = quick_document.textDocument()
        self.px = max(14, min(64, px))

    def _clear(self):
        self.timer.stop()
        self.thumbs.clear()
        if self.doc and isValid(self.doc):
            self.doc.clear()

    def _available(self, key, data):
        if key.startswith("emoji/"):
            self.imageAvailable.emit(key.split("/")[1])
            self.schedule()

    @Slot()
    def schedule(self):
        if self.doc and isValid(self.doc) and ":" in self.doc.toPlainText():
            self.timer.start()

    @Slot(result=str)
    def message(self):
        return raw_text(self.doc) if self.doc and isValid(self.doc) else ""

    @Slot(int, int)
    def copy(self, a, b):
        if a != b and self.doc and isValid(self.doc):
            QGuiApplication.clipboard().setText(raw_text(self.doc, min(a, b), max(a, b)))

    def _picture(self, ident):
        if ident in self.thumbs:
            self.thumbs.move_to_end(ident)
            return self.thumbs[ident]
        if not re.fullmatch(r"[a-zA-Z0-9]+", ident):
            return None
        key = "emoji/" + ident + "/image"
        src = self.media.image(key)
        if src.startswith("file:///proc/self/fd/"):
            # The animated picker gets a seekable descriptor. The text
            # document needs only the first frame from the cached bytes.
            src = self.media.cache.get(key, "")
        if not src or len(src) > 3 * 1024 * 1024:
            return None
        image = QImage.fromData(base64.b64decode(src.partition(",")[2]))
        if image.isNull():
            return None
        small = image.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        small.save(buf, "PNG")
        pair = (small, bytes(buf.data().toBase64()).decode())
        self.thumbs[ident] = pair
        if len(self.thumbs) > 256:
            self.thumbs.popitem(last=False)
        return pair

    @Slot(str, "QVariantList", int, result=str)
    def inlineBody(self, body, custom, px):
        for entry in custom[:20]:
            pic = self._picture(entry["id"])
            if pic:
                target = (
                    f'<a href="matty-emoji:{re.escape(entry["id"])}">[^<]*(?:<span[^>]*>[^<]*</span>)?</a>'
                )
                tag = f'<img width="{px}" height="{px}" src="data:image/png;base64,{pic[1]}" />'

                # Qt may merge adjacent links with the same destination.
                def replace(match, tag=tag):
                    count = len(re.findall(r":[\w+-]{1,128}:", match[0]))
                    return tag * min(count, 40)

                body = re.sub(target, replace, body, count=40)
        return body

    def _glyph(self, name):
        symbol = EMOJI.get(name)
        if not symbol:
            image = self._picture(self.client._custom.get(name, ""))
            return image[0] if image else None
        img = QImage(72, 72, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        font = QFont("Noto Color Emoji")
        font.setPixelSize(54)
        with QPainter(img) as painter:
            painter.setFont(font)
            painter.drawText(img.rect(), Qt.AlignCenter, symbol)
        return img

    def refresh(self):
        if not self.doc or not isValid(self.doc):
            return
        # Don't undo the user's Undo or invalidate the Qt redo stack.
        if self.doc.isRedoAvailable():
            return
        text = self.doc.toPlainText()
        if ":" not in text or len(text) > 65536:
            return
        # A newly typed shortcode or a pasted range can contain many emoji.
        # Apply replacements in reverse order to keep earlier offsets stable.
        items = []
        # Asking QQuickTextDocument for an unknown resource first starts a
        # URL fetch. Register each local glyph before inserting it instead.
        registered = set()
        last = pos = 0
        for match in TOKENS.finditer(text):
            name = match["name"]
            if not name or (name not in EMOJI and name not in self.client._custom):
                continue
            pos += units(text[last : match.start()])
            last = match.start()
            key = QUrl("matty-emoji:/" + str(self.media.session) + "/" + name)
            if name not in registered:
                picture = self._glyph(name)
                if picture is None:
                    continue
                self.doc.addResource(QTextDocument.ImageResource, key, picture)
                registered.add(name)
            items.append((pos, match[0], key.toString()))
            if len(items) >= 250:
                break
        if not items:
            return
        cur = QTextCursor(self.doc)
        cur.joinPreviousEditBlock()
        for start, token, key in reversed(items):
            cur.setPosition(start)
            cur.setPosition(start + units(token), QTextCursor.KeepAnchor)
            fmt = QTextImageFormat()
            fmt.setName(key)
            fmt.setWidth(self.px)
            fmt.setHeight(self.px)
            fmt.setProperty(ALIAS, token)
            # Qt Quick paints just the first image when adjacent identical
            # formats merge into one text fragment. Keep a single resource
            # per glyph but separate each occurrence, even after deletions.
            self._instance += 1
            fmt.setProperty(INSTANCE, self._instance)
            fmt.setToolTip(token)
            fmt.setVerticalAlignment(QTextImageFormat.AlignMiddle)
            cur.insertImage(fmt)
        cur.endEditBlock()
