# SPDX-License-Identifier: AGPL-3.0-or-later
from tasks import *


def target(d, a):
    if not a.get("chapter"):
        return ids(d, a)
    toc = d.get_toc()
    needle = a["chapter"].casefold()
    for n, (level, t, p) in enumerate(toc):
        if p > 0 and needle in t.casefold():
            end = next(
                (k - 1 for lv, title, k in toc[n + 1 :] if lv <= level and k > p),
                len(d),
            )
            return list(range(p - 1, end))
    raise ValueError("No matching chapter.")


def page_size(a):
    w, h = {
        "A4": (595.28, 841.89),
        "A3": (841.89, 1190.55),
        "Letter": (612, 792),
        "Legal": (612, 1008),
    }[a["paper"]]
    if a["landscape"] or a.get("layout") == "Booklet":
        w, h = h, w
    return w, h


def marks(p, b):
    for point, u, v in ((b.tl, -1, -1), (b.tr, 1, -1), (b.bl, -1, 1), (b.br, 1, 1)):
        for a, c in [(u, 0), (0, v)]:
            p.draw_line(
                point + f.Point(2 * a, 2 * c),
                point + f.Point(10 * a, 10 * c),
                width=0.35,
            )


@task(
    "sheets",
    "Sheet preview and advanced print",
    "pages;chapter:Bookmark containing;area;layout=Single|2 per sheet|4 per sheet|6 per sheet|9 per sheet|Booklet|Poster;paper=A4|Letter|A3|Legal;landscape=no;margin:Margin in mm=8.0;gap:Gap in mm=3.0;scale_percent=100;overlap:Poster overlap in mm=6.0;reverse=no;annotations=yes;forms=yes;layers=As displayed|Choose layers|File defaults;crop_marks=no",
    "Select the paper, margins and order. Preview sheets before printing or saving. Layered PDFs are printed as page images to preserve visibility. For booklets, use short-edge duplex.",
)
def sheets(d, a):
    ls = target(d, a)
    mode = a["layout"]
    q = f.open()
    w, h = page_size(a)
    m = a["margin"] * 72 / 25.4
    gap = a["gap"] * 72 / 25.4
    require(
        0 <= m < min(w, h) / 2 - 8 and 0 <= gap < min(w, h) / 5,
        "Use smaller margins and gaps.",
    )
    if a["reverse"]:
        ls.reverse()
    factor = a["scale_percent"] / 100
    require(0.05 <= factor <= 12, "Use 5–1200% scaling.")
    if a["annotations"] or a["forms"]:
        d.bake(annots=a["annotations"], widgets=a["forms"])

    layered = bool(d.get_ocgs())
    note = ""
    if layered:
        note = " Layered pages are rendered as images for print."
        config = d.layer_ui_configs()
        enabled = a.get("layer_selection")
        if a.get("layers") == "Choose layers" and "records" not in a and config:
            opts = [
                cfg
                for cfg in config
                if not cfg.get("locked") and cfg["type"] != "label"
            ]
            if opts:
                return rows(
                    "ID|Print layer",
                    [[x["number"], x["text"]] for x in opts],
                    "Preview sheets",
                    "Check the layers to print. Locked layers keep their current settings.",
                    checked=[
                        x["number"] in enabled if enabled is not None else bool(x["on"])
                        for x in opts
                    ],
                    keepFiltered=True,
                    allowEmpty=True,
                )
        if "records" in a:
            enabled = [row[0] for row in a["records"]]
        if enabled is not None and a.get("layers") != "File defaults":

            def valid(x):
                return not x.get("locked") and x["type"] != "label"

            for cfg in sorted(
                filter(valid, config), key=lambda x: x["number"] in enabled
            ):
                d.set_layer_ui_config(
                    cfg["number"], 0 if cfg["number"] in enabled else 2
                )
            require(
                all(
                    bool(x["on"]) == (x["number"] in enabled)
                    for x in d.layer_ui_configs()
                    if valid(x)
                ),
                "The layer combination is not valid. Check exclusive groups.",
            )

    def paint(dst, b, i, clip):
        if not d[i].get_contents():
            return
        if layered:
            rendered = pixels(d[i], dpi=240, clip=clip, annots=False)
            dst.insert_image(b, stream=picture(rendered), keep_proportion=False)
        else:
            dst.show_pdf_page(b, d, i, clip=clip, keep_proportion=True)
        if a["crop_marks"]:
            marks(dst, b)

    if mode == "Poster":
        step = a["overlap"] * 72 / 25.4
        cw = w - 2 * m
        ch = h - 2 * m
        require(0 <= step < min(cw, ch) / 2, "Reduce overlap.")
        for i in ls:
            p = d[i]
            b = f.Rect(a["area"]) & p.rect if a.get("area") else p.rect
            ny = max(1, math.ceil((b.height * factor - step) / (ch - step)))
            nx = max(1, math.ceil((b.width * factor - step) / (cw - step)))
            require(nx * ny <= 400, "Choose a smaller poster.")
            for y in range(ny):
                for x in range(nx):
                    left = b.x0 + x * (cw - step) / factor
                    top = b.y0 + y * (ch - step) / factor
                    clip = f.Rect(left, top, left + cw / factor, top + ch / factor) & b
                    dest = q.new_page(width=w, height=h)
                    paint(
                        dest,
                        f.Rect(m, m, m + clip.width * factor, m + clip.height * factor),
                        i,
                        clip,
                    )
        return pdf(
            q,
            "Poster.pdf",
            f"{len(q)} sheets. Select actual size on the printer." + note,
            True,
        )
    columns, nrows = {
        "Single": (1, 1),
        "Booklet": (2, 1),
        "2 per sheet": (2, 1) if w > h else (1, 2),
        "4 per sheet": (2, 2),
        "6 per sheet": (3, 2) if w > h else (2, 3),
        "9 per sheet": (3, 3),
    }[mode]
    if mode == "Booklet":
        ls.extend([None] * (-len(ls) % 4))
        ls = [
            idx
            for n in range(len(ls) // 4)
            for idx in (ls[-1 - 2 * n], ls[2 * n], ls[2 * n + 1], ls[-2 - 2 * n])
        ]
    cellw = (w - 2 * m - gap * (columns - 1)) / columns
    cellh = (h - 2 * m - gap * (nrows - 1)) / nrows
    require(min(cellw, cellh) > 2, "Reduce margins.")
    for n, i in enumerate(ls):
        j = n % (columns * nrows)
        if j == 0:
            dst = q.new_page(width=w, height=h)
        if i is None:
            continue
        x = m + (j % columns) * (cellw + gap)
        y = m + (j // columns) * (cellh + gap)
        clip = rect(d[i], a, True) * d[i].rotation_matrix
        k = min(cellw / clip.width, cellh / clip.height)
        k *= factor
        width, height = clip.width * k, clip.height * k
        if width > cellw or height > cellh:
            dx = max(0, width - cellw) / (2 * k)
            dy = max(0, height - cellh) / (2 * k)
            clip = clip + (dx, dy, -dx, -dy)
            width = min(cellw, width)
            height = min(cellh, height)
        x += (cellw - width) / 2
        y += (cellh - height) / 2
        paint(dst, f.Rect(x, y, x + width, y + height), i, clip)
    return pdf(
        q,
        "Print sheets.pdf",
        f"{len(q)} sheets   •   {a['paper']}   •   {mode}. Check page order and printer settings."
        + (" Fold at the center. Choose short-edge duplex for two-sided printing." if mode == "Booklet" else "") + note,
        True, booklet=mode=="Booklet",
    )


@task(
    "colorproof",
    "Soft proof, separations and contrast",
    "pages;mode=Contrast|Grayscale|Invert|Cyan|Magenta|Yellow|Black|ICC proof|Color replacement;contrast=1.15;source_color=#000000;replacement_color=#133878;tolerance=25;printer:Printer profile=@file;monitor:Display profile=@file;dpi=150",
    "Produces a raster proof. CMYK plates are process-color estimates. For a spot channel simulation and output intents, choose Spot inks and overprint preview.",
)
def color(d, a):
    mode = a["mode"]
    q = f.open()
    for i in ids(d, a):
        p = d[i]
        im = pixels(p, a["dpi"])
        if mode == "Contrast":
            im = ImageEnhance.Contrast(im).enhance(max(0, a["contrast"]))
        elif mode == "Grayscale":
            im = im.convert("L")
        elif mode == "Invert":
            im = ImageOps.invert(im)
        elif mode == "ICC proof":
            from PIL import ImageCms as cms

            src = cms.createProfile("sRGB")
            dst = cms.getOpenProfile(str(file(a["monitor"]))) if a["monitor"] else src
            op = cms.buildProofTransform(
                src,
                dst,
                cms.getOpenProfile(str(file(a["printer"]))),
                "RGB",
                "RGB",
                renderingIntent=1,
                proofRenderingIntent=3,
            )
            im = cms.applyTransform(im, op)
        elif mode == "Color replacement":
            from PIL import ImageChops, ImageColor

            source = ImageColor.getrgb(a["source_color"])[:3]
            target = ImageColor.getrgb(a["replacement_color"])[:3]
            mask = None
            for i, value in enumerate(source):
                lut = [255 if abs(n - value) <= a["tolerance"] else 0 for n in range(256)]
                channel = im.getchannel(i).point(lut)
                mask = channel if mask is None else ImageChops.darker(mask, channel)
            im.paste(target, (0, 0, *im.size), mask)
        else:
            scale = min(4, a["dpi"] / 72, 4500 / max(p.rect.width, p.rect.height))
            pix = p.get_pixmap(colorspace=f.csCMYK, matrix=f.Matrix(scale, scale))
            im = ImageOps.invert(
                Image.frombytes(
                    "CMYK", (pix.width, pix.height), pix.samples
                ).getchannel(
                    {"Cyan": "C", "Magenta": "M", "Yellow": "Y", "Black": "K"}[mode]
                )
            )
        imagepage(q, im, p.rect.width, p.rect.height)
    return pdf(
        q,
        "Proof.pdf",
        "Output consists of flattened page images. Fine text, links, tags and forms may be lost.",
        True,
    )


@task(
    "preflight",
    "Preflight and accessibility report",
    "profile=All checks|Accessibility|Print;plan=Report|Guided fixes|Export report|Document metadata|Thicken fine lines;pages;language=en;title;minimum_width=0.35;minimum_dpi=145",
    "Double-click a finding to visit its page. Guided fixes previews selected corrections. Metadata is document-wide. Fine lines only changes explicit page-level widths. Independent validation is still needed.",
)
def preflight(d, a):
    import auditpdf, structure

    if a["plan"] in ("Report", "Guided fixes", "Export report"):
        return auditpdf.run(d, a)
    if a["plan"].startswith("Document"):
        if a["language"].strip():
            d.xref_set_key(
                d.pdf_catalog(), "Lang", structure.language(a["language"].strip())
            )
        if a["title"].strip():
            d.set_metadata({**d.metadata, "title": a["title"].strip()})
            auditpdf.display_title(d)
        return
    from pypdf.generic import ContentStream, DecodedStreamObject, FloatObject

    require(0 < a["minimum_width"] <= 5, "Use a line width above 0 and up to 5 pt.")
    for selected in ids(d, a):
        p = d[selected]
        stream = DecodedStreamObject()
        stream.set_data(p.read_contents())
        ops = ContentStream(stream, None)
        seq = []
        changed = False
        for args, op in ops.operations:
            if op == b"w" and float(args[0]) < a["minimum_width"]:
                changed = True
                args = [FloatObject(a["minimum_width"])]
            seq.append((args, op))
        if not changed:
            continue
        ops.operations = seq
        x = d.get_new_xref()
        d.update_object(x, "<<>>")
        d.update_stream(x, ops.get_data())
        p.set_contents(x)


def tag_units(p):
    from pypdf.generic import ContentStream, DecodedStreamObject

    stream = DecodedStreamObject()
    stream.set_data(p.read_contents())
    source = ContentStream(stream, None)
    ops = source.operations
    blocks = []
    start = None
    images = {"/" + r[7] for r in p.get_images(full=True)}
    depth = 0
    for i, (args, op) in enumerate(ops):
        if op in (b"BDC", b"BMC"):
            depth += 1
            start = None
            continue
        if op == b"EMC":
            depth = max(0, depth - 1)
            continue
        if depth:
            continue
        if op == b"BT":
            start = i
        if op == b"ET" and start is not None:
            parts = []
            for args2, cmd in ops[start : i + 1]:
                if cmd in (b"Tj", b"TJ", b"'", b'"') and args2:
                    value = args2[-1]
                    parts.append(
                        "".join(str(t) for t in value if isinstance(t, str))
                        if isinstance(value, list)
                        else str(value)
                    )
            if not parts:
                start = None
                continue
            text = " ".join(parts).strip() or "Encoded text"
            size = max(
                [float(a[-1]) for a, o in ops[start : i + 1] if o == b"Tf"] or [0]
            )
            blocks.append(
                (
                    start,
                    i,
                    "H1" if size >= 20 else "H2" if size >= 15 else "P",
                    text[:110],
                )
            )
            start = None
        if op == b"Do" and str(args[0]) in images:
            blocks.append((i, i, "Figure", str(args[0])))
    return source, blocks


@task(
    "tagging",
    "Tag tree, language and reading order",
    "mode=Suggest tags|Inspect existing tree|Add missing tags;language=en;title",
    "Edit the order, role and descriptions. Use TH for headers, TD for data and Form for widgets. Add missing tags appends unmarked page content to the existing hierarchy. Inspect the order afterward.",
)
def tag(d, a):
    cat = d.pdf_catalog()
    import structure

    filling = a["mode"] == "Add missing tags"
    tree = None
    if a["mode"].startswith("Inspect"):
        return structure.Tree(d).describe()
    if filling:
        tree = structure.Tree(d)
        require(
            tree.root_id and tree.nodes and not tree.problems,
            "This tool requires a valid existing hierarchy. Use Suggest tags on an untagged file.",
        )
    else:
        require(
            d.xref_get_key(cat, "StructTreeRoot")[0] == "null",
            "This PDF already has tags. Inspect the tree or use Add missing tags.",
        )
    if "records" not in a:
        vals = []
        for p in d:
            _, units = tag_units(p)
            for n, (_, _, role, txt) in enumerate(units):
                vals.append(
                    [p.number + 1, str(n + 1), role, "", txt, "", "", "", "", "", n]
                )
            for k, w in enumerate(p.widgets()):
                if tree and w.xref in tree.widgets:
                    continue
                vals.append(
                    [
                        p.number + 1,
                        str(len(units) + k + 1),
                        "Form",
                        w.field_label or "",
                        w.field_name,
                        "",
                        "",
                        "",
                        "",
                        "",
                        -w.xref,
                    ]
                )
        require(
            vals,
            "No unmarked text blocks, pictures or unassociated widgets were found on these pages.",
        )
        return rows(
            "Page|Order|Role|Description|Content|Language|Table row|Header scope|Row span|Column span",
            vals,
            "Build structure",
            editable=[1, 2, 3, 5, 6, 7, 8, 9],
            keepFiltered=True,
            note="Group TH and TD by row number. TH scope can be Row, Column or Both. Spans default to 1. Caption after Figure links the caption. Mark decoration as Artifact. Filtering preserves checked rows.",
        )
    from pypdf.generic import NameObject, DictionaryObject, NumberObject

    import tagrepair

    state = tagrepair.State(d, tree)
    root = state.anchor
    allkids = state.kids
    numbers = state.numbers
    used = set()
    selected = defaultdict(list)
    for item in a["records"]:
        require(
            str(item[1]).isdecimal() and int(item[1]) > 0,
            "Use a positive position for each tag.",
        )
        selected[item[0]].append(item)

    def ref(x):
        return f"{x} 0 R"

    def obj(value):
        n = d.get_new_xref()
        d.update_object(n, value)
        return n

    for p in d:
        i = p.number
        if i + 1 not in selected:
            continue
        source, units = tag_units(p)
        ops = source.operations
        edits = []
        key, refs = state.page(p)
        widgets = {w.xref for w in p.widgets()}
        table = None
        figure = None
        for (
            pg,
            order,
            role,
            alt,
            txt,
            lang,
            rowno,
            scope,
            rowspan,
            colspan,
            idx,
        ) in sorted(selected[i + 1], key=lambda r: int(r[1])):
            require(
                role
                in ("H1 H2 H3 H4 H5 H6 P Figure Artifact Caption TH TD Form".split()),
                "Unsupported role " + role,
            )
            require((i, idx) not in used, "Duplicate content selection.")
            used.add((i, idx))
            up = root
            require((role == "Form") == (idx < 0), "Use Form only for a widget.")
            if idx < 0:
                require(
                    -idx in widgets and (not tree or -idx not in tree.widgets),
                    "This form association is unavailable.",
                )
                nextkey = state.allocate()
                require(role == "Form", "Keep the Form role on widgets.")
                x = -idx
                d.xref_set_key(x, "StructParent", str(nextkey))
                d.xref_set_key(x, "TU", f.get_pdf_str(alt or txt))
                k = f"<< /Type /OBJR /Obj {ref(x)} /Pg {ref(p.xref)} >>"
            else:
                require(
                    0 <= idx < len(units),
                    "The page changed. Review the content list again.",
                )
                start, end, _, _ = units[idx]
                if role == "Artifact":
                    edits.append((start, end, ([NameObject("/Artifact")], b"BMC")))
                    continue
                k = str(len(refs))
                edits.append(
                    (
                        start,
                        end,
                        (
                            [
                                NameObject("/" + role),
                                DictionaryObject(
                                    {NameObject("/MCID"): NumberObject(len(refs))}
                                ),
                            ],
                            b"BDC",
                        ),
                    )
                )
            captioned = role == "Caption" and figure is not None
            if role in ("TH", "TD"):
                if not table:
                    table = obj(f"<< /Type /StructElem /S /Table /P {ref(root)} >>")
                    allkids.append(ref(table))
                    trs = []
                    lastrow = None
                group = rowno.strip() or "1"
                require(group.isdecimal(), "Table row must be a number.")
                if group != lastrow:
                    tr = obj(f"<< /Type /StructElem /S /TR /P {ref(table)} >>")
                    trs.append(ref(tr))
                    lastrow = group
                    d.xref_set_key(table, "K", "[" + " ".join(trs) + "]")
                    cells = []
                up = tr
            else:
                table = None
                if captioned:
                    up = figure[0]
            attributes = ("/Alt " + f.get_pdf_str(alt)) if alt else ""
            if lang:
                require(
                    re.fullmatch(r"[A-Za-z]{2,8}(-[a-zA-Z0-9]{1,8})*", lang),
                    "Enter a language code such as en or uz.",
                )
                attributes += " /Lang " + f.get_pdf_str(lang)
            if role in ("TH", "TD"):
                attributes += " /A " + structure.cell_attrs(
                    role, scope, rowspan, colspan
                )
            x = obj(
                f"<< /Type /StructElem /S /{role} /Pg {ref(p.xref)} /P {ref(up)} /K {k} {attributes} >>"
            )
            if table:
                cells.append(ref(x))
                d.xref_set_key(tr, "K", "[" + " ".join(cells) + "]")
            elif captioned:
                d.xref_set_key(figure[0], "K", "[" + figure[1] + " " + ref(x) + "]")
            else:
                allkids.append(ref(x))
            figure = (x, k) if role == "Figure" else None
            if idx < 0:
                numbers.append((nextkey, ref(x)))
            else:
                refs.append(ref(x))
        for l, r, first in sorted(edits, reverse=True):
            ops.insert(r + 1, ([], b"EMC"))
            ops.insert(l, first)
        if edits:
            source.operations = ops
            stream = obj("<<>>")
            d.update_stream(stream, source.get_data())
            p.set_contents(stream)
        d.xref_set_key(p.xref, "StructParents", str(key))
        d.xref_set_key(p.xref, "Tabs", "/S")
        state.mapping(key, refs)
    state.save(a)
    if a["title"]:
        d.set_metadata({**d.metadata, "title": a["title"]})
        import auditpdf

        auditpdf.display_title(d)
    return pdf(
        d,
        "Tagged draft.pdf",
        "Check heading levels, table rows, captions and reading order manually. This draft does not establish PDF/UA conformance.",
        True,
    )


@task(
    "maptools",
    "Geographic maps and distances",
    "mode=Read viewport|Read point|Measure|Add points|Draw route|Export GeoJSON|Calibrate map;viewport:Map number=1;path:Optional GeoJSON to import=@file;coordinates:Longitude,latitude pairs=~;area",
    "Draw a small area to read its center. For a new north-up map choose Calibrate and enter southwest then northeast corners. For routes, separate pairs with spaces. Use an empty input to export saved features.",
)
def maps(d, a):
    import geoview

    return geoview.work(d, a)


@task(
    "plates",
    "Spot inks and overprint preview",
    "pages=@page;mode=Ink inventory|Composite overprint|Individual plates;dpi=125",
    "Inspect process inks, named spots and output intents. Build a CMYK simulation with overprint, or select individual plates to preview. These raster samples cannot certify the result on a particular press.",
)
def plates(d, a):
    from pypdf import PdfReader

    m = f.mupdf
    reader = PdfReader(io.BytesIO(F.snap(d)), strict=False)
    intents = reader.trailer["/Root"].get("/OutputIntents")
    names = []
    for it in intents.get_object() if intents else []:
        obj = it.get_object()
        names.append(
            str(
                obj.get("/OutputConditionIdentifier")
                or obj.get("/Info")
                or obj.get("/S", "Unnamed")
            )
        )
    intent = ", ".join(names) or "No output intent specified"
    table = []
    q = f.open()
    for i in ids(d, a):
        p = d[i]
        seps = m.fz_page_separations(p.this)
        count = m.fz_count_separations(seps)
        require(count <= 24, "This page uses too many optional inks for this preview.")
        flag = "Yes" if m.fz_page_uses_overprint(p.this) else "No"
        inks = ["Cyan", "Magenta", "Yellow", "Black"] + [
            m.fz_separation_name(seps, n) or f"Spot {n + 1}" for n in range(count)
        ]
        if a["mode"] == "Ink inventory" or (
            a["mode"] == "Individual plates" and "records" not in a
        ):
            for n, ink in enumerate(inks):
                table.append([i + 1, ink, "Process" if n < 4 else "Spot", flag, n])
            continue
        indices = [r[-1] for r in a.get("records", []) if r[0] == i + 1]
        if a["mode"] == "Individual plates" and not indices:
            continue
        for k in range(count):
            m.fz_set_separation_behavior(seps, k, m.FZ_SEPARATION_SPOT)
        scale = min(
            max(72, a["dpi"]) / 72,
            3600 / max(p.rect.width, p.rect.height),
            math.sqrt(56000000 / (len(inks) * p.rect.width * p.rect.height)),
        )
        pix = m.fz_new_pixmap_from_page_with_separations(
            p.this,
            f.JM_matrix_from_py(f.Matrix(scale, scale)),
            m.fz_device_cmyk(),
            seps,
            0,
        )
        require(pix.n() == len(inks), "This page has an unsupported plate layout.")
        if a["mode"] == "Composite overprint":
            cv = (
                m.fz_clone_pixmap_area_with_different_seps(
                    pix,
                    m.fz_pixmap_bbox(pix),
                    m.fz_device_cmyk(),
                    m.FzSeparations(),
                    m.FzColorParams(),
                    m.FzDefaultColorspaces(),
                )
                if count
                else pix
            )
            rgbpix = f.Pixmap(f.csRGB, cv)
            dest = q.new_page(width=p.rect.width, height=p.rect.height)
            dest.insert_image(dest.rect, stream=rgbpix.tobytes("png"))
        else:
            raw = bytes(m.fz_pixmap_samples_memoryview(pix))
            require(pix.stride() == pix.w() * pix.n(), "Unrecognized raster stride.")
            for index in indices:
                gray = ImageOps.invert(
                    Image.frombytes("L", (pix.w(), pix.h()), raw[index :: pix.n()])
                )
                dest = q.new_page(width=p.rect.width, height=p.rect.height + 26)
                place(
                    dest,
                    (8, 4, p.rect.width - 8, 22),
                    f"Page {i + 1}    /    {inks[index]}",
                    10,
                )
                dest.insert_image(
                    f.Rect(0, 26, p.rect.width, p.rect.height + 26),
                    stream=picture(gray),
                )
    if table:
        return rows(
            "Page|Ink|Type|Uses overprint",
            table,
            "Preview plates" if a["mode"] == "Individual plates" else "",
            note=intent + ". Process channels are listed even when empty.",
        )
    return pdf(
        q,
        "Ink proof.pdf",
        intent + ". Raster simulation. Check plate order and profile with the printer.",
        True,
    )


@task(
    "retag",
    "Edit existing accessibility tags",
    "language:Document language;title:Document title",
    "Change text roles, sibling order, accessible descriptions, cell spans and table headers. Leave the title or language blank to preserve it.",
)
def retag(d, a):
    import tagrepair

    return tagrepair.revise(d, a)
