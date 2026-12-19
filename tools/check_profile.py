#!/usr/bin/env python3
"""Exercise own profile as plugin, presence and banner data arrive independently."""

import base64
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from PySide6.QtCore import QObject, Qt, QTimer, qInstallMessageHandler
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_banner import GIF, VERSION

from matty.__main__ import main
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
                    assert win.findChild(QObject, "profileBanner").property("ready")

                    QTest.keyClick(win, Qt.Key_Escape)
                    QTest.qWait(360)
                    assert not sheet.property("visible"), (qml("ui.popupFocused"), win.activeFocusItem())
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
