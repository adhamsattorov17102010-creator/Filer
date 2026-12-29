# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lazy word review with a zoomed crop, keyboard editing and reversible filters."""

from words import tr as L
from PySide6.QtCore import (
    Qt,
    QModelIndex,
    QAbstractTableModel,
    QTimer,
    QRectF,
    QItemSelectionModel,
)
from PySide6.QtGui import QPainter, QPixmap, QColor, QPen
from PySide6.QtWidgets import (
    QTableView,
    QHeaderView,
    QLineEdit,
    QLabel,
    QCheckBox,
    QAbstractItemView,
)
import desktop as D
import studio as S
from folio import f


class Words(QAbstractTableModel):
    def __init__(self, records, headers, parent=None):
        super().__init__(parent)
        self.records = records
        self.headers = headers
        self.indices = range(len(records))
        self.skip = set()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.indices)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole:
            return (
                self.headers[section]
                if orientation == Qt.Horizontal
                else str(section + 1)
            )

    def flags(self, index):
        flags = super().flags(index)
        if index.column() == 0:
            return flags | Qt.ItemIsUserCheckable
        if index.column() == 1:
            return flags | Qt.ItemIsEditable
        return flags

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self.indices):
            return
        i = self.indices[index.row()]
        row = self.records[i]
        col = index.column()
        if role == Qt.CheckStateRole and col == 0:
            return Qt.Unchecked if i in self.skip else Qt.Checked
        if role in (Qt.DisplayRole, Qt.EditRole, Qt.ToolTipRole):
            return "Edited" if col == 3 and row[1] != row[4] else str(row[col])

    def setData(self, index, value, role=Qt.EditRole):
        if not index.isValid() or index.row() >= len(self.indices):
            return False
        i = self.indices[index.row()]
        if index.column() == 1 and role == Qt.EditRole:
            self.records[i][1] = str(value).strip()
            self.dataChanged.emit(index, self.index(index.row(), 3))
        elif index.column() == 0 and role == Qt.CheckStateRole:
            (
                self.skip.discard
                if value in (Qt.Checked, Qt.Checked.value)
                else self.skip.add
            )(i)
            self.dataChanged.emit(index, index)
        else:
            return False
        return True

    def filter(self, value, uncertain):
        value = value.strip().casefold()
        updated = (
            range(len(self.records))
            if not (value or uncertain)
            else [
                i
                for i, row in enumerate(self.records)
                if (not uncertain or row[3])
                and (
                    not value
                    or value in row[1].casefold()
                    or value in row[4].casefold()
                )
            ]
        )
        self.beginResetModel()
        self.indices = updated
        self.endResetModel()

    def choose(self, on):
        if on:
            self.skip.difference_update(self.indices)
        else:
            self.skip.update(self.indices)
        if len(self.indices):
            self.dataChanged.emit(
                self.index(0, 0), self.index(len(self.indices) - 1, 0)
            )

    def picked(self):
        return [r for i, r in enumerate(self.records) if i not in self.skip]


def show(w, title, meta, rec):
    d, l = S.dialog(w, title, 905, 706)
    top, row = D.box(row=True, gap=10)
    search = QLineEdit()
    search.setPlaceholderText(L("Find original or corrected words"))
    search.setClearButtonEnabled(True)
    row.addWidget(search, 1)
    uncertain = QCheckBox(L("Needs review"))
    row.addWidget(uncertain)
    count = QLabel()
    row.addWidget(count)
    l.addWidget(top)
    view = QLabel()
    view.setAlignment(Qt.AlignCenter)
    view.setMinimumHeight(84)
    view.setMaximumHeight(138)
    view.setAccessibleName(L("Selected word in the original scan"))
    l.addWidget(view)
    grid = QTableView()
    model = Words(rec, meta["headers"], grid)
    grid.setModel(model)
    grid.setSelectionBehavior(QAbstractItemView.SelectRows)
    grid.setSelectionMode(QAbstractItemView.SingleSelection)
    grid.verticalHeader().hide()
    grid.verticalHeader().setDefaultSectionSize(32)
    grid.setAlternatingRowColors(True)
    for j, size in enumerate((83, 200, 110, 94, 190)):
        grid.setColumnWidth(j, size)
    for j in (1, 4):
        grid.horizontalHeader().setSectionResizeMode(j, QHeaderView.Stretch)
    l.addWidget(grid, 1)
    S.hint(
        l,
        meta["note"].strip()
        + " Filters change the rows you see. All checked words are included.",
    )
    bar = S.buttons(l, d, meta["action"])
    for label, on in (("Check shown", True), ("Uncheck shown", False)):
        bar.insertWidget(0, D.btn(label, None, lambda state=on: model.choose(state)))

    def summary(*_):
        count.setText(
            f"{len(model.indices):,} shown   ·   {len(rec) - len(model.skip):,} checked"
        )

    def thumb():
        index = grid.currentIndex()
        if not index.isValid() or index.row() >= len(model.indices):
            view.clear()
            return
        data = rec[model.indices[index.row()]]
        try:
            p = w.doc[data[0] - 1]
            r = f.Rect(data[-1]) * p.rotation_matrix
            h = max(6, r.height)
            clip = (r + (-h * 4, -h * 0.68, h * 4, h * 0.68)) & p.rect
            z = min(5, max(80, view.width() - 12) / clip.width, 116 / clip.height)
            im = D.image(p, z, clip, annots=False)
            area = QRectF(
                (r.x0 - clip.x0) * z, (r.y0 - clip.y0) * z, r.width * z, r.height * z
            )
            q = QPainter(im)
            q.setPen(QPen(QColor("#2073dd"), 1.8))
            q.drawRect(area.adjusted(-2, -2, 2, 2))
            q.end()
            view.setPixmap(QPixmap.fromImage(im))
        except Exception:
            view.setText(L("Page preview unavailable"))

    paint = QTimer(d)
    paint.setSingleShot(True)
    paint.timeout.connect(thumb)
    grid.selectionModel().currentRowChanged.connect(lambda *_: paint.start(65))

    def refresh():
        model.filter(search.text(), uncertain.isChecked())
        grid.setCurrentIndex(model.index(0, 1))
        summary()
        paint.start(65)

    timer = QTimer(d)
    timer.setSingleShot(True)
    timer.timeout.connect(refresh)
    search.textChanged.connect(lambda *_: timer.start(160))
    uncertain.toggled.connect(refresh)
    model.dataChanged.connect(summary)
    refresh()
    ok = d.exec()
    answer = model.picked() if ok else None
    d.deleteLater()
    return answer
