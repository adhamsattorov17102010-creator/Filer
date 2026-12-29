# SPDX-License-Identifier: AGPL-3.0-or-later
from tasks import *
import csv, difflib


def available_code(code):
    return code.casefold().replace("-", "_").split("_")[0] not in {"ar", "ara", "arabic"}


def tessdata(lang, a):
    require(
        re.fullmatch(r"[A-Za-z0-9_+-]{2,40}", lang), "Use traineddata language codes."
    )
    codes = lang.split("+")
    require(all(map(available_code, codes)), "Select a supported recognition language.")
    if all((F.root / (k + ".traineddata")).is_file() for k in codes):
        return F.root
    path = Path(a["home"]) / "Languages"
    path.mkdir(exist_ok=True)
    for k in codes:
        name = k + ".traineddata"
        if (F.root / name).exists() and not (path / name).exists():
            shutil.copyfile(F.root / name, path / name)
        require((path / name).exists(), "Install the " + k + " recognition pack first.")
    return path


def recognize(im, a, psm=3):
    import tesserocr as tess

    lang = a.get("language", "eng")
    root = tessdata(lang, a)
    with tess.PyTessBaseAPI(path=str(root), lang=lang, psm=psm) as api:
        api.SetImage(im.convert("RGB"))
        api.SetSourceResolution(int(a.get("dpi", 220)))
        api.Recognize()
        it = api.GetIterator()
        data = []
        if it is not None:
            while True:
                try:
                    s = it.GetUTF8Text(tess.RIL.WORD)
                    box = it.BoundingBox(tess.RIL.WORD)
                    if s and box:
                        data.append(
                            [
                                s.strip(),
                                round(it.Confidence(tess.RIL.WORD), 1),
                                list(box),
                            ]
                        )
                except RuntimeError:
                    pass
                if not it.Next(tess.RIL.WORD):
                    break
        return data


def winwords(im):
    require(F.win, "Windows OCR requires Windows 10 or later.")
    exe = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    script = r"""$ErrorActionPreference='Stop'
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
    [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
    [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
    $method=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1' } | Select-Object -First 1
    function Wait-FolioResult($op,$type){$t=$method.MakeGenericMethod($type).Invoke($null,@($op));$t.Wait();$t.Result}
    $file=Wait-FolioResult ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:FOLIO_SCAN)) ([Windows.Storage.StorageFile])
    $s=Wait-FolioResult ($file.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
    $decoder=Wait-FolioResult ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bmp=Wait-FolioResult ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $ocr=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    if (-not $ocr -or $ocr.RecognizerLanguage.LanguageTag -match '^ar(-|$)') {
        $english=[Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | Where-Object { $_.LanguageTag -match '^en(-|$)' } | Select-Object -First 1
        if (-not $english) { throw 'No compatible Windows OCR language.' }
        $ocr=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($english)
    }
    $result=Wait-FolioResult ($ocr.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
    $items=@(foreach($line in $result.Lines){foreach($word in $line.Words){$r=$word.BoundingRect;@{t=$word.Text;b=@($r.X,$r.Y,($r.X+$r.Width),($r.Y+$r.Height))}}})
    [Console]::OutputEncoding=[Text.Encoding]::UTF8
    ConvertTo-Json -Compress -Depth 5 -InputObject $items"""
    # Limit Windows OCR input size and map results back to the source bitmap.
    source = im.size
    if max(im.size) > 2500:
        im = im.copy()
        im.thumbnail((2500, 2500), Image.Resampling.LANCZOS)
    factor = (source[0] / im.width, source[1] / im.height)
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "scan.png"
        im.save(p)
        r = subprocess.run(
            [str(exe), "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            env={**os.environ, "FOLIO_SCAN": str(p)},
            creationflags=0x08000000,
            timeout=75,
        )
        require(r.returncode == 0, "Windows OCR is unavailable.")
        return [
            [v["t"], -1, [n * factor[i % 2] for i, n in enumerate(v["b"])]]
            for v in json.loads(r.stdout.decode("utf-8-sig"))
        ]


def combine(first, other):
    # Bucket candidates by scan line. Avoid comparing every new word with
    # every previously recognized word on dense pages.
    bins = defaultdict(list)

    def keys(b):
        return range(int(b[1] // 48), int(b[3] // 48) + 1)

    for idx, row in enumerate(first):
        for k in keys(row[2]):
            bins[k].append(idx)
    for text, conf, box in other:
        r = f.Rect(box)
        candidates = sorted({i for k in keys(box) for i in bins.get(k, ())})
        best = 0
        match = None
        for i in candidates:
            row = first[i]
            if row[2][0] >= r.x1 or row[2][2] <= r.x0:
                continue
            t = f.Rect(row[2])
            score = (t & r).get_area() / max(1, min(t.get_area(), r.get_area()))
            if score > best:
                match = i
                best = score
        if best < 0.5:
            match = len(first)
            first.append([text, conf, box])
        else:
            row = first[match]
            if not (
                conf > row[1]
                or conf < 0
                and 0 <= row[1] < 45
                and row[0].casefold() != text.casefold()
            ):
                continue
            row[:] = [text, conf, box]
        for k in keys(box):
            bins[k].append(match)
    return first


def detect_words(im, a):
    require(all(available_code(k) for k in a.get("language","eng").split("+")), "Select a supported recognition language.")
    choice = a["engine"]
    mode = 6 if a.get("area") else 3
    words = []
    notes = []
    primary_ok = False
    if choice != "Windows OCR":
        try:
            words = recognize(im, a, mode)
            primary_ok = True
        except Exception:
            if choice == "Tesseract":
                raise
            notes.append("Tesseract was unavailable. Used Windows recognition.")
    if choice != "Tesseract":
        try:
            words = combine(words, winwords(im))
        except Exception:
            if not primary_ok:
                words = recognize(im, a, mode)
                primary_ok = True
            notes = ["Windows OCR was unavailable. Used local Tesseract."]
    if a.get("ruled_form"):
        try:
            words = combine(words, recognize(strip_rules(im), a, 6))
        except Exception:
            if not words:
                raise
            notes.append("The ruled-form pass was unavailable.")
    return words, " ".join(notes)


def _row_counts(binary):
    raw = binary.tobytes()
    w = binary.width
    return [raw.count(b"\1", i, i + w) for i in range(0, len(raw), w)]


def strip_rules(im):
    gray = im.convert("L")
    mask = gray.point(lambda x: int(x < 130))
    w, h = gray.size
    for y, count in enumerate(_row_counts(mask)):
        if count / w > 0.37:
            gray.paste(255, (0, y, w, y + 1))
    for x, count in enumerate(_row_counts(mask.transpose(Image.Transpose.TRANSPOSE))):
        if count / h > 0.4:
            gray.paste(255, (x, 0, x + 1, h))
    return gray.convert("RGB")


@task(
    "ocrreview",
    "Review OCR and recognize a region",
    "pages=@page;area;language=eng;dpi=220;engine=Tesseract|Tesseract and Windows OCR|Windows OCR;ruled_form=no;threshold=75;output=Searchable layer|Editable reconstruction|Text-only reconstruction|Transcript;remember_corrections=no",
    "Leave the area empty for full pages. Select a column or formula to rerun OCR locally. Low-confidence words appear first. Double-click text to correct it. Editable reconstruction covers recognized lines with editable text and keeps other artwork. For private data use Redact.",
)
def ocr(d, a):
    dictionary = Path(a["home"]) / ("Dictionary-" + safe(a["language"]) + ".json")
    pairs = json.loads(dictionary.read_text()) if dictionary.exists() else {}
    if "records" not in a:
        data = []
        fallback = ""
        for i in ids(d, a):
            print("@progress Reading page", i + 1, file=sys.stderr, flush=True)
            p = d[i]
            area = f.Rect(a["area"]) & p.rect if a.get("area") else p.rect
            if area.is_empty:
                continue
            im = pixels(p, max(110, min(a["dpi"], 400)), area, False)
            words, warn = detect_words(im, a)
            if warn and warn not in fallback:
                fallback += " " + warn
            for n, (word, score, coords) in enumerate(words):
                x, y, x1, y1 = coords
                b = (
                    f.Rect(
                        area.x0 + x * area.width / im.width,
                        area.y0 + y * area.height / im.height,
                        area.x0 + x1 * area.width / im.width,
                        area.y0 + y1 * area.height / im.height,
                    )
                    * p.derotation_matrix
                )
                data.append(
                    [
                        i + 1,
                        pairs.get(word, word),
                        score,
                        "Check" if score < a["threshold"] else "",
                        word,
                        n,
                        list(b),
                    ]
                )
        data.sort(key=lambda r: (r[2] >= a["threshold"], r[0], r[5]))
        return rows(
            "Page|Corrected text|Confidence|Status|Original",
            data,
            "Apply OCR",
            reviewWords=True,
            editable=[1],
            note=fallback
            + " Review the highlighted region. A score of −1 means no confidence estimate.",
        )
    records = sorted(a["records"], key=lambda r: (r[0], r[5]))
    if a["remember_corrections"]:
        pairs.update({r[4]: r[1] for r in records if r[1] != r[4]})
        dictionary.write_text(json.dumps(pairs))
    if a["output"] == "Transcript":
        return output(
            "\n\n".join(
                " ".join(r[1] for r in records if r[0] == i + 1) for i in ids(d, a)
            ).encode(),
            "Transcript.txt",
        )
    import scanedit

    reconstruct = a["output"].startswith("Text-only")
    editable = a["output"].startswith("Editable")
    nlines = 0
    q = f.open() if reconstruct else d
    font = f.Font(fontfile=F.fontpath()) if F.fontpath() else f.Font("helv")
    for i in ids(d, a):
        p = d[i]
        group = [r for r in records if r[0] == i + 1]
        if reconstruct:
            p = q.new_page(width=p.rect.width, height=p.rect.height)
        elif group:
            group = scanedit.prepare(p, group, rect(p, a, True))
        if editable:
            if group:
                print("@progress Rebuilding page", i + 1, file=sys.stderr, flush=True)
                nlines += scanedit.editable(p, group, rect(p, a, True))
            continue
        writer = f.TextWriter(p.rect * p.derotation_matrix)
        shape = p.new_shape() if p.rotation else None
        for _, text, _, _, _, _, b in group:
            if not text.strip():
                continue
            b = f.Rect(b)
            if reconstruct:
                b = b * d[i].rotation_matrix
            visual = b * p.rotation_matrix
            size = max(
                0.3,
                min(
                    visual.height * 1.12,
                    visual.width / max(0.01, font.text_length(text, fontsize=1)),
                ),
            )
            at = f.Point(visual.x0, visual.y1 - 0.1 * size) * p.derotation_matrix
            if shape:
                shape.insert_text(
                    at,
                    text,
                    fontname="FolioOCR" if F.fontpath() else "helv",
                    fontfile=F.fontpath(),
                    fontsize=size,
                    rotate=p.rotation,
                    render_mode=3,
                )
            else:
                writer.append(at, text, font=font, fontsize=size)
        if group:
            if shape:
                shape.commit()
            else:
                writer.write_text(p, render_mode=0 if reconstruct else 3)
    if editable:
        require(
            nlines,
            "No scan lines could be reconstructed. Existing printable text was left intact.",
        )
        return pdf(
            q,
            "Editable scan.pdf",
            f"{nlines} editable lines. Review possible layout changes, backgrounds and spelling. The scan remains behind the corrections. Use Redact for sensitive material.",
            True,
        )
    return pdf(
        q,
        "Recognized.pdf",
        "Check spelling, layout and reading order. Reconstruction creates text-only pages."
        if reconstruct
        else "Visible text is preserved. OCR words overlapping existing visible text are skipped.",
        True,
    )


@task(
    "ocrlangs",
    "Languages and personal dictionary",
    "mode=Installed packs|Install local pack|Download language|Delete optional pack|Review dictionary;language=eng;path:Local .traineddata file=@file",
    "Offline packs include eng, rus, uzb and uzb_cyrl. For downloads enter a Tesseract code such as deu, fra, tur, jpn, spa or chi_sim. Only the language code goes to GitHub.",
    needs=False,
)
def languages(d, a):
    path = Path(a["home"]) / "Languages"
    path.mkdir(exist_ok=True)
    lang = a["language"]
    require(re.fullmatch(r"[a-zA-Z0-9_]{2,32}", lang), "Use a language code.")
    if not a["mode"].startswith("Delete"):
        require(available_code(lang), "Select a supported recognition language.")
    fp = path / (lang + ".traineddata")
    if a["mode"] == "Review dictionary":
        dictionary = Path(a["home"]) / ("Dictionary-" + lang + ".json")
        if "records" not in a:
            return rows(
                "Recognized|Replacement",
                list(json.loads(dictionary.read_text()).items())
                if dictionary.exists()
                else [["", ""]],
                "Save dictionary",
                editable=[0, 1],
                grid=True,
                allowEmpty=True,
            )
        dictionary.write_text(json.dumps({k: v for k, v in a["records"] if k}))
        return report("Dictionary updated.")
    if a["mode"] in ("Install local pack", "Download language"):
        require(
            not (F.root / fp.name).exists(),
            "The supplied offline packs cannot be overwritten.",
        )
        if a["mode"].startswith("Install"):
            data = file(a["path"]).read_bytes()
        else:
            import requests

            res = requests.get(
                "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/"
                + fp.name,
                timeout=50,
            )
            res.raise_for_status()
            data = res.content
        require(10000 < len(data) < 100 * 1024**2, "Invalid language pack.")
        with tempfile.TemporaryDirectory() as tmp:
            import tesserocr

            (Path(tmp) / fp.name).write_bytes(data)
            with tesserocr.PyTessBaseAPI(path=tmp, lang=lang):
                pass
        fp.write_bytes(data)
    if a["mode"].startswith("Delete"):
        fp.unlink(missing_ok=True)
    return report(
        "Available OCR languages\n\n"
        + "\n".join(
            sorted(
                {
                    p.stem
                    for p in [
                        *F.root.glob("*.traineddata"),
                        *path.glob("*.traineddata"),
                    ] if available_code(p.stem)
                }
            )
        )
    )


def flatten(im):
    from PIL import ImageMath

    gray = im.convert("L")
    small = (
        gray.resize((min(95, gray.width), min(120, gray.height)))
        .filter(ImageFilter.MaxFilter(7))
        .filter(ImageFilter.GaussianBlur(2))
    )
    base = small.resize(im.size).point(lambda v: max(25, v))
    # Bound scratch memory independently of the page height. Work in 32-bit
    # strips and let the conversion to L saturate overexposed pixels.
    for y in range(0, im.height, 96):
        area = (0, y, im.width, min(y + 96, im.height))
        strip = ImageMath.lambda_eval(
            lambda p: p["value"] * 255 / p["paper"],
            value=gray.crop(area), paper=base.crop(area),
        )
        gray.paste(strip.convert("L"), area)
    return ImageOps.autocontrast(gray, cutoff=(0.1, 2))


def deskew(im):
    small = im.convert("L")
    small.thumbnail((900, 900))
    mask = small.point(lambda x: int(x < 150))
    scores = []
    for n in range(-32, 33):
        angle = n * 0.25
        counts = _row_counts(mask.rotate(angle, fillcolor=0))
        score = sum((b - a) ** 2 for a, b in zip(counts, counts[1:]))
        scores.append((score, -abs(angle), angle))
    return im.rotate(
        max(scores)[2],
        expand=True,
        resample=Image.Resampling.BICUBIC,
        fillcolor="white",
    )


def _corners(g):
    # Estimate the paper threshold from the 70th percentile of luminance.
    hist = g.histogram()
    rank, part = divmod((g.width * g.height - 1) * 70, 100)

    def value_at(index):
        for value, count in enumerate(hist):
            if index < count:
                return value
            index -= count
        return 255

    cut = (value_at(rank) * (100 - part) + value_at(rank + 1) * part) / 100
    mask = g.point(lambda x: int(x > max(125, cut * 0.82))).tobytes()
    require(mask.count(b"\1") > 5, "Set all four corners manually.")
    # Only the first and last paper pixel on each row can be an extreme.
    ends = []
    for y in range(g.height):
        start = y * g.width
        left = mask.find(b"\1", start, start + g.width)
        if left != -1:
            right = mask.rfind(b"\1", start, start + g.width)
            ends.extend(((left - start, y), (right - start, y)))
    return [
        min(ends, key=lambda p: dx * p[0] + dy * p[1])
        for dx, dy in ((1, 1), (-1, 1), (-1, -1), (1, -1))
    ]


def _perspective_coefficients(mat, values):
    # Four point pairs determine the eight coefficients Pillow needs.
    for i, row in enumerate(mat):
        pivot = max(range(i, 8), key=lambda j: abs(mat[j][i]))
        mat[i], mat[pivot] = mat[pivot], row
        values[i], values[pivot] = values[pivot], values[i]
        divisor = mat[i][i]
        require(math.isfinite(divisor) and abs(divisor) > 1e-12,
                "Choose four distinct corners of the page.")
        mat[i] = [x / divisor for x in mat[i]]
        values[i] /= divisor
        for j in range(8):
            if j != i:
                factor = mat[j][i]
                mat[j] = [a - factor * b for a, b in zip(mat[j], mat[i])]
                values[j] -= factor * values[i]
    return values


def perspective(im, text):
    points = [tuple(map(float, s.split(","))) for s in text.split()]
    if not points:
        g = im.convert("L")
        g.thumbnail((900, 900))
        points = [(x / g.width * im.width, y / g.height * im.height)
                  for x, y in _corners(g)]
    else:
        points = [(x / 100 * im.width, y / 100 * im.height) for x, y in points]
    require(len(points) == 4, "Enter four x,y pairs.")
    w, h = [
        max(
            1, round(max(math.dist(points[n], points[(n + 1) % 4]) for n in (j, j + 2)))
        )
        for j in (0, 1)
    ]
    require(20 < w <= 6200 and 20 < h <= 6200, "Check the corner positions.")
    mat = []
    vals = []
    for (x, y), (u, v) in zip([(0, 0), (w, 0), (w, h), (0, h)], points):
        mat.extend(
            [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        )
        vals.extend([u, v])
    return im.transform(
        (w, h),
        Image.Transform.PERSPECTIVE,
        _perspective_coefficients(mat, vals),
        Image.Resampling.BICUBIC,
        fillcolor="white",
    )


def components(im, threshold=215):
    g = im.convert("L")
    g.thumbnail((780, 960))
    w, h = g.size
    mask = bytearray(g.point(lambda v: int(v < threshold)).tobytes())
    out = []
    pos = 0
    # Flood-fill contiguous runs instead of allocating a pair per dark pixel.
    def take(index):
        start = index // w * w
        left = max(start, mask.rfind(b"\0", start, index) + 1)
        right = mask.find(b"\0", index, start + w)
        if right < 0:
            right = start + w
        mask[left:right] = bytes(right - left)
        return left, right

    while (pos := mask.find(b"\1", pos)) >= 0:
        y0 = y1 = pos // w
        x0 = x1 = pos % w
        openlist = [take(pos)]
        count = 0
        while openlist:
            left, right = openlist.pop()
            y = left // w
            count += right - left
            x0 = min(x0, left % w)
            x1 = max(x1, (right - 1) % w)
            y0 = min(y0, y)
            y1 = max(y1, y)
            for step in (-w, w):
                start, end = left + step, right + step
                if start < 0 or end > len(mask):
                    continue
                while (hit := mask.find(b"\1", start, end)) >= 0:
                    run = take(hit)
                    openlist.append(run)
                    start = run[1]
        if x1 - x0 > 5 and count >= 12:
            out.append(
                [
                    x0 / w,
                    y0 / h,
                    (x1 + 1) / w,
                    (y1 + 1) / h,
                    count / max(1, (x1 - x0 + 1) * (y1 - y0 + 1)),
                ]
            )
    return out


@task(
    "prepareimg",
    "Straighten, clean or split scans",
    "pages=@page;dpi=180;language=eng;auto_rotate=no;turn:Clockwise degrees=0;deskew=yes;remove_shadows=yes;remove_specks=no;trim_edges:Border crop percent=0.0;straighten_photo=no;corners:TL TR BR BL in percent (x,y …);separate_photos=no",
    "Produces an image-based copy. For manual perspective correction enter four percentage pairs, for example 5,8 99,2 96,95 6,99.",
)
def prepare(d, a):
    q = f.open()
    for i in ids(d, a):
        p = d[i]
        im = pixels(p, max(72, min(360, a["dpi"])))
        if a["auto_rotate"]:
            thumb = im.copy()
            thumb.thumbnail((1450, 1450))

            def score(n):
                return sum(
                    len(t) * max(0, c - 40)
                    for t, c, b in recognize(thumb.rotate(n, expand=True), a, 6)
                )

            im = im.rotate(max((0, 90, 180, 270), key=score), expand=True)
        if a["turn"]:
            im = im.rotate(-a["turn"], expand=True, fillcolor="white")
        if a["straighten_photo"]:
            im = perspective(im, a["corners"])
        if a["separate_photos"]:
            boxes = [b for b in components(im) if (b[2] - b[0]) * (b[3] - b[1]) > 0.018]
            for x, y, x1, y1, _ in boxes:
                imagepage(
                    q,
                    im.crop(
                        (
                            round(x * im.width),
                            round(y * im.height),
                            round(x1 * im.width),
                            round(y1 * im.height),
                        )
                    ),
                )
            continue
        if a["deskew"]:
            im = deskew(im)
        if a["remove_shadows"]:
            im = flatten(im)
        if a["remove_specks"]:
            im = im.filter(ImageFilter.MedianFilter(3))
        if a["trim_edges"] > 0:
            im = ImageOps.crop(im, round(min(im.size) * min(40, a["trim_edges"]) / 100))
        scale = max(p.rect.width, p.rect.height) / max(im.size)
        imagepage(q, im, im.width * scale, im.height * scale)
    require(len(q), "No photographs were detected.")
    return pdf(
        q,
        "Clean scans.pdf",
        "Review the processed page against your original. Searchable text and forms are not retained.",
        True,
    )


@task(
    "pixelboxes",
    "Detect fields on scanned forms",
    "pages=@page;threshold=150",
    "Review possible printed boxes and writing lines before placing form fields.",
    group="formsplus",
)
def pixelboxes(d, a):
    if "records" not in a:
        data = []
        for i in ids(d, a):
            p = d[i]
            w, h = p.rect.width, p.rect.height
            for x, y, x1, y1, density in components(pixels(p, 100), a["threshold"]):
                width = (x1 - x) * w
                height = (y1 - y) * h
                if height <= 3 and width > 48:
                    y = max(0, y - 18 / h)
                    kind = "Text"
                elif 7 < height < 55 and 8 < width < w * 0.88 and density < 0.48:
                    kind = "Checkbox" if 0.72 < width / height < 1.26 else "Text"
                else:
                    continue
                data.append(
                    [
                        i + 1,
                        "Scan_" + str(len(data) + 1),
                        kind,
                        list(
                            f.Rect(x * w, y * h, x1 * w, y1 * h) * p.derotation_matrix
                        ),
                    ]
                )
        return rows(
            "Page|Name|Type", data, "Create fields", editable=[1], checked=False
        )
    from formsplus import add

    for i, name, kind, r in a["records"]:
        add(d[i - 1], r, name, kind)


@task(
    "wordpatch",
    "Replace a printed scan line",
    "area;replacement;size:Maximum text size=13.0;sample_paper=yes;sample_ink=no;color=#181818;paper=#ffffff",
    "Select one complete line. Sample the scanned paper or choose a solid color. The replacement stays editable. Use Redact for private data.",
)
def patch(d, a):
    p = d[a["i"]]
    r = rect(p, a)
    require(r, "Select a scanned line.")
    import scanedit

    scanedit.correct(p, r, a)
