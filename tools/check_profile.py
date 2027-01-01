#!/usr/bin/env python3
"""Exercise personal and guest profiles, remote navigation and live updates."""

import base64
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from PySide6.QtCore import QEvent, QObject, QPointF, Qt, QTimer, qInstallMessageHandler
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_banner import GIF, VERSION

from matty.__main__ import main
from matty.looks import rank
from matty.plugin import _query

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.environ["QT_QPA_PLATFORM"] == "offscreen":
    os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ["QT_FORCE_STDERR_LOGGING"] = "1"

original = QApplication.exec
errors = []


def check_log(kind, context, description):
    if any(
        warning in description
        for warning in ("polish() loop", "called polish()", "Binding loop", "TypeError:", "ReferenceError:")
    ):
        errors.append(description)
        print(description, file=sys.stderr)


def settled(check, timeout=5):
    """Wait for a picture from the separate decoder."""
    until = time.monotonic() + timeout
    while not check():
        if time.monotonic() > until:
            return False
        QTest.qWait(20)
    return True


def run(*_):
    win = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))
    context = QQmlEngine.contextForObject(win)
    c = context.contextProperty("client")
    plugin = c.plugin

    def qml(code):
        e = QQmlExpression(context, win, code)
        value, undefined = e.evaluate()
        if e.hasError():
            raise AssertionError(e.error().toString())
        return value

    def focused(name, key=None):
        if key is not None:
            QTest.keyClick(win, key)
            QTest.qWait(40)
        item = win.activeFocusItem()
        assert item and item.objectName() == name, (name, item and item.objectName())
        assert item.isVisible() and item.isEnabled()
        assert item.property("mediaFace"), name
        if name != "profileClose":
            view = win.findChild(QObject, "profileSheet").property("contentItem")
            top = item.mapToItem(view, QPointF()).y()
            assert -2 <= top <= view.height() - item.height() + 2, (name, top, item.height(), view.height())
        return item

    def remote_ok():
        for edge in (QEvent.KeyPress, QEvent.KeyRelease):
            QApplication.sendEvent(win, QKeyEvent(edge, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0))
        QTest.qWait(300)

    def header(with_banner):
        card = win.findChild(QObject, "profileHeader")
        banner = win.findChild(QObject, "profileBanner")
        assert card.property("hasBanner") == with_banner
        assert banner.isVisible() == with_banner
        # Three wide by one high from edge to edge, with a picture or in the person's color.
        assert banner.width() == card.width() == win.findChild(QObject, "profileBody").width()
        assert abs(banner.height() - card.width() / 3) <= 1
        if with_banner:
            # The banner comes back from the separate picture process.
            assert settled(lambda: banner.property("ready"))
        band = win.findChild(QObject, "profileBand")
        view = win.findChild(QObject, "profileSheet").property("contentItem")
        if view.property("contentItem").property("contentY") < 1:
            assert band.isVisible() and band.size() == banner.size()

        def place(name):
            item = win.findChild(QObject, name)
            assert item.isVisible(), name
            point = item.mapToItem(card, QPointF())
            assert 0 <= point.x() <= card.width() - item.width() + 1, name
            return item, point.y()

        avatar, top = place("profileAvatar")
        assert top < banner.height() < top + avatar.height() <= card.height()
        # Who they are is read on the sheet itself, never on a picture.
        for name in ("profileName", "profileHandle", "profileClock"):
            if name == "profileClock" and not win.findChild(QObject, name).isVisible():
                continue
            assert place(name)[1] >= card.height() - 1, name
        if win.findChild(QObject, "profileStatusBubble").isVisible():
            bubble, top = place("profileStatusBubble")
            assert banner.height() <= top <= card.height() - bubble.height() + 1

    def opening_focus():
        # New details can arrive well after the initial selection. Keep the
        # user's current action and switch cleanly to the no-banner layout.
        uid = "mara"
        qml("ui.profile({id:'mara',username:'mara',first_name:'Mara',status:'online'})")
        QTest.qWait(350)
        assert win.activeFocusItem().objectName() == "profileMessage"
        header(False)
        if c.bigscreen:
            focused("profileMention", Qt.Key_Right)
        plugin._banners = {"people": {uid: {"v": VERSION, "type": "image/gif", "crop": [0, 0.2, 1, 0.34]}}}
        plugin._cache[_query("/banner", user=uid, v=VERSION)] = (
            "data:image/gif;base64," + base64.b64encode(GIF).decode()
        )
        plugin._notify()
        QTest.qWait(200)
        header(True)
        assert win.activeFocusItem().objectName() == ("profileMention" if c.bigscreen else "profileMessage")
        plugin._banners = {}
        plugin._notify()
        QTest.qWait(100)
        header(False)
        QTest.keyClick(win, Qt.Key_Escape)
        QTest.qWait(360)
        print("PASS — Message initially focused, late banner, identity under it and no-banner fallback")

    def own_actions():
        focused("profileClose")
        focused("changeProfilePicture", Qt.Key_Down)
        focused("profileBannerMenu", Qt.Key_Right)
        remote_ok()
        menu = win.findChild(QObject, "profileBannerActions")
        assert menu.property("visible")
        assert win.activeFocusItem().objectName() == "profileSetBanner"
        QTest.keyClick(win, Qt.Key_Down)
        assert win.activeFocusItem().objectName() == "profileAdjustBanner"
        QTest.keyClick(win, Qt.Key_Escape)
        QTest.qWait(300)
        assert not menu.property("visible")
        focused("profileBannerMenu")
        focused("profileStatus", Qt.Key_Down)
        focused("profileLevel", Qt.Key_Down)  # everybody's list gives it before the rank is read
        if win.findChild(QObject, "expandProfileBio").property("visible"):
            focused("expandProfileBio", Qt.Key_Down)
        focused("profilePresence", Qt.Key_Down)
        remote_ok()
        menu = win.findChild(QObject, "profilePresenceMenu")
        assert menu.property("visible") and menu.property("count") == 4
        QTest.keyClick(win, Qt.Key_Escape)
        QTest.qWait(300)
        assert not menu.property("visible")
        focused("profilePresence")
        focused("profileEdit", Qt.Key_Down)
        focused("profileLook", Qt.Key_Down)
        focused("profileAccounts", Qt.Key_Down)
        focused("profilePlugins", Qt.Key_Down)
        focused("profileAdmin", Qt.Key_Down)
        focused("profileAward-1", Qt.Key_Down)  # the column of the banner's button
        focused("profileAdmin", Qt.Key_Up)

    def guest_actions():
        # The services and the level, Message, Mention and Manage side by side,
        # the live card and two lines of awards.
        uid = "mara"
        plugin._snapshot["people"][uid] = {"live": "demo-stream"}
        plugin._snapshot["streams"] = [{"handle": "demo-stream", "source": "twitch", "twitchLogin": uid}]
        steam = {
            "inGame": True,
            "game": "Hades II",
            "url": "https://steamcommunity.com/profiles/12345678901234567",
        }
        plugin._accounts = {
            "steam": {"on": True},
            "twitch": {"on": True},
            "people": {uid: {"steam": steam, "twitch": {"login": uid}}},
        }
        rows = [{"title": "Champion", "kind": "months", "gold": [f"2026-{i:02}" for i in range(7, 0, -1)]}]
        rows.extend({"title": f"Achievement {i}", "rank": i} for i in range(1, 10))
        plugin._boards = {"people": {uid: {"rows": rows}}}
        plugin.cardsChanged.emit()
        qml("ui.profile({id:'mara',username:'mara',first_name:'Mara',status:'online'})")
        plugin._rank = {uid: rank({"level": 7, "levelXP": 125, "nextXP": 295, "rank": 4, "messages": 1})}
        plugin._people_updated()
        QTest.qWait(350)
        focused("profileMessage")
        focused("profileMention", Qt.Key_Right)
        focused("profileManage", Qt.Key_Right)
        focused("profileMention", Qt.Key_Left)
        focused("watchProfile", Qt.Key_Down)
        focused("profileMention", Qt.Key_Up)  # the column is kept past the short rows
        # The services and the level, on the line of the name.
        focused("profileLink-twitch", Qt.Key_Up)
        focused("profileLink-steam", Qt.Key_Left)
        focused("profileLink-twitch", Qt.Key_Right)
        focused("profileLevel", Qt.Key_Right)
        assert win.activeFocusItem().property("telling")
        focused("profileLink-twitch", Qt.Key_Left)
        focused("profileMention", Qt.Key_Down)
        focused("watchProfile", Qt.Key_Down)
        ranks = win.findChild(QObject, "profileRanks")
        words = win.findChild(QObject, "awardWords")
        across = ranks.property("across")
        assert 4 <= across < len(rows)

        def award(i, key):
            # The one the remote is on says what it is for, in view with it.
            item = focused(f"profileAward-{i}", key)
            assert ranks.property("current") == i
            view = win.findChild(QObject, "profileSheet").property("contentItem")
            top = words.mapToItem(view, QPointF()).y()
            assert top + words.height() <= view.height() + 2, (i, top, words.height(), view.height())
            return item

        award(1, Qt.Key_Down)  # from Mention, the second of its row
        award(0, Qt.Key_Left)
        award(0, Qt.Key_Left)
        focused("watchProfile", Qt.Key_Up)
        award(0, Qt.Key_Down)
        for i in range(1, across):
            award(i, Qt.Key_Right)
        award(across - 1, Qt.Key_Right)
        award(len(rows) - 1, Qt.Key_Down)
        focused("profileClose", Qt.Key_Down)
        award(len(rows) - 1, Qt.Key_Up)
        remote_ok()
        award(len(rows) - 1, None)
        plugin._boards = {}
        plugin._notify()
        QTest.qWait(150)
        focused("profileClose")
        remote_ok()
        assert not win.findChild(QObject, "profileSheet").property("visible")

    def execute():
        try:
            win.requestActivate()
            win.setVisibility(QQuickWindow.Windowed)
            QTest.qWait(170)
            with patch.object(c.api, "request"):
                c._demo = c.api.demo = False
                c._me["roles"] = "system_user system_admin"
                c._me["position"] = "A long title and a longer description. " * 6
                c.api.base = c._site = "https://example.invalid"
                c.api.token = "example"
                c.changed.emit()
                c.userData.emit()
                plugin._preview = False
                plugin._access.update(access="linked", configured=True, contract=4)
                uid = c.myId
                url = _query("/banner", user=uid, v=VERSION)
                gif = "data:image/gif;base64," + base64.b64encode(GIF).decode()
                for w, h in [(1130, 680), (770, 600), (1280, 720), (920, 590), (1310, 740)]:
                    win.resize(w, h)
                    QTest.qWait(40)
                    qml("ui.profile(client.me)")
                    QTest.qWait(160)
                    assert qml("extraUI.mine")
                    for n in range(12):
                        c.extras._set(
                            presence=("online", "dnd", "offline")[n % 3],
                            custom={"glyph": "✨", "text": "Local test " * n},
                        )
                        plugin._boards = {
                            "people": {
                                uid: {
                                    "rows": [
                                        {"title": "Top player", "board": "Season", "rank": i + 1}
                                        for i in range(n % 7)
                                    ]
                                }
                            }
                        }
                        plugin._snapshot["people"][uid] = {
                            "voice": "open",
                            "awards": [{"label": "Local test"}],
                        }
                        plugin._banners = (
                            {
                                "people": {
                                    uid: {"v": VERSION, "type": "image/gif", "crop": [0, 0.2, 1, 0.34]}
                                }
                            }
                            if n % 4
                            else {}
                        )
                        plugin._cache[url] = gif
                        plugin._notify()
                        QTest.qWait(32)
                    assert not win.grabWindow().isNull()
                    sheet = win.findChild(QObject, "profileSheet")
                    assert sheet is not None
                    assert sheet.property("visible")
                    assert sheet.property("height") <= win.height()
                    assert win.findChild(QObject, "profileRanks").property("text").count("Top player") == 4
                    header(True)
                    if c.bigscreen and w == 1310:
                        own_actions()

                    QTest.keyClick(win, Qt.Key_Escape)
                    QTest.qWait(360)
                    assert not sheet.property("visible"), (qml("ui.popupFocused"), win.activeFocusItem())
                opening_focus()
                if c.bigscreen:
                    guest_actions()
                    print(
                        "PASS — TV profile actions, HP MCE OK, preferred column and scrolling through awards"
                    )
                c.disconnectServer()
            assert not errors, "Qt reported a layout error"
            print(
                "PASS — own profile, changing status, animated banner, ranks, repeated resize and close",
                flush=True,
            )
        except Exception as exc:
            import traceback

            traceback.print_exc()
            errors.append(exc)
        finally:
            QApplication.quit()

    QTimer.singleShot(300, execute)
    return original()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = temp
        qInstallMessageHandler(check_log)
        QApplication.exec = run
        sys.argv[1:] = ["--demo"] + (["--bigscreen"] if "--bigscreen" in sys.argv else [])
        sys.exit(main() or int(bool(errors)))
