"""Local recognition. This module also runs in an isolated process for the UI."""

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("OMP_THREAD_LIMIT", "2")


def oriented_words(pix, rotation, options):
    """A PDF rotation may create or correct sideways text. Try both readings."""
    from PIL import Image
    import scanplus
    import math

    def score(words):
        return sum(
            math.sqrt(min(16, len(word)))
            * max(0, confidence - 40)
            * (0.18 if len(word) > 2 and box[3] - box[1] > box[2] - box[0] else 1)
            for word, confidence, box in words
            if word.strip()
        )

    with Image.frombytes("RGB", (pix.width, pix.height), pix.samples) as view:
        displayed = scanplus.recognize(view, options)
        src = {
            90: Image.Transpose.ROTATE_90,
            180: Image.Transpose.ROTATE_180,
            270: Image.Transpose.ROTATE_270,
        }[rotation]
        with view.transpose(src) as upright:
            native = scanplus.recognize(upright, options)
    if score(native) > score(displayed) * 1.06:
        return [(*bounds, word) for word, _, bounds in native], True
    return [(*bounds, word) for word, _, bounds in displayed], False


def recognize(document, options, report=lambda *a, **kw: None):
    from folio import f, root, pages, fontpath, require

    ids = pages(options.get("range", ""), len(document))
    lang = options.get("language", "eng")
    languages = lang.split("+")
    require(
        all(x in ("eng", "rus", "uzb", "uzb_cyrl") for x in languages),
        "Select a supported recognition language.",
    )
    for code in languages:
        require(
            (root / (code + ".traineddata")).is_file(),
            f"Missing language data for {code}. Please reinstall Filer.",
        )
    report("start", total=len(ids))
    dpi = max(100, min(360, int(options.get("dpi", 220))))
    words = skipped = empty = 0
    font_file = fontpath()
    font = f.Font(fontfile=font_file) if font_file else f.Font("helv")
    for step, idx in enumerate(ids, 1):
        p = document[idx]
        report("page", page=idx + 1, step=step, words=words)
        if options.get("skip", True) and p.get_text("text").strip():
            skipped += 1
            report("done", page=idx + 1, step=step, words=words, skipped=skipped)
            continue
        w, h = p.rect.width, p.rect.height
        require(min(w, h) > 0, "Invalid page size.")
        # Limit peak RAM for very large scans and CAD sheets. Never rescale the original.
        scale = min(dpi / 72, 4500 / max(w, h), (11000000 / (w * h)) ** 0.5)
        pix = p.get_pixmap(
            matrix=f.Matrix(scale, scale), colorspace=f.csRGB, alpha=False, annots=False
        )
        pix.set_dpi(dpi, dpi)
        transform = p.derotation_matrix
        angle = p.rotation
        recognized = None
        if angle:
            try:
                recognized, native = oriented_words(pix, angle, dict(options, dpi=dpi))
            except (ImportError, OSError, RuntimeError):
                # Retain the standard engine when the orientation probe is unavailable.
                pass
            else:
                sx, sy = w / pix.width, h / pix.height
                if native:
                    if angle in (90, 270):
                        sx, sy = sy, sx
                    transform = f.Identity
                    angle = 0
        if recognized is None:
            with f.open(
                stream=pix.pdfocr_tobytes(tessdata=str(root), language=lang)
            ) as layer:
                recognized = layer[0].get_text("words")
                sx = w / layer[0].rect.width
                sy = h / layer[0].rect.height
        del pix
        if not options.get("skip", True) and p.get_text("text").strip():
            import scanedit

            boxes = [
                (
                    word,
                    word[4],
                    f.Rect(word[:4]) * f.Matrix(sx, sy) * transform,
                )
                for word in recognized
                if word[4].strip()
            ]
            recognized = [
                r[0] for r in scanedit.prepare(p, boxes, p.rect * p.derotation_matrix)
            ]
        count = 0
        # Write one invisible content stream, preserving links, forms and artwork.
        if p.rotation:
            draw = p.new_shape()
        else:
            writer = f.TextWriter(p.rect)
        for x0, y0, x1, y1, t, *_ in recognized:
            if not t.strip():
                continue
            x0 *= sx
            x1 *= sx
            y0 *= sy
            y1 *= sy
            length = max(0.01, font.text_length(t, fontsize=1))
            size = max(0.25, min((x1 - x0) / length, 1.12 * (y1 - y0)))
            at = f.Point(x0, y1 - size * 0.14) * transform
            if p.rotation:
                draw.insert_text(
                    at,
                    t,
                    fontname="FolioOCR" if font_file else "helv",
                    fontfile=font_file,
                    fontsize=size,
                    render_mode=3,
                    rotate=angle,
                )
            else:
                writer.append(at, t, font=font, fontsize=size)
            count += 1
        if count:
            if p.rotation:
                draw.commit()
            else:
                writer.write_text(p, render_mode=3)
        else:
            empty += 1
        words += count
        report("done", page=idx + 1, step=step, words=words, skipped=skipped)
    return dict(words=words, skipped=skipped, empty=empty, total=len(ids))


def send(kind, **kw):
    print(
        "@folio " + json.dumps(dict(event=kind, **kw), ensure_ascii=True),
        file=sys.stderr,
        flush=True,
    )


def main():
    # Binary input and output use anonymous pipes. No document or password is written to disk.
    output = sys.stdout.buffer
    sys.stdout = sys.stderr
    import folio as F

    header = json.loads(sys.stdin.buffer.readline())
    data = sys.stdin.buffer.read(header["size"])
    F.require(len(data) == header["size"], "The input was interrupted.")
    if header["task"] == "scanconvert":
        from scanio import convert

        send("start", total=0)
        payload, pages = convert(data, header["options"].get("path"))
        send("result", length=len(payload), pages=pages)
        output.write(payload)
        output.flush()
        return
    with F.f.open(stream=data) as doc:
        task = header["task"]
        opts = header["options"]
        if task == "ocr":
            result = recognize(doc, opts, send)
            send("finishing", **result)
            payload = doc.tobytes(deflate=True, garbage=3) if result["words"] else b""
        elif task == "review":
            import extras

            send("start", total=0)
            if opts["kind"] == "redacttext":
                report = extras.find_redactions(doc, opts["q"], opts["range"])
            else:
                report = extras.detect_fields(doc, opts["range"])
            payload = json.dumps(report).encode()
            result = {}
        elif task == "apply":
            send("start", total=0)
            F.edit(doc, opts, 0, opts["kind"])
            result = {}
            payload = doc.tobytes(garbage=4, deflate=True)
        elif task == "compare":
            import extras

            other = sys.stdin.buffer.read()
            with F.f.open(stream=other) as doc2:
                payload = extras.compare_report(doc, doc2, opts, send)
            result = {}
        elif task == "export":
            send("start", total=0)
            payload = F.export(doc, opts)
            result = {}
        else:
            raise ValueError("Unknown operation")
    send("result", length=len(payload), **result)
    output.write(payload)
    output.flush()


if __name__ == "__main__":
    try:
        main()
    except Exception as err:
        send("error", message=str(err) or "Recognition failed on this page.")
        sys.exit(1)
