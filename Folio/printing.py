from PySide6.QtPrintSupport import QPrinter, QPrintDialog, QPrinterInfo
from PySide6.QtGui import QPainter, QPageSize, QPageLayout, QColor
from PySide6.QtWidgets import QInputDialog
from PySide6.QtCore import QSizeF, Qt, QRectF
import desktop as D, folio as F


def page_sequence(printer, selected):
    """Qt fromPage/toPage only give the outer limits of a disjoint range."""
    total = len(selected)
    ranges = printer.pageRanges().toRangeList()
    if ranges:
        bounds = [(r.from_, r.to) for r in ranges]
    else:
        bounds = [(printer.fromPage() or 1, printer.toPage() or total)]
    indices = [selected[i - 1] for start, end in bounds
               for i in range(max(1, start), min(total, end) + 1)]
    F.require(indices, "No pages match the print selection.")
    if printer.pageOrder() == QPrinter.LastPageFirst:
        indices.reverse()
    return indices


def send(parent, w, doc, preferred=None, booklet=False):
    import governance

    if not governance.permit(w, "print"):
        return
    names = QPrinterInfo.availablePrinterNames()
    F.require(names, "Install a Windows printer or enable Microsoft Print to PDF.")
    default = preferred or w.settings.value(
        "lastPrinter", QPrinterInfo.defaultPrinterName()
    )
    name, ok = QInputDialog.getItem(
        parent,
        "Printer preset",
        "Printer",
        names,
        names.index(default) if default in names else 0,
        False,
    )
    if not ok:
        return
    p = QPrinter(QPrinterInfo.printerInfo(name), QPrinter.HighResolution)
    key = "printers/" + name.replace("/", "_") + "/"
    r = doc[0].rect
    p.setPageSize(
        QPageSize(
            QSizeF(min(r.width, r.height), max(r.width, r.height)), QPageSize.Point
        )
    )
    p.setPageOrientation(
        QPageLayout.Landscape if r.width > r.height else QPageLayout.Portrait
    )
    p.setDuplex(QPrinter.DuplexShortSide if booklet else QPrinter.DuplexMode(int(w.settings.value(key + "duplex", 0))))
    p.setPageOrder(QPrinter.FirstPageFirst if booklet else QPrinter.PageOrder(int(w.settings.value(key + "reverse", 0))))
    dlg = QPrintDialog(p, parent)
    dlg.setMinMax(1, len(doc))
    dlg.setFromTo(1, len(doc))
    if not dlg.exec():
        return
    if not governance.permit(
        w, "print", printer=p.printerName(), destination=p.outputFileName() or None
    ):
        return
    w.settings.setValue("lastPrinter", p.printerName())
    key = "printers/" + p.printerName().replace("/", "_") + "/"
    for k, v in (
        ("duplex", p.duplex().value),
        ("reverse", p.pageOrder().value),
        ("paper", p.pageLayout().pageSize().name()),
    ):
        w.settings.setValue(key + k, v)
    seq = page_sequence(p, range(len(doc)))
    painter = QPainter()
    F.require(painter.begin(p), "Printing could not start.")
    try:
        for n, i in enumerate(seq):
            if n:
                F.require(p.newPage(), "The printer stopped before all pages were printed.")
            page = doc[i]
            im = D.image(page, min(4, 5400 / max(page.rect.width, page.rect.height)))
            out = painter.viewport()
            size = im.size().scaled(out.size(), Qt.KeepAspectRatio)
            rect = QRectF(0, 0, size.width(), size.height())
            rect.moveCenter(out.center())
            painter.drawImage(rect, im)
    finally:
        painter.end()


OPTIONS = (
    "paper",
    "layout",
    "landscape",
    "margin",
    "gap",
    "scale_percent",
    "overlap",
    "reverse",
    "annotations",
    "forms",
    "crop_marks",
)


def printerkey(name):
    import hashlib

    return "sheet-options/" + hashlib.sha256(name.encode("utf8")).hexdigest()


def preset(settings, name, fields):
    import json

    values = {}
    try:
        prev = json.loads(settings.value(printerkey(name), "{}"))
    except (TypeError, ValueError):
        return values
    for part in fields.split(";"):
        field, _, v = part.partition("=")
        k = field.partition(":")[0]
        if k not in OPTIONS or k not in prev:
            continue
        val = prev[k]
        if "|" in v:
            if val in v.split("|"):
                values[k] = "|".join(dict.fromkeys([val, *v.split("|")]))
        elif isinstance(val, bool):
            values[k] = "yes" if val else "no"
        elif isinstance(val, (int, float)):
            values[k] = str(val)
    return values


def remember(settings, name, args):
    import json

    settings.setValue(
        printerkey(name), json.dumps({k: args[k] for k in OPTIONS if k in args})
    )


def setup(w, spec):
    import studio as S

    names = ["PDF copy"] + QPrinterInfo.availablePrinterNames()
    default = w.settings.value("lastPrinter", QPrinterInfo.defaultPrinterName())
    name = names[0]
    if len(names) > 1:
        name, ok = QInputDialog.getItem(
            w,
            "Sheet layout",
            "Use saved settings for",
            names,
            names.index(default) if default in names else 0,
            False,
        )
        if not ok:
            return
    args = S.options(
        w,
        spec["title"],
        spec["fields"],
        spec["help"],
        preset(w.settings, name, spec["fields"]),
    )
    if args is not None:
        args["printer"] = name
    return args
