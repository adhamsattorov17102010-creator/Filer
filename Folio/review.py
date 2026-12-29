from tasks import *
import feedback


def notes(d, a):
    for i in ids(d, a):
        p = d[i]
        for an in p.annots():
            stats = an.info
            txt = stats["content"] or stats["subject"] or ""
            if (
                a.get("find", "").casefold() not in txt.casefold()
                or a.get("author_filter", "").casefold()
                not in stats["title"].casefold()
            ):
                continue
            if a.get("kind_filter", "").lower() not in an.type[1].lower():
                continue
            state = d.xref_get_key(an.xref, "State")[1]
            people = feedback.details(d, an.xref)
            yield [
                i + 1,
                an.xref,
                an.type[1],
                stats["title"],
                txt,
                ("Resolved" if state == "Accepted" else "Open"),
                an.irt_xref or "",
                feedback.summary(people),
                bool(people.get(feedback.actor(a), {}).get("read")),
                list(an.rect),
            ]


@task(
    "reviewwords",
    "Personal review dictionary",
    "language=en|ru|de|fr|es|it|pt|nl|fa|eu|lv;action=Add words|Review and remove;words:Words to keep=~",
    "Words you add are stored locally and ignored during comment spell-checking. Choose a language first.",
    needs=False,
)
def reviewwords(d, a):
    return feedback.vocabulary(a)


@task(
    "threads",
    "Review discussions",
    "pages;find;author_filter;kind_filter;sort=Page|Author|Type|Unread first;action=Browse|Reply|Resolve|Reopen|Mark read|Mark unread|React|Group|Copy to page|Export attached files|Edit comment|Spelling;message=~;author=Reviewer;group=Group 1;destination=@page;language=en|ru|de|fr|es|it|pt|nl|fa|eu|lv",
    "Use your reviewer name in Author. Read status and reactions are kept by name inside the PDF. React with an empty message to clear yours. Spelling lets you review corrections before applying.",
)
def threads(d, a):
    op = a["action"]
    if "records" not in a:
        data = list(notes(d, a))
        data.sort(
            key=lambda r: r[
                {"Page": 0, "Author": 3, "Type": 2, "Unread first": 8}[a["sort"]]
            ]
        )
        if op == "Spelling":
            feedback.spellcheck(data, a)
        return rows(
            "Page|ID|Type|Author|Text|Status|Reply to|Reaction|Read"
            + ("|Original text" if op == "Spelling" else ""),
            data,
            "" if op == "Browse" else op,
            editable=[4] if op in ("Edit comment", "Spelling") else [],
            checked=False,
        )
    if op == "Export attached files":
        attachments = []
        for r in a["records"]:
            page = d[int(r[0])-1]
            note = page.load_annot(int(r[1]))
            require(note.type[1]=="FileAttachment", "Choose only file attachment comments.")
            attachments.append((note.file_info.get("filename") or "Attachment", note.get_file()))
        return archive(attachments, "Comment attachments.zip")
    parent = None
    for r in a["records"]:
        p = d[r[0] - 1]
        an = p.load_annot(r[1])
        x = an.xref
        if op == "Reply":
            answer = p.add_text_annot(an.rect.tl + f.Point(16, 16), a["message"])
            answer.set_info(title=a["author"])
            answer.set_irt_xref(x)
            answer.update()
            feedback.update(d, x, a, op)
            feedback.update(d, answer.xref, a, "Mark read")
        elif op in ("Resolve", "Reopen"):
            d.xref_set_key(x, "StateModel", "(Review)")
            d.xref_set_key(x, "State", "(Accepted)" if op == "Resolve" else "(None)")
        elif op in ("Mark read", "Mark unread", "React"):
            feedback.update(d, x, a, op)
        elif op == "Group":
            d.xref_set_key(x, "FolioGroup", f.get_pdf_str(a["group"]))
            if not parent:
                parent = (r[0], x)
            elif parent[0] == r[0]:
                an.set_irt_xref(parent[1])
                d.xref_set_key(x, "RT", "/Group")
        elif op == "Copy to page":
            require(1 <= int(a["destination"]) <= len(d), "Choose an existing destination page.")
            dest = d[int(a["destination"]) - 1]
            require(
                an.type[1] not in ("FileAttachment", "Redact", "Widget"),
                "Copy standard review annotations only.",
            )
            new = d.get_new_xref()
            d.update_object(new, d.xref_object(x))
            d.xref_set_key(new, "P", f"{dest.xref} 0 R")
            d.xref_set_key(new, "NM", f.get_pdf_str(os.urandom(12).hex()))
            for key in (
                "Popup",
                "IRT",
                "RT",
                "FolioFeedback",
                "FolioReaction",
                "FolioRead",
            ):
                d.xref_set_key(new, key, "null")
            annots = [idx[0] for idx in dest.annot_xrefs()] + [new]
            d.xref_set_key(
                dest.xref, "Annots", "[" + " ".join(f"{v} 0 R" for v in annots) + "]"
            )
        else:
            an.set_info(content=r[4])
            an.update()
            feedback.update(d, x, a, op)


@task(
    "reviewreport",
    "Illustrated comment summary",
    "pages;author_filter;kind_filter;include_pages_without_comments=no",
)
def summary(d, a):
    data = list(notes(d, a))
    q = f.open()
    for i in ids(d, a):
        group = [r for r in data if r[0] == i + 1]
        if not group and not a["include_pages_without_comments"]:
            continue
        for start in range(0, max(1, len(group)), 7):
            p = q.new_page(width=842, height=595)
            place(
                p,
                (24, 14, 801, 52),
                f"Review    /    Page {i + 1}    •    {len(group)} comments",
                18,
            )
            src = d[i]
            im = pixels(src, 100)
            p.insert_image((22, 55, 405, 570), stream=picture(im))
            for n, r in enumerate(group[start : start + 7]):
                y = 56 + n * 73
                p.draw_rect((425, y, 816, y + 68), color=None, fill=(0.94, 0.96, 0.99))
                place(
                    p,
                    (433, y + 3, 810, y + 65),
                    f"{r[1]}   {r[2]}     {r[3]}    {r[5]}\n{r[4]}",
                    10,
                )
    require(len(q), "No comments in this selection.")
    return pdf(q, "Review summary.pdf", copy=True)


@task(
    "markupdata",
    "Exchange FDF and XFDF annotations",
    "mode=Export|Import|Export FDF|Import FDF;pages;path:FDF or XFDF to import=@file",
    "Transfers text notes, rectangles, lines, highlights, underlines and strikeouts. Unsupported markup imports as text notes.",
)
def exchange(d, a):
    from lxml import etree as et
    import hashlib

    def identity():
        fingerprint = hashlib.sha256()
        for page in d:
            view = page.get_displaylist(annots=False)
            fingerprint.update(str(page.rect).encode())
            fingerprint.update(view.get_pixmap(matrix=f.Matrix(.15,.15)).samples)
        return fingerprint.hexdigest()

    ns = "{http://ns.adobe.com/xfdf/}"
    if a["mode"].startswith("Export"):
        root = et.Element(ns + "xfdf", nsmap={None: ns[1:-1]})
        root.set("folio-source", identity())
        top = et.SubElement(root, ns + "annots")
        for i in ids(d, a):
            p = d[i]
            entries = list(p.annots())
            names = {an.xref: an.info["id"] or "note-" + str(an.xref) for an in entries}
            for an in entries:
                kind = an.type[1].lower()
                if kind not in (
                    "text",
                    "highlight",
                    "square",
                    "circle",
                    "underline",
                    "strikeout",
                    "line",
                    "squiggly",
                ):
                    kind = "text"
                r = an.rect * ~p.transformation_matrix
                attrs = dict(
                    page=str(i),
                    rect=",".join(map(str, r)),
                    title=an.info["title"],
                    name=names[an.xref],
                    subject=an.info.get("subject", ""),
                    date=an.info.get("modDate", ""),
                )
                if an.irt_xref in names:
                    attrs["inreplyto"] = names[an.irt_xref]
                for key, att in (
                    ("State", "state"),
                    ("FolioReaction", "folio-reaction"),
                    ("FolioRead", "folio-read"),
                ):
                    typ, stored = d.xref_get_key(an.xref, key)
                    if typ in ("string", "bool"):
                        attrs[att] = stored
                color = an.colors.get("stroke", [])
                if len(color) == 3:
                    attrs["color"] = "#" + "".join(
                        f"{min(255, max(0, round(c * 255))):02X}" for c in color
                    )
                if an.vertices and kind in (
                    "highlight",
                    "underline",
                    "strikeout",
                    "squiggly",
                    "line",
                ):
                    coords = [
                        f.Point(pt) * ~p.transformation_matrix for pt in an.vertices
                    ]
                    attrs["coords"] = ",".join(str(c) for pt in coords for c in pt)
                e = et.SubElement(top, ns + kind, **attrs)
                et.SubElement(e, ns + "contents").text = an.info["content"]
        if a["mode"] == "Export FDF":
            return output(fdf_comments(root), "Comments.fdf")
        return output(
            et.tostring(root, xml_declaration=True, encoding="UTF-8"), "Comments.xfdf"
        )
    root = (
        fdf_xml(file(a["path"]))
        if a["mode"] == "Import FDF"
        else et.fromstring(
            file(a["path"]).read_bytes(),
            parser=et.XMLParser(resolve_entities=False, no_network=True),
        )
    )
    imported = {}
    replies = []
    for el in root.xpath('//*[local-name()="annots"]/*'):
        i = int(el.get("page"))
        require(0 <= i < len(d), "A comment targets a missing page.")
        p = d[i]
        r = (
            f.Rect(list(map(float, el.get("rect").split(","))))
            * p.transformation_matrix
        )
        kind = et.QName(el).localname
        txt = "".join(el.xpath('./*[local-name()="contents"]/text()'))
        if kind in ("highlight", "strikeout", "squiggly", "underline"):
            vs = [float(t) for t in el.get("coords", "").split(",") if t]
            quads = [
                f.Quad(
                    [
                        f.Point(vs[n], vs[n + 1]) * p.transformation_matrix
                        for n in range(j, j + 8, 2)
                    ]
                )
                for j in range(0, len(vs) - 7, 8)
            ]
            an = getattr(p, "add_" + kind + "_annot")(quads or r)
        elif kind == "square":
            an = p.add_rect_annot(r)
        elif kind == "circle":
            an = p.add_circle_annot(r)
        elif kind == "line":
            coords = [float(s) for s in el.get("coords", "").split(",") if s]
            pts = (
                [
                    f.Point(coords[j], coords[j + 1]) * p.transformation_matrix
                    for j in (0, 2)
                ]
                if len(coords) == 4
                else [r.tl, r.br]
            )
            an = p.add_line_annot(*pts)
        else:
            an = p.add_text_annot(r.tl, txt)
        an.set_info(
            content=txt,
            title=el.get("title", ""),
            subject=el.get("subject", ""),
            modDate=el.get("date", ""),
        )
        if re.fullmatch(r"#[a-fA-F0-9]{6}", el.get("color", "")):
            an.set_colors(stroke=rgb(el.get("color")))
        an.update()
        if el.get("name"):
            imported[i, el.get("name")] = an.xref
        if el.get("inreplyto"):
            replies.append((i, an.xref, el.get("inreplyto")))
        if el.get("state") in (
            "Accepted",
            "Rejected",
            "Completed",
            "Cancelled",
            "None",
        ):
            d.xref_set_key(an.xref, "StateModel", "(Review)")
            d.xref_set_key(an.xref, "State", f.get_pdf_str(el.get("state")))
        if el.get("folio-reaction"):
            d.xref_set_key(
                an.xref, "FolioReaction", f.get_pdf_str(el.get("folio-reaction"))
            )
        if el.get("folio-read") in ("true", "false"):
            d.xref_set_key(an.xref, "FolioRead", el.get("folio-read"))
    for i, x, parent in replies:
        ref = imported.get((i, parent))
        if ref and ref != x:
            pg = d[i]
            pg.load_annot(x).set_irt_xref(ref)
    marker = root.get("folio-source")
    if not marker or marker != identity():
        warning = ("This markup belongs to a different document or revision." if marker
                   else "Source document could not be verified.")
        return pdf(d, "Review imported comments.pdf",
                   warning + " Check page positions before keeping this separate copy.", True)


@task(
    "proof",
    "Proofreading and shapes",
    "area;mark=Squiggly|Replace suggestion|Insertion|Callout|Revision cloud|Connected lines|Polygon|Attach a file;message=~;author=Reviewer;points:Vertices in points (x,y x,y …);path:Attachment=@file;color=#cf4334",
    "Draw an area first. Enter optional polygon vertices separated by spaces.",
)
def proof(d, a):
    p = d[a["i"]]
    r = rect(p, a)
    require(r, "Select an area.")
    m = a["mark"]
    color = rgb(a["color"])
    if m == "Attach a file":
        path = file(a["path"])
        an = p.add_file_annot(r.tl, path.read_bytes(), path.name, desc=a["message"])
    elif m == "Revision cloud":
        an = p.add_rect_annot(r)
        an.set_border(width=1, clouds=2)
    elif m == "Callout":
        an = p.add_freetext_annot(
            r,
            a["message"],
            richtext=True,
            callout=[r.tl - f.Point(24, 22), r.tl],
            border_width=1,
            border_color=color,
            fill_color=(1, 1, 0.89),
        )
    elif m in ("Polygon", "Connected lines"):
        pts = [f.Point(*map(float, s.split(","))) for s in a["points"].split()] or [
            r.bl,
            r.tl,
            r.tr,
            r.br,
        ]
        an = p.add_polygon_annot(pts) if m == "Polygon" else p.add_polyline_annot(pts)
    elif m == "Insertion":
        an = p.add_caret_annot(r.tl)
    else:
        an = (
            p.add_strikeout_annot(r)
            if m.startswith("Replace")
            else p.add_squiggly_annot(r)
        )
    if m != "Callout":
        an.set_colors(stroke=color)
    an.set_info(title=a["author"], subject=m, content=a["message"])
    an.update()


@task(
    "stampplus",
    "Dynamic stamps and form marks",
    "pages=@page;area;style=Stamp|Tick|Cross|Dot|Line|Date;name=Reviewed;template=Reviewed by {user} on {date};author=Reviewer;color=#1c6e57;save_preset=no;use_preset=no",
    "Reuse stamps by name. Templates accept {date}, {user}, {time} and {page}.",
)
def stamps(d, a):
    folder = Path(a["home"]) / "Stamps"
    folder.mkdir(exist_ok=True)
    target = folder / (safe(a["name"]) + ".json")
    if a["use_preset"]:
        a.update(json.loads(file(target).read_text()))
    if a["save_preset"]:
        target.write_text(
            json.dumps({k: a[k] for k in ("style", "template", "author", "color")})
        )
    for i in ids(d, a):
        p = d[i]
        r = rect(p, a)
        require(r, "Select an area.")
        m = a["style"]
        c = rgb(a["color"])
        center = (r.tl + r.br) / 2
        if m == "Tick":
            p.draw_polyline(
                [f.Point(r.x0, center.y), f.Point(center.x, r.y1), r.tr],
                color=c,
                width=2,
                closePath=False,
            )
        elif m == "Cross":
            p.draw_line(r.tl, r.br, color=c, width=2)
            p.draw_line(r.bl, r.tr, color=c, width=2)
        elif m == "Line":
            p.draw_line(r.bl, r.br, color=c)
        elif m == "Dot":
            p.draw_circle(center, min(r.width, r.height) / 3, color=c, fill=c)
        else:
            now = datetime.datetime.now()
            text = (
                a["template"]
                .replace("{date}", now.date().isoformat())
                .replace("{time}", now.strftime("%H:%M"))
                .replace("{user}", a["author"])
                .replace("{page}", str(i + 1))
                if m == "Stamp"
                else now.date().isoformat()
            )
            if m == "Stamp":
                p.draw_rect(r, color=c, width=1.5)
            place(
                p,
                r + (2, 2, -2, -2),
                text,
                min(24, r.height * 0.62),
                a["color"],
                "center",
            )


@task(
    "measure",
    "Calibrated measurements",
    "area;vertices:Optional x,y pairs separated by spaces;reference_points=72.0;real_distance=25.4;units=mm;snap_to_vertices=yes;output=Report|CSV|Mark on page",
    "Use a known dimension for calibration. Vertices are measured from the top left of an unrotated page.",
)
def measure(d, a):
    p = d[a["i"]]
    r = rect(p, a)
    pts = [f.Point(*map(float, s.split(","))) for s in a["vertices"].split()] or (
        [r.tl, r.tr, r.br, r.bl] if r else []
    )
    require(
        len(pts) > 1 and a["reference_points"] > 0 and a["real_distance"] > 0,
        "Select a rectangle or enter at least two points and a positive scale.",
    )
    if a["snap_to_vertices"]:
        verts = [
            pt
            for path in p.get_drawings()
            for item in path["items"]
            for pt in item[1:]
            if isinstance(pt, f.Point)
        ]
        for path in p.get_drawings():
            for item in path["items"]:
                if item[0] == "re":
                    box = item[1]
                    verts.extend((box.tl, box.tr, box.bl, box.br))
                if item[0] == "qu":
                    quad = item[1]
                    verts.extend((quad.ul, quad.ur, quad.ll, quad.lr))
        if verts:
            for i, v in enumerate(pts):
                n = min(verts, key=lambda pt: abs(pt - v))
                if abs(n - v) < 6:
                    pts[i] = n
    k = a["real_distance"] / a["reference_points"]
    u = a["units"]
    loop = pts[1:] + [pts[0]]
    ls = [abs(p - q) * k for p, q in zip(pts, loop)]
    area = abs(sum(p.x * q.y - q.x * p.y for p, q in zip(pts, loop))) * k * k / 2
    text = f"Distance  {ls[0]:.3f} {u}\nPath  {sum(ls[:-1]):.3f} {u}\nPerimeter  {sum(ls):.3f} {u}\nArea  {area:.3f} {u}²"
    if a["output"] == "CSV":
        return output(
            (
                "segment,length\n"
                + "".join(f"{n + 1},{s}\n" for n, s in enumerate(ls))
                + f"area,{area}\nperimeter,{sum(ls)}\n"
            ).encode(),
            "Measurement.csv",
        )
    if a["output"] == "Report":
        return report(text)
    an = p.add_polygon_annot(pts) if len(pts) > 2 else p.add_line_annot(*pts)
    an.set_info(content=text)
    an.update()


def fdf_comments(root):
    # Export annotation data without scripts, executable actions or linked files.
    types = {
        "text": "Text",
        "line": "Line",
        "square": "Square",
        "circle": "Circle",
        "highlight": "Highlight",
        "strikeout": "StrikeOut",
        "underline": "Underline",
        "squiggly": "Squiggly",
    }
    items = []
    elements = root.xpath('//*[local-name()="annots"]/*')
    ids = {(e.get("page"), e.get("name")): n for n, e in enumerate(elements, 2)}
    for e in elements:
        from lxml import etree as et

        kind = et.QName(e).localname
        text = "".join(e.xpath('./*[local-name()="contents"]/text()'))
        values = " ".join(f"{float(s):.5f}" for s in e.get("rect").split(","))
        item = [
            "<< /Type /Annot /Subtype /" + types.get(kind, "Text"),
            "/Rect [" + values + "]",
            "/Page " + str(int(e.get("page"))),
            "/T " + f.get_pdf_str(e.get("title") or ""),
            "/Contents " + f.get_pdf_str(text),
            "/NM " + f.get_pdf_str(e.get("name") or ""),
        ]
        if e.get("coords"):
            coords = " ".join(f"{float(s):.5f}" for s in e.get("coords").split(","))
            item.append(
                ("/L " if kind == "line" else "/QuadPoints ") + "[" + coords + "]"
            )
        for att, k in (
            ("subject", "Subj"),
            ("date", "M"),
            ("state", "State"),
            ("folio-reaction", "FolioReaction"),
            ("folio-read", "FolioRead"),
        ):
            if e.get(att):
                item.append("/" + k + " " + f.get_pdf_str(e.get(att)))
        if e.get("color"):
            item.append(
                "/C [" + " ".join("%.6f" % v for v in rgb(e.get("color"))) + "]"
            )
        parent = ids.get((e.get("page"), e.get("inreplyto")))
        if parent:
            item.append(f"/IRT {parent} 0 R")
        items.append(" ".join(item) + " >>")
    require(items, "There are no supported annotations on these pages.")
    refs = " ".join(f"{x} 0 R" for x in range(2, 2 + len(items)))
    docs = "".join(f"{n} 0 obj\n{item}\nendobj\n" for n, item in enumerate(items, 2))
    return (
        f"%FDF-1.2\n1 0 obj\n<< /FDF << /Annots [{refs}] /FolioSource ({root.get('folio-source','')}) >> >>\nendobj\n"
        + docs
        + "trailer\n<< /Root 1 0 R >>\n%%EOF\n"
    ).encode("latin1")


def fdf_xml(path):
    from lxml import etree as et
    from fdfdata import Table

    t = Table(path.read_bytes())
    records = t.array(t.data, "/Annots")
    require(records, "This file contains no FDF comments.")
    tree = et.Element("xfdf")
    tree.set("folio-source", t.text(t.data, "/FolioSource") or "")
    top = et.SubElement(tree, "annots")
    names = {
        id(obj): t.text(obj, "/NM") or "note-" + str(index)
        for index, obj in enumerate(records)
    }
    for obj in records:
        require(
            isinstance(obj, dict) and "/Rect" in obj and "/Page" in obj,
            "An imported annotation is missing its rectangle or page.",
        )
        kind = t.text(obj, "/Subtype").lower()
        if kind not in (
            "text",
            "square",
            "circle",
            "highlight",
            "strikeout",
            "underline",
            "squiggly",
            "line",
        ):
            kind = "text"
        b = t.array(obj, "/Rect")
        require(
            len(b) == 4 and all(math.isfinite(float(n)) for n in b),
            "Invalid annotation coordinates.",
        )
        el = et.SubElement(
            top,
            kind,
            page=str(int(t.resolve(obj.get("/Page")))),
            name=names[id(obj)],
            title=t.text(obj, "/T"),
            rect=",".join(str(float(v)) for v in b),
        )
        for att, k in (
            ("subject", "Subj"),
            ("date", "M"),
            ("state", "State"),
            ("folio-reaction", "FolioReaction"),
            ("folio-read", "FolioRead"),
        ):
            if "/" + k in obj:
                el.set(att, t.text(obj, "/" + k))
        color = t.array(obj, "/C")
        if len(color) == 3:
            el.set(
                "color",
                "#"
                + "".join(
                    f"{min(255, max(0, round(float(c) * 255))):02X}" for c in color
                ),
            )
        coords = t.array(obj, "/QuadPoints") or t.array(obj, "/L")
        if coords:
            el.set("coords", ",".join(str(float(c)) for c in coords))
        if "/IRT" in obj:
            parent = t.resolve(obj.get("/IRT"))
            if id(parent) in names:
                el.set("inreplyto", names[id(parent)])
        et.SubElement(el, "contents").text = t.text(obj, "/Contents")
    return tree
