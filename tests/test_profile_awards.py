"""Profile board projection and real offscreen Qt Quick controls, without a network."""

import base64
import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock

from PySide6.QtCore import QEvent, QUrl
from PySide6.QtGui import QImage
from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.network import Transport
from matty.pictures import PreviewProvider
from matty.plugin import Plugin
from matty.profile_awards import COINS, MAX_BESIDE, MAX_ROWS, ONE_STEP, beside, profile_awards

HERE = Path(__file__).parent
ART = HERE.parent / "matty" / "awards"
QML = ART.parent / "qml"


def boards():
    return json.loads((HERE / "fixtures" / "plugin" / "boards.json").read_text())


class Awards(unittest.TestCase):
    def test_every_award_gets_its_picture_words_and_count(self):
        awards = profile_awards(boards()["people"]["u-bob"]["rows"], [], {})
        self.assertEqual(
            [(a["title"], a["art"], a["rank"], a["count"]) for a in awards],
            [
                ("Runner-up", "stream_alltime_2", 2, 1),
                ("Champion", "stream_monthly_1", 1, 1),
                ("Top Snooper", "snoop_alltime_1", 1, 1),
                ("Best Clipper", "clip_best", 1, 1),
                ("Biggest fan of Dave", "fan_biggest", 1, 1),
                ("On the podium 1 month", "ach_podium_1", 0, 1),
                ("Added free times", "ach_freetimes_1", 0, 1),
                ("Official Matty for Android", "ach_android_1", 0, 1),
                ("Monthly champion", "stream_past_1", 1, 1),
                ("Monthly runner-up", "stream_past_2", 2, 1),
            ],
        )
        self.assertEqual(
            [a["detail"] for a in awards[2:]],
            [
                "All time · 25h watching others",
                "All time · 12 upvotes on 3 clips",
                "25 hours watching",
                "Achievement",
                "Achievement",
                "Achievement",
                "Jun\u00a02026",
                "May\u00a02026",
            ],
        )
        self.assertEqual(awards[4]["says"], "Biggest fan of Dave: 25 hours watching")
        self.assertEqual(awards[8]["says"], "Monthly champion, 1 month: Jun\u00a02026")
        self.assertEqual(len({a["key"] for a in awards}), len(awards))

    def test_months_won_are_one_square_with_their_number(self):
        def medal(*months, **more):
            return profile_awards(
                [dict(kind="months", title="Monthly champion", gold=list(months), **more)], [], {}
            )

        self.assertEqual(medal("2027-01", "2026-12")[0]["detail"], "Jan\u00a02027, Dec\u00a02026")
        many = medal("2027-01", "2026-12", "2026-11", "soon", 7, "2026-05")[0]
        self.assertEqual((many["count"], many["detail"]), (4, "2027: Jan\n2026: Dec, Nov, May"))
        self.assertTrue(many["says"].startswith("Monthly champion, 4 months: Jan\u00a02027, Dec\u00a02026"))
        # Nobody won a month who was only ever second or third.
        tallies = [
            dict(rank=2, months=["2026-04"]),
            dict(rank=3, months=[]),
            dict(rank=4, months=["2026-03"]),
        ]
        self.assertEqual([a["title"] for a in medal(tallies=tallies)], ["Monthly runner-up"])

    def test_the_fan_of_several_has_one_square_for_them(self):
        def fan(name, hours):
            return dict(
                kind="fan",
                id=f"fan:{name}",
                rank=1,
                title=f"Biggest fan of {name}",
                streamer=name,
                hours=hours,
            )

        clipper = dict(kind="clipper", id="clipper", rank=1, title="Best Clipper", upvotes=1, clips=1)
        awards = profile_awards([fan("Dave", 41), clipper, fan("Erin", 1)], [], {})
        self.assertEqual([a["title"] for a in awards], ["Biggest fan of 2 streamers", "Best Clipper"])
        self.assertEqual((awards[0]["count"], awards[0]["detail"]), (2, "Dave · 41 hours\nErin · 1 hour"))
        # Of many, the first are named. All of them count, and nothing after them is lost.
        many = [fan(f"S{i}", 40 - i) for i in range(30)]
        awards = profile_awards([*many, clipper], [], {})
        self.assertEqual([a["count"] for a in awards], [30, 1])
        self.assertEqual(awards[0]["detail"].split("\n")[4:], ["S4 · 36 hours", "and 25 more"])

    def test_every_tier_uses_packaged_art_and_studs(self):
        for glyph in COINS:
            steps = [dict(id=glyph, name="Earned", tier=i) for i in range(1, 9)]
            coins = profile_awards([dict(kind="achievements", title="Coins", steps=steps)], [], {})
            self.assertEqual([c["studs"] for c in coins], [0, 0, 0, 0, 0, 0, 2, 3])
            self.assertEqual(coins[-1]["art"], f"ach_{glyph}_5")
            for coin in coins:
                self.assertFalse(QImage(str(ART / f"vn_{coin['art']}.png")).isNull())

    def test_what_has_one_step_has_one_coin_whatever_the_tier(self):
        self.assertEqual(ONE_STEP, ("freetimes", "android", "plasma"))
        for family in ONE_STEP:
            for tier in (1, 2, 8):
                step = dict(id=family, name="Once", tier=tier)
                coin = profile_awards([dict(kind="achievements", title="Coins", steps=[step])], [], {})[0]
                self.assertEqual((coin["art"], coin["studs"]), (f"ach_{family}_1", 0))
                shown = beside([dict(kind="ach", family=family, tier=tier, label="Once")])
                self.assertEqual((shown[0]["art"], shown[0]["studs"]), (f"ach_{family}_1", 0))
            self.assertFalse(QImage(str(ART / f"vn_ach_{family}_1.png")).isNull())

    def test_every_family_a_server_can_have_is_shown(self):
        # Four of its own, eight channels, the free times and the two apps.
        ids = [*COINS[:4], *(f"ch-{i:012x}" for i in range(8)), *ONE_STEP]
        self.assertEqual(len(ids), 15)
        steps = [dict(id=name, name=name, tier=1) for name in ids]
        shown = profile_awards([dict(kind="achievements", title="Coins", steps=steps)], [], {})
        self.assertEqual([a["title"] for a in shown], ids)

    def test_unrecognized_fields_cannot_supply_an_image_or_create_unbounded_awards(self):
        mark = "https://example.invalid/icon"
        step = dict(name="A" * 400, id="other", tier=42)
        record = dict(kind="achievements", title="Coins", steps=[step] * 100)
        awards = profile_awards(
            [dict(kind="unknown", title="Future award", art=mark)] + [record] * 100, [], {}
        )
        self.assertEqual(len(awards), MAX_ROWS)
        self.assertEqual(awards[0]["art"], "")
        self.assertEqual(awards[1]["art"], "ach_channel_5")
        self.assertEqual(len(awards[1]["title"]), 160)
        self.assertNotIn(mark, str(awards))

    def test_until_the_boards_are_read_there_are_the_awards_beside_the_name(self):
        shown = [
            dict(kind="alltime", rank=2, label="2nd for airtime, all time"),
            dict(kind="ach", family="thumbs", tier=7, label="100 thumbs up"),
            dict(kind="hologram", label="Summary"),
        ]
        self.assertEqual(
            [(a["title"], a["art"], a["rank"], a["studs"]) for a in profile_awards([], shown, {})],
            [
                ("2nd for airtime, all time", "stream_alltime_2", 2, 0),
                ("100 thumbs up", "ach_thumbs_5", 0, 2),
                ("Summary", "", 0, 0),
            ],
        )

    def test_an_award_has_the_same_key_before_and_after_the_boards_are_read(self):
        shown = [
            dict(kind="alltime", rank=2, label="A"),
            dict(kind="month", rank=1, label="B"),
            dict(kind="snooper", label="C"),
            dict(kind="clipper", label="D"),
            dict(kind="fan", label="E"),
            dict(kind="ach", family="podium", tier=1, label="F"),
            dict(kind="ach", family="freetimes", tier=1, label="G"),
            dict(kind="ach", family="android", tier=1, label="H"),
            dict(kind="past", rank=1, label="I"),
            dict(kind="past", rank=2, label="J"),
        ]
        rows = boards()["people"]["u-bob"]["rows"]
        keys = [a["key"] for a in profile_awards(rows, [], {})]
        self.assertEqual([a["key"] for a in profile_awards([], shown, {})], keys)
        twice = [dict(kind="fan", label=f"Biggest fan of {name}") for name in ("Dave", "Erin")]
        self.assertEqual([a["key"] for a in profile_awards([], twice, {})], ["fan", "Biggest fan of Erin"])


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
        fan = self.p.profileAwards[-1]
        self.assertEqual(fan["detail"], "Bob Turner · 25 hours")
        self.assertEqual(fan["fan"], {"id": "u-bob", "username": "Bob Turner"})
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
                function plain(text) { return text }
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

    def test_the_square_under_the_remote_says_what_it_is_for(self):
        months = [f"2026-{i:02}" for i in range(9, 0, -1)]
        rows = [
            {"title": "Runner-up", "kind": "board", "rank": 2, "id": "alltime", "board": "All time"},
            {"title": "Monthly champion", "kind": "months", "id": "past", "rank": 1, "gold": months},
        ]
        self.p._boards["people"]["u-bob"]["rows"] = rows
        self.p.profile("u-bob")
        window = self.window()
        awards = window.findChild(QQuickItem, "awards")

        def ask(code):
            return QQmlExpression(self.engine.contextForObject(awards), awards, code).evaluate()[0]

        def words():
            return [ask("about.award.title"), ask("about.award.detail")]

        def squares(code):
            return [ask(f"rows.itemAt({i}).{code}") for i in range(ask("rows.count"))]

        # The first, until another is chosen.
        self.assertEqual(words(), ["Runner-up", "All time · 0m"])
        self.assertEqual(squares("picked"), [True, False])
        self.assertEqual(squares("award.count"), [1, 9])
        ask("rows.itemAt(1).forceActiveFocus()")
        dates = "2026: Sep, Aug, Jul, Jun, May, Apr, Mar, Feb, Jan"
        self.assertEqual(words(), ["Monthly champion", dates])
        # New figures leave the remote where it is.
        rows[1]["gold"] = ["2026-10", *months]
        self.p._notify()
        QTest.qWait(20)
        self.assertEqual(squares("activeFocus"), [False, True])
        self.assertEqual(words(), ["Monthly champion", dates.replace("Sep", "Oct, Sep")])
        # An only award stands beside its words and is not chosen.
        self.p._boards["people"]["u-bob"]["rows"] = rows[:1]
        self.p._notify()
        QTest.qWait(20)
        self.assertEqual(words(), ["Runner-up", "All time · 0m"])
        self.assertEqual(squares("picked"), [False])
        self.assertGreater(ask("about.x"), squares("width")[0])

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
