# SPDX-License-Identifier: AGPL-3.0-or-later
"""Source-led layouts for editable presentations and reading sheets."""

from tasks import f, pixels, picture, place, pdf, require, rgb


def fit(src, frame):
    r = f.Rect(frame)
    w, h = src
    s = min(r.width / w, r.height / h)
    x = (r.x0 + r.x1 - w * s) / 2
    y = (r.y0 + r.y1 - h * s) / 2
    return f.Rect(x, y, x + w * s, y + h * s)


def pages(d, a, title, ink, bg, accent):
    colors = ["#" + v for v in (ink, bg, accent)]
    name = colors[0]
    out = f.open()
    toc = []
    for j, (n, heading, body) in enumerate(a["records"], 1):
        require(1 <= n <= len(d), "Review selected pages.")
        img = pixels(d[n - 1], 140)
        wide = a["style"] == "Landscape brief"
        w, h = (842, 595) if wide else (595, 842)
        page = out.new_page(width=w, height=h)
        page.draw_rect(page.rect, color=None, fill=rgb(colors[1]))
        page.draw_rect((0, 0, 8, h), color=None, fill=rgb(colors[2]))
        place(
            page, (32, 23, w - 125, 42), title[:112], 10, name, extra="font-weight:700"
        )
        place(
            page,
            (w - 125, 23, w - 34, 42),
            f"{j:02}   /   {len(a['records']):02}",
            10,
            name,
            "right",
        )
        page.draw_line((32, 52), (w - 32, 52), color=rgb(name), width=0.5)
        if wide:
            frame = (462, 77, 807, 521)
            text = (37, 206, 420, 506)
            hero = (37, 87, 425, 191)
        else:
            hero = (33, 68, 558, 145)
            frame = (35, 158, 560, 574)
            text = (35, 600, 556, 764)
        place(page, hero, heading, 28 if wide else 23, name, extra="font-weight:700")
        page.draw_rect(frame, color=None, fill=(1, 1, 1))
        page.insert_image(
            fit(img.size, f.Rect(frame) + (9, 9, -9, -9)), stream=picture(img)
        )
        if body:
            place(page, text, body, 14, name, extra="line-height:1.35")
        src = a["name"] + "   ·   p. " + str(n)
        place(page, (34, h - 45, w - 155, h - 22), src, 10, colors[2])
        place(page, (w - 152, h - 45, w - 32, h - 22), a["author"], 10, name, "right")
        toc.append([1, heading or f"Page {n}", j])
    require(toc, "Select a page.")
    out.set_toc(toc)
    out.set_metadata(dict(title=title, author=a["author"]))
    return pdf(
        out,
        "Reading sheets.pdf",
        "Each source page is embedded as a picture. Review its visible content and your notes before sharing.",
        copy=True,
    )


def palette(path):
    """Read only the colors in a local PowerPoint theme. No macros or slide content."""
    import re, zipfile
    from xml.etree import ElementTree as ET
    from tasks import require, file

    p = file(path)
    require(
        p.stat().st_size < 128 * 1024**2
        and p.suffix.lower() in (".pptx", ".potx", ".thmx"),
        "Choose a PowerPoint file or theme smaller than 128 MB.",
    )
    with zipfile.ZipFile(p) as z:
        pattern = r"(?:ppt/)?theme/theme1.xml|theme/theme/theme1.xml"
        name = next((v for v in z.namelist() if re.fullmatch(pattern, v)), None)
        require(
            name and z.getinfo(name).file_size <= 2 * 1024**2,
            "Missing or oversized theme.",
        )
        xml = z.read(name).decode("utf-8-sig")
    require("<!DOCTYPE" not in xml and "<!ENTITY" not in xml, "Unsupported theme data.")
    scheme = ET.fromstring(xml).find(".//{*}clrScheme")
    require(scheme is not None, "This file has no color scheme.")

    def color(slot):
        c = scheme.find("{*}" + slot + "/" + "*")
        require(c is not None, "Incomplete theme palette.")
        value = c.get("lastClr", c.get("val", ""))
        require(re.fullmatch("[A-Fa-f0-9]{6}", value), "Use a theme with RGB colors.")
        return value.upper()

    return color("dk1"), color("lt1"), color("accent1")
