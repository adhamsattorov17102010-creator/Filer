# SPDX-License-Identifier: AGPL-3.0-or-later
"""Printable vector QR codes bound to a fixed list of ordinary form fields."""

import json
from folio import f, require

KEY = "FolioQR"
FLAG = "FolioBarcodes"


def enabled(d):
    return d.xref_get_key(d.pdf_catalog(), FLAG) == ("bool", "true")


def write(d, p, ref, link, vals):
    import segno

    names = link["fields"]
    require(
        isinstance(names, list)
        and 0 < len(names) <= 256
        and all(k in vals for k in names),
        "A QR code references missing or protected fields. Review the linked fields.",
    )
    payload = "\n".join(
        (name + ": " if link["names"] else "") + vals[name] for name in names
    )
    require(
        len(payload.encode("utf-8")) <= 2200,
        "Use fewer or shorter form values in this QR code.",
    )
    code = segno.make(payload or " ", encoding="utf-8", micro=False, error="m")
    matrix = list(code.matrix_iter(border=4))
    n = len(matrix)
    box = f.Rect(link["box"]) & (p.rect * p.derotation_matrix)
    require(
        not box.is_empty and min(box.width, box.height) > 12, "Choose a larger QR area."
    )
    area = box * ~p.transformation_matrix
    side = min(area.width, area.height)
    x = area.x0 + (area.width - side) / 2
    y = area.y0 + (area.height - side) / 2
    scale = side / n
    paths = [
        f"q {scale:.7f} 0 0 {scale:.7f} {x:.6f} {y:.6f} cm 1 g 0 0 {n} {n} re f 0 g"
    ]
    for row, values in enumerate(matrix):
        start = None
        for col, pixel in enumerate(list(values) + [0]):
            if pixel and start is None:
                start = col
            elif not pixel and start is not None:
                paths.append(f"{start} {n - row - 1} {col - start} 1 re")
                start = None
    paths.append("f Q")
    d.update_stream(ref, ("\n".join(paths) + "\n").encode("ascii"), compress=True)


def add(d, p, box, a):
    from distribution import shareable

    vals = shareable(d)
    keys = list(
        dict.fromkeys(k.strip() for k in a["fields"].split(",") if k.strip())
    ) or list(vals)
    link = dict(box=list(box), fields=keys, names=bool(a["include_names"]))
    raw = json.dumps(link, ensure_ascii=True, separators=(",", ":"))
    require(len(raw) < 32768, "Select fewer form fields.")
    ref = d.get_new_xref()
    d.update_object(ref, "<<>>")
    write(d, p, ref, link, vals)
    p.wrap_contents()
    refs = p.get_contents() + [ref]
    d.xref_set_key(p.xref, "Contents", "[" + " ".join(f"{x} 0 R" for x in refs) + "]")
    if a.get("refresh", True):
        d.xref_set_key(d.pdf_catalog(), FLAG, "true")
        d.xref_set_key(ref, KEY, f.get_pdf_str(raw))


def refresh(d, vals):
    from distribution import shareable

    vals = shareable(d, vals)
    count = 0
    for p in d:
        for x in p.get_contents():
            kind, s = d.xref_get_key(x, KEY)
            if kind != "string":
                continue
            count += 1
            require(count <= 128 and len(s) < 32768, "Too many linked barcodes.")
            write(d, p, x, json.loads(s), vals)


def clear(d, remove=False):
    if not enabled(d):
        return
    for p in d:
        for x in p.get_contents():
            if d.xref_get_key(x, KEY)[0] != "string":
                continue
            if remove:
                d.update_stream(x, b"q Q\n")
            d.xref_set_key(x, KEY, "null")
    d.xref_set_key(d.pdf_catalog(), FLAG, "null")
