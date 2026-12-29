# SPDX-License-Identifier: AGPL-3.0-or-later
"""Local document comparison, page labels, form preparation and review tools."""

import json, difflib, re, hashlib
import folio as F
from folio import f, require


def rendered(p):
    from PIL import Image

    s = min(1.6, 1050 / max(p.rect.width, p.rect.height))
    px = p.get_pixmap(matrix=f.Matrix(s, s), colorspace=f.csRGB)
    return Image.frombytes("RGB", (px.width, px.height), px.samples)


def page_key(p, vis):
    raw = " ".join(p.get_text(sort=True).split())
    if raw or not vis:
        return hashlib.sha256(raw.encode()).digest()
    s = 100 / max(p.rect.width, p.rect.height)
    return hashlib.sha256(p.get_pixmap(matrix=f.Matrix(s, s)).samples).digest()


def changed_area(p, q):
    from PIL import ImageChops

    a = rendered(p)
    b = rendered(q)
    if a.size != b.size or any(abs(v - w) > 0.2 for v, w in zip(p.rect, q.rect)):
        return ("Page dimensions changed", None)
    diff = ImageChops.difference(a, b)
    mask = diff.convert("L").point(lambda x: 255 if x >= 12 else 0)
    bbox = mask.getbbox()
    if bbox is None:
        return "", None
    pct = 100 * mask.histogram()[255] / (a.width * a.height)
    return (
        "Visible changes in "
        + (f"{pct:.1f}%" if pct >= 0.1 else "under 0.1%")
        + " of pixels",
        [round(v / d, 5) for v, d in zip(bbox, a.size + a.size)],
    )


def text_changes(p, q):
    a = p.get_text(sort=True).split()
    b = q.get_text(sort=True).split()
    if a == b:
        return ""

    def snippet(arr):
        val = " ".join(arr[:25])
        return val[:190] + ("…" if len(val) > 190 or len(arr) > 25 else "")

    changes = []
    for k, i, j, u, v in difflib.SequenceMatcher(None, a, b).get_opcodes():
        if k == "equal":
            continue
        if len(changes) >= 40:
            changes.append(
                "More text changes on this page. Review the two pages together."
            )
            break
        if i < j:
            changes.append("− " + snippet(a[i:j]))
        if u < v:
            changes.append("+ " + snippet(b[u:v]))
    return "\n".join(changes)


def compare_report(a, b, options, send):
    vis = options.get("visual", True)
    send("start", total=len(a) + len(b))
    allkeys = []
    step = 0
    for doc in (a, b):
        keys = []
        for idx, p in enumerate(doc):
            step += 1
            send("page", page=idx + 1, step=step)
            keys.append(page_key(p, vis))
        allkeys.append(keys)
    pairs = []
    for op, i, j, u, v in difflib.SequenceMatcher(
        None, *allkeys, autojunk=False
    ).get_opcodes():
        for count in range(max(j - i, v - u)):
            pairs.append(
                (
                    i + count if i + count < j else None,
                    u + count if u + count < v else None,
                )
            )
    report = []
    send("start", total=len(pairs))
    for ix, (i, j) in enumerate(pairs, 1):
        index = (j if i is None else i) + 1
        send("page", page=index, step=ix)
        area = None
        if i is None:
            kind = "Added page"
            details = "Only in the second document."
        elif j is None:
            kind = "Removed page"
            details = "Only in the first document."
        else:
            p, q = a[i], b[j]
            t = text_changes(p, q)
            msg, area = changed_area(p, q) if vis else ("", None)
            if not t and not msg:
                continue
            kind = "Text changed" if t else "Appearance changed"
            details = "\n".join(x for x in (msg, t) if x)
        report.append(dict(a=i, b=j, kind=kind, body=details, area=area))
    send("done", page=len(a), step=len(pairs))
    return json.dumps(
        dict(rows=report, first=len(a), second=len(b), visual=vis), ensure_ascii=False
    ).encode()


def labels(doc, a):
    prefix = a["prefix"]
    suffix = a.get("suffix", "")
    start = int(a.get("start", 1))
    digits = int(a.get("digits", 0))
    require(
        0 <= start < 10**10 and 0 <= digits <= 12,
        "Check the starting number and digit count (0–12).",
    )
    fs = float(a["size"])
    require(4 <= fs <= 120, "Use a size between 4 and 120 pt.")
    at = a["at"].lower()
    font = f.Font(fontfile=F.fontpath()) if F.fontpath() else f.Font("helv")
    for n, idx in enumerate(F.pages(a.get("range", ""), len(doc))):
        p = doc[idx]
        w, h = p.rect.width, p.rect.height
        require(min(w, h) > 42, "The page is too small to add a label.")
        s = (
            prefix + str(n + start).zfill(digits) + suffix
            if a.get("bates")
            else prefix.replace("{page}", str(idx + 1)).replace(
                "{total}", str(len(doc))
            )
        )
        require(s.strip(), "Enter some text.")
        size = min(fs, (w - 34) / max(1, font.text_length(s, fontsize=1)), h * 0.2)
        require(size >= 3, "This label is too long for the page.")
        width = font.text_length(s, fontsize=size)
        x = 17 if "left" in at else w - width - 17 if "right" in at else (w - width) / 2
        y = 12 + size if "top" in at else h - 15 - size * 0.2
        p.insert_text(
            f.Point(x, y) * p.derotation_matrix,
            s,
            fontname="FolioLabel" if F.fontpath() else "helv",
            fontfile=F.fontpath(),
            fontsize=size,
            rotate=p.rotation,
            color=(0.16, 0.18, 0.23),
        )


def find_redactions(doc, q, subset):
    require(bool(q.strip()), "Enter a term or phrase.")
    matches = []
    for i in F.pages(subset, len(doc)):
        p = doc[i]
        for r in p.search_for(q.strip()):
            matches.append([i, list(r)])
            require(len(matches) <= 5000, "Too many matches. Choose a smaller range.")
    return matches


def redact_matches(doc, matches):
    require(matches, "No matches selected.")
    for i in sorted(set(a[0] for a in matches)):
        p = doc[i]
        require(
            not any(p.annots(types=(f.PDF_ANNOT_REDACT,))),
            "This page contains existing redaction marks. Review them first.",
        )
        for j, r in matches:
            if j == i:
                p.add_redact_annot(f.Rect(r), fill=(0, 0, 0))
        p.apply_redactions(images=2, graphics=2)


def detect_fields(doc, subset):
    # Restrict detection to empty vector rectangles, ruled blanks and underscores.
    boxes = []
    for i in F.pages(subset, len(doc)):
        p = doc[i]
        used = [w.rect for w in p.widgets()]
        words = p.get_text("words")

        def add(r, kind):
            if r.is_empty or r.is_infinite or min(r.x0, r.y0) < 0:
                return
            if any(r.intersects(o) for o in used):
                return
            if any(r.intersects(f.Rect(w[:4])) and w[4].strip("_") for w in words):
                return
            used.append(r)
            boxes.append([i, list(r), kind])
            require(
                len(boxes) <= 500, "Too many candidate fields. Narrow the page range."
            )

        for drawing in p.get_drawings():
            for item in drawing["items"]:
                if item[0] == "re":
                    r = item[1]
                    if 8 <= r.width <= 24 and 0.83 <= r.height / r.width <= 1.18:
                        add(r, "check")
                    elif 50 <= r.width <= 500 and 12 <= r.height <= 44:
                        add(r, "text")
                elif (
                    item[0] == "l"
                    and abs(item[1].y - item[2].y) < 0.5
                    and 60 <= abs(item[2].x - item[1].x) <= 260
                ):
                    x, y = item[1]
                    z = item[2].x
                    add(f.Rect(min(x, z), y - 17, max(x, z), y), "text")
        for word in words:
            if re.fullmatch(r"_{4,}", word[4]):
                r = f.Rect(word[:4])
                r.y0 = r.y1 - max(16, r.height)
                add(r, "text")
    return boxes


def prepare(doc, boxes):
    names = {w.field_name for p in doc for w in p.widgets()}
    for idx, (i, r, kind) in enumerate(boxes, 1):
        p = doc[i]
        w = f.Widget()
        w.field_type = (
            f.PDF_WIDGET_TYPE_CHECKBOX if kind == "check" else f.PDF_WIDGET_TYPE_TEXT
        )
        name = ("Check" if kind == "check" else "Text") + f"_{i + 1}_{idx}"
        while name in names:
            name += "_"
        names.add(name)
        w.field_name = name
        w.rect = f.Rect(r)
        w.border_width = 0
        w.text_fontsize = 0
        p.add_widget(w)
