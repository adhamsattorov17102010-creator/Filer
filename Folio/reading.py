# SPDX-License-Identifier: AGPL-3.0-or-later
from words import tr as L
import os, io, re, json, base64, bisect, shutil, subprocess, tempfile
from pathlib import Path
from functools import partial
from PySide6.QtCore import *
from PySide6.QtGui import *
from PySide6.QtWidgets import *
import desktop as D
import tasks as T
from tasks import F, f, require
import studio as S
import editing

clip = None


def init(v):
    v.turns = {}
    v.turn = 0
    v.history = []
    v.future = []
    v.silent = False
    v.readlayout = "Continuous"
    v.gap = 12
    v.cover = True
    v.rulers = False
    v.hide_notes = False
    v.single = False
    v.book = False
    v.pick = ""
    v.layout_cache = {}


def track(v, j):
    if (
        v.silent
        or not v.v
        or v.v.get("id") != getattr(v, "history_id", None)
        or not v.boxes
        or j == v.page
    ):
        return
    v.history.append(
        (v.page, v.mode, v.horizontalScrollBar().value(), v.verticalScrollBar().value())
    )
    v.history = v.history[-100:]
    v.future.clear()


def initdoc(v, d):
    v.turn = v.turns.get(d["id"], 0)
    if d["id"] != getattr(v, "history_id", None):
        v.history_id = d["id"]
        v.history.clear()
        v.future.clear()
        v.pick = ""


def history(w, back):
    v = w.view
    steps = v.history if back else v.future
    other = v.future if back else v.history
    if not steps:
        return w.notice("No further reading history.")
    other.append(
        (v.page, v.mode, v.horizontalScrollBar().value(), v.verticalScrollBar().value())
    )
    i, mode, x, y = steps.pop()
    v.silent = True
    try:
        v.setzoom(mode)
        v.go(i)
        v.horizontalScrollBar().setValue(x)
        v.verticalScrollBar().setValue(y)
    finally:
        v.silent = False


def layout(w):
    v = w.view
    a = S.options(
        w,
        "Reading layout",
        "style=Continuous|Single page|Facing pages;separate_cover=yes;gap:Page gap (pixels)=12;rulers:Show rulers=no;hide_comments:Hide annotations=no",
        values=dict(
            style="|".join(
                dict.fromkeys(
                    [v.readlayout, "Continuous", "Single page", "Facing pages"]
                )
            ),
            gap=str(v.gap),
            separate_cover=v.cover,
            rulers=v.rulers,
            hide_comments=v.hide_notes,
        ),
    )
    if a is None:
        return
    v.readlayout = a["style"]
    v.cover = a["separate_cover"]
    v.gap = max(0, min(100, a["gap"]))
    v.rulers = a["rulers"]
    v.hide_notes = a["hide_comments"]
    v.cache.clear()
    v.arrange(v.page)


def page_boxes(v, dims, j, W, H):
    gap = v.gap
    top = 12
    mx = W
    boxes, tops = [], []
    fixed = None if v.mode in ("Fit page", "Fit width") else float(v.mode.strip("%")) / 75
    # Most papers have one or two page sizes. Reuse the zoom arithmetic.
    prev = None
    k = 0
    while k < len(dims):
        count = 2 if v.book and (k or not v.cover) and k + 1 < len(dims) else 1
        group = dims[k:k + count]
        if group != prev:
            tw = sum(w for w, h in group)
            th = max(h for w, h in group)
            scale = fixed if fixed is not None else (W - 24 - gap * (count - 1)) / max(tw, 1)
            if v.mode == "Fit page":
                scale = min(scale, (H - 24) / max(th, 1))
            scale = max(0.01, min(12, scale))
            width = tw * scale + (count - 1) * gap
            prev = group
        x = -width / 2
        for w, h in group:
            tops.append(top)
            boxes.append([x, top, w * scale, h * scale, scale])
            x += w * scale + gap
        if not v.single or j == k:
            mx = max(mx, width + 24)
        k += count
        if not v.single:
            top += th * scale + gap
    for b in boxes:
        b[0] += mx / 2
    if v.single:
        top = boxes[j][3] + 24
    return boxes, tops, mx, top


def arrange(v, j):
    v.single = v.readlayout == "Single page"
    v.book = v.readlayout == "Facing pages"
    dims = v.v["dims"]
    j = max(0, min(len(dims) - 1, v.page if j is None else j))
    W = max(60, v.viewport().width())
    H = max(60, v.viewport().height())
    # Cache geometry only, never rendered pixels or document content. Every
    # document revision gets a fresh dimensions list from folio.info().
    key = (id(dims), v.turn, v.readlayout, v.mode, W, H, v.cover, v.gap,
           j if v.single else None)
    cached = v.layout_cache.pop(key, None)
    if cached is None:
        rotated = [(h, w) for w, h in dims] if v.turn % 180 else dims
        cached = (dims, page_boxes(v, rotated, j, W, H))
    v.boxes, v.tops, mx, top = cached[1]
    if 32 <= len(dims) <= 6000:
        v.layout_cache[key] = cached
        while len(v.layout_cache) > 4 or sum(len(x[0]) for x in v.layout_cache.values()) > 12000:
            del v.layout_cache[next(iter(v.layout_cache))]
    old = v.silent
    v.silent = True
    v.laying = True
    try:
        for bar, total, step in (
            (v.horizontalScrollBar(), mx, W),
            (v.verticalScrollBar(), top, H),
        ):
            bar.setPageStep(step)
            bar.setSingleStep(48)
            bar.setRange(0, max(0, round(total - step)))
        v.go(j)
    finally:
        v.silent = old
        v.laying = False
    v.viewport().update()


def visible(v, oy):
    if v.single:
        return [v.page]
    j = max(0, bisect.bisect_right(v.tops, oy) - 1)
    return range(max(0, j - int(v.book)), len(v.boxes))


def index(v, x, y):
    if v.single:
        return v.page
    j = bisect.bisect_right(v.tops, y) - 1
    if v.book and j > 0 and v.tops[j] == v.tops[j - 1] and x < v.boxes[j][0]:
        j -= 1
    return j


def rulers(v, q):
    if not v.v or not v.boxes or not v.rulers:
        return
    x, y, _, _, s = v.boxes[v.page]
    x -= v.horizontalScrollBar().value()
    y -= v.verticalScrollBar().value()
    width, height = v.viewport().width(), v.viewport().height()
    q.save()
    q.fillRect(0, 0, width, 18, QColor(D.card))
    q.fillRect(0, 0, 22, height, QColor(D.card))
    q.setFont(QFont("Segoe UI", 7))
    q.setPen(QColor(D.muted))
    for start, end, hor in ((x, width, True), (y, height, False)):
        step = 72 * s / 25.4
        stride = 10 if step >= 2 else 50
        for n in range(
            int(-start / step / stride) * stride, int((end - start) / step) + 1, stride
        ):
            t = round(start + n * step)
            if hor:
                q.drawLine(t, 13, t, 17)
                q.drawText(t + 2, 11, str(n))
            else:
                q.drawLine(18, t, 22, t)
                q.drawText(1, t + 10, str(n))
    q.drawText(1, 11, "mm")
    q.restore()


def zoom(w, content=False):
    v = w.view
    p = w.doc[w.i]
    if content:
        boxes = [
            f.Rect(b[:4]) * p.rotation_matrix
            for b in p.get_text("blocks")
            if b[4].strip()
        ]
        require(boxes, "No visible text to fit.")
        r = boxes[0]
        for b in boxes[1:]:
            r |= b
    else:
        sel = S.selectarea(w)
        if not sel:
            return
        r = f.Rect(sel)
    r = f.Rect(r) * rotation(v, w.i)
    v.setzoom(
        str(
            round(
                75
                * min(
                    (v.viewport().width() - 18) / max(1, r.width),
                    (v.viewport().height() - 18) / max(1, r.height),
                )
            )
        )
        + "%"
    )
    x, y, _, _, s = v.boxes[w.i]
    v.horizontalScrollBar().setValue(round(x + r.x0 * s - 8))
    v.verticalScrollBar().setValue(round(y + r.y0 * s - 8))


def copyregion(w):
    import governance

    if not governance.permit(w, "copy"):
        return
    a = S.options(
        w,
        "Copy region",
        "area;mode=Snapshot|Column text|Table rows|Formatted text;dpi=200",
        "Select a rectangle on the current page.",
    )
    if not a:
        return
    p = w.doc[w.i]
    r = T.rect(p, a, True)
    md = QMimeData()
    if a["mode"] == "Snapshot":
        md.setImageData(
            D.image(p, min(5, max(0.5, a["dpi"] / 72)), r * p.rotation_matrix)
        )
    else:
        text = p.get_text(clip=r, sort=True)
        if a["mode"] == "Table rows":
            t = p.find_tables(clip=r).tables
            if t:
                text = "\n".join(
                    "\t".join((x or "") for x in row)
                    for table in t
                    for row in table.extract()
                )
            else:
                text = tabtext(p, r)
        if a["mode"] == "Formatted text":
            md.setHtml(p.get_text("xhtml", clip=r))
        md.setText(text)
    QApplication.clipboard().setMimeData(md)
    w.notice("Copied " + a["mode"].lower())


def tabtext(p, r):
    lines = []
    for word in sorted(p.get_text("words", clip=r), key=lambda word: word[1]):
        if not lines or word[1] - lines[-1][0][1] > 4:
            lines.append([])
        lines[-1].append(word)
    return "\n".join("\t".join(w[4] for w in sorted(line)) for line in lines)


def cross(v, j, pt, e):
    k, p = v.where(e)
    if v.win.tool != "selecttext" or k is None or j == k:
        return False
    if j > k:
        j, k, pt, p = k, j, p, pt
    parts = []
    mark = []
    for num in range(j, k + 1):
        lines = v.glyphs(num)
        if not lines:
            continue

        def middle(r):
            return ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)

        start = (pt.x(), pt.y()) if num == j else middle(lines[0][1][0][1])
        end = (p.x(), p.y()) if num == k else middle(lines[-1][1][-1][1])
        text, regions = editing.selection(lines, start, end, whole=j < num < k)
        parts.append(text)
        mark.extend((num, r) for r in regions)
    v.chosen = v.win.selected = "\n".join(parts)
    v.multimark = mark
    v.selection = None
    v.drag_areas = []
    v.viewport().update()
    v.win.msg.setText(f"Selected {k - j + 1} pages   ·   Ctrl+C to copy")
    return True


def copyrange(w):
    import governance

    if not governance.permit(w, "copy"):
        return
    a = S.options(w, "Copy across pages", "pages;formatted=yes")
    if not a:
        return
    pgs = T.ids(w.doc, a)
    data = QMimeData()
    data.setText("\n\n".join(w.doc[i].get_text(sort=True) for i in pgs))
    if a["formatted"]:
        data.setHtml("<hr>".join(w.doc[i].get_text("xhtml") for i in pgs))
    QApplication.clipboard().setMimeData(data)
    w.notice("Copied selected pages")


def outline(w):
    d, l = S.dialog(w, "Bookmarks", 595, 640)
    search = QLineEdit()
    search.setPlaceholderText(L("Filter bookmarks"))
    l.addWidget(search)
    tree = QTreeWidget()
    tree.setHeaderLabels(["Heading", "Page"])
    tree.setDragDropMode(QAbstractItemView.InternalMove)
    tree.setColumnWidth(0, 380)
    l.addWidget(tree)

    def populate(rows):
        tree.clear()
        stack = [tree.invisibleRootItem()]
        for level, title, p in rows:
            level = max(1, min(level, len(stack)))
            stack = stack[:level]
            item = QTreeWidgetItem(stack[-1], [title, str(max(p, 1))])
            item.setFlags(item.flags() | Qt.ItemIsEditable)
            stack.append(item)
        tree.expandAll()

    def walk(parent, n=1):
        for k in range(parent.childCount()):
            t = parent.child(k)
            yield t, n
            yield from walk(t, n + 1)

    root = tree.invisibleRootItem()
    populate(w.doc.get_toc())

    def filtertree(s):
        for t, _ in reversed(list(walk(root))):
            t.setHidden(
                s.casefold() not in t.text(0).casefold()
                and all(t.child(i).isHidden() for i in range(t.childCount()))
            )

    search.textChanged.connect(filtertree)

    def suggest():
        result = S.work(w, "propose", {}, F.snap(w.doc))
        if result:
            ls = json.loads(result[1])
            if ls:
                populate(ls)
            else:
                w.notice("No consistent heading sizes found.")

    def add():
        item = QTreeWidgetItem(root, ["New heading", str(w.i + 1)])
        item.setFlags(item.flags() | Qt.ItemIsEditable)
        tree.editItem(item, 0)

    def remove():
        t = tree.currentItem()
        if t:
            (t.parent() or root).removeChild(t)

    row, r = D.box(row=True)
    l.addWidget(row)
    for title, fn in [
        ("New", add),
        ("Delete", remove),
        ("Suggest headings", suggest),
        ("Expand", tree.expandAll),
    ]:
        r.addWidget(D.btn(title, None, fn))
    S.hint(
        l,
        "Double-click a title or page number to edit. Drag a heading under another to nest it. Suggestions replace this draft only.",
    )

    def ok():
        try:
            ls = [[n, t.text(0), int(t.text(1))] for t, n in walk(root)]
            require(
                all(0 < p <= len(w.doc) for _, _, p in ls), "Page outside document."
            )
            b = F.snap(w.doc)
            doc = F.read(b)
            doc.set_toc(ls)
            S.apply(w, b, T.clean(doc), "Bookmarks")
            d.accept()
        except Exception as e:
            QMessageBox.warning(d, "Bookmarks", str(e))

    S.buttons(l, d, "Apply", ok)
    d.exec()
    d.deleteLater()


def layers(w):
    doc = w.doc
    config = doc.layer_ui_configs()
    require(config, "No optional layers on this document.")
    d, l = S.dialog(w, "Layers", 420, 420)
    for item in config:
        c = QCheckBox(item["text"])
        c.setChecked(item["on"])
        c.setEnabled(not item.get("locked"))

        def toggle(value, n=item["number"]):
            doc.set_layer_ui_config(n, 0 if value else 2)
            w.v["layer_override"] = True
            for view in [w.view, w.ref]:
                view.cache.clear()
                view.viewport().update()

        c.toggled.connect(toggle)
        l.addWidget(c)
    l.addStretch()
    S.buttons(l, d, "")
    d.exec()
    d.deleteLater()


def pageclip(w, op):
    global clip
    if op == "paste":
        require(clip, "Copy or cut some pages first.")
        src = F.read(clip)
        order = [(0, i) for i in range(len(w.doc))]
        order[w.i + 1 : w.i + 1] = [(1, j) for j in range(len(src))]
        import assemble

        S.apply(w, F.snap(w.doc), assemble.build(w.doc, [src], order), "Paste pages")
        return
    a = S.options(w, "Page clipboard", "pages=@page")
    if not a:
        return
    chosen = T.ids(w.doc, a)
    import pagework

    clip = pagework.assemble([w.doc], [(0, j, 0) for j in chosen])
    if op == "cut":
        w.change("delete", dict(range=a["pages"]))
    w.notice(f"{len(chosen)} pages copied. Use Paste pages in any open tab.")


def clipboard(w):
    b = QApplication.clipboard()
    if not b.image().isNull():
        img = b.image()
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.WriteOnly)
        img.save(buffer, "PNG")
        doc = f.open()
        p = doc.new_page(width=img.width() * 0.75, height=img.height() * 0.75)
        p.insert_image(p.rect, stream=bytes(data))
        raw = T.clean(doc)
    else:
        text = b.text()
        require(text.strip(), "Copy text or an image first.")
        raw = T.story("<p>" + T.plain(text) + "</p>")
    S.new(w, raw, "Clipboard.pdf")


def book(w, openfile=False):
    temporary = tempfile.TemporaryDirectory()
    tmp = Path(temporary.name)
    if openfile:
        path = QFileDialog.getOpenFileName(
            w, "Read a book", "", "Books (*.epub *.mobi *.fb2 *.cbz *.djvu *.djv)"
        )[0]
        if not path:
            return
        p = Path(path)
        if p.suffix.lower() in (".djv", ".djvu"):
            cmd = shutil.which("ddjvu")
            require(cmd, "DjVu requires the DjVuLibre ddjvu utility on PATH.")
            subprocess.run(
                [cmd, "-format=pdf", str(p), str(tmp / "book.pdf")],
                check=True,
                timeout=90,
            )
            p = tmp / "book.pdf"
        doc = f.open(p)
        if doc.is_reflowable:
            doc.layout(width=460, height=650, fontsize=14)
    else:
        doc = w.doc
    d, l = S.dialog(w, "Reading view", 960, 860)
    row, r = D.box(row=True)
    l.addWidget(row)
    num = QSpinBox()
    num.setRange(1, len(doc))
    num.setValue(1 if openfile else w.i + 1)
    angle = QComboBox()
    angle.addItems(["0°", "90°", "180°", "270°"])
    angle.setCurrentIndex(0 if openfile else 1)
    scroll = QScrollArea()
    view = QLabel()
    view.setAlignment(Qt.AlignCenter)
    scroll.setWidget(view)
    scroll.setAlignment(Qt.AlignCenter)
    l.addWidget(scroll, 1)
    scale = QComboBox()
    scale.addItems(["Fit", "100%", "150%", "200%"])

    def refresh():
        page = doc[num.value() - 1]
        turn = angle.currentIndex() * 90
        width, height = page.rect.width, page.rect.height
        if turn % 180:
            width, height = height, width
        ratio = (
            min(
                (scroll.viewport().width() - 12) / width,
                (scroll.viewport().height() - 12) / height,
            )
            if scale.currentIndex() == 0
            else int(scale.currentText()[:-1]) / 100
        )
        im = D.image(page, min(max(ratio, 0.02), 4200 / max(width, height)))
        view.setPixmap(QPixmap.fromImage(im.transformed(QTransform().rotate(turn))))
        view.adjustSize()

    for b in [
        D.btn("", "ChevronLeft", lambda: num.stepDown()),
        num,
        D.btn("", "ChevronRight", lambda: num.stepUp()),
        angle,
        scale,
    ]:
        r.addWidget(b)
    r.addStretch()
    if openfile:

        def convert():
            data = doc.convert_to_pdf() if not doc.is_pdf else F.snap(doc)
            d.accept()
            S.new(w, data, Path(path).stem + ".pdf")

        r.addWidget(D.btn("Convert to PDF", None, convert, "primary"))
    num.valueChanged.connect(refresh)
    angle.currentIndexChanged.connect(refresh)
    scale.currentIndexChanged.connect(refresh)
    QTimer.singleShot(0, d, refresh)
    d.exec()
    d.deleteLater()


def register():
    for key, title, fn in [
        ("readlayout", "Page layout and rulers", layout),
        ("turnview", "Rotate reading view clockwise", turn),
        ("turnback", "Rotate reading view left", lambda w: turn(w, -90)),
        ("turnreset", "Restore reading angle", lambda w: turn(w, 0)),
        ("previousview", "Previous view", lambda w: history(w, True)),
        ("nextview", "Next view", lambda w: history(w, False)),
        ("zoomregion", "Zoom to area", zoom),
        ("zoomcontent", "Fit visible text", lambda w: zoom(w, True)),
        ("region", "Snapshot or copy a column", copyregion),
        ("copyrange", "Copy formatted pages", copyrange),
        ("outline", "Edit bookmark tree", outline),
        ("layers", "Layer visibility", layers),
        ("labelgoto", "Go to page label", labelgoto),
    ]:
        T.ui(key, title, "reading", fn)
    T.ui(
        "books",
        "Read an e-book or DjVu",
        "reading",
        partial(book, openfile=True),
        False,
    )
    for k in ("copy", "paste", "cut"):
        T.ui(
            k + "pages", k.capitalize() + " pages", "assemble", partial(pageclip, op=k)
        )
    T.ui("clipboard", "Create PDF from clipboard", "assemble", clipboard, False)


def labelgoto(w):
    name, ok = QInputDialog.getText(w, "Page label", "Printed label")
    if not ok:
        return
    idx = w.doc.get_page_numbers(name.strip())
    require(idx, "No page uses this label.")
    w.view.go(idx[0])


def rotation(v, j):
    w, h = v.v["dims"][j]
    return {
        0: f.Matrix(1, 0, 0, 1, 0, 0),
        90: f.Matrix(0, 1, -1, 0, h, 0),
        180: f.Matrix(-1, 0, 0, -1, w, h),
        270: f.Matrix(0, -1, 1, 0, 0, w),
    }[v.turn]


def turn(w, delta=90):
    v = w.view
    if not v.v:
        return
    w.committyping()
    v.turn = (v.turn + delta) % 360 if delta else 0
    v.turns[v.v["id"]] = v.turn
    v.inline.hide()
    v.arrange(v.page)
    v.viewport().update()
    w.notice(f"Reading angle   {v.turn}°    ·    PDF unchanged")


def local_scroll(v, j, point):
    r = f.Point(point) * rotation(v, j)
    x, y, _, _, s = v.boxes[j]
    v.horizontalScrollBar().setValue(round(x + r.x * s - 80))
    v.verticalScrollBar().setValue(round(y + r.y * s - 90))


def begin_page(v, painter, j, x, y, w, h, s):
    # Draw all overlays in the page's original display coordinates.
    m = rotation(v, j)
    painter.save()
    painter.setWorldTransform(QTransform(m.a, m.b, m.c, m.d, x + s * m.e, y + s * m.f))
    viewport = (
        painter.worldTransform().inverted()[0].mapRect(QRectF(v.viewport().rect()))
    )
    return viewport, (h, w) if v.turn % 180 else (w, h)
