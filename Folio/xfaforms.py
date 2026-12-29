# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read static XFA layouts and data without executing XFA scripts."""

from collections import defaultdict
import re
from lxml import etree as et
from tasks import f, require, report, place, pdf


def length(value):
    m = re.fullmatch(
        r"([+-]?\d+(?:\.\d*)?|[+-]?\.\d+)(mm|cm|in|pt|px)?",
        (value or "0").strip().lower(),
    )
    if not m:
        return None
    return (
        float(m[1])
        * {None: 1, "mm": 72 / 25.4, "cm": 72 / 2.54, "in": 72, "pt": 1, "px": 0.75}[
            m[2]
        ]
    )


def name(el):
    return et.QName(el).localname if isinstance(el.tag, str) else ""


def children(el, node):
    return [x for x in el if name(x) == node]


def first(el, node):
    items = children(el, node)
    return items[0] if items else None


def value(el):
    return "".join(el.itertext()).strip() if el is not None else ""


def packets(d):
    typ, references = d.xref_get_key(d.pdf_catalog(), "AcroForm/XFA")
    require(typ in ("array", "xref"), "No XFA packets were found.")
    keys = re.findall(r"(\d+)\s+\d+\s+R", references)
    parts = []
    total = 0
    for key in keys:
        if not d.xref_is_stream(int(key)):
            continue
        buf = d.xref_stream(int(key))
        total += len(buf)
        require(total < 32 * 1024 * 1024, "XFA packets exceed 32 MB.")
        parts.append(buf)

    def parse(buf):
        parser = et.XMLParser(
            no_network=True, resolve_entities=False, huge_tree=False, recover=False
        )
        obj = et.fromstring(buf, parser)
        require(
            not obj.getroottree().docinfo.doctype,
            "This form contains unsupported document type definitions.",
        )
        return obj

    try:
        return [parse(b"".join(parts))]
    except et.XMLSyntaxError:
        result = []
        for part in parts:
            try:
                result.append(parse(part))
            except et.XMLSyntaxError:
                continue
        return result


def extract(d):
    templates = []
    answers = defaultdict(list)
    for root in packets(d):
        for el in root.iter():
            if name(el) == "template":
                templates.append(el)
            if name(el) == "datasets":
                for node in el.iterdescendants():
                    if not len(node) and name(node):
                        answers[name(node)].append(value(node))
    counters = defaultdict(int)
    fields = []
    skipped = []
    for template in templates:
        for item in template.iter():
            if name(item) != "field":
                continue
            key = item.get("name", "").strip()
            ancestors = [
                x
                for x in item.iterancestors()
                if name(x) in ("subform", "area", "pageArea", "contentArea")
            ]
            ui = first(item, "ui")
            kind = (
                next(
                    (name(x) for x in ui if name(x) and name(x) != "extras"), "textEdit"
                )
                if ui is not None
                else "textEdit"
            )
            control = {
                "textEdit": "Text",
                "numericEdit": "Text",
                "dateTimeEdit": "Date",
                "signature": "Signature",
                "choiceList": "Dropdown",
                "checkButton": "Checkbox",
            }.get(kind)
            if (
                not key
                or not control
                or any(
                    x.get("presence") in ("hidden", "invisible", "inactive")
                    for x in [item] + ancestors
                )
            ):
                skipped.append(key or "(unnamed)")
                continue
            if ui is not None:
                if (
                    control == "Dropdown"
                    and first(ui, "choiceList").get("open") == "always"
                ):
                    control = "List"
            n = counters[key]
            counters[key] += 1
            label = value(first(item, "caption")) or key
            selected = (
                answers[key][n]
                if len(answers[key]) > n
                else value(first(item, "value"))
            )
            items = first(item, "items")
            options = [value(x) for x in items if value(x)] if items is not None else []
            if control in ("List", "Dropdown") and not options:
                control = "Text"
            if control == "Checkbox" and options:
                selected = "Yes" if selected == options[0] else "Off"
            valid = first(item, "validate")
            required = valid is not None and valid.get("nullTest") == "error"
            box = None
            if (
                item.get("w")
                and item.get("h")
                and all(x.get("layout", "position") == "position" for x in ancestors)
            ):
                dx = [length(x.get("x")) for x in [item] + ancestors]
                dy = [length(x.get("y")) for x in [item] + ancestors]
                w = length(item.get("w"))
                h = length(item.get("h"))
                if None not in dx + dy + [w, h] and w > 4 and h > 4:
                    x = sum(dx)
                    y = sum(dy)
                    b = f.Rect(x, y, x + w, y + h)
                    cap = first(item, "caption")
                    if cap is not None:
                        reserve = length(cap.get("reserve")) or 0
                        part = cap.get("placement", "left")
                        if part == "left":
                            b.x0 += reserve
                        elif part == "right":
                            b.x1 -= reserve
                        elif part == "top":
                            b.y0 += reserve
                        elif part == "bottom":
                            b.y1 -= reserve
                    if min(b.width, b.height) > 4:
                        box = b
            fields.append(
                dict(
                    key=key if not n else key + "_" + str(n + 1),
                    label=label,
                    kind=control,
                    choices=options,
                    value=selected,
                    box=box,
                    required=required,
                    locked=item.get("access") == "readOnly",
                )
            )
            require(len(fields) <= 2000, "This template is too large to reconstruct.")
    require(fields, "No supported XFA fields found.")
    return fields, skipped


def run(d, a):
    from formsplus import add, fill

    fields, skipped = extract(d)
    notice = f"{len(fields)} eligible fields. {len(skipped)} skipped. Scripts, prior signatures, repeating layouts and dynamic rules are omitted."
    if a["mode"] == "Inspect":
        return report(
            notice
            + "\n\n"
            + "\n".join(
                f"{r['key']}    {r['kind']}    {'fixed' if r['box'] else 'flowed'}    {r['label']}"
                for r in fields
            )
            + ("\n\nSkipped\n" + "\n".join(skipped) if skipped else "")
        )
    positioned = a["mode"] == "Keep fixed layout"
    q = f.open()
    if positioned:
        require(
            len(d) == 1
            and not d[0].rotation
            and all(r["box"] and d[0].rect.contains(r["box"]) for r in fields),
            "Use a single unrotated fixed page with measured fields, or choose Build static AcroForm.",
        )
        require(
            all(
                not r["box"].intersects(t["box"])
                for i, r in enumerate(fields)
                for t in fields[:i]
            ),
            "Overlapping field boxes detected. Choose Build static AcroForm.",
        )
        p = q.new_page(width=d[0].rect.width, height=d[0].rect.height)
        if d[0].get_contents():
            p.show_pdf_page(p.rect, d, 0)
        notice += " The original printed page is the background. Check that its labels and blank areas align."
    responses = {}
    settings = {}
    for index, r in enumerate(fields):
        if positioned:
            box = r["box"]
        else:
            if index % 16 == 0:
                p = q.new_page()
            y = 42 + index % 16 * 46
            place(p, (34, y, 243, y + 33), r["label"])
            box = f.Rect(253, y, 543, y + 31)
        if r["kind"] == "Checkbox":
            box = f.Rect(
                box.x0,
                box.y0,
                box.x0 + min(19, box.width),
                box.y0 + min(19, box.height),
            )
        ref = add(p, box, r["key"], r["kind"], r["choices"], r["label"])
        if r["kind"] != "Signature":
            responses[r["key"]] = r["value"]
        settings[ref] = int(r["locked"]) | 2 * int(r["required"])
    fill(q, responses)
    for ref, flags in settings.items():
        if flags:
            kind, val = q.xref_get_key(ref, "Ff")
            q.xref_set_key(ref, "Ff", str(flags | (int(val) if kind == "int" else 0)))
    if a["mode"] == "Flatten responses":
        q.bake()
    return pdf(q, "Recreated form.pdf", notice, copy=True)
