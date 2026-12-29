from tasks import *
from inspectpdf import found


def requirearea(p, a):
    r = rect(p, a)
    require(r and not r.is_empty, "Drag an area on the page first.")
    return r


@task(
    "replaceall",
    "Find and replace with preview",
    "pages;find;replacement;match_case=no;whole_word=no",
    "Change individual replacements in the table. Check the page preview for font substitutions and spacing.",
)
def replace(d, a):
    if "records" not in a:
        if a.get("whole_word"):
            require(a["find"], "Enter search text.")
            a.update(
                mode="Regular expression",
                find=r"(?<!\w)" + re.escape(a["find"]) + r"(?!\w)",
            )
        return rows(
            "Page|Original|Replacement",
            [
                [i + 1, m, a["replacement"], sp["size"], list(r)]
                for i, m, r, sp in found(d, a)
            ],
            "Replace selected",
            editable=[2],
        )
    for n in {r[0] for r in a["records"]}:
        p = d[n - 1]
        group = [r for r in a["records"] if r[0] == n]
        rmtext(p, [f.Rect(r[-1]) for r in group])
        for _, m, t, size, b in group:
            place(p, f.Rect(b), t, size)


def reorder(p, refs):
    p.parent.xref_set_key(
        p.xref, "Contents", "[" + " ".join(f"{x} 0 R" for x in refs) + "]"
    )


def tagnew(p, old, tag):
    for ref in set(p.get_contents()) - old:
        p.parent.xref_set_key(ref, "FolioGroup", f.get_pdf_str(tag))


def removegroup(p, tag):
    reorder(
        p,
        [
            x
            for x in p.get_contents()
            if p.parent.xref_get_key(x, "FolioGroup")[1] != tag
        ],
    )


@task(
    "reflow",
    "Reflow a text block",
    "area;replacement=~;fit=Fit in box|Grow to fit text|Keep exact type size;width:Width in points (0 keeps width)=0;height:Height in points (0 keeps height)=0;align=left|center|right|justify;size=11.0;line_spacing=1.25;letter_spacing=0.0;horizontal_percent=100;paragraph_gap=0.0;list_style=Plain|Bullets|Numbered;indent:Left indent in points=0.0;first_number:Start numbering at=1;group_lines=yes;shift_following=no",
    "Select a complete paragraph to load its text. Grow to fit keeps the type size. Enable Shift following to move lower text in the same column.",
)
def reflow(d, a):
    p = d[a["i"]]
    src = requirearea(p, a)
    r = f.Rect(src)
    if a["width"] > 0:
        r.x1 = r.x0 + a["width"]
    if a["height"] > 0:
        r.y1 = r.y0 + a["height"]
    require(
        min(r.width, r.height) > 2
        and 4 <= a["size"] <= 240
        and 0.6 <= a["line_spacing"] <= 5,
        "Check the block dimensions, type size and line spacing.",
    )
    text = a["replacement"] or p.get_text(clip=src, sort=True).strip()
    require(text.strip(), "Select text or enter a paragraph.")
    items = [s for s in text.splitlines() if s.strip()]
    if a["list_style"] != "Plain":
        tag = "ol" if a["list_style"] == "Numbered" else "ul"
        htmltext = (
            f"<{tag}>"
            + "".join("<li>" + plain(v) + "</li>" for v in items)
            + f"</{tag}>"
        )
    else:
        htmltext = (" " if a["group_lines"] else "<br>").join(map(plain, items))
    css = "body{margin:0;font:%.2fpt sans-serif;line-height:%.3f;text-align:%s;}" % (
        a["size"],
        a["line_spacing"],
        a["align"],
    )
    require(0 <= a.get("indent",0) < r.width - 2 and 1 <= a.get("first_number",1) <= 99999, "Check left indent and starting number.")
    custom = bool(
        a.get("indent") or a.get("first_number",1) != 1 or
        a.get("letter_spacing")
        or a.get("horizontal_percent", 100) != 100
        or a.get("paragraph_gap")
    )
    fit = a.get("fit", "Fit in box")
    if fit == "Grow to fit text":
        maxbox = f.Rect(r)
        maxbox.y1 = (p.rect * p.derotation_matrix).y1
        if custom:
            need = typeset(p, maxbox, a, items, measure=True)
        else:
            with f.open() as test:
                sample = test.new_page(width=maxbox.width, height=maxbox.height)
                space, scale = sample.insert_htmlbox(
                    sample.rect, htmltext, css=css, scale_low=1
                )
                require(
                    space >= 0 and scale >= 0.999,
                    "The paragraph would run off this page. Choose a wider box.",
                )
                need = maxbox.height - space + 0.3
        r.y1 = max(r.y1, min(maxbox.y1, r.y0 + need))
    if (r.y1 > src.y1 + 1 and not a["shift_following"]) or r.x1 > src.x1 + 1:
        expanded = []
        if r.x1 > src.x1 + 1:
            expanded.append(f.Rect(src.x1 + 1, src.y0, r.x1, r.y1))
        if r.y1 > src.y1 + 1 and not a["shift_following"]:
            expanded.append(f.Rect(src.x0, src.y1 + 1, r.x1, r.y1))
        for trace in p.get_texttrace():
            if trace["type"] != 3 and any(
                area.intersects(trace["bbox"]) for area in expanded
            ):
                raise ValueError(
                    "The new paragraph would cover other text. Narrow the box or use Shift following."
                )
    require(
        (p.rect * p.derotation_matrix).contains(r),
        "The resized block would extend past the page.",
    )
    if a["shift_following"] and abs(src.y1 - r.y1) > 1:
        import objectops

        delta = r.y1 - src.y1
        tree = objectops.Tree(d, a["i"])
        selected = []
        changes = {}
        for it in tree.visible:
            if it.kind != "Text":
                continue
            b = it.box
            if (src + (-1, -1, 1, 1)).contains(b):
                changes[it.ident] = ("Delete", 0, 0, None)
            elif b.y0 >= src.y1 and b.x1 > src.x0 and b.x0 < src.x1:
                require(
                    b.y1 + delta <= (p.rect * p.derotation_matrix).height,
                    "Lower text would leave the page. Reduce height.",
                )
                changes[it.ident] = ("Move", 0, delta, None)
            elif b.intersects(src):
                raise ValueError(
                    "Select the complete original text block before shifting later paragraphs."
                )
            else:
                continue
            selected.append(it)
        require(
            any(z[0] == "Delete" for z in changes.values()),
            "Select at least one complete paragraph.",
        )
        tree.check(selected, a)
        tree.apply(d, changes)
        p = d[a["i"]]
    else:
        rmtext(p, [src])
    if custom:
        typeset(p, r, a, items)
    else:
        space, factor = p.insert_htmlbox(
            r, htmltext, css=css, scale_low=0 if fit == "Fit in box" else 1
        )
        require(
            space >= 0 and factor > 0,
            "The text does not fit. Choose Grow to fit text or a larger box.",
        )
        if factor < 0.999:
            return pdf(
                d,
                "Reflowed paragraph.pdf",
                f"Text scaled to {factor:.0%} of the requested size. Review the line breaks.",
            )


@task(
    "pictures",
    "Edit embedded images",
    "operation=Transform|Replace|Delete|Export;path:Replacement image=@file;angle=0.0;mirror=no;flip=no;crop_percent=0.0;opacity=100;scale:Scale percent=100;dx=0.0;dy=0.0",
    "Choose images on the current page. Each repeated placement can be edited separately.",
)
def images(d, a):
    import objectops

    return objectops.pictures(d, a)


@task(
    "objects",
    "Select and arrange page objects",
    "area;operation=Move|Delete|Front|Back|Lock|Unlock;dx=10.0;dy=10.0",
    "Select complete text blocks, images and paths. Lock prevents changes from the object and picture tools until you unlock or close the document. Stacking needs separate, self-contained streams.",
)
def objects(d, a):
    import objectops

    return objectops.objects(d, a)


@task(
    "gridtable",
    "Create or edit a table",
    "area;source=New table|Existing grid|Aligned text|Filer table;table_index:Table number in selection=1;rows=3;columns=3;name=Table 1;size=11.0;heading=yes",
    "Select the grid or aligned columns. Only the detected table is replaced. Edit cells, add columns or uncheck rows to remove them. Reopen a Filer table by name to resize it.",
)
def tables(d, a):
    p = d[a["i"]]
    box = requirearea(p, a)
    name = a["name"]
    tag = "table:" + name
    props = d.xref_get_key(p.xref, "FolioTables")
    data = json.loads(props[1]) if props[0] == "string" else {}
    require(name.strip(), "Enter a table name.")
    # Accept saved actions from before the rename as well as the new UI label.
    reopen = a["source"] in ("Filer table", "Folio table")
    adopting = a["source"] in ("Existing grid", "Aligned text")
    if "records" not in a:
        require(
            1 <= a["columns"] <= 60 and 1 <= a["rows"] <= 500,
            "Use 1–60 columns and 1–500 rows.",
        )
        grid = [[""] * a["columns"] for _ in range(a["rows"])]
        note = "Double-click to edit a cell. Uncheck rows to remove them."
        if adopting:
            bytext = a["source"] == "Aligned text"
            found = p.find_tables(
                clip=box, strategy="text" if bytext else "lines", min_words_vertical=2
            )
            hit = sorted(found.tables, key=lambda v: (v.bbox[1], v.bbox[0]))
            k = int(a.get("table_index", 1))
            require(
                hit,
                "No table found. Choose the other detection mode or select a wider region.",
            )
            require(
                1 <= k <= len(hit),
                f"{len(hit)} tables found. Select a valid table number.",
            )
            source = hit[k - 1]
            grid = [[v or "" for v in row] for row in source.extract()]
            if bytext:
                grid = [row for row in grid if any(t.strip() for t in row)]
            box = f.Rect(source.bbox)
            note = f"Table {k} of {len(hit)}. Review the detected cells. Merged cells will become a rectangular grid."
        elif reopen:
            require(name in data, "No table with this name on this page.")
            grid = data[name]
        require(
            grid and grid[0] and len(grid) <= 500 and len(grid[0]) <= 60,
            "Select one smaller table.",
        )
        n = len(grid[0])
        return rows(
            "|".join(f"Column {j + 1}" for j in range(n)),
            grid,
            "Preview table",
            editable=list(range(n)),
            grid=True,
            tableEditor=True,
            keepFiltered=True,
            note=note,
            again={"detected_box": list(box)},
        )
    if adopting:
        import objectops

        require("detected_box" in a, "Detect the table before applying changes.")
        box = f.Rect(a["detected_box"])
        tree = objectops.Tree(d, a["i"])
        target = box + (-1, -1, 1, 1)
        items = [
            t
            for t in tree.visible
            if t.kind in ("Text", "Path") and target.contains(t.box)
        ]
        require(
            any(t.kind == "Text" for t in items)
            or not any(any(row) for row in a["records"]),
            "The cell text is part of a larger drawing. Select a simpler table.",
        )
        require(
            not any(
                t.kind == "Text"
                and box.intersects(t.box)
                and not target.contains(t.box)
                for t in tree.visible
            ),
            "A text group crosses the table edge. The original is unchanged.",
        )
        if items:
            tree.check(items, a)
            tree.apply(d, {t.ident: ("Delete", 0, 0, None) for t in items})
            p = d[a["i"]]
    if not reopen:
        require(
            name not in data,
            "This table name already exists. Choose another name or use Filer table.",
        )
    removegroup(p, tag)
    old = set(p.get_contents())
    grid = a["records"]
    require(
        grid
        and grid[0]
        and len(grid) <= 500
        and len(grid[0]) <= 60
        and all(len(v) == len(grid[0]) for v in grid),
        "Use a rectangular table up to 500 rows by 60 columns.",
    )
    h = box.height / len(grid)
    w = box.width / len(grid[0])
    require(w > 5 and h > 5, "Choose a larger table area.")
    for j, row in enumerate(grid):
        for k, t in enumerate(row):
            x = box.x0 + w * k
            y = box.y0 + h * j
            r = f.Rect(x, y, x + w, y + h)
            p.draw_rect(
                r,
                color=(0.4, 0.5, 0.65),
                fill=(0.88, 0.93, 1) if j == 0 and a["heading"] else (1, 1, 1),
                width=0.7,
            )
            place(p, r + (2, 2, -2, -2), t, a["size"])
    tagnew(p, old, tag)
    data[name] = grid
    d.xref_set_key(
        p.xref, "FolioTables", f.get_pdf_str(json.dumps(data, ensure_ascii=True))
    )


@task(
    "links",
    "Links and destinations",
    "pages=@page;mode=Create|Edit|Remove|Detect web addresses;area;target:HTTPS address or page number",
    "Use a page number or a full HTTP or HTTPS address. Detected destinations need review.",
)
def links(d, a):
    def dest(t):
        if t.isdecimal():
            require(1 <= int(t) <= len(d), "Invalid page number.")
            return dict(kind=f.LINK_GOTO, page=int(t) - 1, to=f.Point(0, 0))
        require(
            re.fullmatch(r"https?://[^\s]+", t, re.I),
            "Use an HTTP or HTTPS link or a page number.",
        )
        return dict(kind=f.LINK_URI, uri=t)

    if a["mode"] == "Create":
        p = d[a["i"]]
        p.insert_link({"from": requirearea(p, a), **dest(a["target"])})
        return
    if "records" not in a:
        data = []
        for i in ids(d, a):
            p = d[i]
            if a["mode"].startswith("Detect"):
                for w in p.get_text("words"):
                    if re.match(r"https?://", w[4]):
                        data.append([i + 1, w[4].rstrip(".,;)"), 0, list(w[:4])])
            else:
                for l in p.get_links():
                    data.append(
                        [
                            i + 1,
                            l.get("uri", str(l.get("page", -1) + 1)),
                            l["xref"],
                            list(l["from"] * p.derotation_matrix),
                        ]
                    )
        return rows(
            "Page|Destination",
            data,
            "Apply links",
            editable=[1],
            checked=a["mode"] != "Remove",
        )
    for num, t, x, box in a["records"]:
        p = d[num - 1]
        if x:
            l = next(l for l in p.get_links() if l["xref"] == x)
            p.delete_link(l)
        if a["mode"] != "Remove":
            p.insert_link({"from": f.Rect(box), **dest(t)})


@task(
    "repeat",
    "Backgrounds and repeating elements",
    "pages;type=Background|Header|Footer|Watermark;mode=Set|Remove|Replace printed text|Remove printed text;match:Printed text contains (optional);content:Text (use {page} for number);path:Background image=@file;color=#edf3fa;size=14.0",
    "Set or remove Filer elements by type. For printed headers, footers or text watermarks, review individual matches. Scanned images require OCR or a scan correction.",
)
def repeat(d, a):
    if a["mode"].endswith("printed text"):
        import runningtext

        return runningtext.run(d, a)
    for i in ids(d, a):
        p = d[i]
        tag = "repeat:" + a["type"]
        removegroup(p, tag)
        if a["mode"] == "Remove":
            continue
        old = set(p.get_contents())
        b = p.rect * p.derotation_matrix
        if a["type"] == "Background":
            if a["path"]:
                p.insert_image(b, filename=str(file(a["path"])), overlay=False)
            else:
                p.draw_rect(b, color=None, fill=rgb(a["color"]), overlay=False)
        else:
            y = {"Header": 15, "Footer": b.height - 44, "Watermark": b.height / 2}[
                a["type"]
            ]
            require(
                a["content"].strip() and 1 <= a["size"] <= 180,
                "Enter text and choose a size that fits.",
            )
            spare = p.insert_textbox(
                (10, y, b.width - 10, min(b.height, y + max(32, a["size"] * 2))),
                a["content"].replace("{page}", str(i + 1)),
                fontsize=a["size"],
                align=1,
                color=rgb(a["color"]),
                fill_opacity=0.38 if a["type"] == "Watermark" else 1,
                fontname="FolioLabel" if F.fontpath() else "helv",
                fontfile=F.fontpath(),
            )
            require(
                spare >= 0,
                "This label does not fit. Use a smaller size or shorter text.",
            )
        tagnew(p, old, tag)


@task(
    "layerorder",
    "Manage artwork layers",
    "mode=Default visibility|Flatten selected into page|Flatten visible artwork|Move layer first|Move artwork to layer;destination:Destination layer name",
    "Flatten selected makes those layers permanent, retaining text and vectors. Flatten visible artwork creates page images. Move layer first changes the list order. To transfer artwork, enter an existing target name, then check only source layers. The target visibility applies to moved content.",
)
def artwork(d, a):
    if "records" not in a:
        return rows(
            "ID|Layer|Visible",
            [[x, c["name"], c["on"]] for x, c in d.get_ocgs().items()],
            "Use checked layers",
            checked=False
            if a["mode"].startswith(("Move", "Flatten selected"))
            else [bool(c["on"]) for c in d.get_ocgs().values()],
            keepFiltered=True,
            allowEmpty=a["mode"] == "Default visibility",
        )
    enabled = [r[0] for r in a["records"]]
    if a["mode"] == "Move artwork to layer":
        import layerops
        return layerops.transfer(d, enabled, a.get("destination","").strip())
    if a["mode"].startswith("Flatten selected"):
        import layerops

        return layerops.flatten(d, enabled)
    off = [x for x in d.get_ocgs() if x not in enabled]
    if a["mode"].startswith("Move"):
        d.xref_set_key(
            d.pdf_catalog(),
            "OCProperties/D/Order",
            "[" + " ".join(f"{x} 0 R" for x in enabled + off) + "]",
        )
        return
    d.set_layer(-1, on=enabled, off=off)
    if a["mode"].startswith("Flatten"):
        doc = f.open(stream=clean(d))
        q = f.open()
        for p in doc:
            imagepage(q, pixels(p), p.rect.width, p.rect.height)
        return pdf(q, "Flattened layers.pdf", copy=True)


@task("richtext", "Formatted text preview", group="_internal")
def richtext(d, a):
    p = d[a["i"]]
    box = requirearea(p, a)
    rmtext(p, [box])
    _, scale = p.insert_htmlbox(box, a["markup"], css="body{margin:0;line-height:1.2}")
    require(scale > 0, "Choose a larger text area.")
    return pdf(
        d,
        "Formatted.pdf",
        f"Text scaled to {scale:.0%} of selected size. Check the line breaks before saving.",
    )


@task(
    "textgroups",
    "Group text or split into editable lines",
    "area;operation=Group lines|Split into lines;replacement:Optional text, one line per row=~;size=12.0;line_spacing=1.2;color=#1a283a",
    "Select complete horizontal lines. Grouping creates a single Filer text object. Splitting creates one editable object per line. The chosen type size and color replace existing styles.",
)
def textgroups(d, a):
    import editing

    p = d[a["i"]]
    box = requirearea(p, a)
    require(not p.rotation, "Rotate this page upright before regrouping.")
    size = a["size"]
    advance = size * a["line_spacing"]
    require(
        4 <= size <= 250 and 0.6 * size <= advance <= 6 * size,
        "Check the font size and line spacing.",
    )
    selected = []
    for _, obj in editing.elements(p):
        if obj["type"] != "text" or not box.intersects(f.Rect(obj["box"])):
            continue
        require(obj["id"] not in a.get("locks", []), "Unlock this object first.")
        require(
            (box + (-3, -3, 3, 3)).contains(f.Rect(obj["box"])),
            "Include the complete text object.",
        )
        selected.append(obj)
    text = a["replacement"].strip() or p.get_text(clip=box, sort=True).strip()
    require(text, "Select complete text lines or enter the new content.")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    font = f.Font(fontfile=F.fontpath()) if F.fontpath() else f.Font("helv")
    require(F.fontpath(), "Install a system sans-serif font.")
    require(
        max(font.text_length(t, fontsize=size) for t in lines) <= box.width + 1,
        "Choose a wider area or a smaller type size.",
    )
    require(
        size * 1.3 + (len(lines) - 1) * advance <= box.height + 1,
        "Select a taller area or reduce the size or line spacing.",
    )
    for obj in selected:
        editing.remove(p, obj["id"])
    if p.get_text(clip=box).strip():
        rmtext(p, [box])
    parts = lines if a["operation"] == "Split into lines" else ["\n".join(lines)]
    for n, part in enumerate(parts):
        at = f.Point(box.x0, box.y0 + size + n * advance)
        F.live_write(
            p,
            at,
            dict(
                text=part,
                live=True,
                advance=advance,
                size=size,
                font="sans",
                color=a["color"],
            ),
            0,
        )
    return pdf(
        d,
        "Text blocks.pdf",
        f"Created {len(parts)} editable text object(s). Click with the Text tool to edit.",
    )


def typeset(p, box, a, items, measure=False):
    # Measure advances with the same font used in the PDF. Absolute origins
    # preserve real letter spacing when an HTML renderer ignores CSS tracking.
    path = F.fontpath()
    require(
        path and not p.rotation,
        "Manual typography needs a system font and an upright page.",
    )
    font = f.Font(fontfile=path)
    size = a["size"]
    advance = size * a["line_spacing"]
    spacing = a["letter_spacing"]
    scale = a.get("horizontal_percent", 100) / 100
    gap = a.get("paragraph_gap", 0.0)
    require(
        4 <= size <= 240
        and 0.6 * size <= advance <= 5 * size
        and -0.2 * size <= spacing <= size
        and 0 <= gap <= 150
        and 0.3 <= scale <= 3,
        "Check size and spacing. Use 30–300% horizontal scale.",
    )

    def width(t):
        return (
            font.text_length(t, fontsize=size) + max(0, len(t) - 1) * spacing
        ) * scale

    box = f.Rect(box)
    box.x0 += a.get("indent",0)
    groups = (
        [" ".join(items)] if a["group_lines"] and a["list_style"] == "Plain" else items
    )
    lines = []
    for idx, line in enumerate(groups):
        prefix = {"Plain": "", "Bullets": "• ", "Numbered": str(idx + a.get("first_number",1)) + ". "}[
            a["list_style"]
        ]
        current = ""
        for word in (prefix + line).split():
            candidate = (current + " " + word).strip()
            if current and width(candidate) > box.width:
                lines.append((current, False))
                current = word
            else:
                current = candidate
            require(
                width(current) <= box.width + 0.05,
                "An unbroken word is too wide. Enlarge the region or reduce the size.",
            )
        if current:
            lines.append((current, True))
    require(
        lines and sum(len(t) for t, _ in lines) <= 8000, "Use a smaller text selection."
    )
    need = (len(lines) - 1) * advance + size * 1.3 + gap * max(0, len(groups) - 1)
    require(
        need <= box.height + 1, "Increase the block height or reduce size and spacing."
    )
    if measure:
        return need
    y = box.y0 + size
    shape = p.new_shape()
    for text, end in lines:
        extra = box.width - width(text)
        x = (
            box.x0
            + {"left": 0, "right": 1, "center": 0.5, "justify": 0}[a["align"]] * extra
        )
        expand = (
            extra / text.count(" ")
            if a["align"] == "justify" and not end and " " in text
            else 0
        )
        if expand:
            for word in text.split():
                shape.insert_text(
                    f.Point(x, y),
                    word,
                    fontsize=size,
                    fontname="FolioSpacing",
                    fontfile=path,
                    color=rgb(a.get("color", "#172338")),
                )
                x += width(word + " ") + spacing * scale + expand
            y += advance
            continue
        pt = f.Point(x, y)
        shape.insert_text(
            pt,
            text,
            fontsize=size,
            fontname="FolioSpacing",
            fontfile=path,
            color=rgb(a["color"] if "color" in a else "#172338"),
        )
        y += advance + (gap if end else 0)
    shape.commit()
    # Tc and Tz are standard PDF text-state parameters. Reset on every BT.
    ref = p.get_contents()[-1]
    raw = p.parent.xref_stream(ref)
    from pypdf.generic import ContentStream, DecodedStreamObject, FloatObject

    decoded = DecodedStreamObject()
    decoded.set_data(raw)
    content = ContentStream(decoded, None)
    ops = []
    for args, op in content.operations:
        ops.append((args, op))
        if op == b"BT":
            ops.extend(
                [([FloatObject(spacing)], b"Tc"), ([FloatObject(scale * 100)], b"Tz")]
            )
    content.operations = ops
    p.parent.update_stream(ref, content.get_data())
