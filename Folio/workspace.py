# SPDX-License-Identifier: AGPL-3.0-or-later
"""Window, tab and workspace preferences shared by the Filer desktop."""

import json, os, heapq, threading, datetime
from functools import partial
from pathlib import Path
from PySide6.QtCore import *
from PySide6.QtGui import *
from PySide6.QtWidgets import *
import desktop as D
import words
from words import tr as L
import sessions

windows = []
mapping = {}


def portable():
    return (D.root / "portable.flag").is_file()


def settings():
    if portable():
        return QSettings(str(D.root / "UserData" / "settings.ini"), QSettings.IniFormat)
    return QSettings("Folio", "FolioDesktop")


def enabled(w, key):
    return w.settings.value(key, "no") == "yes"


def read(w, k, d):
    try:
        obj = json.loads(w.settings.value(k, json.dumps(d)))
        if isinstance(obj, type(d)):
            return obj
    except (ValueError, TypeError):
        pass
    return d


def store(w, k, v):
    w.settings.setValue(k, json.dumps(v, ensure_ascii=False))


def install(w):
    if (D.root / "InstallFiler.exe").exists() and QProcess.startDetached(
        str(D.root / "InstallFiler.exe"), []
    )[0]:
        return
    w.notice(L("Run FilerSetup.exe to install Filer."), True)


def scheme(*_):
    D.themes["System"] = D.themes[
        "Midnight"
        if D.app.styleHints().colorScheme() == Qt.ColorScheme.Dark
        else "Pearl"
    ]
    for w in windows:
        if w.theme == "System":
            D.style(w.theme, w.px, w.custom)
            refresh(w)


def init(w):
    if "System" not in D.themes:
        for title, palette in {
            "Jade": "edf5f1 fbfffd 13352d 45665e c5dbd3 007960 d3f1e8 c8dbd4",
            "Rose": "fff4f6 fffdfd 412334 755365 edd6df a43566 fbe2ed e9d7df",
            "Baltic": "0c1820 142630 e3faff a2c4d0 2d4954 63d8e7 1e404c 051016",
            "Slate": "171819 242528 f5f5f6 bbbcc4 414249 96bbff 323f57 101113",
            "Cocoa": "211c19 302824 fff4e3 d6bfb0 504239 fdb47c 523923 15110f",
            "Iris": "f5f2ff fefeff 291f4d 695d83 e3def6 7045c8 ece4ff dbd7ec",
            "Ink": "000000 0a0a0a ffffff e2e2e2 777777 ffe458 403a1b 141414",
        }.items():
            D.themes[title] = tuple("#" + k for k in palette.split())
        scheme()
        D.app.styleHints().colorSchemeChanged.connect(scheme)
    language = w.settings.value("language", "en")
    if language not in words.languages:
        language = "en"
        w.settings.setValue("language", language)
    words.choose(language)
    mapping.clear()
    mapping.update(read(w, "shortcuts", {}))
    w.navside = False
    w.folder_seq = 0
    w.tray = None
    w.closing = False
    w.scanready = Files(w)
    w.scanready.found.connect(partial(showfiles, w), Qt.QueuedConnection)
    w.foldertimer = QTimer(w)
    w.foldertimer.setInterval(15000)
    w.foldertimer.timeout.connect(lambda: scan(w))


def refresh(w):
    selected=w.zoom.currentData()
    w.zoom.blockSignals(True)
    for i in range(w.zoom.count()):
        raw=w.zoom.itemData(i)
        if raw:w.zoom.setItemText(i,L(raw))
    if w.v:w.zoom.setCurrentText(L(w.view.mode))
    elif selected:w.zoom.setCurrentText(L(selected))
    w.zoom.blockSignals(False)
    w.menus()
    w.rebuild()
    w.visibility()
    if w.v:
        w.panelui()
        w.detailui()
        w.headers()
        for view in [w.view, w.ref]:
            view.viewport().update()


def sync_theme(w):
    for other in windows:
        if w is not other:
            other.theme, other.px, other.custom = w.theme, w.px, w.custom
            refresh(other)


def shown(w):
    if w not in windows:
        windows.append(w)
        tray(w)
    activate_window(w)


def activate_window(w):
    if w not in windows:
        return
    D.win = w
    if getattr(D, "launches", None):
        D.launches.window = w


def restore(w):
    if w.isMinimized():
        w.setWindowState(w.windowState() & ~Qt.WindowMinimized)
    w.show()
    w.raise_()
    w.activateWindow()


def changed(w, e):
    if e.type() == QEvent.ActivationChange and w.isActiveWindow():
        activate_window(w)
    if (
        e.type() == QEvent.WindowStateChange
        and w.isMinimized()
        and getattr(w, "tray", None)
        and w.tray.isVisible()
        and QSystemTrayIcon.isSystemTrayAvailable()
    ):
        QTimer.singleShot(
            0,
            w,
            lambda: (
                w.hide() if w.isMinimized() and w.tray and w.tray.isVisible() else None
            ),
        )


def tray(w):
    if enabled(w, "tray") and QSystemTrayIcon.isSystemTrayAvailable():
        if w.tray is None:
            w.tray = QSystemTrayIcon(w.windowIcon(), w)
            w.tray.activated.connect(
                lambda reason: (
                    restore(w)
                    if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick)
                    else None
                )
            )
            w.windowTitleChanged.connect(w.tray.setToolTip)
        w.tray.setToolTip(w.windowTitle())
        menu = QMenu(w)
        menu.addAction(L("Show Filer"), lambda: restore(w))
        menu.addAction(L("Exit"), lambda: quit_all(w))
        old = w.tray.contextMenu()
        w.tray.setContextMenu(menu)
        w.tray.show()
        if old:
            old.deleteLater()
    elif w.tray:
        if w.isHidden():
            restore(w)
        w.tray.hide()


def quit_all(w):
    if w.isHidden():
        restore(w)
    states = []
    for x in list(windows):
        if x is not w:
            if x.isHidden():
                restore(x)
            x.committyping()
            states.extend(sessions.snapshot(x)[0])
            if not x.close():
                return
    w.exiting = states
    if not w.close():
        w.exiting = []


def remember(w, state):
    if len(windows) <= 1 or w not in windows:
        state[0].extend(getattr(w, "exiting", []))
        sessions.save_session(w, state)


def closed(w):
    w.foldertimer.stop()
    if w.tray:
        w.tray.hide()
    if w in windows:
        windows.remove(w)
    if windows:
        activate_window(windows[-1])
        for k in list(w.files):
            D.F.docs.pop(k, None)
        w.deleteLater()


def open_elsewhere(w, p):
    for other in windows:
        if other is w:
            continue
        for v in other.files.values():
            if v.get("path") == p:
                restore(other)
                other.activate(v)
                return True
    return False


def order(w):
    return [w.tabs.tabData(i) for i in range(w.tabs.count())]


def title(v):
    prefix = ("◆ " if v.get("pinned") else "") + (
        ("[" + v["group"] + "] ") if v.get("group") else ""
    )
    return (prefix + ("• " if v.get("dirty") else "") + v["name"]).replace("&", "&&")


def tidy(w):
    keys = order(w)
    if any(k not in w.files for k in keys):
        return
    ranked = sorted(keys, key=lambda k: not w.files[k].get("pinned"))
    with QSignalBlocker(w.tabs):
        for j, k in enumerate(ranked):
            i = keys.index(k)
            if i != j:
                w.tabs.moveTab(i, j)
                keys.insert(j, keys.pop(i))
            w.tabs.setTabText(j, title(w.files[k]))
    w.headers()


def setgroup(w, v, group):
    v["group"] = group.strip()[:40]
    if v["group"]:
        keys = order(w)
        related = [
            i
            for i, k in enumerate(keys)
            if k != v["id"] and w.files[k].get("group") == v["group"]
        ]
        if related:
            i = keys.index(v["id"])
            with QSignalBlocker(w.tabs):
                w.tabs.moveTab(i, max(related) + int(i > max(related)))
    tidy(w)


def pin(w, v):
    v["pinned"] = not v.get("pinned", False)
    tidy(w)


def batch(w, keys, protect=True):
    for key in keys:
        if key not in w.files or (protect and w.files[key].get("pinned")):
            continue
        w.closefile(order(w).index(key))
        if key in w.files:
            return False
    return True


def rebind_other(w):
    # Mutations update the shared contents, but leave the reference view
    # at its own zoom and scroll position.
    pane = w.ref
    page = w.i if w.follow.isChecked() else pane.page
    mode = pane.mode
    x, y = pane.horizontalScrollBar().value(), pane.verticalScrollBar().value()
    keep = page < len(pane.boxes) and page < len(w.v["dims"])
    old = pane.boxes[page][:] if keep else None
    w.linking = True
    try:
        pane.bind(w.v)
        pane.setzoom(mode)
        pane.go(page)
        if keep:
            box = pane.boxes[page]
            pane.horizontalScrollBar().setValue(x)
            if not w.follow.isChecked():
                if y > old[1]:
                    pane.verticalScrollBar().setValue(
                        round(box[1] + (y - old[1]) * box[3] / max(1, old[3]))
                    )
    finally:
        w.linking = False


def duplicate(w, v=None):
    v = v or w.v
    if v:
        if w.v is not v:
            w.activate(v)
        w.follow.setChecked(False)
        w.compare(v)


def orient(w, value):
    w.settings.setValue("splitDirection", value)
    w.split.setOrientation(Qt.Vertical if value == "Stacked" else Qt.Horizontal)
    w.split.setSizes([w.ratio * 10, (100 - w.ratio) * 10])
    if not w.dual and w.v:
        if len(w.files) == 1:
            duplicate(w)
        else:
            w.compare()
    w.adjustheads()


def split_menu(w, p):
    m = QMenu(w)
    m.addAction(L("Two views of this PDF"), lambda: duplicate(w))
    for t in ("Side by side", "Stacked"):
        m.addAction(L(t), partial(orient, w, t))
    if w.dual:
        m.addAction(L("Close split view"), w.endsplit)
    m.exec(w.splitbtn.mapToGlobal(p))


def tabmenu(w, pt, bar=None):
    bar = bar or w.tabs
    i = bar.tabAt(pt)
    if i < 0:
        return
    key = bar.tabData(i)
    v = w.files[key]
    keys = order(w)
    i = keys.index(key)
    m = QMenu(w)
    m.addAction(L("Unpin tab" if v.get("pinned") else "Pin tab"), lambda: pin(w, v))
    sm = m.addMenu(L("Tab group"))

    def create():
        name, ok = QInputDialog.getText(
            w, L("Tab group"), L("Group name"), text=v.get("group", "")
        )
        if ok:
            setgroup(w, v, name)

    sm.addAction(L("New group…"), create)
    for g in sorted({d.get("group", "") for d in w.files.values()} - {""}):
        sm.addAction(g.replace("&", "&&"), partial(setgroup, w, v, g))
    if v.get("group"):
        sm.addAction(L("Remove from group"), partial(setgroup, w, v, ""))
    m.addSeparator()
    m.addAction(L("Two views of this PDF"), partial(duplicate, w, v))
    if w.v and w.v is not v:
        m.addAction(L("Open beside current PDF"), partial(w.compare, v))
    m.addAction(L("Move to new window"), partial(move, w, key))
    for other in windows:
        if other is not w:
            m.addAction(
                L("Move to") + "  " + other.windowTitle().replace("&", "&&"),
                partial(move, w, key, other),
            )
    m.addSeparator()
    m.addAction(L("Close tab"), partial(w.closefile, i))
    for text, items in [
        ("Close other tabs", [k for k in keys if k != key]),
        ("Close tabs to the right", keys[i + 1 :]),
    ]:
        m.addAction(L(text), partial(batch, w, items)).setEnabled(
            any(not w.files[k].get("pinned") for k in items)
        )
    if v.get("group"):
        m.addAction(
            L("Close group"),
            partial(
                batch,
                w,
                [k for k in keys if w.files[k].get("group") == v["group"]],
                False,
            ),
        )
    m.exec(bar.mapToGlobal(pt))
    m.deleteLater()


def move(w, key, target=None, pt=None):
    if (
        key not in w.files
        or target is w
        or (target is not None and target not in windows)
    ):
        return
    w.committyping()
    v = w.files[key]
    if w.jobs.locked(v):
        w.notice(L("Finish the current task before moving this tab."))
        return
    if target is None:
        target = D.Window()
        target.setWindowState(Qt.WindowNoState)
        pt = pt or w.pos() + QPoint(140, 70)
        screen = QApplication.screenAt(pt) or w.screen()
        area = screen.availableGeometry()
        target.resize(
            min(area.width(), max(740, int(area.width() * 0.65))),
            min(area.height(), max(560, int(area.height() * 0.8))),
        )
        target.move(
            max(area.x(), min(pt.x() - 60, area.right() - target.width())),
            max(area.y(), min(pt.y() - 10, area.bottom() - target.height())),
        )
    target.committyping()
    if w.dual and (w.ref.v is v or w.view.v is v):
        if w.view.v is v and w.ref.v is not v:
            w.activepane(w.ref)
        w.endsplit()
    sessions.remember_position(w)
    with QSignalBlocker(w.tabs):
        w.tabs.removeTab(order(w).index(key))
    w.files.pop(key)
    if w.view.v is v:
        w.view.v = None
        w.view.cache.clear()
        w.view.boxes = []
    if w.v is v:
        w.activate(w.files.get(w.tabs.tabData(w.tabs.currentIndex())))
    else:
        w.headers()
    v["transferring"] = True
    target.activate(v, force=True)
    v.pop("transferring", None)
    tidy(target)
    restore(target)
    return target


class Tabs(QTabBar):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.key = None
        self.setUsesScrollButtons(True)
        self.tabMoved.connect(lambda *_: QTimer.singleShot(0, self, lambda: tidy(w)))

    def mousePressEvent(self, e):
        i = self.tabAt(e.position().toPoint())
        self.key = self.tabData(i) if i >= 0 and e.button() == Qt.LeftButton else None
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.key and not self.rect().adjusted(-42, -32, 42, 32).contains(
            e.position().toPoint()
        ):
            self.setCursor(Qt.DragMoveCursor)
            return
        self.unsetCursor()
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        pt = e.globalPosition().toPoint()
        key = self.key
        self.key = None
        self.unsetCursor()
        super().mouseReleaseEvent(e)
        if key and not self.rect().adjusted(-42, -32, 42, 32).contains(
            self.mapFromGlobal(pt)
        ):
            dest = next(
                (
                    x
                    for x in reversed(windows)
                    if x is not self.w
                    and x.isVisible()
                    and not x.isMinimized()
                    and x.frameGeometry().contains(pt)
                ),
                None,
            )
            QTimer.singleShot(0, self, lambda: move(self.w, key, dest, pt))


def pane_tabs(w, pane, row):
    bar = pane.strip = QTabBar()
    bar.setExpanding(False)
    bar.setDrawBase(False)
    bar.setUsesScrollButtons(True)
    bar.setMinimumWidth(42)
    bar.setElideMode(Qt.ElideMiddle)
    bar.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    bar.setContextMenuPolicy(Qt.CustomContextMenu)
    bar.customContextMenuRequested.connect(lambda pt: tabmenu(w, pt, bar))

    def pick(i):
        v = w.files.get(bar.tabData(i))
        if v:
            w.activepane(pane)
            if pane.v is not v:
                w.activate(v, force=True)
                w.headers()

    bar.tabBarClicked.connect(pick)
    bar.currentChanged.connect(pick)
    row.addWidget(bar, 1)


def refresh_strip(w, pane):
    bar = pane.strip
    with QSignalBlocker(bar):
        while bar.count() > w.tabs.count():
            bar.removeTab(bar.count() - 1)
        for i, key in enumerate(order(w)):
            if key not in w.files:
                continue
            if i >= bar.count():
                bar.addTab("")
            bar.setTabText(i, title(w.files[key]))
            bar.setTabData(i, key)
            bar.setTabToolTip(i, w.tabs.tabToolTip(i))
            if w.files[key] is pane.v:
                bar.setCurrentIndex(i)


def dock(w):
    opt = w.settings.value
    bottom = opt("tabsAt", "Top") == "Bottom"
    top = w.top.layout()
    layout = w.centralWidget().layout()
    if not hasattr(w, "spacer"):
        w.spacer = QWidget()
        top.insertWidget(2, w.spacer, 1)
    w.spacer.setVisible(bottom)
    if bottom:
        layout.addWidget(w.tabs)
    else:
        top.insertWidget(2, w.tabs, 1)
    w.tabs.setShape(QTabBar.RoundedSouth if bottom else QTabBar.RoundedNorth)
    w.split.setOrientation(
        Qt.Vertical
        if opt("splitDirection", "Side by side") == "Stacked"
        else Qt.Horizontal
    )
    for a in (w.view, w.ref):
        a.setLayoutDirection(Qt.LeftToRight)
    w.canvas.setLayoutDirection(Qt.LeftToRight)
    w.work.setLayoutDirection(Qt.LeftToRight)
    for c in (w.panel, w.details, w.left.heading, w.right.heading):
        c.setLayoutDirection(D.app.layoutDirection())
    widgets = [w.split]
    for widget, key, default in [
        (w.panel, "toolsAt", "Left"),
        (w.details, "infoAt", "Right"),
    ]:
        widgets.insert(0 if opt(key, default) == "Left" else len(widgets), widget)
    for j, c in enumerate(widgets):
        if w.canvas.indexOf(c) != j:
            w.canvas.insertWidget(j, c)
        w.canvas.setStretchFactor(j, int(c is w.split))
    place = opt("navAt", "Bottom")
    w.navside = place in ("Left", "Right")
    w.navigator.setLayoutDirection(Qt.LeftToRight)
    w.navigator.layout().setDirection(
        QBoxLayout.TopToBottom if w.navside else QBoxLayout.LeftToRight
    )
    w.navigator.layout().setAlignment(
        Qt.AlignTop | Qt.AlignHCenter if w.navside else Qt.AlignCenter
    )
    if w.navside:
        line = w.work.layout()
        line.removeWidget(w.navigator)
        line.insertWidget(line.indexOf(w.canvas) + int(place == "Right"), w.navigator)
    elif place == "Top":
        layout.insertWidget(1, w.navigator)
    else:
        w.foot.layout().addWidget(w.navigator)
    if w.navside:
        w.zoom.setFixedWidth(
            max(86, w.zoom.fontMetrics().horizontalAdvance(L("Fit width")) + 32)
        )
        w.zoom.setStyleSheet(
            "QComboBox{padding:3px 10px 3px 2px} QComboBox::drop-down{width:10px}"
        )
    else:
        w.zoom.setMaximumWidth(125)
        w.zoom.setMinimumWidth(94)
        w.zoom.setStyleSheet("")
    w.zoom.view().setMinimumWidth(128)
    w.num.setAlignment(Qt.AlignCenter)
    w.total.setAlignment(Qt.AlignCenter)
    w.split.setSizes([w.ratio * 10, (100 - w.ratio) * 10])
    w.applylayout()


def size_panels(w):
    sizes = {w.panel: w.lw, w.details: w.rw}
    width = w.canvas.width() if w.canvas.isVisible() else w.width() - 98
    center = max(
        230, width - (w.lw + 7 if w.side else 0) - (w.rw + 7 if w.inspector else 0)
    )
    w.canvas.setSizes([sizes.get(w.canvas.widget(i), center) for i in range(3)])


def responsive(w):
    if not hasattr(w, "findtools"):
        return
    compact = w.width() < 910 and w.v is not None
    w.findtools.setVisible(not compact)
    w.findtools.setFixedWidth(max(168, min(320 if not w.v else 258, w.width() // 5)))
    w.docbuttons[1].setVisible(compact)
    if w.v:
        w.printbtn.setVisible(w.width() > 740)


def tip(s):
    if not isinstance(s, str):
        return s
    parts = s.rsplit("  ", 1)
    if len(parts) == 2 and ("+" in parts[1] or parts[1].startswith("F")):
        default = parts[1].strip()
        value = mapping.get("@" + default, default)
        return L(parts[0].strip()) + ("   " + value if value else "")
    return L(s)


def button_tip(b, raw):
    b.setProperty("tipSource", raw)
    text = tip(raw)
    b.setAccessibleName(text)
    # File and folder buttons still expose their full, possibly elided path.
    if not b.text().strip() or b.objectName() in ("recent", "pinnedFolder"):
        b.setToolTip(text)
    else:
        b.setToolTip("")


def bind(w, t, a, key):
    name = "@" + key if key else t
    if any(entry[0] == t for entry in w.commands.values()):
        return
    w.commands[name] = (t, key or "", a)
    seq = mapping.get(name, key)
    if seq:
        a.setShortcut(QKeySequence(seq))
        w.addAction(a)
        w.accelerators.append(a)


class Search(QLineEdit):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.setClearButtonEnabled(True)
        self.setMinimumHeight(31)
        self.m = QStandardItemModel(self)
        self.suggest = QCompleter(self.m, self)
        self.suggest.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
        self.suggest.setMaxVisibleItems(9)
        self.suggest.setWidget(self)
        self.suggest.activated[QModelIndex].connect(self.run)
        self.textEdited.connect(self.fill)
        self.returnPressed.connect(self.enter)
        self.addAction(D.icon("Search"), QLineEdit.LeadingPosition).triggered.connect(
            w.toolbox
        )

    def fill(self, s):
        self.m.clear()
        if not s.strip():
            self.suggest.popup().hide()
            return
        terms = s.casefold().split()
        aliases = {
            "Export as…": "word docx office excel powerpoint image jpg png convert png",
            "Combine files": "merge join",
            "Scan and OCR": "recognize searchable",
            "Appearance and preferences…": "theme color dark",
            "Workspace…": "language tabs layout tray dock",
            "Two views of this PDF": "duplicate split",
        }
        matches = []
        for name, (t, default, a) in {**self.w.commands,**self.w.advanced}.items():
            if not a.isEnabled():
                continue
            caption = L(t)
            description = " ".join(
                [caption, t, aliases.get(t, ""), a.shortcut().toString()]
            ).casefold()
            if all(x in description for x in terms):
                matches.append(
                    (not caption.casefold().startswith(terms[0]), caption, name, a)
                )
        for _, t, key, a in sorted(matches, key=lambda row: row[:2]):
            item = QStandardItem(a.icon(), t + "   " + a.shortcut().toString())
            item.setData(key, Qt.UserRole)
            self.m.appendRow(item)
        if self.m.rowCount():
            self.suggest.setCompletionPrefix("")
            self.suggest.complete(
                QRect(0, self.height(), min(340, self.w.width() - 16), 2)
            )
            self.suggest.popup().setCurrentIndex(
                self.suggest.completionModel().index(0, 0)
            )
        else:
            self.suggest.popup().hide()

    def enter(self):
        if self.text().strip() and self.m.rowCount():
            self.run(self.m.index(0, 0))

    def run(self, idx):
        if not self.text().strip():
            return
        key = idx.data(Qt.UserRole)
        cmds={**self.w.commands,**self.w.advanced}
        if key not in cmds:
            return
        a = cmds[key][2]
        self.clear()
        self.suggest.popup().hide()
        self.clearFocus()
        QTimer.singleShot(0, self, a.trigger)


def update_tips(w):
    for b in w.findChildren(QPushButton):
        raw = b.property("tipSource")
        if raw:
            button_tip(b, raw)
    w.findtools.setPlaceholderText(tip("Find a tool   Ctrl+K"))
    w.findtools.setAccessibleName(L("Find a tool"))
    w.follow.setText(L("Sync"))
    if w.msg.property("msgSource"):
        w.msg.setText(L(w.msg.property("msgSource")))


def workmenu(w, item):
    m = w.popup.addMenu(L("Workspace"))
    item(m, "Workspace…", lambda: panel(w), "Ctrl+Alt+,")
    item(m, "Keyboard shortcuts…", lambda: shortcuts(w), "Ctrl+/")
    item(m, "Right-click menu…", lambda: choose(w, "contextItems"))
    item(m, "Favorite tools…", lambda: choose(w, "favorites"))
    item(m, "Pin folder…", lambda: addfolder(w))
    m.addSeparator()
    item(m, "Two views of this PDF", lambda: duplicate(w), "Ctrl+Shift+2")
    item(m, "Side by side", partial(orient, w, "Side by side"))
    item(m, "Stacked", partial(orient, w, "Stacked"))
    item(
        m,
        "Move to new window",
        lambda: move(w, w.v["id"]) if w.v else None,
        "Ctrl+Shift+N",
    )
    item(m, "Pin tab", lambda: pin(w, w.v) if w.v else None)
    item(
        m,
        "Close other tabs",
        lambda: (
            batch(w, [k for k in order(w) if w.files[k] is not w.v]) if w.v else None
        ),
    )
    item(
        m,
        "Close tabs to the right",
        lambda: batch(w, order(w)[w.tabs.currentIndex() + 1 :]),
    )
    w.workspace_doc_actions = m.actions()[6:]
    for a in w.workspace_doc_actions:
        a.setEnabled(bool(w.v))
    update_tips(w)


def dialog(w, title):
    d = QDialog(w)
    d.setWindowTitle(L(title))
    content, layout = D.box(d, pad=16, gap=10)
    layout.addWidget(D.label(title, "title"))
    return d, layout


def footer(d, layout, reset=None, accept=None):
    row, r = D.box(row=True)
    if reset:
        r.addWidget(D.btn("Reset", None, reset))
    r.addStretch()
    r.addWidget(D.btn("Cancel", None, d.reject))
    r.addWidget(D.btn("Apply", "Check", accept or d.accept, "primary"))
    layout.addWidget(row)


def shortcuts(w):
    d, l = dialog(w, "Keyboard shortcuts")
    search = QLineEdit()
    search.setPlaceholderText(L("Find a tool"))
    l.addWidget(search)
    table = QTableWidget(0, 2)
    l.addWidget(table, 1)
    table.setHorizontalHeaderLabels([L("Command"), L("Shortcut")])
    table.verticalHeader().hide()
    table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    table.setColumnWidth(1, 196)
    edits = {}
    for name, (t, default, a) in w.commands.items():
        i = table.rowCount()
        table.insertRow(i)
        table.setRowHeight(i, 40)
        cell = QTableWidgetItem(L(t))
        cell.setFlags(Qt.ItemIsEnabled)
        table.setItem(i, 0, cell)
        ed = QKeySequenceEdit(QKeySequence(mapping.get(name, default)))
        ed.setMaximumSequenceLength(1)
        ed.setClearButtonEnabled(True)
        ed.setEnabled(default != "Alt+F4")
        table.setCellWidget(i, 1, ed)
        edits[name] = ed

    def filter_rows(s):
        for i, (name, ed) in enumerate(edits.items()):
            table.setRowHidden(
                i,
                s.lower()
                not in (
                    table.item(i, 0).text() + " " + ed.keySequence().toString()
                ).lower(),
            )

    search.textChanged.connect(filter_rows)

    def reset():
        for name, ed in edits.items():
            ed.setKeySequence(QKeySequence(w.commands[name][1]))

    error = D.label("", "muted")
    error.setWordWrap(True)
    l.addWidget(error)

    def apply():
        used = {"Alt+M": L("Menu"), "Esc": L("Cancel")}
        new = {}
        for name, ed in edits.items():
            value = ed.keySequence().toString()
            if value:
                if value in used:
                    error.setText(
                        f"{value}   ·   {used[value]}   /   {L(w.commands[name][0])}"
                    )
                    ed.setFocus()
                    return
                if len(value) == 1:
                    error.setText(L("Use a modifier key or a function key."))
                    ed.setFocus()
                    return
                used[value] = L(w.commands[name][0])
            if value != w.commands[name][1]:
                new[name] = value
        mapping.clear()
        mapping.update(new)
        store(w, "shortcuts", new)
        d.accept()

    footer(d, l, reset, apply)
    d.resize(530, min(640, w.height() - 38))
    if d.exec():
        for x in windows or [w]:
            x.menus()
            x.buildbar()
            update_tips(x)
    d.deleteLater()


default_context = [
    "copy",
    "copyall",
    "select",
    "text",
    "note",
    "highlight",
    "stamp",
    "rotate",
    "resize",
    "print",
]
extras = {
    "copy": ("Copy", "Copy selection"),
    "copyall": ("Files", "Copy page text"),
    "print": ("Printer", "Print"),
}


def catalogue(which):
    return {
        **D.actions,
        **(
            extras
            if which == "contextItems"
            else {"group:" + g: ("Blocks", g) for g in D.groups}
        ),
    }


def selected(w, which):
    allkeys = catalogue(which)
    return [
        k
        for k in read(w, which, default_context if which == "contextItems" else [])
        if k in allkeys
    ]


def choose(w, which):
    ctx = which == "contextItems"
    catalog = catalogue(which)
    d, l = dialog(w, "Right-click menu" if ctx else "Favorite tools")
    hint = D.label("Check to pin a tool. Drag rows to change the order.", "muted")
    hint.setWordWrap(True)
    l.addWidget(hint)
    ls = QListWidget()
    ls.setDefaultDropAction(Qt.MoveAction)
    ls.setDragDropMode(QAbstractItemView.InternalMove)
    l.addWidget(ls, 1)

    def populate(keys):
        ls.clear()
        for key in keys + [
            k
            for k in sorted(catalog, key=lambda k: not k.startswith("group:"))
            if k not in keys
        ]:
            ic, text = catalog[key]
            item = QListWidgetItem(
                D.icon(ic),
                L(text)
                + ("    ·    " + L("Group") if key.startswith("group:") else ""),
            )
            item.setData(Qt.UserRole, key)
            item.setCheckState(Qt.Checked if key in keys else Qt.Unchecked)
            item.setFlags(
                (item.flags() | Qt.ItemIsUserCheckable) & ~Qt.ItemIsDropEnabled
            )
            ls.addItem(item)

    populate(selected(w, which))
    footer(d, l, lambda: populate(default_context if ctx else []))
    d.resize(410, min(w.height() - 35, 590))
    if d.exec():
        keys = [
            ls.item(i).data(Qt.UserRole)
            for i in range(ls.count())
            if ls.item(i).checkState() == Qt.Checked
        ]
        store(w, which, keys)
        if not ctx:
            for x in windows or [w]:
                x.homepage()
    d.deleteLater()


def context(w, m):
    cat = catalogue("contextItems")
    for k in selected(w, "contextItems"):
        ic, t = cat[k]
        act = m.addAction(D.icon(ic), L(t), partial(w.command, k))
        if k == "copy":
            act.setEnabled(bool(w.view.chosen and (w.view.selection or w.view.multimark)))
        if k in ("undo","redo"):
            act.setEnabled(bool(w.v and w.v[k]))
    m.addSeparator()
    m.addAction(
        D.icon("SlidersHorizontal"),
        L("Right-click menu…"),
        lambda: choose(w, "contextItems"),
    )


families = {
    "read": ["select", "selecttext", "hand"],
    "draw": ["pen", "marker", "eraser"],
    "mark": ["highlight", "underline", "strikeout"],
    "shapes": ["rectangle", "ellipse", "triangle", "line", "arrow"],
    "insert": ["image", "stamp", "sign"],
    "type": ["text", "replace", "moveobject"],
    "scan": ["ocr", "scanner"],
}


def slots(w):
    w.clusters = {}
    if not enabled(w, "groupTools"):
        return w.quickkeys()
    keys = []
    seen = set()
    for k in w.quickkeys():
        group = next((n for n, f in families.items() if k in f), None)
        if not group:
            keys.append(k)
            continue
        if group in seen:
            continue
        seen.add(group)
        choice = w.settings.value("last/" + group, k)
        if choice not in families[group]:
            choice = k
        w.clusters[choice] = group
        keys.append(choice)
    return keys


def submenu(w, k, b):
    if k not in w.clusters:
        return
    group = w.clusters[k]
    m = QMenu(b)

    def use(choice):
        w.settings.setValue("last/" + group, choice)
        QTimer.singleShot(0, w, w.buildbar)
        w.command(choice)

    for choice in families[group]:
        ic, name = D.actions[choice]
        m.addAction(D.icon(ic), L(name), partial(use, choice))
    b.setMenu(m)
    b.setPopupMode(QToolButton.MenuButtonPopup)
    b.setStyleSheet(
        "QToolButton{padding:0 7px 0 0}QToolButton::menu-button{width:10px;border:none}QToolButton::menu-arrow{width:7px;height:7px}"
    )
    b.setContextMenuPolicy(Qt.CustomContextMenu)
    b.customContextMenuRequested.connect(lambda pt: m.exec(b.mapToGlobal(pt)))


class Files(QObject):
    found = Signal(int, str, object)


def addfolder(w):
    p = QFileDialog.getExistingDirectory(w, L("Pin folder"))
    if p:
        p = str(Path(p).absolute())
        paths = read(w, "folders", [])
        store(w, "folders", [p] + [x for x in paths if Path(x) != Path(p)])
        w.activate(None)


def removefolder(w, p):
    store(w, "folders", [x for x in read(w, "folders", []) if x != p])
    w.homepage()


def scan(w):
    if w.v or not w.isVisible() or w.scanning or not w.folderblocks:
        return
    seq = w.folder_seq
    paths = list(w.folderblocks)
    signal = w.scanready.found
    w.scanning = True

    def worker():
        for p in paths:

            def files():
                with os.scandir(p) as entries:
                    for e in entries:
                        if not e.name.lower().endswith(".pdf"):
                            continue
                        try:
                            if e.is_file(follow_symlinks=False):
                                data = e.stat(follow_symlinks=False)
                                yield data.st_mtime, e.path, data.st_size
                        except OSError:
                            continue

            try:
                result = heapq.nlargest(8, files())
            except OSError:
                result = None
            try:
                signal.emit(seq, p, result)
            except RuntimeError:
                return

    threading.Thread(target=worker, daemon=True).start()


def showfiles(w, seq, p, files):
    if seq != w.folder_seq or p not in w.folderblocks:
        return
    if p == list(w.folderblocks)[-1]:
        w.scanning = False
    if p in w.lastfiles and files == w.lastfiles[p]:
        return
    w.lastfiles[p] = files
    rows = w.folderblocks[p]
    w.clear(rows)
    if not files:
        rows.addWidget(
            D.label("Folder unavailable" if files is None else "No PDF files", "muted")
        )
    for seconds, path, size in files or []:
        try:
            stamp = (
                datetime.datetime.fromtimestamp(seconds).strftime("%d %b %Y   %H:%M")
                if seconds > 0
                else "—"
            )
        except (OverflowError, ValueError, OSError):
            stamp = "—"
        row, r = D.box(row=True, pad=0)
        text = QFontMetrics(D.app.font()).elidedText(
            Path(path).name, Qt.ElideMiddle, max(210, min(550, w.width() - 445))
        )
        b = D.btn(
            text.replace("&", "&&"),
            "FileText",
            partial(w.openpaths, [path]),
            "recent",
            path,
        )
        b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        r.addWidget(b, 1)
        r.addWidget(
            D.label(
                f"{size / 1048576:.1f} MB"
                if size >= 1048576
                else f"{max(1, round(size / 1024))} KB",
                "muted",
            )
        )
        r.addSpacing(12)
        r.addWidget(D.label(stamp, "muted"))
        rows.addWidget(row)


def home(w, l):
    w.foldertimer.stop()
    w.folder_seq += 1
    w.folderblocks = {}
    w.scanning = False
    w.lastfiles = {}
    row, r = D.box(row=True, gap=5)
    row.setObjectName("base")
    r.addWidget(D.label("Favorites", "panelTitle"))
    r.addStretch()
    r.addWidget(D.btn("Favorite tools…", "Pin", lambda: choose(w, "favorites")))
    r.addWidget(D.btn("Pin folder…", "FolderOpen", lambda: addfolder(w)))
    l.addWidget(row)
    keys = selected(w, "favorites")
    if keys:
        grid = QGridLayout()
        l.addLayout(grid)
        cat = catalogue("favorites")
        for i, k in enumerate(keys):
            ic, t = cat[k]
            if k.startswith("group:"):
                b = D.btn(t, ic, lambda: None, "tile")
                m = QMenu(b)
                for key, image, caption in D.groups[k[6:]]:
                    m.addAction(D.icon(image), L(caption), partial(w.command, key))
                b.setMenu(m)
            else:
                b = D.btn(t, ic, partial(w.command, k), "tile")
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            grid.addWidget(b, i // 3, i % 3)
        for j in range(3):
            grid.setColumnStretch(j, 1)
    else:
        hint = D.label("Pin tools or a folder to see its newest PDFs here.", "muted")
        hint.setWordWrap(True)
        l.addWidget(hint)
    for p in read(w, "folders", []):
        row, r = D.box(row=True, gap=4)
        row.setObjectName("base")
        folder = D.btn(
            (Path(p).name or p).replace("&", "&&"),
            "FolderOpen",
            lambda p=p: QDesktopServices.openUrl(QUrl.fromLocalFile(p)),
            "pinnedFolder",
            p,
        )
        folder.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        r.addWidget(folder)
        r.addStretch()
        r.addWidget(D.btn("", "RefreshCw", lambda: scan(w), "", "Refresh"))
        r.addWidget(
            D.btn("", "PinOff", partial(removefolder, w, p), "", "Unpin folder")
        )
        l.addWidget(row)
        body, rows = D.box(gap=0, pad=3)
        l.addWidget(body)
        rows.addWidget(D.label("Loading…", "muted"))
        w.folderblocks[p] = rows
    if w.folderblocks:
        w.foldertimer.start()
        QTimer.singleShot(0, w, lambda: scan(w))


def panel(w):
    d, l = dialog(w, "Workspace")
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    body, r = D.box(gap=9, pad=5)
    scroll.setWidget(body)
    l.addWidget(scroll, 1)
    form = QFormLayout()
    form.setVerticalSpacing(8)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    r.addLayout(form)
    fields = {}
    for key, label, choices in [
        ("language", "Language", words.languages),
        ("tabsAt", "Tab bar", ["Top", "Bottom"]),
        ("splitDirection", "Split view", ["Side by side", "Stacked"]),
        ("toolsAt", "Tools and pages", ["Left", "Right"]),
        ("infoAt", "Document details", ["Right", "Left"]),
        ("navAt", "Page and zoom", ["Bottom", "Top", "Left", "Right"]),
    ]:
        box = QComboBox()
        fields[key] = box
        box.setObjectName(key)
        for choice in choices:
            box.addItem(
                choices[choice] if isinstance(choices, dict) else L(choice), choice
            )
        box.setCurrentIndex(
            max(0, box.findData(w.settings.value(key, next(iter(choices)))))
        )
        form.addRow(L(label), box)
    for key, label in [
        ("groupTools", "Group related tools"),
        ("tray", "Minimize to system tray"),
    ]:
        check = QCheckBox(L(label))
        check.setObjectName(key)
        check.setChecked(enabled(w, key))
        fields[key] = check
        r.addWidget(check)
        if key == "tray" and not QSystemTrayIcon.isSystemTrayAvailable():
            check.setEnabled(False)
    for label, ic, fn in [
        ("Keyboard shortcuts…", "Keyboard", lambda: shortcuts(w)),
        ("Right-click menu…", "MousePointer2", lambda: choose(w, "contextItems")),
        ("Favorite tools…", "Pin", lambda: choose(w, "favorites")),
    ]:
        r.addWidget(D.btn(label, ic, fn, "tile"))
    r.addStretch()

    def reset():
        for k, box in fields.items():
            if isinstance(box, QCheckBox):
                box.setChecked(False)
            else:
                box.setCurrentIndex(0)

    footer(d, l, reset)
    d.resize(460, min(635, w.height() - 30))
    if d.exec():
        for k, box in fields.items():
            val = (
                ("yes" if box.isChecked() else "no")
                if isinstance(box, QCheckBox)
                else box.currentData()
            )
            w.settings.setValue(k, val)
        w.settings.sync()
        words.choose(fields["language"].currentData())
        for x in windows or [w]:
            dock(x)
            refresh(x)
            tray(x)
            x.edit_title.setText(L("Edit PDF"))
            x.responsive()
    d.deleteLater()
