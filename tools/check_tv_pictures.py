#!/usr/bin/env python3
"""Leave posts with pictures of many shapes with one press of a TV remote.

--shots FOLDER keeps a picture of the window for each of them.
"""

import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QT_FORCE_STDERR_LOGGING="1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from PySide6.QtCore import QBuffer, QIODevice, QObject, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_banner import GIF

from matty.__main__ import main
from matty.media import image_source

original = QApplication.exec
errors = []
shots = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else ""
GIF_URL = "https://media3.giphy.com/media/xyz/giphy.gif?cid=1"
WORDS = "A few words that take more than one line on the television once there are enough of them. "
FIRE = dict(user_id="mara", emoji_name="fire")
# Name, text, sizes of the pictures, reactions, whether everything has to fit.
POSTS = (
    ("wide", "Hi", [(1920, 1080)], [], True),
    ("square", "Hi", [(1000, 1000)], [], True),
    ("portrait", "Look at this", [(1080, 1920)], [FIRE], True),
    ("caption", WORDS * 2, [(900, 1200)], [FIRE], True),
    ("pair", "Two", [(900, 1200), (800, 1000)], [FIRE], True),
    ("gif", GIF_URL, [], [FIRE], True),
    ("album", "Six", [(900, 1200)] * 6, [], False),
    ("essay", WORDS * 14, [(1000, 1000)], [], False),
)


def picture(width, height):
    image = QImage(width // 2, height // 2, QImage.Format.Format_RGB32)
    colors = QLinearGradient(0, 0, width // 2, height // 2)
    colors.setColorAt(0, QColor("#27496d"))
    colors.setColorAt(1, QColor("#e8a87c"))
    painter = QPainter(image)
    painter.fillRect(QRect(0, 0, width, height), colors)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    return image_source(bytes(buffer.data()))


def run(*_):
    window = next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow))
    context = QQmlEngine.contextForObject(window)
    client, media = context.contextProperty("client"), context.contextProperty("media")
    timeline = window.findChild(QObject, "timeline")

    def qml(code):
        expression = QQmlExpression(QQmlEngine.contextForObject(timeline), timeline, code)
        value, _ = expression.evaluate()
        assert not expression.hasError(), expression.error().toString()
        return value

    def state():
        return json.loads(
            qml("""JSON.stringify({id: currentItem.modelData.id, height: currentItem.height,
                shrink: currentItem.shrink, top: currentItem.y-contentY, room: height})""")
        )

    def post(ident, text, index, files=(), reactions=()):
        files = [
            dict(id=f"{ident}{i}", name="pic.png", mime_type="image/png", width=w, height=h)
            for i, (w, h) in enumerate(files)
        ]
        return dict(
            id=ident,
            channel_id=client.channelId,
            user_id=("finn", "mara")[index % 2],
            create_at=int(time.time() * 1000) - (40 - index) * 60000,
            message=text,
            metadata=dict(files=files, reactions=[dict(r, post_id=ident) for r in reactions]),
        )

    def show():
        entries = [post("start", "Hello", 0)]
        for name, text, files, reactions, _ in POSTS:
            entries.append(post(name, text, len(entries), files, reactions))
            entries.append(post("after-" + name, "And then?", len(entries)))
        client.raw = {entry["id"]: entry for entry in entries}
        client._render()
        QTest.qWait(150)
        for name, _, files, _, _ in POSTS:
            for i, size in enumerate(files):
                key = f"files/{name}{i}/preview"
                media.ready.emit(key, media._remember(key, picture(*size)))
        QTest.qWait(400)

    def resize(width, height):
        window.setVisibility(QQuickWindow.Visibility.Windowed)
        window.resize(width, height)
        QTest.qWait(250)
        assert (window.width(), window.height()) == (width, height)

    def answer(method, path, callback, *args, **options):
        if "/image?" in path and "url=" in path:
            QTimer.singleShot(20, lambda: callback(GIF, "", 200, {}))

    def press_up():
        QTest.keyClick(window, Qt.Key.Key_Up)
        # A busy computer draws the glide late.
        still = 0
        for _ in range(100):
            before = qml("contentY")
            QTest.qWait(30)
            still = still + 1 if not qml("motion.running") and qml("contentY") == before else 0
            if still == 3:
                return
        raise AssertionError("The timeline does not come to rest")

    def browse(size):
        """Up from the newest post to the oldest. Returns each post when it was reached."""
        resize(*size)
        qml("chat.jump()")
        qml("chat.focusMessages()")
        QTest.qWait(250)
        seen, presses = {}, {}
        for _ in range(60):
            now = state()
            if now["id"] == "gif" and "gif" not in seen:
                # Its decoder is a process of its own.
                for _ in range(100):
                    if qml("currentItem.readyGifs.length"):
                        break
                    QTest.qWait(50)
                QTest.qWait(200)
                now = state()
            if now["id"] not in seen:
                seen[now["id"]] = now
                if shots and not now["id"].startswith(("after", "start")):
                    window.grabWindow().save(f"{shots}/{size[1]}-{now['id']}.png")
            if now["id"] == "start":
                break
            presses[now["id"]] = presses.get(now["id"], 0) + 1
            press_up()
        assert now["id"] == "start", (size, now)
        for name, *_, fits in POSTS:
            now = seen[name]
            if fits:
                assert presses[name] == 1 and now["height"] <= now["room"], (size, now, presses[name])
                assert -1 <= now["top"] and now["top"] + now["height"] <= now["room"] + 1, (size, now)
            else:
                assert now["height"] > now["room"] and now["shrink"] == 1, (size, now)
        return seen

    def execute():
        try:
            window.setVisibility(QQuickWindow.Visibility.Windowed)
            window.requestActivate()
            QTest.qWait(250)
            QTest.keyClick(window, Qt.Key.Key_Select)
            QTest.qWait(250)
            client.api.request = answer
            client._got_config({"HasImageProxy": "true"}, "")
            client.api.demo = client._demo = False
            client._site = client.api.base = "https://chat.example.org"
            client.config.settings["remoteGifs"] = True
            client._preferences()
            client._online = True
            client.changed.emit()
            show()
            for size in ((1920, 1080), (1280, 720), (3840, 2160)):
                seen = browse(size)
                shrunk = {name: round(now["shrink"], 2) for name, now in seen.items() if now["shrink"] < 1}
                assert "portrait" in shrunk and "wide" not in shrunk, shrunk
                print("PASS one press for each post", size, shrunk, flush=True)

            resize(1920, 1080)
            qml("chat.jump()")
            qml("chat.focusMessages()")
            QTest.qWait(250)
            for _ in range(60):
                if state()["id"] == "portrait":
                    break
                press_up()
            before = state()
            assert before["id"] == "portrait" and before["shrink"] < 1, before
            spare = before["room"] - qml("postRoom")
            assert abs(spare - qml("typingLine.implicitHeight+footer.spacing")) <= 1, (before, spare)
            qml("typingLine.visible=true")
            QTest.qWait(200)
            now = state()
            assert now["room"] < before["room"], (before, now)
            assert now["height"] == before["height"] <= now["room"], (before, now)
            qml("typingLine.visible=false")
            client._online = False
            client.changed.emit()
            qml("compose.forceActiveFocus()")
            qml("compose.text='one\\ntwo\\nthree\\nfour'")
            QTest.qWait(200)
            now = state()
            assert now["room"] < now["height"] == before["height"], (before, now)
            qml("chat.focusMessages()")
            QTest.qWait(200)
            assert state()["height"] == before["height"], (before, state())
            print("PASS pictures keep their size while someone writes and without a connection")
        except Exception as exc:
            traceback.print_exc()
            errors.append(exc)
        finally:
            QApplication.quit()

    QTimer.singleShot(280, execute)
    return original()


with tempfile.TemporaryDirectory() as temp:
    os.environ["XDG_CONFIG_HOME"] = temp
    QApplication.exec = run
    sys.argv[1:] = ["--demo", "--bigscreen"]
    result = main()
    sys.exit(result or int(bool(errors)))
