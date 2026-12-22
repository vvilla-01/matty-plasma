"""Round-trip emoji through Qt's real document, selection and editing APIs."""

import base64
import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from decoding import settle
from PySide6.QtCore import QBuffer, QEvent, QIODevice, QObject, Qt, QUrl, Signal
from PySide6.QtGui import QImage, QTextCursor, QTextDocument
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickTextDocument
from PySide6.QtWidgets import QApplication

from matty.composer import ALIAS, EmojiEditor, raw_text, units
from matty.formatting import decorate, markdown
from matty.media import Media
from matty.network import Transport

OBJECT = "\ufffc"
CUSTOM = {"partyblob": "blob01"}


def png(color):
    image = QImage(32, 16, QImage.Format_ARGB32)
    image.fill(color)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    assert image.save(buf, "PNG")
    return bytes(buf.data())


class Client(QObject):
    sessionEnded = Signal()
    emojiChanged = Signal()

    def __init__(self):
        super().__init__()
        self._custom = {}
        self.api = Transport(offline=True)
        self.api.my_id = "me"
        self.req = Mock(return_value=None)


class ComposerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = Client()
        self.media = Media(self.client)
        self.editor = EmojiEditor(self.media)
        self.doc = self.editor.doc = QTextDocument()
        self.addCleanup(self.client.sessionEnded.emit)

    def compose(self, source, display):
        self.doc.setPlainText(source)
        self.editor.refresh()
        self.assertEqual(self.doc.toPlainText(), display)
        self.assertEqual(self.editor.message(), source)

    def image_at(self, offset):
        cursor = QTextCursor(self.doc)
        cursor.setPosition(offset + 1)
        fmt = cursor.charFormat()
        self.assertTrue(fmt.isImageFormat())
        return fmt.toImageFormat()

    def respond(self, color):
        request = self.client.req.call_args
        self.assertEqual(request.args[:2], ("GET", "/emoji/blob01/image"))
        self.assertTrue(request.kwargs["media"] and request.kwargs["raw"])
        request.args[2](png(color), "", 200, {})
        settle(self.media)
        self.app.processEvents()

    def test_adjacent_objects_preserve_aliases_and_skin_tone(self):
        aliases = [":thumbsup:", ":+1:", ":+1:", ":thumbsup_dark_skin_tone:", ":wave:"]
        self.compose("".join(aliases), OBJECT * len(aliases))
        self.editor.refresh()
        for i, token in enumerate(aliases):
            with self.subTest(token=token, index=i):
                fmt = self.image_at(i)
                self.assertEqual(fmt.property(ALIAS), token)
                self.assertEqual(fmt.toolTip(), token)
                self.assertEqual(raw_text(self.doc, i, i + 1), token)
        self.client.req.assert_not_called()

    def test_utf16_offsets_and_multiline_selections(self):
        self.assertEqual(units("👩‍💻"), 5)
        self.assertEqual(units("a\u0301"), 2)
        self.compose("😀A:wave::rocket:\n🛸x:+1:!", f"😀A{OBJECT}{OBJECT}\n🛸x{OBJECT}!")
        self.assertEqual(self.doc.characterCount() - 1, 11)
        for start, end, expected in (
            (0, 3, "😀A"),
            (3, 5, ":wave::rocket:"),
            (4, 10, ":rocket:\n🛸x:+1:"),
            (5, 6, "\n"),
            (6, 8, "🛸"),
            (9, 9, ""),
            (9, 11, ":+1:!"),
        ):
            with self.subTest(start=start, end=end):
                self.assertEqual(raw_text(self.doc, start, end), expected)
        self.assertEqual(raw_text(self.doc, 4), ":rocket:\n🛸x:+1:!")
        self.compose("👩‍💻é:wave:\n\n🏳️‍🌈:+1:\n", f"👩‍💻é{OBJECT}\n\n🏳️‍🌈{OBJECT}\n")

    def test_literal_objects_unknown_and_incomplete_tokens(self):
        self.compose("a\ufffc:rocket:\ufffc", f"a{OBJECT}{OBJECT}{OBJECT}")
        self.compose(":no_such_server_emoji: :wave", ":no_such_server_emoji: :wave")
        self.doc.setPlainText("a\u2028:rocket:\u2029b")
        self.editor.refresh()
        self.assertEqual(self.editor.message(), "a\n:rocket:\nb")
        self.client.req.assert_not_called()

    def test_markdown_preserves_links_escapes_and_code(self):
        self.client._custom = CUSTOM.copy()
        for protected in (
            r"\:wave:",
            "`:wave: and :partyblob:`",
            "``one ` :wave: two``",
            "    :wave:",
            "\t:partyblob:",
            "```python\nprint(':wave:')\n```",
            "  ~~~shell\necho :partyblob:\n  ~~~",
            "https://example.org/a/:wave:/b",
            "www.example.org/?q=:partyblob:",
            "mailto:xx@example.org?subject=:wave:",
            "[docs](/relative/:wave:)",
            "![alt :partyblob:](https://example.org/:wave:)",
        ):
            with self.subTest(protected=protected):
                self.compose(protected + "\n:rocket:", protected + "\n" + OBJECT)
        self.compose(":wave:\n```python\n:wave:", OBJECT + "\n```python\n:wave:")
        self.client.req.assert_not_called()

    def test_multiline_code_span(self):
        code = "use `:rocket:\n:wave:`"
        self.compose(code + " :rocket:", code + " " + OBJECT)
        html = markdown(code + " :rocket:")
        self.assertIn(":rocket:", html)
        self.assertIn(":wave:", html)
        self.assertEqual(html.count("🚀"), 1)

    def test_nested_shorter_fence_does_not_close_outer_code(self):
        for marker in ("`", "~"):
            code = marker * 4 + "txt\n:wave:\n" + marker * 3 + "\n:rocket:\n" + marker * 4 + "\n"
            with self.subTest(marker=marker):
                self.compose(code + ":wave:", code + OBJECT)

    def test_custom_emoji_arrival_keeps_surrounding_objects(self):
        source = "✨:partyblob::wave::partyblob:"
        self.compose(source, "✨:partyblob:" + OBJECT + ":partyblob:")
        self.client.req.assert_not_called()
        ready = []
        self.editor.imageAvailable.connect(ready.append)
        self.client._custom = CUSTOM.copy()
        self.client.emojiChanged.emit()
        self.app.processEvents()
        self.client.req.assert_called_once()
        self.assertEqual(self.editor.message(), source)
        self.respond(Qt.red)
        self.assertEqual(ready, ["blob01"])
        self.assertEqual(self.doc.toPlainText(), "✨" + OBJECT * 3)
        self.assertEqual(self.editor.message(), source)
        self.assertEqual(self.image_at(1).property(ALIAS), ":partyblob:")
        self.assertEqual(self.image_at(3).property(ALIAS), ":partyblob:")
        self.client.req.assert_called_once()

    def test_custom_emoji_inline_body_and_protected_text(self):
        self.client._custom = CUSTOM.copy()
        text = ":partyblob::partyblob: `:partyblob:`"
        post = decorate(dict(id="p", message=text), {}, set(), custom=CUSTOM)
        body, custom = post["body"], post["custom"]
        self.assertEqual(custom, [{"id": "blob01", "name": "partyblob"}])
        self.assertEqual(self.editor.inlineBody(body, custom, 22), body)
        self.respond(Qt.blue)
        result = self.editor.inlineBody(body, custom, 22)
        self.assertEqual(result.count('src="data:image/png;base64,'), 2)
        self.assertEqual(result.count(":partyblob:"), 1)
        self.assertNotIn("matty-emoji:", result)
        self.assertNotIn("https:", result)
        self.client.req.assert_called_once()

    def test_adjacent_gif_emoji_share_an_image_but_have_separate_fragments(self):
        self.client._custom = CUSTOM.copy()
        token = ":partyblob:"
        self.compose(token * 3, token * 3)
        gif = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")
        self.client.req.call_args.args[2](gif, "", 200, {})
        settle(self.media)
        self.assertEqual(self.doc.toPlainText(), OBJECT * 3)
        self.assertEqual(self.editor.message(), token * 3)
        self.assertEqual(len({self.image_at(i).name() for i in range(3)}), 1)
        self.assertEqual(self.doc.firstBlock().begin().fragment().length(), 1)
        self.assertEqual(
            self.editor.inlineBody(
                markdown(token * 3, CUSTOM), [{"id": "blob01", "name": "partyblob"}], 22
            ).count("<img "),
            3,
        )
        self.client.req.assert_called_once()

    def test_invalid_custom_id_and_unreadable_data_stay_literal(self):
        self.client._custom = dict(CUSTOM, outsider="../files")
        self.compose(":outsider:", ":outsider:")
        self.client.req.assert_not_called()
        self.compose(":partyblob:", ":partyblob:")
        self.client.req.call_args.args[2](b"<svg/>", "", 200, {})
        self.app.processEvents()
        self.assertFalse(self.editor.thumbs)
        self.assertEqual(self.editor.message(), ":partyblob:")

    def test_copy_both_directions_preserves_shortcodes(self):
        if self.app.platformName() != "offscreen":
            self.skipTest("Clipboard isolation requires an offscreen Qt session")
        clipboard = self.app.clipboard()
        self.addCleanup(clipboard.clear)
        self.compose("🛸:wave:\n:+1:ok", "🛸" + OBJECT + "\n" + OBJECT + "ok")
        for a, b in ((2, 5), (5, 2)):
            clipboard.setText("untouched")
            self.editor.copy(a, a)
            self.assertEqual(clipboard.text(), "untouched")
            self.editor.copy(a, b)
            self.assertEqual(clipboard.text(), ":wave:\n:+1:")
            self.assertFalse(clipboard.mimeData().hasHtml())

    def test_signout_clears_document_resource_timer_and_thumbnail(self):
        self.client._custom = CUSTOM.copy()
        self.compose(":partyblob:", ":partyblob:")
        self.respond(Qt.red)
        key = QUrl(self.image_at(0).name())
        image = self.doc.resource(QTextDocument.ImageResource, key)
        self.assertEqual(image.pixelColor(0, 0), Qt.red)
        self.assertTrue(self.editor.thumbs)
        self.doc.setPlainText("private :wave:")
        self.editor.schedule()
        self.assertTrue(self.editor.timer.isActive())
        self.client.sessionEnded.emit()
        self.assertFalse(self.editor.timer.isActive())
        self.assertFalse(self.editor.thumbs)
        self.assertEqual(self.editor.message(), "")
        self.assertFalse(self.doc.isUndoAvailable())
        self.assertIsNone(self.doc.resource(QTextDocument.ImageResource, key))
        self.compose(":partyblob:", ":partyblob:")
        self.respond(Qt.blue)
        new_key = QUrl(self.image_at(0).name())
        self.assertNotEqual(new_key, key)
        new_image = self.doc.resource(QTextDocument.ImageResource, new_key)
        self.assertEqual(new_image.pixelColor(0, 0), Qt.blue)

    def test_late_custom_response_cannot_repopulate_new_session(self):
        self.client._custom = CUSTOM.copy()
        self.compose(":partyblob:", ":partyblob:")
        late = self.client.req.call_args.args[2]
        self.client.sessionEnded.emit()
        self.compose(":partyblob:", ":partyblob:")
        late(png(Qt.red), "", 200, {})
        self.app.processEvents()
        self.assertEqual(self.doc.toPlainText(), ":partyblob:")
        self.assertFalse(self.editor.thumbs)
        self.respond(Qt.blue)
        self.assertEqual(self.doc.toPlainText(), OBJECT)
        key = QUrl(self.image_at(0).name())
        self.assertEqual(self.doc.resource(QTextDocument.ImageResource, key).pixelColor(0, 0), Qt.blue)

    def test_undo_reaches_text_before_shortcodes_and_redo_preserves_aliases(self):
        self.doc.contentsChanged.connect(self.editor.schedule)
        cursor = QTextCursor(self.doc)
        cursor.insertText("Hello ")
        cursor.insertText(":wave:")
        self.app.processEvents()
        self.assertEqual(self.doc.toPlainText(), "Hello " + OBJECT)
        self.doc.undo()
        self.app.processEvents()
        self.assertTrue(self.doc.isRedoAvailable())
        self.assertNotIn(OBJECT, self.doc.toPlainText())
        # Qt can group the original keystrokes, but Undo must make progress
        # through all edits, even when it exposes a complete shortcode.
        for _ in range(4):
            if not self.doc.isUndoAvailable():
                break
            self.doc.undo()
            self.app.processEvents()
        self.assertEqual(self.editor.message(), "")
        for _ in range(4):
            if not self.doc.isRedoAvailable():
                break
            self.doc.redo()
            self.app.processEvents()
        self.assertEqual(self.doc.toPlainText(), "Hello " + OBJECT)
        self.assertEqual(self.editor.message(), "Hello :wave:")

    def test_real_qml_editor_insertion_deletion_and_teardown(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("emojiEditor", self.editor)
        engine.loadData(b"""
            import QtQuick
            TextEdit {
                textFormat: TextEdit.PlainText
                Component.onCompleted: emojiEditor.attach(textDocument,22)
                onTextChanged: emojiEditor.schedule()
            }
        """)
        self.assertTrue(engine.rootObjects())
        area = engine.rootObjects()[0]
        try:
            self.assertIsInstance(self.editor.wrapper, QQuickTextDocument)
            self.doc = self.editor.doc
            area.setProperty("text", "Hello :wave")
            self.app.processEvents()
            self.assertEqual(area.property("text"), "Hello :wave")
            area.insert(area.property("length"), ":")
            self.app.processEvents()
            self.assertEqual(area.property("text"), "Hello " + OBJECT)
            self.assertEqual(self.image_at(6).width(), 22)
            area.insert(7, ":+1:")
            self.app.processEvents()
            self.assertEqual(self.editor.message(), "Hello :wave::+1:")
            area.remove(6, 7)
            self.assertEqual(self.editor.message(), "Hello :+1:")
            area.undo()
            self.app.processEvents()
            self.assertEqual(self.editor.message(), "Hello :wave::+1:")
        finally:
            engine.deleteLater()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)
        self.editor.schedule()
        self.assertEqual(self.editor.message(), "")
