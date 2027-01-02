# SPDX-License-Identifier: AGPL-3.0-or-later
import os, sys, io, json, math, base64, traceback, bisect
from pathlib import Path
from functools import partial
from collections import OrderedDict
from PySide6.QtCore import *
from PySide6.QtGui import *
from PySide6.QtWidgets import *
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtPrintSupport import QPrinter, QPrintDialog
import folio as F
import governance as policy
import saveguard
import motion
from jobs import JobStrip
import sessions
import studio as S,reading as R,lifeline as Lf
import workspace as W
from words import tr as L
import editing
from ranges import PageRange
from folio import root, f

art = json.loads((root / "art.json").read_text())
themes = {
    "Pearl": (
        "#f5f6fa",
        "#ffffff",
        "#1c2234",
        "#616b81",
        "#e1e5ee",
        "#424fdb",
        "#e9edff",
        "#e2e6ef",
    ),
    "Midnight": (
        "#161924",
        "#202433",
        "#f0f2ff",
        "#b0bad4",
        "#363e52",
        "#99afff",
        "#343e62",
        "#11141e",
    ),
    "Sage": (
        "#f3f6f2",
        "#ffffff",
        "#18322e",
        "#556b62",
        "#d8e6df",
        "#117351",
        "#daf3e6",
        "#dce8e3",
    ),
    "Sepia": (
        "#f7f1e6",
        "#fffbf3",
        "#422b22",
        "#775c4b",
        "#eaddce",
        "#a44925",
        "#f7e2cc",
        "#e6dbca",
    ),
    "Graphite": (
        "#191919",
        "#272727",
        "#f3f3f3",
        "#bebebe",
        "#404040",
        "#86daca",
        "#293e3a",
        "#101010",
    ),
}
sizes = {
    "A4": (210, 297),
    "A3": (297, 420),
    "A5": (148, 210),
    "Letter": (215.9, 279.4),
    "Legal": (215.9, 355.6),
    "Custom": (210, 297),
}


def icon(name, c=None):
    if not c:
        c = ink
    key = (name, c)
    if key not in icons:
        p = QPixmap(48, 48)
        p.fill(Qt.transparent)
        q = QPainter(p)
        QSvgRenderer(
            art.get(name, art["Circle"]).replace("currentColor", c).encode()
        ).render(q)
        q.end()
        icons[key] = QIcon(p)
    return icons[key]


icons = {}


def box(parent=None, row=False, gap=6, pad=0):
    w = parent if parent is not None else QWidget()
    l = (QHBoxLayout if row else QVBoxLayout)(w)
    l.setContentsMargins(pad, pad, pad, pad)
    l.setSpacing(gap)
    return w, l


def label(s, role=""):
    t = QLabel(L(str(s)))
    t.setTextFormat(Qt.PlainText)
    t.setObjectName(role)
    return t


class ToolName(QWidget):
    """Draw only the glyphs, inside the current window and outside its layout."""

    def __init__(self, window):
        super().__init__(window)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self.setStyleSheet("background:transparent;border:none")

    def display(self, button, name, region=None):
        window = self.parentWidget()
        bounds = window.rect().adjusted(5, 5, -5, -5)
        font = button.font()
        font.setWeight(QFont.DemiBold)
        fm = QFontMetrics(font)
        self.name = fm.elidedText(name, Qt.ElideRight, max(0, bounds.width() - 8))
        if not self.name:
            return
        self.setFont(font)
        self.resize(fm.horizontalAdvance(self.name) + 8, fm.height() + 6)
        anchor = button.rect() if region is None else region
        box = QRect(button.mapTo(window, anchor.topLeft()), anchor.size())
        x = box.center().x() - self.width() // 2
        y = box.center().y() - self.height() // 2
        # Side rails and floating quick tools open toward the document.
        group = button.parentWidget()
        vertical = region is None and (
            isinstance(group, (QuickBar, PaletteBar)) or (
                group is not None and isinstance(group.layout(), QBoxLayout)
                and group.layout().direction() == QBoxLayout.TopToBottom
            )
        )
        beside = (box.right() + 10 if box.center().x() < bounds.center().x()
                  else box.left() - self.width() - 10)
        if vertical and bounds.left() <= beside <= bounds.right() - self.width() + 1:
            x = beside
        else:
            y = (box.bottom() + 7 if box.center().y() < bounds.center().y()
                 else box.top() - self.height() - 7)
            # Leave the first buttons of both side rails clear at the top corners.
            if group is not None and group is getattr(window, "top", None) and window.work.isVisible():
                canvas = QRect(window.canvas.mapTo(window, QPoint()), window.canvas.size())
                if canvas.width() > self.width() + 20:
                    x = max(canvas.left() + 10, min(x, canvas.right() - self.width() - 10))
                y += 10
        self.move(max(bounds.left(), min(x, bounds.right() - self.width() + 1)),
                  max(bounds.top(), min(y, bounds.bottom() - self.height() + 1)))
        # A white PDF may sit under the label even when Filer uses a dark theme.
        sample = window.grab(self.geometry()).toImage()
        self.fg, self.edge = QColor(ink), QColor(card)
        if not sample.isNull():
            tone = sample.scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            if (qGray(tone.pixel(0, 0)) < 140) == (qGray(self.fg.rgb()) < 140):
                self.fg, self.edge = self.edge, self.fg
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addText(4, 3 + self.fontMetrics().ascent(), self.font(), self.name)
        # A fine contrasting edge keeps the letters readable over a scan or photo.
        edge = QPen(self.edge, 2.4)
        edge.setJoinStyle(Qt.RoundJoin)
        p.strokePath(path, edge)
        p.fillPath(path, self.fg)
        p.end()


class IconHover(QTimer):
    """One short hover delay for Filer controls. Never intercept a click."""

    @classmethod
    def watch(cls, button, *, regions=False):
        app = QApplication.instance()
        if not hasattr(app, "iconHover"):
            app.iconHover = cls(app)
        if regions:
            button.setProperty("iconRegions", True)
        button.installEventFilter(app.iconHover)
        return app.iconHover

    def __init__(self, app):
        super().__init__(app)
        self.setSingleShot(True)
        self.timeout.connect(self.show_name)
        self.source = self.caption = self.group = None

    def dismiss(self):
        self.stop()
        self.source = None
        if self.group is not None:
            self.group.removeEventFilter(self)
            self.group = None
        if self.caption is not None:
            self.caption.hide()
            self.caption = None

    def request(self, button, region=None, name=None):
        self.dismiss()
        if QApplication.mouseButtons():
            return
        self.source = button
        self.region, self.name = region, name
        self.group = button.parentWidget()
        if isinstance(self.group, QuickBar):
            self.group = self.group.parentWidget()
        if self.group is not None:
            self.group.installEventFilter(self)
        self.start(200)

    def eventFilter(self, button, event):
        kind = event.type()
        if button is self.group:
            if kind in (QEvent.Move, QEvent.Resize, QEvent.Hide, QEvent.Destroy):
                self.dismiss()
            return False
        if kind == QEvent.ToolTip:
            if button.property("iconRegions") and button.toolTip():
                return False
            # Retain Qt's action and accessibility metadata, suppress its popup.
            event.accept()
            return True
        if kind == QEvent.Enter and not button.property("iconRegions"):
            self.request(button)
        elif button is self.source and kind in (
            QEvent.Leave, QEvent.MouseButtonPress, QEvent.Wheel, QEvent.Hide,
            QEvent.WindowDeactivate, QEvent.ParentAboutToChange, QEvent.Destroy,
            QEvent.Move, QEvent.KeyPress, QEvent.ContextMenu,
        ):
            self.dismiss()
        return False

    def show_name(self):
        b = self.source
        if b is None or not b.isVisible() or not b.underMouse() or QApplication.mouseButtons():
            return
        if isinstance(b, QToolButton):
            if b.toolButtonStyle() != Qt.ToolButtonIconOnly or b.icon().isNull():
                return
        elif isinstance(b, QPushButton) and b.text().strip():
            return
        name = self.name or b.accessibleName().partition("  ")[0].strip()
        if name:
            window = b.window()
            if not hasattr(window, "toolName"):
                window.toolName = ToolName(window)
            self.caption = window.toolName
            self.caption.display(b, name, self.region)


def btn(s, ic, fn, role="", tip=""):
    b = QPushButton(L(s))
    b.setProperty("folioIcon", ic or "")
    b.setObjectName(role)
    b.setCursor(Qt.PointingHandCursor)
    tip = (
        tip
        or s
        or {
            "X": "Close",
            "Trash2": "Remove",
            "Pencil": "Edit",
            "Check": "Apply",
            "Plus": "Add",
            "ChevronUp": "Previous",
            "ChevronDown": "Next",
            "ChevronLeft": "Previous page",
            "ChevronRight": "Next page",
        }.get(ic, ic or "")
    )
    W.button_tip(b, tip)
    if not b.text().strip():
        IconHover.watch(b)
    if ic:
        b.setIcon(
            icon(
                ic, "white" if role == "primary" else accent if role == "tile" else ink
            )
        )
    b.setIconSize(QSize(19, 19))
    b.clicked.connect(lambda checked=False: fn())
    return b


def choices(arr, val, fn=None):
    b = QComboBox()
    for raw in arr:
        b.addItem(L(str(raw)),raw)
    b.setCurrentText(L(str(val)))
    if fn:
        b.activated.connect(lambda pos:fn(b.itemData(pos)))
    return b


def image(p, scale, clip=None,annots=True):
    pix = p.get_pixmap(matrix=f.Matrix(scale, scale), clip=clip, alpha=False,annots=annots)
    return QImage(
        pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888
    ).copy()


def encode(data):
    return base64.b64encode(data).decode()


def save_file(path, data, recovery=False, expected=saveguard.UNTRACKED):
    if not recovery:
        policy.check("save",destination=path)
        saveguard.validate(path)
    file = QSaveFile(str(path))
    file.setDirectWriteFallback(False)
    if not file.open(QIODevice.WriteOnly):
        raise OSError(file.errorString())
    try:
        if recovery and not F.win:
            if not file.setPermissions(QFileDevice.ReadOwner | QFileDevice.WriteOwner):
                raise OSError(file.errorString())
        if file.write(data) != len(data) or not file.flush():
            raise OSError(file.errorString() or "Could not finish writing the file.")
        # Recheck immediately before the atomic rename, including while encoding.
        saveguard.check(path,expected)
    except BaseException:
        file.cancelWriting()
        raise
    if not file.commit():
        raise OSError(file.errorString())


swatches = {
    "Indigo": "#4858d5",
    "Ocean": "#166bc0",
    "Teal": "#007e70",
    "Mulberry": "#a63e76",
    "Plum": "#7950bf",
    "Ember": "#b64a22",
}
themes.update(
    {
        "Nord": (
            "#eaf0f7",
            "#f8fbff",
            "#192c48",
            "#516481",
            "#d0ddeb",
            "#1b669d",
            "#dceafa",
            "#cdd9e7",
        ),
        "Aubergine": (
            "#1c1926",
            "#292335",
            "#f8f2ff",
            "#c6b7d8",
            "#41374f",
            "#d0acff",
            "#45345d",
            "#15121d",
        ),
        "Forest": (
            "#102420",
            "#18312c",
            "#e5f7f0",
            "#9bc6bb",
            "#2b4d45",
            "#6ae2c1",
            "#234b42",
            "#0b1c19",
        ),
    }
)


def blend(a, b, t):
    a, b = QColor(a), QColor(b)
    return QColor(
        *[round((1 - t) * i + t * j) for i, j in zip(a.getRgb()[:3], b.getRgb()[:3])]
    ).name()


def appearance(theme, px, custom):
    global bg, card, ink, muted, border, accent, tint, desk, solid
    bg, card, ink, muted, border, accent, tint, desk = themes[theme]
    dark = QColor(card).lightness() < 128
    if custom and QColor(custom).isValid():
        accent = custom
        if dark and QColor(accent).lightness() < 162:
            accent = blend(accent, "#ffffff", 0.49)
        if not dark and QColor(accent).lightness() > 134:
            accent = blend(accent, "#14192c", 0.4)
        tint = blend(card, accent, 0.19 if dark else 0.11)
    solid = (
        blend(accent, "#0a1222", 0.42) if QColor(accent).lightness() > 150 else accent
    )
    app.setFont(
        QFont(
            "Segoe UI" if os.name == "nt" else "DejaVu Sans", max(8, round(px * 0.75))
        )
    )


# Style is shared by detached popup menus, dialogs, splitters and view controls.
class QuickBar(QWidget):
    def __init__(self):
        super().__init__()
        self.iconsize = QSize(18, 18)
        self.items = []
        self.hidden_actions = []
        self.more = btn("", "Ellipsis", self.overflow, "", "More quick tools")
        self.more.setParent(self)
        self.setObjectName("quickTools")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

    def clear(self):
        for a, b in self.items:
            b.hide()
            b.deleteLater()
            if a:
                a.deleteLater()
        self.items.clear()
        self.hidden_actions.clear()

    def addAction(self, ic, name):
        a = QAction(ic, name, self)
        b = QToolButton(self)
        IconHover.watch(b)
        b.setDefaultAction(a)
        b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        b.setIconSize(self.iconsize)
        b.setCursor(Qt.PointingHandCursor)
        b.setAccessibleName(name)
        self.items.append((a, b))
        return a

    def addSeparator(self):
        separator = QFrame(self)
        separator.setObjectName("quickDivider")
        self.items.append((None, separator))

    def widgetForAction(self, a):
        return next((b for act, b in self.items if a is act), None)

    def setIconSize(self, z):
        self.iconsize = z
        for a, b in self.items:
            if a:
                b.setIconSize(z)
        self.more.setIconSize(z)
        self.reflow()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.reflow()

    def reflow(self):
        width = self.width()
        height = self.height()
        row = max(28, width - 2)
        y = 4
        total = 8 + sum(row if a else 9 for a, b in self.items)
        space = height - 3 - (row if total > height else 0)
        self.hidden_actions.clear()
        for a, b in self.items:
            if a:
                if y + row > space:
                    self.hidden_actions.append(a)
                    b.hide()
                else:
                    b.setGeometry(2, y, width - 4, row - 2)
                    b.show()
                y += row
            else:
                b.setVisible(y + 9 + row <= space)
                b.setGeometry(7, y + 3, width - 14, 1)
                y += 9
        self.more.setVisible(bool(self.hidden_actions))
        self.more.setGeometry(2, min(y, height - row - 2), width - 4, row - 2)
        self.more.setIcon(icon("Ellipsis"))

    def overflow(self):
        menu = QMenu(self)
        for a in self.hidden_actions:
            child = self.widgetForAction(a)
            if child and child.menu():
                group = menu.addMenu(a.icon(), a.text())
                group.addActions(child.menu().actions())
            else:
                menu.addAction(a)
        menu.exec(self.more.mapToGlobal(QPoint(self.width(), 0)))
        menu.deleteLater()


class BarHandle(QWidget):
    motion_grip = "palette"

    def motion_by(self, delta):
        if self.palettebar.mode == "Floating":
            self.palettebar.move_to(self.palettebar.pos() + delta)

    def motion_done(self):
        if self.palettebar.mode == "Floating":
            self.palettebar.save_position()

    def __init__(self, palette):
        super().__init__(palette)
        self.palettebar = palette
        self.origin = None
        self.setFixedHeight(22)
        self.setCursor(Qt.SizeAllCursor)
        self.setAccessibleName(L("Move quick tools"))
        IconHover.watch(self)
        self.setToolTip(
            "Drag to move   ·   Double-click to dock   ·   Right-click for options"
        )

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(accent if self.underMouse() else muted))
        for i in [-6, 0, 6]:
            for j in (9, 14):
                p.drawEllipse(QPoint(self.width() // 2 + i, j), 1.5, 1.5)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.origin = e.globalPosition().toPoint() - self.palettebar.pos()

    def mouseMoveEvent(self, e):
        if self.origin is not None:
            self.palettebar.move_to(e.globalPosition().toPoint() - self.origin)

    def mouseReleaseEvent(self, e):
        if self.origin is not None:
            self.origin = None
            self.palettebar.save_position()

    def mouseDoubleClickEvent(self, e):
        self.origin = None
        self.palettebar.dock(
            "Left"
            if self.palettebar.x() < self.palettebar.win.work.width() / 2
            else "Right"
        )

    def contextMenuEvent(self, e):
        self.palettebar.placement(e.globalPos())


class PaletteBar(QFrame):
    def __init__(self, window, line):
        super().__init__(window.work)
        self.win = window
        self.line = line
        self.setObjectName("toolbarShell")
        self.mode = window.settings.value("toolbarPlacement", "Left")
        if self.mode not in ("Left", "Right", "Floating"):
            self.mode = "Left"
        self.small = window.settings.value("toolbarSmall", "no") == "yes"
        self.dx = int(window.settings.value("toolbarX", 22))
        self.dy = int(window.settings.value("toolbarY", 35))
        self.bar = window.bar
        self.handle = BarHandle(self)
        self.fold = btn("", "Minus", self.toggle, "", "Minimize toolbar")
        self.fold.setParent(self)
        self.fold.setStyleSheet("padding:2px")
        self.bar.setParent(self)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        window.work.installEventFilter(self)
        self.bar.setContextMenuPolicy(Qt.CustomContextMenu)
        self.bar.customContextMenuRequested.connect(
            lambda p: self.placement(self.bar.mapToGlobal(p))
        )
        self.dock(self.mode, False)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize and self.mode == "Floating":
            self.fit()
        return False

    def placement(self, where=None):
        m = QMenu(self.win)
        for opt, ic in [
            ("Left", "PanelLeft"),
            ("Right", "PanelRight"),
            ("Floating", "Move"),
        ]:
            a = m.addAction(icon(ic), opt)
            a.setCheckable(True)
            a.setChecked(opt == self.mode)
            a.triggered.connect(lambda _, o=opt: self.dock(o))
        m.addSeparator()
        m.addAction("Expand" if self.small else "Minimize", self.toggle)
        m.addAction(L("Customize tools…"), self.win.configurebar)
        m.addAction(L("Hide toolbar"), self.win.pin)
        m.exec(where or QCursor.pos())
        m.deleteLater()

    def toggle(self):
        self.small = not self.small
        self.win.settings.setValue("toolbarSmall", "yes" if self.small else "no")
        if self.mode != "Floating":
            self.win.grip.setVisible(
                not self.small
                and self.win.pinned
                and bool(self.win.v)
                and not self.win.focusmode
            )
        self.fit()

    def dock(self, mode, update=True):
        self.mode = mode
        w = self.win
        w.settings.setValue("toolbarPlacement", mode)
        self.line.removeWidget(self)
        self.line.removeWidget(w.grip)
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        if mode == "Left":
            self.line.insertWidget(0, w.grip)
            self.line.insertWidget(0, self)
        elif mode == "Right":
            idx = self.line.indexOf(w.rail)
            self.line.insertWidget(idx, w.grip)
            self.line.insertWidget(idx + 1, self)
        self.fit()
        if update:
            if not w.pinned:
                w.pin()
            w.visibility()
            w.grip.update()

    def move_to(self, p):
        w = self.win.work
        self.move(
            max(2, min(p.x(), w.width() - self.width() - 4)),
            max(2, min(p.y(), w.height() - self.height() - 4)),
        )

    def save_position(self):
        self.dx, self.dy = self.x(), self.y()
        self.win.settings.setValue("toolbarX", self.dx)
        self.win.settings.setValue("toolbarY", self.dy)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.arrange()

    def arrange(self):
        floating = self.mode == "Floating"
        x = 3 if floating else 0
        y = 24 if floating else 2
        self.handle.setGeometry(x, 0, self.bar.width(), 22)
        self.fold.setGeometry(x + 1, y, max(24, self.width() - 2 * x - 2), 25)
        self.bar.setGeometry(
            x, y + 26, self.bar.width(), max(0, self.height() - y - 26 - x)
        )

    def fit(self):
        floating = self.mode == "Floating"
        self.setFixedWidth(
            26
            if self.small and not floating
            else self.win.barsize + (6 if floating else 0)
        )
        self.handle.setVisible(floating)
        tip = "Expand toolbar" if self.small else "Minimize toolbar"
        W.button_tip(self.fold, tip)
        self.fold.setIcon(icon("PanelTopOpen" if self.small else "Minus"))
        self.bar.setVisible(not self.small)
        self.setStyleSheet(
            "QFrame#toolbarShell{background:"
            + card
            + ";border:1px solid "
            + border
            + ";border-radius:11px}"
            if floating
            else ""
        )
        if floating:
            want = (
                sum(
                    max(28, self.win.barsize - 2) if a else 9 for a, b in self.bar.items
                )
                + 65
            )
            self.setFixedHeight(
                54 if self.small else max(98, min(want, self.win.work.height() - 10))
            )
            self.move_to(QPoint(self.dx, self.dy))
            self.raise_()
        self.arrange()
        self.bar.reflow()


class ToolbarGrip(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.w = owner
        self.setFixedWidth(5)
        self.setCursor(Qt.SizeHorCursor)
        self.setToolTip(L("Drag to size the toolbar. Double-click to reset."))
        self.origin = None

    def paintEvent(self, e):
        q = QPainter(self)
        q.fillRect(self.rect(), QColor(card))
        q.fillRect(4, 0, 1, self.height(), QColor(border))
        q.setBrush(QColor(accent if self.underMouse() else blend(card, muted, 0.48)))
        q.setPen(Qt.NoPen)
        q.drawRoundedRect(0, self.height() // 2 - 18, 3, 36, 2, 2)
        q.end()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def mousePressEvent(self, e):
        self.origin = (e.globalPosition().x(), self.w.barsize)

    def mouseMoveEvent(self, e):
        if self.origin:
            self.w.resizebar(
                round(
                    self.origin[1]
                    + (-1 if self.w.palettebar.mode == "Right" else 1)
                    * (e.globalPosition().x() - self.origin[0])
                )
            )

    def mouseReleaseEvent(self, e):
        self.origin = None
        self.w.savelayout()

    def mouseDoubleClickEvent(self, e):
        self.w.resizebar(36)
        self.w.savelayout()
        self.origin = None


class Handle(QSplitterHandle):
    motion_grip = "divider"

    def motion_by(self, delta):
        if self.orientation() == Qt.Horizontal:
            self.moveSplitter(self.x() + delta.x())
        else:
            self.moveSplitter(self.y() + delta.y())

    def motion_done(self):
        pass

    def paintEvent(self, e):
        q = QPainter(self)
        q.fillRect(self.rect(), QColor(tint if self.underMouse() else bg))
        q.setBrush(QColor(accent if self.underMouse() else blend(muted, card, 0.56)))
        q.setPen(Qt.NoPen)
        if self.width() > self.height():
            q.drawRoundedRect(
                self.width() // 2 - 19, self.height() // 2 - 1, 38, 3, 1, 1
            )
        else:
            q.drawRoundedRect(
                self.width() // 2 - 1, self.height() // 2 - 19, 3, 38, 1, 1
            )
        q.end()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def mouseDoubleClickEvent(self, e):
        win = self.window()
        if self.splitter() is win.split:
            win.ratio = 50
            win.split.setSizes([500, 500])
            win.savelayout()
        else:
            win.resetpanels()


class Splitter(QSplitter):
    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setChildrenCollapsible(False)
        self.setHandleWidth(7)

    def createHandle(self):
        h = Handle(self.orientation(), self)
        h.setToolTip(L("Drag to resize • Double-click to reset"))
        return h


class ThemeCard(QPushButton):
    def __init__(self, name):
        super().__init__()
        self.name = name
        self.setAccessibleName(name)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(93, 74)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, e):
        base, panel, fg, secondary, line, mark, hover, back = themes[self.name]
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        q.setPen(
            QPen(
                QColor(accent if self.isChecked() or self.underMouse() else border),
                2 if self.isChecked() else 1,
            )
        )
        q.setBrush(QColor(panel))
        q.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 8, 8)
        q.fillRect(9, 9, self.width() - 18, 29, QColor(back))
        q.fillRect(10, 10, 17, 27, QColor(base))
        q.fillRect(12, 14, 12, 4, QColor(mark))
        q.fillRect(12, 22, 9, 3, QColor(secondary))
        q.fillRect(self.width() // 2 - 8, 13, 33, 25, QColor("#ffffff"))
        q.fillRect(self.width() // 2 - 3, 19, 20, 3, QColor(mark))
        q.fillRect(self.width() // 2 - 3, 26, 17, 2, QColor("#aab2c2"))
        ft = q.font()
        ft.setPixelSize(12)
        ft.setBold(self.isChecked())
        q.setFont(ft)
        q.setPen(QColor(fg))
        q.drawText(QRect(2, 39, self.width() - 4, 30), Qt.AlignCenter, self.name)
        q.end()


class WelcomeTile(QPushButton):
    def __init__(self, title, hint, ic, fn):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("tile")
        self.setMinimumHeight(99)
        self.setMinimumWidth(115)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(L(title))
        self.setAccessibleDescription(L(hint))
        x = QVBoxLayout(self)
        x.setContentsMargins(15, 12, 12, 11)
        x.setSpacing(5)
        img = label("")
        img.setPixmap(icon(ic, accent).pixmap(22, 22))
        x.addWidget(img)
        titlebox = label(title)
        titlebox.setStyleSheet("font-weight:600")
        x.addWidget(titlebox)
        hintbox = label(hint, "muted")
        hintbox.setWordWrap(True)
        x.addWidget(hintbox)
        self.clicked.connect(lambda *_: fn())
        for w in self.findChildren(QLabel):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)


def style(theme, px, custom=""):
    appearance(theme, px, custom)
    app.setStyleSheet(f"""
 QWidget{{background:{card};color:{ink};font-size:{px}px;selection-background-color:{solid};selection-color:white}}
 QToolTip{{background:{ink};color:{card};padding:5px;border:0}}
 QMenuBar{{background:{bg};border-bottom:1px solid {border};padding:3px}}
 QMenuBar::item{{background:transparent;padding:5px 10px;border-radius:5px}}
 QMenuBar::item:selected,QMenu::item:selected{{background:{tint};color:{accent}}}
 QMenu{{padding:6px;border:1px solid {border}}}QMenu::item{{padding:7px 28px 7px 12px;border-radius:5px}}
 QMenu::separator{{height:1px;background:{border};margin:4px 8px}}
 QLabel{{background:transparent}}QLabel#title{{font-size:{px + 8}px;font-weight:700}}
 QLabel#muted{{color:{muted};font-size:{px - 1}px}}QLabel#tag{{color:{accent};font-weight:600;font-size:{max(11, px - 1)}px}}
 QPushButton,QToolButton{{border:none;background:transparent;border-radius:7px;padding:8px 9px}}
 QPushButton:hover,QToolButton:hover,QPushButton:checked,QToolButton:checked{{background:{tint};color:{accent}}}
 QPushButton:disabled,QToolButton:disabled{{color:{muted}}}
 QPushButton#primary{{background:{solid};color:white;padding:10px 16px;font-weight:600}}
 QPushButton#primary:hover{{background:{blend(solid, "#000000", 0.15)}}}
 QPushButton#tile,QPushButton#recent{{background:{card};border:1px solid {border};text-align:left;padding:9px 13px;font-weight:600}}
 QPushButton#tile:hover,QPushButton#recent:hover{{border-color:{accent};background:{tint}}}
 QPushButton#nav{{text-align:left;padding:9px 5px}}
 QWidget#base,QWidget#rail{{background:{bg}}}QWidget#rail{{border-left:1px solid {border}}}
 QWidget#line{{border-bottom:1px solid {border}}}
 QWidget#line QPushButton{{padding:6px}} QWidget#line QPushButton#primary{{padding:7px 10px}}
 QWidget#foot{{border-top:1px solid {border}}}
 QWidget#foot QPushButton{{padding:4px 6px}} QWidget#foot QComboBox{{padding:3px 24px 3px 6px}}
 QWidget#foot QSpinBox{{padding:3px 6px}}
 QToolButton:checked{{background:{tint}}}
 QFrame#quickDivider{{background:{border}}}
 QFrame#inlineActions{{background:{card};border:1px solid {border};border-radius:8px}}
 QFrame#inlineActions QPushButton{{padding:5px;border-radius:5px}}
 QProgressBar{{border-radius:3px;background:{border};border:0}} QProgressBar::chunk{{background:{accent};border-radius:3px}}
 QWidget#job{{background:{bg};border-bottom:1px solid {border}}}
 QWidget#job QPushButton{{background:{tint};color:{accent};padding:5px 12px}}
 QToolTip{{border-radius:5px;padding:7px 10px}}
 QLabel#panelTitle{{font-size:{px + 3}px;font-weight:600}}
 QWidget#listRecent{{border:1px solid {border};border-radius:9px}}
 QPushButton#recent{{border:none;text-align:left;border-radius:5px;font-weight:500}}
 QTabBar::close-button{{image:url("{(root / "close.svg").as_posix()}");width:14px;height:14px;padding:2px;border-radius:4px}}
 QTabBar::close-button:hover{{background:{border}}}
 QSlider::groove:horizontal{{background:{border};height:5px;border-radius:2px}}
 QSlider::sub-page:horizontal{{background:{accent};border-radius:2px}}
 QSlider::handle:horizontal{{background:{accent};width:14px;margin:-5px 0;border-radius:7px}}
 QCheckBox{{spacing:8px;padding:3px}}
 QTabBar::tab{{background:{bg};border-radius:7px;min-width:90px;max-width:235px;padding:7px 12px;margin:2px}}
 QTabBar::tab:selected{{background:{tint};color:{accent}}}QTabBar::tab:hover{{background:{tint}}}
 QLineEdit,QTextEdit,QComboBox,QSpinBox,QDoubleSpinBox{{padding:6px;border-radius:6px;border:1px solid {border};background:{card}}}
 QLineEdit:focus,QTextEdit:focus,QComboBox:focus{{border-color:{accent}}}
 QComboBox::drop-down{{width:20px;border:0}}QComboBox{{padding-right:22px}}
 QComboBox::down-arrow{{image:url("{(root / "chevron.svg").as_posix()}");width:14px;height:14px}}
 QDoubleSpinBox::up-button,QDoubleSpinBox::down-button{{width:20px;border:0}}
 QDoubleSpinBox::up-arrow{{image:url("{(root / "up.svg").as_posix()}");width:13px;height:12px}}
 QDoubleSpinBox::down-arrow{{image:url("{(root / "chevron.svg").as_posix()}");width:13px;height:12px}}
 QComboBox QAbstractItemView{{background:{card};padding:3px;outline:0}}
 QScrollArea,QAbstractScrollArea,QListWidget{{border:none;outline:none}}
 QListWidget::item{{padding:7px;border-radius:6px}}QListWidget::item:selected{{background:{tint};color:{accent}}}
 QScrollBar:vertical{{width:12px;background:{bg}}}QScrollBar:horizontal{{height:12px;background:{bg}}}
 QScrollBar::handle{{background:{muted};border-radius:4px;min-height:25px;min-width:25px;margin:2px}}
 QScrollBar::add-line,QScrollBar::sub-line{{height:0;width:0}}QSplitter::handle{{background:{border}}}
 QToolBar{{border:none;border-bottom:1px solid {border};padding:4px;spacing:3px}}
 QStatusBar{{border-top:1px solid {border}}}QStatusBar::item{{border:0}}
 """)


class Signature(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 150)
        self.clear()

    def clear(self):
        self.pix = QImage(1080, 450, QImage.Format_ARGB32)
        self.pix.fill(Qt.transparent)
        self.prev = None
        self.drawn = False
        self.update()

    def paintEvent(self, e):
        q = QPainter(self)
        q.fillRect(self.rect(), Qt.white)
        q.drawImage(self.rect(), self.pix)
        q.end()

    def point(self, e):
        return QPointF(
            1080 * e.position().x() / self.width(),
            450 * e.position().y() / self.height(),
        )

    def mousePressEvent(self, e):
        self.prev = self.point(e)

    def mouseMoveEvent(self, e):
        if self.prev is None:
            return
        q = QPainter(self.pix)
        q.setRenderHint(QPainter.Antialiasing)
        q.setPen(QPen(QColor("#183562"), 5, Qt.SolidLine, Qt.RoundCap))
        q.drawLine(self.prev, self.point(e))
        q.end()
        self.prev = self.point(e)
        self.drawn = True
        self.update()

    def mouseReleaseEvent(self, e):
        self.prev = None

    def data(self):
        a = QByteArray()
        b = QBuffer(a)
        b.open(QIODevice.WriteOnly)
        self.pix.save(b, "PNG")
        return encode(bytes(a))


class LiveText(QPlainTextEdit):
    def __init__(self, owner, j, k, data, raw, fs, family, c):
        super().__init__(owner.view.viewport())
        self.w = owner
        self.pane = owner.view
        self.page = j
        self.op = k
        self.data = data
        self.raw = raw
        self.initial = (fs, family, c)
        self.preview = None
        self.busy = False
        self.anchor = data["at"]
        if k == "replace":
            doc = owner.doc
            F.require(
                bool(data.get("element"))
                or (doc[j].rotation == 0 and list(data["dir"]) == [1, 0]),
                "Only unrotated, horizontal text can be replaced. Rotate the page first.",
            )
            self.anchor = data["origin"]
            self.preview = f.open()
            self.preview.insert_pdf(
                doc, from_page=j, to_page=j, links=False, annots=False, widgets=False
            )
            F.edit(
                self.preview, dict(data, text="", size=fs, font=family), 0, "replace"
            )
        self.grab_start = None
        self.moved = False
        self.setToolTip(
            "Type to edit   ·   Alt + drag to move   ·   Ctrl+Enter to apply   ·   Esc to cancel"
        )
        self.setObjectName("liveText")
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTabChangesFocus(False)
        self.document().setDocumentMargin(0)
        self.setPlainText(raw)
        self.setCursorWidth(2)
        self.viewport().setAutoFillBackground(False)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setPlaceholderText(L("Type here"))
        self.textChanged.connect(self.place)

    def mousePressEvent(self, e):
        if (
            e.button() == Qt.LeftButton
            and e.modifiers() & Qt.AltModifier
            and (self.op == "text" or self.data.get("element"))
        ):
            self.grab_start = (e.globalPosition(), self.anchor)
            self.viewport().setCursor(Qt.ClosedHandCursor)
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.grab_start:
            point, anchor = self.grab_start
            delta = e.globalPosition() - point
            x, y, w, h, s = self.pane.boxes[self.page]
            self.anchor = [
                max(0, min((w - 10) / s, anchor[0] + delta.x() / s)),
                max(0, min((h - 2) / s, anchor[1] + delta.y() / s)),
            ]
            self.data["at"] = self.anchor
            self.moved = True
            self.place()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.grab_start:
            self.grab_start = None
            self.viewport().setCursor(Qt.IBeamCursor)
            return
        super().mouseReleaseEvent(e)

    def vals(self):
        return (self.w.textsize.value(), self.w.face.currentData(), self.w.textcol)

    def place(self):
        if (
            self.busy
            or self.w.typing is not self
            or not self.pane.boxes
            or self.page >= len(self.pane.boxes)
        ):
            return
        self.busy = True
        try:
            size, font, c = self.vals()
            x, y, w, h, s = self.pane.boxes[self.page]
            face = {
                "sans": "Arial",
                "serif": "Times New Roman",
                "bold": "Arial",
                "italic": "Arial",
                "bolditalic": "Arial",
                "mono": "Courier New",
            }[font]
            pt = max(2, round(s * size))
            fg = QColor(c)
            if os.name != "nt":
                face = {
                    "sans": "DejaVu Sans",
                    "serif": "DejaVu Serif",
                    "bold": "DejaVu Sans",
                    "italic": "DejaVu Sans",
                    "bolditalic": "DejaVu Sans",
                    "mono": "DejaVu Sans Mono",
                }[font]
            if self.w.night:
                fg = QColor(255 - fg.red(), 255 - fg.green(), 255 - fg.blue())
            css = (
                'QPlainTextEdit#liveText{font-family:"%s";font-size:%dpx;font-weight:%d;color:%s;background:transparent;border:1px dashed %s;border-radius:2px;padding:0px;selection-background-color:%s;selection-color:white}'
                % (
                    face,
                    pt,
                    700 if font in ("bold", "bolditalic") else 400,
                    fg.name(),
                    accent,
                    solid,
                )
            )
            if font in ("italic", "bolditalic"):
                css = css.replace("font-size:", "font-style:italic;font-size:")
            if self.styleSheet() != css:
                self.setStyleSheet(css)
                self.viewport().setAutoFillBackground(False)
            fm = QFontMetricsF(self.font())
            left = self.anchor[0] * s
            at = self.anchor[1] * s
            top = at - fm.ascent()
            text = self.toPlainText()
            lines = text.split("\n")
            width = max((fm.horizontalAdvance(t) for t in lines), default=0)
            avail = max(12, w - left)
            height = fm.lineSpacing() * len(lines) + fm.descent() + 6
            tw = min(avail + 4, max(98 if not text else 36, width + 14))
            X = x + left - self.pane.horizontalScrollBar().value()
            Y = y + top - self.pane.verticalScrollBar().value()
            self.setGeometry(
                round(X) - 1, round(Y) - 1, math.ceil(tw), max(12, math.ceil(height))
            )
            self.advance = fm.lineSpacing() / s
            self.w.msg.setText(
                "Text extends beyond the page. Reduce the size or add a line break."
                if width > avail + 1 or top + height - 6 > h
                else "Ctrl+Enter applies text   ·   Esc cancels"
            )
        finally:
            self.busy = False

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.w.committyping(False)
            self.w.settool("select")
            return
        if (
            e.key() in (Qt.Key_Return, Qt.Key_Enter)
            and e.modifiers() & Qt.ControlModifier
        ):
            self.w.committyping()
            return
        super().keyPressEvent(e)

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride and e.key() in (
            Qt.Key_C,
            Qt.Key_X,
            Qt.Key_V,
            Qt.Key_A,
            Qt.Key_Z,
            Qt.Key_Y,
            Qt.Key_Return,
            Qt.Key_Enter,
            Qt.Key_Escape,
        ):
            e.accept()
            return True
        return super().event(e)


class View(QAbstractScrollArea):
    motion_role = "document"
    def __init__(self, win, ref=False):
        super().__init__()
        self.win = win
        self.ref = ref
        self.v = None
        self.boxes = []
        self.form_target = None
        self.pan = None
        self.chosen = ""
        self.inline = QFrame(self.viewport())
        self.inline.setObjectName("inlineActions")
        _, strip = box(self.inline, row=True, pad=3, gap=1)
        for k, ic, tip in [
            ("copy", "Copy", "Copy   Ctrl+C"),
            ("highlight", "Highlighter", "Highlight"),
            ("underline", "Underline", "Underline"),
            ("strikeout", "Strikethrough", "Strike through"),
            ("find", "Search", "Find in document"),
            ("clear", "X", "Clear selection"),
        ]:
            b = btn("", ic, partial(self.use_selection, k), "", tip)
            b.setIconSize(QSize(16, 16))
            b.setFocusPolicy(Qt.NoFocus)
            strip.addWidget(b)
        self.inline.hide()
        self.cache = OrderedDict()
        self.visible_keys=set()
        self.scan_large=False
        self.probed_pages=set()
        R.init(self)
        self.drag = None
        self.selection = None
        self.hits = []
        self.mode = "Fit width"
        self.page = 0
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumWidth(120)
        self.viewport().setMouseTracking(True)
        self.verticalScrollBar().valueChanged.connect(self.scrolled)

    def glyphs(self, j):
        key = (self.v["id"], self.v["rev"], j)
        if getattr(self, "glyph_key", None) != key:
            self.glyph_lines = editing.page_lines(F.docs[self.v["id"]]["d"][j])
            self.glyph_key = key
        return self.glyph_lines

    def selected_region(self, j, r, text, segments=None):
        self.multimark = []
        self.segments = segments or []
        self.win.selected = text
        self.chosen = text
        self.selection = (j, list(r))
        self.viewport().update()
        self.inline.hide()
        if text.strip() and not self.win.focusmode:
            x, y, w, h, scale = self.boxes[j]
            sy = self.verticalScrollBar().value()
            sx = self.horizontalScrollBar().value()
            r=f.Rect(r)*R.rotation(self,j)
            l = x + r[0] * scale - sx
            t = y + r[1] * scale - sy
            b = y + r[3] * scale - sy
            self.inline.adjustSize()
            left = max(
                3, min(self.viewport().width() - self.inline.width() - 3, round(l - 6))
            )
            top = round(t - self.inline.height() - 5)
            if top < 4:
                top = round(b + 5)
            if (
                top + self.inline.height() < self.viewport().height()
                and self.inline.width() + 6 < self.viewport().width()
            ):
                self.inline.move(left, top)
                self.inline.raise_()
                self.inline.show()

    def use_selection(self, key):
        if not self.selection or not self.chosen:
            return
        self.win.activepane(self)
        if key == "copy":
            if not policy.permit(self.win,"copy"):return
            app.clipboard().setText(self.chosen)
            self.win.msg.setText(L("Copied text"))
        elif key == "find":
            self.win.command("find")
            self.win.query.setText(self.chosen.strip()[:200])
            self.win.search()
        elif key == "clear":
            self.selection = None
            self.viewport().update()
        else:
            page, r = self.selection
            c = (
                getattr(self.win, "highcolor", "#ffd72f")
                if key == "highlight"
                else self.win.color
            )
            self.win.change(
                key,
                dict(
                    i=page,
                    r=r,
                    color=c,
                    align=True,
                    segments=self.segments,
                    alpha=self.win.highlight_alpha,
                ),
                page,
            )
        self.inline.hide()

    def bind(self, v):
        self.win.motion.stop_pan(self)
        if hasattr(self,"tiles"):
            self.tiles.stop()
        self.visible_keys.clear()
        self.scan_large=False
        self.probed_pages.clear()
        self.form_target = None
        R.initdoc(self,v)
        self.multimark=[]
        self.inline.hide()
        self.chosen = ""
        self.segments = []
        self.drag_areas = []
        self.pan = None
        self.drag = None
        self.v = v
        self.page = v.get("i", 0)
        self.mode = v.get("zoom", "Fit width")
        self.selection = None
        self.hits = []
        self.cache.clear()
        self.arrange(self.page)

    def scrolled(self):
        if not self.boxes or getattr(self, "resizing", False) or self.silent or self.single:
            return
        j = max(
            0,
            bisect.bisect_right(
                self.tops,
                self.verticalScrollBar().value()
                + min(115, self.viewport().height() / 3),
            )
            - 1,
        )
        if self.book and j and self.tops[j]==self.tops[j-1]: j-=1
        if j != self.page:
            self.page = j
            self.count.setText(str(j + 1))
            if not self.ref:
                self.win.sync(j)
            elif self.win.dual and self.win.follow.isChecked() and self.win.view.boxes:
                target = min(j, len(self.win.view.boxes) - 1)
                if self.win.view.page != target and not self.win.linking:
                    self.win.linking = True
                    try:
                        self.win.view.go(target)
                    finally:
                        self.win.linking = False

    def arrange(self, j=None):
        if not self.v:
            return
        R.arrange(self,j)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.v:
            j = self.page
            frac = 0
            if self.boxes and j < len(self.boxes):
                frac = (self.verticalScrollBar().value() - self.boxes[j][1]) / max(
                    1, self.boxes[j][3]
                )
            # During relayout, the scroll bar may clamp the last page to a
            # position that also shows the end of the previous page.
            self.resizing = True
            try:
                self.arrange(j)
                b = self.boxes[min(j, len(self.boxes) - 1)]
                if frac > 0:
                    self.verticalScrollBar().setValue(round(b[1] + frac * b[3]))
                self.reposition()
            finally:
                self.resizing = False

    def reposition(self):
        if self.win.typing and self.win.typing.pane is self:
            self.win.typing.place()

    def go(self, j):
        if not self.boxes:
            return
        j = max(0, min(j, len(self.boxes) - 1))
        R.track(self,j)
        if self.single and self.page!=j and not getattr(self,"laying",False):return self.arrange(j)
        self.verticalScrollBar().setValue(int(self.boxes[j][1] - 11))
        self.page = j
        self.count.setText(str(j + 1))
        if not self.ref:
            self.win.sync(j)

    def setzoom(self, z):
        if not self.boxes:
            return
        if z not in ["Fit width", "Fit page"]:
            try:
                z = str(min(800, max(10, int(float(z.rstrip("%")))))) + "%"
            except ValueError:
                z = "Fit width"
        j = self.page
        b = self.boxes[j]
        fraction = (self.verticalScrollBar().value() - b[1]) / max(b[3], 1)
        self.mode = z
        if not self.ref:
            self.v["zoom"] = z
        self.arrange(j)
        b = self.boxes[j]
        self.verticalScrollBar().setValue(int(b[1] + b[3] * fraction))
        if not self.ref:
            self.win.zoom.setCurrentText(L(z))
        self.reposition()

    def step(self, delta):
        if self.boxes:
            self.setzoom(
                str(
                    round(
                        self.boxes[self.page][-1]
                        * 75
                        * (1.15 if delta > 0 else 1 / 1.15)
                    )
                )
            )

    def wheelEvent(self, e):
        if self.single and not e.modifiers():
            dy=e.angleDelta().y();bar=self.verticalScrollBar()
            if (dy<0 and bar.value()>=bar.maximum()) or (dy>0 and bar.value()==0):
                self.go(self.page+(1 if dy<0 else -1));e.accept();return
        if e.modifiers() & Qt.ControlModifier:
            self.step(e.angleDelta().y())
            e.accept()
        else:
            super().wheelEvent(e)

    def scrollContentsBy(self, dx, dy):
        if hasattr(self, "inline"):
            self.inline.hide()
        self.viewport().update()
        self.reposition()

    def paintEvent(self, e):
        q = QPainter(self.viewport())
        q.fillRect(self.viewport().rect(), QColor(desk))
        try:
            if not self.v or self.v["id"] not in F.docs:
                return
            ox = self.horizontalScrollBar().value()
            oy = self.verticalScrollBar().value()
            doc = F.docs[self.v["id"]]["d"]
            q.setRenderHint(QPainter.SmoothPixmapTransform)
            self.visible_keys.clear()
            if hasattr(self,"tiles"): self.tiles.todo.clear()
            for j in R.visible(self,oy):
                x, y, w, h, s = self.boxes[j]
                x -= ox
                y -= oy
                if y > self.viewport().height():
                    break
                if y + h < 0:
                    continue
                rect = QRectF(x, y, w, h)
                q.fillRect(rect.adjusted(-1, -1, 2, 3), QColor("#26000000"))
                q.fillRect(rect, Qt.white)
                scale = min(self.devicePixelRatioF() * 1.25, 2.3)
                tile = 768
                window,(w,h)=R.begin_page(self,q,j,x,y,w,h,s)
                x=y=0
                rect=QRectF(0,0,w,h)
                for a in range(
                    max(0,int(window.left()//tile))*tile,
                    int(min(w,window.right()))+1,
                    tile,
                ):
                    for b in range(
                        max(0,int(window.top()//tile))*tile,
                        int(min(h,window.bottom()))+1,
                        tile,
                    ):
                        tw = min(tile, w - a)
                        th = min(tile, h - b)
                        if min(tw, th) < 0.5:
                            continue
                        key = (j, a, b, s, scale, self.win.night, self.v["rev"])
                        self.visible_keys.add(key)
                        if key not in self.cache:
                            try:
                                if Lf.async_tile(self,doc,key,[a/s,b/s,(a+tw)/s,(b+th)/s]):continue
                                editor = self.win.typing
                                page = (
                                    editor.preview[0]
                                    if editor
                                    and editor.preview
                                    and self is editor.pane
                                    and j == editor.page
                                    else doc[j]
                                )
                                im = image(
                                    page,
                                    s * scale,
                                    f.Rect(a / s, b / s, (a + tw) / s, (b + th) / s),annots=not self.hide_notes,
                                )
                                if self.win.night:
                                    im.invertPixels()
                                Lf.cache_tile(self,key,im)
                            except Exception:
                                q.setPen(Qt.red)
                                q.drawText(
                                    rect, Qt.AlignCenter, "Page rendering failed"
                                )
                                continue
                        self.cache.move_to_end(key)
                        q.drawImage(QRectF(x + a, y + b, tw, th), self.cache[key])

                def over(r, col):
                    q.fillRect(
                        QRectF(
                            x + r[0] * s,
                            y + r[1] * s,
                            (r[2] - r[0]) * s,
                            (r[3] - r[1]) * s,
                        ),
                        QColor(col),
                    )

                for idx,r in getattr(self,"multimark",[]):
                    if idx==j:over(r,"#665b91ff")
                for k, (idx, r) in enumerate(self.hits):
                    if idx == j:
                        over(r, "#aaff8a23" if k == self.win.hit else "#77ffcb27")
                if self.selection and self.selection[0] == j:
                    for box in self.segments or [self.selection[1]]:
                        over(box, "#665b91ff")
                if not self.ref:
                    import formbuttons
                    for field in doc[j].widgets():
                        if not formbuttons.visible(doc,field):continue
                        over(field.rect * doc[j].rotation_matrix, "#30577cff")
                if self.drag and self.drag[0] == j:
                    pts = self.drag[1]
                    q.save()
                    q.translate(x, y)
                    q.scale(s, s)
                    q.setClipRect(QRectF(0, 0, w / s, h / s))
                    t = self.win.tool
                    q.setRenderHint(QPainter.Antialiasing)
                    pen = QPen(QColor(self.win.color), self.win.widthpen)
                    pen.setCapStyle(Qt.RoundCap)
                    pen.setJoinStyle(Qt.RoundJoin)
                    q.setPen(pen)
                    shape = QRectF(pts[0], pts[-1]).normalized()
                    if t in (
                        "rectangle",
                        "ellipse",
                        "triangle",
                        "pen",
                        "arrow",
                        "line",
                    ):
                        q.setOpacity(self.win.opacity)
                        if self.win.shape_fill and t in (
                            "rectangle",
                            "ellipse",
                            "triangle",
                        ):
                            q.setBrush(QColor(self.win.shape_fill))
                    if t in ("pen", "marker", "eraser"):
                        if t != "pen":
                            col = QColor(
                                "#eb625b"
                                if t == "eraser"
                                else getattr(self.win, "highcolor", "#ffd72f")
                            )
                            pen = QPen(
                                col, 7 if t == "eraser" else self.win.marker_width
                            )
                            pen.setCapStyle(Qt.RoundCap)
                            pen.setJoinStyle(Qt.RoundJoin)
                            q.setPen(pen)
                            q.setOpacity(
                                0.6 if t == "eraser" else self.win.marker_alpha
                            )
                        q.drawPolyline(QPolygonF(pts))
                    elif t in ("line", "arrow"):
                        q.drawLine(pts[0], pts[-1])
                        if t == "arrow":
                            path = QLineF(pts[-1], pts[0])
                            for turn in (-24, 24):
                                tip = QLineF(path)
                                tip.setLength(
                                    min(12 + self.win.widthpen, path.length() * 0.5)
                                )
                                tip.setAngle(path.angle() + turn)
                                q.drawLine(tip)
                    elif t == "ellipse":
                        q.drawEllipse(shape)
                    elif t == "rectangle":
                        q.drawRect(shape)
                    elif t == "triangle":
                        q.drawPolygon(
                            QPolygonF(
                                [
                                    QPointF(shape.center().x(), shape.top()),
                                    shape.bottomRight(),
                                    shape.bottomLeft(),
                                ]
                            )
                        )
                    elif (
                        t in ("image", "sign") and not self.win.picture_preview.isNull()
                    ):
                        im = self.win.picture_preview
                        fit = QRectF(
                            QPointF(),
                            QSizeF(im.size()).scaled(shape.size(), Qt.KeepAspectRatio),
                        )
                        fit.moveCenter(shape.center())
                        q.setOpacity(0.85)
                        q.drawImage(fit, im)
                    elif t == "moveobject":
                        a = editing.hit(doc[j], pts[0].x(), pts[0].y())
                        if a:
                            r = f.Rect(a["box"])
                            delta = pts[-1] - pts[0]
                            q.setPen(QPen(QColor(accent), 1, Qt.DashLine))
                            q.drawRect(
                                QRectF(
                                    r.x0 + delta.x(),
                                    r.y0 + delta.y(),
                                    r.width,
                                    r.height,
                                )
                            )
                    elif (
                        t in ("selecttext", "highlight", "strikeout", "underline")
                        and self.drag_areas
                    ):
                        col = QColor(
                            getattr(self.win, "highcolor", "#ffd72f")
                            if t == "highlight"
                            else self.win.color
                        )
                        for xx, yy, xx2, yy2 in self.drag_areas:
                            if t in ("selecttext", "highlight"):
                                col.setAlphaF(
                                    0.32
                                    if t == "selecttext"
                                    else self.win.highlight_alpha
                                )
                                q.fillRect(QRectF(xx, yy, xx2 - xx, yy2 - yy), col)
                            else:
                                q.setPen(QPen(col, 1.0))
                                cy = (yy + yy2) / 2 if t == "strikeout" else yy2
                                q.drawLine(QPointF(xx, cy), QPointF(xx2, cy))
                    elif t != "selecttext":
                        q.fillRect(
                            shape,
                            QColor("#77f4d443" if t == "highlight" else "#404568e8"),
                        )
                        q.drawRect(shape)
                    q.restore()
                q.restore()
            R.rulers(self,q)
        finally:
            q.end()

    def where(self, e, j=None):
        x = e.position().x() + self.horizontalScrollBar().value()
        y = e.position().y() + self.verticalScrollBar().value()
        if j is None:
            j = R.index(self,x,y)
            if j < 0:
                return None, None
            a, b, w, h, s = self.boxes[j]
            if not (a <= x <= a + w and b <= y <= b + h):
                return None, None
        a, b, w, h, s = self.boxes[j]
        hit=f.Point(min(w,max(0,x-a))/s,min(h,max(0,y-b))/s)*~R.rotation(self,j)
        return j,QPointF(*hit)

    def mousePressEvent(self, e):
        if not self.v:
            return
        self.form_target = None
        self.win.committyping()
        self.win.activepane(self)
        if e.button() == Qt.RightButton:
            j, point = self.where(e)
            if j is not None and self.win.tool != "selecttext":
                obj = editing.hit(self.win.doc[j], point.x(), point.y())
                if obj:
                    self.win.element_menu(j, obj, e.globalPosition().toPoint())
                    return
            self.win.context(e.globalPosition().toPoint())
            return
        if self.win.tool == "hand" or e.button() == Qt.MiddleButton:
            self.pan = (
                e.position(),
                self.horizontalScrollBar().value(),
                self.verticalScrollBar().value(),
                self.viewport().cursor(),
            )
            self.viewport().setCursor(Qt.ClosedHandCursor)
            self.setFocus()
            return
        j, pt = self.where(e)
        if j is None:
            return
        self.drag_areas = []
        self.multimark=[]
        self.drag = (j, [pt])
        self.inline.hide()
        self.selection = None
        self.setFocus()

    def mouseDoubleClickEvent(self, e):
        if (
            not self.v
            or self.win.tool not in ("select", "selecttext")
            or e.button() != Qt.LeftButton
        ):
            return super().mouseDoubleClickEvent(e)
        j, pt = self.where(e)
        if j is None:
            return
        self.drag = None
        p = self.win.doc[j]
        for word in p.get_text("words"):
            rect = f.Rect(word[:4]) * p.rotation_matrix
            if f.Point(pt.x(), pt.y()) in rect:
                self.selected_region(j, rect, word[4])
                self.win.msg.setText(L("Ctrl+C to copy   ·   Right-click to mark up"))
                self.viewport().update()
                return

    def endpoint(self, j, pts, e):
        p = self.where(e, j)[1]
        if e.modifiers() & Qt.ShiftModifier:
            end = editing.snap_point(
                (pts[0].x(), pts[0].y()), (p.x(), p.y()), self.win.tool
            )
            return QPointF(*end)
        return p

    def mouseMoveEvent(self, e):
        if self.pan:
            start, x, y, _ = self.pan
            dx = e.position() - start
            self.horizontalScrollBar().setValue(x - round(dx.x()))
            self.verticalScrollBar().setValue(y - round(dx.y()))
            return
        if not self.drag:
            return
        j, pts = self.drag
        pos = self.endpoint(j, pts, e)
        pts.append(pos)
        if self.drag and self.win.tool in (
            "selecttext",
            "highlight",
            "strikeout",
            "underline",
        ):
            self.drag_areas = editing.selection(
                self.glyphs(j), (pts[0].x(), pts[0].y()), (pos.x(), pos.y())
            )[1]
        self.viewport().update()

    def mouseReleaseEvent(self, e):
        if self.pan:
            self.viewport().setCursor(self.pan[3])
            self.pan = None
            return
        if not self.drag:
            return
        j, pts = self.drag
        self.drag = None
        if R.cross(self,j,pts[0],e):return
        pos = self.endpoint(j, pts, e)
        pts.append(pos)
        if self.drag and self.win.tool in (
            "selecttext",
            "highlight",
            "strikeout",
            "underline",
        ):
            self.drag_areas = editing.selection(
                self.glyphs(j), (pts[0].x(), pts[0].y()), (pos.x(), pos.y())
            )[1]
        self.viewport().update()
        self.win.gesture(j, [(p.x(), p.y()) for p in pts])

    def focusNextPrevChild(self, forward):
        if (getattr(self, "v", None) and self is self.win.view and self.hasFocus()
                and self.win.tool == "select" and self.boxes):
            import formsplus
            page = self.win.doc[self.page]
            fields = formsplus.tab_order(page)
            keys = [(self.page,x) for x,_,_ in fields]
            pos = (keys.index(self.form_target) + (1 if forward else -1)
                   if self.form_target in keys else (0 if forward else len(keys)-1))
            if 0 <= pos < len(keys):
                self.form_target = keys[pos]
                _, label, bounds = fields[pos]
                rect = bounds * page.rotation_matrix
                self.selected_region(self.page, rect, "")
                x, y, _, _, scale = self.boxes[self.page]
                for bar, start, offset in ((self.verticalScrollBar(),y,rect.y0),
                                           (self.horizontalScrollBar(),x,rect.x0)):
                    bar.setValue(round(start + offset * scale - bar.pageStep() * .4))
                self.win.msg.setText(f"Field {pos+1} of {len(fields)}   ·   {label}   ·   Enter to fill")
                return True
            self.form_target = None
        return super().focusNextPrevChild(forward)

    def keyPressEvent(self, e):
        if (self.form_target and self.v and self.form_target[0] == self.page
                and self.win.tool == "select" and e.key() in (Qt.Key_Enter, Qt.Key_Return)):
            import formsplus
            page = self.win.doc[self.page]
            for key, _, rect in formsplus.tab_order(page):
                if key == self.form_target[1]:
                    pt = ((rect.tl + rect.br) / 2) * page.rotation_matrix
                    self.win.gesture(self.page, [tuple(pt)] * 2)
                    e.accept()
                    return
        if self.v and e.modifiers() & Qt.AltModifier and e.key() in (Qt.Key_Left,Qt.Key_Right):R.history(self.win,e.key()==Qt.Key_Left);e.accept();return
        if (
            self.v
            and e.matches(QKeySequence.SelectAll)
            and self.win.tool == "selecttext"
        ):
            content, rs = editing.selection(self.glyphs(self.page), None, None, True)
            if rs:
                self.selected_region(self.page, editing.union(rs), content, rs)
            return
        if e.key() in [Qt.Key_Left, Qt.Key_Right]:
            self.go(self.page + (1 if e.key() == Qt.Key_Right else -1))
        else:
            super().keyPressEvent(e)


groups = {
    "Read": [
        ("select", "MousePointer2", "Select and fill"),
        ("selecttext", "TextSelect", "Select text"),
        ("hand", "Hand", "Pan page"),
    ],
    "Edit PDF": [
        ("editor", "FilePen", "Edit PDF"),
        ("moveobject", "Move", "Move text or image"),
        ("replace", "TextCursorInput", "Edit text"),
        ("text", "Type", "Add text"),
        ("image", "ImagePlus", "Add image"),
        ("resizeimage", "Scaling", "Resize image"),
        ("stamp", "Stamp", "Add stamp"),
        ("watermark", "Blend", "Watermark"),
        ("numbers", "ListOrdered", "Page numbers"),
        ("header", "PanelTop", "Header or footer"),
        ("bates", "ListOrdered", "Bates numbering"),
    ],
    "Comment": [
        ("note", "StickyNote", "Comment"),
        ("highlight", "Highlighter", "Highlight"),
        ("pen", "Pencil", "Draw"),
        ("marker", "PenLine", "Freehand highlighter"),
        ("eraser", "Eraser", "Erase markup"),
        ("triangle", "Triangle", "Triangle"),
        ("underline", "Underline", "Underline"),
        ("strikeout", "Strikethrough", "Strikeout"),
        ("line", "Minus", "Line"),
        ("arrow", "MoveUpRight", "Arrow"),
        ("ellipse", "Circle", "Ellipse"),
        ("rectangle", "Square", "Rectangle"),
    ],
    "Organize": [
        ("organize", "LayoutGrid", "Organize pages"),
        ("merge", "Combine", "Combine files"),
        ("resize", "Scaling", "Resize pages"),
        ("crop", "Crop", "Crop page"),
        ("rotate", "RotateCw", "Rotate pages"),
        ("blank", "FilePlus2", "Insert blank page"),
        ("move", "Move", "Move page"),
        ("duplicate", "Copy", "Duplicate page"),
        ("delete", "Trash2", "Delete pages"),
        ("extract", "Files", "Extract pages"),
        ("split", "Scissors", "Split into files"),
    ],
    "Fill and sign": [
        ("sign", "Signature", "Draw signature"),
        ("certificate", "FileKey2", "Sign with certificate"),
        ("detectfields", "FormInput", "Detect form fields"),
        ("textbox", "TextCursorInput", "New text field"),
        ("checkbox", "SquareCheck", "New checkbox"),
        ("flatten", "Layers", "Flatten form and notes"),
    ],
    "Process": [
        ("ocr", "ScanText", "Scan and OCR"),
        ("scanner", "ScanLine", "Scan from device"),
        ("comparefiles", "FileDiff", "Compare files"),
        ("protect", "Lock", "Protect PDF"),
        ("redact", "SquareDashed", "Redact area"),
        ("redacttext", "SearchSlash", "Find and redact"),
        ("small", "FileImage", "Image-only PDF"),
        ("compress", "Archive", "Compress PDF"),
        ("export", "FileOutput", "Export as…"),
        ("metadata", "Info", "Properties"),
    ],
}
defaultQuick = [
    "select",
    "selecttext",
    "hand",
    "editor",
    "note",
    "highlight",
    "pen",
    "replace",
    "text",
    "image",
    "sign",
    "ocr",
    "export",
]
fixedTools = {
    "undo": ("Undo2", "Undo   Ctrl+Z"),
    "redo": ("Redo2", "Redo   Ctrl+Y"),
    "pin": ("PinOff", "Hide toolbar   Ctrl+T"),
    "configure": ("SlidersHorizontal", "Customize quick tools"),
    "dockbar": ("PanelLeft", "Toolbar position"),
}
interaction = {
    "selecttext",
    "moveobject",
    "eraser",
    "marker",
    "triangle",
    "select",
    "hand",
    "replace",
    "text",
    "image",
    "resizeimage",
    "stamp",
    "note",
    "highlight",
    "pen",
    "underline",
    "strikeout",
    "line",
    "arrow",
    "ellipse",
    "rectangle",
    "crop",
    "sign",
    "checkbox",
    "textbox",
    "redact",
}
actions = {k: (ic, s) for entries in groups.values() for k, ic, s in entries}
outputs = {
    "PDF document": "save",
    "Word · editable text (.docx)": "docx",
    "PowerPoint · page images (.pptx)": "pptx",
    "Excel · tables or lines (.xlsx)": "xlsx",
    "Rich text (.rtf)": "rtf",
    "Web page (.html)": "html",
    "Plain text (.txt)": "txt",
    "Comments and highlights (.txt)": "comments",
    "PNG pages (.zip)": "png",
    "JPEG pages (.zip)": "jpg",
    "WebP pages (.zip)": "webp",
    "SVG pages (.zip)": "svg",
    "Split into PDF files": "split",
}
papers = [
    "Fit width",
    "Fit page",
    "25%",
    "50%",
    "75%",
    "100%",
    "125%",
    "150%",
    "200%",
    "300%",
    "400%",
    "600%",
    "800%",
]
types = "Supported files (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.txt *.md *.markdown *.docx *.epub *.mobi *.fb2 *.cbz *.xps *.eml *.msg *.svg *.html *.htm *.webp);;PDF (*.pdf);;Books and comics (*.epub *.mobi *.fb2 *.cbz);;Saved mail (*.eml *.msg);;Web and Markdown (*.md *.markdown *.html *.htm *.svg);;All files (*)"


def ask(title, fields={}, note="", ok="Apply"):
    dlg = QDialog(win)
    dlg.setWindowTitle(L(title))
    dlg.setMinimumWidth(415)
    _, l = box(dlg, pad=18, gap=9)
    l.addWidget(label(title, "title"))
    if note:
        z = label(note, "muted")
        z.setWordWrap(True)
        z.setMinimumWidth(370)
        l.addWidget(z)
    gets = {}
    inputs = {}
    for k, desc in fields.items():
        text, v, *rest = desc
        kind = rest[0] if rest else ""
        if text and not isinstance(v, bool):
            l.addWidget(label(text))
        if k == "range" and win.v:
            b = PageRange(len(win.doc), win.i, v)
            get = b.text
        elif kind == "pad":
            b = Signature()
            get = b.data
            l.addWidget(btn("Clear signature", "Eraser", b.clear))
        elif kind == "area":
            b = QTextEdit()
            b.setPlainText(str(v))
            b.setFixedHeight(94)
            get = b.toPlainText
        elif isinstance(kind, list):
            b = choices(kind, v)
            get = b.currentData
        elif isinstance(v, bool):
            b = QCheckBox(L(text))
            b.setChecked(v)
            get = b.isChecked
        elif isinstance(v, (int, float)):
            b = QDoubleSpinBox()
            b.setRange(0.1, 100000)
            b.setValue(v)
            get = b.value
        else:
            b = QLineEdit(str(v or ""))
            get = b.text
            if kind == "password":
                b.setEchoMode(QLineEdit.Password)
        b.setAccessibleName(L(text))
        inputs[k] = b
        gets[k] = get
        l.addWidget(b)
    if "paper" in inputs:

        def setpaper(name):
            if name != "Custom":
                w, h = sizes[name]
                inputs["w"].setValue(w)
                inputs["h"].setValue(h)

        inputs["paper"].activated.connect(lambda i:setpaper(inputs["paper"].itemData(i)))
        for k in ("w", "h"):
            inputs[k].lineEdit().textEdited.connect(
                lambda *_: inputs["paper"].setCurrentText(L("Custom"))
            )
    row, r = box(row=True)
    r.addStretch()
    r.addWidget(btn("Cancel", None, dlg.reject))
    b = btn(ok, None, dlg.accept, "primary")
    b.setDefault(True)
    if isinstance(inputs.get("range"), PageRange):
        rng = inputs["range"]
        b.setEnabled(rng.valid)
        rng.validChanged.connect(b.setEnabled)
    r.addWidget(b)
    l.addWidget(row)
    dlg.setAttribute(Qt.WA_DeleteOnClose, False)
    accepted = dlg.exec()
    dlg.deleteLater()
    if accepted:
        if any(isinstance(b, Signature) and not b.drawn for b in inputs.values()):
            raise ValueError("Draw a signature before placing it.")
        return {k: fn() for k, fn in gets.items()}
    return None


def confirm(title, text):
    return (
        QMessageBox.question(
            win, L(title), L(text), QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        == QMessageBox.Yes
    )


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowIcon(QIcon(str(root / "folio.ico")))
        self.setAcceptDrops(True)
        self.typing = None
        self.typeface = "sans"
        self.dual = False
        self.linking = False
        self.settings = W.settings()
        self.motion = motion.install(self.settings.value("reduceMotion", "no") == "yes")
        W.init(self)
        S.init(self)
        self.theme = self.settings.value("theme", "Pearl")
        self.px = int(self.settings.value("px", 13))
        self.custom = self.settings.value("accent", "")
        style(self.theme, self.px, self.custom)
        if not self.settings.contains("readerLayout"):
            self.settings.setValue("side", "")
            self.settings.setValue("inspector", 0)
            self.settings.setValue("barHeight", 36)
            self.settings.setValue("iconsOnly", 1)
            self.settings.setValue("readerLayout", 1)
        self.barsize = int(self.settings.value("barHeight", 36))
        self.iconsonly = bool(int(self.settings.value("iconsOnly", 1)))
        self.lw = int(self.settings.value("leftWidth", 222))
        self.rw = int(self.settings.value("rightWidth", 255))
        self.inspector = bool(int(self.settings.value("inspector", 0)))
        self.ratio = int(self.settings.value("splitRatio", 50))
        self.files = {}
        self.closedtabs = []
        self.v = None
        self.side = self.settings.value("side", "")
        if self.side == "Organize":
            self.side = ""
        self.tool = "select"
        self.color = "#3453c9"
        self.widthpen = 2
        self.opacity = 1.0
        self.highlight_alpha = 0.48
        self.marker_alpha = 0.34
        self.marker_width = 14.0
        self.shape_fill = None
        self.edit_mode = False
        self.picture_preview = QImage()
        self.fontsize = 14
        self.night = False
        self.hit = 0
        self.pinned = self.settings.value("pin", "yes") == "yes"
        self.focusmode = False
        self.recents = json.loads(self.settings.value("recent", "[]"))
        self.resize(1260, 826)
        self.setMinimumSize(660, 460)
        self.setWindowTitle("Filer")
        if self.settings.contains("geometry"):
            self.restoreGeometry(self.settings.value("geometry"))
        central, l = box(gap=0)
        self.setCentralWidget(central)
        self.top, t = box(row=True, gap=3, pad=4)
        self.top.setObjectName("line")
        l.addWidget(self.top)
        self.menubtn = btn("", "Menu", self.showmenu, "", "Menu   Alt+M")
        t.addWidget(self.menubtn)
        self.logo = btn("", None, lambda: self.activate(None), "", "Home   Ctrl+H")
        self.logo.setIcon(self.windowIcon())
        self.logo.setIconSize(QSize(23, 23))
        t.addWidget(self.logo)
        self.tabs = W.Tabs(self)
        self.tabs.setExpanding(False)
        self.tabs.setMovable(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setDrawBase(False)
        self.tabs.setElideMode(Qt.ElideMiddle)
        self.tabs.currentChanged.connect(self.tabchanged)
        self.tabs.tabCloseRequested.connect(self.closefile)
        self.tabs.tabBarClicked.connect(
            lambda n: self.tabchanged(n) if not self.v else None
        )
        t.addWidget(self.tabs, 1)
        t.addWidget(btn("", "Plus", self.open, "", "Open files  Ctrl+O"))
        self.findtools = W.Search(self)
        t.addWidget(self.findtools)
        self.docbuttons = []
        for ic, tip, fn in [
            ("Search", "Find in document   Ctrl+F", lambda: self.command("find")),
            ("Wrench", "Find a tool   Ctrl+K", self.toolbox),
        ]:
            b = btn("", ic, fn, "", tip)
            self.docbuttons.append(b)
            t.addWidget(b)
        self.splitbtn = btn("", "Columns2", self.compare, "", "Split view  Ctrl+2")
        self.splitbtn.setContextMenuPolicy(Qt.CustomContextMenu)
        self.splitbtn.customContextMenuRequested.connect(
            lambda p: W.split_menu(self, p)
        )
        self.splitbtn.setCheckable(True)
        t.addWidget(self.splitbtn)
        self.detailbtn = btn(
            "", "PanelRightOpen", self.toggledetails, "", "Document details  Ctrl+3"
        )
        self.detailbtn.setCheckable(True)
        t.addWidget(self.detailbtn)
        t.addWidget(btn("", "Palette", self.preferences, "", "Appearance and settings"))
        t.addWidget(
            btn("", "SlidersHorizontal", lambda: W.panel(self), "", "Workspace")
        )
        self.alltools=btn("","Blocks",lambda:S.browser(self),"","All tools   Ctrl+Shift+K")
        t.addWidget(self.alltools)
        self.printbtn = btn("", "Printer", self.printdoc, "", "Print   Ctrl+P")
        t.addWidget(self.printbtn)
        self.docbuttons.append(self.printbtn)
        self.savebtn = btn("", "Save", self.save, "primary", "Save   Ctrl+S")
        t.addWidget(self.savebtn)
        self.bar = QuickBar()
        self.bar.setAccessibleName(L("Quick tools"))
        self.bar.setIconSize(QSize(18, 18))
        self.grip = ToolbarGrip(self)
        self.edit_strip, self.edit_row = box(row=True, pad=2, gap=2)
        l.addWidget(self.edit_strip)
        self.edit_strip.hide()
        self.opts, self.opt = box(row=True, pad=3)
        l.addWidget(self.opts)
        self.jobs = JobStrip(self)
        l.addWidget(self.jobs)
        self.banner, brow = box(row=True, pad=4)
        self.result = label("")
        self.result.setWordWrap(True)
        brow.addWidget(self.result, 1)
        brow.addWidget(btn("", "X", self.banner.hide, "", "Dismiss"))
        l.addWidget(self.banner)
        self.banner.hide()
        self.hidebanner = QTimer(self)
        self.hidebanner.setSingleShot(True)
        self.hidebanner.timeout.connect(self.banner.hide)
        self.stack = QStackedWidget()
        l.addWidget(self.stack, 1)
        self.home = QScrollArea()
        self.home.setWidgetResizable(True)
        self.stack.addWidget(self.home)
        self.work, line = box(row=True, gap=0)
        self.stack.addWidget(self.work)
        self.rail, self.rl = box(gap=4, pad=3)
        self.rail.setObjectName("rail")
        self.canvas = Splitter()
        line.addWidget(self.canvas, 1)
        line.addWidget(self.rail)
        self.palettebar = PaletteBar(self, line)
        self.panel = QScrollArea()
        self.panel.setWidgetResizable(True)
        self.panel.setMinimumWidth(168)
        self.panel.setMaximumWidth(520)
        self.canvas.addWidget(self.panel)
        self.split = Splitter()
        self.split.setMinimumWidth(240)
        self.canvas.addWidget(self.split)
        self.details = QScrollArea()
        self.details.setWidgetResizable(True)
        self.details.setMinimumWidth(180)
        self.details.setMaximumWidth(520)
        self.canvas.addWidget(self.details)
        for j in (0, 1, 2):
            self.canvas.setStretchFactor(j, int(j == 1))
        self.left = View(self)
        self.first = self.left
        self.right = View(self, True)
        self.view = self.left
        self.ref = self.right
        self.follow = QCheckBox(L("Sync"))
        self.follow.toggled.connect(
            lambda val: self.sync(self.i) if val and self.v else None
        )
        self.follow.setToolTip(L("Keep the same page number in both panes"))
        for j, vw in enumerate([self.left, self.right]):
            vw.host, col = box(gap=0)
            self.split.addWidget(vw.host)
            vw.heading, hr = box(row=True, gap=4, pad=5)
            col.addWidget(vw.heading)
            col.addWidget(vw, 1)
            vw.chooser = QComboBox()
            vw.chooser.setSizeAdjustPolicy(
                QComboBox.AdjustToMinimumContentsLengthWithIcon
            )
            vw.chooser.setMinimumWidth(53)
            vw.chooser.setParent(vw.heading)
            vw.chooser.hide()
            W.pane_tabs(self, vw, hr)
            vw.chooser.activated.connect(lambda i, x=vw: self.choosepane(x, i))
            vw.count = label("", "muted")
            hr.addWidget(vw.count)
            vw.openbutton = btn(
                "", "FolderOpen", partial(self.openpane, vw), "", "Open a PDF here"
            )
            hr.addWidget(vw.openbutton)
            if j:
                hr.addWidget(btn("", "X", self.endsplit, "", "Close split view"))
            else:
                hr.addWidget(self.follow)
                self.swapbtn = btn("", "ArrowRightLeft", self.swap, "", "Swap sides")
                hr.addWidget(self.swapbtn)
            vw.heading.hide()
        self.right.host.hide()
        self.secondary = self.right.host
        self.canvas.splitterMoved.connect(self.onpanels)
        self.split.splitterMoved.connect(self.onsplit)
        self.tabs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.customContextMenuRequested.connect(self.tabmenu)
        self.applylayout()
        self.foot, z = box(row=True, gap=2, pad=2)
        self.lookup = QTimer(self)
        self.lookup.setSingleShot(True)
        self.lookup.timeout.connect(self.search_step)
        self.foot.setObjectName("foot")
        z.setContentsMargins(12, 2, 5, 2)
        l.addWidget(self.foot)
        self.msg = label("", "muted")
        self.msg.setMinimumWidth(0)
        self.msg.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        z.addWidget(self.msg, 1)
        self.navigator, z = box(row=True, gap=2, pad=2)
        self.foot.layout().addWidget(self.navigator)
        z.addWidget(
            btn(
                "", "ChevronLeft", lambda: self.view.go(self.i - 1), "", "Previous page"
            )
        )
        self.num = QSpinBox()
        self.num.setMinimum(1)
        self.num.setButtonSymbols(QSpinBox.NoButtons)
        self.num.setMinimumWidth(51)
        self.num.editingFinished.connect(lambda: self.view.go(self.num.value() - 1))
        z.addWidget(self.num)
        self.total = label("")
        z.addWidget(self.total)
        z.addWidget(
            btn("", "ChevronRight", lambda: self.view.go(self.i + 1), "", "Next page")
        )
        z.addSpacing(12)
        z.addWidget(btn("", "Minus", lambda: self.view.step(-1), "", "Zoom out"))
        self.zoom = choices(papers, "Fit width", lambda z: self.view.setzoom(z))
        self.zoom.setEditable(True)
        self.zoom.setInsertPolicy(QComboBox.NoInsert)
        self.zoom.lineEdit().returnPressed.connect(
            lambda: self.view.setzoom(next((item for item in papers if L(item)==self.zoom.currentText()),self.zoom.currentText()))
        )
        z.addWidget(self.zoom)
        z.addWidget(btn("", "Plus", lambda: self.view.step(1), "", "Zoom in"))
        z.addWidget(
            btn(
                "",
                "MoveHorizontal",
                lambda: self.view.setzoom("Fit width"),
                "",
                "Fit width",
            )
        )
        z.addWidget(btn("", "Maximize", self.focus, "", "Focus mode  F11"))
        W.dock(self)
        self.build_editor()
        self.menus()
        self.menushortcut = QShortcut(QKeySequence("Alt+M"), self)
        self.menushortcut.activated.connect(self.showmenu)
        self.rebuild(refresh_home=False)
        self.resizebar(self.barsize)
        self.activate(None)

    @property
    def i(self):
        return self.v.get("i", 0) if self.v else 0

    @property
    def doc(self):
        return F.docs[self.v["id"]]["d"]

    def call(self, op, **a):
        return F.api({"id": self.v["id"], "i": self.i, "op": op, **a})

    def menus(self):
        import updates, updatefeed
        for a in getattr(self, "accelerators", []):
            self.removeAction(a)
        self.accelerators = []
        self.commands = {}
        if hasattr(self, "popup"):
            self.popup.deleteLater()
        self.popup = QMenu(self)

        def item(m, t, fn, key=None):
            a = m.addAction(L(t))
            a.triggered.connect(lambda *_: fn())
            W.bind(self, t, a, key)
            return a

        m = self.popup.addMenu(L("File"))
        item(m, "Open files…", self.open, "Ctrl+O")
        item(m, "Organize pages…", partial(self.command, "organize"), "Ctrl+Shift+G")
        item(m, "Reopen closed tab", self.restoreclosed, "Ctrl+Shift+T")
        item(m, "New PDF…", lambda: self.command("new"), "Ctrl+N")
        item(m, "Scan from device…", self.scan_device)
        item(m, "Scan and OCR…", self.startscan, "Ctrl+Shift+O")
        self.recentmenu = m.addMenu(L("Open recent"))
        self.recentmenu.aboutToShow.connect(self.recentmenuitems)
        item(m, "Open containing folder", self.folder)
        item(m, "Close tab", lambda: self.closefile(self.tabs.currentIndex()), "Ctrl+W")
        m.addSeparator()
        item(m, "Save", self.save, "Ctrl+S")
        item(m, "Save as…", lambda: self.output("save"), "Ctrl+Shift+S")
        item(m, "Export as…", lambda: self.command("export"), "Ctrl+E")
        item(m, "Print…", self.printdoc, "Ctrl+P")
        item(m, "Exit", lambda: W.quit_all(self))
        item(m, "Close window", self.close, "Alt+F4")
        m = self.popup.addMenu(L("Edit"))
        item(m, "Edit PDF", partial(self.command, "editor"), "Ctrl+J")
        item(m, "Paste image or text", self.place_clipboard, "Ctrl+V")
        item(m, "Select text", partial(self.command, "selecttext"), "Ctrl+Alt+S")
        for k, s, key in [
            ("undo", "Undo", "Ctrl+Z"),
            ("redo", "Redo", "Ctrl+Y"),
            ("copy", "Copy selected text", "Ctrl+C"),
            ("copyall", "Copy page text", "Ctrl+Shift+C"),
            ("find", "Find…", "Ctrl+F"),
            ("replace", "Edit text", None),
            ("text", "Add text", None),
            ("note", "Add comment", None),
        ]:
            item(m, s, partial(self.command, k), key)
        item(m, "Next match", partial(self.repeat_search, 1), "F3")
        item(m, "Previous match", partial(self.repeat_search, -1), "Shift+F3")
        m = self.popup.addMenu(L("View"))
        for t, fn, key in [
            ("Home", lambda: self.activate(None), "Ctrl+H"),
            ("Zoom in", lambda: self.view.step(1), "Ctrl+="),
            ("Zoom out", lambda: self.view.step(-1), "Ctrl+-"),
            ("Fit page", lambda: self.view.setzoom("Fit page"), "Ctrl+0"),
            ("Actual size", lambda: self.view.setzoom("100%"), "Ctrl+1"),
            ("Split view", self.compare, "Ctrl+2"),
            ("Document details", self.toggledetails, "Ctrl+3"),
            ("Reset panel widths", self.resetpanels, None),
            ("Focus mode", self.focus, "F11"),
            ("Invert pages", self.invert, "Ctrl+I"),
            ("Read page aloud", self.speak, None),
            ("Stop reading", self.silence, None),
            ("Pin or hide toolbar", self.pin, "Ctrl+T"),
            ("Next tab", self.nexttab, "Ctrl+Tab"),
        ]:
            item(m, t, fn, key)
        positions = m.addMenu(L("Quick toolbar"))
        for name in ["Left", "Right", "Floating"]:
            item(positions, name, partial(self.palettebar.dock, name))
        item(positions, "Minimize or expand", self.palettebar.toggle, "Ctrl+Alt+T")
        item(positions, "Customize tools…", self.configurebar)
        for t in ["Tools", "Pages", "Bookmarks", "Comments", "Search"]:
            item(m, t, partial(self.showside, t))
        m = self.popup.addMenu(L("Tools"))
        item(m, "Find a tool…", self.toolbox, "Ctrl+K")
        item(m, "Customize quick tools…", self.configurebar)
        m.addSeparator()
        for title, items in groups.items():
            sm = m.addMenu(L(title))
            for k, ic, s in items:
                item(sm, s, partial(self.command, k)).setIcon(icon(ic))
        m = self.popup.addMenu(L("Print"))
        item(m, "Print document…", self.printdoc)
        item(m, "Page size…", lambda: self.command("resize"))
        W.workmenu(self, item)
        S.wire(self)
        m = self.popup.addMenu(L("Settings"))
        item(m, "Appearance and preferences…", self.preferences, "Ctrl+,")
        item(m, "Clear recent files", self.clearrecent)
        m = self.popup.addMenu(L("Help"))
        item(m, "Check for updates…", lambda: updates.show(self))
        if W.portable():
            item(m, "Install Filer on this PC", lambda: W.install(self))
        item(m, "Open practice PDF", self.demo, "F1")
        item(
            m,
            "User guide",
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(root / "README.txt"))
            ),
        )
        item(
            m,
            "About Filer",
            lambda: QMessageBox.information(
                self,
                "Filer",
                f"Filer for Windows {updatefeed.installed()}\nLocal PDF reader and editor\n\nQt • PyMuPDF • Tesseract • pyHanko\nSee README.txt for licenses and limitations.",
            ),
        )

    def showEvent(self, e):
        super().showEvent(e)
        W.shown(self)

    def changeEvent(self, e):
        super().changeEvent(e)
        W.changed(self, e)

    def showmenu(self):
        if self.focusmode:
            self.focus()
        self.popup.popup(self.menubtn.mapToGlobal(QPoint(0, self.menubtn.height() + 3)))

    def toolbox(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(L("Find a tool"))
        _, layout = box(dlg, gap=8, pad=14)
        search = QLineEdit()
        search.setPlaceholderText(L("Search tools, for example OCR, merge or Word"))
        search.setClearButtonEnabled(True)
        layout.addWidget(search)
        results = QListWidget()
        results.setIconSize(QSize(19, 19))
        layout.addWidget(results, 1)
        items = []
        for title, group in groups.items():
            for k, ic, name in group:
                items.append((k, ic, name, title))
        items.extend(
            [
                ("find", "Search", "Find text", "Read"),
                ("print", "Printer", "Print", "File"),
                ("splitview", "Columns2", "Split view", "Read"),
                ("configure", "SlidersHorizontal", "Customize quick tools", "Settings"),
            ]
        )
        aliases = {
            "export": "excel svg png jpeg image word ppt powerpoint convert conversion docx text zip html",
            "merge": "merge insert",
            "split": "extract",
            "ocr": "scanned recognize language searchable",
            "certificate": "digital signature",
            "sign": "fill signature",
            "protect": "password encryption",
            "resize": "paper size a4",
            "replace": "modify change",
            "comparefiles": "diff versions revision differences",
            "note": "sticky note",
            "find": "search",
            "hand": "move scroll",
        }

        def fill(query):
            results.clear()
            for k, ic, name, title in items:
                words = " ".join(
                    (k, name, title, L(name), L(title), aliases.get(k, ""))
                ).lower()
                if not all(w in words for w in query.lower().split()):
                    continue
                item = QListWidgetItem(icon(ic), L(name) + "     ·     " + L(title))
                item.setData(Qt.UserRole, k)
                results.addItem(item)
            if results.count():
                results.setCurrentRow(0)

        def choose(*_):
            if results.currentItem():
                dlg.accept()

        def step(n):
            if results.count():
                results.setCurrentRow((results.currentRow() + n) % results.count())

        for key, offset in [("Down", 1), ("Up", -1)]:
            sc = QShortcut(QKeySequence(key), search)
            sc.setContext(Qt.WidgetShortcut)
            sc.activated.connect(partial(step, offset))
        search.textChanged.connect(fill)
        search.returnPressed.connect(choose)
        results.itemClicked.connect(choose)
        results.itemActivated.connect(choose)
        fill("")
        dlg.resize(420, min(485, self.height() - 40))
        search.setFocus()
        if dlg.exec() and results.currentItem():
            k = results.currentItem().data(Qt.UserRole)
            if k == "splitview":
                self.compare()
            elif k == "configure":
                self.configurebar()
            elif self.v:
                self.command(k)
            else:
                self.quick(k)
        dlg.deleteLater()

    def quickkeys(self):
        try:
            keys = json.loads(
                self.settings.value("quickKeys", json.dumps(defaultQuick))
            )
        except (ValueError, TypeError):
            keys = defaultQuick
        return list(dict.fromkeys(["select"] + [k for k in keys if k in actions]))

    def configurebar(self):
        d = QDialog(self)
        d.setWindowTitle(L("Customize quick tools"))
        _, l = box(d, pad=15, gap=10)
        top, tl = box(row=True)
        tl.addWidget(label("Quick tools", "panelTitle"))
        tl.addStretch()
        where = choices(["Left", "Right", "Floating"], self.palettebar.mode)
        where.setAccessibleName(L("Toolbar position"))
        tl.addWidget(where)
        l.addWidget(top)
        l.addWidget(
            label("Check to pin a tool. Drag rows to change the order.", "muted")
        )
        ls = QListWidget()
        ls.setDragDropMode(QAbstractItemView.InternalMove)
        ls.setDefaultDropAction(Qt.MoveAction)
        l.addWidget(ls, 1)

        def populate(chosen):
            ls.clear()
            for k in chosen + [x for x in actions if x not in chosen]:
                if k == "select":
                    continue
                ic, name = actions[k]
                item = QListWidgetItem(icon(ic), L(name))
                item.setData(Qt.UserRole, k)
                item.setCheckState(Qt.Checked if k in chosen else Qt.Unchecked)
                item.setFlags(
                    (item.flags() | Qt.ItemIsUserCheckable) & ~Qt.ItemIsDropEnabled
                )
                ls.addItem(item)

        populate(self.quickkeys())
        combine = QCheckBox(L("Group related tools"))
        combine.setChecked(W.enabled(self, "groupTools"))
        l.addWidget(combine)
        row, r = box(row=True)
        r.addWidget(btn("Reset", None, lambda: populate(defaultQuick)))
        r.addStretch()
        r.addWidget(btn("Cancel", None, d.reject))
        r.addWidget(btn("Apply", "Check", d.accept, "primary"))
        l.addWidget(row)
        d.resize(390, min(535, self.height() - 50))
        if d.exec():
            self.settings.setValue(
                "quickKeys",
                json.dumps(
                    [
                        ls.item(i).data(Qt.UserRole)
                        for i in range(ls.count())
                        if ls.item(i).checkState() == Qt.Checked
                    ]
                ),
            )
            self.settings.setValue("groupTools", "yes" if combine.isChecked() else "no")
            self.buildbar()
            if self.palettebar.small:
                self.palettebar.toggle()
            self.palettebar.dock(where.currentData())
            if not self.pinned:
                self.pin()
        d.deleteLater()

    def buildbar(self):
        self.bar.clear()
        self.toolbuttons = {}
        for k in (
            ["dockbar", "undo", "redo", None]
            + W.slots(self)
            + [None, "configure", "pin"]
        ):
            if k is None:
                self.bar.addSeparator()
                continue
            ic, title = fixedTools[k] if k in fixedTools else actions[k]
            title = W.tip(title)
            a = self.bar.addAction(icon(ic), title)
            a.setToolTip(title)
            a.setData(ic)
            a.triggered.connect(lambda _, k=k: self.command(k))
            self.toolbuttons[k] = a
            b = self.bar.widgetForAction(a)
            if b:
                W.submenu(self, k, b)
                b.setAccessibleName(title)
                b.setCursor(Qt.PointingHandCursor)
        self.buttons()
        self.bar.reflow()

    def rebuild(self, refresh_home=True):
        for parent in [self.top, self.foot, self.split, self.navigator]:
            for b in parent.findChildren(QPushButton):
                if b.property("folioIcon") and b.objectName() != "primary":
                    b.setIcon(icon(b.property("folioIcon")))
        self.buildbar()
        self.clear(self.rl)
        self.nav = {}
        for s, ic in [
            ("Tools", "Blocks"),
            ("Pages", "PanelsTopLeft"),
            ("Search", "Search"),
            ("Bookmarks", "Bookmark"),
            ("Comments", "MessagesSquare"),
            ("Organize", "LayoutGrid"),
            ("Pin", "Pin"),
        ]:
            b = btn(
                "",
                ic,
                partial(self.showside, s),
                "",
                {
                    "Tools": "All tools",
                    "Pages": "Page thumbnails",
                    "Search": "Find   Ctrl+F",
                    "Pin": "Show toolbar   Ctrl+T",
                    "Organize": "Organize pages",
                }.get(s, s),
            )
            self.nav[s] = b
            b.setCheckable(s not in ["Compare", "Pin", "Organize"])
            self.rl.addWidget(b)
        self.rl.addStretch()
        self.rl.addWidget(btn("", "Moon", self.invert, "", "Invert page colors"))
        self.rl.addWidget(
            btn("", "Settings", self.preferences, "", "Settings   Ctrl+,")
        )
        if refresh_home and not self.v:
            self.homepage()

    def clear(self, l):
        while l.count():
            x = l.takeAt(0).widget()
            if x:
                x.hide()
                x.deleteLater()

    def homepage(self):
        shell, outer = box(pad=15)
        shell.setObjectName("base")
        outer.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        w, l = box(gap=13, pad=12)
        w.setObjectName("base")
        w.setMaximumWidth(1010)
        w.setMinimumWidth(575)
        w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        outer.addWidget(w)
        l.addSpacing(14)
        row, r = box(row=True, gap=8)
        row.setObjectName("base")
        title = label("Documents")
        title.setStyleSheet("font-size:28px;font-weight:600")
        r.addWidget(title)
        r.addStretch()
        r.addWidget(btn("All tools","Blocks",lambda:S.browser(self),"tile"))
        r.addWidget(btn("New PDF", "FilePlus2", lambda: self.command("new"), "tile"))
        r.addWidget(
            btn("Open files", "FolderOpen", self.open, "primary", "Open files  Ctrl+O")
        )
        l.addWidget(row)
        l.addSpacing(8)
        tools = QGridLayout()
        tools.setSpacing(10)
        l.addLayout(tools)
        for j, (k, ic, t, hint) in enumerate(
            [
                ("merge", "Combine", "Combine files", "Merge into one PDF"),
                ("splitview", "Columns2", "Split view", "Read two PDFs"),
                ("export", "FileOutput", "Convert", "Export to Office or images"),
                ("ocr", "ScanText", "Scan and OCR", "Make text searchable"),
            ]
        ):
            tools.addWidget(WelcomeTile(t, hint, ic, partial(self.quick, k)), 0, j)
            tools.setColumnStretch(j, 1)
        W.home(self, l)
        row, r = box(row=True)
        row.setObjectName("base")
        r.addWidget(label("Recent files", "panelTitle"))
        r.addStretch()
        if self.recents:
            r.addWidget(btn("Clear list", None, self.clearrecent))
        l.addWidget(row)
        self.listRecent, rows = box(gap=0, pad=1)
        self.listRecent.setObjectName("listRecent")
        for path in self.recents:
            p = Path(path)
            name = QFontMetrics(app.font()).elidedText(p.name, Qt.ElideMiddle, 395)
            b = btn(
                "  " + name.replace("&", "&&"),
                "FileText",
                partial(self.openpaths, [path]),
                "recent",
                path,
            )
            b.setMinimumHeight(51)
            layout = QHBoxLayout(b)
            layout.addStretch()
            hint = label(
                QFontMetrics(app.font()).elidedText(str(p.parent), Qt.ElideLeft, 236),
                "muted",
            )
            hint.setAttribute(Qt.WA_TransparentForMouseEvents)
            layout.addWidget(hint)
            if self.width() < 840:
                hint.hide()
            rows.addWidget(b)
        if not self.recents:
            z = label("Drop a PDF here or open a file to see it in this list.", "muted")
            z.setMinimumHeight(116)
            z.setAlignment(Qt.AlignCenter)
            rows.addWidget(z)
        l.addWidget(self.listRecent)
        row, r = box(row=True)
        row.setObjectName("base")
        r.addWidget(btn("Open the practice PDF", "BookOpen", self.demo))
        r.addStretch()
        r.addWidget(btn("Appearance", "SwatchBook", self.preferences))
        l.addWidget(row)
        l.addStretch()
        self.home.setWidget(shell)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "left") and hasattr(self, "total"):
            self.responsive()

    def recentmenuitems(self):
        self.recentmenu.clear()
        for path in self.recents:
            self.recentmenu.addAction(path.replace("&", "&&")).triggered.connect(
                lambda _, p=path: self.openpaths([p])
            )
        if not self.recents:
            self.recentmenu.addAction(L("No recent files")).setEnabled(False)

    def remember(self, p):
        if self.settings.value("history", "yes") != "yes":
            return
        self.recents = json.loads(self.settings.value("recent", "[]"))
        self.recents = ([str(p)] + [x for x in self.recents if x != str(p)])[:18]
        self.settings.setValue("recent", json.dumps(self.recents))

    def clearrecent(self):
        self.closedtabs.clear()
        self.settings.remove("workspace")
        self.recents = []
        self.settings.setValue("recent", "[]")
        self.homepage()

    def resizebar(self, n):
        self.barsize = max(32, min(72, int(n)))
        h = self.barsize
        size = min(32, max(16, round(h * 0.45)))
        self.bar.setIconSize(QSize(size, size))
        self.bar.reflow()
        self.bar.setFixedWidth(h)
        self.palettebar.fit()
        self.bar.setStyleSheet("QToolButton,QPushButton{padding:1px;border-radius:6px}")
        self.responsive()

    def responsive(self):
        if hasattr(self, "edit_title"):
            self.edit_title.setVisible(self.width() >= 825)
        W.responsive(self)
        compact = self.height() < 620 or self.px > 15
        self.rl.setSpacing(1 if compact else 4)
        self.rail.setStyleSheet(
            "QWidget#rail QPushButton{padding:%dpx}" % (4 if compact else 7)
        )
        if self.v:
            self.sync(self.i)
        if self.dual:
            self.adjustheads()

    def applylayout(self):
        W.size_panels(self)

    def savelayout(self):
        for k, val in [
            ("barHeight", self.barsize),
            ("leftWidth", self.lw),
            ("rightWidth", self.rw),
            ("splitRatio", self.ratio),
            ("inspector", int(self.inspector)),
            ("side", self.side),
            ("iconsOnly", int(self.iconsonly)),
        ]:
            self.settings.setValue(k, val)

    def adjustheads(self):
        for pane in (self.left, self.right):
            compact = pane.host.width() < 345
            pane.count.setVisible(not compact)
            pane.openbutton.setVisible(not compact)
            if pane is self.first:
                self.follow.setText("" if compact else L("Sync"))
                self.swapbtn.setVisible(pane.host.width() > 216)

    def onpanels(self, *_):
        if self.dual:
            self.adjustheads()
        sizes = self.canvas.sizes()
        a = sizes[self.canvas.indexOf(self.panel)]
        b = sizes[self.canvas.indexOf(self.details)]
        if self.side and a:
            self.lw = a
        if self.inspector and b:
            self.rw = b
        self.savelayout()

    def onsplit(self, *_):
        self.adjustheads()
        a, b = self.split.sizes()
        if a and b:
            self.ratio = round(100 * a / (a + b))
            self.savelayout()

    def resetpanels(self):
        self.lw = 222
        self.rw = 255
        self.ratio = 50
        if self.dual:
            self.split.setSizes([500, 500])
        self.applylayout()
        self.savelayout()

    def toggledetails(self):
        if self.focusmode:
            self.focus()
        self.inspector = not self.inspector
        self.detailui()
        self.visibility()
        self.savelayout()

    def detailui(self):
        if not self.v or not self.inspector:
            return
        w, l = box(gap=9, pad=13)
        row, r = box(row=True)
        r.addWidget(label("Document", "panelTitle"))
        r.addStretch()
        r.addWidget(btn("", "X", self.toggledetails, "", "Hide details"))
        l.addWidget(row)
        path = self.v.get("path")
        title = label(self.v["name"])
        title.setWordWrap(True)
        title.setStyleSheet("font-weight:600")
        title.setToolTip(str(path or ""))
        l.addWidget(title)
        meta = self.v["meta"]
        summary = meta.get("format", "PDF")
        if path and path.is_file():
            summary += f"   ·   {path.stat().st_size / 1048576:.2f} MB"
        l.addWidget(label(summary, "muted"))
        l.addSpacing(8)
        l.addWidget(label("Current page", "tag"))
        self.infoPage = label("", "muted")
        self.infoPage.setWordWrap(True)
        l.addWidget(self.infoPage)
        row, r = box(row=True, gap=1)
        for k in ["resize", "rotate", "crop", "duplicate"]:
            ic, t = actions[k]
            r.addWidget(btn("", ic, partial(self.command, k), "", t))
        r.addStretch()
        l.addWidget(row)
        l.addSpacing(7)
        l.addWidget(label("Quick actions", "tag"))
        for k in ["export", "compress", "protect", "metadata"]:
            ic, t = actions[k]
            l.addWidget(btn(t, ic, partial(self.command, k), "nav"))
        l.addStretch()
        if path:
            l.addWidget(btn("Show in folder", "FolderOpen", self.folder, "nav"))
        self.constrain(w)
        self.details.setWidget(w)
        self.sync(self.i)

    def constrain(self, w):
        for b in w.findChildren(QPushButton):
            if b.text():
                b.setMinimumWidth(0)
                b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            elif b.toolTip() != "":
                b.setStyleSheet("padding:6px")
        for t in w.findChildren(QLabel):
            t.setMinimumWidth(0)
            if t.objectName() not in ("title", "panelTitle"):
                t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def visibility(self):
        show = bool(self.v) and not self.focusmode
        self.top.setVisible(not self.focusmode)
        if self.focusmode:
            self.banner.hide()
        self.foot.setVisible(show)
        self.navigator.setVisible(show)
        self.tabs.setVisible(not self.focusmode)
        for action in self.workspace_doc_actions:
            action.setEnabled(bool(self.v))
        W.responsive(self)
        self.palettebar.setVisible(show and self.pinned)
        self.grip.setVisible(
            show
            and self.pinned
            and self.palettebar.mode != "Floating"
            and not self.palettebar.small
        )
        self.palettebar.fit()
        self.bar.reflow()
        self.nav["Pin"].setVisible(not self.pinned)
        self.panel.setVisible(show and bool(self.side))
        self.rail.setVisible(show)
        self.edit_strip.setVisible(show and self.edit_mode)
        self.opts.setVisible(show and self.opt.count() > 0)
        self.details.setVisible(show and self.inspector)
        self.detailbtn.setChecked(self.inspector)
        if show:
            self.applylayout()

    def preferences(self):
        # Changes use the actual widgets. Cancel restores all original settings.
        before = (
            self.theme,
            self.px,
            self.custom,
            self.barsize,
            self.iconsonly,
            self.pinned,
            self.lw,
            self.rw,
        )
        dlg = QDialog(self)
        dlg.setWindowTitle(L("Appearance and settings"))
        dlg.resize(492, 612)
        _, layout = box(dlg, pad=16, gap=10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll, 1)
        w, l = box(gap=8, pad=4)
        scroll.setWidget(w)
        l.addWidget(label("Appearance", "title"))
        l.addWidget(label("Preview changes in your workspace as you choose.", "muted"))
        grid = QGridLayout()
        grid.setSpacing(3)
        l.addLayout(grid)
        cards = QButtonGroup(dlg)

        def refresh():
            style(self.theme, self.px, self.custom)
            for widget in self.findChildren(QPushButton):
                ic = widget.property("folioIcon")
                if ic and widget.objectName() != "primary":
                    widget.setIcon(
                        icon(ic, accent if widget.objectName() == "tile" else ink)
                    )
            for k, a in self.toolbuttons.items():
                a.setIcon(icon(a.data()))
            if (
                self.tool
                in [
                    "pen",
                    "text",
                    "replace",
                    "rectangle",
                    "arrow",
                    "ellipse",
                    "line",
                    "underline",
                    "highlight",
                    "strikeout",
                    "stamp",
                ]
                and self.v
            ):
                self.tintbutton()
            self.headers()
            self.buttons()
            self.resizebar(self.barsize)
            self.visibility()
            if self.v:
                self.view.viewport().update()
                self.ref.viewport().update()
                if self.typing:
                    self.typing.place()
            else:
                self.homepage()

        def choose(name):
            self.theme = name
            refresh()

        for j, name in enumerate(themes):
            b = ThemeCard(name)
            cards.addButton(b)
            b.setChecked(name == self.theme)
            b.clicked.connect(lambda _, t=name: choose(t))
            grid.addWidget(b, j // 4, j % 4)
        row, r = box(row=True)
        l.addWidget(row)
        r.addWidget(label("Accent", "tag"))
        r.addStretch()
        sw = QButtonGroup(dlg)

        def setaccent(c):
            self.custom = c
            refresh()

        for name, c in {"Auto": "", **swatches}.items():
            b = btn(name if not c else "", None, partial(setaccent, c), "", name)
            b.setCheckable(True)
            sw.addButton(b)
            b.setChecked(self.custom == c)
            b.setFixedSize(32 if c else 58, 32)
            if c:
                b.setStyleSheet(
                    "QPushButton{background:"
                    + c
                    + ";border:3px solid transparent;border-radius:16px} QPushButton:checked{border:4px double white}"
                )
            r.addWidget(b)
        l.addSpacing(6)
        l.addWidget(label("Layout", "panelTitle"))

        def slider(title, minimum, maximum, val, fn):
            row, r = box(row=True)
            l.addWidget(row)
            lbl = label(title)
            lbl.setMinimumWidth(118)
            r.addWidget(lbl)
            s = QSlider(Qt.Horizontal)
            s.setRange(minimum, maximum)
            s.setValue(val)
            s.setAccessibleName(title)
            r.addWidget(s, 1)
            read = label(str(val) + " px", "muted")
            read.setMinimumWidth(56)
            r.addWidget(read)

            def changed(v):
                read.setText(str(v) + " px")
                fn(v)

            s.valueChanged.connect(changed)

        def changeui(v):
            self.px = v
            refresh()

        def changepanel(k, n):
            setattr(self, k, n)
            self.applylayout()

        slider("Interface text", 11, 18, self.px, changeui)
        slider("Toolbar width", 32, 72, self.barsize, self.resizebar)
        slider("Left panel", 168, 520, self.lw, partial(changepanel, "lw"))
        slider("Right panel", 180, 520, self.rw, partial(changepanel, "rw"))

        def toggle(k, v):
            setattr(self, k, v)
            self.visibility()
            self.responsive()

        for title, key in [
            ("Keep the toolbar visible", "pinned"),
        ]:
            check = QCheckBox(L(title))
            check.setChecked(getattr(self, key))
            check.toggled.connect(partial(toggle, key))
            l.addWidget(check)
        original_motion = self.motion.preferred
        reduced = QCheckBox(L("Reduce motion"))
        reduced.setChecked(original_motion)
        reduced.setToolTip(L("Keep press feedback without bounce or momentum. Windows settings also apply."))
        reduced.toggled.connect(self.motion.preference)
        l.addWidget(reduced)
        hist = QCheckBox(L("Remember recent file paths"))
        hist.setChecked(self.settings.value("history", "yes") == "yes")
        l.addWidget(hist)
        restore = QCheckBox(L("Reopen saved tabs where I left off"))
        restore.setToolTip(
            "Restore local paths, page positions, zoom and split view. Passwords are never saved."
        )
        restore.setChecked(self.settings.value("restoreTabs", "yes") == "yes")
        restore.setEnabled(hist.isChecked())
        hist.toggled.connect(restore.setEnabled)
        l.addWidget(restore)
        row, r = box(row=True)
        r.addWidget(label("Default zoom"))
        r.addStretch()
        zoom = choices(papers, self.settings.value("zoom", "Fit width"))
        r.addWidget(zoom)
        l.addWidget(row)
        l.addStretch()
        row, r = box(row=True)
        layout.addWidget(row)
        r.addStretch()
        r.addWidget(btn("Cancel", None, dlg.reject))
        save = btn("Save settings", "Check", dlg.accept, "primary")
        save.setDefault(True)
        r.addWidget(save)
        screen = self.screen().availableGeometry()
        dlg.resize(min(screen.width() - 36, 512), min(690, screen.height() - 80))
        dlg.move(
            min(
                screen.right() - dlg.width() - 16,
                self.frameGeometry().right() - dlg.width() - 14,
            ),
            max(
                screen.top() + 34, self.frameGeometry().center().y() - dlg.height() // 2
            ),
        )
        if not dlg.exec():
            (
                self.theme,
                self.px,
                self.custom,
                self.barsize,
                self.iconsonly,
                self.pinned,
                self.lw,
                self.rw,
            ) = before
            self.motion.preference(original_motion)
            refresh()
        else:
            for k, val in [
                ("theme", self.theme),
                ("px", self.px),
                ("accent", self.custom),
                ("history", "yes" if hist.isChecked() else "no"),
                ("restoreTabs", "yes" if restore.isChecked() else "no"),
                ("reduceMotion", "yes" if reduced.isChecked() else "no"),
                ("pin", "yes" if self.pinned else "no"),
                ("zoom", zoom.currentData()),
            ]:
                self.settings.setValue(k, val)
            if not hist.isChecked():
                self.closedtabs.clear()
                self.clearrecent()
            if not sessions.remember_allowed(self):
                self.settings.remove("workspace")
            self.savelayout()
        W.sync_theme(self)
        self.menus()
        self.bar.reflow()
        if self.v:
            self.panelui()
            self.detailui()
        self.visibility()
        dlg.deleteLater()

    def pin(self):
        self.pinned = not self.pinned
        self.settings.setValue("pin", "yes" if self.pinned else "no")
        self.visibility()

    def focus(self):
        if not self.v:
            return
        self.settool("select")
        self.focusmode = not self.focusmode
        self.visibility()

    def invert(self):
        self.night = not self.night
        for v in [self.view, self.ref]:
            v.viewport().update()

    def showside(self, s):
        self.committyping()
        if self.focusmode:
            self.focus()
        if not self.v:
            return
        if s == "Organize":
            return self.command("organize")
        if s == "Pin":
            return self.pin()
        if s == "Compare":
            return self.compare()
        self.side = "" if self.side == s else s
        self.panelui()
        self.visibility()
        self.savelayout()

    def panelui(self):
        self.lookup.stop()
        if not self.v:
            return
        for s, b in self.nav.items():
            b.setChecked(s == self.side)
        if not self.side:
            return
        w, l = box(pad=9, gap=3)
        row, r = box(row=True)
        r.addWidget(label(self.side, "panelTitle"))
        r.addStretch()
        r.addWidget(btn("", "X", lambda: self.showside(self.side), "", "Close panel"))
        l.addWidget(row)
        if self.side in ["Tools", "Organize"]:
            if self.side == "Tools":
                l.addWidget(
                    btn(
                        "Find a tool",
                        "Search",
                        self.toolbox,
                        "nav",
                        "Find a tool   Ctrl+K",
                    )
                )
            for title, items in groups.items():
                if self.side == "Organize" and title != "Organize":
                    continue
                l.addSpacing(10)
                l.addWidget(label("  " + L(title), "tag"))
                for k, ic, s in items:
                    short = {
                        "certificate": "Certificate",
                        "textbox": "Text field",
                        "checkbox": "Checkbox",
                        "flatten": "Flatten fields",
                        "resizeimage": "Resize image",
                        "sign": "Sign",
                        "watermark": "Watermark",
                        "numbers": "Page numbers",
                        "select": "Select and fill",
                        "ocr": "Scan and OCR",
                    }.get(k, s)
                    l.addWidget(btn(short, ic, partial(self.command, k), "nav", s))
        if self.side == "Bookmarks":
            l.addWidget(
                btn(
                    "New bookmark",
                    "BookmarkPlus",
                    lambda: self.command("bookmark"),
                    "nav",
                )
            )
            for j, (level, title, n) in enumerate(self.v["toc"]):
                row, r = box(row=True)
                b = btn(
                    "  " * (level - 1) + title,
                    None,
                    partial(self.view.go, n - 1),
                    "nav",
                    title,
                )
                b.setMinimumWidth(0)
                b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                r.addWidget(b, 1)
                r.addWidget(
                    btn(
                        "",
                        "X",
                        partial(self.change, "unmark", {"index": j}),
                        "",
                        "Remove bookmark",
                    )
                )
                l.addWidget(row)
        if self.side == "Comments":
            items = self.call("notes")
            if not items:
                l.addWidget(label("No annotations yet", "muted"))
            for j, x, kind, text, rect in items:
                l.addWidget(
                    btn(
                        kind + " · " + str(j + 1),
                        "MessageSquare",
                        partial(self.view.go, j),
                        "nav",
                    )
                )
                z = label(text, "muted")
                z.setWordWrap(True)
                l.addWidget(z)
                row, r = box(row=True)
                r.addWidget(btn("Edit", "Pencil", partial(self.editnote, j, x, text)))
                r.addWidget(
                    btn(
                        "Delete",
                        "Trash2",
                        partial(self.change, "remove", {"i": j, "xref": x}, j),
                    )
                )
                l.addWidget(row)
        if self.side == "Search":
            self.query = QLineEdit()
            self.query.setPlaceholderText(L("Find text…"))
            self.query.setClearButtonEnabled(True)
            self.query.returnPressed.connect(
                lambda: (
                    self.nexthit(1)
                    if self.view.hits
                    and getattr(self, "scanning", [0, 0, 0, ""])[3]
                    == self.query.text().strip()
                    else self.search()
                )
            )

            def changed(_):
                self.lookup.stop()
                self.view.hits = []
                self.matchpages.clear()
                self.results.clear()
                self.view.viewport().update()

            self.query.textEdited.connect(changed)
            l.addWidget(self.query)
            row, r = box(row=True)
            r.addWidget(btn("Find", "Search", self.search))
            r.addWidget(
                btn(
                    "",
                    "ChevronUp",
                    partial(self.nexthit, -1),
                    "",
                    "Previous match   Shift+F3",
                )
            )
            r.addWidget(
                btn("", "ChevronDown", partial(self.nexthit, 1), "", "Next match   F3")
            )
            l.addWidget(row)
            self.results = label("", "muted")
            l.addWidget(self.results)
            self.matchpages = QListWidget()
            self.matchpages.setMinimumWidth(0)
            self.matchpages.itemClicked.connect(
                lambda item: self.nexthit(item.data(Qt.UserRole) - self.hit)
            )
            l.addWidget(self.matchpages, 1)
        if self.side == "Pages":
            self.thumbs = QListWidget()
            self.thumb_rows=set()
            self.thumbs.setIconSize(QSize(106, 130))
            self.thumbs.setUniformItemSizes(True)
            self.thumbs.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
            for j in range(len(self.doc)):
                a = QListWidgetItem(str(j + 1))
                a.setSizeHint(QSize(170, 147))
                self.thumbs.addItem(a)
            self.thumbs.itemClicked.connect(
                lambda item: self.view.go(self.thumbs.row(item))
            )
            self.thumbs.verticalScrollBar().valueChanged.connect(self.renderthumbs)
            l.addWidget(self.thumbs, 1)
            self.thumbs.setCurrentRow(self.i)
            QTimer.singleShot(30, self.renderthumbs)
        elif self.side != "Search":
            l.addStretch()
        self.constrain(w)
        self.panel.setWidget(w)
        self.panel.verticalScrollBar().setValue(0)
        if self.side == "Search":
            self.query.setFocus()

    def renderthumbs(self, *args):
        if (
            not self.v
            or self.side != "Pages"
            or not hasattr(self, "thumbs")
            or not self.panel.widget()
            or not self.panel.widget().findChild(QListWidget)
        ):
            return
        t = self.thumbs
        if self.panel.widget().findChild(QListWidget) is not t:return
        first = max(0, t.indexAt(QPoint(3, 3)).row())
        if hasattr(self.view,"tiles"):self.view.tiles.thumbs.clear()
        for row in list(self.thumb_rows):
            if abs(row-first)>max(24,t.height()//100):
                if t.item(row):t.item(row).setIcon(QIcon())
                self.thumb_rows.discard(row)
        for j in range(
            first, min(t.count(), len(self.doc), first + 3 + t.height() // 147)
        ):
            a = t.item(j)
            if a and a.icon().isNull():
                p = self.doc[j]
                scale=min(110 / p.rect.width,130 / p.rect.height)
                if Lf.async_tile(self.view,self.doc,(j,-1,-1,scale,1,False,self.v["rev"]),list(p.rect),True):continue
                self.thumb_rows.add(j)
                a.setIcon(
                    QIcon(
                        QPixmap.fromImage(
                            image(p, min(110 / p.rect.width, 130 / p.rect.height))
                        )
                    )
                )

    def editnote(self, j, x, text):
        a = ask("Edit comment", {"text": ["Comment", text, "area"]})
        if a:
            self.change("change", dict(a, xref=x, i=j), j)

    def search(self):
        if self.side != "Search" or not self.v:
            return
        text = self.query.text().strip()
        self.view.hits = []
        self.view.viewport().update()
        self.matchpages.clear()
        self.hit = -1
        self.lookup.stop()
        self.results.setText("")
        if not text:
            return
        self.scanning = [self.view, self.v, self.v["rev"], text, 0]
        self.search_step()

    def search_step(self):
        view, v, rev, text, pos = self.scanning
        if (
            self.v is not v
            or v["rev"] != rev
            or self.side != "Search"
            or view is not self.view
        ):
            return
        clock = QElapsedTimer()
        clock.start()
        n = len(self.doc)
        first = not view.hits
        while pos < n and len(view.hits) < 3000:
            p = self.doc[pos]
            found = p.search_for(text)
            if found:
                row = QListWidgetItem(f"Page {pos + 1}     ·     {len(found)}")
                row.setData(Qt.UserRole, len(view.hits))
                self.matchpages.addItem(row)
                view.hits.extend(
                    [
                        [pos, list(r * p.rotation_matrix)]
                        for r in found[: 3000 - len(view.hits)]
                    ]
                )
            pos += 1
            if clock.elapsed() >= 15:
                break
        self.scanning[-1] = pos
        if first and view.hits:
            self.nexthit(1)
        if pos < n and len(view.hits) < 3000:
            self.results.setText(f"{len(view.hits)} found   ·   {pos} / {n} pages")
            self.lookup.start(10)
        elif view.hits:
            j = view.hits[self.hit][0]
            self.results.setText(
                f"{self.hit + 1} of {len(view.hits)}   ·   Page {j + 1}"
            )
        else:
            self.results.setText(L("No matches"))
        view.viewport().update()

    def repeat_search(self, step):
        if not self.v:
            return
        if self.side != "Search":
            self.command("find")
        elif self.view.hits:
            self.nexthit(step)
        else:
            self.search()

    def nexthit(self, direction):
        v = self.view
        v.viewport().update()
        if not v.hits:
            self.results.setText(L("No matches"))
            return
        self.hit = (self.hit + direction) % len(v.hits)
        j, r = v.hits[self.hit]
        v.go(j)
        x, y, w, h, s = v.boxes[j]
        r=f.Rect(r)*R.rotation(v,j)
        v.verticalScrollBar().setValue(int(y + r[1] * s - 80))
        v.horizontalScrollBar().setValue(int(x + r[0] * s - 90))
        self.results.setText(f"{self.hit + 1} of {len(v.hits)}   •   Page {j + 1}")

    def sync(self, j):
        if not self.v or j >= len(self.v["dims"]):
            return
        self.v["i"] = j
        self.num.setMaximum(len(self.v["dims"]))
        self.num.setValue(j + 1)
        w, h = self.v["dims"][j]
        self.total.setText(
            f"/ {len(self.v['dims'])}"
            + (
                f"     {w * 25.4 / 72:.0f} × {h * 25.4 / 72:.0f} mm"
                if self.width() > 820 and not self.navside
                else ""
            )
        )
        if (
            self.side == "Pages"
            and self.panel.widget()
            and self.panel.widget().findChild(QListWidget)
        ):
            self.thumbs.setCurrentRow(j)
        if self.dual:
            self.view.count.setText(str(j + 1))
            if (
                self.follow.isChecked()
                and self.ref.v
                and not self.linking
                and self.ref.page != min(j, len(self.ref.v["dims"]) - 1)
            ):
                self.linking = True
                try:
                    self.ref.go(j)
                finally:
                    self.linking = False
        if self.inspector and hasattr(self, "infoPage"):
            self.infoPage.setText(
                f"{j + 1} of {len(self.doc)}    ·    {w * 25.4 / 72:.0f} × {h * 25.4 / 72:.0f} mm"
            )

    def nexttab(self):
        if self.tabs.count():
            self.tabs.setCurrentIndex(
                (self.tabs.currentIndex() + 1) % self.tabs.count()
            )

    def tabchanged(self, n):
        if n >= 0 and self.tabs.tabData(n) in self.files:
            self.activate(self.files[self.tabs.tabData(n)])

    def tabmenu(self, pt):
        W.tabmenu(self, pt)

    def track(self, v):
        if v["id"] in self.files:
            return
        if v.get("dirty") and not v.pop("transferring", False):
            F.docs[v["id"]]["since_save"] = None
        self.files[v["id"]] = v
        v.setdefault("zoom", self.settings.value("zoom", "Fit width"))
        with QSignalBlocker(self.tabs):
            i = self.tabs.addTab(v["name"].replace("&", "&&"))
            self.tabs.setTabData(i, v["id"])
            self.tabs.setTabToolTip(i, str(v.get("path") or v["name"]))

    def tabstatus(self):
        v = self.v
        if not v:
            return
        title = ("• " if v.get("dirty") else "") + v["name"]
        self.setWindowTitle(title + " — Filer")
        with QSignalBlocker(self.tabs):
            i = next(
                i for i in range(self.tabs.count()) if self.tabs.tabData(i) == v["id"]
            )
            self.tabs.setCurrentIndex(i)
            self.tabs.setTabText(i, W.title(v))
            self.tabs.setTabToolTip(i, str(v.get("path") or v["name"]))
        self.headers()

    def headers(self):
        for pane in [self.left, self.right]:
            pane.heading.setVisible(self.dual)
            if not self.dual:
                continue
            current = pane is self.view
            pane.heading.setObjectName("paneHead")
            pane.heading.setStyleSheet(
                "QWidget#paneHead{background:%s;border-bottom:2px solid %s}"
                % (tint if current else card, accent if current else border)
            )
            W.refresh_strip(self, pane)
            with QSignalBlocker(pane.chooser):
                pane.chooser.clear()
                for k, d in self.files.items():
                    pane.chooser.addItem(
                        ("• " if d.get("dirty") else "") + d["name"], k
                    )
                if pane.v:
                    pane.chooser.setCurrentIndex(pane.chooser.findData(pane.v["id"]))
                    pane.count.setText(str(pane.page + 1))
                    pane.chooser.setToolTip(str(pane.v.get("path") or pane.v["name"]))
        self.splitbtn.setChecked(self.dual)
        if self.dual:
            self.adjustheads()

    def activepane(self, pane):
        if pane is self.view or not self.dual or not pane.v:
            return
        self.committyping()
        self.silence()
        self.view, self.ref = pane, self.view
        self.ref.ref = True
        self.view.ref = False
        self.v = pane.v
        self.v["zoom"] = pane.mode
        self.v["i"] = pane.page
        self.tabstatus()
        self.zoom.setCurrentText(L(pane.mode))
        self.panelui()
        self.detailui()
        self.sync(pane.page)
        self.buttons()
        self.view.viewport().update()

    def choosepane(self, pane, index):
        v = self.files.get(pane.chooser.itemData(index))
        if v:
            self.activepane(pane)
            self.activate(v, force=True)

    def openpane(self, pane):
        path = QFileDialog.getOpenFileName(self, "Open in this pane", "", types)[0]
        if path:
            self.activepane(pane)
            self.openpaths([path])

    def compare(self, other=None):
        self.committyping()
        if self.dual and other is None:
            return self.endsplit()
        if not self.v:
            paths = QFileDialog.getOpenFileNames(self, "Open two PDFs", "", types)[0]
            if not paths:
                return
            self.openpaths(paths)
            if not self.v:
                return
        if not other:
            other = next(
                (v for v in reversed(list(self.files.values())) if v is not self.v),
                None,
            )
        if not other:
            path = QFileDialog.getOpenFileName(
                self, "Choose the second document", "", types
            )[0]
            if not path:
                self.headers()
                return
            left = self.v
            self.openpaths([path])
            other = self.v
            self.activate(left)
        if not self.dual:
            self.dual = True
            self.right.host.show()
            self.split.setSizes([self.ratio * 10, (100 - self.ratio) * 10])
        self.ref.bind(other)
        if other is self.v:
            self.ref.go(self.i + 1)
        self.headers()
        self.visibility()
        self.msg.setText(L("Click a page to edit its document"))

    def swap(self):
        if not self.dual:
            return
        self.committyping()
        self.split.insertWidget(0, self.split.widget(1))
        self.left, self.right = self.right, self.left
        self.headers()
        self.split.setSizes([self.ratio * 10, (100 - self.ratio) * 10])

    def endsplit(self):
        if not self.dual:
            return
        self.committyping()
        self.dual = False
        if self.view is not self.left:
            view = self.view
            v = view.v
            page = view.page
            mode = view.mode
            self.view = self.left
            self.ref = self.right
            self.view.ref = False
            self.ref.ref = True
            self.view.bind(v)
            self.view.setzoom(mode)
            self.view.go(page)
        self.right.host.hide()
        if hasattr(self.right,"tiles"):self.right.tiles.stop()
        self.right.v = None
        self.right.boxes = []
        self.right.cache.clear()
        self.headers()
        self.visibility()
        self.panelui()
        self.msg.setText(
            L("Drag to select text or click a form field")
            if self.tool == "select"
            else L(actions[self.tool][1])
        )
        self.sync(self.i)
        self.view.setFocus()

    def activate(self, v, force=False):
        self.committyping()
        sessions.remember_position(self)
        self.silence()
        if not v and self.dual:
            self.endsplit()
        if self.dual and v is self.ref.v and v is not self.v and not force:
            return self.activepane(self.ref)
        self.v = v
        self.focusmode = False
        self.stack.setCurrentIndex(1 if v else 0)
        if not v:
            self.recents = json.loads(self.settings.value("recent", "[]"))
        for b in (self.savebtn, self.splitbtn, self.detailbtn, *self.docbuttons):
            b.setVisible(bool(v))
        if v:
            self.foldertimer.stop()
            self.track(v)
            self.tabstatus()
            self.view.bind(v)
            if self.dual:
                self.headers()
            self.zoom.setCurrentText(L(self.view.mode))
            self.settool("select")
            self.panelui()
            self.detailui()
            self.visibility()
            self.view.arrange(v.get("i", 0))
            if v.get("offset", 0) > 0:
                sessions.to_position(
                    self.view, dict(page=v.get("i", 0), offset=v["offset"])
                )
            self.view.setFocus()
        else:
            self.setWindowTitle("Filer")
            self.homepage()
            self.visibility()

    def restoreclosed(self):
        while self.closedtabs:
            if sessions.reopen(self, self.closedtabs.pop()):
                return
        self.notice("There are no more closed files to reopen.")

    def canclose(self, v):
        if not v.get("dirty"):
            return True
        d = QMessageBox(self)
        d.setWindowTitle(L("Unsaved changes"))
        d.setTextFormat(Qt.PlainText)
        d.setText(L("Save changes to") + " " + v["name"] + "?")
        d.setInformativeText(
            L("Save as a new file, discard the changes or cancel to continue editing.")
        )
        save = d.addButton(L("Save as…"), QMessageBox.AcceptRole)
        discard = d.addButton(L("Don't save"), QMessageBox.DestructiveRole)
        cancel = d.addButton(L("Cancel"), QMessageBox.RejectRole)
        d.setEscapeButton(cancel)
        d.setDefaultButton(save)
        d.exec()
        answer = d.clickedButton()
        d.deleteLater()
        if answer is save:
            if self.v is not v:
                self.activate(v)
            try:
                return bool(self.output("protect" if v.get("encrypted") else "save"))
            except Exception as ex:
                self.notice(str(ex), True)
                return False
        return answer is discard

    def closefile(self, n):
        if n < 0:
            return
        self.committyping()
        k = self.tabs.tabData(n)
        v = self.files[k]
        if self.jobs.locked(v):
            if not confirm(
                "Cancel task?", "Close this tab and discard the pending changes?"
            ):
                return
            self.jobs.shutdown()
        if not self.canclose(v):
            return
        if self.settings.value("history", "yes") == "yes":
            r = sessions.record(
                v, self.view if self.view.v is v else self.ref if self.dual else None
            )
            if r:
                self.closedtabs.append(r)
                self.closedtabs = self.closedtabs[-20:]
        if self.dual and (self.ref.v is v or self.view.v is v):
            if self.view.v is v and self.ref.v is not v:
                self.activepane(self.ref)
            self.endsplit()
        with QSignalBlocker(self.tabs):
            self.tabs.removeTab(n)
        Lf.clear(v)
        self.pending.discard(k)
        self.files.pop(k)
        F.docs.pop(k)
        if self.view.v is v:
            if hasattr(self.view,"tiles"):self.view.tiles.stop()
            self.view.v = None
            self.view.boxes = []
            self.view.cache.clear()
        if v is self.v:
            self.activate(
                self.files.get(self.tabs.tabData(self.tabs.currentIndex()))
                if self.tabs.count()
                else None
            )
        else:
            self.headers()

    def closeEvent(self, e):
        try:
            self.committyping()
            if self.jobs.proc:
                if not confirm("Close Filer?", "Cancel the running task and exit?"):
                    e.ignore()
                    return
                self.jobs.shutdown()
            state = sessions.snapshot(self)
            for v in list(self.files.values()):
                if not self.safe_restart and not self.canclose(v):
                    e.ignore()
                    return
            W.remember(self, state)
            self.savelayout()
            self.settings.setValue("geometry", self.saveGeometry())
            self.silence()
            Lf.close(self)
            W.closed(self)
            e.accept()
        except Exception as ex:
            e.ignore()
            QMessageBox.warning(self, "Filer", str(ex))

    def demo(self):
        self.activate(F.api({"op": "demo"}))

    def open(self):
        self.openpaths(QFileDialog.getOpenFileNames(self, L("Open files"), "", types)[0])

    def all_documents(self):
        return (
            v
            for window in (W.windows if self in W.windows else [self])
            for v in window.files.values()
        )

    def openpaths(self, paths):
        if not policy.permit(self,"open"):return
        for path in paths:
            try:
                p = Path(path).absolute()
                old = next((v for v in self.files.values() if v.get("path") == p), None)
                if old:
                    self.activate(old)
                    continue
                if W.open_elsewhere(self, p):
                    continue
                data = p.read_bytes()
                a = {"op": "open", "name": p.name}
                while True:
                    try:
                        v = F.api(a, data)
                        break
                    except ValueError as err:
                        if "Password" not in str(err):
                            raise
                        pw = ask(
                            "Unlock PDF",
                            {"password": ["Password", "", "password"]},
                            p.name
                            if "password" not in a
                            else "Incorrect password. Try again.",
                            "Open",
                        )
                        if not pw:
                            return
                        a.update(pw)
                v["path"] = p
                # A plain PDF normally reuses the exact bytes hashed by fresh().
                state = F.docs[v["id"]]
                basis = state.get("basis") if state["d"].stream is data else None
                v["disk_hash"] = bytes.fromhex(basis) if basis else saveguard.digest(data)
                self.remember(p)
                self.activate(v)
                if v["encrypted"]:
                    self.msg.setText(
                        "Protected source · use Protect PDF to encrypt your copy"
                    )
            except Exception as ex:
                QMessageBox.warning(self, L("Open file"), str(path) + "\n" + L(str(ex)))

    def folder(self):
        p = self.v.get("path") if self.v else None
        QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(p.parent if p else Path.home()))
        )

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if self.dual:
            for pane in (self.left, self.right):
                if pane.host.rect().contains(
                    pane.host.mapFrom(self, e.position().toPoint())
                ):
                    self.activepane(pane)
                    break
        self.openpaths(paths)

    def startscan(self):
        if self.v:
            return self.command("ocr")
        dlg = QDialog(self)
        dlg.setWindowTitle(L("Scan and OCR"))
        _, l = box(dlg, pad=18, gap=9)
        l.addWidget(label("Scan and OCR", "title"))
        info = label("Choose a source to make a searchable PDF.", "muted")
        l.addWidget(info)
        l.addSpacing(5)
        l.addWidget(btn("Open a PDF or image", "FolderOpen", dlg.accept, "tile"))
        l.addWidget(btn("Scan from a device", "ScanLine", lambda: dlg.done(2), "tile"))
        dlg.resize(370, 200)
        code = dlg.exec()
        dlg.deleteLater()
        if code == 2:
            return self.scan_device()
        if code == 1:
            name = QFileDialog.getOpenFileName(
                self,
                L("Choose a PDF or scan"), "",
                "PDF and images (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp);;All files (*)",
            )[0]
            if not name:
                return
            if Path(name).suffix.casefold() in (".jpg",".png",".jpeg",".tif",".tiff",".bmp",".webp"):
                return self.jobs.start("scanconvert",{"path":name})
            self.openpaths([name])
            if self.v and self.v.get("path") == Path(name).absolute():
                self.command("ocr")

    def scan_device(self):
        self.banner.hide()
        self.jobs.start("scan", {})

    def open_scan(self, data):
        from datetime import datetime

        v = F.fresh(
            F.read(data),
            "Scan " + datetime.now().strftime("%Y-%m-%d %H.%M.%S") + ".pdf",
        )
        v["dirty"] = True
        self.activate(v)
        self.notice(
            "Scan added. Choose the recognition language to make it searchable."
        )
        QTimer.singleShot(
            0,
            lambda: (
                self.command("ocr") if self.v is v and self.jobs.proc is None else None
            ),
        )

    def advance(self, k):
        self.jobs.available()
        if k in ("header", "bates"):
            choices = [
                "Top left",
                "Top center",
                "Top right",
                "Bottom left",
                "Bottom center",
                "Bottom right",
            ]
            fields = (
                {
                    "prefix": ["Prefix", "DOC-"],
                    "start": ["Start at", "1"],
                    "digits": ["Minimum digits", "6"],
                }
                if k == "bates"
                else {"prefix": ["Text", "Page {page} of {total}"]}
            )
            fields.update(
                {
                    "at": [
                        "Position",
                        "Bottom right" if k == "bates" else "Top center",
                        choices,
                    ],
                    "size": ["Font size", 10],
                    "range": ["Pages (blank for all)", ""],
                }
            )
            a = ask(
                actions[k][1],
                fields,
                "Each selected page gets a unique number."
                if k == "bates"
                else "Use {page} for the page number and {total} for the page count.",
            )
            if not a:
                return
            F.pages(a["range"], len(self.doc))
            a.update(kind=k, bates=k == "bates")
            self.jobs.start("apply", a)
            return
        fields = {}
        if k == "redacttext":
            fields["q"] = [
                "Text to find",
                self.view.chosen if self.view.selection else "",
            ]
        fields["range"] = [
            "Pages (blank for all)",
            "" if k == "redacttext" else str(self.i + 1),
        ]
        msg = (
            "Search the text layer. Scans need OCR first. You can review and deselect matches before applying."
            if k == "redacttext"
            else "Look for empty boxes and ruled blanks. Review the candidates before creating fields."
        )
        a = ask(actions[k][1], fields, msg, "Find")
        if a:
            F.pages(a["range"], len(self.doc))
            self.jobs.start("review", dict(a, kind=k))

    def review_candidates(self, v, rev, opts, rows):
        if v["id"] not in self.files or rev != v["rev"]:
            self.notice("This PDF changed. Run the search again.", True)
            return
        red = opts["kind"] == "redacttext"
        if not rows:
            self.notice(
                "No matches. If this is a scan, try OCR first."
                if red
                else "No blank fields found. Use New text field or New checkbox to draw one."
            )
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Review matches" if red else "Review fields")
        _, l = box(dlg, pad=16, gap=10)
        l.addWidget(label(f"{len(rows):,} candidates in " + v["name"], "panelTitle"))
        tip = label(
            "Confirm each area. Text matching can miss content. Check the saved pages, metadata, comments and attachments separately."
            if red
            else "Uncheck any false matches. Created fields can be filled with the Select tool.",
            "muted",
        )
        tip.setWordWrap(True)
        l.addWidget(tip)
        row, r = box(row=True)
        l.addWidget(row, 1)
        ls = QListWidget()
        ls.setMinimumWidth(174)
        r.addWidget(ls, 2)
        preview = label("")
        preview.setAlignment(Qt.AlignCenter)
        preview.setMinimumSize(245, 170)
        r.addWidget(preview, 3)
        for entry in rows:
            kind = (
                "Match"
                if red
                else ("Checkbox" if entry[2] == "check" else "Text field")
            )
            item = QListWidgetItem("Page " + str(entry[0] + 1) + "    " + kind)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            ls.addItem(item)

        def show(i):
            if i < 0:
                return
            entry = rows[i]
            p = F.docs[v["id"]]["d"][entry[0]]
            rect = f.Rect(entry[1]) * p.rotation_matrix
            clip = (rect + (-35, -58, 35, 58)) & p.rect
            if clip.is_empty:
                return preview.clear()
            z = min(3, 300 / max(clip.width, 1), 230 / max(clip.height, 1))
            pix = QPixmap.fromImage(image(p, z, clip))
            painter = QPainter(pix)
            area = QRectF(
                (rect.x0 - clip.x0) * z,
                (rect.y0 - clip.y0) * z,
                rect.width * z,
                rect.height * z,
            )
            painter.fillRect(area, QColor("#50fe7767" if red else "#4c4281f5"))
            painter.setPen(QPen(QColor("#b51a05" if red else "#3455dc"), 2))
            painter.drawRect(area)
            painter.end()
            preview.setPixmap(pix)

        ls.currentRowChanged.connect(show)
        ls.setCurrentRow(0)

        def check_all(state):
            for i in range(ls.count()):
                ls.item(i).setCheckState(state)

        bar, b = box(row=True)
        l.addWidget(bar)
        b.addWidget(btn("All", None, lambda: check_all(Qt.Checked)))
        b.addWidget(btn("None", None, lambda: check_all(Qt.Unchecked)))
        b.addStretch()
        b.addWidget(btn("Cancel", None, dlg.reject))
        b.addWidget(
            btn(
                "Redact selected" if red else "Create fields",
                None,
                dlg.accept,
                "primary",
            )
        )
        dlg.resize(640, min(485, self.height() - 20))
        ok = dlg.exec()
        picked = [
            x for i, x in enumerate(rows) if ls.item(i).checkState() == Qt.Checked
        ]
        dlg.deleteLater()
        if ok and picked:
            if red and not confirm(
                "Remove matching content?",
                f"Apply {len(picked)} redaction areas to the pages? Review the output before sharing.",
            ):
                return
            F.require(
                v["rev"] == rev, "The document has changed. Run the search again."
            )
            self.activate(v)
            self.settool("select")
            self.jobs.start(
                "apply", {"kind": opts["kind"], "matches" if red else "boxes": picked}
            )

    def compare_files(self):
        self.jobs.available()
        if not self.v:
            paths = QFileDialog.getOpenFileNames(
                self, "Select two PDFs", "", "PDF (*.pdf)"
            )[0]
            if not paths:
                return
            self.openpaths(paths[:2])
            if not self.v:
                return
            first = next(
                (
                    v
                    for v in self.files.values()
                    if v.get("path") == Path(paths[0]).absolute()
                ),
                self.v,
            )
            self.activate(first)
        first = self.v
        others = [v for v in self.files.values() if v is not first]
        if self.dual and self.ref.v is not first:
            others.sort(key=lambda v: v is not self.ref.v)
        lookup = {str(i + 1) + "   " + v["name"]: v for i, v in enumerate(others)}
        lookup["Open another PDF…"] = None
        opts = ask(
            "Compare files",
            {
                "other": ["Compare with", next(iter(lookup)), list(lookup)],
                "visual": ["Include visual differences", True],
            },
            "Original file   "
            + first["name"]
            + "\nCompare the text and optionally check rendered pages, including scans. Small changes may be missed.",
            "Compare",
        )
        if not opts:
            return
        other = lookup[opts["other"]]
        if other is None:
            name = QFileDialog.getOpenFileName(
                self, "Select another PDF", "", "PDF (*.pdf)"
            )[0]
            if not name:
                return
            self.openpaths([name])
            other = self.v
            self.activate(first)
            if other is first or other.get("path") != Path(name).absolute():
                return
        self.run_compare(other, opts["visual"])

    def run_compare(self, other, visual):
        self.committyping()
        first = self.v
        opts = {
            "ids": [first["id"], other["id"]],
            "revs": [first["rev"], other["rev"]],
            "names": [first["name"], other["name"]],
            "visual": visual,
        }
        self.jobs.start("compare", opts, other=F.snap(F.docs[other["id"]]["d"]))

    def show_compare(self, opts, report):
        rows = report["rows"]
        names = "   →   ".join(opts["names"])
        if not rows:
            self.notice(
                "No "
                + ("text or visual" if report["visual"] else "text")
                + " differences found   ·   "
                + names
            )
            return

        def heading(entry):
            a, b = entry["a"], entry["b"]
            return (
                ("—" if a is None else str(a + 1))
                + "  →  "
                + ("—" if b is None else str(b + 1))
                + "     "
                + entry["kind"]
            )

        dlg = QDialog(self)
        dlg.setWindowTitle(L("Compare files"))
        _, l = box(dlg, pad=15, gap=9)
        l.addWidget(
            label(
                f"{len(rows)} page differences"
                if len(rows) > 1
                else "1 page difference",
                "title",
            )
        )
        nameslab = label(names, "muted")
        nameslab.setWordWrap(True)
        l.addWidget(nameslab)
        row, r = box(row=True)
        l.addWidget(row, 1)
        ls = QListWidget()
        ls.setMinimumWidth(210)
        r.addWidget(ls, 2)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        r.addWidget(text, 3)
        ls.addItems([heading(e) for e in rows])
        ls.currentRowChanged.connect(
            lambda i: text.setPlainText(rows[i]["body"]) if i >= 0 else None
        )
        ls.setCurrentRow(0)
        ls.itemDoubleClicked.connect(dlg.accept)

        def export():
            name = QFileDialog.getSaveFileName(
                dlg, L("Save report"), "Comparison.txt", "Text (*.txt)"
            )[0]
            if name:
                content = (
                    names
                    + "\n\n"
                    + "\n\n".join(heading(e) + "\n" + e["body"] for e in rows)
                )
                save_file(
                    Path(name if name.lower().endswith(".txt") else name + ".txt"),
                    content.encode("utf-8-sig"),
                )

        bar, b = box(row=True)
        l.addWidget(bar)
        b.addWidget(btn("Save report", "FileOutput", export))
        b.addStretch()
        b.addWidget(btn("Close", None, dlg.reject))
        b.addWidget(btn("View pages", "Columns2", dlg.accept, "primary"))
        dlg.resize(650, min(460, self.height() - 25))
        ok = dlg.exec()
        selected = rows[ls.currentRow()]
        dlg.deleteLater()
        if not ok:
            return
        if any(
            k not in self.files or self.files[k]["rev"] != v
            for k, v in zip(opts["ids"], opts["revs"])
        ):
            self.notice(
                "A document changed or was closed. Compare the files again.", True
            )
            return
        if self.dual:
            self.endsplit()
        self.activate(self.files[opts["ids"][0]])
        self.follow.setChecked(False)
        self.compare(self.files[opts["ids"][1]])
        for pane, key, alt in [(self.view, "a", "b"), (self.ref, "b", "a")]:
            index = selected[key]
            pane.go(index if index is not None else selected[alt])
            pane.setzoom("Fit page")
            if selected["area"] and index is not None:
                w, h = pane.v["dims"][index]
                area = [d * x for d, x in zip([w, h, w, h], selected["area"])]
                pane.hits = [[index, area]]
                pane.viewport().update()
        self.notice(heading(selected) + "   ·   Esc clears highlighting")

    def quick(self, k):
        if k == "ocr":
            return self.startscan()
        if k == "scanner":
            return self.scan_device()
        if k == "splitview":
            paths = QFileDialog.getOpenFileNames(
                self, "Select two PDFs to compare", "", types
            )[0]
            if not paths:
                return
            self.openpaths(paths[:2])
            matches = [
                v
                for path in paths[:2]
                for v in self.files.values()
                if v.get("path") == Path(path).absolute()
            ]
            if len(matches) > 1:
                self.activate(matches[0])
                self.compare(matches[1])
            elif matches:
                self.compare()
            return
        paths = QFileDialog.getOpenFileNames(self, "Choose files", "", types)[0]
        if not paths:
            return
        self.openpaths(paths[:1])
        if self.v and self.v.get("path") == Path(paths[0]).absolute():
            if k == "merge" and len(paths) > 1:
                self.combine(paths[1:])
            else:
                self.command(k)

    def context(self, at):
        m = QMenu(self)
        if self.view.selection and self.view.chosen:
            j, r = self.view.selection
            for k in ("highlight", "underline", "strikeout"):
                ic, name = actions[k]
                action = m.addAction(icon(ic), name + " selection")
                action.triggered.connect(lambda _, k=k: self.view.use_selection(k))
            m.addSeparator()
        W.context(self, m)
        m.exec(at)

    def notice(self, text, err=False):
        self.result.setText(L(text))
        self.result.setStyleSheet(
            "padding:3px 10px;color:" + ("#d94539" if err else accent)
        )
        self.banner.show()
        self.hidebanner.start(18000 if err else 7500)

    def change(self, k, a={}, target=None):
        if self.v and a.get("element") in self.v.get("locks",[]):
            self.notice("Unlock this object before editing.")
            return
        if self.jobs.locked(self.v):
            self.notice("A task is running. Finish or cancel before editing this PDF.")
            return
        if k == "ocr":
            F.pages(a.get("range", ""), len(self.doc))
            self.jobs.available()
            self.settool("select")
            self.banner.hide()
            self.jobs.start("ocr", a)
            return
        if target is None:
            target = self.i
        old = self.view.verticalScrollBar().value()
        xx = self.view.horizontalScrollBar().value()
        same = target == self.i
        app.setOverrideCursor(Qt.WaitCursor)
        try:
            v = self.call(k, **a)
        finally:
            app.restoreOverrideCursor()
        if "name" in self.v:
            v["name"] = self.v["name"]
        if "encrypted" in self.v:
            v["encrypted"] = self.v["encrypted"]
        self.v.update(v)
        self.refresh_change(k, target, same, old, xx)

    def refresh_change(self, k, target, same, old, xx):
        self.v.update(
            dirty=F.docs[self.v["id"]].get("since_save", 0) != 0,
            i=min(len(self.doc) - 1, max(0, target)),
        )
        self.tabstatus()
        self.view.bind(self.v)
        if self.ref.v is self.v and self.dual:
            W.rebind_other(self)
        if same and k not in (
            "resize",
            "crop",
            "rotate",
            "move",
            "delete",
            "undo",
            "redo",
        ):
            self.view.verticalScrollBar().setValue(old)
            self.view.horizontalScrollBar().setValue(xx)
        if self.side in ("Pages", "Bookmarks", "Comments", "Search"):
            self.panelui()
        self.buttons()
        self.detailui()
        Lf.changed(self,k)
        self.msg.setText(L("Changes applied  ·  Ctrl+Z to undo"))

    def buttons(self):
        for k, b in self.toolbuttons.items():
            if k == "editor":
                b.setCheckable(True)
                b.setChecked(self.edit_mode)
            if k in ("undo", "redo"):
                b.setEnabled(bool(self.v and self.v[k]))
            elif k in interaction:
                b.setCheckable(True)
                b.setChecked(k == self.tool)
                b.setIcon(icon(b.data(), accent if k == self.tool else ink))

        Lf.named(self)

    def build_editor(self):
        self.edit_actions = {}
        self.edit_row.addSpacing(6)
        self.edit_title = label("Edit PDF", "tag")
        self.edit_row.addWidget(self.edit_title)
        for k in [
            "select",
            "selecttext",
            "moveobject",
            "replace",
            "text",
            "image",
            "pen",
            "marker",
            "highlight",
            "eraser",
            "underline",
            "strikeout",
            "line",
            "arrow",
            "rectangle",
            "ellipse",
            "triangle",
            "stamp",
            "note",
        ]:
            ic, name = actions[k]
            b = btn("", ic, partial(self.command, k), "", name)
            b.setFixedSize(29, 30)
            b.setStyleSheet("padding:4px")
            b.setIconSize(QSize(17, 17))
            b.setCheckable(True)
            self.edit_actions[k] = b
            self.edit_row.addWidget(b)
        self.edit_row.addStretch()
        self.edit_row.addWidget(
            btn("", "X", self.toggle_editor, "", "Finish editing   Ctrl+J")
        )

    def toggle_editor(self):
        self.edit_mode = not self.edit_mode
        self.settool("replace" if self.edit_mode else "select")
        self.responsive()
        if self.edit_mode:
            self.msg.setText("Click text to edit or choose an editing tool above.")

    def choose_fill(self, clear=False):
        if clear:
            self.shape_fill = None
        else:
            c = QColorDialog.getColor(
                QColor(self.shape_fill or self.color), self, "Shape fill"
            )
            if c.isValid():
                self.shape_fill = c.name()
        self.fillbtn.setIcon(icon("PaintBucket", self.shape_fill or ink))

    def element_menu(self, j, obj, point):
        import author
        menu = QMenu(self)
        locked=obj["id"] in self.v.get("locks",[])
        menu.addAction("Unlock" if locked else "Lock object",lambda:author.lock(self,obj))
        if locked:
            menu.exec(point)
            menu.deleteLater()
            return
        if obj["type"] == "text":
            menu.addAction(L("Edit text"), lambda: self.gesture_element(j, obj))
        else:
            menu.addAction(L("Resize image…"), lambda: self.size_added_image(j, obj))
        menu.addAction(L("Move"), partial(self.settool, "moveobject"))
        menu.addAction(
            L("Remove"), lambda: self.change("dropobject", dict(i=j, element=obj["id"]), j)
        )
        menu.exec(point)
        menu.deleteLater()

    def size_added_image(self, j, obj):
        box = f.Rect(obj["box"])
        a = ask(
            "Resize image",
            {
                "w": ["Width (mm)", box.width * 25.4 / 72],
                "h": ["Height (mm)", box.height * 25.4 / 72],
                "keep": ["Keep aspect ratio", True],
            },
        )
        if a:
            width = a["w"] * 72 / 25.4
            height = width * box.height / box.width if a["keep"] else a["h"] * 72 / 25.4
            dest = [box.x0, box.y0, box.x0 + width, box.y0 + height]
            self.change("moveobject", dict(i=j, element=obj["id"], dest=dest), j)

    def gesture_element(self, j, obj):
        if self.jobs.locked(self.v):
            return
        text = editing.read_block(self.doc[j], obj)
        self.settool("text")
        data = dict(
            i=j,
            element=obj["id"],
            at=obj["at"],
            origin=obj["at"],
            r=obj["box"],
            dir=[1, 0],
        )
        self.starttyping(
            j, "replace", data, text, obj["size"], obj["font"], obj["color"]
        )

    def place_clipboard(self):
        if self.typing:
            self.typing.paste()
            return
        if not self.v:
            return
        widget = app.focusWidget()
        if isinstance(widget, (QPlainTextEdit, QLineEdit, QTextEdit)):
            widget.paste()
            return
        im = app.clipboard().image()
        if im.isNull():
            self.notice("Copy an image first, or select Add text to paste text.")
            return
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        im.save(buf, "PNG")
        buf.close()
        self.picture = encode(bytes(buf.data()))
        self.picture_preview = im
        self.settool("image")

    def textoptions(self):
        self.face = QComboBox()
        self.face.setMinimumWidth(100)
        self.face.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.face.setMinimumContentsLength(14)
        for nm, key in [
            ("Arial", "sans"),
            ("Arial Bold", "bold"),
            ("Arial Italic", "italic"),
            ("Arial Bold Italic", "bolditalic"),
            ("Times New Roman", "serif"),
            ("Courier New", "mono"),
        ]:
            self.face.addItem(nm, key)
        self.face.setCurrentIndex(self.face.findData(self.typeface))
        self.face.currentIndexChanged.connect(self.reflow)
        self.textsize = QDoubleSpinBox()
        self.textsize.setDecimals(2)
        self.textsize.setRange(1, 400)
        self.textsize.setValue(self.fontsize)
        self.textsize.setSuffix(" pt")
        self.textsize.setKeyboardTracking(False)
        self.textsize.valueChanged.connect(self.reflow)
        self.textsize.setMinimumWidth(92)
        self.opt.addWidget(self.face)
        self.opt.addWidget(self.textsize)
        self.textcol = self.color
        self.swatch = btn("Color", "Palette", self.pickcolor)
        self.opt.addWidget(self.swatch)
        self.tintbutton()
        self.opt.addStretch()
        self.opt.addWidget(
            btn("Cancel", "X", self.discardtext, "", "Cancel typing  Esc")
        )
        self.opt.addWidget(
            btn(
                "Apply",
                "Check",
                lambda: self.committyping(),
                "primary",
                "Apply text  Ctrl+Enter",
            )
        )

    def discardtext(self):
        self.committyping(False)
        self.settool("select")

    def reflow(self, *_):
        if self.typing:
            self.typing.place()
        if self.tool == "text":
            self.fontsize = self.textsize.value()
            self.typeface = self.face.currentData()

    def starttyping(self, j, k, a, raw, fs, font, c):
        with QSignalBlocker(self.textsize), QSignalBlocker(self.face):
            self.textsize.setValue(fs)
            self.face.setCurrentIndex(self.face.findData(font))
        self.textcol = c
        self.tintbutton()
        if self.view.turn:
            R.turn(self,0)
            if "at" in a:R.local_scroll(self.view,j,a["at"])
            self.notice("Returned to the PDF angle for live text editing.")
        editor = LiveText(self, j, k, a, raw, self.textsize.value(), font, c)
        self.typing = editor
        self.view.cache.clear()
        self.view.viewport().update()
        editor.place()
        editor.show()
        editor.raise_()
        editor.setFocus()
        if raw:
            editor.selectAll()
        editor.ensureCursorVisible()

    def committyping(self, apply=True):
        editor = self.typing
        if editor is None:
            return
        text = editor.toPlainText()
        fs, font, c = editor.vals()
        a = dict(
            editor.data,
            text=text,
            size=fs,
            font=font,
            color=c,
            advance=editor.advance,
            live=True,
        )
        self.typing = None
        try:
            if apply and (
                (editor.op == "text" and text.strip())
                or (
                    editor.op == "replace"
                    and (
                        editor.moved
                        or text != editor.raw
                        or (fs, font, c) != editor.initial
                    )
                )
            ):
                if text and any(ord(c)>127 for c in text):
                    from author import missing
                    if missing(text,font):self.v["missing_glyphs"]=True
                self.change(editor.op, a, editor.page)
        except Exception:
            self.typing = editor
            editor.setFocus()
            raise
        self.view.cache.clear()
        self.view.viewport().update()
        editor.hide()
        editor.deleteLater()
        if editor.preview:
            editor.preview.close()
        self.msg.setText(
            "Click on the page to write"
            if self.tool == "text"
            else "Click text to edit"
        )

    def settool(self, k):
        self.motion.stop_pan()
        self.committyping()
        self.left.inline.hide()
        self.right.inline.hide()
        self.tool = k
        for key, b in self.edit_actions.items():
            b.setChecked(key == k)
        self.buttons()
        self.clear(self.opt)
        for pane in [self.left, self.right]:
            pane.viewport().setCursor(
                Qt.OpenHandCursor
                if k == "hand"
                else Qt.IBeamCursor
                if k in ("select", "selecttext", "replace", "text")
                else Qt.CrossCursor
            )
        msg = {
            "select": "Drag to select text or click a form field",
            "hand": "Drag to move the page",
            "selecttext": "Drag across text to select. Ctrl+A selects the page.",
            "moveobject": "Drag text or images added in Filer. Right-click for more options.",
            "marker": "Drag a freehand highlight",
            "eraser": "Drag across markup to erase it",
            "image": "Click for automatic size or drag a box",
            "resizeimage": "Click a picture to resize this placement",
            "replace": "Click an existing line of text to edit it",
            "text": "Click on the page to write",
            "note": "Click to place a comment",
            "crop": "Drag around the area to keep",
            "pen": "Draw on the page",
        }.get(k, "Drag a box on the page")
        self.msg.setProperty("msgSource", msg)
        self.msg.setText(L(msg))
        if k not in ("select", "hand", "selecttext"):
            self.opt.addWidget(label("  " + actions[k][1] + "   ", "tag"))
            if k in ("text", "replace"):
                self.textoptions()
            else:
                if k in [
                    "triangle",
                    "marker",
                    "pen",
                    "rectangle",
                    "arrow",
                    "ellipse",
                    "line",
                    "underline",
                    "highlight",
                    "strikeout",
                    "stamp",
                ]:
                    self.swatch = btn("Color", "Palette", self.pickcolor)
                    self.opt.addWidget(self.swatch)
                    self.tintbutton()
                if k in (
                    "pen",
                    "marker",
                    "triangle",
                    "rectangle",
                    "arrow",
                    "ellipse",
                    "line",
                ):
                    spin = QDoubleSpinBox()
                    spin.setRange(0.2, 400)
                    spin.setValue(self.marker_width if k == "marker" else self.widthpen)
                    spin.setSuffix(" pt")
                    spin.valueChanged.connect(
                        lambda x: setattr(
                            self, "marker_width" if k == "marker" else "widthpen", x
                        )
                    )
                    self.opt.addWidget(spin)
                if k in (
                    "pen",
                    "marker",
                    "triangle",
                    "highlight",
                    "rectangle",
                    "arrow",
                    "ellipse",
                    "line",
                ):
                    opacity = QSpinBox()
                    opacity.setRange(5, 100)
                    opacity.setSuffix("%")
                    key = (
                        "marker_alpha"
                        if k == "marker"
                        else "highlight_alpha"
                        if k == "highlight"
                        else "opacity"
                    )
                    opacity.setValue(round(getattr(self, key) * 100))
                    opacity.setToolTip(L("Opacity"))
                    opacity.setAccessibleName(L("Opacity"))
                    opacity.valueChanged.connect(lambda n: setattr(self, key, n / 100))
                    self.opt.addWidget(opacity)
                if k in ("rectangle", "ellipse", "triangle"):
                    self.fillbtn = btn(
                        "", "PaintBucket", self.choose_fill, "", "Choose fill color"
                    )
                    self.opt.addWidget(self.fillbtn)
                    self.opt.addWidget(
                        btn(
                            "", "Ban", lambda: self.choose_fill(True), "", "Remove fill"
                        )
                    )
                    self.fillbtn.setIcon(icon("PaintBucket", self.shape_fill or ink))
                tip = label(msg, "muted")
                tip.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                self.opt.addWidget(tip, 1)
                self.opt.addWidget(btn("Done", "Check", lambda: self.settool("select")))
        self.visibility()

    def colorattr(self):
        return (
            "textcol"
            if self.tool in ("text", "replace")
            else "highcolor"
            if self.tool in ("highlight", "marker")
            else "color"
        )

    def tintbutton(self):
        self.swatch.setIcon(
            icon("CircleDot", getattr(self, self.colorattr(), "#ffd72f"))
        )

    def pickcolor(self):
        attr = self.colorattr()
        c = QColorDialog.getColor(QColor(getattr(self, attr, "#ffd72f")), self)
        if c.isValid():
            setattr(self, attr, c.name())
            self.tintbutton()
            if self.tool == "text":
                self.color = c.name()
            if self.typing:
                self.typing.place()
                self.typing.setFocus()

    def gesture(self, j, pts):
        k = self.tool
        if self.jobs.locked(self.v) and k not in ("select", "selecttext"):
            self.notice("A task is running on this file. Cancel or finish to edit it.")
            return
        p = self.doc[j]
        x, y = pts[0]
        X, Y = pts[-1]
        r = [min(x, X), min(y, Y), max(x, X), max(y, Y)]
        c = getattr(self, "highcolor", "#ffd72f") if k == "highlight" else self.color
        a = dict(i=j, r=r, at=pts[0], end=pts[-1], stroke=self.widthpen, color=c)
        if k in ("selecttext", "highlight", "strikeout", "underline"):
            lines = self.view.glyphs(j)
            text, areas = editing.selection(lines, (x, y), (X, Y))
            if k == "selecttext":
                if areas:
                    self.view.selected_region(j, editing.union(areas), text, areas)
                    self.msg.setText(L("Ctrl+C to copy   ·   Select a markup action"))
                else:
                    self.view.selection = None
                    self.view.viewport().update()
                    self.msg.setText(
                        "Start on a letter to select text"
                        if lines
                        else "This page has no text. Try Scan and OCR."
                    )
                return
            if areas:
                a.update(
                    segments=areas, r=editing.union(areas), alpha=self.highlight_alpha
                )
                return self.change(k, a, j)
            if k == "highlight":
                a["alpha"] = self.highlight_alpha
        if k == "marker":
            a.update(
                stroke=self.marker_width,
                color=getattr(self, "highcolor", "#ffd72f"),
                alpha=self.marker_alpha,
            )
        if k in ("triangle", "rectangle", "ellipse", "line", "arrow", "pen"):
            a.update(fill=self.shape_fill, alpha=self.opacity)
        if k in ("select", "text", "replace", "moveobject", "resizeimage"):
            obj = editing.hit(p, x, y)
            if obj and obj["id"] in self.v.get("locks",[]):
                self.notice("Object locked. Right-click to unlock.")
                return
            if (
                obj
                and obj["type"] == "text"
                and k in ("select", "text", "replace")
                and max(abs(X - x), abs(Y - y)) < 3
            ):
                return self.gesture_element(j, obj)
            if k == "resizeimage" and obj and obj["type"] == "image":
                return self.size_added_image(j, obj)
            if k == "moveobject":
                if not obj:
                    self.msg.setText(L("Choose text or an image inserted in Filer."))
                    return
                dx, dy = X - x, Y - y
                r = f.Rect(obj["box"])
                dx = max(-r.x0, min(dx, p.rect.width - r.x1))
                dy = max(-r.y0, min(dy, p.rect.height - r.y1))
                if max(abs(dx), abs(dy)) < 0.6:
                    if obj["type"] == "text":
                        return self.gesture_element(j, obj)
                    return self.size_added_image(j, obj)
                return self.change(
                    "moveobject",
                    dict(i=j, element=obj["id"], dest=list(r + (dx, dy, dx, dy))),
                    j,
                )
        if k in ("image", "sign"):
            aspect = self.picture_preview.width() / max(
                1, self.picture_preview.height()
            )
            if min(r[2] - r[0], r[3] - r[1]) < 2:
                width = min(0.38 * p.rect.width, 0.45 * p.rect.height * aspect, 245.0)
                height = width / max(aspect, 0.01)
                x = min(x, p.rect.width - width)
                y = min(y, p.rect.height - height)
                r = [x, y, x + width, y + height]
            else:
                width = min(r[2] - r[0], (r[3] - r[1]) * aspect)
                height = width / max(aspect, 0.01)
                cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
                r = [cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2]
            self.change("image", dict(i=j, r=r, data=self.picture), j)
            self.settool("moveobject")
            return

        if k == "select":
            if max(abs(X - x), abs(Y - y)) > 3:
                rect = f.Rect(r) * p.derotation_matrix
                self.view.selected_region(j, r, p.get_textbox(rect))
                self.msg.setText(
                    "Ctrl+C to copy   ·   Right-click to mark up"
                    if self.selected
                    else "No text selected · try OCR on a scan"
                )
                return
            layer = F.layer(p)
            for box, xref, name, val, kind, items in layer["fields"]:
                if f.Point(x, y) in f.Rect(box):
                    if kind==1:
                        import formbuttons
                        return formbuttons.click(self,j,xref)
                    if kind in (2, 5):
                        value = kind == 5 or not val or val == "Off"
                    else:
                        out = ask(
                            "Fill field", {"value": [name, val or "", items or "area"]}
                        )
                        if out is None:
                            return
                        value = out["value"]
                    return self.change("field", dict(i=j, xref=xref, value=value), j)
            for box, idx in layer["links"]:
                if f.Point(x, y) in f.Rect(box):
                    self.view.go(idx)
                    return
            for t in p.annots():
                if (
                    f.Point(x, y) * p.derotation_matrix in t.rect
                    and t.type[1] == "Text"
                ):
                    return self.editnote(j, t.xref, t.info["content"])
            return
        if k == "resizeimage":
            for item in reversed(p.get_image_info(xrefs=True)):
                if item["width"] <= 1 or item["height"] <= 1:
                    continue
                rect = f.Rect(item["bbox"]) * p.rotation_matrix
                if f.Point(x, y) not in rect:
                    continue
                data = ask(
                    "Resize image",
                    {
                        "w": ["Width (mm)", rect.width * 25.4 / 72],
                        "h": ["Height (mm)", rect.height * 25.4 / 72],
                        "keep": ["Match height to width", True],
                    },
                    "Anchors this placement at its top left. Other copies stay the same. A clipping boundary may limit the result.",
                )
                if not data:
                    return
                w = data["w"] * 72 / 25.4
                h = (
                    w * rect.height / rect.width
                    if data["keep"]
                    else data["h"] * 72 / 25.4
                )
                F.require(
                    rect.x0 + w <= p.rect.width + 0.1
                    and rect.y0 + h <= p.rect.height + 0.1,
                    "Choose a size that fits the page.",
                )
                self.change(
                    k,
                    dict(
                        i=j,
                        r=[rect.x0, rect.y0, rect.x0 + w, rect.y0 + h],
                        xref=item["xref"],source_box=list(item["bbox"]),locks=self.v.get("locks",[]),
                    ),
                    j,
                )
                self.settool("select")
                return
            self.msg.setText(L("Click an embedded image to resize it"))
            return
        if k in ("replace", "text"):
            val = ""
            fs = self.textsize.value()
            font = self.face.currentData()
            c = self.textcol
            if k == "replace":
                span = next(
                    (s for s in F.layer(p)["spans"] if f.Point(x, y) in f.Rect(s[0])),
                    None,
                )
                if not span:
                    self.msg.setText(L("Select a text line. For scans, use OCR first."))
                    return
                a["r"], val, fs, c, a["origin"], a["dir"], face = span
                font = (
                    "bold"
                    if "bold" in face.lower()
                    else "serif"
                    if "times" in face.lower()
                    else "sans"
                )
            if k == "text":
                a["at"] = (
                    min(x, max(0, p.rect.width - 12)),
                    min(max(y, fs), max(fs, p.rect.height - fs * 0.25)),
                )
            return self.starttyping(j, k, a, val, fs, font, c)
        elif k == "note":
            res = ask("New comment", {"text": ["Comment", "", "area"]})
            if not res or not res["text"]:
                return
            a.update(res)
        elif k in ("pen", "marker"):
            a["points"] = (
                pts
                if len(pts) > 1 and pts[0] != pts[-1]
                else pts + [(x + 0.1, y + 0.1)]
            )
        elif k == "eraser":
            refs = editing.erase(p, pts)
            if refs:
                self.change("erase", dict(i=j, refs=refs), j)
            return
        elif k in ["arrow", "line"]:
            if math.hypot(X - x, Y - y) < 3:
                return
        elif min(abs(X - x), abs(Y - y)) < 2:
            self.msg.setText(L("Drag a larger box on the page"))
            return
        elif k in ["image", "sign"]:
            k = "image"
            a["data"] = self.picture
        elif k == "stamp":
            a["text"] = self.stamp
        elif k in ["textbox", "checkbox"]:
            out = ask("Prepare form", {"text": ["Unique field name", ""]})
            if not out:
                return
            a.update(out)
        elif k == "redact" and not confirm(
            "Remove content?",
            "This removes overlapping page content. It does not sanitize metadata, attachments or hidden information. Inspect the output before sharing.",
        ):
            return
        self.change(k, a, j)
        if k in ("image", "redact", "crop", "textbox", "checkbox", "stamp"):
            self.settool("select")

    def page_grid(self, kind="organize", paths=None):
        self.committyping()
        if self.jobs.locked(self.v):
            self.notice("Finish or cancel the current task before organizing this PDF.")
            return
        from organizer import Organizer

        dlg = Organizer(self, kind, paths)
        dlg.exec()
        dlg.deleteLater()
        self.view.setFocus()

    def combine(self, paths):
        return self.page_grid("merge", paths)

    def command(self, k):
        if k in ("copy","copyall") and not policy.permit(self,"copy"): return
        if self.typing and k in ["copy", "undo", "redo"]:
            return getattr(self.typing, k)()
        if k in ("copy", "undo", "redo") and isinstance(
            app.focusWidget(), (QLineEdit, QPlainTextEdit, QTextEdit)
        ):
            return getattr(app.focusWidget(), k)()
        self.committyping()
        if self.focusmode and k not in (
            "copy",
            "copyall",
            "undo",
            "redo",
            "hand",
            "select",
        ):
            self.focus()
        if k == "new":
            return self.paperdialog(k)
        if k == "scanner":
            return self.scan_device()
        if k == "ocr" and not self.v:
            return self.startscan()
        if k == "comparefiles":
            return self.compare_files()
        if not self.v and k in actions:
            return self.quick(k)
        if k in ("organize", "merge", "split", "extract", "delete", "move"):
            return self.page_grid(k)
        if k in ("bates", "header", "redacttext", "detectfields"):
            return self.advance(k)
        if k == "small":
            return self.output(k)
        if not self.v:
            return
        if k == "dockbar":
            if self.palettebar.small:
                self.palettebar.toggle()
            return self.palettebar.placement()
        if k == "editor":
            return self.toggle_editor()
        if k == "configure":
            return self.configurebar()
        if k == "pin":
            return self.pin()
        if k == "print":
            return self.printdoc()
        if k == "find":
            if self.side != "Search":
                self.side = "Search"
                self.panelui()
                self.visibility()
            self.query.setFocus()
            self.query.selectAll()
            return
        if k in ("copy", "copyall"):
            target = app.focusWidget()
            if k == "copy" and isinstance(target, (QLineEdit, QTextEdit)):
                target.copy()
                return
            text = (
                self.doc[self.i].get_text(sort=True)
                if k == "copyall"
                else self.view.chosen
                if self.view.selection or self.view.multimark
                else ""
            )
            if text:
                app.clipboard().setText(text)
                self.msg.setText(L("Copied text"))
            else:
                self.msg.setText(L("Drag over text with Select first"))
            return
        if k in ("undo", "redo"):
            if self.v[k]:
                self.change(k)
            return
        if k in ("resize", "blank"):
            return self.paperdialog(k)
        if k == "export":
            a = ask(
                "Export document",
                {"kind": ["File format", list(outputs)[1], list(outputs)]},
                "Word emphasizes editable text. Excel extracts tables or lines. PowerPoint uses a page image per slide.",
                "Continue",
            )
            if a:
                choice = outputs[a["kind"]]
                if choice == "split":
                    return self.page_grid("split")
                self.output(choice)
            return
        if k in ["protect", "certificate", "compress"]:
            return self.output(k)
        if k == "duplicate":
            return self.change(k, {}, self.i + 1)
        if k == "flatten":
            if confirm(
                "Flatten document",
                "Turn form fields and annotations into static page content? Popup comments and interactivity may be lost.",
            ):
                self.change(k)
            return
        page = {"range": ["Pages (blank for all)", str(self.i + 1)]}
        a = None
        if k in ["rotate", "ocr"]:
            if k == "rotate":
                page["angle"] = ["Clockwise rotation", "90", ["90", "180", "270"]]
            langs = {
                "English": "eng",
                "Uzbek (Latin)": "uzb",
                "Uzbek (Cyrillic)": "uzb_cyrl",
                "Russian": "rus",
                "English + Uzbek + Russian": "eng+uzb+rus",
            }
            if k == "ocr":
                page["range"][1] = ""
                page["language"] = [
                    "Recognition language",
                    self.settings.value("ocrLanguage", "English"),
                    list(langs),
                ]
                page["quality"] = [
                    "Recognition quality",
                    "Balanced",
                    ["Fast", "Balanced", "Fine print"],
                ]
                page["skip"] = ["Skip pages with selectable text", True]
            a = ask(
                actions[k][1],
                page,
                "Leave the range blank for all pages. You can keep reading or cancel while your scan becomes searchable."
                if k == "ocr"
                else "Use page numbers such as 1,3-5.",
                "Start OCR" if k == "ocr" else "Apply",
            )
            if a and k == "ocr":
                self.settings.setValue("ocrLanguage", a["language"])
                a["language"] = langs[a["language"]]
                a["dpi"] = {"Fine print": 310, "Balanced": 220, "Fast": 150}[
                    a.pop("quality")
                ]
            if a and k == "rotate":
                a["angle"] = int(a["angle"])
        elif k in ["numbers", "watermark"]:
            a = ask(
                actions[k][1],
                {
                    "text": ["Text", "{page} / {total}" if k == "numbers" else "DRAFT"],
                    "size": ["Font size", 11 if k == "numbers" else 55],
                    "range": ["Pages (blank for all)", ""],
                },
                "Use {page} and {total} for page counts.",
            )
        elif k == "bookmark":
            a = ask("Bookmark this page", {"text": ["Name", "Page " + str(self.i + 1)]})
        elif k == "metadata":
            data = ask(
                "Document properties",
                {
                    x: [x.capitalize(), self.v["meta"].get(x) or ""]
                    for x in ["title", "author", "keywords", "subject"]
                },
                self.v["meta"]["format"] + "  •  " + str(len(self.doc)) + " pages",
            )
            if data:
                a = {"meta": data}
        else:
            if k == "sign":
                data = ask(
                    "Draw signature",
                    {"data": ["Draw in the box, then drag on the page.", "", "pad"]},
                    "For digital signing choose Sign with certificate.",
                    "Place",
                )
                if not data:
                    return
                self.picture = data["data"]
                self.picture_preview = QImage.fromData(F.decode(self.picture))
            if k == "stamp":
                data = ask(
                    "Stamp",
                    {
                        "preset": [
                            "Label",
                            "APPROVED",
                            [
                                "APPROVED",
                                "REVIEWED",
                                "DRAFT",
                                "CONFIDENTIAL",
                                "RECEIVED",
                                "FINAL",
                            ],
                        ],
                        "custom": ["Custom label (optional)", ""],
                    },
                    "Drag a box to set the stamp size.",
                )
                if not data:
                    return
                self.stamp = data["custom"] or data["preset"]
            if k == "image":
                path = QFileDialog.getOpenFileName(
                    self, "Choose an image", "", "Images (*.png *.jpg *.jpeg)"
                )[0]
                if not path:
                    return
                payload = Path(path).read_bytes()
                self.picture_preview = QImage.fromData(payload)
                F.require(not self.picture_preview.isNull(), "Choose a readable image.")
                self.picture = encode(payload)
            return self.settool(k)
        if a:
            self.change(k, a)

    def paperdialog(self, k):
        fields = {
            "paper": ["Paper size", "A4", list(sizes)],
            "w": ["Width in mm", 210],
            "h": ["Height in mm", 297],
            "wide": ["Swap width and height", False],
        }
        if k == "resize":
            fields.update(
                proportional=["Preserve proportions", True],
                range=["Pages (blank for all)", str(self.i + 1)],
            )
        else:
            fields.update(style=["Paper pattern", "Plain", ["Plain", "Grid", "Ruled"]])
        a = ask(
            "Create PDF" if k == "new" else actions[k][1],
            fields,
            "Resized pages retain vector content. Fields and annotations become static. Links may be lost."
            if k == "resize"
            else "",
        )
        if not a:
            return
        dims = tuple(a[x] * 72 / 25.4 for x in ["w", "h"])
        F.require(
            min(dims) >= 36 and max(dims) <= 14400,
            "Choose dimensions from 12.7 to 5080 mm",
        )
        a["dimensions"] = dims
        a["paper"] = "A4"
        if k == "resize" and a["wide"]:
            a["dimensions"] = dims[::-1]
        if k == "new":
            self.activate(dict(F.api(dict(op="new", **a)), dirty=True))
        else:
            self.change(k, a, self.i + (k == "blank"))

    def save(self):
        self.committyping()
        if not self.v:
            return False
        path = self.v.get("path")
        if not path or path.suffix.lower() != ".pdf":
            return self.output("save")
        if self.v["encrypted"]:
            return self.output("protect")
        if not self.v.get("dirty"):
            return True
        if not confirm(
            "Save changes?",
            "Replace "
            + path.name
            + " with the edited document? Existing digital signatures can become invalid.",
        ):
            return False
        return self.output("save", path)

    def output(self, k, path=None):
        self.committyping()
        if not self.v:
            return False
        if self.jobs.locked(self.v):
            self.notice("Finish or cancel the task before saving this PDF.")
            return False
        opts = {}
        ext = {
            "comments": "txt",
            "png": "zip",
            "jpg": "zip",
            "svg": "zip",
            "webp": "zip",
            "split": "zip",
        }.get(k, k if k in ["docx", "txt", "xlsx", "pptx", "html", "rtf"] else "pdf")
        if (
            self.v["encrypted"]
            and k != "protect"
            and not confirm(
                "Unencrypted copy", "This output will not require a password. Continue?"
            )
        ):
            return False
        if self.v.get("dirty"):
            import author
            warnings=author.risks(self.doc)
            if self.v.get("missing_glyphs"):warnings.append("Check replacement glyphs in the text you added.")
            if k in ("save","protect"):
                import documentcheck
                if len(self.doc)>16:
                    result=S.work(self,"glyphcheck",{},F.snap(self.doc))
                    if not result:return False
                    warnings.extend(json.loads(result[1]))
                else:
                    warnings.extend(documentcheck.missing(self.doc))
            if warnings and not confirm("Review before saving","\n\n".join(warnings)+"\n\nContinue?"):return False
        if k == "protect":
            a = ask(
                "Protect PDF",
                {
                    "password": ["New password", "", "password"],
                    "confirm": ["Repeat password", "", "password"],
                },
                "Save an AES-256 encrypted PDF.",
            )
            if not a:
                return False
            F.require(
                a["password"] and a["password"] == a["confirm"],
                "Enter matching passwords",
            )
            opts["password"] = a["password"]
        elif k == "certificate":
            cert = QFileDialog.getOpenFileName(
                self, "Choose signing certificate", "", "PKCS#12 (*.pfx *.p12)"
            )[0]
            if not cert:
                return False
            a = ask(
                "Digitally sign",
                {
                    "password": ["Certificate password", "", "password"],
                    "reason": ["Reason (optional)", ""],
                },
                "Adds a digital signature without a visible mark. Use an unsigned source. Rewriting an already signed file can break previous signatures.",
                "Sign copy",
            )
            if not a:
                return False
        elif k == "small":
            if not confirm(
                "Image-only PDF",
                "Rebuild the visible pages as JPEG images? This removes searchable text, attachments, layers, metadata, links and interactive forms. It can reduce sharpness. Inspect the result before sharing.",
            ):
                return False
        elif k == "compress":
            profiles = {
                "Lossless · optimize structure": (0, 0),
                "Print · 220 dpi": (220, 88),
                "Balanced · 150 dpi": (150, 78),
                "Small · 96 dpi": (96, 58),
            }
            a = ask(
                "Compress PDF",
                {"quality": ["Quality", "Balanced · 150 dpi", list(profiles)]},
                "Lower settings reduce image resolution. Savings depend on the source PDF.",
            )
            if not a:
                return False
            opts["quality"] = profiles[a["quality"]]
        elif k != "save":
            a = ask(
                "Export pages",
                {
                    "range": [
                        "Pages (blank for all)",
                        str(self.i + 1) if k == "extract" else "",
                    ]
                },
                "Use a range like 1-3,5,8-9. " + (S.export_notice(self.doc,k) if k in ("docx","txt","xlsx","pptx","html","rtf","jpg","png","webp") else ""),
                "Continue",
            )
            if a is None:
                return False
            opts.update(a)
        if not path:
            source = self.v.get("path")
            dest = source.parent if source else Path.home()
            stem = Path(self.v["name"]).stem
            filename = (
                stem
                + ("-edited" if k == "save" else "-" + k if ext == "pdf" else "")
                + "."
                + ext
            )
            sel = QFileDialog.getSaveFileName(
                self, L("Save as"), str(dest / filename), ext.upper() + " (*." + ext + ")"
            )[0]
            if not sel:
                return False
            path = Path(sel if sel.lower().endswith("." + ext) else sel + "." + ext)
            if path != Path(sel) and path.exists() and not confirm(
                "Replace existing file?", f"{path.name} already exists. Replace this file?"
            ):
                return False
            if path == source and (
                k not in ("save", "protect") or source.suffix.lower() != ".pdf"
            ):
                raise ValueError(
                    "Choose a different output filename to preserve the original."
                )
        path = Path(path)
        saveguard.validate(path)
        source = self.v.get("path")
        replacing = saveguard.same(source, path)
        F.require(not replacing or (k in ("save", "protect") and source.suffix.lower() == ".pdf" and path.absolute() == source.absolute()),
                  "Choose a different output filename to preserve the original.")
        F.require(
            not any(
                v is not self.v and saveguard.same(v.get("path"), path) for v in self.all_documents()
            ),
            "This file is open in another tab. Use a new name.",
        )
        if not policy.permit(self,"save" if k in ("save","protect") else "export",destination=path):return False
        if k not in ("save", "certificate", "protect"):
            F.pages(opts.get("range", ""), len(self.doc))
            self.jobs.start("export", dict(opts, kind=k), path=path)
            return True
        expected = self.v["disk_hash"] if replacing and "disk_hash" in self.v else saveguard.current(path)
        app.setOverrideCursor(Qt.WaitCursor)
        try:
            if k == "certificate":
                data = F.certificate(
                    self.call("export", kind="save"), cert, a["password"], a["reason"]
                )
            else:
                data = self.call("export", kind=k, **opts)
            save_file(path, data, expected=expected)
        finally:
            app.restoreOverrideCursor()
        if k in ("save", "protect"):
            self.v["disk_hash"] = saveguard.digest(data)
            self.pending.discard(self.v["id"])
            self.v.update(
                path=path, dirty=False, name=path.name, encrypted=k == "protect"
            )
            F.docs[self.v["id"]].update(
                name=path.name, encrypted=k == "protect", since_save=0
            )
            Lf.clear(self.v)
            self.tabs.setTabText(self.tabs.currentIndex(), path.name)
            self.tabs.setTabToolTip(self.tabs.currentIndex(), str(path))
            self.setWindowTitle(path.name + " — Filer")
            self.tabstatus()
            self.detailui()
        if ext == "pdf":
            self.remember(path)
        self.msg.setText(f"Saved {path.name}   ·   {len(data) / 1024:,.0f} KB")
        self.msg.setToolTip(str(path))
        if k == "compress":
            QMessageBox.information(
                self,
                "Compression",
                f"Original workspace {len(F.snap(self.doc)) / 1024:,.0f} KB\nNew file {len(data) / 1024:,.0f} KB",
            )
        return True

    def printdoc(self):
        self.committyping()
        if not self.v:
            return
        subset = ask(
            "Print pages",
            {"range": ["Pages", ""]},
            "Choose the pages to send to the printer. Blank selects the entire document.",
            "Next",
        )
        if subset is None:
            return
        selected = F.pages(subset["range"], len(self.doc))
        return self.print_selection(selected)

    def print_selection(self, selected):
        if not policy.permit(self,"print"):return
        printer = QPrinter(QPrinter.HighResolution)
        dlg = QPrintDialog(printer, self)
        dlg.setMinMax(1, len(selected))
        dlg.setFromTo(1, len(selected))
        if len(selected) != len(self.doc) or selected != list(range(len(self.doc))):
            if hasattr(dlg, "setOption"):
                dlg.setOption(QPrintDialog.PrintPageRange, False)
        if not dlg.exec():
            return
        if not policy.permit(self,"print",printer=printer.printerName(),destination=printer.outputFileName() or None):return
        from printing import page_sequence
        sequence = page_sequence(printer, selected)
        q = QPainter()
        F.require(q.begin(printer), "Printing could not start.")
        try:
            for n, index in enumerate(sequence):
                if n:
                    F.require(printer.newPage(), "The printer stopped before all pages were printed.")
                p = self.doc[index]
                im = image(p, min(3, 4200 / max(p.rect.width, p.rect.height)))
                r = q.viewport()
                z = im.size().scaled(r.size(), Qt.KeepAspectRatio)
                rect = QRect(QPoint(), z)
                rect.moveCenter(r.center())
                q.drawImage(rect, im)
        finally:
            q.end()

    def speak(self):
        if not self.v:
            return
        from PySide6.QtTextToSpeech import QTextToSpeech

        if not hasattr(self, "speaker"):
            self.speaker = (
                QTextToSpeech("sapi", self) if os.name == "nt" else QTextToSpeech(self)
            )
        text = self.doc[self.i].get_text(sort=True)
        F.require(text.strip(), "No text found. Try OCR first.")
        self.speaker.say(text)

    def silence(self):
        if hasattr(self, "speaker"):
            self.speaker.stop()

    def keyPressEvent(self, e):
        if self.v and e.modifiers() & Qt.AltModifier and e.key() in (Qt.Key_Left,Qt.Key_Right):
            R.history(self,e.key()==Qt.Key_Left);e.accept();return
        if e.key() == Qt.Key_Escape and self.v:
            if self.focusmode:
                self.focus()
            else:
                self.settool("select")
                self.view.hits = []
                self.ref.hits = []
                self.ref.viewport().update()
                self.view.selection = None
                self.view.viewport().update()
        else:
            super().keyPressEvent(e)


def report(typ, value, tb):
    traceback.print_exception(typ, value, tb)
    QMessageBox.warning(win, "Filer", L(str(value) or "Unable to complete this action."))


def start(startup):
    global app, win, launches
    app, launches = startup
    win = Window()
    sys.excepthook = report
    win.show()
    sessions.restore(win)
    if sys.argv[1:]:
        win.openpaths(sys.argv[1:])
    launches.window = win
    QTimer.singleShot(300,win,lambda:Lf.recover(win,True))
    import updates
    updates.start()
    app.exec()
