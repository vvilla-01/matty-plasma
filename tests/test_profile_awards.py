"""Profile board projection and real offscreen Qt Quick controls, without a network."""

import base64
import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock

from PySide6.QtCore import QEvent, QObject, Qt, QUrl
from PySide6.QtGui import QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.network import Transport
from matty.pictures import PreviewProvider
from matty.plugin import Plugin
from matty.profile_awards import COINS, MAX_BESIDE, MAX_ROWS, beside, profile_awards

HERE = Path(__file__).parent
ART = HERE.parent / "matty" / "awards"
QML = ART.parent / "qml"


def boards():
    return json.loads((HERE / "fixtures" / "plugin" / "boards.json").read_text())


class AwardRows(unittest.TestCase):
    def test_plugin_rows_include_podium_marks_coins_and_tallies(self):
        rows = profile_awards(boards()["people"]["u-bob"]["rows"], [], {})
        self.assertEqual(
            [row["art"] for row in rows],
            [
                "stream_alltime_2",
                "stream_monthly_1",
                "snoop_alltime_1",
                "clip_best",
                "fan_biggest",
                "",
                "ach_podium_1",
                "stream_monthly_1",
                "stream_monthly_2",
            ],
        )
        self.assertEqual(rows[2]["pages"], ["All time · 25h watching others"])
        self.assertEqual(rows[3]["pages"], ["All time · 12 upvotes on 3 clips"])
        self.assertEqual(rows[4]["pages"], ["25 hours watching"])
        self.assertEqual(rows[6]["title"], "On the podium 1 month")
        self.assertIn("2026", rows[-1]["pages"][0])

    def test_every_tier_uses_packaged_art_and_studs(self):
        for glyph in COINS:
            steps = [dict(id=glyph, name="Earned", tier=i) for i in range(1, 9)]
            rows = profile_awards([dict(kind="achievements", title="Coins", steps=steps)], [], {})[1:]
            self.assertEqual([r["studs"] for r in rows], [0, 0, 0, 0, 0, 0, 2, 3])
            self.assertEqual(rows[-1]["art"], f"ach_{glyph}_5")
            for row in rows:
                self.assertFalse(QImage(str(ART / f"vn_{row['art']}.png")).isNull())

    def test_unrecognized_fields_cannot_supply_an_image_or_create_unbounded_rows(self):
        mark = "https://example.invalid/icon"
        step = dict(name="A" * 400, id=mark, tier=42)
        record = dict(kind="achievements", title="Coins", steps=[step] * 100)
        rows = profile_awards(
            [dict(kind="unknown", title="Future award", art=mark)] + [record] * 100, [], {}
        )
        self.assertEqual(len(rows), MAX_ROWS)
        self.assertEqual(rows[0]["art"], "")
        self.assertEqual(rows[2]["art"], "ach_channel_5")
        self.assertEqual(len(rows[2]["title"]), 160)
        self.assertNotIn(mark, str(rows))
        self.assertEqual(profile_awards([], [dict(label="Summary")], {})[0]["title"], "Summary")


class AwardsBesideNames(unittest.TestCase):
    def test_each_kind_has_its_packaged_picture_in_the_servers_order(self):
        rows = [
            dict(kind="alltime", rank=1),
            dict(kind="month", rank=2),
            dict(kind="past", rank=3),
            dict(kind="snooper", rank=1),
            dict(kind="clipper", label=" Best Clipper, all time "),
            dict(kind="fan"),
            dict(kind="ach", family="thumbs", tier=6),
            dict(kind="ach", family="snooped", tier=8),
        ]
        awards = beside(rows)
        self.assertEqual(
            [(a["art"], a["studs"]) for a in awards],
            [
                ("stream_alltime_1", 0),
                ("stream_monthly_2", 0),
                ("stream_past_3", 0),
                ("snoop_alltime_1", 0),
                ("clip_best", 0),
                ("fan_biggest", 0),
                ("ach_thumbs_6", 0),
                ("ach_snooped_5", 3),
            ],
        )
        self.assertEqual(awards[4]["label"], "Best Clipper, all time")
        for award in awards:
            self.assertFalse(QImage(str(ART / f"vn_{award['art']}.png")).isNull())
        self.assertEqual(len(beside(rows * 9)), MAX_BESIDE)

    def test_awards_without_a_picture_are_left_out(self):
        mark = "https://example.invalid/icon"
        for row in (
            dict(kind="hologram", rank=1),
            dict(kind=mark),
            dict(kind=["clipper"]),
            dict(label="Top Snooper"),
            dict(kind="alltime"),
            dict(kind="alltime", rank=4),
            dict(kind="month", rank="1"),
            dict(kind="past", rank=True),
            dict(kind="ach", family="streamed"),
            dict(kind="ach", family="", tier=2),
            dict(kind="ach", family=["streamed"], tier=2),
            "clipper",
        ):
            self.assertEqual(beside([row]), [], row)
        self.assertEqual(beside(None), [])
        # A new family of achievements is drawn with the channel's coin, as in Matty for Android.
        self.assertEqual(beside([dict(kind="ach", family=mark, tier=99)])[0]["art"], "ach_channel_5")


class AwardSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.api = Transport(offline=True)
        self.api.request = Mock()
        self.api.my_id = "me"
        self.p = Plugin(self.api)
        self.p._access = dict(contract=4, access="linked", configured=True)
        self.p._boards = boards()
        self.addCleanup(self.p.reset)

    def test_linked_only_with_no_extra_requests_or_unrelated_model_resets(self):
        changes = []
        self.p.profileAwardsChanged.connect(lambda: changes.append(True))
        self.p.profile("u-dave")
        self.assertEqual(self.p.profileAwards[-1]["pages"], ["Bob Turner · 25 hours"])
        self.assertEqual(self.api.request.call_count, 2)
        self.p._notify()
        self.assertEqual(len(changes), 1)
        self.p._boards["fansOn"] = False
        self.p._notify()
        self.assertNotIn("Bob Turner", str(self.p.profileAwards))
        self.p.closeProfile()
        self.assertFalse(self.p.profileAwards)
        self.p.profile("u-bob")
        self.assertTrue(self.p.profileAwards)
        self.p._access["access"] = "locked"
        self.p._notify()
        self.assertFalse(self.p.profileAwards)

    def window(self):
        engine = self.engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("plugin", self.p)
        engine.loadData(
            b"""
            import QtQuick
            import QtQuick.Controls as C
            C.ApplicationWindow {
                id: ui
                visible: true
                width: 420; height: 630
                property real scale: 1
                property color accent: "#48acef"
                property color subtle: "#14161a"
                property color fg: "white"
                property color muted: "silver"
                QtObject { id: client; property bool bigscreen: true }
                BannerPicture {
                    objectName: "picture"; width: 360; height: 120
                    // Keep the private picture item in QML. A recycled
                    // PySide wrapper can expose QMetaObject.property instead.
                    readonly property int shownFrame: children[0]?.reelFrame ?? -1
                }
                ProfileAwards {
                    objectName: "awards"
                    y: 120
                    width: 360
                    records: plugin.profileAwards
                }
            }
            """,
            QUrl.fromLocalFile(str(QML / "ProfileAwardsTest.qml")),
        )
        self.assertTrue(engine.rootObjects())
        window = engine.rootObjects()[0]

        def close():
            window.close()
            engine.deleteLater()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)

        self.addCleanup(close)
        window.requestActivate()
        QTest.qWait(70)
        return window

    def test_month_pages_use_ok_left_right_and_keep_focus_across_refresh(self):
        months = [f"2026-{i:02}" for i in range(1, 10)]
        self.p._boards["people"]["u-bob"]["rows"] = [
            {"title": "Monthly champion", "kind": "months", "rank": 1, "gold": months},
            {"title": "Runner-up", "kind": "board", "rank": 2, "id": "alltime"},
        ]
        self.p.profile("u-bob")
        window = self.window()
        awards = window.findChild(QQuickItem, "awards")
        rows = [r for r in awards.childItems() if r.objectName().startswith("profileAward-")]
        self.assertEqual(len(rows), 2)
        row = rows[0]
        self.assertTrue(row.property("paged"))
        art = row.findChild(QObject, "awardArtwork").property("source")
        self.assertEqual(Path(art.toLocalFile()), ART / "vn_stream_monthly_1.png")
        row.forceActiveFocus()
        for key, index in ((Qt.Key_Select, 1), (Qt.Key_Right, 2), (Qt.Key_Left, 1)):
            QTest.keyClick(window, key)
            self.p._notify()
            QTest.qWait(20)
            self.assertEqual(row.property("page"), index)
            self.assertTrue(row.hasActiveFocus())
        QTest.keyClick(window, Qt.Key_Down)
        self.assertTrue(rows[1].hasActiveFocus())

    def test_banner_lingers_holds_and_resumes_without_replacing_source(self):
        from test_banner import GIF

        window = self.window()
        provider = PreviewProvider()
        self.engine.addImageProvider("matty-preview", provider)
        source = provider.register("banner", "data:image/gif;base64," + base64.b64encode(GIF).decode())
        picture = window.findChild(QQuickItem, "picture")
        picture.setProperty("picture", source)
        for _ in range(100):
            if picture.property("ready"):
                break
            QTest.qWait(20)
        self.assertTrue(picture.property("ready"))
        picture.setProperty("covered", True)
        QTest.qWait(180)
        self.assertFalse(picture.property("paused"))
        picture.setProperty("covered", False)
        QTest.qWait(50)
        picture.setProperty("covered", True)
        QTest.qWait(1100)
        self.assertTrue(picture.property("paused"))
        held = picture.property("shownFrame")
        self.assertIn(held, (0, 1))
        QTest.qWait(115)
        self.assertEqual(picture.property("shownFrame"), held)
        picture.setProperty("covered", False)
        self.assertFalse(picture.property("paused"))
        self.assertEqual(picture.property("picture"), source)
        seen = set()
        for _ in range(12):
            QTest.qWait(39)
            seen.add(picture.property("shownFrame"))
        self.assertEqual(seen, {0, 1})
