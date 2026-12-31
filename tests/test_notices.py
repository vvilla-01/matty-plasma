"""Desktop notifications that are taken back, also before the desktop has answered for them."""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QObject, QUrl, Signal
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtWidgets import QApplication

QML = Path(__file__).parents[1] / "matty/qml"
# KDE's own type says nothing at all when it is closed before a notification service has answered.
# The stand-in has a name of its own, because one process keeps the module that it loaded first.
MODULE = {
    "qmldir": """module standin
Notification 1.0 Notification.qml
NotificationAction 1.0 NotificationAction.qml
NotificationReplyAction 1.0 NotificationReplyAction.qml
""",
    "Notification.qml": """import QtQml
QtObject {
    property string title; property string text; property string componentName
    property string eventId; property string iconName; property bool autoDelete
    property QtObject defaultAction
    property list<QtObject> actions
    property NotificationReplyAction replyAction: NotificationReplyAction {}
    property bool answered: false
    property int asked: 0
    signal closed()
    function sendEvent() {}
    function close() { asked++; if (answered) closed() }
}
""",
    "NotificationAction.qml": "import QtQml\nQtObject { property string label; signal activated() }\n",
    "NotificationReplyAction.qml": """import QtQml
QtObject { property string label; property string placeholderText; signal replied(string text) }
""",
}


class Client(QObject):
    serverNotification = Signal(str, str, str, str, str, str, str, float)
    incoming = Signal(bool)
    accountEnded = Signal(str)
    dismissAlert = Signal(str, str)


class NoticeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="matty-notices-")
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name, "standin")
        folder.mkdir()
        for name, text in MODULE.items():
            (folder / name).write_text(text)
        self.client = Client()
        self.engine = QQmlEngine()
        self.engine.addImportPath(temp.name)
        self.engine.rootContext().setContextProperty("client", self.client)
        file = QML / "Notices.qml"
        text = file.read_text().replace("import org.kde.notification", "import standin")
        self.component = QQmlComponent(self.engine)
        self.component.setData(text.encode(), QUrl.fromLocalFile(str(file)))
        self.notices = self.component.create()
        self.assertIsNotNone(self.notices, self.component.errorString())
        self.addCleanup(self.engine.deleteLater)

    def show(self, session, *posts):
        for post in posts:
            self.client.serverNotification.emit(session, "Town", "Hello", "town", "", post, "dev", 1.0)

    def qml(self, expression):
        query = QQmlExpression(self.engine.rootContext(), self.notices, expression)
        value, _ = query.evaluate()
        self.assertFalse(query.hasError(), query.error().toString())
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        return value

    def pending(self):
        """Every notification that is kept, with how often it was asked to close."""
        value = self.qml("pending.map(n=>n.post+' '+n.asked).join()")
        left = [n for n in self.notices.children() if n.property("post")]
        self.assertEqual(len(left), len(value.split(",")) if value else 0)
        return value

    def later(self):
        """Another second has passed."""
        self.qml("pending.filter(n=>n.retry.running).forEach(n=>{ n.retry.stop(); n.retry.triggered() })")

    def test_a_notification_closes_as_soon_as_the_desktop_has_answered(self):
        self.show("home", "one", "two")
        self.show("work", "one")
        self.client.dismissAlert.emit("home", "one")
        self.assertEqual(self.pending(), "one 1,two 0,one 0")
        self.later()
        self.assertEqual(self.pending(), "one 2,two 0,one 0")
        self.qml("pending.forEach(n=>n.answered=true)")
        self.later()
        self.assertEqual(self.pending(), "two 0,one 0")
        self.client.accountEnded.emit("work")
        self.assertEqual(self.pending(), "two 0")

    def test_none_stays_where_nothing_answers(self):
        self.show("home", *map(str, range(20)))
        self.client.accountEnded.emit("home")
        for _ in range(5):
            self.assertEqual(self.pending().count(","), 19)
            self.later()
        self.assertEqual(self.pending(), "")


if __name__ == "__main__":
    unittest.main()
