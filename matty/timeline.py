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
        self._indices = {row["id"]: i for i, row in enumerate(rows)}
        # Keep visible delegates alive as messages arrive. A channel switch,
        # page replacement or deletion is restored by ID in Chat.qml.
        kept = len(old)
        if not kept or len(rows) < kept or any(a["id"] != b["id"] for a, b in zip(old, rows)):
            self.beginResetModel()
            self._rows = rows
            self.endResetModel()
            return
        if len(rows) > kept:
            self.beginInsertRows(QModelIndex(), kept, len(rows) - 1)
        self._rows = rows
        if len(rows) > kept:
            self.endInsertRows()

        prior_changed = False
        for i, (a, b) in enumerate(zip(old, rows)):
            if a != b or prior_changed:
                idx = self.index(i)
                self.dataChanged.emit(idx, idx, [self.POST])
            prior_changed = a.get("create_at") != b.get("create_at")
