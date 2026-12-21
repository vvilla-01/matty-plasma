"""Offline v4 contract fixtures and D-pad checks for channel management."""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.channel_admin import ChannelAdmin, allowed
from matty.config import Config


class Workspace(QObject):
    navigation = Signal()
    sessionEnded = Signal()
    feedback = Signal(str)

    def __init__(self):
        super().__init__()
        self._active = object()
        self._signedIn = True
        self._gen = 7
        self._demo = self._template = self._channelBusy = False
        self._site = "https://local.invalid"
        self._myId, self._teamId, self._channelId = "me", "team", "room"
        self._channel = dict(id="room", team_id="team", type="O", name="original", display_name="Original")
        self._channels = [self._channel]
        self._rosters = {}
        self.req, self._loadMembers, self.inspectChannel, self._channel_removed = (
            Mock(),
            Mock(),
            Mock(),
            Mock(),
        )

    def _label_channels(self):
        self.navigation.emit()


class ChannelAdministration(unittest.TestCase):
    def setUp(self):
        self.client = Workspace()
        self.admin = ChannelAdmin(self.client)
        self.req = self.client.req

    def request(self, method, path, body=None):
        calls = self.req.call_args_list
        self.assertTrue(calls)
        args = calls.pop(0).args
        self.assertEqual((args[0], args[1], args[3] if len(args) > 3 else None), (method, path, body))
        return args[2]

    def grant(self, *permissions):
        self.admin.begin("room")
        self.request("GET", "/channels/room/members/me")(
            dict(user_id="me", channel_id="room", roles="custom"), ""
        )
        self.request("GET", "/teams/team/members/me")(
            dict(user_id="me", team_id="team", roles="team_user"), ""
        )
        self.request("GET", "/users/me")(dict(id="me", roles="system_user"), "")
        self.request("POST", "/roles/names", ["custom", "system_user", "team_user"])(
            [
                dict(name="custom", permissions=list(permissions)),
                dict(name="another_role", permissions=["delete_public_channel"]),
            ],
            "",
        )
        self.assertFalse(self.admin.pending)

    def test_scoped_permissions_and_archive(self):
        a = self.admin
        self.grant("manage_public_channel_members")
        a.apply("archive")
        a.apply("private")
        a.save("purpose", "Updates")
        self.assertEqual(self.req.call_args_list, [])
        self.grant("delete_public_channel")
        a.apply("archive")
        self.request("DELETE", "/channels/room")(None, "Denied", 403)
        self.assertEqual(a.message, "Denied")
        self.client._channel_removed.assert_not_called()
        a.apply("archive")
        self.request("DELETE", "/channels/room")({"status": "OK"}, "")
        self.client._channel_removed.assert_called_once_with("team", "room")

    def test_direct_group_and_default_channel(self):
        for kind in ("D", "G"):
            self.client._channel["type"] = kind
            self.admin.begin("room")
            self.assertEqual(self.admin.rights, {})
        self.req.assert_not_called()
        self.client._channel.update(type="O", name="town-square")
        rights = allowed(
            self.client._channel,
            {
                "delete_public_channel",
                "manage_public_channel_properties",
                "convert_public_channel_to_private",
            },
        )
        self.assertTrue(rights["edit"])
        for right in ("archive", "convert", "url"):
            self.assertFalse(rights[right])

    def test_permissions_are_discarded_if_context_changes(self):
        self.admin.begin("room")
        self.client._active = object()
        self.client.navigation.emit()
        for call in self.req.call_args_list[:]:
            call.args[2](
                {"user_id": "me", "team_id": "team", "channel_id": "room", "id": "me", "roles": "admin"}, ""
            )
        self.assertEqual(self.req.call_count, 3)
        self.assertEqual(self.admin.rights, {})
        self.admin.begin("room")
        self.req.call_args_list[-3].args[2](
            {"user_id": "wrong", "channel_id": "room", "roles": "admin"}, ""
        )
        self.assertFalse(self.admin.pending)
        self.assertTrue(self.admin.message)
        self.assertEqual(self.admin.rights, {})

    def test_scoped_edits_and_url_confirmation(self):
        a, c = self.admin, self.client
        self.grant("manage_public_channel_properties")
        for field, value in (
            ("display_name", " "),
            ("header", "a" * 1025),
            ("purpose", "p" * 251),
            ("type", "P"),
            ("name", "bad/name"),
            ("name", "town-square"),
            ("name", "original"),
        ):
            self.assertFalse(a.save(field, value))
        a.apply("url")
        self.assertEqual(self.req.call_args_list, [])
        c._channel["purpose"] = "A change from elsewhere"
        a.save("purpose", "Old edit")
        self.assertIn("changed", a.message)
        self.assertFalse(a.save("display_name", "  New title  "))
        self.request("PUT", "/channels/room/patch", {"display_name": "New title"})(
            dict(c._channel, display_name="New title"), ""
        )
        self.assertEqual(c._channel["display_name"], "New title")
        self.assertEqual(c._channel["name"], "original")
        self.assertTrue(a.save("name", "room-two"))
        self.assertEqual(self.req.call_args_list, [])
        a.apply("url")
        self.request("PUT", "/channels/room/patch", {"name": "room-two"})(
            dict(c._channel, name="room-two"), ""
        )
        self.assertEqual(c._channel["name"], "room-two")
        a.save("header", "new")
        late = self.request("PUT", "/channels/room/patch", {"header": "new"})
        c._gen += 1
        c.navigation.emit()
        late(dict(c._channel, header="new"), "")
        self.assertNotIn("header", c._channel)

    def test_private_public_permission_directions_and_mismatched_response(self):
        a, c = self.admin, self.client
        self.grant("convert_private_channel_to_public")
        a.apply("private")
        self.assertEqual(self.req.call_args_list, [])
        self.grant("convert_public_channel_to_private")
        a.apply("public")
        self.assertEqual(self.req.call_args_list, [])
        a.apply("private")
        self.request("PUT", "/channels/room/privacy", {"privacy": "P"})(
            dict(c._channel, type="P", team_id="other"), ""
        )
        self.assertEqual(c._channel["type"], "O")
        self.assertTrue(a.message)
        a.apply("private")
        self.request("PUT", "/channels/room/privacy", {"privacy": "P"})(dict(c._channel, type="P"), "")
        self.assertEqual(c._channel["type"], "P")
        self.assertEqual(a.rights, {})
        self.grant("convert_private_channel_to_public")
        a.apply("public")
        self.request("PUT", "/channels/room/privacy", {"privacy": "O"})(dict(c._channel, type="O"), "")
        self.assertEqual(c._channel["type"], "O")

    def test_member_selection_and_scheme_roles(self):
        a = self.admin
        self.grant("manage_public_channel_members", "manage_channel_roles")
        a.people(False, "", False)
        self.request("GET", "/users?in_channel=room&page=0&per_page=50")(
            [
                dict(id="me", username="me"),
                dict(id="other", username="Pat"),
                dict(id="../bad", username="bad"),
                dict(id="deleted", username="deleted", delete_at=123),
            ],
            "",
        )
        self.assertEqual(a.rows, [{"id": "other", "handle": "@Pat"}])
        a.select("me")
        a.apply("remove")
        self.assertEqual(self.req.call_args_list, [])
        for guest, admin in [(True, False), (False, False), (False, True)]:
            if not a.rows:
                a.people(False, "", False)
                self.request("GET", "/users?in_channel=room&page=0&per_page=50")(
                    [dict(id="other", username="Pat")], ""
                )
            a.select("other")
            self.request("GET", "/channels/room/members/other")(
                dict(
                    user_id="other",
                    channel_id="room",
                    scheme_user=not guest,
                    scheme_guest=guest,
                    scheme_admin=admin,
                ),
                "",
            )
            a.apply("demote" if admin else "promote")
            if guest:
                self.assertEqual(self.req.call_args_list, [])
                continue
            self.request(
                "PUT",
                "/channels/room/members/other/schemeRoles",
                {"scheme_guest": False, "scheme_user": True, "scheme_admin": not admin},
            )({"status": "OK"}, "")
        a.select("other")
        self.request("GET", "/channels/room/members/other")(dict(user_id="other", channel_id="room"), "")
        a.apply("remove")
        self.request("DELETE", "/channels/room/members/other")({"status": "OK"}, "")
        self.client._loadMembers.assert_called_with("room")
        self.assertEqual(a.target, {})

    def test_expired_search_and_add_only_from_current_results(self):
        a = self.admin
        self.grant("manage_public_channel_members")
        a.people(True, "", False)
        delayed = self.request("GET", "/users?in_team=team&not_in_channel=room&page=0&per_page=50")
        a.people(True, "anna", False)
        self.request(
            "POST", "/users/search", dict(term="anna", team_id="team", limit=50, not_in_channel_id="room")
        )([dict(id="anna", username="anna")], "")
        delayed([dict(id="other", username="other")], "")
        a.select("other")
        a.apply("add")
        self.assertEqual(self.req.call_args_list, [])
        a.select("anna")
        a.apply("add")
        a.apply("add")
        self.request("POST", "/channels/room/members", {"user_id": "anna"})(
            dict(channel_id="room", user_id="anna"), ""
        )
        self.assertEqual(self.req.call_args_list, [])
        self.client.inspectChannel.assert_called_once()


class ChannelAdminUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))

    def item(self, name):
        return self.win.findChild(QObject, name)

    def inspect(self, win, client):
        client.demo()
        self.win = win
        win.showNormal()
        win.resize(960, 540)
        win.requestActivate()
        QTest.qWait(240)
        details = self.item("channelInfo")
        expr = QQmlExpression(QQmlEngine.contextForObject(win), details, "this.inspect()")
        expr.evaluate()
        self.assertFalse(expr.hasError(), expr.error().toString())
        QTest.qWait(270)

    def press(self, *keys):
        for key in keys:
            QTest.keyClick(self.win, key)
            QTest.qWait(110 if key in (Qt.Key_Select, Qt.Key_Back) else 55)

    def test_remote_url_privacy_and_members(self):
        def probe(win, client):
            self.inspect(win, client)

            def focus(name):
                self.assertEqual(win.activeFocusItem().objectName(), name)

            down, up, right, left, ok, back = (
                Qt.Key_Down,
                Qt.Key_Up,
                Qt.Key_Right,
                Qt.Key_Left,
                Qt.Key_Select,
                Qt.Key_Back,
            )
            self.press(up, ok)
            focus("manage-display_name")
            self.assertGreater(
                self.item("channelAdmin").property("z"), self.item("channelInfo").property("z")
            )
            self.press(down, down, right, ok)
            focus("channelAdminEdit")
            self.item("channelAdminEdit").setProperty("text", "new-lounge")
            self.press(down, ok)
            focus("manageCancel")
            self.press(back)
            self.assertEqual(client.channel["name"], "lounge")
            self.press(ok, right, ok)
            self.assertEqual(client.channel["name"], "new-lounge")
            self.press(left, down, ok)
            focus("manageCancel")
            self.press(ok)
            self.assertEqual(client.channel["type"], "O")
            self.press(ok, right, ok)
            self.assertEqual(client.channel["type"], "P")
            focus("channelManage")
            self.press(ok, down, down, ok, down, ok)
            focus("manageBack")
            self.assertEqual(client.channelAdmin.target["id"], "finn")
            self.press(down, ok)
            focus("manageCancel")
            self.press(right, ok)
            self.assertEqual(client.channel["_demoAdmins"], ["finn"])
            self.press(ok, down, ok, down, down, ok)
            focus("manageCancel")
            self.press(right, ok)
            self.assertNotIn("finn", client._memberIds)
            self.press(up, right, ok, ok)
            focus("manageCancel")
            self.press(right, ok)
            self.assertIn("finn", client._memberIds)
            self.press(back, back)
            self.assertFalse(self.item("channelInfo").property("visible"))
            self.assertEqual(client.channelAdmin.rows, [])

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)

    def test_desktop_update_and_archive_cancel(self):
        def probe(win, client):
            self.inspect(win, client)

            def click(name):
                button = self.item(name)
                point = button.mapToScene(button.boundingRect().center())
                QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, point.toPoint())
                QTest.qWait(120)

            click("channelManage")
            click("manage-purpose")
            self.item("channelAdminEdit").setProperty("text", "Ask here")
            click("manageSave")
            self.assertEqual(client.channel["purpose"], "Ask here")
            click("manage-archive")
            self.assertTrue(self.item("manageCancel").hasActiveFocus())
            click("manageCancel")
            self.assertEqual(client.channelId, "lounge")
            click("manage-archive")
            click("manageAccept")
            self.assertNotEqual(client.channelId, "lounge")
            self.assertFalse(self.item("channelAdmin").property("visible"))
            self.assertFalse(self.item("channelInfo").property("visible"))

        self.assertEqual(_window(self.app, Config(), "Desktop", probe=probe), 0)
