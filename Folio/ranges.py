# SPDX-License-Identifier: AGPL-3.0-or-later
import folio as F
from words import tr as L
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QLineEdit,
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QPushButton,
    QMenu,
    QLabel,
)


def compact(ids):
    nums = list(dict.fromkeys(int(i) + 1 for i in ids))
    groups = []
    for i in nums:
        if groups and i == groups[-1][1] + 1:
            groups[-1][1] = i
        else:
            groups.append([i, i])
    return ",".join(str(x) if x == y else f"{x}-{y}" for x, y in groups)


class PageRange(QWidget):
    validChanged = Signal(bool)

    def __init__(self, n, current=0, value="", parent=None):
        super().__init__(parent)
        self.n = n
        self.current = current
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(4)
        r = QHBoxLayout()
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(5)
        self.field = QLineEdit(str(value))
        self.field.setClearButtonEnabled(True)
        self.field.setLayoutDirection(Qt.LeftToRight)
        self.field.setPlaceholderText(L("All pages   ·   e.g. 1-3,5,8-9"))
        self.field.setToolTip(L("Use commas to skip pages. Leave blank for all pages."))
        self.field.setAccessibleName(L("Page numbers and ranges"))
        self.presets = QPushButton(L("Choose"))
        self.presets.setCursor(Qt.PointingHandCursor)
        self.presets.setAccessibleDescription(L("All, current, odd or even pages"))
        self.menu = QMenu(self.presets)
        self.presets.setMenu(self.menu)
        self.presets.setAutoDefault(False)
        for name, key in [
            ("All pages", "all"),
            ("Current page", "current"),
            ("Odd pages", "odd"),
            ("Even pages", "even"),
            ("From current to end", "end"),
        ]:
            item = self.menu.addAction(L(name))
            item.setEnabled(n > 1 or key != "even")
            item.triggered.connect(lambda _, key=key: self.preset(key))
        r.addWidget(self.field, 1)
        r.addWidget(self.presets)
        l.addLayout(r)
        self.info = QLabel()
        self.info.setObjectName("muted")
        self.info.setWordWrap(True)
        l.addWidget(self.info)
        self.field.textChanged.connect(self.validate)
        self.validate()

    def preset(self, key):
        value = {
            "current": str(self.current + 1),
            "end": f"{self.current + 1}-{self.n}",
            "odd": L("odd"),
            "even": L("even"),
            "all": "",
        }[key]
        self.field.setText(value)
        self.field.selectAll()
        self.field.setFocus()

    def text(self):
        return self.field.text().strip()

    def validate(self, *a):
        try:
            self.ids = F.pages(self.text(), self.n)
            self.valid = True
            m = len(self.ids)
            self.info.setText(
                L("{m} of {n} selected    ·    Example  1-3,5,8-9").format(
                    m=f"{m:,}", n=f"{self.n:,}"
                )
            )
            self.info.setStyleSheet("")
        except ValueError as e:
            self.info.setText(L(str(e)))
            self.info.setStyleSheet("color:#dc543d")
            self.valid = False
            self.ids = []
        self.validChanged.emit(self.valid)
