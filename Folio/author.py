# SPDX-License-Identifier: AGPL-3.0-or-later
"""Selection formatting, external image round trip and acquisition sessions."""

import html, io, os, tempfile
from pathlib import Path
from PySide6.QtCore import *
from PySide6.QtGui import *
from PySide6.QtWidgets import *
import studio as S, desktop as D, folio as F, tasks as T, editing
from folio import f, require


def rich_html(edit):
    body = []
    block = edit.document().begin()
    while block.isValid():
        line = []
        it = block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            it += 1
            if not fragment.isValid():
                continue
            fmt = fragment.charFormat()
            font = fmt.font()
            size = max(
                5,
                min(
                    240,
                    fmt.fontPointSize() or edit.document().defaultFont().pointSizeF(),
                ),
            )
            family = {"Georgia": "serif", "Courier New": "monospace"}.get(
                font.family(), "sans-serif"
            )
            color = (
                fmt.foreground().color().name()
                if fmt.hasProperty(QTextFormat.ForegroundBrush)
                else "#1b2331"
            )
            style = f"font-family:{family};color:{color};font-size:{size}pt;"
            if font.bold():
                style += "font-weight:bold;"
            if font.italic():
                style += "font-style:italic;"
            if font.underline():
                style += "text-decoration:underline;"
            text = html.escape(fragment.text()).replace("\u2028", "<br>")
            if fmt.verticalAlignment() == QTextCharFormat.AlignSuperScript:
                text = "<sup>" + text + "</sup>"
            if fmt.verticalAlignment() == QTextCharFormat.AlignSubScript:
                text = "<sub>" + text + "</sub>"
            line.append('<span style="' + style + '">' + text + "</span>")
        body.append("".join(line))
        block = block.next()
    return "<br>".join(body)


def formatted(w):
    area = S.selectarea(w)
    if not area:
        return
    p = w.doc[w.i]
    box = T.rect(p, {"area": area})
    source = p.get_text(clip=box, sort=True).rstrip()
    require(
        not any(
            obj["id"] in w.v.get("locks", [])
            and f.Rect(obj["box"]).intersects(f.Rect(area))
            for _, obj in editing.elements(p)
        ),
        "Unlock the selected item before editing.",
    )
    d, l = S.dialog(w, "Format text", 800, 616)
    S.hint(
        l,
        "Edit the selected text or type into a blank region. Select letters or numbers to format them. Preview the finished page before applying.",
    )
    row, r = D.box(row=True)
    l.addWidget(row)
    q = QTextEdit()
    q.setAcceptRichText(False)
    q.setFont(QFont("Arial", 12))
    q.setStyleSheet(
        "QTextEdit {background:#fff;color:#1b2331;padding:12px;selection-background-color:#2860ad;selection-color:white}"
    )
    q.setPlainText(source)
    q.setMinimumHeight(108)
    font = QComboBox()
    font.addItems(["Arial", "Georgia", "Courier New"])
    r.addWidget(font)
    font.currentTextChanged.connect(lambda s: q.setCurrentFont(QFont(s)))
    size = QSpinBox()
    size.setRange(5, 240)
    size.setValue(12)
    size.setSuffix(" pt")
    size.valueChanged.connect(q.setFontPointSize)
    r.addWidget(size)

    def merge(fn, value):
        fmt = QTextCharFormat()
        getattr(fmt, fn)(value)
        q.mergeCurrentCharFormat(fmt)
        q.setFocus()

    def align(v):
        merge(
            "setVerticalAlignment",
            QTextCharFormat.AlignNormal
            if q.currentCharFormat().verticalAlignment() == v
            else v,
        )

    def choose():
        c = QColorDialog.getColor(q.textColor(), d)
        if c.isValid():
            q.setTextColor(c)

    for text, tip, fn in [
        (
            "B",
            "Bold",
            lambda: merge(
                "setFontWeight",
                QFont.Normal if q.fontWeight() >= QFont.Bold else QFont.Bold,
            ),
        ),
        ("I", "Italic", lambda: merge("setFontItalic", not q.fontItalic())),
        ("U", "Underline", lambda: merge("setFontUnderline", not q.fontUnderline())),
        ("x²", "Superscript", lambda: align(QTextCharFormat.AlignSuperScript)),
        ("x₂", "Subscript", lambda: align(QTextCharFormat.AlignSubScript)),
        ("Color", "Text color", choose),
    ]:
        b = D.btn(text, None, fn, "", tip)
        b.setFocusPolicy(Qt.NoFocus)
        r.addWidget(b)
    r.addStretch()
    l.addWidget(q, 1)
    l.addWidget(D.label("Page preview", "panelTitle"))
    sheet = QLabel()
    sheet.setAlignment(Qt.AlignCenter)
    sheet.setMinimumHeight(116)
    sheet.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
    sheet.setStyleSheet("background:#ffffff;color:#172438")
    l.addWidget(sheet, 1)
    status = D.label("", "muted")
    l.addWidget(status)

    def draw():
        try:
            with f.open() as doc:
                test = doc.new_page(width=box.width, height=box.height)
                _, scale = test.insert_htmlbox(
                    test.rect, rich_html(q), css="body{margin:0;line-height:1.2}"
                )
                s = min(
                    (sheet.width() - 10) / test.rect.width,
                    (sheet.height() - 10) / test.rect.height,
                    3,
                )
                sheet.setPixmap(QPixmap.fromImage(D.image(test, max(0.05, s))))
                status.setText(
                    f"Text scaled to {scale:.0%} to fit. Select a larger area to keep the requested size."
                    if scale < 0.997
                    else "Text fits at the chosen size."
                )
        except Exception as e:
            status.setText(str(e))

    timer = QTimer(d)
    timer.setSingleShot(True)
    timer.timeout.connect(draw)
    q.textChanged.connect(lambda: timer.start(170))
    timer.start(40)
    S.buttons(l, d, "Review page")
    q.setFocus()
    if d.exec() and q.toPlainText().strip():
        S.launch(w, "richtext", {"area": area, "markup": rich_html(q)})
    d.deleteLater()


def roundtrip(w):
    import objectops

    result = S.work(w, "pictures", dict(i=w.i, operation="Replace"), F.snap(w.doc))
    if not result:
        return
    meta, data = result
    meta.update(
        note="Choose one placement to edit as a temporary PNG in the default editor.",
        action="Open image",
    )
    chosen = S.table(w, "Edit in another app", meta, data)
    if not chosen:
        return
    require(len(chosen) == 1, "Choose one image at a time.")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Filer-image.png"
        objectops.read_image(w.doc, chosen[0][1]).save(path)
        original = path.read_bytes()
        if F.win:
            paint = (
                Path(os.environ.get("SystemRoot", "C:/Windows"))
                / "System32/mspaint.exe"
            )
            if paint.is_file():
                require(
                    QProcess.startDetached(str(paint), [str(path)])[0],
                    "Paint could not start.",
                )
            else:
                require(
                    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))),
                    "Choose a PNG editor in Windows Settings.",
                )
        else:
            require(
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))),
                "Set a default PNG application.",
            )
        if not D.confirm(
            "Bring image back",
            "Edit and save the temporary PNG, close the editor, then continue. The temporary image is removed when you finish.",
        ):
            return
        require(path.read_bytes() != original, "The temporary image has not changed.")
        S.launch(
            w,
            "pictures",
            dict(
                operation="Replace",
                path=str(path),
                records=chosen,
                angle=0,
                mirror=False,
                flip=False,
                crop_percent=0,
                opacity=100,
                dx=0,
                dy=0,
            ),
        )


def lock(w, obj):
    locked = w.v.setdefault("locks", [])
    if obj["id"] in locked:
        locked.remove(obj["id"])
        w.notice("Object unlocked.")
    else:
        locked.append(obj["id"])
        w.notice("Object locked for this session.")


def missing(text, kind):
    name = {
        "mono": "cour",
        "serif": "times",
        "italic": "ariali",
        "bold": "arialbd",
        "bolditalic": "arialbi",
    }.get(kind, "arial")
    path = (
        Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / (name + ".ttf")
        if F.win
        else F.fontpath()
    )
    try:
        font = f.Font(fontfile=str(path))
        return any(
            not c.isspace() and not font.has_glyph(ord(c), fallback=False)
            for c in set(text)
        )
    except Exception:
        return True


def risks(doc):
    warnings = []
    catalog = doc.pdf_catalog()
    if doc.get_sigflags() > 0 or doc.xref_get_key(catalog, "Perms/DocMDP")[0] != "null":
        warnings.append(
            "This file contains signature information. Rewriting may invalidate existing signatures."
        )
    if doc.xref_get_key(catalog, "AcroForm/XFA")[0] != "null":
        warnings.append("Dynamic XFA content may no longer work.")
    return warnings


def capture(w):
    require(F.win, "Hardware scanning is available on Windows.")
    a = S.options(
        w,
        "Capture pages",
        "source=Windows scanner|NAPS2 TWAIN profile;profile:Name of NAPS2 profile",
        "Scan pages in sequence. For TWAIN, configure a scanner profile in a local NAPS2 installation first. You can keep completed captures when a device stops.",
    )
    if not a:
        return
    twain = a["source"] != "Windows scanner"
    exe = (
        Path(os.environ.get("ProgramFiles", "C:/Program Files"))
        / "NAPS2/NAPS2.Console.exe"
        if twain
        else F.root / "FilerScan.exe"
    )
    require(
        exe.is_file() and (not twain or a["profile"].strip()),
        "Check the NAPS2 installation and enter a profile name.",
    )
    pages = []
    count = 0
    with tempfile.TemporaryDirectory() as tmp:
        while True:
            d, l = S.dialog(w, "Scan pages", 428, 172)
            S.hint(l, f"{count} pages captured    ·    Waiting for the scanner")
            bar = QProgressBar()
            bar.setRange(0, 0)
            l.addWidget(bar)
            S.buttons(l, d, None)
            dest = Path(tmp) / (str(count) + ".pdf")
            proc = QProcess(d)
            proc.finished.connect(lambda *_: d.accept())
            proc.errorOccurred.connect(lambda *_: d.reject())
            QTimer.singleShot(
                0,
                d,
                lambda: proc.start(
                    str(exe), ["-p", a["profile"], "-o", str(dest)] if twain else []
                ),
            )
            ok = d.exec()
            if not ok:
                proc.kill()
                proc.waitForFinished(1200)
            d.deleteLater()
            try:
                if not ok:
                    break
                if proc.exitCode():
                    if proc.exitCode() != 2:
                        QMessageBox.warning(
                            w,
                            "Capture interrupted",
                            "Check the scanner and its driver. Previously completed pages are available.",
                        )
                    break
                args = {"path": str(dest)} if twain else {}
                result = S.work(
                    w,
                    "_scanpage",
                    args,
                    b"" if twain else bytes(proc.readAllStandardOutput()),
                    "Preparing scan",
                )
                if not result:
                    break
                meta, page = result
                pages.append(page)
                count += meta["count"]
            except Exception as e:
                QMessageBox.warning(w, "Capture interrupted", str(e))
                break
            if not D.confirm(
                "Scan another page", f"{count} pages captured. Continue scanning?"
            ):
                break
    if len(pages) == 1:
        w.open_scan(pages[0])
    elif pages:
        try:
            out = S.work(
                w,
                "_scanbatch",
                {"lengths": list(map(len, pages))},
                pages,
                "Assembling scanned pages",
            )
            if out:
                return w.open_scan(out[1])
        except Exception as exc:
            QMessageBox.warning(w, "Could not combine scans", str(exc))
        if D.confirm(
            "Keep captured pages", "Open completed scans as separate documents?"
        ):
            for i, data in enumerate(pages):
                S.new(w, data, f"Scan {i + 1}.pdf")


def register():
    T.ui("formatblock", "Format selected characters", "manuscript", formatted)
    T.ui("external", "Edit image in another app", "manuscript", roundtrip)
    T.ui(
        "unlockall",
        "Unlock all page objects",
        "manuscript",
        lambda w: (w.v.update(locks=[]), w.notice("All objects unlocked.")),
    )
    T.ui("capture", "Capture multiple pages", "scanplus", capture, False)
