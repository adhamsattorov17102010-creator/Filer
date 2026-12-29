# SPDX-License-Identifier: AGPL-3.0-or-later
"""Filer recipes are data. Only the operations below can be run."""

from tasks import *
import time
from recognize import recognize

ACTIONS = {
    "ocr": "Recognize image-only pages. Optional language such as eng+rus",
    "transcript": "Include the current text in a UTF-8 sidecar",
    "number": "Add a page number in the footer",
    "bates": "Number across files. Optional prefix",
    "rotate": "Rotate each page by 90, 180 or 270 degrees",
    "clean": "Remove embedded files, scripts, metadata, comments and form values",
    "grayscale": "Render a grayscale image copy. Optional DPI (72–300)",
    "compress": "Rewrite and deflate streams",
    "keep": "Select pages in print syntax such as 1-3,5",
    "title": "Set the document title",
}
PRESETS = {
    "Searchable archive": "ocr\ntranscript\ncompress",
    "Number a case": "bates CASE-\ncompress",
    "Share a clean copy": "clean\ncompress",
    "Create PDFs": "compress",
    "Custom": "",
}


def steps(text):
    ops = []
    for line in text.splitlines():
        if not line.strip():
            continue
        op, _, arg = line.strip().partition(" ")
        op = op.lower()
        require(
            op in ACTIONS,
            "Unknown operation " + op + ". Choose from " + ", ".join(ACTIONS),
        )
        if op == "rotate":
            require(
                arg in ("90", "180", "270"), "Use rotate 90, rotate 180 or rotate 270."
            )
        if op == "grayscale" and arg:
            require(72 <= int(arg) <= 300, "Grayscale supports 72 to 300 dpi.")
        if op == "keep":
            require(arg, "Add a page selection after keep.")
        ops.append((op, arg.strip()))
    require(0 < len(ops) <= 32, "Choose 1–32 steps.")
    return ops


def textof(d):
    return "\n\n\f\n\n".join(p.get_text(sort=True).strip() for p in d).encode("utf8")


def progress(t):
    print("@progress " + t, file=sys.stderr, flush=True)


def recognize_all(d, lang="eng", dpi=220, sel="", title=""):
    def note(k, **kw):
        if k == "page":
            progress(title + "  ·  OCR page " + str(kw["page"]) + " of " + str(len(d)))

    return recognize(d, dict(language=lang, dpi=dpi, range=sel), note)


@task(
    "ocrtext",
    "Searchable PDF with transcript",
    "pages;language=eng;dpi=220",
    "Choose the pages to recognize. Existing text is preserved. Includes a UTF-8 transcript of the whole document in the ZIP archive.",
    group="scanplus",
)
def ocrtext(d, a):
    recognize_all(d, a["language"], a["dpi"], a["pages"])
    return archive(
        [("Searchable.pdf", clean(d)), ("Transcript.txt", textof(d))], "Recognized.zip"
    )


def transform(d, sequence, opts, index=1, title=""):
    side = None
    for step,(op,arg) in enumerate(sequence,1):
        try:
            if op == "ocr":
                recognize_all(
                    d, arg or opts.get("language", "eng"), opts.get("dpi", 220), title=title
                )
            if op == "transcript":
                side = textof(d)
            if op == "title":
                d.set_metadata({**d.metadata, "title": arg})
            if op == "keep":
                d.select(F.pages(arg, len(d)))
            if op == "rotate":
                for p in d:
                    p.set_rotation((p.rotation + int(arg)) % 360)
            if op == "clean":
                from inspectpdf import sanitize
    
                sanitize(
                    d,
                    dict(
                        attachments=True,
                        hidden_text=True,
                        scripts=True,
                        metadata=True,
                        links=True,
                        clear_forms=True,
                        annotations=True,
                        images=False,
                        flatten_visible_only=False,
                    ),
                )
            if op == "grayscale":
                result = f.open()
                for p in d:
                    imagepage(
                        result,
                        ImageOps.grayscale(pixels(p, int(arg or 144))),
                        p.rect.width,
                        p.rect.height,
                    )
                d = result
            if op in ("bates", "number"):
                for i, p in enumerate(d):
                    text = arg + ("%06d" % (i + index) if op == "bates" else str(i + 1))
                    require(len(text) < 60, "Shorten the numbering prefix.")
                    w, h = p.rect.width, p.rect.height
                    r = (
                        f.Rect(w * 0.20, max(1, h - 26), w - 10, h - 5)
                        * p.derotation_matrix
                    )
                    p.insert_htmlbox(
                        r,
                        plain(text),
                        css="body{font:10pt sans-serif;text-align:right}",
                        rotate=p.rotation,
                    )
                if op == "bates":
                    index += len(d)
        except Exception as exc:
            raise ValueError(f"Step {step} ({op}) failed. {exc}") from exc
    return clean(d), side, index


def write_new(directory, name, data):
    directory = Path(directory)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=directory, prefix=".folio-", suffix=".part", delete=False
        ) as stream:
            tmp = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        for _ in range(25):
            path = unique(directory, name)
            try:
                if os.name == "nt":
                    os.rename(tmp, path)
                else:
                    os.link(tmp, path)
                return path
            except FileExistsError:
                continue
        raise OSError("Could not reserve a unique filename.")
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def matches(d, opts, size):
    if not (
        int(opts.get("min_pages", 1)) <= len(d) <= int(opts.get("max_pages", 1000000))
    ):
        return False
    if opts.get("max_mb", 0) > 0 and size > opts["max_mb"] * 1048576:
        return False
    if opts.get("contains") and not any(
        opts["contains"].casefold() in p.get_text().casefold() for p in d
    ):
        return False
    if opts.get("images") == "Required" and not any(p.get_image_info() for p in d):
        return False
    if opts.get("images") == "Absent" and any(p.get_image_info() for p in d):
        return False
    return True


def batchrun(sources, dest, opts):
    from formats import convertfile

    require(sources, "Choose at least one file.")
    dest = folder(dest).resolve()
    import governance

    governance.check("export", destination=dest)
    seq = steps(opts["steps"])
    index = int(opts.get("start", 1))
    ls = []
    reportfile = write_new(
        dest, "Filer run " + time.strftime("%Y%m%d-%H%M%S") + ".jsonl", b""
    )
    for j, source in enumerate(sources):
        title = str(j + 1) + " / " + str(len(sources)) + "   " + Path(source).name
        progress(title)
        item = dict(
            source=str(source),
            start=index,
            status="Skipped",
            output="",
            message="",
            time=time.time(),
        )
        try:
            p = file(source)
            require(p.parent.resolve() != dest, "Choose a separate output folder.")
            raw = convertfile(p) if p.suffix.lower() != ".pdf" else p.read_bytes()
            with F.read(raw) as d:
                if matches(d, opts, p.stat().st_size):
                    result, side, nextindex = transform(d, seq, opts, index, title)
                    with F.read(result) as sanity:
                        require(len(sanity) > 0, "Result is empty.")
                    out = write_new(dest, safe(p.stem)[:90] + ".pdf", result)
                    item.update(output=str(out), status="Done")
                    index = nextindex
                    if side is not None:
                        item["text"] = str(
                            write_new(dest, out.stem[:98] + ".txt", side)
                        )
                else:
                    item["message"] = "Outside filter"
        except Exception as e:
            item.update(status="Error", message=str(e)[:400])
        item["next"] = index
        with reportfile.open("a", encoding="utf8") as log:
            log.write(json.dumps(item) + "\n")
        ls.append(item)
    return ls, reportfile


def library(a):
    p = Path(a["home"]) / "Workflows"
    p.mkdir(exist_ok=True, parents=True)
    return p


FIELDS = "steps:One step per line=~;language=eng;dpi=220;start:First Bates number=1;contains:Required text;min_pages=1;max_pages=1000000;max_mb:Maximum MB (0 for any)=0;images=Any|Required|Absent"
HELP = "Choose separate output and input folders. The originals are retained. Use one step per line. Examples include ocr eng+rus, keep 1-3,5, bates PDF-, number, rotate 90, grayscale 150, clean, title Report, transcript and compress. Clean clears attachments, metadata, notes and form values."


@task(
    "batch",
    "Batch processing",
    "paths=@files;folder:Or all PDFs in folder=@folder;dest=@folder;"
    + FIELDS
    + ";save_recipe:Optional new recipe name",
    HELP,
    needs=False,
)
def batch(d, a):
    sources = a["paths"] or sorted(p for p in folder(a["folder"]).iterdir() if p.suffix.lower()==".pdf" and p.is_file())
    steps(a["steps"])
    if a.get("save_recipe"):
        settings = {
            k: a[k]
            for k in [
                entry.partition("=")[0].partition(":")[0] for entry in FIELDS.split(";")
            ]
        }
        write_new(
            library(a),
            safe(a["save_recipe"])[:94] + ".json",
            json.dumps(settings, indent=2).encode(),
        )
    results, log = batchrun(sources, a["dest"], a)
    return rows(
        "File|Outcome|Saved copy|Message",
        [
            [Path(x["source"]).name, x["status"], x["output"], x["message"]]
            for x in results
        ],
        note="Detailed log  ·  " + str(log),
    )


@task(
    "restricted",
    "Open a restricted image copy",
    "path:PDF file=@file;password;dpi=144;show_annotations=yes;list_links=no;list_attachments=no",
    "A restricted process creates page images. Links and attachments can be listed as plain text. Scripts and interactive fields stay disabled. Use Open separately only if you trust the original.",
    group="inspectpdf",
    needs=False,
)
def restricted(d, a):
    raw = a.pop("_buffer", None)
    if raw is None:
        require(os.name != "nt", "Use the restricted worker to open this PDF.")
        raw = file(a["path"]).read_bytes()
    require(
        len(raw) <= 256 * 1024**2 and b"%PDF-" in raw[:1024],
        "Select a PDF up to 256 MB.",
    )
    target = f.open()
    details = []

    def line(value):
        if len(details) < 500:
            details.append("".join(c for c in str(value)[:480] if c.isprintable()))
        elif len(details) == 500:
            details.append("Additional entries omitted.")

    total = 0
    with F.read(raw, a["password"]) as doc:
        require(len(doc) <= 1500, "Use a shorter document for restricted viewing.")
        if a.get("list_attachments"):
            for name in doc.embfile_names():
                line("Attachment · " + name)
        for i, p in enumerate(doc):
            progress(f"Rendering page {i + 1} of {len(doc)}")
            require(
                0 < p.rect.width <= 30000 and 0 < p.rect.height <= 30000,
                "Invalid PDF page dimensions.",
            )
            if a.get("list_links"):
                for link in p.get_links():
                    line(
                        f"{i + 1} · "
                        + str(
                            link.get("uri")
                            or link.get("file")
                            or "Internal or other link"
                        )
                    )
            if a.get("list_attachments"):
                for ann in p.annots(types=[f.PDF_ANNOT_FILE_ATTACHMENT]):
                    line(
                        f"{i + 1} · Attachment · "
                        + str(ann.file_info.get("filename", ""))
                    )
            pic = pixels(
                p, max(72, min(300, a["dpi"])), annots=a.get("show_annotations", True)
            )
            encoded = picture(pic, "JPEG", quality=91)
            total += len(encoded)
            require(
                total < 256 * 1024**2,
                "The image copy is too large. Use a lower resolution.",
            )
            new = target.new_page(width=p.rect.width, height=p.rect.height)
            new.insert_image(new.rect, stream=encoded)
    return pdf(
        target,
        "Restricted view.pdf",
        "This image-only copy contains no original interactive objects.",
        True,
        inventory=details,
        restriction=a.get("_restriction", ""),
    )
