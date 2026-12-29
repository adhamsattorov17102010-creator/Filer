# SPDX-License-Identifier: AGPL-3.0-or-later
from tasks import *
import struct


def localexe(*choices):
    for name in choices:
        if os.name == "nt":
            for base in ("ProgramFiles", "ProgramW6432"):
                p = Path(os.getenv(base, "C:/Program Files"))
                if (
                    name == "soffice"
                    and (p / "LibreOffice/program/soffice.exe").is_file()
                ):
                    return str(p / "LibreOffice/program/soffice.exe")
                if name == "gswin64c":
                    ls = sorted(p.glob("gs/gs*/bin/gswin64c.exe"))
                    if ls:
                        return str(ls[-1])
        binary = shutil.which(name)
        if binary:
            return binary
    raise ValueError("This option needs a local installation of " + choices[0] + ".")


def run(cmd, **kw):
    r = subprocess.run(
        cmd,
        capture_output=True,
        creationflags=0x08000000 if F.win else 0,
        timeout=180,
        **kw,
    )
    require(
        r.returncode == 0,
        (r.stderr or r.stdout or b"Converter could not complete this file.").decode(
            errors="replace"
        )[-500:],
    )
    return r.stdout


def convertfile(path, layout=True):
    path = file(path).resolve()
    ext = path.suffix.lower()
    raw = path.read_bytes()
    if ext in (
        ".pdf",
        ".jpg",
        ".jpeg",
        ".png",
        ".bmp",
        ".tiff",
        ".tif",
        ".txt",
        ".eml",
        ".msg",
        ".epub",
        ".fb2",
        ".mobi",
        ".cbz",
        ".svg",
        ".xps",
        ".webp",
    ):
        return F.snap(F.import_file(path.name, raw, ""))
    if ext in (".html", ".htm", ".md", ".markdown"):
        return render(
            raw.decode("utf-8-sig", errors="replace"), ext in (".md", ".markdown")
        )
    if ext in (".ps", ".eps"):
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "document.pdf"
            run(
                [
                    localexe("gswin64c", "gs"),
                    "-dSAFER",
                    "-dBATCH",
                    "-dNOPAUSE",
                    "-sDEVICE=pdfwrite",
                    "-sOutputFile=" + str(dst),
                    str(path),
                ]
            )
            return dst.read_bytes()
    if ext in (
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".odt",
        ".ods",
        ".odp",
        ".rtf",
        ".csv",
        ".msg",
        ".html",
    ):
        if not layout and ext == ".docx":
            return F.snap(F.import_file(path.name, raw, ""))
        if not layout and ext == ".xlsx":
            from openpyxl import load_workbook

            book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            return story(
                "".join(
                    "<h2>"
                    + plain(ws.title)
                    + "</h2><table>"
                    + "".join(
                        "<tr>"
                        + "".join(
                            "<td>" + plain(t if t is not None else "") + "</td>"
                            for t in row
                        )
                        + "</tr>"
                        for row in ws.values
                    )
                    + "</table>"
                    for ws in book
                )
            )
        if not layout and ext == ".pptx":
            from pptx import Presentation

            return story(
                "".join(
                    '<div style="page-break-after:always"><h1>Slide '
                    + str(i + 1)
                    + "</h1>"
                    + "".join(
                        "<p>" + plain(sh.text) + "</p>"
                        for sh in sl.shapes
                        if sh.has_text_frame
                    )
                    + "</div>"
                    for i, sl in enumerate(Presentation(io.BytesIO(raw)).slides)
                )
            )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            exe = localexe("soffice")
            run(
                [
                    exe,
                    "-env:UserInstallation=" + (p / "profile").as_uri(),
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    tmp,
                    str(path),
                ]
            )
            out = p / path.with_suffix(".pdf").name
            require(out.is_file(), "LibreOffice could not import this file.")
            return out.read_bytes()
    raise ValueError(
        "Choose a supported document, image, book, HTML, Markdown, PostScript, EML or MSG file."
    )


def render(text, markdown=False):
    from webprint import render as printable

    return printable(text, markdown)


@task(
    "mailpdf",
    "Email to PDF",
    "path:Saved EML or MSG message=@file;headers=Standard|Detailed|Subject only|None;body=Formatted|Plain text;inline_pictures=yes;attachments=List only|Omit|Embed selected",
    "Supports saved EML and Outlook MSG with HTML or text bodies. Remote images, scripts and nested messages are omitted. Attachments stay outside the PDF unless you choose Embed selected.",
    needs=False,
)
def mailpdf(d, a):
    from mailpdf import convert

    return convert(a)


@task(
    "bulkcreate",
    "Create PDFs from files",
    "paths:Source documents=@files;output=Separate PDFs|Combine;preserve_office_layout=yes;name_by_heading=no",
    "Office layout preservation uses locally installed LibreOffice. Turn it off for text-based DOCX, PPTX and XLSX import. Supports EML, MSG, HTML, Markdown, books and images.",
    needs=False,
)
def bulk(d, a):
    require(a["paths"], "Choose source files.")
    res = []
    issues = []
    for path in a["paths"]:
        try:
            data = convertfile(path, a["preserve_office_layout"])
            source = F.read(data)
            n = (
                heading(source, Path(path).stem)
                if a["name_by_heading"]
                else Path(path).stem
            )
            res.append((safe(n) + ".pdf", data))
        except Exception as e:
            issues.append(Path(path).name + "   " + str(e))
    require(res, "\n".join(issues) or "No files to convert.")
    if a["output"] == "Combine":
        q = f.open()
        toc = []
        for name, raw in res:
            toc.append([1, Path(name).stem, len(q) + 1])
            q.insert_pdf(F.read(raw))
        q.set_toc(toc)
        return pdf(q, "Combined.pdf", "\n".join(issues), True)
    if len(res) == 1 and not issues:
        return pdf(
            res[0][1],
            res[0][0],
            "Review fonts, spacing, links and embedded objects.",
            True,
        )
    if issues:
        res.append(("Skipped files.txt", "\n".join(issues).encode()))
    return archive(res, "Created PDFs.zip")


def heading(d, default):
    display = d[0].get_displaylist(annots=False)
    text_page = f.TextPage(display.get_textpage(flags=f.TEXTFLAGS_DICT & ~f.TEXT_PRESERVE_IMAGES))
    lines = [line for block in text_page.extractDICT()["blocks"] for line in block.get("lines",[])]
    lines.sort(key=lambda ln: -max((s["size"] for s in ln["spans"]), default=0))
    return next(
        (
            safe(" ".join(sp["text"] for sp in line["spans"]))[:90]
            for line in lines
            if any(sp["text"].strip() for sp in line["spans"])
        ),
        default,
    )


@task("autoname", "Name copy from a heading", "prefer_metadata=no")
def autoname(d, a):
    title = (d.metadata or {}).get("title","").strip() if a.get("prefer_metadata") else ""
    return output(F.snap(d), safe((title or heading(d, Path(a["name"]).stem))[:90]) + ".pdf")


@task(
    "webpage",
    "Web page or Markdown to PDF",
    "url:HTTPS page address;content=~;format=Markdown|HTML|SVG;title;paper=A4|Letter|Landscape;images:Keep embedded images=yes",
    "Enter an HTTPS address or paste Markdown, HTML or self-contained SVG. Scripts and external assets are omitted. SVG uses its own canvas.",
    needs=False,
)
def web(d, a):
    import webprint

    text = a["content"]
    svg = a["format"] == "SVG"
    if a["url"]:
        import requests

        from urllib.parse import urljoin, urlsplit

        address = a["url"].strip()
        for attempt in range(6):
            parts = urlsplit(address)
            require(
                parts.scheme.lower() == "https"
                and parts.hostname
                and not parts.username
                and not parts.password,
                "Enter an HTTPS address without login details.",
            )
            import governance
            governance.check("network",address=address)
            with requests.get(
                address, timeout=25, stream=True, allow_redirects=False
            ) as r:
                if r.is_redirect:
                    address = urljoin(address, r.headers["Location"])
                    continue
                r.raise_for_status()
                data = r.raw.read(6_000_001, decode_content=True)
                require(len(data) < 6_000_001, "Page exceeds 6 MB.")
                mime = r.headers.get("Content-Type", "").lower()
                svg = mime.split(";")[0].strip() == "image/svg+xml"
                if not svg:
                    encoding = r.encoding if "charset=" in mime else "utf-8-sig"
                    text = data.decode(encoding or "utf8", errors="replace")
                break
        else:
            raise ValueError("Too many redirects. Paste the page contents instead.")
    if svg:
        return pdf(
            webprint.svg(data if a["url"] else text.encode("utf8")),
            "Artwork.pdf",
            copy=True,
        )
    return pdf(
        webprint.render(
            text,
            a["format"] == "Markdown" and not a["url"],
            title=a.get("title", ""),
            paper=a.get("paper", "A4"),
            images=a.get("images", True),
        ),
        "Web document.pdf",
        copy=True,
    )


@task(
    "tableexport",
    "Inspect table and export",
    "area;table_number=1;format=Excel|CSV;use_text_grid=no",
    "Select a table area on this page. Review cells before exporting.",
)
def tableexport(d, a):
    if "records" not in a:
        p = d[a["i"]]
        hits = p.find_tables(
            clip=rect(p, a), strategy="text" if a["use_text_grid"] else "lines"
        ).tables
        require(
            0 < a["table_number"] <= len(hits),
            f"Detected {len(hits)} tables. Try a tighter selection or text grid.",
        )
        values = hits[a["table_number"] - 1].extract()
        n = max(map(len, values))
        return rows(
            "|".join("Column " + str(i + 1) for i in range(n)),
            [[x or "" for x in row] + [""] * (n - len(row)) for row in values],
            "Export",
            editable=list(range(n)),
            grid=True,
        )
    if a["format"] == "CSV":
        import csv

        b = io.StringIO()
        csv.writer(b).writerows(a["records"])
        return output(b.getvalue().encode("utf-8-sig"), "Table.csv")
    import xlsxwriter

    buf = io.BytesIO()
    book = xlsxwriter.Workbook(
        buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    )
    sheet = book.add_worksheet()
    for n, r in enumerate(a["records"]):
        sheet.write_row(n, 0, r)
    sheet.autofit()
    book.close()
    return output(buf.getvalue(), "Table.xlsx")


@task(
    "originals",
    "Extract embedded pictures",
    "pages;min_width=20",
    "Exports image resources at their stored resolution, once per embedded object.",
)
def pics(d, a):
    data = {}
    for i in ids(d, a):
        for x, _, width, *_ in d[i].get_images():
            if x not in data and width >= a["min_width"]:
                src = d.extract_image(x)
                if src:
                    data[x] = (f"Page-{i + 1}-image-{x}." + src["ext"], src["image"])
    return archive(data.values(), "Embedded images.zip")


def books(d, sel, kind):
    from xml.sax.saxutils import escape
    buf = io.BytesIO()
    ns = "urn:oasis:names:tc:opendocument:xmlns:"
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        typ = "text" if kind == "ODT" else "presentation"
        mime = "application/vnd.oasis.opendocument." + typ
        z.writestr("mimetype", mime, compress_type=zipfile.ZIP_STORED)
        content = []
        manifest = [("/", mime), ("content.xml", "text/xml"), ("styles.xml", "text/xml")]
        z.writestr("styles.xml",
                   f'<office:document-styles xmlns:office="{ns}office:1.0" xmlns:style="{ns}style:1.0" office:version="1.2">'
                   '<office:styles><style:default-style style:family="paragraph"/></office:styles>'
                   '</office:document-styles>')
        for i in sel:
            if kind == "ODT":
                content.append(
                    '<text:h text:outline-level="1">Page ' + str(i + 1) + "</text:h>"
                )
                page = d[i]
                tables = page.find_tables().tables
                blocks = []
                for n,tab in enumerate(tables):
                    values = tab.extract()
                    if not values: continue
                    count = max(len(row) for row in values)
                    xml = [f'<table:table table:name="Grid{i+1}_{n+1}">',
                           '<table:table-column/>' * count]
                    for row in values:
                        xml.append("<table:table-row>")
                        for cell in row + [None]*(count-len(row)):
                            xml.append('<table:table-cell office:value-type="string"><text:p>'
                                       + escape(cell or "") + '</text:p></table:table-cell>')
                        xml.append("</table:table-row>")
                    xml.append("</table:table>")
                    blocks.append((tab.bbox[1],tab.bbox[0],"".join(xml)))
                if not tables:
                    content.extend("<text:p>" + escape(t) + "</text:p>"
                                   for t in page.get_text(sort=True).splitlines())
                else:
                    for line in textlines(page):
                        box = f.Rect(line["bbox"])
                        if any((box.tl+box.br)/2 in f.Rect(t.bbox) for t in tables):
                            continue
                        txt = "".join(span["text"] for span in line["spans"])
                        blocks.append((box.y0,box.x0,"<text:p>"+escape(txt)+"</text:p>"))
                    content.extend(row[2] for row in sorted(blocks))
            else:
                href = f"Pictures/{i}.png"
                z.writestr(href, picture(pixels(d[i])))
                manifest.append((href, "image/png"))
                p = d[i]
                s = min(26 / p.rect.width, 19 / p.rect.height)
                w = p.rect.width * s
                h = p.rect.height * s
                content.append(
                    f'<draw:page draw:name="Page {i + 1}"><draw:frame svg:x="{(28 - w) / 2}cm" svg:y="{(21 - h) / 2}cm" svg:width="{w}cm" svg:height="{h}cm"><draw:image xlink:href="{href}" xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad"/></draw:frame></draw:page>'
                )
        z.writestr(
            "content.xml",
            f'<office:document-content xmlns:office="{ns}office:1.0" xmlns:text="{ns}text:1.0" xmlns:table="{ns}table:1.0" xmlns:draw="{ns}drawing:1.0" xmlns:svg="{ns}svg-compatible:1.0" xmlns:xlink="http://www.w3.org/1999/xlink" office:version="1.2"><office:automatic-styles/><office:body><office:{typ}>'
            + "".join(content)
            + f"</office:{typ}></office:body></office:document-content>",
        )
        z.writestr(
            "META-INF/manifest.xml",
            f'<manifest:manifest xmlns:manifest="{ns}manifest:1.0" manifest:version="1.2">'
            + "".join(
                f'<manifest:file-entry manifest:full-path="{p}" manifest:media-type="{t}"/>'
                for p, t in manifest
            )
            + "</manifest:manifest>",
        )
    return buf.getvalue()


@task(
    "publishbook",
    "Publish an e-book or comic",
    "pages;format=EPUB|Fixed EPUB|FB2|CBZ;title;author;language:Language code=en;resolution:Image resolution (DPI)=144",
    "EPUB and FB2 reflow the text. Fixed EPUB and CBZ keep each page as an image. Blank title or author uses the PDF metadata. All exports follow your page selection order.",
)
def publishbook(d, a):
    import publication

    return publication.convert(d, ids(d, a), a)


@task(
    "structured",
    "Books, OpenDocument and structured text",
    "pages;format=Markdown|JSON|XML|EPUB|Fixed EPUB|FB2|CBZ|ODT|ODP",
)
def structured(d, a):
    sel = ids(d, a)
    fmt = a["format"]
    if fmt in ("EPUB", "Fixed EPUB", "CBZ", "FB2"):
        return publishbook(d, a)
    if fmt in ("ODT", "ODP"):
        data = books(d, sel, fmt)
    elif fmt == "XML":
        data = (
            "<document>" + "".join(d[i].get_text("xml") for i in sel) + "</document>"
        ).encode()
    elif fmt == "JSON":
        data = json.dumps(
            [dict(page=i + 1, content=json.loads(d[i].get_text("json"))) for i in sel],
            ensure_ascii=False,
            indent=2,
        ).encode()
    else:
        vals = []
        for i in sel:
            vals.append(f"## Page {i + 1}\n")
            for ln in textlines(d[i]):
                s = "".join(t["text"] for t in ln["spans"]).strip()
                sz = max((t["size"] for t in ln["spans"]), default=10)
                vals.append(("### " if sz >= 16 else "") + re.sub("^[•·▪] ", "- ", s))
        data = "\n".join(vals).encode()
    return output(
        data,
        "Document." + ("md" if fmt == "Markdown" else fmt.lower()),
        "Text-based conversions may omit graphics, reading order and form controls. ODP slides contain rendered page images. Continue?",
    )


@task(
    "imageformats",
    "TIFF, BMP and GIF",
    "pages;format=TIFF|BMP|GIF;dpi=144;one_file=yes;seconds=2.0",
)
def images(d, a):
    ls = ids(d, a)
    fmt = a["format"]
    ext = fmt.lower()
    if fmt == "BMP" or not a["one_file"]:
        return archive(
            (
                (f"Page-{j + 1}." + ext, picture(pixels(d[j], a["dpi"]), fmt))
                for j in ls
            ),
            "Page images.zip",
        )
    ims = (pixels(d[i], a["dpi"]) for i in ls)
    first = next(ims)
    return output(
        picture(
            first,
            fmt,
            save_all=True,
            append_images=ims,
            duration=int(a["seconds"] * 1000),
            loop=0,
        ),
        "Pages." + ext,
    )


def avi(d, sel, n):
    # Motion JPEG AVI, one frame per second. A completely offline slideshow.
    def block(tag, payload):
        return (
            tag + struct.pack("<I", len(payload)) + payload + b"\0" * (len(payload) % 2)
        )

    width, height = 1280, 720
    frames = len(sel) * n
    require(0 < frames <= 5400, "Use a shorter slideshow (up to 90 minutes).")
    head = struct.pack(
        "<14I",
        1000000,
        0,
        0,
        16,
        frames,
        0,
        1,
        width * height * 3,
        width,
        height,
        0,
        0,
        0,
        0,
    )
    stream = struct.pack(
        "<4s4sIHH8I4h",
        b"vids",
        b"MJPG",
        0,
        0,
        0,
        0,
        1,
        1,
        0,
        frames,
        width * height * 3,
        0xFFFFFFFF,
        0,
        0,
        0,
        width,
        height,
    )
    fmt = struct.pack(
        "<IiiHH4sIiiII",
        40,
        width,
        height,
        1,
        24,
        b"MJPG",
        width * height * 3,
        0,
        0,
        0,
        0,
    )
    headers = block(
        b"LIST",
        b"hdrl"
        + block(b"avih", head)
        + block(b"LIST", b"strl" + block(b"strh", stream) + block(b"strf", fmt)),
    )
    movie = io.BytesIO()
    movie.write(b"movi")
    index = []
    for i in sel:
        im = ImageOps.pad(pixels(d[i], 140), (width, height), color="#202731")
        raw = picture(im, "JPEG", quality=88)
        for k in range(n):
            index.append(struct.pack("<4sIII", b"00dc", 16, movie.tell(), len(raw)))
            movie.write(block(b"00dc", raw))
        require(movie.tell() < 400000000, "Choose fewer slides.")
    return block(
        b"RIFF",
        b"AVI "
        + headers
        + block(b"LIST", movie.getvalue())
        + block(b"idx1", b"".join(index)),
    )


@task(
    "video",
    "Silent video slideshow",
    "pages;seconds:Seconds per page=4",
    "Exports a silent 1280 × 720 Motion JPEG AVI file.",
)
def slideshow(d, a):
    return output(avi(d, ids(d, a), a["seconds"]), "Slideshow.avi")


def accessible_text(d, a, src):
    from docx import Document
    from docx.shared import Pt
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from structure import language

    if "records" not in a:
        rows_in = []
        for i, p in enumerate(d):
            lines = [
                line.strip()
                for line in p.get_text(sort=True).splitlines()
                if line.strip()
            ]
            rows_in.append(
                [
                    i + 1,
                    lines[0] if lines else "Page " + str(i + 1),
                    "\n".join(lines[1:]),
                    "",
                ]
            )
        return rows(
            "Page|Heading|Text|Description of visuals",
            rows_in,
            "Build reading copy",
            editable=[1, 2, 3],
            keepFiltered=True,
            note="This reading copy contains text only. Review headings, correct reading order and describe any important visuals. Run OCR on scanned pages first.",
        )
    rows_in = a["records"]
    require(rows_in, "Choose at least one page.")
    lang = a.get("language", "en").strip()
    language(lang)
    word = Document()
    word.core_properties.title = (
        a.get("title") or d.metadata["title"] or Path(a["name"]).stem
    )[:250]
    for style in ("Normal", "Heading 1"):
        pr = word.styles[style].element.get_or_add_rPr()
        tag = OxmlElement("w:lang")
        tag.set(qn("w:val"), lang)
        pr.append(tag)
    word.styles["Normal"].font.size = Pt(12)
    for i, (n, heading, text, desc) in enumerate(rows_in):
        n = int(n)
        require(1 <= n <= len(d) and heading.strip(), "Every section needs a heading.")
        if not d[n - 1].get_text().strip() and (
            d[n - 1].get_images() or d[n - 1].get_drawings()
        ):
            require(
                text.strip() or desc.strip(),
                f"Describe the content of page {n} or run OCR first.",
            )
        section = word.add_heading(heading.strip(), 1)
        section.paragraph_format.page_break_before = bool(i)
        for line in text.splitlines():
            if line.strip():
                word.add_paragraph(line.strip())
        if desc.strip():
            word.add_paragraph(desc.strip())
    path = src.with_suffix(".docx")
    word.save(path)
    return accessible_candidate(d, path, rows_in)


def accessible_candidate(d, src, text_rows=None):
    from xml.etree import ElementTree as ET

    options = {
        name: dict(type="boolean", value="true")
        for name in ("UseTaggedPDF", "PDFUACompliance", "DisplayPDFDocumentTitle")
    }
    options.update(SelectPdfVersion=dict(type="long", value="17"))
    work = src.parent / "converted"
    work.mkdir()
    run(
        [
            localexe("soffice"),
            "-env:UserInstallation=" + (src.parent / "profile").as_uri(),
            "--headless",
            "--norestore",
            "--convert-to",
            ("pdf:writer_pdf_Export:" if text_rows else "pdf:draw_pdf_Export:")
            + json.dumps(options, separators=(",", ":")),
            "--outdir",
            str(work),
            str(src),
        ]
    )
    out = work / src.with_suffix(".pdf").name
    require(out.exists(), "LibreOffice could not convert this document.")
    body = out.read_bytes()
    with f.open(stream=body) as doc:
        if not text_rows:
            require(
                len(doc) == len(d)
                and "writer" not in doc.metadata.get("creator", "").lower(),
                "This installation could not import the layout. Try PDF/UA-1 reading copy or install LibreOffice Draw with PDF import.",
            )
        cat = doc.pdf_catalog()
        require(
            doc.xref_get_key(cat, "StructTreeRoot")[0] != "null"
            and doc.xref_get_key(cat, "MarkInfo/Marked")[1] == "true",
            "The converter did not create a tagged PDF.",
        )
        xml = doc.get_xml_metadata()
        require(xml and "<!DOCTYPE" not in xml, "Missing accessibility identification.")
        root = ET.fromstring(xml)
        name = "{http://www.aiim.org/pdfua/ns/id/}part"
        require(
            any(
                (elem.text or "").strip() == "1"
                and elem.tag == name
                or elem.get(name) == "1"
                for elem in root.iter()
            ),
            "This version of LibreOffice did not produce a PDF/UA-1 candidate.",
        )
        if text_rows:
            flat = "".join("".join(p.get_text().split()) for p in doc)
            require(
                all(
                    "".join(line.split()) in flat
                    for _, heading, text, desc in text_rows
                    for line in (heading, text, desc)
                    if line.strip()
                ),
                "The converter lost text. Check the fonts and language.",
            )
        for i, page in enumerate([] if text_rows else d):
            if page.get_text().strip() and not doc[i].get_text().strip():
                raise ValueError(
                    f"Selectable text disappeared on page {i + 1}. The result was discarded."
                )
    return pdf(
        body,
        "Accessible candidate.pdf",
        "LibreOffice rebuilt these pages. Compare fonts, reading order, alternative text and forms. Run Validate PDF/UA and test with a screen reader before distribution.",
        True,
    )


@task(
    "publish",
    "Print production and archiving",
    "format=PDF/A-2b|PDF/X-3|PDF/UA-1 reading copy|PDF/UA-1 candidate|PostScript|Embed available fonts|Validate PDF/A|Validate PDF/UA;postscript_preset=High resolution|Desktop|Draft|Grayscale;definition:Ghostscript profile definition (.ps)=@file;title;language=en",
    "Uses LibreOffice for PDF/UA, Ghostscript for print formats and veraPDF for validation. Use a trusted, locally configured color profile definition. Always validate a candidate before relying on conformance.",
)
def publish(d, a):
    fmt = a["format"]
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "input.pdf"
        src.write_bytes(F.snap(d))
        if fmt == "PDF/UA-1 reading copy":
            return accessible_text(d, a, src)
        if fmt == "PDF/UA-1 candidate":
            return accessible_candidate(d, src)
        if fmt.startswith("Validate"):
            cmd = localexe("verapdf")
            return report(
                run(
                    [
                        cmd,
                        "--format",
                        "text",
                        "--flavour",
                        "ua1" if fmt.endswith("UA") else "2b",
                        str(src),
                    ]
                ).decode(errors="replace")
            )
        ps = fmt == "PostScript"
        out = Path(tmp) / ("output.ps" if ps else "output.pdf")
        cmd = [
            localexe("gswin64c", "gs"),
            "-dSAFER",
            "-dBATCH",
            "-dNOPAUSE",
            "-dEmbedAllFonts=true",
            "-dSubsetFonts=true",
            "-sDEVICE=" + ("ps2write" if ps else "pdfwrite"),
            "-sOutputFile=" + str(out),
        ]
        if ps:
            profile = a.get("postscript_preset", "High resolution")
            dpi = {
                "High resolution": 600,
                "Desktop": 300,
                "Draft": 150,
                "Grayscale": 300,
            }[profile]
            cmd += [
                "-r" + str(dpi),
                "-dLanguageLevel=3",
                "-dUseCropBox",
                "-dAutoRotatePages=/None",
            ]
            if profile == "Grayscale":
                cmd.append("-sColorConversionStrategy=Gray")
        if fmt.startswith("PDF/"):
            archive = fmt.startswith("PDF/A")
            cmd += [
                "-dPDFA=2" if archive else "-dPDFX=3",
                "-sColorConversionStrategy=" + ("RGB" if archive else "CMYK"),
                "-dPDFACompatibilityPolicy=1"
                if archive
                else "-dPDFXCompatibilityPolicy=1",
                str(file(a["definition"]).resolve()),
            ]
        run([*cmd, str(src)])
        return output(
            out.read_bytes(),
            out.name,
            "Conversion rewrites the file and may remove forms and signatures. This is an unvalidated candidate. Check fonts and output profiles before use.",
        )


def losses(d, kind):
    info = {
        "txt": "Plain text omits pictures, layout and formatting.",
        "docx": "Editable paragraphs can reflow. Complex positioning and fonts may change.",
        "xlsx": "Only detected tables and text rows are exported. Check cell boundaries.",
        "pptx": "The standard slide export uses page pictures. Use Design for editable text.",
        "rtf": "Formatting and complex drawings may be lost in rich text.",
        "html": "Page positioning and fonts may differ in a browser.",
        "imageformats": "Image files do not preserve searchable text or links.",
        "structured": "Books and text formats may reflow columns or omit drawings.",
        "design": "Only the selected headings and passages are included.",
        "tableexport": "Check table boundaries and row alignment before opening the spreadsheet.",
        "video": "Slides are rendered as still pictures. Embedded audio and video are omitted.",
    }
    parts = [info.get(kind, "This export does not retain all PDF features.")]
    if d.is_form_pdf:
        parts.append("Interactive fields and their validation will be lost.")
    if d.embfile_count():
        parts.append("Embedded attachments are omitted.")
    if d.get_sigflags() > 0:
        parts.append("PDF signatures do not carry over to the export.")
    if d.get_ocgs():
        parts.append("Layers cannot be toggled in the export.")
    if d.xref_get_key(d.pdf_catalog(), "StructTreeRoot")[0] != "null":
        parts.append("The source tag tree is omitted.")
    return " ".join(parts)
