# SPDX-License-Identifier: AGPL-3.0-or-later
"""Native tools, previews and cancellable, process-isolated operations."""

import json, sys, os, io, re, base64, traceback
from pathlib import Path
from functools import partial
from PySide6.QtCore import *
from PySide6.QtGui import *
from PySide6.QtWidgets import *
import desktop as D
import folio as F
from folio import f, require
import tasks as T
import workspace as W
import governance as policy
from words import tr as L

GROUPS = {
    "reading": "Reading and search",
    "manuscript": "Text, images and tables",
    "scanplus": "Scan and OCR",
    "review": "Comments and markup",
    "assemble": "Organize and assemble",
    "formsplus": "Forms and signatures",
    "inspectpdf": "Privacy and checks",
    "formats": "Convert and extract",
    "press": "Print and accessibility",
    "flows": "Workflows and recovery",
    "services": "Connected tools",
}
ICONS = dict(
    zip(
        GROUPS,
        [
            "BookOpen",
            "FilePen",
            "ScanText",
            "MessagesSquare",
            "LayoutGrid",
            "FormInput",
            "Lock",
            "FileOutput",
            "Printer",
            "Layers",
            "FolderOpen",
        ],
    )
)


def init(w):
    if not getattr(T, "ready", False):
        T.load()
        import reading, lifeline, services, author

        for mod in (reading, lifeline, services, author):
            mod.register()
        T.ready = True
    import lifeline

    lifeline.init(w)


def wire(w):
    w.advanced = {}
    m = w.popup.addMenu(L("All tools"))
    a = m.addAction(D.icon("Blocks"), L("Browse tools…"))
    a.triggered.connect(lambda: browser(w))
    W.bind(w, "Browse tools…", a, "Ctrl+Shift+K")
    m.addSeparator()
    for group, title in GROUPS.items():
        sub = m.addMenu(D.icon(ICONS[group]), L(title))
        for k, spec in T.CAT.items():
            if spec["group"] != group:
                continue
            action = sub.addAction(L(spec["title"] + "…"))
            action.triggered.connect(lambda _, k=k: launch(w, k))
            w.advanced["studio/" + k] = (spec["title"] + "…", "", action)
            if W.mapping.get("studio/" + k):
                action.setShortcut(QKeySequence(W.mapping["studio/" + k]))
                w.addAction(action)
                w.accelerators.append(action)


def dialog(w, title, width=620, height=620):
    d = QDialog(w)
    d.setWindowTitle(L(title))
    _, l = D.box(d, pad=16, gap=10)
    rect = w.screen().availableGeometry()
    d.resize(min(width, rect.width() - 26), min(height, rect.height() - 58))
    return d, l


def hint(l, t):
    if t:
        h = D.label(t, "muted")
        h.setWordWrap(True)
        l.addWidget(h)


def buttons(l, d, text="Continue", ok=None):
    row, r = D.box(row=True)
    r.addStretch()
    r.addWidget(D.btn("Cancel" if text else "Close", None, d.reject))
    if text:
        b = D.btn(text, "Check", ok or d.accept, "primary")
        b.setDefault(True)
        r.addWidget(b)
    l.addWidget(row)
    return r


def browser(w):
    d, l = dialog(w, "All tools", 790, 665)
    l.addWidget(D.label("All tools", "title"))
    search = QLineEdit()
    search.setPlaceholderText(L("Find a task, such as OCR, booklet, or bookmark"))
    search.setClearButtonEnabled(True)
    l.addWidget(search)
    splitter = QSplitter()
    l.addWidget(splitter, 1)
    categories = QListWidget()
    categories.addItems([L(t) for t in ["All categories", *GROUPS.values()]])
    splitter.addWidget(categories)
    pane, r = D.box()
    splitter.addWidget(pane)
    splitter.setSizes([245, 485])
    tools = QListWidget()
    tools.setObjectName("ToolsCatalog")
    r.addWidget(tools, 1)
    caption = D.label("", "muted")
    caption.setWordWrap(True)
    caption.setMinimumHeight(48)
    r.addWidget(caption)

    def fill(*_):
        tools.clear()
        area = categories.currentRow()
        for k, s in T.CAT.items():
            g = s["group"]
            if g not in GROUPS:
                continue
            if area > 0 and list(GROUPS)[area - 1] != g:
                continue
            corpus = " ".join(
                [
                    s["title"],
                    L(s["title"]),
                    k,
                    s["help"],
                    L(s["help"]),
                    GROUPS[g],
                    L(GROUPS[g]),
                ]
            ).casefold()
            if not all(t in corpus for t in search.text().casefold().split()):
                continue
            item = QListWidgetItem(D.icon(ICONS[g]), L(s["title"]))
            item.setData(Qt.UserRole, k)
            item.setSizeHint(QSize(0, 35))
            item.setData(Qt.AccessibleDescriptionRole, L(s["help"]))
            tools.addItem(item)
        tools.setCurrentRow(0)

    def detail():
        x = tools.currentItem()
        caption.setText(
            (
                L(T.CAT[x.data(Qt.UserRole)]["help"])
                or L(GROUPS[T.CAT[x.data(Qt.UserRole)]["group"]])
            )
            if x
            else L("No matching tools")
        )

    tools.currentRowChanged.connect(detail)

    def choose(*_):
        if tools.currentItem():
            d.accept()

    categories.currentRowChanged.connect(fill)
    search.textChanged.connect(fill)
    tools.itemActivated.connect(choose)
    search.returnPressed.connect(choose)
    buttons(l, d, "Open tool", choose)
    categories.setCurrentRow(0)
    search.setFocus()
    if d.exec():
        k = tools.currentItem().data(Qt.UserRole)
        d.deleteLater()
        return launch(w, k)
    d.deleteLater()


class Area(QLabel):
    def __init__(self, p, initial=None):
        super().__init__()
        self.page = p
        self.scale = min(540 / p.rect.width, 480 / p.rect.height)
        img = D.image(p, self.scale)
        self.setPixmap(QPixmap.fromImage(img))
        self.setFixedSize(img.size())
        self.setCursor(Qt.CrossCursor)
        self.start = None
        self.value = initial

    def mousePressEvent(self, e):
        self.start = e.position()
        if self.value:
            a,b,c,d = [v*self.scale for v in self.value]
            for x,u in ((a,c),(c,a)):
                for y,v in ((b,d),(d,b)):
                    if abs(x-self.start.x())<=8 and abs(y-self.start.y())<=8:
                        self.start = QPointF(u,v)
                        return
        self.value = None
        self.update()

    def mouseMoveEvent(self, e):
        if self.start is None:
            return
        r = (
            QRectF(self.start, e.position())
            .normalized()
            .intersected(QRectF(self.rect()))
        )
        self.value = (
            [
                round(c / self.scale, 2)
                for c in (r.left(), r.top(), r.right(), r.bottom())
            ]
            if r.width() > 2 and r.height() > 2
            else None
        )
        self.update()

    def mouseReleaseEvent(self, e):
        self.mouseMoveEvent(e)
        self.start = None

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.value:
            a, b, c, d = [x * self.scale for x in self.value]
            p = QPainter(self)
            p.setPen(QPen(QColor(D.accent), 2))
            p.setBrush(QColor("#334585ff"))
            p.drawRect(QRectF(a, b, c - a, d - b))
            p.setBrush(QColor("white"))
            for x in (a,c):
                for y in (b,d):
                    p.drawEllipse(QPointF(x,y),4,4)
            p.end()


def selectarea(w, old=None):
    d, l = dialog(w, "Choose area", 620, 680)
    hint(l, "Drag a rectangle, then adjust its corner handles. Coordinates are in points.")
    a = Area(w.doc[w.i], old)
    l.addWidget(a, 1, Qt.AlignCenter)
    buttons(l, d, "Use selection")
    ok = d.exec()
    val = a.value
    d.deleteLater()
    return val if ok else old


def caption(k):
    return {
        "i": "Page",
        "pages": "Pages",
        "area": "Page area",
        "paths": "Source files",
        "path": "Input file",
        "dpi": "Resolution (dpi)",
        "dest": "Output folder",
        "url": "URL",
        "cert": "Certificate",
        "text": "Text",
        "expr": "Expression",
        "csv": "Data file",
        "icc": "ICC profile",
    }.get(k, k.replace("_", " ").capitalize())


def field(w, s, values):
    pair, _, val = s.partition("=")
    k, _, title = pair.partition(":")
    val = values.get(k, val)
    lab = L(title or caption(k))
    if k == "area":
        r = w.view.selection
        member = [val or (list(r[1]) if r and r[0] == w.i else None)]
        q = D.btn("Select on page…", "Crop", lambda: None, "tile")

        def pick():
            member[0] = selectarea(w, member[0])
            update()

        def update():
            q.setText(
                L("Select on page…")
                if not member[0]
                else "  ·  ".join(f"{i:.0f}" for i in member[0])
            )

        q.clicked.connect(pick)
        update()
        return k, lab, q, lambda: member[0]
    if isinstance(val, bool) or val in ("yes", "no"):
        q = QCheckBox(lab)
        q.setChecked(val in ("yes", True))
        return k, "", q, q.isChecked
    if val in ("@file", "@files", "@folder", "@save"):
        q, r = D.box(row=True)
        e = QLineEdit()
        r.addWidget(e, 1)

        def pick():
            if val == "@files":
                z = "\n".join(QFileDialog.getOpenFileNames(w, lab)[0])
            elif val == "@folder":
                z = QFileDialog.getExistingDirectory(w, lab)
            elif val == "@save":
                z = QFileDialog.getSaveFileName(w, lab)[0]
            else:
                z = QFileDialog.getOpenFileName(w, lab)[0]
            if z:
                e.setText(z)

        r.addWidget(D.btn("", "FolderOpen", pick, "", "Browse"))
        return (
            k,
            lab,
            q,
            (lambda: e.text().splitlines())
            if val == "@files"
            else (lambda: e.text().strip().strip('"')),
        )
    if isinstance(val, str) and "|" in val and not val.startswith("~"):
        q = QComboBox()
        for raw in val.split("|"):
            q.addItem(L(raw), raw)
        return k, lab, q, q.currentData
    if isinstance(val, str) and val.startswith("~"):
        q = QPlainTextEdit()
        q.setPlainText(val[1:])
        q.setMinimumHeight(103)
        q.setMaximumHeight(190)
        return k, lab, q, q.toPlainText
    if isinstance(val, str) and val.startswith("#") and len(val) == 7:
        q = QLineEdit(val)
        a = q.addAction(D.icon("Palette"), QLineEdit.TrailingPosition)

        def color():
            c = QColorDialog.getColor(QColor(q.text()), w)
            if c.isValid():
                q.setText(c.name())

        a.triggered.connect(color)
        return k, lab, q, q.text
    if isinstance(val, str) and re.fullmatch(r"-?\d+(\.\d+)?", val):
        q = QDoubleSpinBox() if "." in val else QSpinBox()
        q.setRange(-1000000, 1000000)
        q.setValue(float(val) if "." in val else int(val))
        return k, lab, q, q.value
    if val == "@page":
        val = str(w.i + 1)
    q = QLineEdit(str(val))
    if "password" in k or k in ("pin", "token", "secret"):
        q.setEchoMode(QLineEdit.Password)
    if k == "pages":
        q.setLayoutDirection(Qt.LeftToRight)
        q.setPlaceholderText(L("All pages, odd, even, or 1-3,5,8-9"))
    if k == "find" and not val and w.v:
        q.setText(w.view.chosen.strip()[:500])
    return k, lab, q, q.text


def options(w, title, spec, help="", values=None):
    if not spec:
        return {}
    d, l = dialog(
        w,
        title,
        564,
        min(715, 205 + sum(120 if "=~" in t else 48 for t in spec.split(";"))),
    )
    h = D.label(title, "panelTitle")
    l.addWidget(h)
    hint(l, help)
    if help and L(help) != help:
        original = D.btn(
            "Full instructions in English", None, lambda: showtext(d, title, help)
        )
        l.addWidget(original)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    l.addWidget(scroll, 1)
    box = QWidget()
    scroll.setWidget(box)
    form = QFormLayout(box)
    form.setRowWrapPolicy(QFormLayout.WrapLongRows)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    reads = {}
    for s in spec.split(";"):
        if not s:
            continue
        k, lab, q, read = field(w, s, values or {})
        q.setObjectName(k)
        reads[k] = read
        if lab:
            label = QLabel(lab)
            label.setWordWrap(True)
            label.setMaximumWidth(255)
            label.setBuddy(q)
            label.setTextFormat(Qt.PlainText)
            q.setAccessibleName(lab)
            form.addRow(label, q)
        else:
            form.addRow(q)

    def condition(control, name, predicate):
        if name not in reads or control not in reads:
            return
        source = box.findChild(QWidget, control)
        target = box.findChild(QWidget, name)

        def update(*_):
            visible = predicate(reads[control]())
            form.setRowVisible(target, visible)
            if not visible:
                if isinstance(target, QLineEdit) and name in (
                    "password",
                    "thumbprint",
                    "secret",
                    "timestamp_url",
                    "client_id",
                ):
                    target.clear()
                elif isinstance(target, QCheckBox):
                    target.setChecked(False)

        if isinstance(source, QComboBox):
            source.currentIndexChanged.connect(update)
        elif isinstance(source, QLineEdit):
            source.textChanged.connect(update)
        update()

    if "thumbprint" in reads and "cert" in reads:
        condition("source", "thumbprint", lambda s: s.startswith("Windows"))
        condition("source", "cert", lambda s: s == "PFX file")
        condition("source", "profile", lambda s: s == "Registered profile")
        condition("source", "password", lambda s: not s.startswith("Windows"))
    if "timestamp_url" in reads and "action" in reads:
        condition("action", "timestamp_url", lambda s: s == "Timestamp document")
        condition("action", "online_evidence", lambda s: s != "Inspect evidence")
    if "payment_csv" in reads:
        condition("mode", "payment_csv", lambda s: s == "Compare payment records")
        for k in ("source", "number"):
            condition("mode", k, lambda s: s == "Collect PDF comments")
    if "postscript_preset" in reads:
        condition("format", "postscript_preset", lambda s: s == "PostScript")
        condition("format", "definition", lambda s: s in ("PDF/A-2b", "PDF/X-3"))
        for k in ("title", "language"):
            condition("format", k, lambda s: s == "PDF/UA-1 reading copy")
    if "palette" in reads:
        condition("theme", "palette", lambda t: t == "PowerPoint palette")
        condition(
            "style",
            "open_design",
            lambda t: t in ("Presentation", "Illustrated presentation"),
        )
    if "client_id" in reads and "provider" in reads:
        condition("token", "client_id", lambda s: not s.strip())

        def refresh_secret(*_):
            secret = box.findChild(QLineEdit, "secret")
            shown = (
                not reads["token"]().strip() and reads["provider"]() == "Google Drive"
            )
            if not shown:
                secret.clear()
            form.setRowVisible(secret, shown)

        box.findChild(QLineEdit, "token").textChanged.connect(refresh_secret)
        box.findChild(QComboBox, "provider").currentIndexChanged.connect(refresh_secret)
        refresh_secret()
    if "shift_following" in reads and "replacement" in reads and "area" in reads:
        editor = box.findChild(QPlainTextEdit, "replacement")
        picker = box.findChild(QPushButton, "area")

        def read_original():
            selected = reads["area"]()
            if not selected:
                return
            page = w.doc[w.i]
            region = f.Rect(selected) * page.derotation_matrix
            initial = page.get_text(clip=region, sort=True).strip()
            if not initial:
                editor.setPlaceholderText(
                    "No selectable text here. Enter text or run OCR first."
                )
                return
            if editor.document().isModified() and not D.confirm(
                "Load selected text",
                "Replace your typed draft with the selected PDF text?",
            ):
                return
            editor.setPlainText(initial)
            editor.document().setModified(False)
            editor.setFocus()
            spans = [
                s
                for line in T.textlines(page)
                for s in line["spans"]
                if region.intersects(s["bbox"]) and s["text"].strip()
            ]
            if spans:
                size = box.findChild(QDoubleSpinBox, "size")
                if size:
                    size.setValue(max(spans, key=lambda s: len(s["text"]))["size"])

        if picker and editor:
            editor.setPlaceholderText(
                L("Select text on the page or type your paragraph.")
            )
            picker.clicked.connect(read_original)
            form.insertRow(2, D.btn("Reload selected text", "RotateCcw", read_original))
            if reads["area"]() and not editor.toPlainText():
                read_original()
    buttons(l, d, "Continue")
    result = {k: read() for k, read in reads.items()} if d.exec() else None
    d.deleteLater()
    return result


def work(w, key, args, data=b"", title=None):
    dlg, l = dialog(w, title or T.CAT[key]["title"], 410, 165)
    label = D.label("Preparing…", "panelTitle")
    l.addWidget(label)
    progress = QProgressBar()
    progress.setRange(0, 0)
    l.addWidget(progress)
    l.addWidget(D.btn("Cancel", None, dlg.reject))
    proc = QProcess(dlg)
    proc.setWorkingDirectory(str(F.root))
    start = json.dumps(dict(key=key, args=args), ensure_ascii=True).encode() + b"\n"
    result = bytearray()
    errors = []

    parts = [
        memoryview(v)
        for v in ([start] + (data if isinstance(data, list) else [data]))
        if v
    ]

    def feed(*_):
        while parts and proc.bytesToWrite() < 1048576:
            chunk = parts[0]
            n = proc.write(bytes(chunk[:262144]))
            if n <= 0:
                return
            if n == len(chunk):
                parts.pop(0)
            else:
                parts[0] = chunk[n:]
        if not parts:
            proc.bytesWritten.disconnect(feed)
            proc.closeWriteChannel()

    proc.bytesWritten.connect(feed)
    proc.started.connect(lambda: label.setText(L("Processing…")))

    def drain():
        result.extend(bytes(proc.readAllStandardOutput()))

    def log():
        chunk = bytes(proc.readAllStandardError()).decode(errors="replace")
        errors.append(chunk)
        if chunk.strip().startswith("@progress"):
            label.setText(chunk.strip().splitlines()[-1][9:].strip())

    proc.started.connect(feed)
    proc.readyReadStandardOutput.connect(drain)
    proc.readyReadStandardError.connect(log)
    proc.errorOccurred.connect(lambda *_: dlg.accept())
    proc.finished.connect(lambda *_: dlg.accept())
    exe = str(F.root / "runtime/python.exe") if F.win else sys.executable
    QTimer.singleShot(
        0, dlg, lambda: proc.start(exe, ["-B", "-u", str(F.root / "tasks.py")])
    )
    accepted = dlg.exec()
    if not accepted:
        if proc.state() != QProcess.NotRunning:
            proc.kill()
            proc.waitForFinished(1200)
        dlg.deleteLater()
        return None
    drain()
    log()
    dlg.deleteLater()
    if proc.exitCode() or b"\n" not in result:
        raise ValueError(
            (
                "".join(errors).strip().splitlines()
                or ["The worker stopped without producing an output."]
            )[-1][:650]
        )
    h, body = result.split(b"\n", 1)
    return json.loads(h), bytes(body)


def table(w, title, meta, data):
    rec = json.loads(data)
    if not rec:
        w.notice("No matching items.")
        return
    if meta.get("reviewWords"):
        import wordreview

        return wordreview.show(w, title, meta, rec)
    d, l = dialog(w, title, 935, 680)
    hint(l, meta.get("note"))
    search = QLineEdit()
    search.setPlaceholderText(L("Filter results"))
    search.setClearButtonEnabled(True)
    l.addWidget(search)
    split = QSplitter()
    l.addWidget(split, 1)
    t = QTableWidget(len(rec), len(meta["headers"]))
    split.addWidget(t)
    t.setHorizontalHeaderLabels([L(label) for label in meta["headers"]])
    t.verticalHeader().setDefaultSectionSize(34)
    check = bool(meta.get("action"))
    editable = meta.get("editable", [])
    checked = meta.get("checked", True)
    for i, row in enumerate(rec):
        for j, v in enumerate(row[: t.columnCount()]):
            item = QTableWidgetItem(str(v))
            item.setToolTip(str(v)[:1024])
            if j not in editable:
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            if not j and check:
                item.setCheckState(
                    Qt.Checked
                    if (checked[i] if isinstance(checked, list) else checked)
                    else Qt.Unchecked
                )
            t.setItem(i, j, item)
    t.resizeColumnsToContents()
    for j in range(t.columnCount()):
        t.setColumnWidth(j, min(320, max(70, t.columnWidth(j))))
    t.horizontalHeader().setStretchLastSection(True)
    view = QLabel()
    view.setAlignment(Qt.AlignCenter)
    view.setMinimumWidth(220)
    if w.v and meta["headers"][0] == "Page" and not meta.get("external"):
        split.addWidget(view)
        split.setSizes([570, 310])

        def thumb():
            i = t.currentRow()
            if i < 0:
                return
            try:
                p = w.doc[int(rec[i][0]) - 1]
                z = min(295 / p.rect.width, 392 / p.rect.height)
                im = D.image(p, z)
                box = rec[i][-1]
                if isinstance(box, list) and len(box) == 4:
                    x, y, x1, y1 = [v * z for v in (f.Rect(box) * p.rotation_matrix)]
                    q = QPainter(im)
                    q.fillRect(QRectF(x, y, x1 - x, y1 - y), QColor("#77ffbb22"))
                    q.setPen(QPen(QColor("#ea742c"), 1.7))
                    q.drawRect(QRectF(x, y, x1 - x, y1 - y))
                    q.end()
                view.setPixmap(QPixmap.fromImage(im))
            except Exception:
                view.clear()

        t.itemSelectionChanged.connect(thumb)
        t.setCurrentCell(0, 0)

    def filterrows(s):
        for i, r in enumerate(rec):
            shown = (
                [t.item(i, j).text() for j in range(t.columnCount())]
                if meta.get("tableEditor")
                else r[: t.columnCount()]
            )
            t.setRowHidden(i, s.casefold() not in str(shown).casefold())

    search.textChanged.connect(filterrows)

    def picked():
        result = []
        for i, row in enumerate(rec):
            if (t.isRowHidden(i) and not meta.get("keepFiltered")) or (
                check and t.item(i, 0).checkState() != Qt.Checked
            ):
                continue
            if meta.get("tableEditor"):
                result.append([t.item(i, j).text() for j in range(t.columnCount())])
                continue
            data = row[:]
            for j in editable:
                data[j] = t.item(i, j).text()
            result.append(data)
        return result

    def copy():
        if not policy.permit(w, "copy"):
            return
        data = picked()
        D.app.clipboard().setText(
            "\n".join("\t".join(map(str, row[: t.columnCount()])) for row in data)
        )

    def jump(*_):
        i = t.currentRow()
        if i < 0:
            return
        if meta.get("external"):
            w.openpaths([rec[i][1]])
        if w.v and meta["headers"][0] == "Page":
            page = int(rec[i][0]) - 1
            w.view.go(page)
            if isinstance(rec[i][-1], list) and len(rec[i][-1]) == 4:
                r = f.Rect(rec[i][-1]) * w.doc[page].rotation_matrix
                w.view.selected_region(page, r, "")
                x, y, _, _, scale = w.view.boxes[page]
                view = w.view
                for bar, start, offset in ((view.verticalScrollBar(), y, r.y0),
                                            (view.horizontalScrollBar(), x, r.x0)):
                    bar.setValue(round(start + offset * scale - bar.pageStep() * .25))
            if not check:
                d.reject()

    if not check:
        t.cellDoubleClicked.connect(jump)
    bar = buttons(l, d, meta.get("action", ""))
    bar.insertWidget(0, D.btn("Copy", "Copy", copy))
    if check:

        def toggle(state):
            for i in range(t.rowCount()):
                if not t.isRowHidden(i):
                    t.item(i, 0).setCheckState(state)

        for txt, state in [("All", Qt.Checked), ("None", Qt.Unchecked)]:
            bar.insertWidget(0, D.btn(txt, None, partial(toggle, state)))
    if meta["headers"][0] == "Page":
        bar.insertWidget(0, D.btn("Go to", None, jump))
    if meta.get("grid"):

        def add():
            i = len(rec)
            row = [""] * t.columnCount()
            rec.append(row)
            t.insertRow(i)
            for j in range(len(row)):
                t.setItem(i, j, QTableWidgetItem(""))
            t.item(i, 0).setCheckState(Qt.Checked)
            t.setCurrentCell(i, 0)

        if meta.get("tableEditor"):
            actions, r = D.box(row=True)
            l.insertWidget(l.count() - 1, actions)

            def change_col(remove):
                j = t.currentColumn()
                if remove and (j < 0 or t.columnCount() <= 1):
                    return
                if not remove and t.columnCount() >= 60:
                    return
                if remove:
                    if any(
                        t.item(i, j).text() for i in range(len(rec))
                    ) and not D.confirm(
                        "Remove column", "Remove these cells from the table preview?"
                    ):
                        return
                    states = [t.item(i, 0).checkState() for i in range(len(rec))]
                    t.removeColumn(j)
                    for i, flag in enumerate(states):
                        t.item(i, 0).setCheckState(flag)
                else:
                    j = j + 1 if j >= 0 else t.columnCount()
                    t.insertColumn(j)
                    for i in range(len(rec)):
                        t.setItem(i, j, QTableWidgetItem(""))
                t.setHorizontalHeaderLabels(
                    [f"Column {k + 1}" for k in range(t.columnCount())]
                )
                if len(rec):
                    t.setCurrentCell(
                        max(t.currentRow(), 0), min(j, t.columnCount() - 1)
                    )

            r.addWidget(D.btn("Row", "Plus", add))
            r.addWidget(D.btn("Column", "Plus", lambda: change_col(False)))
            r.addWidget(D.btn("Remove column", "Minus", lambda: change_col(True)))
            r.addStretch()
        else:
            bar.insertWidget(0, D.btn("Row", "Plus", add))
    ok = d.exec()
    result = picked() if ok else None
    d.deleteLater()
    return result


def showtext(w, title, text, sources=None):
    d, l = dialog(w, title, 700, 610)
    destination = []
    if sources:
        bar = QHBoxLayout()
        picker = QComboBox()
        picker.setObjectName("EvidenceSources")
        picker.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        picker.addItems([row[0] for row in sources])

        def visit():
            destination.append(sources[picker.currentIndex()])
            d.accept()

        bar.addWidget(picker, 1)
        bar.addWidget(D.btn("Go to source", None, visit))
        l.addLayout(bar)
    q = QPlainTextEdit(text)
    q.setReadOnly(True)
    l.addWidget(q)
    r = buttons(l, d, "")
    r.insertWidget(
        0,
        D.btn(
            "Copy",
            "Copy",
            lambda: policy.permit(w, "copy") and D.app.clipboard().setText(text),
        ),
    )
    r.insertWidget(
        1, D.btn("Save", "Save", lambda: save(w, text.encode(), "Report.txt"))
    )
    if F.win:

        def read():
            from PySide6.QtTextToSpeech import QTextToSpeech

            if not hasattr(w, "speaker"):
                w.speaker = QTextToSpeech("sapi", w)
            w.speaker.say(text)

        r.insertWidget(2, D.btn("Read aloud", None, read))
        r.insertWidget(3, D.btn("Stop", None, w.silence))
        d.finished.connect(lambda *_: w.silence())
    d.exec()
    d.deleteLater()
    if destination:
        _, path, page, phrase = destination[0]
        if path:
            w.openpaths([path])
            if not w.v or w.v.get("path") != Path(path):
                return
        if not w.v or page > len(w.doc):
            w.notice("The source page is no longer available.")
            return
        w.view.go(page - 1)
        p = w.doc[page - 1]
        hits = p.search_for(phrase)
        if hits:
            w.view.selected_region(page - 1, hits[0] * p.rotation_matrix, phrase)


def save(w, data, name, edit_deck=False):
    filename = QFileDialog.getSaveFileName(
        w, L("Save a copy"), str(Path.home() / T.safe(name))
    )[0]
    if not filename:
        return False
    p = Path(filename)
    if not p.suffix:
        p = p.with_suffix(Path(name).suffix)
    require(
        all(
            not v.get("path") or Path(v["path"]).resolve() != p.resolve()
            for v in w.all_documents()
        ),
        "Choose a new filename. This document is open.",
    )
    if not policy.permit(w, "export", destination=p):
        return False
    if edit_deck:
        require(
            p.suffix.lower() == ".pptx", "Keep the .pptx extension to open this deck."
        )
    D.save_file(p, data)
    if edit_deck and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.resolve()))):
        w.notice("Deck saved. No presentation editor opened.")
        return True
    w.notice("Saved " + p.name)
    return True


def new(w, data, name):
    v = F.fresh(F.read(data), name)
    v["dirty"] = True
    w.activate(v)
    import lifeline

    lifeline.changed(w, "Create copy")


def apply(w, before, after, label, rev=None):
    w.jobs.available()
    v = w.v
    info = F.apply_result(
        v["id"],
        v["rev"] if rev is None else rev,
        before,
        after,
        len(f.open(stream=after)),
    )
    v.update(info)
    v["last_edit"] = label
    w.refresh_change(
        label,
        w.i,
        True,
        w.view.verticalScrollBar().value(),
        w.view.horizontalScrollBar().value(),
    )


def preview(w, key, meta, data, before, revision):
    title = T.CAT[key]["title"]
    doc = f.open(stream=data)
    require(len(doc), "No pages in the result.")
    d, l = dialog(w, title, 836, 746)
    hint(
        l,
        meta.get("note")
        or "Review the result before keeping it. The original file stays on disk.",
    )
    if key == "restricted" and meta.get("inventory"):
        l.addWidget(
            D.btn(
                "Review blocked content",
                None,
                lambda: showtext(d, "Blocked content", "\n".join(meta["inventory"])),
            )
        )
    image = QLabel()
    image.setMinimumSize(200, 190)
    image.setAlignment(Qt.AlignCenter)
    image.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
    image.setStyleSheet("background:" + D.desk)
    l.addWidget(image, 1)
    row, r = D.box(row=True)
    l.addWidget(row)
    index = QSpinBox()
    index.setRange(1, len(doc))
    index.setSuffix(" / " + str(len(doc)))

    changed = sorted({v for v in meta.get("changed", []) if 1 <= v <= len(doc)})
    original = QCheckBox(L("Original"))
    original.setObjectName("OriginalPreview")
    index.setObjectName("PreviewPage")
    reference = f.open(stream=before) if changed and before else None

    def update():
        source = reference if reference is not None and original.isChecked() else doc
        page = source[index.value() - 1]
        s = min(
            (image.width() - 10) / page.rect.width,
            (image.height() - 10) / page.rect.height,
        )
        image.setPixmap(QPixmap.fromImage(D.image(page, max(0.03, s))))

    def change(i):
        index.setValue(index.value() + i)

    r.addWidget(D.btn("", "ChevronLeft", lambda: change(-1), "", "Previous page"))
    r.addWidget(index)
    r.addWidget(D.btn("", "ChevronRight", lambda: change(1), "", "Next page"))
    if reference is not None and len(reference) == len(doc):
        tabs, tools = D.box(row=True)
        l.insertWidget(l.count() - 1, tabs)
        tools.addWidget(original)
        original.toggled.connect(update)
        tools.addStretch()
        tools.addWidget(
            QLabel(
                str(len(changed)) + " changed page" + ("s" if len(changed) > 1 else "")
            )
        )

        def another():
            index.setValue(next((v for v in changed if v > index.value()), changed[0]))

        if len(changed) > 1:
            tools.addWidget(D.btn("Next change", None, another))
        index.setValue(changed[0])
    r.addStretch()
    if key == "sheets":

        def printnow():
            import printing

            printing.send(d, w, doc, meta.get("printer"), meta.get("booklet",False))

        r.addWidget(D.btn("Print", "Printer", printnow))
    r.addWidget(D.btn("Discard", None, d.reject))
    r.addWidget(
        D.btn(
            "Save copy",
            "Save",
            lambda: d.done(3) if save(w, data, meta["name"]) else None,
        )
    )
    r.addWidget(D.btn("Open copy", "Plus", lambda: d.done(2), "tile"))
    if w.v and not meta.get("copy"):
        r.addWidget(D.btn("Apply", "Check", d.accept, "primary"))
    index.valueChanged.connect(update)
    if not changed and w.v and not meta.get("copy"):
        index.setValue(min(len(doc), w.i + 1))
    QTimer.singleShot(0, d, update)
    mode = d.exec()
    d.deleteLater()
    doc.close()
    if reference is not None:
        reference.close()
    if mode == 1:
        apply(w, before, data, title, revision)
    elif mode == 2:
        new(w, data, meta["name"])


def launch(w, key, params=None):
    try:
        import governance

        governance.check(key)
        s = T.CAT[key]
        if s["needs"] and not w.v:
            w.open()
            if not w.v:
                return
        w.committyping()
        if "ui" in s:
            return s["ui"](w)
        if key == "sheets" and params is None:
            import printing

            a = printing.setup(w, s)
        else:
            a = (
                params
                if params is not None
                else options(w, s["title"], s["fields"], s["help"])
            )
        if a is None:
            return
        before = F.snap(w.doc) if s["needs"] else b""
        revision = w.v["rev"] if w.v else 0
        a.update(i=w.i if before else 0, home=str(userdir()))
        if key == "inventory" and before:
            if w.view.selection or w.view.multimark:
                a["selection"] = w.view.chosen
        a.setdefault("name", w.v["name"] if w.v else "Document.pdf")
        if before:
            a["locks"] = w.v.get("locks", [])
            if key == "sheets" and w.doc.get_ocgs():
                a["layer_selection"] = [
                    cfg["number"] for cfg in w.doc.layer_ui_configs() if cfg["on"]
                ]
        if (
            before
            and w.v.get("encrypted")
            and key
            in (
                "upload",
                "external",
                "formhistory",
                "ocrreview",
                "design",
                "ocrtext",
                "structured",
                "publishbook",
                "medialist",
                "attachments",
                "tableexport",
                "responses",
                "markupdata",
                "pictures",
                "video",
                "imageformats",
                "originals",
                "publish",
                "sheets",
                "restricted",
                "autoname",
                "recipients",
                "inkid",
            )
        ):
            if not D.confirm(
                "Export from protected file",
                "Tools can create copies or intermediate files without the original password. Continue?",
            ):
                return
        if before and key not in (
            "signpdf",
            "timestamp",
            "signinfo",
            "revisions",
            "inventory",
            "inspecthidden",
            "residual",
            "askdocs",
            "contextfind",
            "compareplus",
        ):
            import author

            warnings = author.risks(w.doc)
            if warnings and not D.confirm(
                "Review document", "\n".join(warnings) + "\n\nContinue to preview?"
            ):
                return
        if key in ("signpdf", "timestamp", "signinfo", "revisions"):
            if w.v.get("path") and not w.v.get("dirty") and not w.v.get("encrypted"):
                before = Path(w.v["path"]).read_bytes()
        if key in ("cloud", "upload"):
            import accesscloud

            if key == "upload":
                require(a["confirm"], "Confirm the transfer before continuing.")
            if not a["token"].strip():
                a["token"] = accesscloud.login(w, a, key)
                if not a["token"]:
                    return
            a.pop("secret", None)
        while True:
            res = work(w, key, a, before)
            if not res:
                return
            meta, body = res
            kind = meta["kind"]
            if kind == "locks":
                require(
                    w.v and w.v["rev"] == revision,
                    "The document has changed. Select the objects again.",
                )
                w.v["locks"] = json.loads(body)
                w.notice(f"{len(w.v['locks'])} objects locked for this session.")
                return
            if key == "sheets" and a.get("printer"):
                import printing

                printing.remember(w.settings, a["printer"], a)
                meta["printer"] = a["printer"]
            if (
                before
                and key
                in ("imageformats", "structured", "design", "tableexport", "video")
                and kind in ("file", "pdf")
            ):
                import formats

                meta["note"] = formats.losses(w.doc, key) + " " + meta.get("note", "")
            if kind == "rows":
                picked = table(w, s["title"], meta, body)
                if picked is None:
                    return
                require(picked or meta.get("allowEmpty"), "Select at least one item.")
                a["records"] = picked
                if meta.get("again"):
                    a.update(meta["again"])
                continue
            if kind == "pdf":
                return preview(w, key, meta, body, before, revision)
            if kind == "report":
                return showtext(w, s["title"], body.decode(), meta.get("sources"))
            if kind == "file":
                if meta.get("note") and not D.confirm("Review output", meta["note"]):
                    return
                return save(
                    w,
                    body,
                    meta["name"],
                    key == "design" and meta.get("editDeck", False),
                )
            if kind == "copy":
                if not policy.permit(w, "copy"):
                    return
                D.app.clipboard().setText(body.decode())
                w.notice("Copied to clipboard.")
                return
            raise ValueError("Unsupported result")
    except Exception as err:
        traceback.print_exc()
        QMessageBox.warning(w, "Filer", L(str(err)[:900]))


def userdir():
    p = (
        F.root / "UserData"
        if W.portable()
        else Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
    )
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def export_notice(doc, k):
    import formats

    return formats.losses(doc, "imageformats" if k in ("png", "webp", "jpg") else k)
