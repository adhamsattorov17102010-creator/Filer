from tasks import *
import pagework


def build(d, other, order):
    return pagework.assemble([d] + other, [(src, j, 0) for src, j in order], True)


@task(
    "replacepages",
    "Replace pages",
    "pages=@page;path:Replacement PDF=@file;source_pages:Use these source pages",
    "The replacement starts at the first selected page. Unselected pages stay in order. Links and bookmarks to removed pages are discarded. Surviving page destinations are remapped.",
)
def replace(d, a):
    chosen = ids(d, a)
    src = F.read(file(a["path"]).read_bytes())
    incoming = F.pages(a["source_pages"], len(src))
    order = [(0, i) for i in range(len(d)) if i not in chosen]
    order[min(chosen) : min(chosen)] = [(1, j) for j in incoming]
    return pdf(build(d, [src], order))


@task(
    "dividers",
    "Create QR separator sheets",
    "prefix:QR prefix=FILER-;names:One section name per line=~",
    "Each sheet starts a new section. Use the same prefix when splitting scanned pages.",
    needs=False,
)
def dividers(d, a):
    import separators

    return separators.sheets(a)


@task(
    "chapters",
    "Split at bookmarks, size or QR sheets",
    "pages;method=Bookmarks|File count|File size (MB)|QR dividers;target:Count or MB=3.0;depth:Bookmark level=1;prefix:QR prefix (optional);remove_dividers=yes;code_titles:Use QR text for filenames=no;area",
    "Review QR dividers and edit names before splitting. Area applies only to QR detection. A single large page can exceed the size target.",
)
def divide(d, a):
    chosen = ids(d, a)
    m = a["method"]
    boundaries = {}
    groups = []
    if m == "Bookmarks":
        boundaries = {
            p - 1: t
            for level, t, p in d.get_toc()
            if level <= int(a["depth"]) and p > 0
        }
        require(boundaries, "Add bookmarks or select a deeper outline level.")
    if m == "QR dividers":
        import separators

        if "records" not in a:
            return rows(
                "Page|Output name|QR content",
                separators.inspect(d, chosen, a),
                "Split at checked pages",
                "Check the dividers to use. An unchecked page stays in the document. Double-click a name to change it. QR text is never opened as a link.",
                editable=[1],
                keepFiltered=True,
            )
        boundaries = {
            int(row[0]) - 1: safe(row[1])
            for row in a["records"]
            if int(row[0]) - 1 in chosen
        }
        require(boundaries, "Select one or more dividers.")

    def part(choices):
        return pagework.assemble([d], [(0, j, 0) for j in choices])

    if m.startswith("File count"):
        n = int(a["target"])
        require(
            1 <= n <= len(chosen),
            "Use a count between one and the number of selected pages.",
        )
        groups = [
            ("", chosen[i * len(chosen) // n : (i + 1) * len(chosen) // n])
            for i in range(n)
        ]
    else:
        group = []
        title = ""
        target = float(a.get("target", 3)) * 1000000
        for i in chosen:
            if i in boundaries or (
                m.startswith("File size") and group and len(part(group + [i])) > target
            ):
                if group:
                    groups.append((title, group))
                group = []
                title = boundaries.get(i, "")
                if m == "QR dividers" and a["remove_dividers"]:
                    continue
            group.append(i)
        if group:
            groups.append((title, group))
    require(
        groups,
        "No document pages remain after removing dividers. Include document pages or keep the dividers.",
    )
    return archive(
        (
            (f"{i + 1:03} " + safe(title or "Section") + ".pdf", part(g))
            for i, (title, g) in enumerate(groups)
        ),
        "Sections.zip",
    )


@task(
    "spread",
    "Divide book spreads and grids",
    "pages;columns=2;rows=1;overlap:Overlap in points=0;right_first=no",
    "Splits page content into tiles. Interactive fields and annotations are not copied.",
)
def spread(d, a):
    x = a["columns"]
    y = a["rows"]
    require(1 <= x <= 16 and 1 <= y <= 16, "Use 1–16 rows and columns.")
    q = f.open()
    for i in ids(d, a):
        p = d[i]
        w = p.rect.width / x
        h = p.rect.height / y
        gap = max(0, a["overlap"]) / 2
        for j in range(y):
            for k in reversed(range(x)) if a["right_first"] else range(x):
                clip = (
                    f.Rect(
                        k * w - gap, j * h - gap, (k + 1) * w + gap, (j + 1) * h + gap
                    )
                    & p.rect
                )
                dst = q.new_page(width=clip.width, height=clip.height)
                if p.get_contents():
                    dst.show_pdf_page(dst.rect, d, i, clip=clip)
    return pdf(q, "Divided pages.pdf", copy=True)


@task(
    "blankcheck",
    "Review blank pages",
    "pages;limit:Maximum ink percent=0.15;threshold:Paper brightness (0–255)=224",
    "Check the proposed pages carefully. Uncheck any faint pages to keep them.",
)
def blanks(d, a):
    if "records" not in a:
        items = []
        for i in ids(d, a):
            im = pixels(d[i], 54).convert("L")
            density = (
                100 * sum(im.histogram()[: a["threshold"]]) / (im.width * im.height)
            )
            if density <= a["limit"]:
                items.append([i + 1, round(density, 4), len(d[i].get_text().strip())])
        return rows("Page|Ink %|Text length", items, "Remove selected", checked=False)
    chosen = [r[0] - 1 for r in a["records"]]
    require(len(chosen) < len(d), "Keep at least one page.")
    d.delete_pages(chosen)


@task(
    "duplex",
    "Duplex order and orientation filter",
    "pages;select=All|Portrait|Landscape|Square;order=Keep|Reverse|Fronts then reversed backs|Fronts then backs|Odd then even;keep_other_pages=no",
)
def duplex(d, a):
    chosen = ids(d, a)
    mode = a["select"]

    def matches(p):
        w, h = p.rect.width, p.rect.height
        return mode == "All" or mode == (
            "Square" if abs(w - h) < 1 else "Portrait" if h > w else "Landscape"
        )

    chosen = [i for i in chosen if matches(d[i])]
    require(chosen, "No pages match.")
    m = a["order"]
    n = (len(chosen) + 1) // 2
    if m.startswith("Fronts"):
        b = chosen[n:]
        b = b[::-1] if "reversed" in m else b
        ls = [v for j, i in enumerate(chosen[:n]) for v in [i] + b[j : j + 1]]
    elif m.startswith("Odd"):
        ls = chosen[::2] + chosen[1::2]
    else:
        ls = chosen[::-1] if m == "Reverse" else chosen
    if a["keep_other_pages"]:
        it = iter(ls)
        ls = [next(it) if j in chosen else j for j in range(len(d))]
    return pdf(build(d, [], [(0, j) for j in ls]))


@task(
    "joinoutline",
    "Merge with chapter bookmarks",
    "paths:PDF files in order=@files",
    "Each source gets a top-level bookmark. Its original outline is nested below.",
    needs=False,
)
def outline(d, a):
    sources = [F.read(file(p).read_bytes()) for p in a["paths"]]
    require(sources, "Choose PDF files.")
    q = f.open(
        stream=pagework.assemble(
            sources,
            [(i, j, 0) for i, doc in enumerate(sources) for j in range(len(doc))],
        )
    )
    toc = []
    n = 0
    for path, doc in zip(a["paths"], sources):
        toc.append([1, Path(path).stem, n + 1])
        for lv, title, p in doc.get_toc():
            if p > 0:
                toc.append([min(lv + 1, toc[-1][0] + 1), title, p + n])
        n += len(doc)
    q.set_toc(toc)
    return pdf(q, "Combined.pdf", copy=True)


@task(
    "boxes",
    "Page boxes and print boundaries",
    "pages;box=Crop|Media|Trim|Bleed|Art;left=0.0;top=0.0;right=0.0;bottom=0.0",
    "Set each inset in PDF points relative to the media box. One inch is 72 points.",
)
def boxes(d, a):
    for i in ids(d, a):
        p = d[i]
        b = p.mediabox
        r = f.Rect(
            b.x0 + a["left"], a["top"], b.x1 - a["right"], b.height - a["bottom"]
        )
        require(
            not r.is_empty
            and all(a[x] >= 0 for x in ("left", "right", "top", "bottom")),
            "The insets must fit on the page.",
        )
        getattr(p, "set_" + a["box"].lower() + "box")(r)


@task(
    "overlaypdf",
    "Overlay PDF or add an artwork layer",
    "pages;path:Artwork PDF=@file;mapping=Repeat first|Cycle|Match page number;layer:Layer name (optional);background=no;opacity:Opacity percent=100;area",
    "Choose a region to place the artwork or leave blank for the full page.",
)
def overlay(d, a):
    other = F.read(file(a["path"]).read_bytes())
    oc = d.add_ocg(a["layer"]) if a.get("layer") else 0
    for idx, i in enumerate(ids(d, a)):
        j = {"Repeat first": 0, "Cycle": idx % len(other), "Match page number": i}[
            a["mapping"]
        ]
        if j >= len(other):
            continue
        p = d[i]
        opacity = a.get("opacity",100) / 100
        require(0 < opacity <= 1, "Choose an opacity above 0 and up to 100%.")
        before = set(p.get_contents())
        p.show_pdf_page(rect(p, a, True), other, j, overlay=not a["background"], oc=oc)
        if opacity < 1:
            state = p._set_opacity(CA=opacity, ca=opacity)
            content = p.get_contents()[0 if a["background"] else -1]
            require(content not in before and state, "Unable to isolate this overlay.")
            stream = d.xref_stream(content)
            d.update_stream(content, b"q /" + state.encode("ascii") + b" gs " + stream + b" Q")



@task(
    "longsheet",
    "Join pages into a long sheet",
    "pages;direction=Vertical|Horizontal;gap=8",
    "Retains vector artwork. Very long sheets are scaled down for viewer compatibility.",
)
def longsheet(d, a):
    sel = ids(d, a)
    vertical = a["direction"] == "Vertical"
    dims = [(d[i].rect.width, d[i].rect.height) for i in sel]
    total = sum(r[int(vertical)] for r in dims) + (len(sel) - 1) * max(0, a["gap"])
    breadth = max(r[int(not vertical)] for r in dims)
    scale = min(1, 14400 / max(total, breadth))
    q = f.open()
    p = q.new_page(
        width=scale * (breadth if vertical else total),
        height=scale * (total if vertical else breadth),
    )
    off = 0
    for (w, h), i in zip(dims, sel):
        x, y = ((breadth - w) / 2, off) if vertical else (off, (breadth - h) / 2)
        if d[i].get_contents():
            p.show_pdf_page(f.Rect(x, y, x + w, y + h) * scale, d, i)
        off += (h if vertical else w) + max(0, a["gap"])
    return pdf(q, "Continuous sheet.pdf", copy=True)


@task(
    "portfolio",
    "Create a PDF portfolio",
    "paths:Files to include=@files;title=Document collection;sort=Selected order|Filename|Size;view=Details|Tiles|Cover;descriptions:One description per file=~",
    "Keeps each file intact. Use Attachment browser to preview a PDF, verify the collection or extract selected files.",
    needs=False,
)
def portfolio(d, a):
    paths = [file(p) for p in a["paths"]]
    require(paths, "Choose files.")
    desc = a.get("descriptions", "").splitlines()
    items = [
        (path.name, path.stat().st_size, desc[i] if i < len(desc) else "", path)
        for i, path in enumerate(paths)
    ]
    order = a.get("sort", "Selected order")
    if order == "Filename":
        items.sort(key=lambda row: row[0].casefold())
    if order == "Size":
        items.sort(key=lambda row: row[1], reverse=True)
    body = "".join(
        "<tr><td>"
        + str(i)
        + "</td><td><b>"
        + plain(name)
        + "</b>"
        + ("<br>" + plain(caption) if caption else "")
        + "</td><td>"
        + f"{size:,}"
        + "</td></tr>"
        for i, (name, size, caption, path) in enumerate(items, 1)
    )
    markup = (
        "<h1>"
        + plain(a["title"])
        + "</h1><p>"
        + str(len(items))
        + " files. Use the attachment browser to access the originals.</p><table><tr><th>Item</th><th>File</th><th>Bytes</th></tr>"
        + body
        + "</table>"
    )
    q = f.open(
        stream=story(
            markup,
            css="body{font-family:sans-serif;color:#142b43}h1{font-size:22pt}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:9pt 6pt;border-bottom:1px solid #cfdae5;font-size:10pt}th{background:#eaf1f7}",
        )
    )
    q.set_metadata(dict(title=a["title"], creator="Filer"))
    for i, (name, size, caption, path) in enumerate(items, 1):
        raw = path.read_bytes()
        key = f"{i:05} " + name
        q.embfile_add(key, raw, filename=name, ufilename=name, desc=caption)
        require(q.embfile_get(key) == raw, "The copied file contents did not match.")
    view = {"Details": "D", "Tiles": "T", "Cover": "H"}[a.get("view", "Details")]
    sort = {
        "/Filename": "<< /S /File /A true >>",
        "/Size": "<< /S /Bytes /A false >>",
    }.get("/" + order)
    spec = (
        "<< /Type /Collection /View /" + view + " /Schema << /Type /CollectionSchema "
    )
    for i, (key, label, typ) in enumerate(
        [
            ("File", "Filename", "F"),
            ("Bytes", "Bytes", "Size"),
            ("Description", "Description", "Desc"),
            ("Changed", "Modified", "ModDate"),
        ]
    ):
        spec += (
            f"/{key} << /Type /CollectionField /Subtype /{typ} /N ({label}) /O {i} >> "
        )
    spec += ">> " + ("/Sort " + sort if sort else "") + " >>"
    q.xref_set_key(q.pdf_catalog(), "Collection", spec)
    q.xref_set_key(q.pdf_catalog(), "Version", "/1.7")
    return pdf(
        q,
        "Portfolio.pdf",
        "Files remain embedded. The cover is a snapshot of the collection at creation.",
        copy=True,
    )


@task(
    "attachments",
    "Attachment browser",
    "action=List|Add|Export selected|Rename selected|Remove selected|Preview embedded PDF|Check files;paths:Files to attach=@files",
    "Use Preview for one embedded PDF. Check files tests readability and lists SHA-256 fingerprints. Export saves the selected originals to a ZIP.",
)
def attachments(d, a):
    op = a["action"]
    if op == "Check files":
        results = []
        for name in d.embfile_names():
            try:
                raw = d.embfile_get(name)
                info = d.embfile_info(name)
                results.append(
                    [
                        info.get("ufilename") or info.get("filename") or name,
                        len(raw),
                        "Size matches"
                        if info.get("size") == len(raw)
                        else "Check size",
                        hashlib.sha256(raw).hexdigest(),
                    ]
                )
            except Exception:
                results.append([name, "", "Unreadable", ""])
        return rows(
            "Component|Bytes|Status|SHA-256",
            results,
            note="Use these fingerprints to compare the stored bytes with your original files.",
        )
    if op == "Add":
        require(a["paths"], "Select files to attach.")
        for path in a["paths"]:
            p = file(path)
            d.embfile_add(p.name, p.read_bytes(), filename=p.name, ufilename=p.name)
        return
    if "records" not in a:
        ls = []
        for name in d.embfile_names():
            props = d.embfile_info(name)
            ls.append(
                [
                    name,
                    props.get("ufilename") or props.get("filename") or name,
                    props.get("size"),
                    props.get("description", ""),
                ]
            )
        return rows(
            "ID|Filename|Bytes|Description",
            ls,
            "" if op == "List" else op,
            editable=[1, 3] if op.startswith("Rename") else [],
            checked=op.startswith("Export"),
        )
    if op == "Preview embedded PDF":
        require(len(a["records"]) == 1, "Choose one PDF to inspect.")
        key, name, *_ = a["records"][0]
        raw = d.embfile_get(key)
        require(b"%PDF-" in raw[:1024], "Select a PDF file.")
        with f.open(stream=raw, filetype="pdf") as probe:
            require(
                not probe.needs_pass and len(probe),
                "Export this file to open it with its password.",
            )
        return pdf(
            raw,
            safe(name) if name.lower().endswith(".pdf") else "Component.pdf",
            "This is a separate embedded document. Check its contents before keeping a copy.",
            copy=True,
        )
    if op.startswith("Export"):
        return archive(
            ((r[1], d.embfile_get(r[0])) for r in a["records"]), "Attachments.zip"
        )
    for name, n, _, desc in a["records"]:
        if op.startswith("Remove"):
            d.embfile_del(name)
        else:
            d.embfile_upd(name, filename=safe(n), ufilename=safe(n), desc=desc)
