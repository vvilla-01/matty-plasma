"""Reading up in history, including server replacements and real Qt Quick layout."""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.client import Client
from matty.config import Config
from matty.extras import Extras
from matty.network import Transport
from matty.plugin import Plugin
from matty.reading import ReadingPosition
from matty.voice import Voice


def post(n, **changes):
    return (
        dict(
            id=f"p{n}",
            channel_id="lounge",
            user_id="finn" if n % 2 else "mara",
            create_at=1700000000000 + n * 60000,
            root_id="p0" if n else "",
            message=f"Reply {n} " * (1 + n % 5),
        )
        | changes
    )


class ReadingTests(unittest.TestCase):
    def test_partial_read_rewind_delete_and_server_resync(self):
        state = ReadingPosition()
        rows = [post(0), post(1), post(2)]
        state.follow(rows)
        rows[1]["edit_at"] = post(30)["create_at"]
        rows += [
            post(3),
            post(4, user_id="leo"),
            post(5, type="system_join_channel"),
            post(6, delete_at=1),
            post(7),
            post(8),
        ]
        state.refresh(rows, "leo", "p0")
        self.assertEqual(state.below(rows, 7, "stale"), 3)
        self.assertEqual(state.below(rows, 3, "p3"), 2)
        self.assertEqual(state.below(rows, 1, "p1"), 2)
        rows = [p for p in rows if p["id"] not in {"p3", "p8"}]
        state.refresh(rows, "leo", "p0")
        self.assertEqual(state.below(rows, 1, "p1"), 1)
        rows.insert(3, post(3))
        state.refresh(rows, "leo", "p0")
        self.assertEqual(state.below(rows, 1, "p1"), 1)
        self.assertEqual(state.below(rows, 7, "p7"), 0)

    def test_pending_copy_uses_server_clock_and_matches_only_own_confirmation(self):
        state = ReadingPosition()
        state.follow([post(0), post(1), post(900, localOnly=True, user_id="leo")])
        rows = [post(0), post(1), post(2, pending_post_id="p900"), post(4)]
        state.refresh(rows, "leo", "p0")
        self.assertEqual(state.below(rows, 0, "p0"), 2)
        rows.insert(3, post(3, user_id="leo", pending_post_id="p900"))
        state.refresh(rows, "leo", "p0")
        self.assertEqual(state.below(rows, 0, "p0"), 1)
        rows.pop(3)
        state.refresh(rows, "leo", "p0")
        self.assertEqual(state.below(rows, 0, "p0"), 1)

    def test_channel_live_events_survive_reordering_without_counting_cached_rows(self):
        state = ReadingPosition()
        rows = [post(2), post(3)]
        state.follow(rows)
        rows += [post(4), post(5, type="system_header_change")]
        state.refresh(rows, "leo", "", "p5")
        self.assertEqual(state.below(rows, 0, "p2"), 0)
        rows.append(post(6))
        state.refresh(rows, "leo", "", "p6")
        rows.insert(0, post(1))
        state.refresh(rows, "leo", "")
        self.assertEqual(state.below(rows, 4, "p5"), 1)
        rows.pop()
        state.refresh(rows, "leo", "")
        self.assertEqual(state.below(rows, 0, "p1"), 0)

    def test_notice_advances_seen_time_without_counting_as_a_reply(self):
        state = ReadingPosition()
        rows = [post(0), post(1)]
        state.follow(rows)
        rows.append(post(3, type="system_join_channel"))
        state.refresh(rows, "leo", "p0")
        self.assertEqual(state.below(rows, 2, "p3"), 0)
        rows.insert(2, post(2))
        state.refresh(rows, "leo", "p0")
        self.assertEqual(state.below(rows, 0, "p0"), 0)


class ThreadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp))

    def client(self):
        api = Transport(offline=True)
        client = Client(Config(), api, Plugin(api), Voice(api), Extras(api))
        self.addCleanup(client.disconnectServer)
        client.demo()
        client._demoPosts["lounge"] = [post(0), post(1)]
        client.selectChannel("lounge")
        client.thread("p0")
        return client

    def test_pending_send_confirmation_does_not_jump_twice(self):
        c = self.client()
        sent = c.outbox.add("lounge", "p0", "leo", "my reply", [], 9999999999999)
        c._render()
        c.visibleState(True, False)
        arrivals = []
        c.newPost.connect(arrivals.append)
        c.updatePost(post(2, pending_post_id=sent.key, user_id="leo"))
        c.updatePost(post(3, user_id="leo", type="system_join_channel"))
        self.assertFalse(arrivals)
        c.updatePost(post(4, user_id="leo"))
        self.assertEqual(arrivals, [True])

    def test_read_requires_a_delivered_timestamp_and_failed_receipt_can_retry(self):
        c = self.client()
        c.window = Mock()
        c.window.isActive.return_value = True
        c._demo = False
        c._posts = [post(1, create_at=0), post(900, localOnly=True)]
        with patch.object(c, "req") as send:
            c.markViewed()
            send.assert_not_called()
            c._posts[0] = post(1)
            c.visibleState(True, False)
            send.assert_not_called()
            c.visibleState(True, True)
            self.assertTrue(send.call_args.args[1].endswith("/read/1700000060000"))
            send.call_args.args[2](None, "Offline")
            c.markViewed()
            c.markViewed()
            self.assertEqual(send.call_count, 2)

    def test_bigscreen_pill_counts_down_from_snapshot_and_follows_after_jump(self):
        def probe(window, client):
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1280, 720)
            window.requestActivate()
            client.demo()
            client._demoPosts["lounge"] = [post(i) for i in range(24)]
            client.selectChannel("lounge")
            client.thread("p0")
            QTest.qWait(240)
            timeline = window.findChild(QObject, "timeline")
            button = window.findChild(QObject, "jumpToPresent")

            def evaluate(item, code):
                expr = QQmlExpression(QQmlEngine.contextForObject(item), item, code)
                result, _ = expr.evaluate()
                self.assertFalse(expr.hasError(), expr.error().toString())
                return result

            def read_through(i):
                evaluate(timeline, f"positionViewAtIndex({i},ListView.End); forceLayout(); contentY-=4")
                evaluate(window, "chat.keepPlace()")
                QTest.qWait(80)

            read_through(12)
            self.assertFalse(client.atEnd)
            client.raw.update({f"p{i}": post(i) for i in range(24, 126)})
            client._render()
            QTest.qWait(240)
            self.assertEqual(evaluate(window, "chat.unread"), 102)
            self.assertEqual(button.property("text"), "99+ new replies")
            read_through(123)
            self.assertEqual(button.property("text"), "2 new replies")
            read_through(12)
            client.updatePost(post(125, delete_at=1))
            client.updatePost(post(126, type="system_join_channel"))
            QTest.qWait(200)
            self.assertEqual(button.property("text"), "1 new reply")
            button.click()
            QTest.qWait(150)
            self.assertTrue(client.atEnd)
            self.assertFalse(button.property("visible"))
            client.thread("")
            self.assertEqual(evaluate(window, "chat.unread"), 0)

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
