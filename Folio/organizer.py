# SPDX-License-Identifier: AGPL-3.0-or-later
"""Page overview with thumbnail actions and a staged, reversible page list."""

from words import tr as L
import sys, json, tempfile, shutil
from pathlib import Path
from collections import OrderedDict
from functools import partial
from PySide6.QtWidgets import (
    QDialog,
    QAbstractScrollArea,
    QPushButton,
    QSlider,
    QSizePolicy,
    QMenu,
    QFileDialog,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QLabel,
    QComboBox,
    QSpinBox,
)
from PySide6.QtCore import Qt, QTimer, QSize, QPoint, QRect, QProcess, QEvent
from PySide6.QtGui import (
    QPainter,
    QColor,
    QPen,
    QPixmap,
    QTransform,
    QShortcut,
    QKeySequence,
)
import folio as F
import saveguard
from folio import f
from ranges import compact, PageRange
import desktop as D


class Grid(QAbstractScrollArea):
    motion_role = "organizer"
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.cell = 166
        self.hover = None
        self.gesture = None
        self.cursorpos = None
        self.dragging = False
        self.drop_at = 0
        self.anchor = 0
        self.previews = OrderedDict()
        self.pending = set()
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.render_one)
        self.hold = QTimer(self)
        self.hold.setSingleShot(True)
        self.hold.timeout.connect(self.lift)
        self.scrolltimer = QTimer(self)
        self.scrolltimer.timeout.connect(self.scroll_edge)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setAccessibleName(
            "Pages. Use arrows, Shift to select, Control D to copy and Delete to remove."
        )
        self.verticalScrollBar().setSingleStep(58)
        self.viewport().setMouseTracking(True)
        self.viewport().setAttribute(Qt.WA_Hover)
        self.icon_hover = D.IconHover.watch(self.viewport(), regions=True)
        self.verticalScrollBar().valueChanged.connect(self.clear_hover)
        self.setMinimumHeight(165)
        self.recalc()

    def recalc(self):
        w = max(110, self.viewport().width() - 22)
        self.cols = max(1, w // self.cell)
        self.widthcell = w // self.cols
        self.heightcell = round(self.cell * 1.35)
        self.xpad = (self.viewport().width() - self.cols * self.widthcell) // 2
        rows = (len(self.owner.rows) + self.cols - 1) // self.cols
        self.verticalScrollBar().setRange(
            0, max(0, rows * self.heightcell + 24 - self.viewport().height())
        )
        self.verticalScrollBar().setPageStep(self.viewport().height())
        self.viewport().update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.recalc()

    def set_size(self, n):
        self.cell = n
        self.recalc()
        if self.owner.sel:
            self.ensure(min(self.owner.sel))

    def rect_for(self, i):
        y = 12 + i // self.cols * self.heightcell - self.verticalScrollBar().value()
        return QRect(
            self.xpad + (i % self.cols) * self.widthcell + 5,
            y + 5,
            self.widthcell - 10,
            self.heightcell - 10,
        )

    def ensure(self, i):
        r = self.rect_for(i)
        bar = self.verticalScrollBar()
        if r.top() < 0:
            bar.setValue(bar.value() + r.top() - 12)
        elif r.bottom() > self.viewport().height():
            bar.setValue(bar.value() + r.bottom() - self.viewport().height() + 12)
        self.viewport().update()

    def render_one(self):
        if not self.pending or not self.isVisible():
            return
        key = self.pending.pop()
        src, num, rot = key
        try:
            page = self.owner.docs[src][num]
            scale = min(440 / max(page.rect.width, page.rect.height), 3.0)
            pm = QPixmap.fromImage(D.image(page, scale))
            if rot:
                pm = pm.transformed(QTransform().rotate(rot))
            self.previews[key] = pm
        except Exception:
            self.previews[key] = None
        while len(self.previews) > 100:
            self.previews.popitem(last=False)
        self.viewport().update()
        if self.pending:
            self.delay.start(1)

    def controls(self, r):
        return [
            QRect(r.right() - 81 + k * 25, r.bottom() - 32, 24, 24) for k in range(3)
        ]

    def paintEvent(self, event):
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.viewport().rect(), QColor(D.bg))
        self.pending.clear()
        start = (
            max(0, (self.verticalScrollBar().value() - 12) // self.heightcell)
            * self.cols
        )
        end = min(
            len(self.owner.rows),
            start + self.cols * (3 + self.viewport().height() // self.heightcell),
        )
        for i in range(start, end):
            key = self.owner.rows[i]
            source, num, rot = key
            r = self.rect_for(i)
            if not self.viewport().rect().intersects(r):
                continue
            selected = i in self.owner.sel
            over = self.hover and self.hover[0] == i
            p.setPen(
                QPen(
                    QColor(D.accent if selected or over else D.border),
                    2 if selected else 1,
                )
            )
            p.setBrush(QColor(D.tint if selected else D.card))
            p.drawRoundedRect(r, 9, 9)
            box = r.adjusted(12, 10, -12, -61 if len(self.owner.docs) > 1 else -42)
            if key in self.previews:
                pm = self.previews[key]
                self.previews.move_to_end(key)
                if pm:
                    dest = QRect(
                        QPoint(), pm.size().scaled(box.size(), Qt.KeepAspectRatio)
                    )
                    dest.moveCenter(box.center())
                    p.fillRect(dest.adjusted(-1, -1, 1, 2), QColor(D.border))
                    p.drawPixmap(dest, pm)
                else:
                    p.setPen(QColor(D.muted))
                    p.drawText(box, Qt.AlignCenter, "No preview")
            else:
                p.fillRect(box, QColor(D.bg))
                self.pending.add(key)
            if len(self.owner.docs) > 1:
                cap = QRect(box.x(), box.bottom() + 3, box.width(), 19)
                p.fillRect(cap, QColor(D.card))
                p.setPen(QColor(D.muted))
                hint = Path(self.owner.names[source]).stem + f"  ·  {num + 1}"
                p.drawText(
                    cap,
                    Qt.AlignCenter,
                    p.fontMetrics().elidedText(hint, Qt.ElideMiddle, cap.width() - 4),
                )
            p.setPen(QColor(D.accent if selected else D.ink))
            p.drawText(
                QRect(r.x() + 10, r.bottom() - 32, max(24, r.width() - 92), 24),
                Qt.AlignVCenter | Qt.AlignLeft,
                str(i + 1),
            )
            for idx, rc in enumerate(self.controls(r)):
                hot = over and self.hover[1] == idx
                if hot:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(D.border))
                    p.drawRoundedRect(rc, 6, 6)
                col = "#e45145" if idx == 2 and hot else D.accent if hot else D.ink
                D.icon(("Copy", "RotateCw", "Trash2")[idx], col).paint(
                    p, rc.adjusted(4, 4, -4, -4)
                )
            if self.dragging and selected:
                p.fillRect(r.adjusted(3, 3, -3, -3), QColor("#36536af4"))
        if self.dragging:
            j = self.drop_at
            endrow = j == len(self.owner.rows) and j > 0 and j % self.cols == 0
            r = self.rect_for(j - 1 if endrow else j)
            x = r.right() + 5 if endrow else r.left() - 5
            p.setPen(QPen(QColor(D.accent), 4))
            p.drawLine(x, r.top() + 2, x, r.bottom() - 2)
            cap = QRect(self.cursorpos + QPoint(9, 7), QSize(108, 32))
            cap.moveLeft(min(max(0, cap.x()), self.viewport().width() - 108))
            cap.moveTop(min(max(0, cap.y()), self.viewport().height() - 32))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(D.solid))
            p.drawRoundedRect(cap, 8, 8)
            p.setPen(Qt.white)
            p.drawText(
                cap,
                Qt.AlignCenter,
                f"Move {len(self.owner.sel)}  →  {self.target() + 1}",
            )
        p.end()
        if self.pending and not self.delay.isActive():
            self.delay.start(1)

    def target(self):
        return self.drop_at - sum(i < self.drop_at for i in self.owner.sel)

    def cell_at(self, pos):
        col = (pos.x() - self.xpad) // self.widthcell
        row = (pos.y() - 12 + self.verticalScrollBar().value()) // self.heightcell
        i = row * self.cols + col
        if not (0 <= col < self.cols and 0 <= i < len(self.owner.rows)):
            return (-1, -1)
        rc = self.rect_for(i)
        if not rc.contains(pos):
            return (-1, -1)
        for k, rect in enumerate(self.controls(rc)):
            if rect.contains(pos):
                return (i, k)
        return i, -1

    def mousePressEvent(self, e):
        self.setFocus()
        i, action = self.cell_at(e.pos())
        if i < 0:
            return
        if e.button() == Qt.RightButton:
            if i not in self.owner.sel:
                self.owner.select([i])
            return self.owner.context(e.globalPosition().toPoint())
        if e.button() != Qt.LeftButton:
            return
        if action != -1:
            self.gesture = (i, action, e.pos(), False)
            return
        current = i in self.owner.sel
        if e.modifiers() & Qt.ShiftModifier:
            self.owner.select(range(min(i, self.anchor), max(i, self.anchor) + 1))
            return
        if e.modifiers() & Qt.ControlModifier:
            self.anchor = i
            self.owner.select(self.owner.sel ^ {i})
            return
        if not current:
            self.owner.select([i])
        self.anchor = i
        self.gesture = (i, -1, e.pos(), current)
        self.cursorpos = e.pos()
        self.hold.start(260)

    def lift(self):
        if not self.gesture or self.gesture[1] != -1:
            return
        self.dragging = True
        self.viewport().setCursor(Qt.ClosedHandCursor)
        self.scrolltimer.start(35)
        self.mark_drop(self.cursorpos)

    def mark_drop(self, pos):
        row = max(
            0, (pos.y() + self.verticalScrollBar().value() - 12) // self.heightcell
        )
        col = max(
            0,
            min(
                self.cols,
                int((pos.x() - self.xpad + self.widthcell / 2) // self.widthcell),
            ),
        )
        self.drop_at = max(0, min(len(self.owner.rows), row * self.cols + col))
        self.viewport().update()

    def scroll_edge(self):
        if not self.dragging:
            return
        y = self.cursorpos.y()
        delta = -22 if y < 26 else 22 if y > self.viewport().height() - 26 else 0
        if delta:
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() + delta)
            self.mark_drop(self.cursorpos)

    def clear_hover(self):
        if self.icon_hover.source is self.viewport():
            self.icon_hover.dismiss()
        self.hover = None
        self.viewport().setToolTip("")
        self.viewport().update()

    def viewportEvent(self, event):
        if event.type() in (QEvent.Leave, QEvent.Hide, QEvent.Resize) and hasattr(self, "icon_hover"):
            self.clear_hover()
        return super().viewportEvent(event)

    def mouseMoveEvent(self, e):
        pos = e.pos()
        self.cursorpos = pos
        if self.gesture and self.gesture[1] == -1:
            if not self.dragging and (pos - self.gesture[2]).manhattanLength() >= 8:
                self.lift()
            if self.dragging:
                self.mark_drop(pos)
            return
        hover = self.cell_at(pos)
        if hover != self.hover:
            self.hover = hover
            idx, k = hover
            self.viewport().setCursor(
                Qt.PointingHandCursor
                if k >= 0
                else Qt.OpenHandCursor
                if idx >= 0
                else Qt.ArrowCursor
            )
            if k >= 0:
                self.viewport().setToolTip("")
                icon = self.controls(self.rect_for(idx))[k]
                title = ("Duplicate page", "Rotate clockwise", "Delete page")[k]
                self.icon_hover.request(self.viewport(), icon, L(title))
            else:
                if self.icon_hover.source is self.viewport():
                    self.icon_hover.dismiss()
                self.viewport().setToolTip(
                    ""
                    if idx < 0
                    else f"Page {idx + 1}   ·   {self.owner.names[self.owner.rows[idx][0]]}   ·   Hold and drag to move"
                )
            self.viewport().update()

    def cancel_drag(self):
        self.hold.stop()
        self.scrolltimer.stop()
        self.gesture = None
        self.dragging = False
        self.viewport().unsetCursor()
        self.viewport().update()

    def mouseReleaseEvent(self, e):
        if not self.gesture:
            return
        i, k, pos, was = self.gesture
        active = self.dragging
        if active:
            self.mark_drop(e.pos())
        self.cancel_drag()
        if active:
            return self.owner.move_selected(self.target())
        if k >= 0 and self.cell_at(e.pos()) == (i, k):
            return (self.owner.copy_pages, self.owner.rotate, self.owner.delete)[k]([i])
        if k < 0 and was:
            self.owner.select([i])

    def mouseDoubleClickEvent(self, e):
        self.cancel_drag()
        i, a = self.cell_at(e.pos())
        if i >= 0 and a < 0:
            self.owner.preview(i)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        self.owner.add_files(files)
        e.acceptProposedAction()

    def keyPressEvent(self, e):
        key = e.key()
        if key in (Qt.Key_Backspace, Qt.Key_Delete):
            return self.owner.delete()
        if key == Qt.Key_Escape and self.dragging:
            return self.cancel_drag()
        if key == Qt.Key_A and e.modifiers() & Qt.ControlModifier:
            return self.owner.select(range(len(self.owner.rows)))
        if key == Qt.Key_D and e.modifiers() & Qt.ControlModifier:
            return self.owner.copy_pages()
        if key in (Qt.Key_Return, Qt.Key_Space) and self.owner.sel:
            return self.owner.preview(min(self.owner.sel))
        jumps = {
            Qt.Key_Left: -1,
            Qt.Key_Right: 1,
            Qt.Key_Up: -self.cols,
            Qt.Key_Down: self.cols,
        }
        if key in jumps:
            x = max(0, min(len(self.owner.rows) - 1, self.anchor + jumps[key]))
            if e.modifiers() & Qt.ShiftModifier:
                self.owner.select(self.owner.sel | {x})
            else:
                self.owner.select([x])
            self.anchor = x
            self.ensure(x)
        else:
            super().keyPressEvent(e)


class Organizer(QDialog):
    def __init__(self, window, kind="organize", paths=None):
        super().__init__(window)
        self.w = window
        self.v = window.v
        self.rev = self.v["rev"]
        self.docs = [window.doc]
        self.names = [self.v["name"]]
        self.secure = [self.v["encrypted"]]
        self.rows = [(0, i, 0) for i in range(len(window.doc))]
        self.initial = self.rows[:]
        self.kind = kind
        self.sel = set()
        self.past = []
        self.future = []
        self.proc = None
        self.stage = None
        self.aborted = False
        self.setWindowTitle(L("Organize pages") + "   ·   " + self.v["name"])
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        _, outer = D.box(self, gap=0)
        self.body, l = D.box(gap=0)
        outer.addWidget(self.body, 1)
        head, r = D.box(row=True, pad=10, gap=5)
        l.addWidget(head)
        r.addWidget(D.label("Organize pages", "panelTitle"))
        self.total = D.label("", "muted")
        r.addWidget(self.total)
        r.addStretch()
        self.back = D.btn(
            "", "Undo2", lambda: self.undo(False), "", "Undo grid change   Ctrl+Z"
        )
        self.forward = D.btn(
            "", "Redo2", lambda: self.undo(True), "", "Redo grid change   Ctrl+Y"
        )
        r.addWidget(self.back)
        r.addWidget(self.forward)
        r.addSpacing(8)
        self.addbtn = D.btn(
            "Add files",
            "FilePlus2",
            self.browse,
            "primary" if kind == "merge" else "",
            "Append pages from files",
        )
        r.addWidget(self.addbtn)
        self.tabs = D.btn(
            "From tab", "Files", self.from_tab, "", "Append pages from another open tab"
        )
        self.tabs.setEnabled(len(window.files) > 1)
        r.addWidget(self.tabs)

        line, r = D.box(row=True, pad=8, gap=3)
        l.addWidget(line)
        r.addWidget(D.label(L("Pages")))
        self.input = QLineEdit()
        self.input.setAccessibleName(L("Select page numbers"))
        self.input.setPlaceholderText("1-3,5,8-9")
        self.input.setLayoutDirection(Qt.LeftToRight)
        self.input.setToolTip(L("All pages, odd, even, or 1-3,5,8-9"))
        self.input.setClearButtonEnabled(True)
        self.input.setMinimumWidth(85)
        self.input.setMaximumWidth(255)
        self.input.textEdited.connect(self.typed)
        self.input.returnPressed.connect(self.locate)
        r.addWidget(self.input, 1)
        self.all = D.btn(
            "",
            "ListFilter",
            self.choose_selection,
            "",
            "Select pages",
        )
        self.all.setAccessibleDescription(L("All, odd, even, invert or clear selection"))
        r.addWidget(self.all)
        r.addStretch(1)
        self.buttons = {}
        for key, name, ic, fn, tip in [
            ("copy", "", "Copy", self.copy_pages, "Duplicate selected pages   Ctrl+D"),
            ("rotate", "", "RotateCw", self.rotate, "Rotate selected pages"),
            ("move", "", "Move", self.move_to, "Move selection to a page number"),
            ("delete", "Delete", "Trash2", self.delete, "Delete selected pages   Del"),
            (
                "extract",
                "Extract",
                "FileOutput",
                self.extract,
                "Save selected pages in a PDF",
            ),
            (
                "split",
                "Split",
                "Scissors",
                self.split,
                "Split selected pages into separate PDFs",
            ),
        ]:
            b = D.btn(name, ic, fn, "primary" if key == kind else "", tip)
            self.buttons[key] = b
            r.addWidget(b)
        self.grid = Grid(self)
        l.addWidget(self.grid, 1)
        foot, r = D.box(row=True, pad=9, gap=8)
        l.addWidget(foot)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(126, 290)
        slider.setValue(self.grid.cell)
        slider.setFixedWidth(94)
        slider.setToolTip(L("Thumbnail size"))
        slider.setAccessibleName(L("Thumbnail size"))
        slider.valueChanged.connect(self.grid.set_size)
        r.addWidget(slider)
        self.status = D.label("", "muted")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status.setWordWrap(True)
        r.addWidget(self.status, 1)
        self.cancelbtn = D.btn("Cancel", None, self.reject)
        self.applybtn = D.btn("Apply", "Check", self.apply, "primary")
        r.addWidget(self.cancelbtn)
        r.addWidget(self.applybtn)
        self.busy, r = D.box(row=True, pad=10)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(8)
        self.progress.setTextVisible(False)
        self.activity = D.label("Preparing pages…")
        r.addWidget(self.activity)
        r.addWidget(self.progress, 1)
        r.addWidget(D.btn("Cancel task", None, self.abort))
        self.busy.hide()
        outer.addWidget(self.busy)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        for key, action in [
            ("Ctrl+Z", lambda: self.undo(False)),
            ("Ctrl+Y", lambda: self.undo(True)),
            ("Ctrl+Shift+S", self.extract),
        ]:
            sc = QShortcut(QKeySequence(key), self)
            sc.activated.connect(action)
        self.grid.anchor = window.i
        self.select(range(len(self.rows)) if kind == "split" else [window.i])
        size = window.size().boundedTo(window.screen().availableGeometry().size())
        self.resize(
            max(655, min(1360, size.width() - 28)),
            max(405, min(940, size.height() - 30)),
        )
        self.grid.setFocus()
        if paths:
            self.add_files(paths)
        QTimer.singleShot(0, self.locate)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not hasattr(self, "buttons"):
            return
        small = self.width() < 800 or self.w.px > 15
        for k, b in self.buttons.items():
            if k in ("extract", "delete", "split"):
                b.setText(L(k.capitalize()) if not small or self.kind == k else "")
        self.tabs.setText(L("From tab") if not small else "")

    def changed(self):
        return self.initial != self.rows

    def status_text(self, msg="", error=False):
        self.status.setText(L(msg))
        self.status.setStyleSheet("color:#d04434" if error else "")
        self.status.setToolTip(L(msg))

    def select(self, ids, update=True):
        self.sel = {int(i) for i in ids if 0 <= i < len(self.rows)}
        if update:
            self.input.setText(compact(sorted(self.sel)))
            self.input.setCursorPosition(0)
        self.input.setStyleSheet("")
        self.total.setText(
            L("{m} of {n} selected").format(m=len(self.sel), n=len(self.rows))
        )
        for b in self.buttons.values():
            b.setEnabled(bool(self.sel))
        self.buttons["delete"].setEnabled(
            bool(self.sel) and len(self.sel) < len(self.rows)
        )
        self.back.setEnabled(bool(self.past))
        self.forward.setEnabled(bool(self.future))
        self.applybtn.setText(L("Apply changes" if self.changed() else "Done"))
        self.cancelbtn.setVisible(self.changed())
        self.status_text("Hold and drag to move   ·   Double-click to preview")
        self.grid.viewport().update()

    def typed(self, text):
        try:
            ids = F.pages(text, len(self.rows)) if text.strip() else []
            self.select(ids, False)
            if ids:
                self.grid.ensure(ids[0])
        except ValueError as ex:
            self.select([], False)
            self.input.setStyleSheet("border:1px solid #db5143")
            self.status_text(str(ex), True)

    def locate(self):
        if self.sel:
            self.grid.ensure(min(self.sel))
            self.grid.anchor = min(self.sel)
            self.grid.setFocus()

    def choose_selection(self):
        m = QMenu(self)
        ids = set(range(len(self.rows)))
        for title, data in [
            ("All pages", ids),
            ("Odd pages", range(0, len(self.rows), 2)),
            ("Even pages", range(1, len(self.rows), 2)),
            ("Invert selection", ids - self.sel),
            ("Clear selection", []),
        ]:
            m.addAction(L(title), partial(self.select, data))
        m.exec(self.all.mapToGlobal(QPoint(0, self.all.height())))
        m.deleteLater()

    def context(self, pos):
        m = QMenu(self)
        for text, call in [
            ("Preview", lambda: self.preview(min(self.sel))),
            ("Duplicate", self.copy_pages),
            ("Rotate", self.rotate),
            ("Move to…", self.move_to),
            ("Delete", self.delete),
            ("Extract", self.extract),
            ("Split", self.split),
        ]:
            m.addAction(L(text), lambda checked=False, call=call: call())
        m.exec(pos)
        m.deleteLater()

    def preview(self, i):
        d = QDialog(self)
        d.setWindowTitle(f"Page {i + 1}  ·  {self.names[self.rows[i][0]]}")
        _, l = D.box(d, pad=8)
        src, j, turn = self.rows[i]
        p = self.docs[src][j]
        limit = QSize(max(210, self.width() - 65), max(185, self.height() - 70))
        img = D.image(p, min(3, 2000 / max(p.rect.width, p.rect.height)))
        pm = QPixmap.fromImage(img).transformed(QTransform().rotate(turn))
        lab = QLabel()
        lab.setPixmap(pm.scaled(limit, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        l.addWidget(lab)
        d.exec()
        d.deleteLater()

    def update_rows(self, rows, sel):
        if rows == self.rows:
            return
        self.past.append((self.rows, self.sel.copy()))
        self.past = self.past[-60:]
        self.future = []
        self.rows = rows
        self.grid.recalc()
        self.select(sel)
        self.locate()

    def undo(self, redo=False):
        if self.proc:
            return
        src, dst = (self.future, self.past) if redo else (self.past, self.future)
        if not src:
            return
        dst.append((self.rows, self.sel.copy()))
        self.rows, ids = src.pop()
        self.grid.recalc()
        self.select(ids)
        self.locate()

    def copy_pages(self, ids=None):
        ids = sorted(self.sel if ids is None else ids)
        if not ids:
            return
        where = ids[-1] + 1
        self.update_rows(
            self.rows[:where] + [self.rows[i] for i in ids] + self.rows[where:],
            range(where, where + len(ids)),
        )

    def rotate(self, ids=None):
        ids = set(self.sel if ids is None else ids)
        self.update_rows(
            [
                (a, b, (r + 90) % 360 if i in ids else r)
                for i, (a, b, r) in enumerate(self.rows)
            ],
            ids,
        )

    def delete(self, ids=None):
        ids = set(self.sel if ids is None else ids)
        if not ids:
            return
        if len(ids) >= len(self.rows):
            self.status_text("Keep at least one page.", True)
            return
        new = [v for i, v in enumerate(self.rows) if i not in ids]
        self.update_rows(new, [min(min(ids), len(new) - 1)])

    def move_selected(self, pos):
        if not self.sel:
            return
        pack = [self.rows[i] for i in sorted(self.sel)]
        rest = [row for i, row in enumerate(self.rows) if i not in self.sel]
        pos = max(0, min(len(rest), pos))
        self.update_rows(rest[:pos] + pack + rest[pos:], range(pos, pos + len(pack)))

    def move_to(self):
        if not self.sel:
            return
        from PySide6.QtWidgets import QInputDialog

        n, ok = QInputDialog.getInt(
            self,
            "Move pages",
            "First position after moving",
            min(self.sel) + 1,
            1,
            len(self.rows) - len(self.sel) + 1,
        )
        if ok:
            self.move_selected(n - 1)

    def append(self, doc, name, secure, ids=None):
        src = len(self.docs)
        self.docs.append(doc)
        self.names.append(name)
        self.secure.append(secure)
        return [(src, i, 0) for i in (range(len(doc)) if ids is None else ids)]

    def browse(self):
        self.add_files(
            QFileDialog.getOpenFileNames(self, "Append files", "", D.types)[0]
        )

    def add_files(self, paths):
        add = []
        for path in paths:
            try:
                file = Path(path)
                tab = next(
                    (
                        v
                        for v in self.w.files.values()
                        if v.get("path") == file.absolute()
                    ),
                    None,
                )
                if tab:
                    add += self.append(
                        F.docs[tab["id"]]["d"], tab["name"], tab["encrypted"]
                    )
                    continue
                data = file.read_bytes()
                pwd = ""
                while True:
                    try:
                        doc = F.import_file(file.name, data, pwd)
                        break
                    except ValueError as ex:
                        if "Password" not in str(ex):
                            raise
                        from PySide6.QtWidgets import QInputDialog

                        pwd, ok = QInputDialog.getText(
                            self, "Open protected file", file.name, QLineEdit.Password
                        )
                        if not ok:
                            doc = None
                            break
                if doc:
                    add += self.append(
                        doc, file.name, bool(getattr(doc, "_folio_unlocked", False))
                    )
            except Exception as ex:
                QMessageBox.warning(self, "File skipped", f"{Path(path).name}\n{ex}")
        if add:
            self.update_rows(
                self.rows + add, range(len(self.rows), len(self.rows) + len(add))
            )

    def from_tab(self):
        m = QMenu(self)
        for v in self.w.files.values():
            if v is self.v:
                continue
            a = m.addAction(v["name"].replace("&", "&&"))
            a.triggered.connect(lambda _, v=v: self.add_open(v))
        m.exec(self.tabs.mapToGlobal(QPoint(0, self.tabs.height())))
        m.deleteLater()

    def add_open(self, v):
        src = F.docs[v["id"]]["d"]
        d = QDialog(self)
        d.setWindowTitle(L("Append pages from tab"))
        _, l = D.box(d, pad=16)
        l.addWidget(D.label(v["name"], "panelTitle"))
        rng = PageRange(len(src), v.get("i", 0))
        l.addWidget(rng)
        ok = D.btn("Append pages", "Plus", d.accept, "primary")
        l.addWidget(ok)
        rng.validChanged.connect(ok.setEnabled)
        d.resize(410, 170)
        if d.exec() and rng.valid:
            add = self.append(src, v["name"], v["encrypted"], rng.ids)
            self.update_rows(
                self.rows + add, range(len(self.rows), len(self.rows) + len(add))
            )
        d.deleteLater()

    def safe(self, rows, preserve=False):
        if any(self.secure[k] for k, i, r in rows if not preserve or k != 0):
            return (
                QMessageBox.question(
                    self,
                    "Protected source",
                    "These pages come from a protected file. The destination may have no password. Continue?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                == QMessageBox.Yes
            )
        return True

    def extract(self):
        if not self.sel:
            return
        seq = [self.rows[i] for i in sorted(self.sel)]
        if not self.safe(seq):
            return
        source = self.v.get("path")
        folder = source.parent if source else Path.home()
        suggested = folder / (Path(self.v["name"]).stem + " - extracted.pdf")
        path = QFileDialog.getSaveFileName(
            self, "Extract selected pages", str(suggested), "PDF (*.pdf)"
        )[0]
        if not path:
            return
        dest = Path(path if path.lower().endswith(".pdf") else path + ".pdf")
        if any(saveguard.same(v.get("path"), dest) for v in self.w.all_documents()):
            self.status_text("Select a new file. This PDF is already open.", True)
            return
        if dest != Path(path) and dest.exists():
            self.status_text("This PDF already exists. Choose the full filename to replace it.", True)
            return
        self.run("extract", seq, dest)

    def split(self):
        if not self.sel:
            return
        seq = [self.rows[i] for i in sorted(self.sel)]
        if not self.safe(seq):
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(L("Split selected pages"))
        _, l = D.box(dlg, pad=18, gap=10)
        l.addWidget(D.label("Split into PDFs", "panelTitle"))
        l.addWidget(D.label(L("{m} selected pages").format(m=len(seq)), "muted"))
        method = QComboBox()
        method.addItems(
            [
                L("One file per page"),
                L("One file per continuous range"),
                L("Every N selected pages"),
            ]
        )
        l.addWidget(method)
        n = QSpinBox()
        n.setRange(1, len(seq))
        n.setValue(min(2, len(seq)))
        n.setSuffix(" " + L("Pages").lower())
        l.addWidget(n)
        n.hide()
        note = D.label("", "muted")
        note.setWordWrap(True)
        l.addWidget(note)

        def groups(*a):
            n.setVisible(method.currentIndex() == 2)
            result = self.group_pages(method.currentIndex(), n.value())
            note.setText(
                L(
                    "{n} PDF file(s) will go in a new subfolder. The open PDF stays unchanged."
                ).format(n=len(result))
            )
            return result

        method.currentIndexChanged.connect(groups)
        n.valueChanged.connect(groups)
        groups()
        row, r = D.box(row=True)
        r.addStretch()
        r.addWidget(D.btn("Cancel", None, dlg.reject))
        r.addWidget(D.btn("Choose folder", "FolderOpen", dlg.accept, "primary"))
        l.addWidget(row)
        dlg.resize(405, 240)
        if not dlg.exec():
            dlg.deleteLater()
            return
        parts = groups()
        dlg.deleteLater()
        folder = QFileDialog.getExistingDirectory(self, "Save split PDFs")
        if not folder:
            return
        self.start_split(Path(folder), parts)

    def group_pages(self, mode, size):
        groups = []
        prev = -2
        for i in sorted(self.sel):
            if (
                not groups
                or mode == 0
                or (mode == 1 and i != prev + 1)
                or (mode == 2 and len(groups[-1]) == size)
            ):
                groups.append([])
            groups[-1].append(self.rows[i])
            prev = i
        return groups

    def start_split(self, folder, groups):
        stem = Path(self.v["name"]).stem + " - split"
        dest = folder / stem
        i = 2
        while dest.exists():
            dest = folder / (stem + f" ({i})")
            i += 1
        self.run("split", [item for part in groups for item in part], dest, groups)

    def apply(self):
        if self.proc:
            return
        if not self.changed():
            self.accept()
            return
        if not self.safe(self.rows, True):
            return
        self.run("apply", self.rows)

    def run(self, kind, entries, dest=None, groups=None):
        if self.proc:
            return
        try:
            if dest:
                import governance

                governance.check("export", destination=dest)
            if kind == "extract":
                saveguard.validate(dest)
                self.expected = saveguard.current(dest)
            used = {k for k, i, r in entries}
            if kind == "apply":
                used.add(0)
            self.inputs = [
                F.snap(doc) if k in used else b"" for k, doc in enumerate(self.docs)
            ]
            self.kind_running = kind
            self.destination = dest
            options = dict(
                kind=kind, entries=entries, sizes=[len(x) for x in self.inputs]
            )
            if groups:
                self.stage = Path(
                    tempfile.mkdtemp(prefix="Filer pages ", dir=dest.parent)
                )
                options.update(directory=str(self.stage), groups=groups)
            self.header = (json.dumps(options) + "\n").encode()
            self.output = bytearray()
            self.partial = b""
            self.error = ""
            self.aborted = False
            self.progress.setRange(0, len(groups) if groups else 0)
            self.activity.setText(
                {
                    "apply": "Updating document…",
                    "split": "Splitting pages…",
                    "extract": "Extracting pages…",
                }[kind]
            )
            self.body.setEnabled(False)
            self.busy.show()
            self.proc = p = QProcess(self)
            p.setWorkingDirectory(str(F.root))
            p.started.connect(self.send)
            p.readyReadStandardOutput.connect(self.receive)
            p.readyReadStandardError.connect(self.messages)
            p.errorOccurred.connect(self.process_error)
            p.finished.connect(self.finished_task)
            p.start(
                str(F.root / "runtime/python.exe") if F.win else sys.executable,
                ["-B", "-u", str(F.root / "pagework.py")],
            )
        except Exception as e:
            self.cleanup()
            self.status_text(str(e), True)

    def send(self):
        self.proc.write(self.header)
        for data in self.inputs:
            if data:
                self.proc.write(data)
        self.proc.closeWriteChannel()

    def receive(self):
        if self.proc:
            self.output.extend(bytes(self.proc.readAllStandardOutput()))

    def messages(self):
        if not self.proc:
            return
        self.partial += bytes(self.proc.readAllStandardError())
        while b"\n" in self.partial:
            line, _, self.partial = self.partial.partition(b"\n")
            if line.startswith(b"@error "):
                self.error = json.loads(line[7:])
            elif line.startswith(b"@step "):
                self.progress.setValue(int(line[6:]))

    def process_error(self, reason):
        if reason == QProcess.FailedToStart and self.proc:
            self.error = self.proc.errorString()
            self.finished_task(1, QProcess.CrashExit)

    def abort(self):
        if self.proc:
            self.aborted = True
            self.proc.kill()

    def cleanup(self):
        if self.proc:
            self.proc.deleteLater()
        self.proc = None
        self.inputs = []
        self.output = bytearray()
        if self.stage and self.stage.is_dir():
            shutil.rmtree(self.stage, ignore_errors=True)
        self.stage = None
        self.body.setEnabled(True)
        self.busy.hide()

    def finished_task(self, code, status):
        if not self.proc:
            return
        self.receive()
        self.messages()
        try:
            if self.aborted:
                self.status_text("Task canceled. Your page layout is still here.")
                return
            F.require(
                not code and status == QProcess.NormalExit and self.output,
                self.error or "Page processing failed. Your document is unchanged.",
            )
            if self.kind_running == "apply":
                F.require(
                    self.v is self.w.v and self.v["rev"] == self.rev,
                    "The source has changed. Please reopen the page grid.",
                )
                state = F.apply_result(
                    self.v["id"],
                    self.rev,
                    self.inputs[0],
                    bytes(self.output),
                    len(self.rows),
                )
                self.v.update(state)
                self.w.refresh_change(
                    "organize", min(self.sel) if self.sel else 0, False, 0, 0
                )
                self.accept()
            elif self.kind_running == "extract":
                with f.open(stream=bytes(self.output)) as doc:
                    F.require(len(doc) == len(self.sel), "Incomplete result")
                F.require(not any(saveguard.same(v.get("path"), self.destination)
                                  for v in self.w.all_documents()),
                          "This PDF is open. Choose a new file for the extracted pages.")
                D.save_file(self.destination, bytes(self.output), expected=self.expected)
                self.w.remember(self.destination)
                self.status_text(f"Saved {self.destination.name}")
            else:
                F.require(
                    bytes(self.output) == b"done" and not self.destination.exists(),
                    "Choose a new destination.",
                )
                self.stage.rename(self.destination)
                self.stage = None
                self.status_text(f"Saved in {self.destination.name}")
        except Exception as e:
            self.error = str(e)
            self.status_text(self.error, True)
        finally:
            self.cleanup()

    def reject(self):
        if self.proc:
            self.abort()
            return
        if self.changed():
            ans = QMessageBox.question(
                self,
                "Pending page changes",
                "Apply the page changes to your open document?",
                QMessageBox.Apply | QMessageBox.Discard | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            if ans == QMessageBox.Apply:
                return self.apply()
            if ans != QMessageBox.Discard:
                return
        super().reject()
