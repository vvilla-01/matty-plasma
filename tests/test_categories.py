"""Category permissions, concurrent snapshots, authenticated writes and the remote path."""

import os
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.categories import change, parse
from matty.config import Config
from matty.conversations import grouped_channels

if __package__:
    from . import test_session as fixture
else:
    import test_session as fixture

PATH = "/users/iris/teams/dev/channels/categories"


def snapshot():
    return dict(
        order=["custom", "channels_iris_dev", "dm"],
        categories=[
            dict(
                id="channels_iris_dev",
                type="channels",
                user_id="iris",
                team_id="dev",
                display_name="Channels",
                sort_order=10,
                channel_ids=["town", "hidden"],
            ),
            dict(
                id="custom",
                type="custom",
                user_id="iris",
                team_id="dev",
                muted=True,
                display_name="Games",
                sort_order=5,
                channel_ids=None,
            ),
            dict(
                id="dm",
                type="direct_messages",
                user_id="iris",
                team_id="dev",
                display_name="Direct messages",
                channel_ids=["direct"],
            ),
        ],
    )


class CategoryRules(unittest.TestCase):
    def test_require_complete_scoped_snapshot(self):
        for bad in (
            dict(id="../etc"),
            dict(id="order"),
            dict(team_id="wrong"),
            dict(user_id="other"),
            dict(channel_ids=[None]),
            dict(channel_ids="town"),
            dict(type="bogus"),
        ):
            data = snapshot()
            data["categories"][1].update(bad)
            self.assertEqual(parse(data, "iris", "dev"), [])
        data = snapshot()
        self.assertEqual(parse(data, "iris", "dev")[0]["channel_ids"], [])
        data["order"].pop()
        self.assertEqual(parse(data, "iris", "dev"), [])

    def test_reject_built_in_changes_duplicates_untrusted_paths_and_managed(self):
        groups = parse(snapshot(), "iris", "dev")
        for key, action, value in (
            ("dm", "delete", ""),
            ("dm", "rename", "Other"),
            ("custom", "sort", "random"),
            ("../etc", "delete", ""),
            ("", "create", "  "),
            ("", "create", "games"),
            ("", "create", "z" * 65),
            ("custom", "move", "notjoined"),
            ("dm", "move", "town"),
            ("channels_iris_dev", "move", "direct"),
        ):
            with self.assertRaises(ValueError):
                change(groups, key, action, value, fixture.CHANNELS)
        groups[1]["type"] = "managed"
        with self.assertRaises(ValueError):
            change(groups, "custom", "move", "town", fixture.CHANNELS)
        with self.assertRaises(ValueError):
            change(groups, "channels_iris_dev", "delete", "", fixture.CHANNELS)

    def test_custom_dm_and_implicit_membership_display_once(self):
        groups = parse(snapshot(), "iris", "dev")
        groups[-1]["channel_ids"] = []
        method, suffix, body, updated = change(groups, "custom", "move", "direct", fixture.CHANNELS)
        self.assertEqual((method, suffix, len(body)), ("PUT", "", 1))
        rows = grouped_channels(fixture.CHANNELS, updated, {}, "")
        self.assertEqual(
            [r.get("id") or r["category"] for r in rows], ["custom", "direct", "channels_iris_dev", "town"]
        )
        self.assertTrue(rows[1]["grouped"])
        _, _, _, updated = change(updated, "custom", "delete", "", fixture.CHANNELS)
        rows = grouped_channels(fixture.CHANNELS, updated, {}, "")
        self.assertEqual([r.get("id") or r["category"] for r in rows], ["channels_iris_dev", "town"])

    def test_inbox_stays_separate_during_refresh_and_while_reading_a_dm(self):
        channels = fixture.CHANNELS + [dict(id="group", type="G", unread=True)]
        for groups in ([], parse(snapshot(), "iris", "dev")):
            rows = grouped_channels(channels, groups, {}, "direct")
            self.assertEqual([r["id"] for r in rows if r.get("id")], ["town"])
            self.assertFalse(any(r.get("kind") == "direct_messages" for r in rows))


class CategoryServer(unittest.TestCase):
    make_client = fixture.SessionTests.make_client
    until = fixture.SessionTests.until
    tearDown = fixture.SessionTests.tearDown

    @classmethod
    def setUpClass(cls):
        fixture.SessionTests.setUpClass()
        cls.app = QApplication.instance()

    def setUp(self):
        fixture.SessionTests.setUp(self)
        self.data = snapshot()
        self.server.overrides["GET", PATH] = (200, self.data)
        fixture.SessionTests.login(self)
        self.editor = self.client.categoryEditor
        self.server.calls.clear()

    def test_create_rename_move_order_sort_collapse_and_delete(self):
        dispatch = self.server._dispatch

        def commit(method, path, body, headers):
            if not path.startswith(PATH) or method == "GET":
                return dispatch(method, path, body, headers)
            rows = {r["id"]: r for r in self.data["categories"]}
            result = body
            if method == "POST":
                result = rows["watch"] = dict(body, id="watch")
                self.data["order"].append("watch")
            elif method == "DELETE":
                del rows["watch"]
                self.data["order"].remove("watch")
                result = {"status": "OK"}
            elif path == PATH + "/order":
                self.data["order"] = body
            elif path == PATH:
                rows.update({g["id"]: g for g in body})
            else:
                rows[body["id"]] = body
            self.data["categories"] = list(rows.values())
            return 200, result

        with patch.object(self.server, "_dispatch", commit):

            def send(key, action, value, method, suffix):
                self.server.calls.clear()
                self.editor.edit(key, action, value)
                self.editor.edit(key, action, value)
                self.until(lambda: not self.editor.busy and not self.client.api.replies)
                self.assertEqual(self.editor.error, "")
                self.assertEqual(
                    [call[:2] for call in self.server.calls],
                    [("GET", PATH), (method, PATH + suffix), ("GET", PATH)],
                )
                for _, _, _, headers in self.server.calls:
                    self.assertEqual(headers["authorization"], "Bearer " + self.server.token)
                return self.server.calls[1][2]

            new = send("", "create", "Watch", "POST", "")
            self.assertEqual((new["type"], new["user_id"], new["team_id"]), ("custom", "iris", "dev"))
            self.assertEqual(send("watch", "rename", "Movies", "PUT", "/watch")["display_name"], "Movies")
            moved = send("watch", "move", "town", "PUT", "")
            self.assertEqual([r["channel_ids"] for r in moved], [["hidden"], ["town"]])
            self.assertEqual(self.editor.owner("town"), "watch")
            self.assertEqual(
                send("watch", "up", "", "PUT", "/order"), ["custom", "channels_iris_dev", "watch", "dm"]
            )
            self.assertEqual(send("watch", "sort", "alpha", "PUT", "/watch")["sorting"], "alpha")
            self.client.foldCategory("watch")
            self.assertTrue(send("watch", "collapse", "", "PUT", "/watch")["collapsed"])
            self.assertNotIn("watch", self.client._folds["dev"])
            send("watch", "delete", "", "DELETE", "/watch")
            self.assertEqual(self.editor.owner("town"), "channels_iris_dev")
            self.assertEqual(self.client.channelId, "town")

    def test_concurrent_change_and_permission_failure(self):
        self.data["categories"][1]["display_name"] = "Changed elsewhere"
        self.editor.edit("custom", "delete", "")
        self.until(lambda: not self.editor.busy)
        self.assertEqual([c[0] for c in self.server.calls], ["GET"])
        self.assertIn("changed", self.editor.error)
        self.server.overrides["PUT", PATH + "/custom"] = (403, {"message": "Forbidden"})
        self.editor.edit("custom", "rename", "Local")
        self.until(lambda: not self.editor.busy)
        self.assertTrue(self.editor.error)
        self.assertEqual(self.editor.rows()[0]["display_name"], "Changed elsewhere")
        self.assertTrue(self.server.calls[-1][2]["muted"])

    def test_category_event_avoids_team_refresh_and_late_draft_is_discarded(self):
        self.data["categories"][1]["display_name"] = "Updated"
        self.server.broadcast("sidebar_category_updated")
        self.until(lambda: self.editor.rows()[0]["display_name"] == "Updated")
        self.assertEqual([r[1] for r in self.server.calls], [PATH])
        with patch.object(self.client, "req") as send:
            self.editor.edit("custom", "delete", "")
            late = send.call_args.args[2]
            self.client.selectTeam("dev")
            send.reset_mock()
            late(self.data, "")
            send.assert_not_called()
            self.assertEqual(self.editor.rows(), [])


class CategoryUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        path = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=path, XDG_CACHE_HOME=path, HOME=path))

    def test_tv_create_move_and_cancel_first_delete(self):
        def probe(win, client):
            client.demo()
            win.showNormal()
            win.resize(960, 540)
            win.requestActivate()
            QTest.qWait(240)
            expr = QQmlExpression(QQmlEngine.contextForObject(win), win, "ui.openChannels()")
            expr.evaluate()
            self.assertFalse(expr.hasError())
            QTest.qWait(200)

            def press(*keys):
                for key in keys:
                    QTest.keyClick(win, key)
                    QTest.qWait(100)
                return win.activeFocusItem().objectName()

            menu, ok, down, up, back = Qt.Key_Menu, Qt.Key_Select, Qt.Key_Down, Qt.Key_Up, Qt.Key_Back
            self.assertEqual(press(menu, down, ok, ok), "categoryName")
            self.assertFalse(win.activeFocusItem().flags() & QQuickItem.Flag.ItemAcceptsInputMethod)
            self.assertEqual(press(Qt.Key_4, Qt.Key_6, Qt.Key_6, Qt.Key_3), "categoryName")
            self.assertEqual(win.activeFocusItem().property("text"), "good")
            win.activeFocusItem().setProperty("text", "Watch parties")
            self.assertEqual(press(down, ok), "channel-lounge")
            key = client.categoryEditor.rows()[-1]["id"]
            self.assertEqual(press(menu, down, ok), "channel-lounge")
            self.assertEqual(client.categoryEditor.owner("lounge"), key)
            self.assertEqual(press(up, menu, *([down] * 5), ok), "categoryAction-cancel-")
            self.assertEqual(press(back, back), "category-" + key)
            self.assertEqual(client.categoryEditor.owner("lounge"), key)
            self.assertEqual(press(menu, *([down] * 5), ok, down, ok), "channel-lounge")
            self.assertEqual(client.categoryEditor.owner("lounge"), "channels")
            press(menu)
            client.selectTeam("lab")
            QTest.qWait(160)
            self.assertFalse(win.findChild(QObject, "categorySheet").property("visible"))

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_desktop_toolbar_sort_and_close(self):
        def probe(win, client):
            client.demo()
            client.selectTeam("lab")
            win.showNormal()
            win.resize(1120, 700)
            win.requestActivate()
            QTest.qWait(240)
            for name in ("workspaceMenu", "openCategories"):
                button = win.findChild(QObject, name)
                pos = button.mapToScene(button.boundingRect().center())
                QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, QPoint(round(pos.x()), round(pos.y())))
                QTest.qWait(220)
            self.assertEqual(win.activeFocusItem().objectName(), "categoryAction-create-")
            for key in (
                Qt.Key_Down,
                Qt.Key_Return,
                Qt.Key_Down,
                Qt.Key_Down,
                Qt.Key_Return,
                Qt.Key_Down,
                Qt.Key_Return,
            ):
                QTest.keyClick(win, key)
                QTest.qWait(70)
            self.assertEqual(client.categoryEditor.rows()[0]["sorting"], "alpha")
            self.assertEqual(client.sidebarRows[1]["id"], "design")
            self.assertFalse(win.findChild(QObject, "categorySheet").property("visible"))

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)
