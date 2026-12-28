#!/usr/bin/env python3
"""Exercise the actual Qt Quick timeline with delayed, variable-height local posts."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import (
    QBuffer,
    QCoreApplication,
    QEvent,
    QIODevice,
    QObject,
    QPoint,
    QPointF,
    Qt,
    QTimer,
)
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import main
from matty.media import image_source

original = QApplication.exec
errors = []
tv = "--bigscreen" in sys.argv


def post(channel, index, root=""):
    return dict(
        id=channel + str(index),
        channel_id=channel,
        user_id="finn" if index % 2 else "mara",
        create_at=1700000000000 + index * 60000,
        root_id=root,
        message=f"{index} · "
        + ("A varied group of messages with wrapping and emoji :wave: " * (1 + index % 4)),
    )


def run(*_):
    window = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))
    timeline = window.findChild(QObject, "timeline")
    client = QQmlEngine.contextForObject(window).contextProperty("client")

    def qml(code, root=window):
        expr = QQmlExpression(QQmlEngine.contextForObject(root), root, code)
        value, undefined = expr.evaluate()
        if expr.hasError():
            raise AssertionError(expr.error().toString())
        return value

    def snapshot():
        return json.loads(
            qml(
                """JSON.stringify({
          count: count, index: currentIndex,
          last: itemAtIndex(count-1)?.modelData?.id,
          bottom: itemAtIndex(count-1) ? itemAtIndex(count-1).y+itemAtIndex(count-1).height-contentY-height : null,
          top: itemAt(2,contentY+1)?.modelData?.id || "",
          dy: contentY-(itemAt(2,contentY+1)?.y||0),
          atEnd:atYEnd, height:height,total:contentHeight, offset:contentY-originY
        })""",
                timeline,
            )
        )

    def latest(label):
        QTest.qWait(260)
        state = snapshot()
        assert state.get("last") == client.posts[-1]["id"], (label, state)
        assert state["bottom"] is not None and abs(state["bottom"]) < 2, (label, state)
        assert client.atEnd and qml("chat.scrollOffset") < 20, (label, state, qml("chat.scrollOffset"))
        assert not tv or state["index"] == len(client.posts) - 1, (label, state)
        assert qml("chat.unread") == 0
        print("PASS", label, flush=True)

    def history():
        qml("positionViewAtIndex(19,ListView.Beginning); contentY+=8", timeline)
        qml("chat.keepPlace()")
        QTest.qWait(170)
        anchor = snapshot()
        assert anchor["top"] and not client.atEnd, anchor
        return anchor

    def same(label, anchor):
        QTest.qWait(200)
        current = snapshot()
        assert current["top"] == anchor["top"] and abs(current["dy"] - anchor["dy"]) < 2, (
            label,
            anchor,
            current,
        )
        assert not client.atEnd, (label, current)
        print("PASS", label, flush=True)

    def replace(posts):
        client.raw = {p["id"]: p for p in posts}
        client._render()

    def direction(arrow):
        assert window.findChild(QObject, "scrollDirection") is None
        assert qml("motion.direction", timeline) == (-1 if arrow == "↑" else 1)

    def tall_post():
        # Simulate a media preview expanding after its initial layout. Sample
        # scene positions, since Qt can shift contentY when wrapped rows load.
        qml("itemAtIndex(count-2).height=height*2.35", timeline)
        latest("oversized preview at end")
        QTest.keyClick(window, Qt.Key_Up)
        QTest.qWait(230)
        assert qml(
            "currentIndex===count-2 && Math.abs(currentItem.y+currentItem.height-contentY-height)<2",
            timeline,
        ), snapshot()
        direction("↑")

        def position():
            return qml("currentItem.y-contentY", timeline)

        positions = [position()]
        QTest.keyClick(window, Qt.Key_Up)
        for _ in range(14):
            QTest.qWait(16)
            positions.append(position())
        assert all(b >= a - 1 for a, b in zip(positions, positions[1:])), positions
        assert timeline.height() * 0.5 < positions[-1] - positions[0] < timeline.height(), positions
        if qml("K.Units.shortDuration", timeline) > 0:
            assert len(set(positions)) >= 3, positions
        QTest.keyClick(window, Qt.Key_Up)
        QTest.qWait(230)
        assert abs(position()) < 2, snapshot()
        QTest.keyClick(window, Qt.Key_Down)
        QTest.qWait(230)
        direction("↓")
        assert position() < -timeline.height() * 0.5 and snapshot()["index"] == len(client.posts) - 2
        # Restore implicit sizing before ListView recycles this delegate.
        qml("currentItem.height=undefined", timeline)
        QTest.keyClick(window, Qt.Key_End)
        latest("smooth bidirectional traversal of a tall preview")

    def late_photo():
        # A compact server placeholder becomes a portrait photo between the
        # top edge and the selected post. Check the actual displayed position,
        # including the first frame after layout and the subsequent page prepend.
        def entry(i):
            item = post("lounge", i)
            item["message"] = f"Post {i}"
            if i % 2 == 0:
                photo = dict(id=f"img{i}", name="pic.png", mime_type="image/png", width=1000, height=100)
                item["metadata"] = {"files": [photo]}
            return item

        media = QQmlEngine.contextForObject(window).contextProperty("media")
        replace([entry(i) for i in range(50, 150)])
        # A software renderer may spend the first event-loop turn building
        # the delegates. Let the queued positioning pass run after that turn.
        QTest.qWait(20)
        latest("100 posts with photo placeholders")
        for _ in range(8):
            QTest.keyClick(window, Qt.Key_Up)
            QTest.qWait(55)
        QTest.qWait(270)
        assert qml("currentItem.modelData.id", timeline) == "lounge141"
        image = QImage(180, 420, QImage.Format_RGB32)
        image.fill(Qt.blue)
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        assert image.save(buffer, "PNG")
        key = "files/img140/preview"
        height = "itemAtIndex(currentIndex-1).height"
        start = qml(height, timeline)
        point = "currentItem.mapToItem(messages,0,0).y"
        positions = [qml(point, timeline)]

        def sample():
            positions.append(qml(point, timeline))

        window.afterAnimating.connect(sample)
        try:
            media.ready.emit(key, media._remember(key, image_source(bytes(buffer.data()))))
            for _ in range(80):
                QTest.qWait(20)
                if qml(height, timeline) > start + 100:
                    break
            QTest.qWait(160)
            assert qml(height, timeline) > start + 100, snapshot()
            sample()
            replace([entry(i) for i in range(150)])
            QTest.qWait(220)
            sample()
        finally:
            window.afterAnimating.disconnect(sample)
        assert qml("currentItem.modelData.id", timeline) == "lounge141"
        assert max(positions) - min(positions) < 2, positions
        assert not client.atEnd and qml("motion.shift===0", timeline)
        print("PASS selected post stayed still through portrait decode and history prepend", flush=True)
        QTest.keyClick(window, Qt.Key_End)
        latest("return from late media")

    def held_return():
        # Mix cached and newly created delegate types. Prepend history in
        # the middle of a repeat burst, before Qt presents its next frame.
        def mixed(i):
            item = post("lounge", i)
            if i % 5 == 0:
                photo = dict(id=f"pic{i}", name="pic.png", mime_type="image/png", width=500, height=230)
                item["metadata"] = {"files": [photo]}
                item["message"] = "Picture"
            elif i % 5 == 1:
                item["message"] = ":heart:"
            elif i % 5 == 2:
                item["message"] = "Short example\n```python\nhello()\n```"
            return item

        def repeat(key):
            QCoreApplication.sendEvent(window, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, "", True))

        replace([mixed(i) for i in range(24, 84)])
        latest("mixed history for held keys")
        QTest.keyPress(window, Qt.Key_Up)
        for i in range(54):
            repeat(Qt.Key_Up)
            if i % 4 == 0:
                QTest.qWait(9)
        QTest.keyRelease(window, Qt.Key_Up)
        QTest.qWait(240)
        assert qml("currentItem.modelData.id", timeline) == "lounge28", snapshot()
        QTest.keyPress(window, Qt.Key_Down)
        for i in range(68):
            if i == 1:
                replace([mixed(n) for n in range(84)])
            elif i == 36:
                client.updatePost(mixed(84))
            repeat(Qt.Key_Down)
            if i == 1:
                assert qml("currentItem.modelData.id", timeline) == "lounge31", snapshot()
            if i % 3 == 2:
                QTest.qWait(9)
        QTest.keyRelease(window, Qt.Key_Down)
        latest("held Down across a history page, live arrival and repeated keys at the end")
        assert qml("chat.onTimeline"), window.activeFocusItem()
        QTest.keyClick(window, Qt.Key_Down)
        assert window.activeFocusItem().objectName() == "composer"

    def execute():
        try:
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.resize(1170, 680)
            window.requestActivate()
            QTest.qWait(200)
            for name in ("lounge", "gaming", "music"):
                client._demoPosts[name] = [post(name, i) for i in range(84)]
            client.selectChannel("lounge")
            latest("opening a long channel")
            point = timeline.mapToScene(QPointF(30, 120))
            QTest.wheelEvent(window, point, QPoint(0, 960))
            # Let the real wheel animation finish even when software rendering
            # variable-height delegates takes more than one frame.
            for _ in range(60):
                QTest.qWait(50)
                if (
                    not timeline.property("moving")
                    and not qml("motion.running", timeline)
                    and not client.atEnd
                ):
                    break
            QTest.qWait(100)
            wheel = snapshot()
            assert not client.atEnd and qml("chat.scrollOffset") >= 20, (
                wheel,
                client.atEnd,
                qml("chat.scrollOffset"),
                timeline.property("moving"),
            )
            direction("↑")
            client.updatePost(post("lounge", 84))
            same("mouse wheel reading position", wheel)
            client.selectChannel("gaming")
            # The desktop scrolls the next chat in, see tests/test_scrolling.py.
            if tv and qml("K.Units.shortDuration>0 && K.Units.longDuration>0", timeline):
                assert qml("chatMotion.running"), "channel did not animate"
            latest("switch from older messages")
            # A headless software renderer may not present a frame until
            # after a large channel's initial layout. Allow that frame to run.
            for _ in range(24):
                if not qml("chatMotion.running"):
                    break
                QTest.qWait(20)
            assert qml("!chatMotion.running && chatMotion.x===0"), qml(
                "JSON.stringify([chatMotion.running,chatMotion.x,chatMotion.scene])"
            )
            assert qml("cacheBuffer>0 && reuseItems", timeline)
            QTest.wheelEvent(window, point, QPoint(0, 960))
            QTest.qWait(20)
            client.selectChannel("lounge")
            latest("switch during a wheel scroll")
            history()
            client.selectChannel("lounge")
            client.selectChannel("gaming")
            client.selectChannel("music")
            latest("rapid switches")
            history()
            with patch.object(client, "load"):
                client.selectChannel("lounge")
            QTest.qWait(110)
            assert not client.posts
            replace([post("lounge", i) for i in range(54)])
            latest("delayed first page")
            replace([post("lounge", i) for i in range(10, 64)])
            latest("same-size cache refresh")
            qml("itemAtIndex(count-1).height+=650", timeline)
            latest("late media layout")
            qml("itemAtIndex(count-1).height=undefined", timeline)
            window.resize(970, 580)
            latest("reflow after resize")
            anchor = history()
            replace([post("lounge", i) for i in range(11, 65)])
            same("same-size refresh while reading", anchor)
            client.updatePost(post("lounge", 65))
            same("incoming post while reading", anchor)
            assert qml("chat.unread") == 1
            replace([post("lounge", i) for i in range(0, 66)])
            same("older page prepended", anchor)
            button = window.findChild(QObject, "jumpToPresent")
            assert button.property("visible")
            button.click()
            latest("jump to present")
            client.updatePost(post("lounge", 66))
            latest("incoming post at end")
            history()
            own = post("lounge", 67)
            own["user_id"] = client.myId
            client.updatePost(own)
            latest("own post")
            root = "lounge10"
            client._demoPosts["lounge"] += [post("lounge", i, root) for i in range(100, 160)]
            client.thread(root)
            latest("open thread")
            client.updatePost(post("lounge", 160, root))
            latest("thread reply at end")
            anchor = history()
            client.updatePost(post("lounge", 161, root))
            same("thread reply while reading", anchor)
            client.thread("")
            latest("return from thread")
            client._results = [dict(id="lounge122", channel_id="lounge", root_id=root)]
            client.result("search", "lounge122")
            QTest.qWait(350)
            assert qml("chat.linkedPost") == "lounge122", snapshot()
            assert qml("currentItem?.modelData.id", timeline) == "lounge122", snapshot()
            assert snapshot()["top"] == "lounge122", snapshot()
            assert not client.atEnd
            client.thread("")
            latest("linked reply and return to newest messages")
            if tv:
                tall_post()
                newest = len(client.posts) - 1
                for step in range(6):
                    QTest.keyClick(window, Qt.Key_Up)
                    if step == 4:
                        # The next key must still be relative to the selected
                        # row, even before a layout pass after a live arrival.
                        selected = qml("currentItem.modelData.id", timeline)
                        incoming = post("lounge", 162)
                        client.updatePost(incoming)
                        client.updatePost(dict(incoming, message="Changed while scrolling", edit_at=1))
                        assert qml("currentItem.modelData.id", timeline) == selected, snapshot()
                        assert qml("chat.onTimeline")
                    QTest.qWait(45)
                for _ in range(2):
                    QTest.keyClick(window, Qt.Key_Down)
                    QTest.qWait(35)
                QTest.qWait(200)
                direction("↓")
                assert snapshot()["index"] == newest - 4, snapshot()
                assert qml(
                    "currentItem.y>=contentY-1 && currentItem.y+currentItem.height<=contentY+height+1",
                    timeline,
                ), snapshot()
                assert not client.atEnd, snapshot()
                print("PASS remote reversal during arrival and edit", flush=True)
                anchor = snapshot()
                client.updatePost(post("lounge", 163))
                same("remote reading position", anchor)
                assert snapshot()["index"] == anchor["index"], snapshot()
                QTest.keyClick(window, Qt.Key_End)
                latest("remote return to latest")
                late_photo()
                held_return()
        except Exception as exc:
            import traceback

            traceback.print_exc()
            errors.append(exc)
        finally:
            client.disconnectServer()
            QTest.qWait(240)
            QApplication.quit()

    QTimer.singleShot(280, execute)
    return original()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ["XDG_CACHE_HOME"] = os.environ["XDG_CONFIG_HOME"] = temp
        QApplication.exec = run
        sys.argv[1:] = ["--demo", "--bigscreen" if tv else "--desktop"]
        sys.exit(main() or int(bool(errors)))
