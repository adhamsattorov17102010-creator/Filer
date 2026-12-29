# SPDX-License-Identifier: AGPL-3.0-or-later
"""Assemble an ordered page list in a separate process, isolated from the reader."""

import json, sys
from bisect import bisect_right
from pathlib import Path
from folio import f, require, snap


def add_runs(dst, src, ids):
    indexes = {}
    for j in sorted(set(ids)):
        if j in indexes:
            continue
        stop = j
        while stop + 1 in ids:
            stop += 1
        first = len(dst)
        dst.insert_pdf(src, from_page=j, to_page=stop)
        for u in range(j, stop + 1):
            indexes[u] = first + u - j
    return indexes


def restore_links(dst, docs, entries, targets, check):
    # insert_pdf can only resolve jumps within one contiguous insertion.
    # Copy missing internal jumps when both ends are in the output.
    for position in sorted(check):
        src, index, _ = entries[position]
        original = docs[src][index]
        page = dst[position]
        try:
            links = original.get_links()
            if not links:
                continue
            existing = page.get_links()
        except (RuntimeError, ValueError):
            continue
        for link in links:
            if link.get("kind") != f.LINK_GOTO:
                continue
            dest = link.get("page", -1)
            target = targets.get((src, dest))
            if target is None:
                continue
            if dest == index:
                target = position
            try:
                area = f.Rect(link["from"]) * original.derotation_matrix
                if any(
                    t.get("kind") == f.LINK_GOTO
                    and t.get("page") == target
                    and (t["from"] * page.derotation_matrix).intersects(area)
                    for t in existing
                ):
                    continue
                point = link.get("to")
                if not isinstance(point, f.Point):
                    point = f.Point()
                point = point * docs[src][dest].derotation_matrix
                page.insert_link(
                    dict(kind=f.LINK_GOTO, page=target, to=point, **{"from": area})
                )
            except (TypeError, ValueError, RuntimeError, KeyError):
                continue


def update_labels(dst, docs, entries):
    # Keep explicitly authored page labels attached to their source page.
    rules = {src: docs[src].get_page_labels() for src in {src for src, i, r in entries}}
    if not any(rules.values()):
        if dst.get_page_labels():
            dst.set_page_labels([])
        return
    keys = {src: [r["startpage"] for r in rs] for src, rs in rules.items()}
    blocks = []
    prev = None
    for at, (src, page, turn) in enumerate(entries):
        j = bisect_right(keys[src], page) - 1
        if j < 0:
            style, prefix, start = "D", "", at + 1
        else:
            rule = rules[src][j]
            style = rule.get("style", "")
            if style not in ("D", "R", "r", "A", "a", ""):
                style = "D"
            prefix = rule.get("prefix", "")
            start = max(1, rule.get("firstpagenum", 1) + page - rule["startpage"])
        if prev == (style, prefix, start):
            prev = (style, prefix, start + 1)
            continue
        prev = (style, prefix, start + 1)
        item = f"{at} <<"
        if style:
            item += "/S /" + style
        if prefix:
            item += "/P " + f.get_pdf_str(prefix)
        if start != 1 and style:
            item += f"/St {start}"
        blocks.append(item + ">>")
    dst.xref_set_key(
        dst.pdf_catalog(), "PageLabels", "<< /Nums [" + " ".join(blocks) + "] >>"
    )


def assemble(docs, entries, keep_original=False):
    require(len(entries) > 0, "Keep at least one page.")
    indices = {}
    mapping = {}
    outline = []
    used = {}
    for at, (src, j, turn) in enumerate(entries):
        require(
            0 <= src < len(docs) and docs[src] and 0 <= j < len(docs[src]),
            "A source page is missing.",
        )
        used.setdefault(src, set()).add(j)
        mapping.setdefault((src, j), at)
    if keep_original:
        dst = f.open(stream=snap(docs[0]))
        indices[0] = {i: i for i in range(len(dst))}
    else:
        dst = f.open()
    for src in used:
        if src not in indices:
            indices[src] = add_runs(dst, docs[src], used[src])
        for level, title, p in docs[src].get_toc():
            if (src, p - 1) in mapping:
                outline.append((mapping[(src, p - 1)], level, title))
    check = set()
    disjoint = {
        src
        for src, ids in used.items()
        if max(ids) - min(ids) + 1 != len(ids) and not (src == 0 and keep_original)
    }
    order = []
    taken = set()
    for src, j, turn in entries:
        idx = indices[src][j]
        if src in disjoint or idx in taken:
            check.add(len(order))
        if idx in taken:
            # A fresh insert keeps duplicated widgets, drawings and page edits independent.
            idx = len(dst)
            dst.insert_pdf(docs[src], from_page=j, to_page=j)
        taken.add(idx)
        order.append(idx)
        if turn:
            dst[idx].set_rotation((docs[src][j].rotation + turn) % 360)
    if order != list(range(len(dst))):
        dst.select(order)
    if not keep_original or len(used) > 1:
        clean = []
        for dest, level, title in sorted(outline, key=lambda e: e[0]):
            clean.append(
                [min(level, clean[-1][0] + 1 if clean else 1), title, dest + 1]
            )
        dst.set_toc(clean)
    restore_links(dst, docs, entries, mapping, check)
    if (
        not keep_original
        or len(entries) != len(docs[0])
        or any(src != 0 or j != i for i, (src, j, turn) in enumerate(entries))
    ):
        update_labels(dst, docs, entries)
    require(len(dst) == len(entries), "Page list did not match the result.")
    data = dst.tobytes(garbage=3, deflate=True)
    dst.close()
    return data


def main():
    binary = sys.stdout.buffer
    sys.stdout = sys.stderr
    stream = sys.stdin.buffer
    opts = json.loads(stream.readline())
    docs = []
    for size in opts["sizes"]:
        docs.append(f.open(stream=stream.read(size)) if size else None)
    if opts["kind"] == "split":
        folder = Path(opts["directory"])
        for i, items in enumerate(opts["groups"], 1):
            dest = folder / f"Part {i:04d}.pdf"
            with dest.open("xb") as out:
                out.write(assemble(docs, items))
            print("@step " + str(i), file=sys.stderr, flush=True)
        binary.write(b"done")
    else:
        binary.write(assemble(docs, opts["entries"], opts["kind"] == "apply"))
    binary.flush()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(
            "@error " + json.dumps(str(e) or "Could not assemble the pages."),
            file=sys.stderr,
            flush=True,
        )
        sys.exit(1)
