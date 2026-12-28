"""Verify that newer posts leave visible rows and the selected post intact."""

import unittest

from PySide6.QtCore import QObject, QPersistentModelIndex, Signal

from matty.timeline import TimelineModel


class Conversation(QObject):
    timeline = Signal()

    def show(self, rows):
        self.posts = rows
        self.timeline.emit()


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.source = Conversation()
        self.model = TimelineModel(self.source)
        self.rows = [dict(id=str(n), create_at=n * 1000, message="hello") for n in range(4)]
        self.source.show(self.rows)
        self.selected = QPersistentModelIndex(self.model.index(2))
        self.changed = []
        self.model.dataChanged.connect(lambda first, last, roles: self.changed.append(first.row()))

    def test_arrival_and_edit_retain_selection(self):
        inserted = []
        self.model.rowsInserted.connect(lambda parent, start, end: inserted.append((start, end)))
        self.source.show(self.rows + [dict(id="new", create_at=9999)])
        self.assertEqual(inserted, [(4, 4)])
        self.assertEqual(self.model.locate("new"), 4)
        self.assertEqual(self.changed, [])
        self.source.show([dict(r, message="edited") if r["id"] == "2" else r for r in self.source.posts])
        self.assertEqual(self.changed, [2])
        self.assertEqual(self.selected.data(TimelineModel.POST)["message"], "edited")

    def test_separator_receives_previous_timestamp(self):
        self.assertEqual(self.selected.data(TimelineModel.POST)["previousStamp"], 1000)
        self.assertNotIn("previousStamp", self.rows[2])
        self.source.show([dict(r, create_at=1200) if r["id"] == "1" else r for r in self.rows])
        self.assertEqual(self.changed, [1, 2])
        self.assertEqual(self.selected.data(TimelineModel.POST)["previousStamp"], 1200)

    def test_history_prepended_keeps_selection_and_updates_separator(self):
        inserted = []
        self.model.rowsInserted.connect(lambda parent, start, end: inserted.append((start, end)))
        self.source.show([dict(id="older", create_at=-1000), *self.rows])
        self.assertEqual(inserted, [(0, 0)])
        self.assertEqual(self.selected.row(), 3)
        self.assertEqual(self.selected.data(TimelineModel.POST)["id"], "2")
        self.assertEqual(self.model.locate("2"), 3)
        self.assertEqual(self.changed, [1])
        self.assertEqual(self.model.index(1).data(TimelineModel.POST)["previousStamp"], -1000)

    def test_history_replacement_and_logout_rebuild_index(self):
        self.source.show([dict(id="older", create_at=-1000), *self.rows[1:]])
        self.assertFalse(self.selected.isValid())
        self.assertEqual(self.model.locate("2"), 2)
        self.source.show(self.rows[1:])
        self.assertEqual(self.model.locate("2"), 1)
        self.assertEqual(self.model.locate("older"), -1)
        self.source.show([])
        self.assertEqual(self.model.rowCount(), 0)
        self.assertEqual(self.model.locate("2"), -1)

    def test_closing_rows_stay_until_released(self):
        leaving = []
        self.model.leaving.connect(lambda: leaving.append(self.model.rowCount()))
        self.model.linger = True
        self.source.show([])
        self.assertEqual(leaving, [4])
        self.assertEqual(self.model.rowCount(), 4)
        # Nothing moves under the picture, and the newest state wins.
        self.source.show([dict(id="next", create_at=1)])
        self.source.show([dict(id="next", create_at=1), dict(id="last", create_at=2)])
        self.assertEqual(leaving, [4])
        self.assertEqual(self.model.locate("next"), -1)
        self.model.release()
        self.assertEqual(self.model.rowCount(), 2)
        self.assertEqual(self.model.locate("last"), 1)

        # A chat without posts has nothing to keep.
        self.source.show([])
        self.model.release()
        self.assertEqual(self.model.rowCount(), 0)
        self.source.show([])
        self.assertEqual(len(leaving), 2)

        self.source.show(self.rows)
        self.source.show([])
        self.model.linger = False
        self.assertEqual(self.model.rowCount(), 0)
        self.source.show(self.rows)
        self.source.show([])
        self.assertEqual(self.model.rowCount(), 0)
        self.assertEqual(len(leaving), 3)
