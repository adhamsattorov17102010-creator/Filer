# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF appearances, radio groups and explicitly invoked local button actions."""

import re
from folio import f, require


def radio_options(choices):
    require(choices and len(choices) == len(set(choices)), "Use distinct choices.")
    reserved = {"Off", "Yes", "No", "null"}
    result = []
    for i, text in enumerate(choices, 1):
        key = text if re.fullmatch(r"[A-Za-z0-9_]{1,56}", text) else f"Choice{i}"
        if key in reserved or key in result:
            key = f"Option_{i}"
        while key in result:
            key += "_"
        result.append(key)
    return result


def radio(d, refs, choices, parent):
    for x, opt, key in zip(refs, choices, radio_options(choices)):
        typ, v = d.xref_get_key(x, "AP/N/Yes")
        kind, off = d.xref_get_key(x, "AP/N/Off")
        require(typ == kind == "xref", "Unsupported radio appearance.")
        d.xref_set_key(x, "AP", f"<</N <</Off {off} /{key} {v}>>>>")
        d.xref_set_key(x, "Parent", f"{parent} 0 R")
        d.xref_set_key(x, "TU", f.get_pdf_str(opt))
        d.xref_set_key(x, "FolioChoice", f.get_pdf_str(opt))
        d.xref_set_key(x, "T", "null")
        d.xref_set_key(x, "V", "null")
        d.xref_set_key(x, "Ff", "32768")


def select(d, name, value):
    from formsplus import widgets

    buttons = []
    chosen = None
    for p, w in widgets(d):
        if w.field_type != 5 or w.field_name != name:
            continue
        kind, ref = d.xref_get_key(w.xref, "Parent")
        require(
            kind == "xref" and not w.field_flags & 1,
            "This radio group is read-only or missing its parent field.",
        )
        key = w.on_state()
        require(
            isinstance(key, str) and re.fullmatch("[A-Za-z0-9_.-]{1,128}", key),
            "Unsupported radio state.",
        )
        opt = d.xref_get_key(w.xref, "FolioChoice")
        if value == key or opt == ("string", value):
            chosen = (w.xref, key)
        buttons.append((w.xref, int(ref.split()[0])))
    require(
        buttons and (chosen or value in ("", "Off")),
        "Choose one of the available radio options.",
    )
    for x, parent in buttons:
        d.xref_set_key(x, "V", "null")
        d.xref_set_key(
            x, "AS", "/" + chosen[1] if chosen and chosen[0] == x else "/Off"
        )
        d.xref_set_key(parent, "V", "/" + chosen[1] if chosen else "/Off")


def icon(d, x, box, path):
    from PIL import Image, ImageOps
    from objectops import image_ref, allocate
    from tasks import file

    with Image.open(file(path)) as im:
        require(im.width * im.height <= 50000000, "Use a smaller image.")
        im.thumbnail((2300, 2300), Image.Resampling.LANCZOS)
        im = ImageOps.exif_transpose(im).convert("RGBA")
    image = image_ref(d, im)
    width, height = box.width, box.height
    scale = min(width / im.width, height / im.height)
    w, h = im.width * scale, im.height * scale
    appearance = allocate(
        d,
        f"<</Type /XObject /Subtype /Form /BBox [0 0 {width:.4f} {height:.4f}] /Resources <</XObject <</Photo {image} 0 R>>>>>>",
    )
    d.update_stream(
        appearance,
        f"q {w:.4f} 0 0 {h:.4f} {(width - w) / 2:.4f} {(height - h) / 2:.4f} cm /Photo Do Q".encode(
            "ascii"
        ),
    )
    d.xref_set_key(x, "AP", f"<</N {appearance} 0 R>>")
    d.xref_set_key(x, "MK/I", f"{appearance} 0 R")
    d.xref_set_key(x, "MK/TP", "1")
    d.xref_set_key(x, "FolioImageButton", "true")


def control(d, x):
    kind = d.xref_get_key(x, "A/S")[1]
    if kind == "/GoTo":
        dest = d.xref_get_key(x, "A/D")[1]
        match = re.match(r"\[\s*(\d+)\s+\d+\s+R\b", dest)
        if match:
            index = next(
                (i for i in range(len(d)) if d.page_xref(i) == int(match[1])), None
            )
            if index is not None:
                return "page", index
    if kind == "/ResetForm" and all(
        d.xref_get_key(x, "A/" + k)[0] == "null" for k in ("Fields", "Flags")
    ):
        return "reset", None
    if kind == "/Hide":
        how, name = d.xref_get_key(x, "A/T")
        if how == "string":
            return "visibility", (name, d.xref_get_key(x, "A/H")[1] != "false")
    if kind == "null" and d.xref_get_key(x, "FolioImageButton") == ("bool", "true"):
        return "image", None
    return "unsupported", None


def click(w, j, x):
    from PySide6.QtWidgets import QFileDialog
    import desktop as D, studio as S

    cmd, value = control(w.doc, x)
    if cmd == "page":
        return w.view.go(value)
    if cmd == "reset":
        if D.confirm(
            "Reset responses",
            "Restore the default values in the editable fields of this form?",
        ):
            w.change("formreset", {}, j)
    elif cmd == "visibility":
        name, hidden = value
        title = "Hide field" if hidden else "Show field"
        if D.confirm(title, f"{title} “{name}” in this document?"):
            w.change("fieldvisibility", dict(field=name, hidden=hidden), j)
    elif cmd == "image":
        path = QFileDialog.getOpenFileName(
            w,
            "Choose a picture for this field",
            "",
            "Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)",
        )[0]
        if path:
            S.launch(w, "replacebuttonimage", dict(path=path, xref=x, page_index=j))
    else:
        w.notice(
            "No supported local action. Filer does not run PDF scripts or open external destinations from form buttons."
        )


def visibility(d, name, hidden):
    from formsplus import widgets

    matches = 0
    for p, w in widgets(d):
        if w.field_name != name:
            continue
        how, s = d.xref_get_key(w.xref, "F")
        flags = int(s) if how == "int" else 4
        d.xref_set_key(w.xref, "F", str(flags | 2 if hidden else flags & ~(2 | 32)))
        matches += 1
    require(matches, "Field not found.")


def visible(d, w):
    typ, val = d.xref_get_key(w.xref, "F")
    return typ != "int" or not int(val) & (1 | 2 | 32)


def clear_photos(d):
    from formsplus import widgets
    from objectops import allocate

    for p, w in widgets(d):
        if w.field_type != 1 or d.xref_get_key(w.xref, "FolioImageButton") != (
            "bool",
            "true",
        ):
            continue
        blank = allocate(
            d, "<</Type/XObject/Subtype/Form/BBox[0 0 1 1]/Resources<<>>>>"
        )
        d.update_stream(blank, b"q Q\n")
        d.xref_set_key(w.xref, "AP", f"<</N {blank} 0 R>>")
        d.xref_set_key(w.xref, "MK", "<<>>")
