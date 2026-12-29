# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inspect a PDF's revision chain and append user-approved changes to a copy."""

import hashlib, re, tempfile, sys
from pathlib import Path
from tasks import F, f, require, rows, output


def digest(data):
    return hashlib.sha256(data).digest()


def fingerprint(value):
    return digest(repr(value).encode("utf8", "replace"))


def bitmap(page, full=False):
    rect = page.rect
    bound = 2200 if full else 420
    scale = min(1, bound / max(1, rect.width, rect.height))
    return digest(page.get_pixmap(matrix=f.Matrix(scale, scale), annots=full).samples)


def inspect(doc):
    pages = []
    sigs = []
    for p in doc:
        comments = []
        fields = []
        for n in p.annots():
            comments.append(
                (
                    n.type[0],
                    n.info,
                    tuple(n.rect),
                    n.colors,
                    n.vertices,
                    doc.xref_get_key(n.xref, "State"),
                )
            )
        for w in p.widgets():
            fields.append((w.field_name, w.field_type, w.field_value, tuple(w.rect)))
            if w.field_type != 6:
                continue
            typ, raw = doc.xref_get_key(w.xref, "V/ByteRange")
            if typ != "array":
                continue
            numbers = [int(k) for k in re.findall(r"\d+", raw)]
            if len(numbers) < 4 or len(numbers) % 2 or numbers[0] != 0:
                continue
            sigs.append((w.field_name, numbers[-2] + numbers[-1]))
        pages.append(
            dict(
                text=digest(p.get_text().encode("utf-8", "replace")),
                layout=fingerprint((p.rect, p.rotation, p.cropbox)),
                content=digest(p.read_contents()),
                appearance=bitmap(p),
                comments=fingerprint(comments),
                fields=fingerprint(fields),
            )
        )
    return (
        pages,
        dict(
            metadata=fingerprint(doc.metadata),
            bookmarks=fingerprint(doc.get_toc()),
            attachments=fingerprint(
                [(k, doc.embfile_info(k)) for k in doc.embfile_names()]
            ),
            layers=fingerprint(doc.get_ocgs()),
        ),
        sigs,
    )


def difference(before, after):
    if not before:
        return "Original"
    old, info, _ = before
    pages, values, _ = after
    changes = []
    if len(old) != len(pages):
        changes.append(f"{len(old)} to {len(pages)} pages")
    changes.extend(k for k in values if info[k] != values[k])
    for i, (left, right) in enumerate(zip(old, pages), 1):
        kinds = [k for k in left if left[k] != right[k]]
        if kinds:
            changes.append(f"p. {i}   " + ", ".join(kinds))
    return " · ".join(changes) or "No changes detected in the compared properties"


def boundaries(raw):
    # Walk the actual trailer chain, ignoring marker-shaped strings in content.
    ends = {}
    for match in re.finditer(
        rb"startxref\s+([0-9]{1,16})\s+%%EOF[ \t]*(?:\r\n|\n|\r)?", raw
    ):
        ptr = int(match[1])
        if 0 < ptr < match.start():
            ends[ptr] = match
    require(ends, "No readable revision markers.")
    x = next(reversed(ends))
    seen = set()
    chain = []
    while x:
        require(
            x in ends and x not in seen and len(chain) < 500,
            "The revision chain is incomplete or unsupported.",
        )
        seen.add(x)
        m = ends[x]
        end = m.end()
        if not chain and not raw[end:].strip():
            end = len(raw)
        with f.open(stream=raw[:end]) as rev:
            require(
                not rev.is_repaired and not rev.needs_pass,
                "Repair or unlock this file before inspecting revisions.",
            )
            typ, s = rev.xref_get_key(-1, "Prev")
            x = int(s) if typ == "int" else 0
        chain.append(end)
    return list(reversed(chain))


def history(d, a):
    raw = F.snap(d)
    chain = boundaries(raw)
    selected = int(a["extract"])
    require(0 <= selected <= len(chain), "Choose an existing revision.")
    previous = None
    data = []
    covered = {}
    for index, end in enumerate(chain, 1):
        print(
            "@progress Inspecting revision",
            index,
            "of",
            len(chain),
            file=sys.stderr,
            flush=True,
        )
        with f.open(stream=raw[:end]) as rev:
            current = inspect(rev)
            for name, stop in current[2]:
                if (
                    abs(stop - end) <= 64
                    and stop <= len(raw)
                    and not raw[min(stop, end) : max(stop, end)].strip()
                ):
                    covered[name, stop] = index
                    if stop > (chain[index - 2] if index > 1 else 0):
                        chain[index - 1] = stop
            signs = [field for (field, _), n in covered.items() if n == index]
            earlier = [field for (field, _), n in covered.items() if n < index]
            changes = difference(previous, current)
            data.append(
                [
                    index,
                    chain[index - 1],
                    len(rev),
                    ", ".join(signs) or "—",
                    ", ".join(earlier) or "—",
                    changes,
                    len(rev.embfile_names()),
                    len(rev.get_toc()),
                ]
            )
            previous = current
    if selected:
        return output(
            raw[: chain[selected - 1]],
            f"Revision-{selected}.pdf",
            "This copy includes earlier content and may contain information removed later.",
        )
    return rows(
        "Revision|Bytes|Pages|Signature field|After signatures|Changes from previous|Attachments|Bookmarks",
        data,
        note="Signature fields are matched by their declared byte ranges. Use Verify signatures to check integrity and identity. Change summaries cover page appearance, content, form values and selected document properties.",
    )


def object_text(d, x):
    try:
        return d.xref_object(x)
    except RuntimeError as e:
        # A valid incremental update may leave an unused object number.
        if "cannot find object in xref" in str(e):
            return None
        raise


def incremental(doc, a):
    source = Path(a["source_path"]).read_bytes()
    require(
        hashlib.sha256(source).hexdigest() == a["basis"],
        "The original file changed on disk. Save a separate full copy.",
    )
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "revision.pdf"
        target.write_bytes(source)
        with f.open(target) as out:
            require(
                out.can_save_incrementally()
                and not out.needs_pass
                and len(out) == len(doc)
                and doc.xref_length() >= out.xref_length(),
                "This change requires a full save.",
            )
            require(
                out.xref_get_key(out.pdf_catalog(), "Perms/DocMDP")[0] == "null",
                "Check the certified document's modification permissions first.",
            )
            while out.xref_length() < doc.xref_length():
                out.get_new_xref()
            count = 0
            for x in range(1, doc.xref_length()):
                if x % 300 == 0:
                    print(
                        "@progress Checking object",
                        x,
                        "of",
                        doc.xref_length(),
                        file=sys.stderr,
                        flush=True,
                    )
                obj = object_text(doc, x)
                if not obj or obj == "null":
                    continue
                if obj == object_text(out, x):
                    if not doc.xref_is_stream(x) or doc.xref_stream_raw(
                        x
                    ) == out.xref_stream_raw(x):
                        continue
                out.update_object(x, obj)
                if doc.xref_is_stream(x):
                    out.update_stream(x, doc.xref_stream(x))
                count += 1
            require(count, "No compatible changes were found.")
            out.saveIncr()
        raw = target.read_bytes()
        require(
            len(raw) > len(source) and raw.startswith(source),
            "The original bytes were not preserved. Use Save as.",
        )
        with f.open(stream=raw) as check:
            require(
                not check.is_repaired and len(check) == len(doc),
                "Use a full save for this file.",
            )
            require(
                inspect(check) == inspect(doc),
                "Revision details differ from the working copy. Use Save as.",
            )
            for i in range(len(doc)):
                print(
                    "@progress Comparing page",
                    i + 1,
                    "of",
                    len(doc),
                    file=sys.stderr,
                    flush=True,
                )
                require(
                    bitmap(check[i], True) == bitmap(doc[i], True),
                    "The revision looks different from the preview. Use Save as.",
                )
        return output(raw, "Revision.pdf")
