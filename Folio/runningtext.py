# SPDX-License-Identifier: AGPL-3.0-or-later
"""Recognize recurring printed text. Replace only confirmed source objects."""

from tasks import f, F, require, ids, rows, pdf, defaultdict, re, sys
import objectops


def candidates(d, a):
    kind = a["type"]
    require(
        kind in ("Header", "Footer", "Watermark"),
        "Select Header, Footer or Watermark to review printed text.",
    )
    needle = a.get("match", "").strip().casefold()
    grouped = defaultdict(set)
    options = []
    for i in ids(d, a):
        p = d[i]
        bounds = p.rect * p.derotation_matrix
        for trace in p.get_texttrace():
            if trace["type"] == 3 or not trace["chars"]:
                continue
            text = "".join(
                chr(c[0]) for c in trace["chars"] if 0 <= c[0] <= 0x10FFFF
            ).strip()
            if not text or len(text) > 260 or needle not in text.casefold():
                continue
            r = f.Rect(trace["bbox"])
            if r.is_empty:
                continue
            mid = (r.y0 + r.y1) / (2 * bounds.height)
            if kind == "Header" and mid > 0.16 or kind == "Footer" and mid < 0.84:
                continue
            if kind == "Watermark" and (
                not 0.18 < mid < 0.82
                or not needle
                and trace.get("opacity", 1) > 0.85
                and trace.get("size", 0) < 23
                and abs(trace["dir"][1]) < 0.05
            ):
                continue
            signature = re.sub(r"\d+", "#", " ".join(text.casefold().split()))
            key = (signature, round(mid * 18), round(trace["size"]))
            grouped[key].add(i)
            options.append((i, key, text, list(r)))
    records = []
    for i, key, txt, box in options:
        n = len(grouped[key])
        if n > 1 or needle:
            replacement = (
                a.get("content", "").replace("{page}", str(i + 1))
                if a["mode"].startswith("Replace")
                else ""
            )
            records.append([i + 1, txt, n, replacement, box])
    return records


def replace(p, b, text, size, color, opacity, dir):
    if not text:
        return
    require(F.fontpath(), "Install a font with Unicode support before replacing text.")
    font = f.Font(fontfile=F.fontpath())
    axis = f.Point(dir)
    length = abs(axis.x) * b.width + abs(axis.y) * b.height
    size = min(size, length / max(0.001, font.text_length(text, fontsize=1)))
    require(size >= 2, "Replacement text is too long for its original position.")
    w = font.text_length(text, fontsize=size)
    midpoint = (b.tl + b.br) * 0.5
    at = midpoint - axis * (w * 0.5) + f.Point(-axis.y, axis.x) * (size * 0.36)
    m = f.Matrix(axis.x, -axis.y, axis.y, axis.x, 0, 0)
    p.insert_text(
        at,
        text,
        fontsize=size,
        fontname="FolioRunning",
        fontfile=F.fontpath(),
        color=color,
        fill_opacity=opacity,
        morph=(at, m),
    )


def run(d, a):
    change = a["mode"].startswith("Replace")
    if "records" not in a:
        found = candidates(d, a)
        require(
            found,
            "No repeated text found in this area. Enter a short fragment to find individual matches.",
        )
        return rows(
            "Page|Original|Pages with match|Replacement",
            found,
            "Preview changes",
            "Choose occurrences to change. The same text elsewhere on the page is preserved. Replacement text uses the original color and position.",
            editable=[3] if change else [],
            checked=False,
        )
    groups = defaultdict(list)
    for row in a["records"]:
        groups[row[0] - 1].append(row)
    for i, records in groups.items():
        print("@progress Updating page", i + 1, file=sys.stderr, flush=True)
        p = d[i]
        traces = p.get_texttrace()
        tree = objectops.Tree(d, i)
        actions = {}
        jobs = []
        for _, old, n, updated, box in records:
            r = f.Rect(box)
            require(
                not change or updated.strip(),
                "Type replacement text or use Remove printed text.",
            )

            def same(b):
                return max(abs(u - v) for u, v in zip(b, r)) < 0.55

            items = [it for it in tree.visible if it.kind == "Text" and same(it.box)]
            traces_here = [tr for tr in traces if tr["type"] != 3 and same(tr["bbox"])]
            require(
                len(items) == 1 and len(traces_here) == 1,
                "One match shares its text block with other content. Uncheck that row and try again.",
            )
            tree.check(items, a)
            it = items[0]
            tr = traces_here[0]
            actions[it.ident] = ("Delete", 0, 0, None)
            color = tr.get("color", (0, 0, 0))
            if isinstance(color, (int, float)):
                color = (color,)
            if change:
                jobs.append(
                    (
                        r,
                        updated,
                        tr["size"],
                        tuple(color),
                        tr.get("opacity", 1),
                        tr["dir"],
                    )
                )
        tree.apply(d, actions)
        p = d[i]
        for job in jobs:
            replace(p, *job)
    return pdf(
        d,
        "Updated labels.pdf",
        "Review each changed page. Ordinary text edits are not a redaction.",
    )
