# SPDX-License-Identifier: AGPL-3.0-or-later
"""Static posters and embedded media. Inspection never starts a player or loads a URL."""

from tasks import (
    f,
    F,
    io,
    Path,
    file,
    rect,
    require,
    rows,
    archive,
    Image,
    ImageOps,
    pdf,
    hashlib,
    safe,
)
from structure import resolve, array, refnum
from pypdf import PdfReader


def new(d, value, raw=None):
    n = d.get_new_xref()
    d.update_object(n, value)
    if raw is not None:
        d.update_stream(n, raw)
    return n


def poster(d, box, mode, path):
    w, h = box.width, box.height
    if path:
        with Image.open(file(path), formats=["PNG", "JPEG", "WEBP"]) as src:
            require(src.width * src.height <= 24000000, "Use a smaller poster image.")
            im = ImageOps.exif_transpose(src).convert("RGB")
            im.thumbnail((1920, 1920))
            n = new(
                d,
                f"<< /Type /XObject /Subtype /Image /Width {im.width} /Height {im.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 >>",
                im.tobytes(),
            )
            scale = min(w / im.width, h / im.height)
            iw, ih = im.width * scale, im.height * scale
            data = f"q {iw} 0 0 {ih} {(w - iw) / 2} {(h - ih) / 2} cm /Preview Do Q"
            res = f"/XObject << /Preview {n} 0 R >>"
    else:
        res = "/Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> >>"
        fs = min(h * 0.22, w / 8, 24)
        x = (w - fs * len(mode) * 0.63) / 2
        data = f"q .11 .17 .24 rg 0 0 {w} {h} re f .23 .63 .91 rg 0 0 {w} 3 re f 1 1 1 rg BT /F1 {fs:.3f} Tf {x:.4f} {(h - fs * 0.67) / 2:.4f} Td ({mode}) Tj ET Q"
    return new(
        d,
        f"<< /Type /XObject /Subtype /Form /FormType 1 /BBox [0 0 {w} {h}] /Resources << {res} >> >>",
        data.encode("ascii"),
    )


def classify(path, raw):
    ext = path.suffix.casefold()
    if ext == ".u3d" and raw[:4] == b"U3D\0":
        return "3D", "U3D"
    if ext == ".prc" and raw.startswith(b"PRC"):
        return "3D", "PRC"
    if ext == ".mp4" and raw[4:8] == b"ftyp":
        return "Video", "video#2Fmp4"
    if ext == ".wav" and raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        return "Sound", "audio#2Fwav"
    if ext == ".mp3" and (
        raw.startswith(b"ID3") or len(raw) > 1 and raw[0] == 255 and raw[1] & 224 == 224
    ):
        return "Sound", "audio#2Fmpeg"
    raise ValueError(
        "Use a local MP4, WAV, MP3, U3D or PRC file in the matching format."
    )


def embed(d, a):
    p = d[a["i"]]
    box = rect(p, a)
    require(
        box and min(box.width, box.height) > 18,
        "Choose an area at least 18 points wide and high.",
    )
    path = file(a["path"])
    require(
        12 <= path.stat().st_size <= 128_000_000,
        "Choose a supported file no larger than 128 MB.",
    )
    raw = path.read_bytes()
    mode, typ = classify(path, raw)
    cover = poster(d, box, mode, a["poster"])
    # Have MuPDF append to either a direct or an indirect annotation array.
    placeholder = p.add_rect_annot(box)
    x = placeholder.xref
    frame = " ".join(f"{v:.6f}" for v in box * ~p.transformation_matrix)
    name = f.get_pdf_str(path.name)
    title = f.get_pdf_str(a["caption"].strip() or path.name)
    base = f"<< /Type /Annot /Subtype /{'3D' if mode == '3D' else 'RichMedia'} /Rect [{frame}] /P {p.xref} 0 R /F 4 /Contents {title} /AP << /N {cover} 0 R >> /FolioFile {name} "
    if mode == "3D":
        cameras = {
            "Front": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, -1],
            "Rear": [-1, 0, 0, 0, 1, 0, 0, 0, -1, 0, 0, 1],
            "Right": [0, 0, 1, 0, 1, 0, -1, 0, 0, 1, 0, 0],
            "Top": [1, 0, 0, 0, 0, 1, 0, -1, 0, 0, 1, 0],
        }
        refs = []
        for key in [a["view"]] + [k for k in cameras if k != a["view"]]:
            mat = " ".join(str(v) for v in cameras[key])
            view = new(
                d,
                f"<< /Type /3DView /XN ({key}) /IN ({key}) /MS /M /C2W [{mat}] /CO 1 >>",
            )
            refs.append(f"{view} 0 R")
        payload = new(
            d,
            f"<< /Type /3D /Subtype /{typ} /VA [{' '.join(refs)}] /DV {refs[0]} >>",
            raw,
        )
        base += f"/3DD {payload} 0 R /3DV {refs[0]} /3DA << /A /XA /D /PI /DIS /I >>"
    else:
        payload = new(
            d,
            f"<< /Type /EmbeddedFile /Subtype /{typ} /Params << /Size {len(raw)} >> >>",
            raw,
        )
        spec = new(
            d,
            f"<< /Type /Filespec /F {name} /UF {name} /EF << /F {payload} 0 R /UF {payload} 0 R >> >>",
        )
        config = new(
            d,
            f"<< /Type /RichMediaConfiguration /Subtype /{mode} /Instances [ << /Type /RichMediaInstance /Asset {spec} 0 R >> ] >>",
        )
        content = new(
            d,
            f"<< /Type /RichMediaContent /Assets << /Names [{name} {spec} 0 R] >> /Configurations [{config} 0 R] >>",
        )
        base += f"/RichMediaContent {content} 0 R /RichMediaSettings << /Activation << /Condition /XA /Configuration {config} 0 R >> /Deactivation << /Condition /PC >> >>"
    d.update_object(x, base + " >>")
    require(d.xref_stream(payload) == raw, "The media could not be preserved.")
    return pdf(
        d,
        "Embedded media.pdf",
        "Filer shows a static poster. Playback and interactive camera views depend on the receiving reader. Check compatibility before distribution.",
        copy=True,
    )


def entries(d, sel):
    reader = PdfReader(io.BytesIO(F.snap(d)), strict=False)
    for i in sel:
        p = d[i]
        for ref in array(reader.pages[i].get("/Annots")):
            an = resolve(ref)
            if not isinstance(an, dict):
                continue
            kind = str(an.get("/Subtype", "")).strip("/")
            if kind not in ("Movie", "Sound", "RichMedia", "3D", "Screen"):
                continue
            assets = []
            if kind == "3D":
                item = an.get("/3DD")
                if item and resolve(item).get("/Type") == "/3DRef":
                    item = resolve(item).get("/3DD")
                if item:
                    fmt = str(resolve(item).get("/Subtype", "/3D")).strip("/")
                    assets.append(
                        (
                            str(an.get("/FolioFile") or ("Model." + fmt.lower())),
                            refnum(item),
                        )
                    )
            elif kind == "RichMedia":
                parts = resolve(an.get("/RichMediaContent", {}))
                assets_dict = resolve(parts.get("/Assets", {}))
                names = resolve(assets_dict.get("/Names", []))
                for pos in range(0, len(names) - 1, 2):
                    spec = resolve(names[pos + 1])
                    ef = resolve(spec.get("/EF", {}))
                    assets.append(
                        (
                            str(spec.get("/UF") or names[pos]),
                            refnum(ef.get("/UF") or ef.get("/F")),
                        )
                    )
            box = list(
                f.Rect([float(v) for v in an["/Rect"]]) * p.transformation_matrix
            )
            for title, n in assets or [("External or unsupported media", 0)]:
                if not n or not d.xref_is_stream(n):
                    n = 0
                size = len(d.xref_stream_raw(n) or b"") if n else 0
                yield [i + 1, refnum(ref), kind, title, size, n, box]


def inspect(d, a):
    from tasks import ids

    data = list(entries(d, ids(d, a)))
    require(data, "No multimedia or 3D annotations in this selection.")
    if "records" not in a:
        return rows(
            "Page|Annotation|Type|Component|Stored bytes|Stream",
            data,
            "Export originals" if a["mode"] == "Export selected" else "",
            note="Only embedded streams are exportable. No player or external link is opened. Treat extracted files with care.",
            checked=False,
        )
    available = {(v[0], v[1], v[5]): v[3] for v in data if v[5]}

    def contents():
        for pg, ref, kind, name, size, n, box in a["records"]:
            key = pg, ref, n
            require(
                key in available, "Only supported embedded components can be exported."
            )
            yield safe(available[key]), d.xref_stream(n)

    return archive(contents(), "Media.zip")
