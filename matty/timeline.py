"""Incremental Qt view of the current conversation's decorated posts."""

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, Slot


class TimelineModel(QAbstractListModel):
    POST = int(Qt.UserRole) + 1

    def __init__(self, client):
        super().__init__(client)
        self._rows = []
        self._indices = {}
        client.timeline.connect(self.sync)

    def roleNames(self):
        return {self.POST: b"entry"}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.DisplayRole):
        i = index.row()
        if role != self.POST or not (0 <= i < len(self._rows)):
            return None
        # The day separator uses local time in Qt. Do not fetch the entire
        # Python post list to determine the previous date on each row reuse.
        prior = self._rows[i - 1].get("create_at", 0) if i else 0
        return dict(self._rows[i], previousStamp=prior)

    @Slot(str, result=int)
    def locate(self, post_id):
        return self._indices.get(post_id, -1)

    @Slot()
    def sync(self):
        rows = self.parent().posts
        old = self._rows
        indices = {row["id"]: i for i, row in enumerate(rows)}
        # Preserve the selected row while paging in history or appending
        # arrivals. A reset would temporarily move the cursor to index 0,
        # where a queued key repeat could select an unrelated post.
        kept = len(old)
        added = len(rows) - kept
        offset = indices.get(old[0]["id"], -1) if old else -1
        if (
            not kept
            or added < 0
            or offset not in (0, added)
            or any(indices.get(row["id"]) != i + offset for i, row in enumerate(old))
        ):
            self.beginResetModel()
            self._rows, self._indices = rows, indices
            self.endResetModel()
            return
        if added:
            first = 0 if offset else kept
            self.beginInsertRows(QModelIndex(), first, first + added - 1)
        self._rows, self._indices = rows, indices
        if added:
            self.endInsertRows()

        prior_changed = bool(offset)
        for i, a in enumerate(old, offset):
            b = rows[i]
            if a != b or prior_changed:
                idx = self.index(i)
                self.dataChanged.emit(idx, idx, [self.POST])
            prior_changed = a.get("create_at") != b.get("create_at")
