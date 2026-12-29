# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keep native text and other page content outside the OCR selection intact."""

from tasks import f, F, require, rmtext, pixels, rgb


def text_regions(p):
    # A text trace can contain an entire line or multiple separate words.
    # Split on spaces and large layout gaps before matching old OCR.
    visible = []
    hidden = []
    for t in p.get_texttrace():
        parts = hidden if t["type"] == 3 else visible
        word = None
        for code, _, _, coords in t["chars"]:
            b = f.Rect(coords)
            space = 0 <= code <= 0x10FFFF and chr(code).isspace()
            if word is not None and (
                space or not (word + (-2, -2, 2, 2)).intersects(b)
            ):
                parts.append(word)
                word = None
            if not space and not b.is_empty:
                word = b if word is None else word | b
        if word is not None:
            parts.append(word)
    return visible, hidden


class Index:
    def __init__(self, boxes):
        self.cells = {}
        for b in boxes:
            for cell in self.keys(b):
                self.cells.setdefault(cell, []).append(b)

    @staticmethod
    def keys(b):
        # Collapse extreme coordinates from malformed OCR without a giant range.
        def v(x):
            return max(-60, min(300, int(x // 48)))

        for y in range(v(b.y0), v(b.y1) + 1):
            for x in range(v(b.x0), v(b.x1) + 1):
                yield x, y

    def hit(self, box):
        return any(
            b.intersects(box) for k in self.keys(box) for b in self.cells.get(k, ())
        )


def prepare(p, group, region):
    if not group:
        return []
    visible, hidden = text_regions(p)
    if not visible and not hidden:
        return group
    printed = Index(visible)
    wanted = Index(f.Rect(r[-1]) for r in group if r[1].strip())
    remove = []
    old = []
    for b in hidden:
        if (
            (region + (-0.5, -0.5, 0.5, 0.5)).contains(b)
            and wanted.hit(b)
            and not printed.hit(b)
        ):
            # Keep removal away from adjoining lines, links and form controls.
            dx = min(0.5, b.width * 0.1)
            dy = min(0.6, b.height * 0.1)
            remove.append(b + (dx, dy, -dx, -dy))
        else:
            old.append(b)
    if remove:
        rmtext(p, remove)
    retained = Index(old)
    return [
        row
        for row in group
        if not printed.hit(f.Rect(row[-1])) and not retained.hit(f.Rect(row[-1]))
    ]


def sampler(p):
    # Render once per page. Estimate the paper from the border and the ink
    # from pixels with the strongest contrast to that paper.
    from statistics import median

    im = pixels(p, 164, annots=False)
    sx = im.width / p.rect.width
    sy = im.height / p.rect.height

    def sample(box):
        b = (box + (-2, -2, 2, 2)) & p.rect
        b = tuple(map(round, [b.x0 * sx, b.y0 * sy, b.x1 * sx, b.y1 * sy]))
        crop = im.crop(b)
        if not all(crop.size):
            return "#ffffff", "#181818"
        crop.thumbnail((300, 90))
        data = crop.get_flattened_data()
        w = crop.width
        border = data[:w] + data[-w:] + data[::w] + data[w - 1::w]
        paper = tuple(map(median, zip(*border)))
        red, green, blue = [[abs(i - c) for i in range(256)] for c in paper]
        distance = [max(red[r], green[g], blue[b]) for r, g, b in data]
        # For a discrete sample, the upper adjacent rank selects exactly
        # the pixels at or above the interpolated 97th percentile.
        cutoff = sorted(distance)[((len(data) - 1) * 97 + 99) // 100]
        extreme = (c for c, d in zip(data, distance) if d >= cutoff)
        ink = tuple(map(median, zip(*extreme)))
        if max(abs(p - i) for p, i in zip(paper, ink)) < 35:
            ink = [24] * 3 if sum(paper) > 384 else [250] * 3

        def fmt(c):
            return "#%02x%02x%02x" % tuple(map(int, c))

        return fmt(paper), fmt(ink)

    return sample


def lines(page, rows):
    result = []
    for r in rows:
        box = f.Rect(r[-1]) * page.rotation_matrix
        text = r[1].strip()
        if box.is_empty or not text:
            continue
        if result:
            b, t = result[-1]
            h = max(box.height, b.height)
            if abs(box.y1 - b.y1) < h * 0.42 and -h * 0.15 <= box.x0 - b.x1 <= h * 1.55:
                result[-1] = (b | box, t + " " + text)
                continue
        result.append((box, text))
    return result


def put(p, b, text, font, ink, limit=None):
    text = " ".join(text.split())
    if not text:
        return
    width = font.text_length(text, fontsize=1)
    size = min(limit or 399, b.height * 1.12, b.width / max(width, 0.01), 399)
    require(
        size >= 1, "The replacement is too long for this line. Use a larger selection."
    )
    pos = f.Point(b.x0, b.y0 + b.height * 0.5 + size * 0.36) * p.derotation_matrix
    F.live_write(
        p,
        pos,
        dict(
            live=True, text=text, size=size, advance=size * 1.2, font="sans", color=ink
        ),
        p.rotation,
    )


def editable(p, group, region, source=None):
    font = f.Font(fontfile=F.fontpath()) if F.fontpath() else f.Font("helv")
    sample = sampler(source or p)
    towrite = []
    shape = p.new_shape()
    for box, text in lines(p, group):
        paper, ink = sample(box)
        patch = ((box + (-0.65, -0.65, 0.65, 0.65)) * p.derotation_matrix) & region
        if patch.is_empty:
            continue
        shape.draw_rect(patch)
        shape.finish(fill=rgb(paper), color=None)
        towrite.append((box, text, ink))
    if towrite:
        shape.commit()
        for box, text, ink in towrite:
            put(p, box, text, font, ink)
    return len(towrite)


def correct(p, r, a):
    b = r * p.rotation_matrix
    paper, ink = a["paper"], a["color"]
    if a.get("sample_paper") or a.get("sample_ink"):
        background, foreground = sampler(p)(b)
        if a.get("sample_paper"):
            paper = background
        if a.get("sample_ink"):
            ink = foreground
    rmtext(p, [r])
    p.draw_rect(r, fill=rgb(paper), color=None)
    font = f.Font(fontfile=F.fontpath()) if F.fontpath() else f.Font("helv")
    put(p, b, a["replacement"], font, ink, a["size"])
