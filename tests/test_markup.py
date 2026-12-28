"""Names and titles are other people's text. None of it may act as markup or reach the network."""

import http.server
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QBuffer, QEventLoop, QTimer, QUrl
from PySide6.QtGui import QImage
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkRequest
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import matty
from matty.__main__ import _window
from matty.config import Config
from matty.network import Transport
from matty.offline import direct, keep_interface_offline
from matty.plugin import _image

QML = Path(matty.__file__).parent / "qml"
# These read their text as markup in the style of the desktop, whatever the theme. Some of them
# also do so for a label that is never seen, because Matty replaces their content.
CONTROLS = (
    "CheckBox|AdaptiveCheckBox|RadioButton|Switch|MenuItem|WorkspaceAction|SharedPostAction|ComboBox"
    "|ItemDelegate|CheckDelegate|RadioDelegate|SwitchDelegate|SwipeDelegate|MenuBarItem|TabButton|RoundButton"
    "|GroupBox|TextField|TextArea|SearchField"
)
LITERAL = re.compile(r'(?:qsTr\("[^"]*"\)|"[^"]*")\s*\}?')


def bodies(source, kinds="Label|Text"):
    for match in re.finditer(rf"\b(?:\w+\.)?({kinds}) \{{", source):
        end, depth = match.end(), 1
        while depth:
            depth += {"{": 1, "}": -1}.get(source[end], 0)
            end += 1
        yield match[1], source[: match.start()].count("\n") + 1, source[match.end() : end]


class Markup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))

    def spin(self, ms):
        # Unlike QTest.qWait this lets Qt's picture thread run.
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def serve(self):
        hits = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(404)
                self.end_headers()

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return hits, server.server_port

    def test_every_label_states_how_it_reads_text(self):
        unsure = []
        for path in sorted(QML.glob("*.qml")):
            for _, line, body in bodies(path.read_text()):
                text = re.search(r"\btext: ([^\n;]*)", body)
                fixed = text and LITERAL.fullmatch(text[1].strip())
                if "textFormat" not in body and not fixed:
                    unsure.append(f"{path.name}:{line}")
        self.assertEqual(unsure, [])

    def test_controls_get_no_markup_from_a_server(self):
        unsure = []
        for path in sorted(QML.glob("*.qml")):
            for kind, line, body in bodies(path.read_text(), CONTROLS):
                own, nested, depth = "", "", 0
                for character in body[:-1]:
                    depth += character == "{"
                    if depth:
                        nested += character
                    else:
                        own += character + ("ui.plain(" if "ui.plain(" in nested else "")
                        nested = ""
                    depth -= character == "}"
                for name, value in re.findall(
                    r"(?<![.\w])(text|title|model|placeholderText): ((?:[^\n;]|\n[ \t]*(?:[:?.+]|qsTr))*)",
                    own,
                ):
                    if "Text" in name + kind and name == "text":
                        continue  # What someone writes is never markup.
                    rest = re.sub(r'qsTr\("[^"]*"\)|"[^"]*"', "''", value)
                    rest = re.sub(r"[^?:]+\?", "", rest)  # What decides between fixed texts.
                    rest = re.sub(
                        r"\bhub\.words\b(\[choice\])?|\bboardKeys\.map\(.*", "", rest
                    )  # Fixed too.
                    if "ui.plain(" not in value and re.search(r"[A-Za-z]", rest):
                        unsure.append(f"{path.name}:{line} {value}")
        self.assertEqual(unsure, [])

    def test_interface_has_no_network(self):
        # Qt never proxies a loopback address, so ask for one that is not.
        # The failure must come from the proxy setting, before any lookup.
        keep_interface_offline()
        # The app has made its own manager by now. Two threads must not both make the first one.
        self.app.setProperty("network", QNetworkAccessManager(self.app))
        engine = QQmlApplicationEngine()
        component = QQmlComponent(engine)
        component.setData(
            b"""import QtQuick
            Item {
                property string report: ""
                Image {
                    source: "data:image/gif;base64,R0lGODlhAQABAIAAAP8AAAAAACwAAAAAAQABAAACAkQBADs="
                    onStatusChanged: if (status === Image.Ready) parent.report += "inline "
                }
                Component.onCompleted: {
                    const ask = new XMLHttpRequest()
                    ask.onreadystatechange = () => { if (ask.readyState === 4) report += "status" + ask.status }
                    ask.open("GET", "http://192.0.2.1/x")
                    ask.send()
                }
            }""",
            QUrl(),
        )
        item = component.create()
        self.assertIsNotNone(item, component.errorString())
        self.spin(700)
        self.assertIn("inline", item.property("report"))
        self.assertIn("status0", item.property("report"))
        item.deleteLater()
        engine.deleteLater()
        self.spin(20)

    def test_own_connections_still_leave(self):
        keep_interface_offline()
        kind = QNetworkProxy.ProxyType
        self.assertEqual(QNetworkAccessManager().proxy().type(), kind.DefaultProxy)
        transport = Transport()
        self.assertEqual(transport.http.proxy().type(), kind.NoProxy)
        hits, port = self.serve()
        manager = direct(QNetworkAccessManager())
        reply = manager.get(QNetworkRequest(QUrl(f"http://127.0.0.1:{port}/own")))
        self.spin(200)
        self.assertTrue(reply.isFinished())
        self.assertEqual(hits, ["/own"])

    def test_look_pictures_have_their_own_limits(self):
        def picture(kind, width, height):
            buffer = QBuffer()
            buffer.open(QBuffer.OpenModeFlag.WriteOnly)
            QImage(width, height, QImage.Format.Format_RGB32).save(buffer, kind)
            return bytes(buffer.data())

        limits = ("webp", "gif", "jpeg"), 640
        for kind in ("WEBP", "JPEG"):
            self.assertTrue(_image(picture(kind, 640, 100), *limits))
            self.assertFalse(_image(picture(kind, 641, 100), *limits))
        self.assertFalse(_image(picture("PNG", 600, 100), *limits))
        self.assertTrue(_image(picture("PNG", 641, 100)))

    def test_names_in_the_sidebar_load_nothing(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))
        hits, port = self.serve()
        name = f'<img src="http://127.0.0.1:{port}/seen">'

        def probe(win, client):
            win.showNormal()
            win.resize(1000, 700)
            client.demo()
            QTest.qWait(200)
            for channel in client._channels:
                channel["display_name"] = name
            client._label_channels()
            self.spin(700)
            shown, items = [], [win.contentItem()]
            while items:
                item = items.pop()
                shown.append(item.property("label"))
                items.extend(item.childItems())
            self.assertIn(name, shown)

        self.assertEqual(_window(self.app, Config(), "desktop", probe=probe), 0)
        self.assertEqual(hits, [])

    def test_nickname_in_tooltip_is_plain(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, HOME=temp))
        hits, port = self.serve()
        name = f'<img src="http://127.0.0.1:{port}/seen"> <b>Eve</b>'

        def probe(win, client):
            def qml(code):
                expr = QQmlExpression(QQmlEngine.contextForObject(win), win, code)
                value, _ = expr.evaluate()
                self.assertFalse(expr.hasError(), expr.error().toString())
                return value

            self.assertEqual(QNetworkProxy.applicationProxy().type(), QNetworkProxy.ProxyType.Socks5Proxy)
            win.showNormal()
            win.resize(1000, 700)
            client.demo()
            QTest.qWait(200)
            shared = "tips.C.ToolTip.toolTip"
            qml(f"tips.C.ToolTip.show({name!r}, 5000)")
            for _ in range(20):
                QTest.qWait(50)
                if qml(f"{shared}.visible"):
                    break
            self.spin(300)
            self.assertTrue(qml(f"{shared}.visible"))
            seen = qml(
                f"[{shared}.contentItem, ...{shared}.contentItem.children]"
                ".filter(i => i.textFormat !== undefined)"
                ".map(i => (i.textFormat === Text.PlainText) + ' ' + i.text).join('\\n')"
            )
            self.assertEqual(seen, "true " + name)
            self.assertNotIn("<", qml(f"ui.plain({name!r})"))
            if folder := os.environ.get("MATTY_TEST_SHOTS"):
                win.grabWindow().save(f"{folder}/tooltip.png")
            self.assertEqual(hits, [])

        self.assertEqual(_window(self.app, Config(), "desktop", probe=probe), 0)
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
