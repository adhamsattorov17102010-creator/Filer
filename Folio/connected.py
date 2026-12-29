# SPDX-License-Identifier: AGPL-3.0-or-later
"""Local extractive tools and explicit connections to storage providers."""

from tasks import *
from urllib.parse import urlsplit, quote
import secrets


def extracts(sources, query, count=7):
    import evidence

    return evidence.brief(evidence.rank(sources, query, count))


def pages(d, name):
    for i, p in enumerate(d):
        yield name, i + 1, p.get_text(sort=True)


@task(
    "askdocs",
    "Ask documents and summarize",
    "question;mode=Answer|Summary|Compare files;pages:Pages in current PDF;paths:Other PDFs (optional)=@files;passages=6;output=Read and listen|PDF notes",
    "Read the most relevant source sentences with page links. Use double quotes for a phrase. Leave the question blank for an extractive summary or compare several PDFs. All processing stays on this computer.",
    group="services",
)
def answer(d, a):
    import evidence

    return evidence.documents(d, a)


@task(
    "prompt",
    "Describe a change",
    "prompt:One instruction per line=~;pages;whole_word=no;match_case=no;clean_after_redaction:Clean document after redacting=yes",
    "Try “replace Hello with Hi on pages 1-3,5”, “highlight iron in green”, “make title bold”, “redact email addresses” or “rotate pages 2-4 left”. Quote terms to keep them literal. Review the matches before applying.",
    group="manuscript",
)
def prompt(d, a):
    import directions

    return directions.apply(d, a)


PALETTES = {
    "Ink": ("172C42", "DEF3EE", "006C65"),
    "Cobalt": ("122A67", "EBF1FF", "2052CA"),
    "Rose": ("3F1833", "FCEEF2", "AC335E"),
    "Paper": ("30271C", "FAF6EB", "8B480A"),
    "Indigo": ("201B40", "EFECFA", "5542B4"),
    "Slate": ("192F38", "EDF3F4", "135D70"),
}


@task(
    "design",
    "Design a presentation or handout",
    "pages;theme=Ink|Cobalt|Rose|Paper|Indigo|Slate|PowerPoint palette;palette:PowerPoint theme file=@file;open_design:Open saved deck in the default presentation editor=no;style=Presentation|Study cards|Handout|Illustrated presentation|Reading sheets|Landscape brief;title;author;points=4",
    "Edit headings and notes before export. Illustrated presentation, Reading sheets and Landscape brief include an image of each selected source page. The presentation text remains editable.",
    group="formats",
)
def design(d, a):
    if "records" not in a:
        content = []
        for i in ids(d, a):
            text = d[i].get_text(sort=True).strip().splitlines()
            text = [t.strip() for t in text if t.strip()]
            if text:
                content.append(
                    [
                        i + 1,
                        text[0][:84],
                        "\n".join(text[1 : 1 + max(1, min(7, a["points"]))])[:450],
                    ]
                )
            elif a["style"] in (
                "Illustrated presentation",
                "Reading sheets",
                "Landscape brief",
            ):
                content.append([i + 1, f"Page {i + 1}", ""])
        require(
            content,
            "No text found. Select an illustrated layout to include scanned pages.",
        )
        return rows(
            "Page|Heading|Body",
            content,
            "Build design",
            editable=[1, 2],
            keepFiltered=True,
            note="Check the pages to include. Double-click headings and notes to edit them. Illustrated templates include the full visible page.",
        )

    if a["theme"] == "PowerPoint palette":
        from showcase import palette

        ink, bg, accent = palette(a["palette"])
    else:
        ink, bg, accent = PALETTES[a["theme"]]
    title = a["title"] or Path(a["name"]).stem
    if a["style"] in ("Reading sheets", "Landscape brief"):
        import showcase

        return showcase.pages(d, a, title, ink, bg, accent)
    illustrated = a["style"] == "Illustrated presentation"
    if a["style"] != "Presentation" and not illustrated:
        cards = a["style"] == "Study cards"
        top = "<h1>" + plain(title) + "</h1>" + plain(a["author"])
        parts = [
            f"<div><h4>PAGE {n}</h4><h2>"
            + plain(t)
            + "</h2><p>"
            + plain(s)
            + "</p></div>"
            for n, t, s in a["records"]
        ]
        css = f"body{{color:#{ink}}}h1,h2,h4{{color:#{accent}}}div{{padding:18pt;background-color:#{bg};margin:14pt 0;page-break-inside:avoid}}"
        return pdf(
            story(top + "".join(parts), css, (425, 595) if cards else (595, 842), 26),
            "Notes.pdf",
            copy=True,
        )
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_AUTO_SIZE

    deck = Presentation()
    deck.core_properties.title = title
    deck.core_properties.author = a["author"]
    deck.slide_width = Inches(13.333)
    deck.slide_height = Inches(7.5)

    def box(x, y, w, h, text, color, points, bold=False):
        t = slide.shapes.add_textbox(*[Inches(t) for t in (x, y, w, h)]).text_frame
        t.word_wrap = True
        t.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
        t.text = text
        for p in t.paragraphs:
            p.space_after = Pt(10)
            p.font.name = "Aptos"
            p.font.size = Pt(points)
            p.font.bold = bold
            p.font.color.rgb = RGBColor.from_string(color)

    for i, (n, h, body) in enumerate([[0, title, a["author"]], *a["records"]]):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string(bg if n else ink)
        bar = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0.88), Inches(0.78), Inches(0.73), Inches(0.09)
        )
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor.from_string(accent if n else bg)
        bar.line.fill.background()
        if n and illustrated:
            import showcase

            img = pixels(d[n - 1], 135)
            frame = showcase.fit(img.size, (7.45, 0.48, 12.88, 6.99))
            card = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE,
                Inches(7.30),
                Inches(0.33),
                Inches(5.73),
                Inches(6.81),
            )
            card.fill.solid()
            card.fill.fore_color.rgb = RGBColor.from_string("FFFFFF")
            card.line.fill.background()
            slide.shapes.add_picture(
                io.BytesIO(picture(img)),
                Inches(frame.x0),
                Inches(frame.y0),
                Inches(frame.width),
                Inches(frame.height),
            )
            box(0.78, 1.09, 6.12, 1.55, h, ink, 30, True)
            box(0.80, 2.73, 6.09, 3.7, body, ink, 18)
            source = a["name"] + "    /    p. " + str(n)
            box(0.8, 6.70, 6.09, 0.42, source, accent, 11, True)
            slide.notes_slide.notes_text_frame.text = body + "\n\n" + source
            continue
        box(0.80, 1.13, 11.8, 1.6, h, ink if n else bg, 34 if n else 44, True)
        box(0.83, 2.92, 11.4, 3.6, body, ink if n else bg, 22)
        if n:
            box(
                0.83,
                6.82,
                11.5,
                0.45,
                a["name"] + "    /    p. " + str(n),
                accent,
                12,
                True,
            )
    b = io.BytesIO()
    deck.save(b)
    meta, content = output(
        b.getvalue(),
        safe(title) + ".pptx",
        "The deck includes full-page images. Check every visible detail before sharing."
        if illustrated
        else "",
    )
    meta["editDeck"] = bool(a.get("open_design"))
    return meta, content


def https(url):
    u = urlsplit(url)
    require(
        u.scheme == "https"
        and u.hostname
        and not u.username
        and not u.password
        and not u.fragment,
        "Enter an HTTPS address without embedded credentials.",
    )
    return url


def fetch(method, url, token="", data=None, ctype=None):
    import requests

    import governance
    governance.check("network",address=url)
    h = {}
    if token:
        h["Authorization"] = "Bearer " + token
    if ctype:
        h["Content-Type"] = ctype
    try:
        with requests.Session() as s:
            s.trust_env = False
            r = s.request(
                method,
                https(url),
                headers=h,
                data=data,
                timeout=(8, 65),
                allow_redirects=False,
                stream=True,
            )
            if (
                r.status_code == 302
                and method == "GET"
                and url.startswith("https://graph.microsoft.com/")
            ):
                return fetch("GET", https(r.headers["Location"]))
            require(
                r.status_code in (200, 201, 204),
                "Provider returned HTTP "
                + str(r.status_code)
                + ". Check folder permissions and access token.",
            )
            out = bytearray()
            for block in r.iter_content(65536):
                out.extend(block)
                require(len(out) <= 268435456, "File too large for this connection.")
            return bytes(out)
    except requests.RequestException:
        raise ValueError(
            "Storage provider unavailable. Check the network and retry."
        ) from None


providers = "provider=Google Drive|OneDrive;folder_id:Optional folder ID;token:Temporary OAuth access token;client_id:Desktop client ID;secret:Google desktop client secret"


@task(
    "cloud",
    "Browse cloud PDFs",
    providers,
    "Use a temporary token or your registered desktop client ID for browser sign-in. Select one folder or PDF. No tokens are saved.",
    group="services",
    needs=False,
)
def cloud(d, a):
    token = a["token"].strip()
    require(token, "Provide an OAuth access token.")
    g = a["provider"] == "Google Drive"
    parent = a["folder_id"].strip() or "root"
    require(re.fullmatch(r"[\w.!-]+", parent), "Invalid folder ID.")
    api = (
        "https://www.googleapis.com/drive/v3/files"
        if g
        else "https://graph.microsoft.com/v1.0/me/drive"
    )
    trail = a.get("_trail", [])
    if "records" in a:
        require(len(a["records"]) == 1, "Select one folder or PDF.")
        item = a["records"][0]
        n, _, _, id = item[:4]
        if len(item) > 4 and item[4] in ("folder", "parent"):
            if item[4] == "parent":
                require(trail, "No parent folder.")
                parent, _ = trail[-1]
                trail = trail[:-1]
            else:
                require(
                    len(trail) < 64 and re.fullmatch(r"[\w.!-]+", id),
                    "Invalid folder ID.",
                )
                trail = [*trail, [parent, n]]
                parent = id
        else:
            require(
                re.fullmatch(r"[\w.!-]+", id) and id not in (".", ".."),
                "Invalid document ID.",
            )
            data = fetch(
                "GET",
                api + ("/" + id + "?alt=media" if g else "/items/" + id + "/content"),
                token,
            )
            require(
                data.startswith(b"%PDF"), "The selected file did not contain PDF data."
            )
            return pdf(F.read(data), safe(n), copy=True)
    if g:
        qs = quote(
            f"'{parent}' in parents and (mimeType='application/pdf' or mimeType='application/vnd.google-apps.folder') and trashed=false",
            safe="",
        )
        url = (
            api
            + "?fields=nextPageToken,files(id,name,size,modifiedTime,mimeType)&pageSize=200&q="
            + qs
        )
    else:
        url = (
            api
            + ("/root" if parent == "root" else "/items/" + parent)
            + "/children?$top=200&$select=id,name,size,lastModifiedDateTime,folder"
        )
    first = url
    result = []
    visited = set()
    for part in range(50):
        require(url not in visited, "The provider repeated the same page.")
        visited.add(url)
        batch = json.loads(fetch("GET", url, token))
        for item in batch["files" if g else "value"]:
            directory = (
                item.get("mimeType") == "application/vnd.google-apps.folder"
                if g
                else "folder" in item
            )
            if directory or item["name"].lower().endswith(".pdf"):
                result.append(
                    [
                        item["name"],
                        "Folder" if directory else item.get("size", ""),
                        item.get("modifiedTime", item.get("lastModifiedDateTime", "")),
                        item["id"],
                        "folder" if directory else "pdf",
                    ]
                )
        if g:
            more = batch.get("nextPageToken")
            if not more:
                break
            url = first + "&pageToken=" + quote(more, safe="")
        else:
            url = batch.get("@odata.nextLink")
            if not url:
                break
            require(
                url.startswith(api + "/") and "\\" not in url,
                "Unexpected folder pagination address.",
            )
    result.sort(key=lambda row: (row[4] != "folder", row[0].casefold()))
    if trail:
        result.insert(0, ["..", "Parent folder", "", trail[-1][0], "parent"])
    note = (
        " / ".join([a["provider"], *[folder[1] for folder in trail]])
        + "\nFolder ID   "
        + parent
    )
    if len(visited) == 50:
        note += "\nShowing the first 50 result pages."
    return rows(
        "Document|Size|Modified",
        result,
        "Open selection",
        checked=False,
        again={"_trail": trail, "folder_id": parent},
        note=note,
    )


@task(
    "upload",
    "Upload a new cloud copy",
    providers
    + ";filename;confirm:Send this entire PDF including any metadata and attachments=no",
    "An unencrypted copy will be sent to your selected provider. A random suffix is added to avoid overwriting prior files. Use a temporary token or a registered desktop client ID for browser sign-in.",
    group="services",
)
def upload(d, a):
    token = a["token"].strip()
    require(
        token and a["confirm"],
        "Confirm the transfer and provide an OAuth access token.",
    )
    parent = a["folder_id"].strip() or "root"
    require(re.fullmatch(r"[\w.!-]+", parent), "Invalid folder ID.")
    raw = F.snap(d)
    name = (
        safe(Path(a["filename"] or a["name"]).stem)[:70]
        + "-"
        + secrets.token_hex(8)
        + ".pdf"
    )
    if a["provider"] == "Google Drive":
        boundary = secrets.token_hex(24)
        part = json.dumps(dict(name=name, parents=[parent])).encode()
        body = (
            b"--"
            + boundary.encode()
            + b"\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
            + part
            + b"\r\n--"
            + boundary.encode()
            + b"\r\nContent-Type: application/pdf\r\n\r\n"
            + raw
            + b"\r\n--"
            + boundary.encode()
            + b"--\r\n"
        )
        fetch(
            "POST",
            "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart",
            token,
            body,
            "multipart/related; boundary=" + boundary,
        )
    else:
        url = (
            "https://graph.microsoft.com/v1.0/me/drive"
            + ("/root" if parent == "root" else "/items/" + parent)
            + ":/"
            + quote(name, safe="")
            + ":/content?@microsoft.graph.conflictBehavior=fail"
        )
        fetch("PUT", url, token, raw, "application/pdf")
    return report("Uploaded " + name)
