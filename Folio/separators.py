# SPDX-License-Identifier: AGPL-3.0-or-later
"""Generate and inspect local QR separator sheets."""

from tasks import *


def inspect(d, chosen, a):
    import zxingcpp as z

    found = []
    for j, i in enumerate(chosen, 1):
        print(
            "@progress Checking divider",
            j,
            "of",
            len(chosen),
            file=sys.stderr,
            flush=True,
        )
        p = d[i]
        match = None
        scan_area = f.Rect(a["area"]) & p.rect if a.get("area") else p.rect
        if scan_area.is_empty:
            continue
        for dpi in (120, 265):
            img = pixels(p, dpi, scan_area, False).convert("L")
            if dpi > 120:
                img = ImageOps.autocontrast(img, cutoff=0)
            codes = z.read_barcodes(
                img, formats=z.BarcodeFormat.QRCode, try_rotate=True, try_invert=True
            )
            codes = sorted(
                codes, key=lambda c: (c.position.top_left.y, c.position.top_left.x)
            )
            match = next(
                (c for c in codes if c.text and c.text.startswith(a["prefix"])), None
            )
            if match:
                break
        if not match:
            continue
        pos = match.position
        x = [
            p.x
            for p in [pos.top_left, pos.top_right, pos.bottom_left, pos.bottom_right]
        ]
        y = [
            p.y
            for p in [pos.top_left, pos.top_right, pos.bottom_left, pos.bottom_right]
        ]
        sx = scan_area.width / img.width
        sy = scan_area.height / img.height
        box = (
            f.Rect(
                scan_area.x0 + min(x) * sx,
                scan_area.y0 + min(y) * sy,
                scan_area.x0 + max(x) * sx,
                scan_area.y0 + max(y) * sy,
            )
            * p.derotation_matrix
        )
        label = (
            safe(match.text[len(a["prefix"]) :].strip())
            if a.get("code_titles")
            else f"Section {len(found) + 1}"
        )
        found.append([i + 1, label, match.text[:320], list(box)])
    require(found, "No matching QR dividers found. Check the prefix and scan area.")
    return found


def sheets(a):
    from formsplus import qr

    names = [s.strip() for s in a["names"].splitlines() if s.strip()]
    require(1 <= len(names) <= 500, "Use 1–500 lines, one section name per line.")
    doc = f.open()
    for i, name in enumerate(names, 1):
        payload = a["prefix"] + name
        require(
            len(payload.encode("utf8")) <= 255,
            "Shorten the divider name to 255 bytes or less.",
        )
        p = doc.new_page(width=595, height=842)
        p.draw_line((56, 83), (539, 83), color=(0.68, 0.75, 0.82), width=0.7)
        place(
            p,
            (56, 45, 529, 79),
            f"FILER     /     SEPARATOR SHEET     {i:03}",
            11,
            "#476277",
        )
        place(p, (44, 124, 551, 241), name, 24, "#162438", "center")
        p.insert_image((158, 259, 437, 538), stream=qr(payload))
        place(
            p,
            (62, 585, 533, 662),
            "Place this sheet before the first page of the section.",
            13,
            "#38536a",
            "center",
        )
        if a["prefix"]:
            place(
                p,
                (62, 721, 533, 779),
                "QR prefix     " + a["prefix"],
                10,
                "#476277",
                "center",
            )
    return pdf(
        doc,
        "Divider sheets.pdf",
        "Print at actual size and place each divider before its section. Review detected QR matches before splitting.",
        copy=True,
    )
