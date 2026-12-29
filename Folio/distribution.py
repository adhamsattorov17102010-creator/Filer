# SPDX-License-Identifier: AGPL-3.0-or-later
"""Review effective field flags and apply changes to a complete named field."""

from tasks import f, require, rows, pdf, json
from collections import defaultdict


def groups(d):
    from formsplus import widgets

    result = defaultdict(list)
    for p, w in widgets(d):
        if w.field_name and w.field_type not in (1, 6):
            result[w.field_name].append(
                (
                    p.number + 1,
                    w.xref,
                    int(w.field_flags),
                    w.field_type_string,
                    w.field_label or "",
                    list(w.rect),
                )
            )
    return result


def excluded(d):
    return {
        k
        for k, items in groups(d).items()
        if any(r[2] & 4 or r[2] & 8192 and r[3] == "Text" for r in items)
    }


def shareable(d, values=None):
    if values is None:
        from formlogic import values as get_values

        values = get_values(d)
    skip = excluded(d)
    return {k: v for k, v in values.items() if k not in skip}


def change_barcode(d):
    import formqr

    if not formqr.enabled(d):
        return 0
    ok = shareable(d)
    changes = 0
    for page in d:
        for x in page.get_contents():
            kind, raw = d.xref_get_key(x, formqr.KEY)
            if kind != "string":
                continue
            link = json.loads(raw)
            kept = [k for k in link["fields"] if k in ok]
            if kept == link["fields"]:
                continue
            changes += 1
            if kept:
                link["fields"] = kept
                d.xref_set_key(
                    x, formqr.KEY, f.get_pdf_str(json.dumps(link, ensure_ascii=True))
                )
                formqr.write(d, page, x, link, ok)
            else:
                d.update_stream(x, b"q Q\n")
                d.xref_set_key(x, formqr.KEY, "null")
    return changes


def owner(doc, ref):
    # A terminal field may hold several widget children (e.g. a radio group).
    kind, val = doc.xref_get_key(ref, "Parent")
    if kind == "xref" and doc.xref_get_key(ref, "T")[0] == "null":
        return int(val.split()[0])
    return ref


def distribute(d, a):
    import formlogic

    grouped = groups(d)
    require(grouped, "This PDF has no ordinary response fields.")
    if "records" not in a:
        chosen = set(i + 1 for i in range(len(d)))
        if a["pages"]:
            from tasks import ids

            chosen = set(i + 1 for i in ids(d, a))
        result = []
        values = formlogic.values(d)
        for name, items in grouped.items():
            visible = [r for r in items if r[0] in chosen]
            if not visible:
                continue
            pg, x, flags, kind, tip, box = visible[0]

            def flag(bit):
                marked = {bool(r[2] & bit) for r in items}
                return "Mixed" if len(marked) > 1 else ("Yes" if marked.pop() else "No")

            missing = any(v[2] & 2 for v in items) and (
                not values.get(name, "").strip()
                or (kind in ("RadioButton", "CheckBox") and values.get(name) == "Off")
            )
            confidential = bool(flags & 8192 and kind == "Text")
            if a["mode"] == "Check required fields" and (not missing or confidential):
                continue
            status = (
                "Password"
                if confidential
                else ("Required value missing" if missing else "Ready")
            )
            if any(v[2] & 3 == 3 for v in items):
                status = "Review read-only + required"
            result.append(
                [
                    pg,
                    name,
                    kind,
                    flag(1),
                    flag(2),
                    flag(4),
                    len(items),
                    tip,
                    status,
                    box,
                ]
            )
        editable = a["mode"] == "Change settings"
        if not result and a["mode"] == "Check required fields":
            from tasks import report

            return report(
                "No unfilled ordinary required fields in this range. Inspect signatures and password fields separately."
            )
        require(result, "No fields in this page range.")
        return rows(
            "Page|Field|Type|Read only|Required|Do not export|Widgets|Tooltip|Status",
            result,
            "Preview changes" if editable else "",
            editable=[7] if editable else [],
            checked=False,
            keepFiltered=True,
            note="Existing flags are shown. Changes apply to every widget with the same field name, including other pages. Blank tooltips are kept. Check all intended rows before preview.",
        )
    require(
        a["mode"] == "Change settings" and a["records"], "Select the fields to update."
    )
    changed = []
    for row in a["records"]:
        name = row[1]
        require(name in grouped, "A field changed. Review the form again.")
        for pg, x, flags, kind, tip, box in grouped[name]:
            before = flags
            for field, bit in [("read_only", 1), ("required", 2), ("no_export", 4)]:
                if a[field] == "Yes":
                    flags |= bit
                elif a[field] == "No":
                    flags &= ~bit
            own = owner(d, x)
            if flags != before:
                d.xref_set_key(own, "Ff", str(flags))
                if own != x and d.xref_get_key(x, "Ff")[0] != "null":
                    d.xref_set_key(x, "Ff", str(flags))
                changed.append(name)
            if row[7].strip() and row[7] != grouped[name][0][4]:
                d.xref_set_key(own, "TU", f.get_pdf_str(row[7].strip()))
                if own != x and d.xref_get_key(x, "TU")[0] != "null":
                    d.xref_set_key(x, "TU", f.get_pdf_str(row[7].strip()))
                changed.append(name)
    require(changed, "Choose a flag change or edit a tooltip first.")
    count = change_barcode(d)
    note = f"Updated {len(set(changed))} named fields. Do not export leaves visible data in the PDF. Review static copies and old QR codes before sharing."
    if count:
        note += f" Updated or cleared {count} linked QR codes."
    return pdf(d, "Distribution copy.pdf", note, copy=True)
