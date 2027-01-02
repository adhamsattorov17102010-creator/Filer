# SPDX-License-Identifier: AGPL-3.0-or-later
import os, sys, time, io, json, zipfile, base64, secrets, traceback, html, re
from pathlib import Path

from urllib.parse import urlsplit, parse_qs

root = Path(__file__).resolve().parent
win = os.name == "nt"
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")


def error(s):
    if win:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, s, "Filer", 16)
    else:
        print(s)


try:
    if win:
        dll = os.add_dll_directory(str(root / "runtime"))
    if __name__ == "__main__":
        if win:
            qt = root / "runtime/Lib/site-packages/PySide6"
            qdll = os.add_dll_directory(str(qt))
            os.environ["QT_PLUGIN_PATH"] = str(qt / "plugins")
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(qt / "plugins/platforms")
        # A second launch only forwards paths. It needs neither the PDF engine
        # nor the editing and conversion modules in this process.
        import sessions
        startup = sessions.begin(sys.argv)
        if startup is None:
            sys.exit(0)
    import pymupdf as f
except Exception:
    error(traceback.format_exc())
    raise
f.TOOLS.set_small_glyph_heights(True)
docs = {}

last = time.time()
token = secrets.token_urlsafe(24)
initial = None


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(data, pwd=""):
    d = f.open(stream=data)
    if d.needs_pass:
        require(d.authenticate(pwd), "Password required or incorrect")
        # Record once. Asking MuPDF for needs_pass again can invalidate an
        # authenticated document. Never reuse the raw protected input as a snapshot.
        d._folio_unlocked = True
    if not d.is_pdf:
        d = f.open(stream=d.convert_to_pdf())
    require(len(d), "No pages found")
    return d


def snap(d):
    # Reuse the original byte string on unmodified, unencrypted PDFs.
    if (
        not d.is_dirty
        and not getattr(d, "_folio_unlocked", False)
        and isinstance(d.stream, bytes)
        and d.stream.startswith(b"%PDF")
    ):
        return d.stream
    if (getattr(f, "VersionBind", "") == "1.26.6" and not d.is_closed
            and d.is_pdf and not d.is_encrypted and len(d) > 0
            and not getattr(d, "_folio_unlocked", False)):
        # Keep PyMuPDF's save defaults for undo. Write into a MuPDF-owned
        # buffer so each small PDF object needn't call back into Python.
        m = f.mupdf
        pdf = m.pdf_document_from_fz_document(d.this)
        opts = m.PdfWriteOptions()
        opts.dont_regenerate_id = 1
        opts.do_encrypt = f.PDF_ENCRYPT_NONE
        opts.permissions = 4095
        opts.do_preserve_metadata = 1
        pdf.m_internal.resynth_required = 0
        f.JM_embedded_clean(pdf)
        buf = m.fz_new_buffer(65536)
        out = m.FzOutput(buf)
        try:
            m.pdf_write_document(pdf, out, opts)
        finally:
            out.fz_close_output()
        return m.fz_buffer_extract(buf)
    return d.tobytes(garbage=0, deflate=False, no_new_id=True)


def note_edit(state, op):
    steps=state.setdefault("steps",[]);forward=state.setdefault("forward",[])
    if op=="undo":forward.append(steps.pop() if steps else "Edit")
    elif op=="redo":steps.append(forward.pop() if forward else "Edit")
    else:
        steps.append(op.replace("_"," ").capitalize());forward.clear()
    # Keep labels aligned with the bounded history, including large snapshots.
    del steps[:max(0, len(steps) - len(state["undo"]))]
    del forward[:max(0, len(forward) - len(state["redo"]))]
    if op not in ("note","highlight","underline","strikeout","pen","marker","rectangle","triangle","ellipse","line","arrow",
                  "text","image","textbox","checkbox","bookmark","rotate","stamp"):
        state["incremental_safe"]=False
    # Undo/redo can return to the saved revision without writing the file.
    # Branching before the last save makes that revision unreachable.
    distance = state.get("since_save", 0)
    if distance is None:
        return
    if op == "undo":
        distance -= 1
    elif op == "redo":
        distance += 1
    elif distance < 0:
        distance = None
    else:
        distance += 1
    state["since_save"] = distance


def apply_result(k, rev, before, output, expected_pages=None):
    st = docs[k]
    require(st["rev"] == rev, "Document changed during processing. Please retry.")
    updated = f.open(stream=output)
    require(
        len(updated)
        == (expected_pages if expected_pages is not None else len(st["d"])),
        "Unexpected page count in the result.",
    )
    original = st["d"]
    st["d"] = updated
    try:
        newinfo = info(k)
    except Exception:
        st["d"] = original
        raise
    st["redo"].clear()
    history = st["undo"]
    history.append(before)
    while len(history) > 1 and (
        len(history) > 40 or sum(map(len, history)) > 192 * 1024**2
    ):
        history.pop(0)
    note_edit(st, "apply")
    st["rev"] += 1
    newinfo.update(undo=True, redo=False, rev=st["rev"])
    return newinfo


def pages(s, n):
    s = s.strip().casefold().translate(str.maketrans("–—‑−，;", "----,,"))
    s = {"barcha": "all", "hammasi": "all", "все": "all",
         "toq": "odd", "нечётные": "odd", "нечетные": "odd",
         "juft": "even", "чётные": "even", "четные": "even"}.get(s, s)
    if s in ("", "all"):
        return list(range(n))
    if s in ("odd", "even"):
        result = list(range(int(s == "even"), n, 2))
        require(result, "No pages match this selection.")
        return result
    out = {}
    for part in s.split(","):
        m = re.fullmatch(r"\s*([0-9]{1,9})\s*(?:-\s*([0-9]{1,9})\s*)?", part)
        require(m, "Use commas and ranges, for example 1-3,5,8-9.")
        a = int(m.group(1))
        b = int(m.group(2) or a)
        require(1 <= a <= n and 1 <= b <= n, f"Enter page numbers from 1 to {n}.")
        require(a <= b, f"Write the range as {b}-{a}.")
        for idx in range(a - 1, b):
            out[idx] = None
    return list(out)


def decode(s):
    return base64.b64decode(s.split(",")[-1])


def color(s):
    return tuple(bytes.fromhex(s[1:])[i] / 255 for i in range(3))


def fontpath():
    for p in [
        Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]:
        if p.exists():
            return str(p)


def write(p, pt, text, size, c, font="sans", angle=0):
    require(text.strip(), "Enter some text")
    name = {"serif": "tiro", "bold": "hebo", "mono": "cour", "sans": "helv"}.get(
        font, "helv"
    )
    path = None
    if any(ord(x) > 255 for x in text):
        path = fontpath()
        require(path, "Arial is needed for Unicode text")
        name = "FolioUnicode"
    p.insert_text(
        pt, text, fontsize=size, color=c, fontname=name, fontfile=path, rotate=angle
    )


def live_write(p, pt, a, angle=0):
    if not a.get("live"):
        return write(
            p,
            pt,
            a["text"],
            float(a.get("size", 14)),
            color(a.get("color", "#192038")),
            a["font"],
            angle,
        )
    files = {
        "sans": ("arial.ttf", "DejaVuSans.ttf"),
        "serif": ("times.ttf", "DejaVuSerif.ttf"),
        "bold": ("arialbd.ttf", "DejaVuSans-Bold.ttf"),
        "italic": ("ariali.ttf", "DejaVuSans-Oblique.ttf"),
        "bolditalic": ("arialbi.ttf", "DejaVuSans-BoldOblique.ttf"),
        "mono": ("cour.ttf", "DejaVuSansMono.ttf"),
    }
    fn, alt = files[a["font"]]
    path = (
        Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / fn
        if win
        else Path("/usr/share/fonts/truetype/dejavu") / alt
    )
    if not path.exists():
        return write(
            p,
            pt,
            a["text"],
            float(a.get("size", 14)),
            color(a.get("color", "#192038")),
            a["font"],
            angle,
        )
    import editing

    return editing.write_block(p, pt, a, angle, path)


def page_dimensions(d):
    # Read the inherited CropBox, rotation and UserUnit via MuPDF's page
    # transform without instantiating annotations and links on every page.
    if d.is_pdf and len(d) >= 32:
        try:
            m = f.mupdf
            pdf = m.pdf_document_from_fz_document(d.this)
            rect, transform = m.FzRect(), m.FzMatrix()
            sizes = []
            for i in range(len(d)):
                page = m.pdf_lookup_page_obj(pdf, i)
                m.pdf_page_obj_transform(page, rect, transform)
                bounds = m.fz_transform_rect(rect, transform)
                if not (0 < bounds.x1 < 1e9 and 0 < bounds.y1 < 1e9):
                    raise ValueError("Use the full page reader")
                sizes.append((bounds.x1, bounds.y1))
            return sizes
        except (AttributeError, TypeError, RuntimeError, ValueError):
            pass
    return [(r.x1, r.y1) for r in (page.rect for page in d)]


_KEEP_SIZE = frozenset({
    "text", "image", "stamp", "note", "pen", "marker", "line", "arrow",
    "rectangle", "triangle", "ellipse", "highlight", "strikeout", "underline",
    "field", "checkbox", "textbox", "bookmark", "unmark", "metadata",
})


def info(k, reuse_sizes=False):
    s = docs[k]
    d = s["d"]
    sizes = s.get("page_sizes") if reuse_sizes else None
    if sizes is None or len(sizes) != len(d):
        sizes = page_dimensions(d)
    toc = d.get_toc()
    s["page_sizes"] = sizes
    return dict(
        id=k,
        name=s["name"],
        dims=[list(pair) for pair in sizes],
        toc=toc,
        meta=d.metadata,
        undo=bool(s["undo"]),
        redo=bool(s["redo"]),
        rev=s["rev"],
        encrypted=s["encrypted"],
    )


def fresh(d, name, encrypted=False):
    k = secrets.token_hex(6)
    docs[k] = dict(d=d, name=name, undo=[], redo=[], rev=0, encrypted=encrypted)
    if not encrypted and isinstance(d.stream,bytes):
        import hashlib
        docs[k].update(incremental_safe=True,basis=hashlib.sha256(d.stream).hexdigest())
    try:
        return info(k)
    except Exception:
        docs.pop(k, None)
        raise


def blank(d, i, a):
    w, h = {"A4": (595, 842), "Letter": (612, 792), "A5": (420, 595)}[a["paper"]]
    if a.get("dimensions"):
        w, h = a["dimensions"]
    if a.get("wide"):
        w, h = h, w
    p = d.new_page(pno=i, width=w, height=h)
    if a["style"] != "Plain":
        for y in range(45, h - 25, 22):
            p.draw_line((26, y), (w - 26, y), width=0.5, color=(0.78, 0.82, 0.91))
        if a["style"] == "Grid":
            for x in range(26, w - 25, 22):
                p.draw_line((x, 32), (x, h - 26), width=0.5, color=(0.78, 0.82, 0.91))


def layer(p):
    def box(r):
        return list(f.Rect(r) * p.rotation_matrix)

    spans = []
    for b in p.get_text("dict", flags=f.TEXTFLAGS_DICT & ~f.TEXT_PRESERVE_IMAGES)[
        "blocks"
    ]:
        for l in b.get("lines", []):
            for t in l["spans"]:
                if t["text"].strip():
                    spans.append(
                        [
                            box(t["bbox"]),
                            t["text"],
                            t["size"],
                            "#%06x" % t["color"],
                            list(t["origin"]),
                            l["dir"],
                            t["font"],
                        ]
                    )
    fields = []
    import formbuttons
    for w in p.widgets():
        if not formbuttons.visible(p.parent,w):continue
        if w.field_type in (1, 2, 3, 4, 5, 7) and not w.field_flags & 1:
            fields.append(
                [
                    box(w.rect),
                    w.xref,
                    w.field_name,
                    w.field_value,
                    w.field_type,
                    w.choice_values or [],
                ]
            )
    links = [
        [box(x["from"]), x["page"]]
        for x in p.get_links()
        if x["kind"] == 1 and x.get("page", -1) >= 0
    ]
    return dict(spans=spans, fields=fields, links=links)


def edit(d, a, i, op):
    p = d[i]
    m = p.derotation_matrix
    pt = lambda xy: f.Point(xy) * m
    c = color(a.get("color", "#212544"))
    size = float(a.get("size", 14))
    stroke = float(a.get("stroke", 2))
    if "r" in a:
        r = f.Rect(a["r"]) * m
    if op in ("bates", "header", "redacttext", "detectfields"):
        import extras

        if op in ("bates", "header"):
            extras.labels(d, a)
        elif op == "redacttext":
            extras.redact_matches(d, a["matches"])
        else:
            extras.prepare(d, a["boxes"])
    elif op == "rotate":
        for j in pages(a["range"], len(d)):
            d[j].set_rotation(d[j].rotation + a["angle"])
    elif op == "delete":
        ids = pages(a["range"], len(d))
        require(len(ids) < len(d), "Keep at least one page")
        d.delete_pages(ids)
    elif op == "move":
        j = int(a["to"]) - 1
        require(0 <= j < len(d), "Invalid destination")
        if j != i:
            d.move_page(i, -1 if j == len(d) - 1 else j + 1 if j > i else j)
    elif op == "duplicate":
        d.fullcopy_page(i, i + 1 if i + 1 < len(d) else -1)
    elif op == "blank":
        blank(d, i + 1, a)
    elif op == "merge":
        at = i + 1 if a["here"] else len(d)
        for content in a["sources"]:
            other = read(decode(content), a.get("password", ""))
            d.insert_pdf(other, start_at=at)
            at += len(other)
    elif op == "resizeimage":
        import objectops
        objectops.resize(d,i,r,a)
    elif op == "stamp":
        text = a["text"].strip()
        require(text, "Enter a stamp label")
        z = min(
            r.height * 0.58,
            (r.width - 6)
            / max(0.1, f.get_text_length(text, fontname="hebo", fontsize=1)),
        )
        require(z >= 4, "Choose a larger stamp area")
        p.draw_rect(r, color=c, width=max(1, z * 0.08))
        rect = f.Rect(a["r"])
        at = f.Point(
            rect.x0
            + (rect.width - f.get_text_length(text, fontname="hebo", fontsize=z)) / 2,
            rect.y0 + rect.height * 0.5 + z * 0.35,
        )
        write(p, at * m, text, z, c, "bold", p.rotation)
    elif op == "resize":
        w, h = a["dimensions"]
        ids = pages(a["range"], len(d))
        require(
            36 <= w <= 14400 and 36 <= h <= 14400, "Use sizes between 12.7 and 5080 mm"
        )
        source = f.open(stream=snap(d))
        source.bake()
        toc = d.get_toc()
        for j in ids:
            old = source[j]
            if old.rotation:
                old.remove_rotation()
            new = d.new_page(pno=j, width=w, height=h)
            if old.get_contents():
                new.show_pdf_page(
                    new.rect, source, j, keep_proportion=a["proportional"]
                )
            d.delete_page(j + 1)
        if toc:
            d.set_toc(toc)
    elif op == "crop":
        require(min(r.width, r.height) > 25, "Select a larger area")
        q = p.cropbox_position
        p.set_cropbox(r + (q.x, q.y, q.x, q.y))
    elif op == "text":
        live_write(p, pt(a["at"]), a, p.rotation)
    elif op == "replace" and a.get("element"):
        import editing

        editing.remove(p, a["element"])
        if a["text"].strip():
            live_write(p, pt(a["at"]), a, p.rotation)
    elif op == "moveobject":
        import editing

        editing.transform(p, a)
    elif op == "dropobject":
        import editing

        editing.remove(p, a["element"])
    elif op == "erase":
        for ref in a["refs"]:
            p.delete_annot(p.load_annot(ref))
    elif op == "replace":
        require(list(a["dir"]) == [1, 0], "Only horizontal source text can be replaced")
        p.add_redact_annot(
            f.Rect(
                r.x0 + 0.2, r.y0 + r.height * 0.35, r.x1 - 0.2, r.y1 - r.height * 0.35
            ),
            fill=False,
        )
        p.apply_redactions(images=0, graphics=0)
        if a["text"].strip():
            live_write(p, a["origin"], a)
    elif op == "redact":
        p.add_redact_annot(r, fill=(0, 0, 0))
        p.apply_redactions(images=2, graphics=2)
    elif op in ("highlight", "underline", "strikeout"):
        regions = []
        if a.get("segments"):
            regions = [f.Rect(box) * m for box in a["segments"]]
        elif a.get("align"):
            lines = {}
            for word in p.get_text("words"):
                rect = f.Rect(word[:4])
                if (
                    not r.intersects(rect)
                    or (rect & r).get_area() < 0.35 * rect.get_area()
                ):
                    continue
                row = tuple(word[5:7])
                if row in lines:
                    lines[row] |= rect
                else:
                    lines[row] = rect
            regions = list(lines.values())
        t = getattr(p, "add_" + op + "_annot")(
            [rr.quad for rr in regions] if regions else r
        )
        t.set_colors(stroke=c)
        if op == "highlight":
            t.set_opacity(float(a.get("alpha", 0.48)))
        t.update()
    elif op in ("pen", "marker"):
        t = p.add_ink_annot([[tuple(pt(v)) for v in a["points"]]])
        t.set_colors(stroke=c)
        t.set_border(width=stroke)
        t.set_opacity(float(a.get("alpha", 1)))
        t.update()
    elif op in ("rectangle", "ellipse", "line", "arrow", "triangle"):
        if op in ("line", "arrow"):
            t = p.add_line_annot(pt(a["at"]), pt(a["end"]))
            if op == "arrow":
                t.set_line_ends(0, f.PDF_ANNOT_LE_CLOSED_ARROW)
        elif op == "triangle":
            l, top, right, bottom = a["r"]
            t = p.add_polygon_annot(
                [pt(((l + right) * 0.5, top)), pt((l, bottom)), pt((right, bottom))]
            )
        else:
            t = (p.add_rect_annot if op == "rectangle" else p.add_circle_annot)(r)
        if a.get("fill") and op in ("rectangle", "ellipse", "triangle"):
            t.set_colors(stroke=c, fill=color(a["fill"]))
        else:
            t.set_colors(stroke=c)
        t.set_border(width=stroke)
        t.set_opacity(float(a.get("alpha", 1)))
        t.update()
    elif op == "note":
        p.add_text_annot(pt(a["at"]), a["text"])
    elif op == "remove":
        p.delete_annot(p.load_annot(int(a["xref"])))
    elif op == "change":
        t = p.load_annot(int(a["xref"]))
        t.set_info(content=a["text"])
        t.update()
    elif op == "image":
        import editing

        editing.add_image(p, r, decode(a["data"]))
    elif op in ("textbox", "checkbox"):
        require(r.width > 8 and r.height > 8, "Drag a larger field")
        require(a["text"].strip(), "Give the field a name")
        require(
            not any(w.field_name == a["text"] for page in d for w in page.widgets()),
            "Use a unique name for each field",
        )
        w = f.Widget()
        w.field_type = (
            f.PDF_WIDGET_TYPE_TEXT if op == "textbox" else f.PDF_WIDGET_TYPE_CHECKBOX
        )
        w.field_name = a["text"]
        w.rect = r
        w.border_color = (0.34, 0.41, 0.67)
        w.border_width = 1
        w.text_fontsize = min(14, r.height * 0.65)
        p.add_widget(w)
    elif op == "field":
        w = p.load_widget(a["xref"])
        import formlogic,formbuttons
        require(not w.field_flags&1,"This field is read-only.")
        name=w.field_name
        if w.field_type==5:
            formbuttons.select(d,name,w.on_state() if a["value"] is True else a["value"])
        else:
            if a["value"]=="" and w.field_type in (3,4,7):
                d.xref_set_key(w.xref,"V","()")
                if w.field_type in (3,4):d.xref_set_key(w.xref,"I","null")
            w.field_value=w.on_state() if a["value"] is True else ("Off" if a["value"] is False else a["value"])
            w.update()
        formlogic.refresh(d,[name])
    elif op=="fieldvisibility":
        import formbuttons
        formbuttons.visibility(d,a["field"],a["hidden"])
    elif op=="formreset":
        import formsplus
        values={}
        for pg,field in formsplus.widgets(d):
            kind,value=d.xref_get_key(field.xref,"DV")
            values[field.field_name]=value.lstrip("/") if kind in ("name","string") else ""
        formsplus.fill(d,values)
        import formbuttons
        formbuttons.clear_photos(d)
    elif op == "bookmark":
        toc = d.get_toc()
        toc.append([1, a["text"], i + 1])
        d.set_toc(toc)
    elif op == "unmark":
        toc = d.get_toc()
        j = a["index"]
        level = toc[j][0]
        del toc[j]
        while j < len(toc) and toc[j][0] > level:
            toc[j][0] -= 1
            j += 1
        d.set_toc(toc)
    elif op == "metadata":
        meta = d.metadata
        meta.update(a["meta"])
        d.set_metadata(meta)
    elif op == "flatten":
        d.bake()
    elif op == "ocr":
        from recognize import recognize

        recognize(d, a)
    elif op in ("numbers", "watermark"):
        for j in pages(a["range"], len(d)):
            p = d[j]
            w, h = p.rect.width, p.rect.height
            s = a["text"].replace("{page}", str(j + 1)).replace("{total}", str(len(d)))
            fs = min(size, (w - 24) / max(0.01, f.get_text_length(s, fontsize=1)))
            x = (w - f.get_text_length(s, fontsize=fs)) / 2
            p.insert_text(
                f.Point(x, h - 20 if op == "numbers" else h / 2) * p.derotation_matrix,
                s,
                fontsize=fs,
                color=c,
                rotate=p.rotation,
                fill_opacity=0.25 if op == "watermark" else 1,
            )
    else:
        raise ValueError("Unknown edit")


def export(d, a):
    kind = a["kind"]
    ids = pages(a.get("range", ""), len(d))
    if kind == "compress":
        dpi, q = a["quality"]
        if dpi:
            d.rewrite_images(dpi_threshold=dpi + 20, dpi_target=dpi, quality=q)
        return d.tobytes(garbage=4, deflate=True, use_objstms=1)
    if kind in ("docx", "pptx", "xlsx", "html", "svg", "webp", "rtf"):
        return convert(d, ids, kind)
    if kind == "comments":
        lines = []
        for j in ids:
            p = d[j]
            for t in p.annots():
                line = "Page %d | %s" % (j + 1, t.type[1])
                if t.type[1] in ("Highlight", "Underline", "StrikeOut"):
                    line += " | " + p.get_textbox(t.rect).strip()
                if t.info["content"]:
                    line += "\n" + t.info["content"]
                lines.append(line)
        require(lines, "No annotations in these pages")
        return ("\n\n".join(lines)).encode("utf-8-sig")
    if kind == "txt":
        return ("\n\n".join(d[j].get_text(sort=True) for j in ids)).encode()
    if kind in ("png", "jpg", "split"):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for j in ids:
                if kind == "split":
                    q = f.open()
                    q.insert_pdf(d, from_page=j, to_page=j)
                    data = snap(q)
                    ext = "pdf"
                else:
                    p = d[j]
                    scale = min(2, 5000 / max(p.rect.width, p.rect.height))
                    data = p.get_pixmap(matrix=f.Matrix(scale, scale)).tobytes(kind)
                    ext = kind
                z.writestr(f"Page-{j + 1:04}.{ext}", data)
        return buf.getvalue()
    if kind == "extract":
        # Use the organizer's mapping, including jumps between disjoint runs.
        from pagework import assemble
        return assemble([d], [(0, j, 0) for j in ids])
    if kind == "small":
        q = f.open()
        for p in d:
            s = min(1.5, 3200 / max(p.rect.width, p.rect.height))
            pix = p.get_pixmap(matrix=f.Matrix(s, s))
            q.new_page(width=p.rect.width, height=p.rect.height).insert_image(
                p.rect, stream=pix.tobytes("jpg", jpg_quality=72)
            )
        return q.tobytes(garbage=4, deflate=True)
    if kind == "protect":
        pw = a["password"]
        require(pw and len(pw.encode()) <= 40, "Use 1–40 bytes for the password")
        return d.tobytes(
            garbage=4,
            deflate=True,
            encryption=f.PDF_ENCRYPT_AES_256,
            user_pw=pw,
            owner_pw=secrets.token_hex(16),
        )
    return d.tobytes(garbage=4, deflate=True, use_objstms=1 if kind == "compact" else 0)


def api(a, data=None):
    global initial
    op = a["op"]
    if op == "init":
        if docs:
            return dict(restored=[info(k) for k in docs])
        if initial:
            path = initial
            initial = None
            return fresh(read(path.read_bytes()), path.name)
        return {}
    if op == "open":
        d = import_file(a["name"], data, a.get("password", ""))
        return fresh(
            d, Path(a["name"]).stem + ".pdf", bool(getattr(d, "_folio_unlocked", False))
        )
    if op == "new":
        d = f.open()
        blank(d, -1, a)
        return fresh(d, "Untitled.pdf")
    if op == "demo":
        return fresh(read((root / "Guide.pdf").read_bytes()), "Filer guide.pdf")
    k = a["id"]
    s = docs[k]
    d = s["d"]
    i = int(a.get("i", 0))
    if op == "close":
        del docs[k]
        return {}
    if op == "export":
        return export(f.open(stream=snap(d)), a)
    if op == "layer":
        return layer(d[i])
    if op == "notes":
        return [
            [
                p.number,
                t.xref,
                t.type[1],
                t.info["content"],
                list(t.rect * p.rotation_matrix),
            ]
            for p in d
            for t in p.annots()
        ]
    if op == "find":
        matches = []
        for p in d:
            matches.extend(
                [p.number, list(r * p.rotation_matrix)] for r in p.search_for(a["q"])
            )
            if len(matches) >= 3000:
                break
        return matches[:3000]
    if op == "png":
        p = d[i]
        z = min(float(a["w"]) / p.rect.width, 4800 / max(p.rect.width, p.rect.height))
        return p.get_pixmap(matrix=f.Matrix(z, z)).tobytes()
    if op in ("undo", "redo"):
        other = "redo" if op == "undo" else "undo"
        require(s[op], "History is empty")
        # Do not consume an undo/redo entry until its replacement is readable.
        previous = snap(d)
        candidate = read(s[op][-1])
        s["d"] = candidate
        try:
            result = info(k)
        except Exception:
            s["d"] = d
            candidate.close()
            raise
        s[other].append(previous)
        s[op].pop()
    else:
        old = snap(d)
        try:
            edit(d, a, i, op)
            result = info(k, reuse_sizes=op in _KEEP_SIZE)
        except Exception:
            s["d"] = f.open(stream=old)
            raise
        s["redo"].clear()
        u = s["undo"]
        u.append(old)
        while len(u) > 1 and (len(u) > 40 or sum(map(len, u)) > 192 * 1024**2):
            u.pop(0)
    note_edit(s, op)
    s["rev"] += 1
    result.update(rev=s["rev"], undo=bool(s["undo"]), redo=bool(s["redo"]))
    return result


def import_file(name, data, pwd):
    ext = Path(name).suffix.lower()
    if ext in (".eml", ".msg"):
        import mailpdf

        return read(mailpdf.make(mailpdf.parse(ext, data)))
    if ext in (".md", ".markdown", ".html", ".htm", ".svg"):
        import webprint

        if ext == ".svg":
            return read(webprint.svg(data))
        return read(webprint.render(data.decode("utf-8-sig", errors="replace"), ext in (".md", ".markdown")))
    if ext not in (".txt", ".docx"):
        return read(data, pwd)
    if ext == ".docx":
        from docx import Document

        x = Document(io.BytesIO(data))
        lines = [p.text for p in x.paragraphs]
        for table in x.tables:
            lines.extend("    ".join(c.text for c in row.cells) for row in table.rows)
    else:
        lines = data.decode("utf-8-sig").splitlines()
    story = f.Story(
        html="<article>"
        + "".join("<p>" + html.escape(t) + "</p>" for t in lines)
        + "</article>",
        user_css="body{font-family:sans-serif;font-size:11pt;line-height:1.45}p{margin-bottom:8pt}",
    )
    buf = io.BytesIO()
    wr = f.DocumentWriter(buf)
    more = True
    while more:
        dev = wr.begin_page(f.Rect(0, 0, 595, 842))
        more, _ = story.place(f.Rect(48, 48, 547, 794))
        story.draw(dev)
        wr.end_page()
    wr.close()
    return f.open(stream=buf.getvalue())


def convert(d, ids, kind):
    buf = io.BytesIO()
    if kind in ("svg", "webp"):
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for j in ids:
                p = d[j]
                if kind == "svg":
                    data = p.get_svg_image()
                else:
                    from PIL import Image

                    s = min(2, 4096 / max(p.rect.width, p.rect.height))
                    pix = p.get_pixmap(matrix=f.Matrix(s, s))
                    b = io.BytesIO()
                    Image.frombytes("RGB", (pix.width, pix.height), pix.samples).save(
                        b, "WEBP", quality=90
                    )
                    data = b.getvalue()
                z.writestr(f"Page-{j + 1:04}.{kind}", data)
        return buf.getvalue()
    if kind == "html":
        return (
            '<!doctype html><meta charset="utf-8"><title>Filer export</title><style>body{margin:2em;background:#eee}section{margin:1em auto;width:fit-content;background:white;break-after:page}</style>'
            + "".join("<section>" + d[j].get_text("html") + "</section>" for j in ids)
        ).encode()
    if kind == "rtf":
        s = "\n\n".join(d[j].get_text(sort=True) for j in ids)
        return (
            r"{\rtf1\ansi\uc1 "
            + "".join(
                r"\par "
                if ch == "\n"
                else ch
                if 31 < ord(ch) < 127 and ch not in "{}\\"
                else "".join(
                    "\\u%d?" % int.from_bytes(b[k : k + 2], "little", signed=True)
                    for b in [ch.encode("utf-16le")]
                    for k in range(0, len(b), 2)
                )
                for ch in s
            )
            + "}"
        ).encode("ascii")
    if kind == "docx":
        from docx import Document
        from docx.shared import Pt, RGBColor

        doc = Document()
        for idx, j in enumerate(ids):
            if idx:
                doc.add_page_break()
            p = d[j]
            if not p.get_text().strip():
                doc.add_picture(
                    io.BytesIO(p.get_pixmap().tobytes()),
                    width=Pt(min(425, 620 * p.rect.width / p.rect.height)),
                )
                continue
            for block in p.get_text(
                "dict", sort=True, flags=f.TEXTFLAGS_DICT & ~f.TEXT_PRESERVE_IMAGES
            )["blocks"]:
                par = doc.add_paragraph()
                for k, line in enumerate(block.get("lines", [])):
                    if k:
                        par.add_run().add_break()
                    for span in line["spans"]:
                        run = par.add_run(
                            re.sub("[\x00-\x08\x0b-\x1f]", "", span["text"])
                        )
                        run.bold = bool(span["flags"] & 16)
                        run.italic = bool(span["flags"] & 2)
                        run.font.size = Pt(min(120, max(3, span["size"])))
                        run.font.color.rgb = RGBColor.from_string(
                            "%06X" % span["color"]
                        )
        doc.save(buf)
    if kind == "pptx":
        from pptx import Presentation
        from pptx.util import Inches

        deck = Presentation()
        p = d[ids[0]]
        W = deck.slide_width = Inches(10)
        H = deck.slide_height = Inches(
            max(1, min(50, 10 * p.rect.height / p.rect.width))
        )
        for j in ids:
            slide = deck.slides.add_slide(deck.slide_layouts[6])
            p = d[j]
            s = min(2.5, 3000 / max(p.rect.width, p.rect.height))
            pix = p.get_pixmap(matrix=f.Matrix(s, s))
            scale = min(W / pix.width, H / pix.height)
            w, h = int(pix.width * scale), int(pix.height * scale)
            slide.shapes.add_picture(
                io.BytesIO(pix.tobytes()), (W - w) // 2, (H - h) // 2, w, h
            )
        deck.save(buf)
    if kind == "xlsx":
        from openpyxl import Workbook
        from openpyxl.utils import get_column_letter

        wb = Workbook()
        wb.remove(wb.active)
        for j in ids:
            p = d[j]
            sh = wb.create_sheet("Page " + str(j + 1))
            rows = []
            try:
                for table in p.find_tables().tables:
                    rows.extend(table.extract() + [[]])
            except Exception:
                pass
            if not rows:
                rows = [
                    re.split(r"\s{2,}", line.strip())
                    for line in p.get_text(sort=True).splitlines()
                ]
            for y, row in enumerate(rows, 1):
                for x, t in enumerate(row, 1):
                    v = sh.cell(y, x, re.sub("[\x00-\x08\x0b-\x1f]", "", str(t or "")))
                    v.data_type = "s"
                    col = sh.column_dimensions[get_column_letter(x)]
                    col.width = max(col.width, min(70, len(v.value) + 3))
            sh.freeze_panes = "A2"
        wb.save(buf)
    return buf.getvalue()


def certificate(data, path, password, reason):
    from pyhanko.sign import signers
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter

    signer = signers.SimpleSigner.load_pkcs12(
        path, passphrase=password.encode() or None
    )
    require(
        signer, "Unable to open this signing certificate. Check the file and password."
    )
    out = io.BytesIO()
    writer = IncrementalPdfFileWriter(io.BytesIO(data))
    signers.sign_pdf(
        writer,
        signers.PdfSignatureMetadata(
            field_name="Folio_" + secrets.token_hex(4), reason=reason or None
        ),
        signer=signer,
        output=out,
    )
    return out.getvalue()


if __name__ == "__main__":
    try:
        sys.modules["folio"] = sys.modules[__name__]
        import desktop

        desktop.start(startup)
    except Exception:
        error(traceback.format_exc())
