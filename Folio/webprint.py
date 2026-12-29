# SPDX-License-Identifier: AGPL-3.0-or-later
"""Local document renderer. No WebView, external assets, scripting or stylesheet loading."""

import re, base64, io, html
from PIL import Image, ImageOps
from tasks import require, story, picture, f
from lxml import html as lh, etree as et


def image_data(src, inline, budget):
    if src[:4].lower() == "cid:":
        raw = inline.get(src[4:].strip().strip("<>"))
    elif (
        re.match(r"(?i)^data:image/(png|gif|jpeg|jpg|bmp|webp);base64,", src)
        and len(src) < 11_000_000
    ):
        raw = base64.b64decode(src.partition(",")[2], validate=True)
    else:
        return None
    if not raw or len(raw) > 8_000_000:
        return None
    with Image.open(
        io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP", "GIF", "BMP"]
    ) as im:
        if im.width * im.height > min(16_000_000, budget[0]) or min(im.size) < 2:
            return None
        budget[0] -= im.width * im.height
        im = ImageOps.exif_transpose(im)
        im.thumbnail((1350, 1540))
        clean = picture(
            im.convert(
                "RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB"
            )
        )
        return "data:image/png;base64," + base64.b64encode(clean).decode("ascii"), min(
            452, im.width * 0.75, 575 * im.width / im.height
        )


def fragment(text, markdown=False, inline=None, images=True):
    text = text.replace("\0", "").strip()
    if not text:
        return ""
    if markdown:
        from markdown_it import MarkdownIt

        text = (
            MarkdownIt("commonmark", {"html": False})
            .enable(["table", "strikethrough"])
            .render(text)
        )
    tree = lh.document_fromstring(
        text,
        parser=lh.HTMLParser(no_network=True, remove_comments=True, remove_pis=True),
    )
    body = tree.find("body")
    if body is None:
        return ""
    drop = set(
        "script style iframe object frame frameset link embed form base svg math title head noscript template canvas audio video source meta button textarea input select".split()
    )
    allow = set(
        "p b i strong em u ins s del h1 h2 h3 h4 h5 h6 ol ul li small blockquote table thead tbody tfoot tr th td caption span div hr br sup sub pre code dt dd dl mark kbd samp figure figcaption article section address img".split()
    )
    budget = [35_000_000]
    for node in list(body.iterdescendants()):
        if (
            node.tag in drop
            or "hidden" in node.attrib
            or re.search(
                r"(?i)(display\s*:\s*none|visibility\s*:\s*hidden)",
                node.get("style", ""),
            )
        ):
            node.drop_tree()
            continue
        if node.tag not in allow:
            node.drop_tag()
            continue
        attrs = dict(node.attrib)
        node.attrib.clear()
        if node.tag == "img":
            try:
                info = (
                    image_data(attrs.get("src", ""), inline or {}, budget)
                    if images
                    else None
                )
            except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
                info = None
            if info:
                node.set("src", info[0])
                node.set("style", "width:%.2fpt" % info[1])
            else:
                node.tag = "em"
                node.text = attrs.get("alt", "")[:240]
        if node.tag in ("th", "td"):
            for k in ("rowspan", "colspan"):
                value = attrs.get(k, "")
                if re.fullmatch("[1-9][0-9]?", value):
                    node.set(k, value)
    body.attrib.clear()
    body.tag = "div"
    return lh.tostring(body, encoding="unicode", method="html", with_tail=False)


def render(text, markdown=False, *, title="", paper="A4", images=True):
    content = fragment(text, markdown, images=images)
    require(
        content
        and ("<img " in content or lh.fromstring(content).text_content().strip()),
        "No printable text or supported embedded images were found.",
    )
    if title:
        content = "<h1>" + html.escape(title) + "</h1>" + content
    return story(
        content,
        "blockquote{border-left:2pt solid #859cb1;padding-left:10pt;color:#42586f}pre,code{background-color:#edf1f7;font-size:9pt}pre{white-space:pre-wrap;padding:8pt}th{background-color:#e4edf5} h1{font-size:20pt} h2{font-size:16pt}",
        size={"A4": (595, 842), "Letter": (612, 792), "Landscape": (842, 595)}[paper],
    )


def svg(raw):
    parser = et.XMLParser(
        no_network=True,
        resolve_entities=False,
        load_dtd=False,
        remove_comments=True,
        remove_pis=True,
    )
    root = et.fromstring(raw, parser)
    require(
        not root.getroottree().docinfo.doctype and et.QName(root).localname == "svg",
        "Use a self-contained SVG without a document type declaration.",
    )
    for node in list(root.iter()):
        if et.QName(node).localname in ("script", "foreignObject", "image", "style"):
            node.getparent().remove(node)
            continue
        for key, val in list(node.attrib.items()):
            k = et.QName(key).localname.lower()
            if (
                k.startswith("on")
                or k in ("base", "src")
                or (k == "href" and not val.strip().startswith("#"))
                or re.search(r"url\(\s*[^#\s]", val, re.I)
            ):
                del node.attrib[key]
    with f.open(stream=et.tostring(root), filetype="svg") as doc:
        return doc.convert_to_pdf()
