# SPDX-License-Identifier: AGPL-3.0-or-later
"""Package portable EPUB 3, FictionBook and comic exports from selected pages."""

import base64, datetime, html, io, re, sys, uuid, zipfile
from tasks import f, require, pixels, picture, output, archive


def esc(text):
    return html.escape(
        re.sub(r"[\0-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(text))
    )


def title_map(doc):
    titles = {}
    for _, title, i in doc.get_toc():
        if title.strip():
            titles.setdefault(i - 1, title.strip())
    return titles


def elements(p, dpi, fixed):
    blocks = (
        []
        if fixed
        else [b for b in p.get_text("blocks", sort=True) if b[6] == 0 and b[4].strip()]
    )
    if not blocks:
        yield "image", pixels(p, dpi)
        return
    items = [(b[1], b[0], "text", b[4]) for b in blocks]
    seen = set()
    for image in p.get_image_info():
        r = (f.Rect(image["bbox"]) * p.rotation_matrix) & p.rect
        key = tuple(r.irect)
        if (
            r.width < 10
            or r.height < 10
            or r.get_area() > 0.90 * p.rect.get_area()
            or key in seen
        ):
            continue
        seen.add(key)
        original = r * p.derotation_matrix
        items.append((original.y0, original.x0, "image", r))
    for y, x, kind, value in sorted(items, key=lambda row: row[:2]):
        if kind == "image":
            yield kind, pixels(p, dpi, value, False)
        else:
            for paragraph in re.split(r"\n\s*\n", value):
                text = " ".join(paragraph.split())
                if text:
                    yield kind, text


def toc_label(i, titles):
    return esc(titles.get(i, f"Page {i + 1}"))


def epub(doc, sel, title, author, lang, dpi, fixed):
    result = io.BytesIO()
    titles = title_map(doc)
    lang = esc(lang)
    root = f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{lang}" xml:lang="{lang}">'
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0" encoding="UTF-8"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        )
        manifest = [
            '<item id="nav" properties="nav" href="nav.xhtml" media-type="application/xhtml+xml"/>'
        ]
        spine = []
        nav = []
        for n, i in enumerate(sel, 1):
            print(
                "@progress Packaging page",
                n,
                "of",
                len(sel),
                file=sys.stderr,
                flush=True,
            )
            label = toc_label(i, titles)
            page = f"p{n:06}"
            manifest.append(
                f'<item id="{page}" href="{page}.xhtml" media-type="application/xhtml+xml"/>'
            )
            spine.append(f'<itemref idref="{page}"/>')
            nav.append(f'<li><a href="{page}.xhtml">{label}</a></li>')
            head = f"<head><title>{label}</title>"
            body = []
            for j, (kind, val) in enumerate(elements(doc[i], dpi, fixed), 1):
                if kind == "text":
                    body.append("<p>" + esc(val) + "</p>")
                    continue
                img = f"img{n}_{j}"
                z.writestr(img + ".png", picture(val), compress_type=zipfile.ZIP_STORED)
                manifest.append(
                    f'<item id="{img}" href="{img}.png" media-type="image/png"/>'
                )
                if fixed:
                    head += f'<meta name="viewport" content="width={val.width}, height={val.height}"/><style>html,body{{padding:0;margin:0}}img{{display:block;width:100%;height:auto}}</style>'
                body.append(
                    f'<div><img alt="{label}" style="max-width:100%;" src="{img}.png"/></div>'
                )
            z.writestr(
                page + ".xhtml",
                root + head + "</head><body>" + "".join(body) + "</body></html>",
            )
        z.writestr(
            "nav.xhtml",
            root
            + '<head><title>Contents</title></head><body><nav epub:type="toc"><h1>Contents</h1><ol>'
            + "".join(nav)
            + "</ol></nav></body></html>",
        )
        modified = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        package = '<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        package += f'<dc:identifier id="uid">urn:uuid:{uuid.uuid4()}</dc:identifier><dc:title>{esc(title)}</dc:title><dc:language>{lang}</dc:language><meta property="dcterms:modified">{modified}</meta>'
        if author:
            package += f"<dc:creator>{esc(author)}</dc:creator>"
        if fixed:
            package += '<meta property="rendition:layout">pre-paginated</meta><meta property="rendition:spread">none</meta>'
        z.writestr(
            "book.opf",
            package
            + "</metadata><manifest>"
            + "".join(manifest)
            + "</manifest><spine>"
            + "".join(spine)
            + "</spine></package>",
        )
    return result.getvalue()


def fictionbook(doc, sel, title, author, lang, dpi):
    titles = title_map(doc)
    chunks = [
        '<?xml version="1.0" encoding="UTF-8"?><FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0" xmlns:l="http://www.w3.org/1999/xlink"><description><title-info><genre>other</genre>'
    ]
    chunks.append(
        f"<author><nickname>{esc(author or 'Unknown')}</nickname></author><book-title>{esc(title)}</book-title><lang>{esc(lang)}</lang></title-info>"
    )
    chunks.append(
        f"<document-info><author><nickname>Filer</nickname></author><date>{datetime.date.today()}</date><id>{uuid.uuid4()}</id><version>1.0</version></document-info></description><body><title><p>{esc(title)}</p></title>"
    )
    pictures = []
    for n, i in enumerate(sel, 1):
        print(
            "@progress Writing section", n, "of", len(sel), file=sys.stderr, flush=True
        )
        chunks.append(
            f'<section id="page{n}"><title><p>{toc_label(i, titles)}</p></title>'
        )
        for kind, val in elements(doc[i], dpi, False):
            if kind == "text":
                chunks.append("<p>" + esc(val) + "</p>")
            else:
                image = "img" + str(len(pictures) + 1)
                chunks.append(f'<p><image l:href="#{image}"/></p>')
                pictures.append(
                    f'<binary id="{image}" content-type="image/png">'
                    + base64.b64encode(picture(val)).decode("ascii")
                    + "</binary>"
                )
        chunks.append("</section>")
    return ("".join(chunks) + "</body>" + "".join(pictures) + "</FictionBook>").encode(
        "utf8"
    )


def convert(d, sel, a):
    fmt = a["format"]
    dpi = int(a.get("resolution", 144))
    require(72 <= dpi <= 300, "Choose 72 to 300 DPI.")
    if fmt == "CBZ":

        def frames():
            for n, i in enumerate(sel, 1):
                print(
                    "@progress Rendering frame",
                    n,
                    "of",
                    len(sel),
                    file=sys.stderr,
                    flush=True,
                )
                yield f"{n:06}.png", picture(pixels(d[i], dpi))

        return archive(frames(), "Book.cbz")
    lang = (a.get("language") or "en").strip()
    require(
        re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z\d]{1,8})*", lang),
        "Use a language code such as en, uz or ru.",
    )
    args = (
        d,
        sel,
        a.get("title", "").strip() or d.metadata.get("title") or "Filer book",
        a.get("author", "").strip() or d.metadata.get("author") or "",
        lang,
        dpi,
    )
    fixed = fmt == "Fixed EPUB"
    if fmt == "FB2":
        raw = fictionbook(*args)
    else:
        raw = epub(*args, fixed)
    return output(
        raw,
        "Book.fb2" if fmt == "FB2" else "Book.epub",
        "Fixed pages preserve the appearance as images. Text selection and resizing are unavailable. Continue?"
        if fixed
        else "Text is reflowed, with illustrations and a page image for scanned pages. Complex layouts may change. Choose Fixed EPUB for the printed layout. Continue?",
    )
