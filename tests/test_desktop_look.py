"""The desktop's own colors, one line below the tops of all columns, and pages that are easy to leave."""

import configparser
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QObject, QPoint, QPointF, Qt
from PySide6.QtDBus import QDBusConnection, QDBusMessage
from PySide6.QtGui import QColor, QPalette, QWindow
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QStyle

from matty import scheme, toolbar
from matty.__main__ import _window
from matty.config import Config

QML = Path(__file__).parents[1] / "matty/qml"
THEMES = dict(
    Light=dict(bg="#ffffff", panel="#f9f9f9", subtle="#f0f0f0", fg="#1d2735", muted="#5c6978"),
    Dim=dict(bg="#191d24", panel="#1c2028", subtle="#1f252d", fg="#f1f3f8", muted="#a4afbd"),
    OLED=dict(bg="#000000", panel="#000000", subtle="#15161b", fg="#ccd2db", muted="#a4afbd"),
)


def named(theme, accent="#3daee9"):
    return {name: QColor(value) for name, value in dict(THEMES[theme], accent=accent).items()}


def contrast(one, other):
    def light(color):
        parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in color.getRgbF()[:3]]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    a, b = sorted((light(one), light(other)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def parsed(text):
    # KDE writes nested groups as [Colors:Header][Inactive].
    file = configparser.RawConfigParser(strict=True)
    file.SECTCRE = re.compile(r"\[(?P<header>.+)\]$")
    file.optionxform = str
    file.read_string(text)
    return file


def desktop(lender, accent):
    """Stand in for KDE's libraries, whose palette has this accent once Matty's colors are gone."""
    colors = QPalette()
    colors.setColor(QPalette.Highlight, QColor(accent))

    def take_back():
        lender._app.setProperty(scheme.PATH, None)
        lender._app.setPalette(colors)

    return patch.object(lender, "_take_back", take_back)


class Lending(unittest.TestCase):
    """Light, Dim and OLED are Matty's. The buttons and fields in them are KDE's."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.temp = tempfile.TemporaryDirectory(prefix="matty-look-")
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, XDG_CACHE_HOME=self.temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.scheme = scheme.Scheme(self.app)
        self.addCleanup(self.scheme.lend, None)

    def files(self):
        return sorted(Path(self.temp.name).rglob("*.colors"))

    def test_every_text_can_be_read_on_its_ground(self):
        for theme in THEMES:
            for accent in ("#3daee9", "#bf3541", "#ff8588", "#1666c7", "#77baff"):
                file = parsed(scheme.scheme(named(theme, accent)))
                for group in filter(lambda g: g.startswith("Colors:"), file.sections()):
                    with self.subTest(theme=theme, accent=accent, group=group):
                        ground, text = (
                            QColor(*map(int, file[group][key].split(",")))
                            for key in ("BackgroundNormal", "ForegroundNormal")
                        )
                        self.assertGreater(contrast(ground, text), 4.4)

    def test_the_surfaces_are_those_of_matty(self):
        colors = named("Dim")
        file = parsed(scheme.scheme(colors))
        for group, name in (
            ("View", "bg"),
            ("Window", "panel"),
            ("Header", "panel"),
            ("Selection", "accent"),
        ):
            value = QColor(*map(int, file["Colors:" + group]["BackgroundNormal"].split(",")))
            self.assertEqual(value, colors[name])
        self.assertIn("Colors:Header][Inactive", file)
        self.assertIn("activeBackground", file["WM"])

    def test_lend_and_take_back(self):
        before = self.app.palette().color(QPalette.Window)
        accent = self.scheme.property("accent")
        self.assertEqual(accent, self.app.palette().color(QPalette.Highlight))
        self.scheme.lend(named("OLED", "#ff8588"))
        (first,) = self.files()
        self.assertEqual(self.app.property(scheme.PATH), str(first))
        self.assertEqual(self.app.palette().color(QPalette.Window), QColor("#000000"))
        self.assertEqual(self.app.palette().color(QPalette.Highlight), QColor("#ff8588"))
        # The desktop's own accent stays known, for the choice "System" beside another theme.
        self.assertEqual(self.scheme.property("accent"), accent)
        with patch("matty.scheme.atomic") as write:
            self.scheme.lend(named("OLED", "#ff8588"))
            write.assert_not_called()
        # KDE keeps what it has read under a name, so other colors need another name.
        self.scheme.lend(named("Light"))
        (second,) = self.files()
        self.assertNotEqual(first.name, second.name)
        self.scheme.lend(None)
        self.assertIsNone(self.app.property(scheme.PATH))
        self.assertEqual(self.app.palette().color(QPalette.Window), before)

    def test_a_new_accent_is_read_while_colors_are_lent(self):
        heard = []
        self.scheme.changed.connect(lambda: heard.append(self.scheme.property("accent").name()))
        self.scheme.lend(named("Dim"))
        (file,) = self.files()
        for accent, expected in (("#c8140a", ["#c8140a"]), ("#c8140a", []), ("#14b41e", ["#14b41e"])):
            with self.subTest(accent=accent), desktop(self.scheme, accent):
                heard.clear()
                self.scheme._look_behind()
                self.assertEqual(heard, expected)
                # The window can keep its colors, so the same ones are lent again.
                self.assertEqual(self.app.property(scheme.PATH), str(file))
                self.assertEqual(self.app.palette().color(QPalette.Window), QColor("#1c2028"))
                self.assertEqual(self.app.palette().color(QPalette.Highlight), QColor("#3daee9"))
        # Without lent colors the palette itself says so.
        self.scheme.lend(None)
        with patch.object(self.scheme, "_take_back") as take:
            self.scheme._look_behind()
            take.assert_not_called()

    def test_a_change_in_system_settings_is_heard(self):
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            self.skipTest("Needs a session bus")
        self.scheme.lend(named("Dim"))
        with desktop(self.scheme, "#c8140a"):
            # Only for this process, not for the desktop that the tests run on.
            signal = QDBusMessage.createTargetedSignal(
                bus.baseService(), "/KGlobalSettings", "org.kde.KGlobalSettings", "notifyChange"
            )
            signal.setArguments([0, 0])
            self.assertTrue(bus.send(signal))
            end = time.monotonic() + 20
            while self.scheme.property("accent") != QColor("#c8140a") and time.monotonic() < end:
                QTest.qWait(20)
        self.assertEqual(self.scheme.property("accent"), QColor("#c8140a"))

    def test_a_full_disk_leaves_the_desktops_colors(self):
        before = self.app.palette().color(QPalette.Window)
        with patch("matty.scheme.atomic", side_effect=OSError(28, "No space left on device")):
            self.scheme.lend(named("OLED"))
        self.assertIsNone(self.app.property(scheme.PATH))
        self.assertEqual(self.app.palette().color(QPalette.Window), before)
        self.scheme.lend(named("OLED"))
        self.assertEqual(self.app.palette().color(QPalette.Window), QColor("#000000"))


class Height(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.addCleanup(self.app.setFont, self.app.font())

    def test_a_toolbar_has_room_for_its_icons_and_its_text(self):
        style = self.app.style()
        usual = toolbar.measure()
        self.assertGreater(usual, style.pixelMetric(QStyle.PM_ToolBarIconSize) + 10)
        self.assertLess(usual, 56)
        heard = []
        bar = toolbar.Toolbar(self.app)
        bar.changed.connect(lambda: heard.append(bar.property("height")))
        font = self.app.font()
        font.setPointSize(40)
        self.app.setFont(font)
        # On Bigscreen nobody asks, so nothing is measured.
        self.assertEqual(heard, [])
        large = bar.property("height")
        self.assertGreater(large, usual)
        font.setPointSize(10)
        self.app.setFont(font)
        self.assertEqual(len(heard), 1)
        self.assertLess(heard[0], large)


class Masks(unittest.TestCase):
    def test_a_mask_is_smooth(self):
        # Without these two a mask counts every pixel that it touches as inside, and circles get steps.
        # The software backend of the tests has no masks, so this looks at the source.
        found = 0
        for file in sorted(QML.glob("*.qml")):
            for effect in re.findall(r"MultiEffect \{(.*?)\}", file.read_text(), re.S):
                if "maskEnabled: true" not in effect:
                    continue
                found += 1
                with self.subTest(file=file.name):
                    self.assertRegex(effect, r"maskThresholdMin: \.5\b")
                    self.assertRegex(effect, r"maskSpreadAtMin: 1\b")
        self.assertGreater(found, 1)


class Look(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.temp = tempfile.TemporaryDirectory(prefix="matty-look-")
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(
            os.environ, XDG_CONFIG_HOME=self.temp.name + "/config", XDG_CACHE_HOME=self.temp.name + "/cache"
        )
        env.start()
        self.addCleanup(env.stop)

    def run_window(self, check, mode="Desktop"):
        def probe(win, client):
            self.win, self.client = win, client
            client.demo()
            win.showNormal()
            win.resize(1180, 760)
            win.requestActivate()
            QTest.qWait(600)  # The sidebar slides in.
            check()

        self.assertEqual(_window(self.app, Config(), mode, probe=probe), 0)

    def qml(self, expression):
        query = QQmlExpression(QQmlEngine.contextForObject(self.win), self.win, expression)
        value, undefined = query.evaluate()
        self.assertFalse(query.hasError(), query.error().toString())
        return None if undefined else value

    def item(self, name):
        found = [i for i in self.win.findChildren(QObject, name) if i.property("visible")]
        self.assertTrue(found, name)
        return found[0]

    def click(self, name, button=Qt.LeftButton):
        item = self.item(name)
        QTest.mouseClick(
            self.win, button, Qt.NoModifier, item.mapToScene(item.boundingRect().center()).toPoint()
        )
        QTest.qWait(260)

    def settle(self, **settings):
        for name, value in settings.items():
            self.client.setting(name, value)
        QTest.qWait(200)

    def drawn(self, item, name):
        if item.objectName() == name and item.isVisible():
            return item
        return next((found for child in item.childItems() if (found := self.drawn(child, name))), None)

    def strips(self):
        for item in self.win.findChildren(QQuickItem):
            if item.metaObject().className().startswith("HeadStrip") and item.isVisible():
                yield item

    def test_the_colors_are_those_of_kde(self):
        def check():
            for mine, theirs in (
                ("bg", "viewColors.back"),
                ("panel", "windowColors.back"),
                ("head", "headerColors.back"),
                ("subtle", "windowColors.other"),
            ):
                self.assertTrue(self.qml(f"Qt.colorEqual(ui.{mine},{theirs})"), mine)
            self.assertGreater(contrast(self.win.property("bg"), self.win.property("muted")), 4.4)
            self.assertGreater(contrast(self.win.property("panel"), self.win.property("muted")), 4.4)
            # What is drawn, not only what is asked for.
            frame = self.win.grabWindow()
            self.assertEqual(frame.pixelColor(70, 30).name(), self.win.property("head").name())
            self.assertEqual(frame.pixelColor(4, 400).name(), self.win.property("panel").name())

        self.run_window(check)

    def test_a_theme_of_matty_reaches_kdes_controls_and_goes_again(self):
        def check():
            before = self.app.palette().color(QPalette.Window)
            for theme in ("OLED", "Dim", "Light"):
                self.settle(theme=theme)
                self.assertEqual(self.app.palette().color(QPalette.Base), self.win.property("bg"))
                self.assertEqual(self.app.palette().color(QPalette.Window), self.win.property("panel"))
                self.assertTrue(self.app.property(scheme.PATH))
            self.settle(accent="Red")
            self.assertEqual(self.app.palette().color(QPalette.Highlight), self.win.property("accent"))
            self.settle(accent="System", theme="System")
            self.assertIsNone(self.app.property(scheme.PATH))
            self.assertEqual(self.app.palette().color(QPalette.Window), before)

        self.run_window(check)

    def test_a_new_accent_of_the_desktop_reaches_a_theme_of_matty(self):
        def check():
            lender = QQmlEngine.contextForObject(self.win).contextProperty("colorScheme")
            for chosen, follows in (("System", True), ("Red", False)):
                self.settle(theme="Dim", accent=chosen)
                before = self.win.property("accent")
                accent = QColor("#14b41e" if follows else "#c8140a")
                with self.subTest(chosen=chosen), desktop(lender, accent):
                    lender._look_behind()
                    QTest.qWait(50)
                    self.assertEqual(self.win.property("accent"), accent if follows else before)
                    self.assertEqual(
                        self.app.palette().color(QPalette.Highlight), self.win.property("accent")
                    )
                    self.assertEqual(self.app.palette().color(QPalette.Window), self.win.property("panel"))
                    self.assertTrue(self.app.property(scheme.PATH))
            self.settle(accent="System", theme="System")

        self.run_window(check)

    def test_television_keeps_its_own_colors(self):
        def check():
            self.assertEqual(self.win.property("bg").name(), "#0c1527")
            self.assertIsNone(self.app.property(scheme.PATH))
            self.assertEqual(list(self.strips()), [])

        self.run_window(check, "Bigscreen")

    def test_one_line_below_every_column(self):
        def check():
            for width in (1180, 700):
                for theme in ("System", "Light"):
                    self.win.resize(width, 760)
                    self.settle(theme=theme)
                    with self.subTest(width=width, theme=theme):
                        spans, bottoms = [], set()
                        for strip in self.strips():
                            top = strip.mapToScene(QPointF(0, 0))
                            bottoms.add(top.y() + strip.height())
                            spans.append((top.x(), top.x() + strip.width()))
                        self.assertEqual(len(bottoms), 1, bottoms)
                        # They meet, from the left edge to the right one.
                        end = 0
                        for start, stop in sorted(spans):
                            self.assertLessEqual(start, end)
                            end = max(end, stop)
                        self.assertEqual(end, width)
                        frame = self.win.grabWindow()
                        line = {frame.pixelColor(x, round(*bottoms) - 1).name() for x in range(width)}
                        self.assertEqual(len(line), 1, line)
                        self.assertNotIn(self.win.property("head").name(), line)

        self.run_window(check)

    def test_the_top_is_as_high_as_a_toolbar_of_kde(self):
        def check():
            high = toolbar.measure()
            # The bar of the demo stands above everything.
            start = next(self.strips()).mapToScene(QPointF(0, 0)).y()
            for width in (1180, 700):
                self.win.resize(width, 760)
                QTest.qWait(200)
                with self.subTest(width=width):
                    self.assertEqual({strip.height() for strip in self.strips()}, {high})
                    # Everything in it has its middle on one line.
                    names = ["chatTitle", "chat-pins", "chat-find", "chat-details"]
                    names += ["sidebarTitle", "workspaceMenu", "memberSearch"] if width > 1000 else []
                    for name in names:
                        item = self.item(name)
                        middle = item.mapToScene(item.boundingRect().center()).y()
                        self.assertAlmostEqual(middle - start, high / 2, delta=1, msg=name)
                        self.assertLessEqual(item.height(), high, name)

        self.run_window(check)

    def test_the_lines_are_those_of_kdes_widgets(self):
        def check():
            # KDE's share of the text's color, unless somebody has chosen another one.
            text = self.win.property("fg")
            edge = scheme.mix(self.win.property("panel"), text, 0.2)
            below = scheme.mix(self.win.property("head"), text, 0.2)
            frame = self.win.grabWindow()

            def near(x, y, color):
                found = frame.pixelColor(x, y)
                apart = max(abs(a - b) for a, b in zip(found.getRgb(), color.getRgb(), strict=True))
                self.assertLessEqual(apart, 1, (found.name(), color.name()))

            start = round(next(self.strips()).mapToScene(QPointF(0, 0)).y())
            high = start + toolbar.measure()
            sidebar = round(self.qml("sidebar.width"))
            members = round(self.qml("beside.mapToItem(null,0,0).x")) - 1
            # Beside the channel list and beside the member list, whatever lies next to them.
            for x in (sidebar, members):
                near(x, 400, edge)
                near(x, high - 1, below)
                near(x, high - 20, self.win.property("head"))

        self.run_window(check)

    def test_the_line_below_the_top_stays_when_another_window_is_in_use(self):
        def check():
            line, kept = self.win.property("headEdge"), QColor("#123456")
            other = QWindow()
            self.addCleanup(other.destroy)
            other.show()
            other.requestActivate()
            QTest.qWait(200)
            self.assertFalse(self.win.property("active"))
            # KDE dims the top now. The line has to keep what it had, here a color to tell it by.
            self.win.setProperty("litHead", kept)
            self.qml("ui.keepHead()")
            self.assertEqual(self.win.property("headEdge"), kept)
            # Another scheme reaches it at once.
            self.win.setProperty("litFor", kept)
            self.qml("ui.keepHead()")
            self.assertNotEqual(self.win.property("headEdge"), kept)
            self.win.requestActivate()
            QTest.qWait(200)
            self.win.setProperty("litHead", kept)
            self.qml("ui.keepHead()")
            self.assertEqual(self.win.property("headEdge"), line)

        self.run_window(check)

    def test_the_tools_stay_at_the_right_of_a_chat_without_a_description(self):
        def check():
            def edges(name):
                item = self.item(name)
                left = item.mapToScene(QPointF(0, 0)).x()
                return left, left + item.width()

            title = self.item("chatTitle")
            for width in (1180, 900, 620):
                self.win.resize(width, 760)
                for channel in (c["id"] for c in self.client._channels):
                    self.client.selectChannel(channel)
                    places = set()
                    for description in ("Plans and everything else", ""):
                        self.client._channel.update(header=description, purpose="")
                        self.client.navigation.emit()
                        QTest.qWait(150)
                        case = f"{title.property('text')}, {width}, {description!r}"
                        self.assertLessEqual(edges("chatTitle")[1], edges("chat-pins")[0], case)
                        self.assertFalse(title.property("truncated"), case)
                        places.add(round(edges("chat-details")[1]))
                    self.assertEqual(len(places), 1, case)
                # The name gives way where there is no room for it.
                self.client._channel["display_name"] = "A name that is far too long for any top " * 5
                self.client.navigation.emit()
                QTest.qWait(150)
                self.assertTrue(title.property("truncated"))
                self.assertLessEqual(edges("chatTitle")[1], edges("chat-pins")[0])
                self.assertEqual({round(edges("chat-details")[1])}, places)

        self.run_window(check)

    def test_the_name_at_the_top_left_leads_to_the_servers(self):
        def check():
            self.assertFalse(self.win.findChild(QObject, "servers").property("visible"))
            title = self.item("sidebarTitle")
            self.assertLess(title.mapToScene(QPointF(0, 0)).x(), 30)
            self.click("sidebarServers")
            self.assertTrue(self.qml("sidebar.menuOpen"))

        self.run_window(check)

    def test_television_keeps_the_logo(self):
        def check():
            self.qml("ui.openChannels()")
            QTest.qWait(300)
            self.assertTrue(self.item("servers"))
            self.assertFalse(self.win.findChild(QObject, "sidebarServers").property("visible"))

        self.run_window(check, "Bigscreen")

    def test_icons_have_the_sizes_of_kde(self):
        def icons(item, inside=""):
            """What is painted, and in what. A badge on a picture is as small as the picture makes it."""
            for child in item.childItems():
                kind = child.metaObject().className().split("_QML")[0]
                if not child.isVisible() or kind == "Avatar":
                    continue
                name = child.objectName() or inside
                if kind in ("Icon", "SystemIcon") and child.property("source"):
                    yield name, str(child.property("source")), child.property("paintedWidth")
                yield from icons(child, name)

        def check():
            seen = 0
            for page in ("", "ui.settings()", "preferences.close()", "ui.profile(client.me)"):
                if page:
                    self.qml(page)
                    QTest.qWait(300)
                root = self.win.contentItem()
                while root.parentItem():
                    root = root.parentItem()
                for name, source, size in icons(root):
                    seen += 1
                    self.assertIn(size, (16, 22, 32, 48, 64), (page, name, source))
                    if name in ("workspaceMenu", "chat-pins", "memberSearch", "workspaceSettings"):
                        self.assertEqual(size, 22, name)
                    if name.startswith(("sidebar", "channel-", "category-", "settingsPage")):
                        self.assertEqual(size, 16, name)
            self.assertGreater(seen, 40)

        self.run_window(check)

    def test_activity_opens_where_the_news_is(self):
        def check():
            self.assertTrue(self.client.unreadRows)
            self.click("sidebarActivity")
            self.assertTrue(self.qml("finder.visible"))
            self.assertEqual(self.qml("finder.mode"), "unread")
            self.click("finderCross")
            self.assertFalse(self.qml("finder.visible"))
            for name in ("sidebarThreads", "sidebarSaved"):
                self.assertFalse(self.win.findChild(QObject, name).property("visible"), name)

        self.run_window(check)

    def test_settings_show_one_page_and_close_easily(self):
        def check():
            self.qml("ui.settings()")
            QTest.qWait(200)
            titles = set()
            for index in range(8):
                self.qml(f"preferences.turnTo({index})")
                QTest.qWait(40)
                titles.add(self.item("prefsPage").property("text"))
                for other in range(8):
                    shown = self.qml(
                        f"preferences.categories[{other}].controls.filter(c=>c.visible).length"
                    )
                    self.assertTrue(shown if other == index else not shown, (index, other))
            self.assertEqual(len(titles), 8)
            self.click("prefsCross")
            self.assertFalse(self.qml("preferences.visible"))
            # A click beside it is enough too.
            self.qml("ui.settings()")
            QTest.qWait(200)
            self.assertTrue(self.qml("preferences.visible"))
            QTest.mouseClick(self.win, Qt.LeftButton, Qt.NoModifier, QPoint(20, 700))
            QTest.qWait(200)
            self.assertFalse(self.qml("preferences.visible"))

        self.run_window(check)

    def test_a_right_click_opens_the_categories_at_that_chat(self):
        def check():
            row = self.drawn(self.win.contentItem(), "channel-announcements")
            QTest.mouseClick(
                self.win, Qt.RightButton, Qt.NoModifier, row.mapToScene(QPointF(60, 12)).toPoint()
            )
            QTest.qWait(260)
            self.assertTrue(self.win.findChild(QObject, "categorySheet").property("visible"))

        self.run_window(check)


if __name__ == "__main__":
    unittest.main()
