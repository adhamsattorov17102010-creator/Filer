# SPDX-License-Identifier: AGPL-3.0-or-later
"""Text selection and reversible edits of newly inserted page content."""

import json, math, secrets
import folio as F
from folio import f, require


def page_lines(p):
    """Read individual character positions once per gesture, in page coordinates."""
    lines = []
    raw = p.get_text(
        "rawdict", sort=True, flags=f.TEXTFLAGS_RAWDICT & ~f.TEXT_PRESERVE_IMAGES
    )
    matrix = p.rotation_matrix
    for block in raw["blocks"]:
        for line in block.get("lines", []):
            chars = []
            for span in line["spans"]:
                for ch in span.get("chars", []):
                    chars.append((ch["c"], f.Rect(ch["bbox"]) * matrix))
            if chars:
                rect = f.Rect(line["bbox"]) * matrix
                lines.append((rect, chars))
    return lines


def distance(r, x, y):
    return max(r.x0 - x, x - r.x1, 0) ** 2 + max(r.y0 - y, y - r.y1, 0) ** 2


def pick(lines, x, y, snap=False):
    if not lines:
        return
    idx = min(range(len(lines)), key=lambda i: distance(lines[i][0], x, y))
    r, chars = lines[idx]
    if not snap and distance(r, x, y) > max(9, min(25, r.height) * 0.5) ** 2:
        return
    k = min(range(len(chars)), key=lambda i: distance(chars[i][1], x, y))
    return idx, k


def selection(lines, start, end, whole=False):
    if not lines:
        return "", []
    if whole:
        a, b = (0, 0), (len(lines) - 1, len(lines[-1][1]) - 1)
    else:
        a = pick(lines, *start)
        b = pick(lines, *end, snap=True)
        if not a or not b:
            return "", []
        if b < a:
            a, b = b, a
        if a == b:
            data = lines[a[0]][1]
            x = y = a[1]
            while x > 0 and not data[x - 1][0].isspace():
                x -= 1
            while y < len(data) - 1 and not data[y + 1][0].isspace():
                y += 1
            a, b = (a[0], x), (a[0], y)
    result = []
    areas = []
    for i in range(a[0], b[0] + 1):
        chars = lines[i][1][
            (a[1] if i == a[0] else 0) : (b[1] + 1 if i == b[0] else None)
        ]
        if not chars:
            continue
        text = "".join(ch for ch, r in chars)
        if not text.strip():
            continue
        r = f.Rect(chars[0][1])
        for _, cr in chars[1:]:
            r |= cr
        result.append(text.rstrip())
        areas.append(list(r))
    return "\n".join(result), areas


def union(boxes):
    r = f.Rect(boxes[0])
    for box in boxes[1:]:
        r |= f.Rect(box)
    return list(r)


def tag(p, ref, props):
    # Keep geometry and styling on the PDF stream. Text lives only in the actual page content.
    props["id"] = secrets.token_hex(10)
    p.parent.xref_set_key(
        ref, "FolioElement", f.get_pdf_str(json.dumps(props, separators=(",", ":")))
    )


def elements(p):
    for ref in reversed(p.get_contents()):
        try:
            typ, s = p.parent.xref_get_key(ref, "FolioElement")
            if typ != "string" or len(s) > 2048:
                continue
            props = json.loads(s)
            if props["rot"] != p.rotation or props.get("type") not in ("text", "image"):
                continue
            if not isinstance(props["id"], str) or len(props["id"]) != 20:
                continue
            if len(props["box"]) != 4 or not all(
                math.isfinite(x) for x in props["box"]
            ):
                continue
            if props["type"] == "text" and (
                props.get("font")
                not in ("sans", "bold", "italic", "bolditalic", "serif", "mono")
                or not 1 <= props["size"] <= 400
            ):
                continue
            yield ref, props
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            continue


def hit(p, x, y, kind=None):
    for ref, props in elements(p):
        if kind and props["type"] != kind:
            continue
        if f.Point(x, y) in (f.Rect(props["box"]) + (-2, -2, 2, 2)):
            return props


def get_element(p, uid):
    pair = next(((ref, d) for ref, d in elements(p) if d["id"] == uid), None)
    require(pair, "This element changed. Select it again.")
    return pair


def remove(p, uid):
    ref, info = get_element(p, uid)
    keep = [x for x in p.get_contents() if x != ref]
    p.parent.xref_set_key(
        p.xref, "Contents", "[" + " ".join(f"{x} 0 R" for x in keep) + "]"
    )
    return info


def read_block(p, item):
    # Render only this element into the text extractor so underlying material remains untouched.
    with f.open() as d:
        d.insert_pdf(
            p.parent,
            from_page=p.number,
            to_page=p.number,
            annots=False,
            links=False,
            widgets=False,
        )
        page = d[0]
        ref, _ = get_element(page, item["id"])
        page.set_contents(ref)
        lines = page.get_text("dict", flags=f.TEXTFLAGS_DICT & ~f.TEXT_PRESERVE_IMAGES)[
            "blocks"
        ]
        rows = {}
        for block in lines:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    at = f.Point(span["origin"]) * page.rotation_matrix
                    n = round((at.y - item["at"][1]) / max(1, item["advance"]))
                    require(0 <= n < 20000, "Text coordinates have changed.")
                    rows[n] = rows.get(n, "") + span["text"]
        require(rows, "This element no longer has editable text.")
        return "\n".join(rows.get(i, "") for i in range(max(rows) + 1))


def write_block(p, pt, a, angle, path):
    shape = p.new_shape()
    font = f.Font(fontfile=str(path))
    origin = f.Point(pt)
    dx, dy = {0: (0, 1), 90: (1, 0), 180: (0, -1), 270: (-1, 0)}[angle]
    anchor = origin * p.rotation_matrix
    width = 0
    last = 0
    for n, row in enumerate(a["text"].split("\n")):
        if not row:
            continue
        point = f.Point(
            origin.x + dx * n * a["advance"], origin.y + dy * n * a["advance"]
        )
        width = max(width, font.text_length(row, fontsize=a["size"]))
        last = n
        shape.insert_text(
            point,
            row,
            fontsize=a["size"],
            fontname="Folio" + a["font"],
            fontfile=str(path),
            color=F.color(a["color"]),
            rotate=angle,
        )
    shape.commit()
    area = [
        anchor.x,
        anchor.y - a["size"],
        anchor.x + width,
        anchor.y + last * a["advance"] + 0.3 * a["size"],
    ]
    tag(
        p,
        p.get_contents()[-1],
        dict(
            type="text",
            rot=p.rotation,
            box=area,
            at=list(anchor),
            font=a["font"],
            size=a["size"],
            color=a["color"],
            advance=a["advance"],
        ),
    )


def add_image(p, r, raw):
    p.insert_image(r, stream=raw, rotate=p.rotation)
    tag(
        p,
        p.get_contents()[-1],
        dict(type="image", box=list(r * p.rotation_matrix), rot=p.rotation),
    )


def transform(p, a):
    ref, info = get_element(p, a["element"])
    start = f.Rect(info["box"])
    target = f.Rect(a["dest"])
    require(
        min(target.width, target.height) > 1 and target.intersects(p.rect),
        "Keep the object on the page.",
    )
    if info["type"] == "text":
        content = read_block(p, info)
        data = dict(info, text=content)
        at = f.Point(info["at"]) + f.Point(target.x0 - start.x0, target.y0 - start.y0)
        remove(p, info["id"])
        data.update(live=True, at=list(at))
        F.live_write(p, at * p.derotation_matrix, data, p.rotation)
    else:
        old = start * p.derotation_matrix * ~p.transformation_matrix
        new = target * p.derotation_matrix * ~p.transformation_matrix
        matrix = old.torect(new)
        stream = p.parent.xref_stream(ref)
        newref = p.parent.get_new_xref()
        p.parent.update_object(newref, "<<>>")
        p.parent.update_stream(
            newref,
            ("q\n" + " ".join("%.8f" % v for v in matrix) + " cm\n").encode()
            + stream
            + b"\nQ\n",
        )
        refs = [newref if x == ref else x for x in p.get_contents()]
        p.parent.xref_set_key(
            p.xref, "Contents", "[" + " ".join(f"{x} 0 R" for x in refs) + "]"
        )
        tag(p, newref, dict(type="image", box=list(target), rot=p.rotation))


def erase(p, points):
    allowed = {
        "Line",
        "Circle",
        "Square",
        "Ink",
        "Underline",
        "Highlight",
        "StrikeOut",
        "Polygon",
        "PolyLine",
        "Squiggly",
    }
    points = [f.Point(q) * p.derotation_matrix for q in points]
    gone = []
    for a in p.annots():
        if a.type[1] not in allowed:
            continue
        rect = a.rect + (-2, -2, 2, 2)
        if any(q in rect for q in points):
            gone.append(a.xref)
    return gone


def snap_point(begin, end, tool):
    x, y = begin
    u, v = end
    if tool in ("rectangle", "ellipse", "triangle"):
        size = max(abs(u - x), abs(v - y))
        return x + math.copysign(size, u - x), y + math.copysign(size, v - y)
    if tool in ("line", "arrow"):
        angle = round(math.atan2(v - y, u - x) / (math.pi / 4)) * (math.pi / 4)
        length = math.hypot(u - x, v - y)
        return x + length * math.cos(angle), y + length * math.sin(angle)
    return end
