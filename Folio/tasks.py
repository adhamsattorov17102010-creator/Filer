# SPDX-License-Identifier: AGPL-3.0-or-later
"""Filer document operations. Workers operate on a private copy, never the original."""

import os, sys, io, json, zipfile, re, html, base64, math, datetime, hashlib, subprocess, tempfile, shutil
from pathlib import Path
from collections import Counter, defaultdict
import folio as F
from folio import f, require
from PIL import Image, ImageOps, ImageFilter, ImageEnhance

CAT = {}


def task(key, title, fields="", help="", group="", needs=True):
    def wrap(fn):
        CAT[key] = dict(
            key=key,
            title=title,
            fields=fields,
            help=help,
            group=group or fn.__module__,
            needs=needs,
            fn=fn,
        )
        return fn

    return wrap


def ui(key, title, group, fn, needs=True, help=""):
    CAT[key] = dict(
        key=key, title=title, group=group, ui=fn, needs=needs, help=help, fields=""
    )


def load():
    import assemble, inspectpdf, manuscript, review, formsplus, scanplus, formats, press, flows, connected, teamrecord


def safe(name):
    name = (
        re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", str(name)).strip(" .")[:110] or "Document"
    )
    return (
        "_" + name
        if re.match(r"(?i)^(aux|prn|nul|con|com\d|lpt\d)(\.|$)", name)
        else name
    )


def unique(folder, name):
    p = Path(folder) / safe(name)
    for n in range(1, 10000):
        item = p if n == 1 else p.with_name(p.stem + " (" + str(n) + ")" + p.suffix)
        if not item.exists():
            return item
    raise ValueError("Choose a different output folder.")


def file(path):
    p = Path(path)
    require(p.is_file(), "Choose an existing input file.")
    return p


def folder(path):
    require(path and Path(path).is_dir(), "Choose a folder.")
    return Path(path)


def clean(d):
    return d.tobytes(garbage=4, deflate=True)


def reply(kind, data=b"", **meta):
    return dict(kind=kind, **meta), data


def report(text, title="Results"):
    return reply("report", str(text).encode("utf8"), title=title)


def output(data, name, note=""):
    return reply("file", data, name=safe(name), note=note)


def pdf(doc, name="Result.pdf", note="", copy=False, **kw):
    return reply(
        "pdf",
        clean(doc) if hasattr(doc, "tobytes") else doc,
        name=name,
        note=note,
        copy=copy,
        **kw,
    )


def rows(headers, values, action="", note="", editable=(), checked=True, **more):
    return reply(
        "rows",
        json.dumps(values, ensure_ascii=False, default=str).encode(),
        headers=headers.split("|"),
        action=action,
        note=note,
        editable=editable,
        checked=checked,
        **more,
    )


def archive(pairs, name="Files.zip"):
    buf = io.BytesIO()
    seen = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in pairs:
            n = base = safe(n)
            serial = 1
            while n.casefold() in seen:
                serial += 1
                n = str(serial) + "-" + base
            seen.add(n.casefold())
            z.writestr(n, data)
    require(seen, "No matching items were found.")
    return output(buf.getvalue(), name)


def ids(d, a):
    return F.pages(a.get("pages", ""), len(d))


def rect(p, a, full=False):
    v = a.get("area")
    if not v:
        return f.Rect(p.rect * p.derotation_matrix) if full else None
    r = f.Rect(v) & p.rect
    require(not r.is_empty, "Select an area on the page.")
    return r * p.derotation_matrix


def rgb(s):
    from PIL.ImageColor import getrgb

    return tuple(c / 255 for c in getrgb(s)[:3])


def pixels(p, dpi=144, clip=None, annots=True):
    scale = min(
        dpi / 72,
        5200 / max(p.rect.width, p.rect.height),
        math.sqrt(16000000 / (p.rect.width * p.rect.height)),
    )
    x = p.get_pixmap(
        matrix=f.Matrix(scale, scale),
        colorspace=f.csRGB,
        clip=clip,
        alpha=False,
        annots=annots,
    )
    return Image.frombytes("RGB", (x.width, x.height), x.samples)


def picture(im, fmt="PNG", **kw):
    out = io.BytesIO()
    im.save(out, fmt, **kw)
    return out.getvalue()


def imagepage(doc, im, w=None, h=None):
    page = doc.new_page(width=w or im.width * 0.48, height=h or im.height * 0.48)
    page.insert_image(page.rect, stream=picture(im))
    return page


def story(markup, css="", size=(595, 842), margin=44):
    doc = f.Story(
        html=markup,
        user_css="body{font-size:11pt;font-family:sans-serif;color:#192b47;line-height:1.4} h1,h2{color:#285f87} table{border-collapse:collapse}td,th{padding:4px;border:1px solid #abb7c5}"
        + css,
    )
    data = io.BytesIO()
    writer = f.DocumentWriter(data)
    for n in range(2000):
        dev = writer.begin_page(f.Rect(0, 0, *size))
        more, box = doc.place(
            f.Rect(margin, margin, size[0] - margin, size[1] - margin)
        )
        doc.draw(dev)
        writer.end_page()
        if not more:
            break
    else:
        raise ValueError("Content is too large or cannot fit a page.")
    writer.close()
    return data.getvalue()


def plain(s):
    return html.escape(str(s)).replace("\n", "<br>")


def snippet(d, selection):
    from pagework import assemble

    q = f.open()
    for idx in selection:
        q.insert_pdf(d, from_page=idx, to_page=idx)
    require(len(q), "Select at least one page.")
    return q


def place(p, r, text, size=11, color="#152849", align="left", extra=""):
    if not text:
        return
    css = f"body{{color:{color};font-family:sans-serif;font-size:{size}pt;line-height:1.12;text-align:{align};{extra}}} p{{margin:0}}"
    res = p.insert_htmlbox(r, plain(text), css=css)
    require(res[0] >= 0, "The text does not fit this region.")


def matchwords(p, pat):
    for block in p.get_text("dict", flags=f.TEXTFLAGS_DICT & ~f.TEXT_PRESERVE_IMAGES)[
        "blocks"
    ]:
        for ln in block.get("lines", []):
            spans = ln["spans"]
            s = "".join(t["text"] for t in spans)
            if not s.strip():
                continue
            for m in pat.finditer(s):
                if m.end() == m.start():
                    continue
                yield s, m.group(), ln


def textlines(p):
    return [
        line
        for b in p.get_text("dict", flags=f.TEXTFLAGS_DICT & ~f.TEXT_PRESERVE_IMAGES)[
            "blocks"
        ]
        for line in b.get("lines", ())
    ]


def rmtext(p, boxes):
    require(
        not any(an.type[0] == f.PDF_ANNOT_REDACT for an in p.annots()),
        "Resolve pending redactions on this page first.",
    )
    for r in boxes:
        p.add_redact_annot(r, fill=False)
    if boxes:
        p.apply_redactions(images=0, graphics=0)


def process(key, a, data):
    import governance

    governance.outbound(key, a)
    load()
    spec = CAT[key]
    if spec["needs"]:
        require(data, "Open a document first.")
    d = F.read(data, a.get("unlock", "")) if data else None
    if d is not None:
        a.setdefault("i", 0)
        require(0 <= int(a["i"]) < len(d), "Choose an existing page.")
    out = spec["fn"](d, a)
    return out if out is not None else pdf(d)


def main():
    out = sys.stdout.buffer
    sys.stdout = sys.stderr
    header = json.loads(sys.stdin.buffer.readline())
    if header["key"] == "_printlist":
        import governance, automation

        governance.check("watch")
        meta, body = automation.printed(header["args"])
    elif header["key"] == "_access":
        import accesscloud

        meta, body = (
            {"kind": "token"},
            accesscloud.exchange(header["args"]).encode("ascii"),
        )
    elif header["key"] == "restricted":
        import shield
        import governance

        governance.check("restricted")
        load()
        a = header["args"]
        path = file(a["path"])
        require(
            path.stat().st_size <= 256 * 1024**2,
            "Use a PDF smaller than 256 MB for restricted viewing.",
        )
        with path.open("rb") as src:
            raw = src.read(256 * 1024**2 + 1)
        a["_restriction"] = shield.enter()
        a["_buffer"] = raw
        meta, body = process("restricted", a, b"")
    elif header["key"] == "_scanbatch":
        import scanio

        def chunks():
            for length in header["args"]["lengths"]:
                require(0 < length <= 512 * 1024**2, "Use smaller scans.")
                data = sys.stdin.buffer.read(length)
                require(len(data) == length, "Interrupted capture.")
                yield data

        body = scanio.combine(
            chunks(),
            lambda i: print("@progress Preparing scan", i, file=sys.stderr, flush=True),
        )
        meta = {"kind": "pdf"}
    elif header["key"] == "_scanpage":
        import scanio

        body, count = scanio.convert(
            sys.stdin.buffer.read(), header["args"].get("path")
        )
        meta = {"kind": "pdf", "count": count}
    else:
        meta, body = process(header["key"], header["args"], sys.stdin.buffer.read())
    out.write(json.dumps(meta, default=str).encode() + b"\n" + body)
    out.flush()


if __name__ == "__main__":
    sys.modules["tasks"] = sys.modules[__name__]
    try:
        main()
    except Exception as err:
        print(str(err) or type(err).__name__, file=sys.stderr)
        sys.exit(2)
