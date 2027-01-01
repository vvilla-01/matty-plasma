"""What a test does with a window: find what is on screen, press keys and click. For a TestCase with self.win."""

import time

from PySide6.QtCore import QPointF, Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest

FIND = """
(function look(item) {
    if (item.objectName === "%s" && item.visible) return item
    for (const child of item.children) {
        const found = look(child)
        if (found) return found
    }
    return null
})((function top(item) { return item.parent ? top(item.parent) : item })(ui.contentItem))
"""


class OnScreen:
    def settle(self, done, seconds=4):
        end = time.monotonic() + seconds
        while not done() and time.monotonic() < end:
            QTest.qWait(20)
        self.assertTrue(done())

    def qml(self, code, item=None):
        """What this is in the window, or in an item of it."""
        expr = QQmlExpression(QQmlEngine.contextForObject(self.win), item or self.win, code)
        value = expr.evaluate()[0]
        self.assertFalse(expr.hasError(), expr.error().toString())
        return value

    def find(self, name):
        """The item on screen with this name. Asked in QML, so that Python keeps no part of what comes and goes."""
        return self.qml(FIND % name)

    def words(self, name):
        found = self.find(name)
        return found.property("text") if found else None

    def box(self, name):
        item = self.find(name)
        return item.mapRectToScene(item.boundingRect())

    def focus(self):
        item = self.win.activeFocusItem()
        while item and not item.objectName():
            item = item.parentItem()
        return item.objectName() if item else ""

    def on(self, name):
        """This has the focus, and all of it is inside the window and the page that scrolls it."""
        try:
            self.settle(lambda: self.focus() == name, 1.5)
        except AssertionError:
            self.fail(f"Expected focus on {name}, and it is on {self.focus()}")
        self.shows(name)

    def shows(self, name):
        box, part = self.box(name), self.find(name)
        while part:
            if part is self.win.contentItem() or part.property("clip"):
                around = part.mapRectToScene(part.boundingRect()).adjusted(-1, -1, 1, 1)
                self.assertTrue(around.contains(box), f"{name} at {box} is cut off by {around}")
            part = part.parentItem()

    def press(self, *keys, at=None):
        for key in keys:
            QTest.keyClick(self.win, key)
            QTest.qWait(40)
        if at:
            self.on(at)

    def until(self, key, name):
        for _ in range(20):
            if self.focus() == name:
                return
            self.press(key)
        self.fail(f"Never came to {name}, and is on {self.focus()}")

    def click(self, name):
        self.shows(name)
        item = self.find(name)
        middle = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, middle)
        QTest.qWait(40)
