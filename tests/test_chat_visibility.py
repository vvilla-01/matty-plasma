"""Verify read receipts against a loopback server with the real Bigscreen UI."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import Qt, QTimer
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.config import Config

if __package__:
    from . import test_session as fixture
else:
    import test_session as fixture


class ChatVisibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_receipts_require_uncovered_chat_following_the_latest_post(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp))
        server = fixture.Mattermost()
        self.addCleanup(server.close)
        for uid in ("otto", "iris"):
            server.overrides["GET", f"/users/{uid}/image"] = (404, {})
        receipt = ("POST", "/channels/members/me/view")
        server.overrides[receipt] = (200, {})
        for i in range(1, 25):
            server.messages[f"post{i}"] = dict(fixture.HELLO, id=f"post{i}", create_at=1000000 + i)
        cfg = Config()
        cfg.settings.update(
            remember=False, notifications=False, cache=False, keepOutbox=False, navigationSounds=False
        )

        def receipts():
            return sum(call[:2] == receipt for call in server.calls)

        def probe(win, client):
            def qml(code):
                expr = QQmlExpression(QQmlEngine.contextForObject(win), win, code)
                result = expr.evaluate()[0]
                self.assertFalse(expr.hasError(), expr.error().toString())
                return result

            def mention(index):
                post = dict(fixture.HELLO, id=f"mention{index}", create_at=1900000000000 + index)
                client.receive("posted", dict(post=post, mentions=["iris"], team_id="dev"))
                QTest.qWait(150)
                self.assertTrue(client.channel["unread"])
                self.assertEqual(client.channel["mentions"], 1)

            win.requestActivate()
            client.api.offline = False  # Only the loopback fixture is configured.
            opened = QSignalSpy(client.openChat)
            QTimer.singleShot(0, lambda: client.login(server.url, "token", "", server.token, ""))
            self.assertTrue(opened.wait(4000), client.error)
            QTest.qWait(350)
            self.assertTrue(qml("home.visible"))
            self.assertEqual(receipts(), 0)
            # Switching Home → guide or Home → plugin must not acknowledge
            # the hidden chat even for a single binding update.
            mention(0)
            for view in ("ui.openChannels()", "ui.showPlugin()"):
                qml(view)
                QTest.qWait(260)
                self.assertFalse(client.visibleChat)
                self.assertEqual(receipts(), 0)
                self.assertEqual(client.unreadMentions, 1)
                qml("ui.openHome()")
                QTest.qWait(230)
                self.assertTrue(qml("home.visible"))
                self.assertEqual(receipts(), 0)
                self.assertEqual(client.unreadMentions, 1)
            QTest.keyClick(win, Qt.Key_Return)
            QTest.qWait(350)
            self.assertTrue(qml("chat.onTimeline"))
            self.assertEqual(receipts(), 1)

            for index, action in enumerate(
                ("ui.settings()", "ui.profile(client.me)", "ui.search('search')"), 1
            ):
                qml(action)
                QTest.qWait(200)
                self.assertTrue(qml("chat.visible && ui.popupFocused"), action)
                profile = action == "ui.profile(client.me)"
                if profile:
                    # A queued focus request can run after the profile opens.
                    qml("chat.focusMessages()")
                self.assertFalse(client.visibleChat)
                mention(index)
                self.assertEqual(receipts(), index)
                if profile:
                    qml("extraUI.returnToChat()")
                else:
                    QTest.keyClick(win, Qt.Key_Back)
                QTest.qWait(350)
                self.assertTrue(client.visibleChat)
                self.assertEqual(receipts(), index + 1)
                self.assertFalse(client.channel["unread"])

            QTest.keyClick(win, Qt.Key_Up)
            QTest.qWait(250)
            self.assertFalse(client.atEnd)
            qml("ui.showPlugin()")
            QTest.qWait(100)
            self.assertFalse(client.visibleChat)
            mention(4)
            qml("ui.resumeChat()")
            QTest.qWait(300)
            self.assertTrue(client.visibleChat)
            self.assertFalse(client.atEnd)
            self.assertEqual(receipts(), 4)
            # The compact header exposes Unread without changing servers or
            # jumping to the unread post just by selecting the badge.
            QTest.keyClick(win, Qt.Key_F6)
            QTest.keyClick(win, Qt.Key_Left)
            self.assertEqual(qml("ui.activeFocusItem.objectName"), "chatServerAlerts")
            self.assertEqual(qml("ui.activeFocusItem.mentions"), 1)
            QTest.keyClick(win, Qt.Key_Return)
            QTest.qWait(250)
            self.assertTrue(qml("finder.visible && finder.unread"))
            QTest.keyClick(win, Qt.Key_Back)
            QTest.qWait(300)
            self.assertEqual(receipts(), 4)
            qml("chat.remoteRecent()")
            QTest.qWait(250)
            self.assertEqual(receipts(), 5)
            self.assertFalse(client.channel["unread"])

        self.assertEqual(_window(self.app, cfg, "Bigscreen", probe=probe), 0)
