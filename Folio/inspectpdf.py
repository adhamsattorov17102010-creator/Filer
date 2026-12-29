from tasks import *


@task("glyphcheck", "Check text before saving", group="_internal")
def glyphcheck(d, a):
    import documentcheck

    return reply("checks", json.dumps(documentcheck.missing(d)).encode())


@task("propose", "Suggest outline from tags and text styles", group="reading")
def propose(d, a):
    import documentcheck

    try:
        tagged = documentcheck.headings(d)
    except Exception:
        tagged = []
    if tagged:
        return rows(
            "Level|Heading|Page",
            tagged,
            note="Headings found in the structure tags. Use Edit bookmark tree to review them before applying.",
        )
    style = Counter()
    lines = []
    for p in d:
        for line in textlines(p):
            text = "".join(s["text"] for s in line["spans"]).strip()
            if not text:
                continue
            size = round(max(s["size"] for s in line["spans"]))
            style[size] += len(text)
            if len(text) < 155:
                lines.append((p.number + 1, text, size))
    base = style.most_common(1)[0][0] if style else 12
    sizes = sorted([s for s in style if s >= base * 1.15], reverse=True)[:4]
    out = []
    last = 0
    for p, t, z in lines:
        if z in sizes:
            last = min(sizes.index(z) + 1, last + 1)
            out.append([last, t, p])
    return reply(
        "rows",
        json.dumps(out).encode(),
        headers=["Level", "Heading", "Page"],
        note="Use Edit bookmark tree to apply suggested headings.",
    )


@task(
    "labels",
    "Numbering sections",
    "start:Start on page=@page;style=Decimal|Roman lower|Roman upper|Letters upper|Letters lower|Prefix only;prefix;first:Start number=1",
    "Preserves labels before and after this section.",
    group="reading",
)
def labels(d, a):
    n = int(a["start"]) - 1
    require(0 <= n < len(d), "Choose a page in this file.")
    rules = [r for r in d.get_page_labels() if r["startpage"] != n]
    code = ["D", "r", "R", "A", "a", ""][
        [
            "Decimal",
            "Roman lower",
            "Roman upper",
            "Letters upper",
            "Letters lower",
            "Prefix only",
        ].index(a["style"])
    ]
    rules.append(
        dict(
            startpage=n,
            style=code,
            prefix=a["prefix"],
            firstpagenum=max(1, int(a["first"])),
        )
    )
    if n and not any(r["startpage"] == 0 for r in rules):
        rules.append(dict(startpage=0, style="D"))
    d.set_page_labels(sorted(rules, key=lambda r: r["startpage"]))


@task(
    "contextfind",
    "Advanced search",
    "find;pages;whole_word=no;case_sensitive=no;content=yes;comments=yes;forms=yes",
    "Search text, notes or fields and jump to a selected match.",
    group="reading",
)
def find(d, a):
    term = a["find"].strip()
    require(term, "Enter search text.")
    pattern = re.compile(
        (r"(?<!\w)" if a["whole_word"] else "")
        + re.escape(term)
        + (r"(?!\w)" if a["whole_word"] else ""),
        0 if a["case_sensitive"] else re.I,
    )
    data = []
    for j in ids(d, a):
        p = d[j]

        def test(kind, t, r):
            for match in pattern.finditer(t or ""):
                data.append(
                    [
                        j + 1,
                        kind,
                        t[max(0, match.start() - 65) : match.end() + 85].replace(
                            "\n", " "
                        ),
                        list(r(match) if callable(r) else r),
                    ]
                )

        if a["content"]:
            display = p.get_displaylist(annots=False)
            textpage = f.TextPage(display.get_textpage(flags=f.TEXTFLAGS_RAWDICT & ~f.TEXT_PRESERVE_IMAGES))
            for b in textpage.extractRAWDICT()["blocks"]:
                for line in b.get("lines", []):
                    chars = [c for span in line["spans"] for c in span["chars"]]
                    boxes = [c["bbox"] for c in chars for _ in c["c"]]
                    def bounds(match):
                        r = f.Rect()
                        for box in boxes[match.start():match.end()]:
                            r |= f.Rect(box)
                        return r
                    test("Text", "".join(c["c"] for c in chars), bounds)
        if a["comments"]:
            for n in p.annots():
                test("Note", n.info["content"], n.rect)
        if a["forms"]:
            for field in p.widgets():
                test("Field", str(field.field_value or ""), field.rect)
        if len(data) >= 10000:
            break
    return rows("Page|Source|Context", data[:10000])


@task(
    "collection",
    "Search a PDF folder",
    "folder=@folder;find;include_subfolders=no;keep_index=no;clear_index=no",
    "A saved index contains extracted text. Index saving is optional and can be cleared here.",
    group="reading",
    needs=False,
)
def index(d, a):
    import sqlite3

    base = folder(a["folder"])
    path = Path(a["home"]) / "search.sqlite"
    from contextlib import closing
    target = str(path) if a["keep_index"] else ":memory:"
    with closing(sqlite3.connect(target)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS docs (name TEXT PRIMARY KEY,stamp TEXT,content TEXT)"
        )
        if a["clear_index"]:
            db.execute("DELETE FROM docs")
        seen = set()
        results = []
        bad = 0
        for p in base.rglob("*") if a["include_subfolders"] else base.iterdir():
            if p.suffix.lower() != ".pdf" or not p.is_file():
                continue
            try:
                key = str(p)
                stamp = str(p.stat().st_mtime_ns) + ":" + str(p.stat().st_size)
                old = db.execute(
                    "SELECT content FROM docs WHERE name=? AND stamp=?", (key, stamp)
                ).fetchone()
                if old:
                    text = json.loads(old[0])
                else:
                    with f.open(p) as src:
                        if src.needs_pass:
                            continue
                        text = [page.get_text(sort=True) for page in src]
                    db.execute(
                        "INSERT OR REPLACE INTO docs VALUES (?,?,?)",
                        (key, stamp, json.dumps(text)),
                    )
                seen.add(key)
                for i, s in enumerate(text):
                    pos = s.casefold().find(a["find"].casefold())
                    if pos >= 0 and len(results) < 5000:
                        results.append(
                            [
                                i + 1,
                                key,
                                s[max(0, pos - 40) : pos + len(a["find"]) + 70].replace(
                                    "\n", " "
                                ),
                            ]
                        )
                    if len(results) > 5000:
                        break
            except Exception:
                bad += 1
        if a["keep_index"]:
            stale = []
            for (name,) in db.execute("SELECT name FROM docs"):
                p = Path(name)
                if name not in seen and (p.parent == base or
                        (a["include_subfolders"] and base in p.parents)):
                    stale.append((name,))
            db.executemany("DELETE FROM docs WHERE name=?", stale)
    if a["clear_index"] and not a["keep_index"]:
        path.unlink(missing_ok=True)
    return rows(
        "Page|Document|Match",
        results[:5000],
        note=f"{len(results)} matching pages. {bad} unreadable files. Encrypted files are skipped.",
        external=True,
    )


def inventory(d):
    catalog = d.pdf_catalog()
    fonts = {}
    images = {}
    entries = []
    textlen = words = 0
    for p in d:
        content = p.get_text()
        wc = len(content.split())
        textlen += len(content)
        words += wc
        ff = []
        for x, ext, kind, name, base, *rest in p.get_fonts():
            key = f"{x} {name}"
            ff.append(key)
            if key not in fonts:
                try:
                    size = len(d.extract_font(x)[3] or b"")
                except Exception:
                    size = 0
                fonts[key] = dict(
                    format=kind, embedded=bool(size), bytes=size, resource=base
                )
        for img in p.get_images():
            x = img[0]
            images[str(x)] = dict(
                width=img[2], height=img[3], bytes=len(d.xref_stream_raw(x) or b"")
            )
        entries.append(
            dict(
                page=p.number + 1,
                label=p.get_label(),
                points=list(p.rect)[2:],
                rotation=p.rotation,
                words=wc,
                characters=len(content),
                fonts=ff,
                links=len(p.get_links()),
                fields=[
                    {
                        "name": t.field_name,
                        "type": t.field_type_string,
                        "tooltip": t.field_label,
                    }
                    for t in p.widgets()
                ],
                annotations=[n.type[1] for n in p.annots()],
            )
        )
    return dict(
        metadata=d.metadata,
        permissions=d.permissions,
        tagged=d.xref_get_key(catalog, "StructTreeRoot")[0] != "null",
        xfa=d.xref_get_key(catalog, "AcroForm/XFA")[0] != "null",
        words=words,
        characters=textlen,
        page_count=len(d),
        pages=entries,
        images=images,
        fonts=fonts,
        attachments=d.embfile_names(),
        layers=d.get_ocgs(),
        repaired=d.is_repaired,
    )


@task(
    "inventory",
    "Document statistics and fonts",
    "format=Report|JSON|Page counts|Font list",
    group="reading",
)
def stats(d, a):
    data = inventory(d)
    data["counting"] = "Whitespace separates words. Characters include spaces and extracted line breaks."
    if a.get("selection"):
        text = a["selection"]
        data["selection"] = {"words":len(text.split()),"characters":len(text)}
    kind = a["format"]
    if kind == "Page counts":
        return rows(
            "Page|Label|Words|Characters|Size in points",
            [
                [p["page"], p["label"], p["words"], p["characters"], p["points"]]
                for p in data["pages"]
            ],
        )
    if kind == "Font list":
        return rows(
            "Reference and name|Type|Embedded|Bytes",
            [
                [k, v["format"], v["embedded"], v["bytes"]]
                for k, v in data["fonts"].items()
            ],
        )
    js = json.dumps(data, ensure_ascii=False, indent=2, default=str)
    if kind == "JSON":
        return output(js.encode(), "Document analysis.json")
    return report(
        f"{len(d):,} pages     •     {data['words']:,} words     •     {data['characters']:,} characters\n\n"
        + js
    )


def scriptinfo(d):
    for x in range(1, d.xref_length()):
        if (
            d.xref_get_key(x, "S")[1] == "/JavaScript"
            or d.xref_get_key(x, "JS")[0] != "null"
        ):
            kind, source = d.xref_get_key(x, "JS")
            if kind == "xref":
                source = (d.xref_stream(int(source.split()[0])) or b"").decode(
                    errors="replace"
                )
            yield [x, str(source)[:30000]]


@task(
    "inspecthidden",
    "Inspect hidden data and scripts",
    "view=Hidden information|Scripts (read only)|Size by component|Multimedia and 3D objects",
)
def audit(d, a):
    kind = a["view"]
    if kind.startswith("Scripts"):
        return rows(
            "Object|Source",
            list(scriptinfo(d)),
            note="Script source is displayed as plain text. Filer does not execute these scripts.",
        )
    if kind.startswith("Multimedia"):
        out = []
        for x in range(1, d.xref_length()):
            t = d.xref_get_key(x, "Subtype")[1]
            if t in (
                "/3D",
                "/RichMedia",
                "/Movie",
                "/Sound",
                "/U3D",
                "/PRC",
                "/Screen",
            ):
                out.append([x, t, d.xref_object(x)[:4000]])
        return rows(
            "Object|Type|Dictionary",
            out,
            note="Media and 3D objects are inspected without playback.",
        )
    if kind.startswith("Size"):
        data = []
        total = Counter()
        for x in range(1, d.xref_length()):
            if not d.xref_is_stream(x):
                continue
            b = len(d.xref_stream_raw(x) or b"")
            typ = d.xref_get_key(x, "Subtype")[1]
            obj = d.xref_get_key(x, "Type")[1]
            kind = (
                typ
                if typ != "null"
                else obj
                if obj != "null"
                else "Content or resource"
            )
            total[kind] += b
            data.append([x, kind, b])
        return rows(
            "Object|Kind|Bytes",
            sorted(data, key=lambda r: -r[2]),
            note="    ".join(
                f"{k}  {v / 1024:.1f} KB" for k, v in total.most_common(6)
            ),
        )
    return report(
        json.dumps(
            dict(
                attributes=d.metadata,
                xml=d.get_xml_metadata()[:10000],
                embedded=d.embfile_names(),
                layers=d.get_ocgs(),
                script_objects=[x[0] for x in scriptinfo(d)],
                hidden_text_pages=[
                    p.number + 1
                    for p in d
                    if any(s["type"] == 3 for s in p.get_texttrace())
                ],
                annotations=sum(1 for p in d for _ in p.annots()),
                forms=sum(1 for p in d for _ in p.widgets()),
            ),
            indent=2,
            ensure_ascii=False,
        )
    )


patterns = {
    "Email": r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
    "Phone": r"(?<!\d)\+?\d(?:[ \-().]*\d){8,14}(?!\d)",
    "Card-like number": r"(?<!\d)(?:\d[\s-]?){12,18}\d(?!\d)",
    "Identifier": r"\b[A-Z]{1,3}\d{6,10}\b",
}


def found(d, a):
    s = a.get("find", "")
    kind = a.get("mode", "Literal")
    pat = patterns.get(kind, s if kind == "Regular expression" else re.escape(s))
    require(pat, "Enter text to find or choose a pattern.")
    pattern = re.compile(pat, 0 if a.get("match_case") else re.I)
    for i in ids(d, a):
        p = d[i]
        for line in p.get_text(
            "rawdict", flags=f.TEXTFLAGS_RAWDICT & ~f.TEXT_PRESERVE_IMAGES
        )["blocks"]:
            for ln in line.get("lines", []):
                chars = [(c, sp) for sp in ln["spans"] for c in sp["chars"]]
                text = "".join(c["c"] for c, sp in chars)
                for m in pattern.finditer(text):
                    if m.start() == m.end():
                        continue
                    selected = chars[m.start() : m.end()]
                    r = f.Rect(selected[0][0]["bbox"])
                    for c, _ in selected:
                        r |= f.Rect(c["bbox"])
                    yield i, m.group(), r, selected[0][1]


def clear_edit_data(d):
    import formlogic, formqr

    d.xref_set_key(d.pdf_catalog(), formlogic.KEY, "null")
    formqr.clear(d)
    for p in d:
        for note in p.annots():
            for entry in ("FolioFeedback", "FolioReaction", "FolioRead"):
                if d.xref_get_key(note.xref, entry)[0] != "null":
                    d.xref_set_key(note.xref, entry, "null")
        if d.xref_get_key(p.xref, "FolioTables")[0] != "null":
            d.xref_set_key(p.xref, "FolioTables", "null")
        for x in p.get_contents():
            for key in ("FolioGroup", "FolioElement"):
                if d.xref_get_key(x, key)[0] != "null":
                    d.xref_set_key(x, key, "null")


def strip_hidden(d):
    """Check the rendered text trace as well as the library's stream filter."""
    from scanedit import text_regions, Index
    for page in d:
        visible, hidden = text_regions(page)
        if not hidden:
            continue
        printed = Index(visible)
        boxes = []
        for b in hidden:
            if not printed.hit(b) and not b.is_empty:
                inset = min(0.3, b.width / 4, b.height / 4)
                boxes.append(b + (inset, inset, -inset, -inset))
        if boxes:
            rmtext(page, boxes)
        require(not text_regions(page)[1],
                "Hidden text overlaps other content on page " + str(page.number+1) +
                ". Make a visible-only sharing copy first, then redact the area on that copy.")


def strip_actions(d):
    catalog = d.pdf_catalog()
    for key in ("OpenAction", "AA"):
        d.xref_set_key(catalog, key, "null")
    if d.xref_get_key(catalog, "Names/JavaScript")[0] != "null":
        d.xref_set_key(catalog, "Names/JavaScript", "null")
    for p in d:
        if d.xref_get_key(p.xref, "AA")[0] != "null":
            d.xref_set_key(p.xref, "AA", "null")


@task(
    "redactmarks",
    "Review and apply redactions",
    "pages;mode=Literal|Email|Phone|Card-like number|Identifier|Regular expression|Selected area;find;match_case=no;area;label:Reason or label;color=#141414;strip_extras=yes",
    "Review each region. Strip extras removes all comments, forms, links, bookmarks, tags, attachments, metadata and hidden text including OCR from the copy. Inspect the result before sharing.",
)
def redact(d, a):
    if "records" not in a:
        items = []
        if a["mode"] == "Selected area":
            require(a.get("area"), "Select a region on the page.")
            for i in ids(d, a):
                items.append([i + 1, "Marked area", a["label"], list(rect(d[i], a))])
        else:
            items = [
                [i + 1, match, a["label"], list(r)] for i, match, r, _ in found(d, a)
            ]
        return rows(
            "Page|Candidate|Reason",
            items,
            "Preview redactions",
            editable=[2],
            note="Only checked rows will be applied. Edit the reason for individual marks.",
        )
    affected = set()
    if a["strip_extras"]:
        import formqr

        formqr.clear(d, remove=True)
        import formbuttons

        formbuttons.clear_photos(d)
    for pg, t, label, box in a["records"]:
        p = d[pg - 1]
        if pg not in affected:
            require(
                not any(n.type[0] == f.PDF_ANNOT_REDACT for n in p.annots()),
                "This page already contains redactions. Review them first.",
            )
        p.add_redact_annot(
            f.Rect(box),
            text=label or None,
            fill=rgb(a["color"]),
            text_color=(1, 1, 1),
            fontsize=7,
        )
        affected.add(pg)
    for n in affected:
        d[n - 1].apply_redactions(images=2, graphics=2, text=0)
    if a["strip_extras"]:
        # This mode is a separate sharing copy. Remove unreviewed side channels
        # throughout the copy, including values retained as field defaults.
        strip_actions(d)
        for p in d:
            for n in list(p.annots()):
                p.delete_annot(n)
            for field in list(p.widgets()):
                p.delete_widget(field)
            for link in list(p.get_links()):
                p.delete_link(link)
        catalog = d.pdf_catalog()
        for key in ("AcroForm", "Outlines", "StructTreeRoot", "MarkInfo", "PieceInfo", "AF", "Names"):
            d.xref_set_key(catalog, key, "null")
        d.scrub(
            embedded_files=True,
            hidden_text=True,
            javascript=True,
            metadata=True,
            redactions=False,
            reset_fields=True,
        )
        strip_hidden(d)
    clear_edit_data(d)
    data = clean(d)
    test = f.open(stream=data)
    leftovers = [
        str(n)
        for n, t, _, _ in a["records"]
        if t != "Marked area" and t.casefold() in test[n - 1].get_text().casefold()
    ]
    note = (
        "Text still occurs on page(s) " + ", ".join(sorted(set(leftovers)))
        if leftovers
        else "Checked selected strings against extracted page text."
    ) + " Inspect the result, images, and hidden content before sharing."
    return pdf(data, "Redacted.pdf", note, True)


@task(
    "residual",
    "Recheck a redacted copy",
    "path:Saved PDF=@file;mode=Literal|Email|Phone|Card-like number|Identifier|Regular expression;find;match_case=no",
    "Checks extracted text, form entries, annotations and metadata. Images and embedded files need manual review.",
    needs=False,
)
def residual(d, a):
    d = F.read(file(a["path"]).read_bytes())
    ls = [f"Page {i + 1}  •  {m}" for i, m, _, _ in found(d, a)]
    pat = re.compile(
        patterns.get(
            a["mode"],
            a["find"] if a["mode"] == "Regular expression" else re.escape(a["find"]),
        ),
        0 if a["match_case"] else re.I,
    )
    for label, t in (
        [("Metadata", str(d.metadata)), ("XML", d.get_xml_metadata())]
        + [
            (f"Page {p.number + 1} annotations", str(n.info))
            for p in d
            for n in p.annots()
        ]
        + [
            (f"Page {p.number + 1} form field", str(x.field_value))
            for p in d
            for x in p.widgets()
        ]
    ):
        if pat.search(t):
            ls.append(label)
    return report(
        f"{len(ls)} matches in text, comments, form entries and metadata. {d.embfile_count()} attachments need separate review. Images and graphical content have not been checked.\n\n"
        + "\n".join(ls)
    )


@task(
    "sanitize",
    "Prepare a clean sharing copy",
    "metadata=yes;attachments=yes;scripts=yes;hidden_text=no;annotations=no;clear_forms=no;links=no;images=no;flatten_visible_only=no",
    "Removing hidden text removes OCR. Flatten visible only creates a separate raster copy without interactive content.",
)
def sanitize(d, a):
    if a["clear_forms"]:
        import formqr

        formqr.clear(d, remove=True)
        import formbuttons

        formbuttons.clear_photos(d)
    if a["scripts"]:
        import formlogic

        d.xref_set_key(d.pdf_catalog(), formlogic.KEY, "null")
    if a["flatten_visible_only"]:
        if a["clear_forms"]:
            for page in d:
                for field in list(page.widgets()):
                    page.delete_widget(field)
        q = f.open()
        for p in d:
            imagepage(
                q,
                pixels(p, 180, annots=not a["annotations"]),
                p.rect.width,
                p.rect.height,
            )
        return pdf(q, "Visible pages.pdf", copy=True)
    if a["metadata"]:
        clear_edit_data(d)
    d.scrub(
        attached_files=a["attachments"],
        embedded_files=a["attachments"],
        hidden_text=a["hidden_text"],
        javascript=a["scripts"],
        metadata=a["metadata"],
        redactions=False,
        remove_links=a["links"],
        reset_fields=a["clear_forms"],
        reset_responses=a["annotations"],
        xml_metadata=a["metadata"],
    )
    if a["scripts"]:
        strip_actions(d)
    if a["hidden_text"]:
        strip_hidden(d)
    seen = set()
    for p in d:
        if a["annotations"]:
            for n in list(p.annots()):
                p.delete_annot(n)
        if a["images"]:
            for x, *_ in p.get_images():
                if x not in seen:
                    p.delete_image(x)
                    seen.add(x)
    return pdf(
        d,
        "Sharing copy.pdf",
        "Review the copy for remaining visible or embedded information before sharing.",
        True,
    )


@task(
    "permissions",
    "Passwords and permissions",
    "open_password;owner_password;print=yes;copy=no;modify=no;annotate=yes;fill=yes;assemble_pages=no;accessibility=yes",
    "Set passwords on a new copy of an open, authorized PDF. Some readers may ignore permission settings.",
)
def protect(d, a):
    user = a["open_password"]
    owner = a["owner_password"]
    require(
        owner and owner != user and max(len(s.encode()) for s in (user, owner)) <= 40,
        "Choose distinct passwords with a non-empty owner password, up to 40 UTF-8 bytes each.",
    )
    perms = sum(
        flag
        for k, flag in [
            ("print", 4 + 2048),
            ("copy", 16),
            ("modify", 8),
            ("annotate", 32),
            ("fill", 256),
            ("assemble_pages", 1024),
            ("accessibility", 512),
        ]
        if a[k]
    )
    return output(
        d.tobytes(
            garbage=4,
            deflate=True,
            encryption=f.PDF_ENCRYPT_AES_256,
            owner_pw=owner,
            user_pw=user,
            permissions=perms,
        ),
        "Protected.pdf",
    )


@task(
    "repair",
    "Repair a damaged PDF",
    "path=@file",
    "Attempts to rebuild readable objects. Review pages and forms against the original.",
    needs=False,
)
def repair(d, a):
    q = F.read(file(a["path"]).read_bytes())
    repaired = q.is_repaired
    n = len(q)
    data = clean(q)
    return pdf(
        data,
        "Recovered.pdf",
        f"Reopened {len(f.open(stream=data))} of {n} readable pages. Parser repaired structure: {repaired}. Check for missing content.",
        True,
    )


@task(
    "compressplus",
    "Selective optimization",
    "target_dpi=144;above_dpi=210;quality=82;reduce_images=yes;grayscale=no;subset_fonts=no;remove_metadata=no;remove_attachments=no;remove_comments=no",
)
def optimize(d, a):
    if a["reduce_images"]:
        d.rewrite_images(
            dpi_threshold=max(36, a["above_dpi"]),
            dpi_target=max(36, a["target_dpi"]),
            quality=max(10, min(100, a["quality"])),
            set_to_gray=a["grayscale"],
        )
    if a["subset_fonts"]:
        d.subset_fonts(fallback=False)
    if a["remove_metadata"]:
        d.set_metadata({})
        d.del_xml_metadata()
    if a["remove_attachments"]:
        for name in d.embfile_names():
            d.embfile_del(name)
    if a["remove_comments"]:
        for p in d:
            for n in list(p.annots()):
                p.delete_annot(n)
    data = d.tobytes(garbage=4, deflate=True, use_objstms=1)
    return pdf(
        data,
        "Optimized.pdf",
        f"Result size {len(data) / 1048576:.2f} MB. Check text, image quality, forms and signatures.",
        True,
    )


@task(
    "compareplus",
    "Compare content and structure",
    "path:Other PDF=@file;add_review_notes=no",
    "Compares text, page structure, resources, forms, layers and embedded-file checksums.",
)
def compare(d, a):
    q = F.read(file(a["path"]).read_bytes())
    first, second = inventory(d), inventory(q)
    diff = []
    for key in (
        "metadata",
        "page_count",
        "layers",
        "fonts",
        "attachments",
        "permissions",
        "tagged",
    ):
        if first[key] != second[key]:
            diff.append([1, "Document", key + " differs"])
    for name in set(d.embfile_names()) & set(q.embfile_names()):
        if d.embfile_get(name) != q.embfile_get(name):
            diff.append([1, "Attachment", name + " differs"])
    for i in range(max(len(d), len(q))):
        if i >= min(len(d), len(q)):
            diff.append(
                [
                    i + 1,
                    "Structure",
                    "Page only in " + ("other file" if i >= len(d) else "current file"),
                ]
            )
            continue
        if d[i].get_text() != q[i].get_text():
            diff.append([i + 1, "Text", "Text content differs"])
        if pixels(d[i], 45).tobytes() != pixels(q[i], 45).tobytes():
            diff.append([i + 1, "Appearance", "Rendered pages differ"])
        for k in ("fields", "annotations", "points", "rotation", "links"):
            if first["pages"][i][k] != second["pages"][i][k]:
                diff.append([i + 1, "Structure", k + " differ"])
    if a["add_review_notes"]:
        for i in set(r[0] for r in diff):
            if i <= len(d):
                d[i - 1].add_text_annot(
                    (24, 24), "\n".join(r[2] for r in diff if r[0] == i)
                )
        return pdf(d, "Review changes.pdf", copy=True)
    return rows("Page|Scope|Difference", diff)


@task(
    "revisions",
    "PDF revision history",
    "extract:Revision number to export (0 for list)=0",
    "Compare consecutive revisions and see which edits followed a signature. A separate signature check is required to establish integrity.",
)
def revisions(d, a):
    import historypdf

    return historypdf.history(d, a)


@task("writeincrement", "Prepare incremental copy", group="_internal")
def writeincrement(d, a):
    import historypdf

    return historypdf.incremental(d, a)


@task(
    "embedmedia",
    "Add media or a 3D model",
    "area;path:MP4, MP3, WAV, U3D or PRC file=@file;poster:Optional PNG or JPEG poster=@file;caption;view:Initial 3D view=Front|Top|Right|Rear",
    "Select a rectangle and a local file. Filer shows a still poster. Model cameras look at the origin. Test playback and model scale in a reader that supports this format.",
)
def embedmedia(d, a):
    import richassets

    return richassets.embed(d, a)


@task(
    "medialist",
    "Browse embedded media",
    "pages;mode=Inspect|Export selected",
    "Find media annotations by page. Export selected embedded assets separately. Filer never starts playback.",
)
def medialist(d, a):
    import richassets

    return richassets.inspect(d, a)


@task(
    "modelviews",
    "3D views and model comments",
    "pages;action=Inspect|Add view comment|Set opening view;author=Reviewer;message=~",
    "Lists embedded 3D annotations, their named views and attached comments. Choose a row to attach a comment to the model and record the selected view. Files are inspected without activating media.",
)
def modelviews(d, a):
    from pypdf import PdfReader

    doc = PdfReader(io.BytesIO(F.snap(d)), strict=False)
    if "records" not in a:
        result = []
        for i in ids(d, a):
            pg = doc.pages[i]
            from structure import array

            for ref in array(pg.get("/Annots")):
                ann = ref.get_object()
                if str(ann.get("/Subtype")) != "/3D":
                    continue
                item = ann.get("/3DD")
                if not item:
                    continue
                x = getattr(ref, "idnum", None)
                if not x:
                    continue
                stream = item.get_object()
                if str(stream.get("/Type")) == "/3DRef" and stream.get("/3DD"):
                    stream = stream["/3DD"]
                views = stream.get("/VA", [])
                if hasattr(views, "get_object"):
                    views = views.get_object()
                p = d[i]
                box = list(
                    f.Rect([float(z) for z in ann["/Rect"]]) * p.transformation_matrix
                )
                replies = [t.info for t in p.annots() if t.irt_xref == x]
                for n, v in enumerate(views or [{}]):
                    view = v.get_object() if hasattr(v, "get_object") else v
                    name = str(view.get("/XN") or view.get("/IN") or "Default")
                    result.append(
                        [
                            i + 1,
                            x,
                            str(stream.get("/Subtype", "/3D")).strip("/"),
                            name,
                            str(view.get("/C2W", ""))[:250],
                            " · ".join(
                                r["content"]
                                for r in replies
                                if not r.get("subject", "").startswith("3D view · ")
                                or r.get("subject") == "3D view · " + name
                            ),
                            "Yes"
                            if getattr(ann.get("/3DV"), "idnum", -1)
                            == getattr(v, "idnum", -2)
                            else "",
                            getattr(v, "idnum", 0),
                            box,
                        ]
                    )
        return rows(
            "Page|Object|Format|View|Camera|Comments|Opening",
            result,
            ""
            if a["action"] == "Inspect"
            else (
                "Set opening view"
                if a["action"] == "Set opening view"
                else "Add comment"
            ),
            checked=False,
        )
    if a["action"] == "Set opening view":
        require(len(a["records"]) == 1, "Choose exactly one view.")
        row = a["records"][0]
        x, view = row[1], row[-2]
        require(
            view
            and d.xref_get_key(x, "Subtype")[1] == "/3D"
            and d.xref_get_key(view, "Type")[1] == "/3DView",
            "Choose a named indirect 3D view.",
        )
        d.xref_set_key(x, "3DV", f"{view} 0 R")
        return
    require(a["message"].strip(), "Write a comment.")
    for page, x, typ, view, *_, box in a["records"]:
        p = d[page - 1]
        r = f.Rect(box)
        mark = p.add_text_annot(r.tl, f"{view} — {a['message']}")
        mark.set_info(title=a["author"], subject="3D view · " + view)
        mark.set_irt_xref(x)
        mark.update()
