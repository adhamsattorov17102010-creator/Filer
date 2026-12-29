# SPDX-License-Identifier: AGPL-3.0-or-later
"""Occurrence-level PDF edits. Only changed operator streams and form branches are replaced."""

from __future__ import annotations
import io, os, json, math
from dataclasses import dataclass
from pypdf import PdfReader
from pypdf.generic import (
    ContentStream,
    DecodedStreamObject,
    NameObject,
    ByteStringObject,
    TextStringObject,
    ArrayObject,
    FloatObject,
    DictionaryObject,
    IndirectObject,
)
from tasks import (
    F,
    f,
    Image,
    ImageOps,
    picture,
    require,
    rect,
    rows,
    reply,
    archive,
    file,
    clean,
    pdf,
)


def resolve(obj):
    return obj.get_object() if hasattr(obj, "get_object") else obj


def copied(obj):
    result = DictionaryObject()
    result.update(resolve(obj) or {})
    return result


def serialize(dictionary):
    out = io.BytesIO()
    dictionary.write_to_stream(out)
    return out.getvalue().decode("latin-1")


def allocate(d, content="<<>>"):
    x = d.get_new_xref()
    d.update_object(x, content)
    return x


def clone(d, source):
    # Both callers supply a new decoded stream. Copy the serialized dictionary
    # in one piece so string metadata keeps its PDF quoting.
    dest = allocate(d, d.xref_object(source, compressed=True, ascii=True))
    for key in ("Filter", "DecodeParms"):
        if d.xref_get_key(dest, key)[0] != "null":
            d.xref_set_key(dest, key, "null")
    return dest


def stream(raw):
    obj = DecodedStreamObject()
    obj.set_data(raw)
    return ContentStream(obj, None)


def encoded(ops):
    # Glyph indices use the embedded font encoding. Unicode decoding of such
    # strings by a general PDF parser must never change the actual byte codes.
    def preserve(x):
        if isinstance(x, TextStringObject):
            return ByteStringObject(x.original_bytes)
        if isinstance(x, ArrayObject):
            return ArrayObject(preserve(v) for v in x)
        return x

    result = stream(b"")
    result.operations = [
        ([preserve(v) for v in args] if op in (b"Tj", b"TJ", b"'", b'"') else args, op)
        for args, op in ops
    ]
    return result.get_data()


def command(x, y):
    return ([FloatObject(t) for t in (1, 0, 0, 1, x, y)], b"cm")


def overlap(a, b):
    return (f.Rect(a) + (-0.2, -0.2, 0.2, 0.2)).intersects(f.Rect(b))


def offset(m, dx, dy):
    require(abs(m.a * m.d - m.b * m.c) > 1e-9, "This object has a singular transform.")
    return f.Point(dx, dy) * ~f.Matrix(m.a, m.b, m.c, m.d, 0, 0)


def boxkey(r):
    return [round(c, 2) for c in r]


def read_image(d, x):
    item = d.extract_image(x)
    require(item, "Cannot decode this image resource.")
    try:
        img = Image.open(io.BytesIO(item["image"])).convert("RGBA")
    except Exception:
        pix = f.Pixmap(d, x)
        if pix.colorspace is None:
            raise ValueError("This is a stencil mask, not a color image.")
        img = Image.open(io.BytesIO(f.Pixmap(f.csRGB, pix).tobytes("png"))).convert(
            "RGBA"
        )
    if item.get("smask"):
        mask = Image.open(io.BytesIO(d.extract_image(item["smask"])["image"])).convert(
            "L"
        )
        img.putalpha(mask.resize(img.size))
    return img


def image_ref(d, im):
    def plane(s, mode):
        x = allocate(
            d,
            f"<< /Type /XObject /Subtype /Image /Width {im.width} /Height {im.height} /BitsPerComponent 8 /ColorSpace /Device{mode} >>",
        )
        d.update_stream(x, s, compress=True)
        return x

    target = plane(im.convert("RGB").tobytes(), "RGB")
    alpha = im.getchannel("A")
    if alpha.getextrema() != (255, 255):
        d.xref_set_key(target, "SMask", f"{plane(alpha.tobytes(), 'Gray')} 0 R")
    return target


def replace_image(d, x, a):
    if a["operation"] == "Transform" and not (
        a["mirror"]
        or a["flip"]
        or a["angle"]
        or a["crop_percent"]
        or a["opacity"] != 100
    ):
        return None
    im = (
        Image.open(file(a["path"])).convert("RGBA")
        if a["operation"] == "Replace"
        else read_image(d, x)
    )
    z = max(0, min(45, a["crop_percent"])) / 100
    if z:
        w, h = im.size
        dx = int(w * z)
        dy = int(h * z)
        im = im.crop((dx, dy, w - dx, h - dy))
    if a["mirror"]:
        im = ImageOps.mirror(im)
    if a["flip"]:
        im = ImageOps.flip(im)
    if a["angle"]:
        im = im.rotate(-a["angle"], expand=True, resample=Image.Resampling.BICUBIC)
    im.putalpha(
        im.getchannel("A").point(lambda v: v * min(100, max(0, a["opacity"])) / 100)
    )
    return image_ref(d, im)


@dataclass
class Item:
    ident: int
    kind: str
    start: int
    end: int
    ctm: object
    image: int = 0
    box: object = None
    user_id: str = ""

    @property
    def label(self):
        return "Probe" + str(self.ident)

    def lock(self, page):
        return self.user_id or "source:" + json.dumps(
            [page, self.kind, boxkey(self.box)], separators=(",", ":")
        )


class Node:
    def __init__(self, tree, ref, resources, ctm, parents=()):
        self.tree = tree
        self.ref = ref
        self.resources = resources
        self.ops = stream(tree.d.xref_stream(ref))
        self.items = []
        self.forms = {}
        self.top = not parents
        require(
            len(parents) < 32 and ref not in parents,
            "Cyclic or deeply nested artwork cannot be edited.",
        )
        require(len(self.ops.operations) < 350000, "Select a less complex page.")
        xobjs = resolve(resources.get("/XObject", {}))
        stack = tree.stack if self.top else []
        start = None
        path = None
        clip = False
        t, s = tree.d.xref_get_key(ref, "FolioElement")
        self.element = json.loads(s) if t == "string" and len(s) < 2048 else {}
        if not isinstance(self.element, dict):
            self.element = {}

        def mark(kind, lo, hi, x=0):
            item = Item(
                len(tree.items) + 1,
                kind,
                lo,
                hi,
                f.Matrix(ctm),
                x,
                user_id=self.element.get("id", ""),
            )
            self.items.append(item)
            tree.items.append(item)
            require(
                len(tree.items) < 16000,
                "This page has too many individual objects. Work on a smaller section.",
            )

        for idx, (args, op) in enumerate(self.ops.operations):
            if op == b"q":
                stack.append(ctm)
            elif op == b"Q":
                if stack:
                    ctm = stack.pop()
            elif op == b"cm" and len(args) == 6:
                ctm = f.Matrix(*(float(n) for n in args)) * ctm
            elif op == b"BT":
                start = idx
            elif op == b"ET" and start is not None:
                if not any(
                    k == b"Tr" and int(a[0]) >= 4
                    for a, k in self.ops.operations[start:idx]
                ):
                    mark("Text", start, idx)
                start = None
            elif op in (b"m", b"re") and path is None:
                path = idx
            elif op in (b"W", b"W*"):
                clip = True
            elif op in (b"n", b"S", b"s", b"f", b"f*", b"F", b"B", b"B*", b"b", b"b*"):
                if path is not None and op != b"n" and not clip:
                    mark("Path", path, idx)
                path = None
                clip = False
            elif op == b"Do":
                value = xobjs.get(args[0])
                x = getattr(value, "idnum", 0)
                if not x:
                    continue
                obj = resolve(value)
                kind = obj.get("/Subtype")
                if kind == "/Image":
                    mark("Image", idx, idx, x)
                elif kind == "/Form" and tree.d.xref_is_stream(x):
                    local = f.Matrix(
                        *(float(v) for v in obj.get("/Matrix", [1, 0, 0, 1, 0, 0]))
                    )
                    self.forms[idx] = Node(
                        tree,
                        x,
                        resolve(obj.get("/Resources", resources)),
                        local * ctm,
                        parents + (ref,),
                    )
        tree.ctm = ctm

    def emit(self, d, res, changes, probe):
        updates = {}
        childres = None
        if probe:
            props = copied(res.get("/Properties", {}))
        for idx, child in self.forms.items():
            childres = copied(child.resources)
            new = child.emit(d, childres, changes, probe)
            if new is not None:
                d.xref_set_key(new, "Resources", serialize(childres))
                updates[idx] = (idx, [self.draw(res, new)])
        for item in self.items:
            if not probe and item.ident not in changes:
                continue
            lo, hi = item.start, item.end
            ops = self.ops.operations[lo : hi + 1]
            if probe:
                x = allocate(d, "<</Type /OCG /Name (" + item.label + ")>>")
                name = NameObject("/" + self.tree.prefix + str(x))
                props[name] = IndirectObject(x, 0, self.tree.reader)
                res[NameObject("/Properties")] = props
                ops = [([NameObject("/OC"), name], b"BDC"), *ops, ([], b"EMC")]
            else:
                mode, dx, dy, replacement = changes[item.ident]
                if mode == "Delete":
                    if item.kind == "Text":
                        ops = [
                            (a, k)
                            for a, k in ops
                            if k not in (b"Tj", b"TJ", b"'", b'"')
                        ]
                    elif item.kind == "Path":
                        ops = [*ops[:-1], ([], b"n")]
                    else:
                        ops = []
                elif mode in ("Resize","TransformScale"):
                    if mode == "TransformScale":
                        replacement, image = replacement
                        if image:
                            ops = [self.draw(res, image)]
                    b = item.box
                    sx, sy = replacement.width / b.width, replacement.height / b.height
                    transform = f.Matrix(
                        sx,
                        0,
                        0,
                        sy,
                        replacement.x0 - b.x0 * sx,
                        replacement.y0 - b.y0 * sy,
                    )
                    m = item.ctm * transform * ~item.ctm
                    ops = [
                        ([], b"q"),
                        ([FloatObject(v) for v in m], b"cm"),
                        *ops,
                        ([], b"Q"),
                    ]
                else:
                    if replacement:
                        ops = [self.draw(res, replacement)]
                    if dx or dy:
                        x, y = offset(item.ctm, dx, dy)
                        ops = [command(x, y), *ops, command(-x, -y)]
            updates[lo] = (hi, ops)
        if not updates:
            return None
        cursor = 0
        output = []
        for start, (end, ops) in sorted(updates.items()):
            require(
                start >= cursor,
                "Overlapping graphics operations must be edited individually.",
            )
            output.extend(self.ops.operations[cursor:start])
            output.extend(ops)
            cursor = end + 1
        output.extend(self.ops.operations[cursor:])
        new = clone(d, self.ref)
        d.update_stream(new, encoded(output), compress=True)
        if not probe and self.element and self.items:
            item = self.items[0]
            hit = changes.get(item.ident)
            if hit:
                mode, dx, dy, _ = hit
                if mode == "Delete":
                    d.xref_set_key(new, "FolioElement", "null")
                else:
                    props = dict(self.element)
                    v = f.Point(dx, dy)
                    rot = self.tree.page.rotation_matrix
                    v = v * rot - f.Point(0, 0) * rot
                    props["box"] = list(f.Rect(props["box"]) + (v.x, v.y, v.x, v.y))
                    if mode == "TransformScale":
                        props["box"] = list(hit[3][0] * rot)
                    if mode == "Resize":
                        props["box"] = list(hit[3] * rot)
                    if "at" in props:
                        props["at"] = list(f.Point(props["at"]) + v)
                    d.xref_set_key(
                        new, "FolioElement", f.get_pdf_str(json.dumps(props))
                    )
        return new

    def draw(self, res, x):
        objects = copied(res.get("/XObject", {}))
        name = NameObject("/" + self.tree.prefix + str(x))
        objects[name] = IndirectObject(x, 0, self.tree.reader)
        res[NameObject("/XObject")] = objects
        return ([name], b"Do")


class Tree:
    def __init__(self, d, i):
        self.d = d
        self.page = d[i]
        self.index = i
        self.items = []
        self.prefix = "Fo" + os.urandom(6).hex()
        source = F.snap(d)
        self.reader = PdfReader(io.BytesIO(source), strict=False)
        resources = resolve(self.reader.pages[i].get("/Resources", {}))
        self.resources = resources
        self.ctm = self.page.transformation_matrix
        self.stack = []
        self.nodes = [
            Node(self, ref, resources, self.ctm) for ref in self.page.get_contents()
        ]
        # Optional-content labels on a throwaway document let MuPDF measure each
        # operation independently, even when two placements use the same XObject.
        with F.read(source) as probe:
            self.apply(probe, {}, True)
            page = probe[i]
            labels = {item.label: item for item in self.items}

            def bounds(label, b):
                if label not in labels:
                    return
                item = labels[label]
                r = f.Rect(b)
                if r.width < 0.01:
                    r.x1 += 0.01
                if r.height < 0.01:
                    r.y1 += 0.01
                item.box = r if item.box is None else item.box | r

            for kind, b, label in page.get_bboxlog(layers=True):
                if kind == "fill-image":
                    bounds(label, b)
            for t in page.get_texttrace():
                bounds(t["layer"], t["bbox"])
            for t in page.get_drawings():
                bounds(t["layer"], t["rect"])
        self.visible = [
            t for t in self.items if t.box is not None and not t.box.is_empty
        ]

    def apply(self, d, changes, probe=False):
        res = copied(self.resources)
        refs = [node.emit(d, res, changes, probe) or node.ref for node in self.nodes]
        pg = d[self.index]
        d.xref_set_key(pg.xref, "Resources", serialize(res))
        d.xref_set_key(
            pg.xref, "Contents", "[" + " ".join(f"{x} 0 R" for x in refs) + "]"
        )

    def translated(self, a):
        v = f.Point(a.get("dx", 0), a.get("dy", 0))
        rot = self.page.derotation_matrix
        return v * rot - f.Point(0, 0) * rot

    def check(self, items, a):
        require(
            items
            and not any(item.lock(self.index) in a.get("locks", []) for item in items),
            "Select unlocked objects.",
        )

    def move(self, items, a, images=False):
        self.check(items, a)
        dx, dy = self.translated(a)
        mode = a["operation"]
        changes = {}
        for item in items:
            if mode != "Delete":
                dest = item.box + (dx, dy, dx, dy)
                require(
                    dest.intersects(self.page.rect * self.page.derotation_matrix),
                    "Keep the selection on the page.",
                )
            new = (
                replace_image(self.d, item.image, a)
                if images and mode != "Delete"
                else None
            )
            if images and mode != "Delete" and a.get("scale",100) != 100:
                scale = a["scale"]/100
                require(.01 <= scale <= 20, "Choose 1–2000% scale.")
                dest.x1 = dest.x0 + item.box.width * scale
                dest.y1 = dest.y0 + item.box.height * scale
                require((self.page.rect * self.page.derotation_matrix).contains(dest),
                        "Keep the resized image within the page.")
                changes[item.ident] = "TransformScale", dx, dy, (dest, new)
            else:
                changes[item.ident] = mode, dx, dy, new
        self.apply(self.d, changes)
        return pdf(
            self.d,
            "Edited objects.pdf",
            "Check placement, clipping and text flow before applying. Object removal is not a redaction.",
        )


def pictures(d, a):
    page = a["i"]
    tree = Tree(d, page)
    data = [t for t in tree.visible if t.kind == "Image"]
    if "records" not in a:
        info = []
        for t in data:
            x = t.image
            dims = [int(d.xref_get_key(x, key)[1]) for key in ("Width", "Height")]
            info.append([page + 1, x, *dims, t.ident, list(t.box)])
        return rows(
            "Page|Resource|Width|Height|Placement",
            info,
            a["operation"],
            checked=False,
            note="Select placements by their highlighted bounds. Other uses of a shared picture stay unchanged.",
        )
    items = []
    for entry in a["records"]:
        candidates = [
            t
            for t in data
            if t.image == entry[1]
            and (
                t.ident == entry[4]
                if len(entry) > 5
                else max(abs(v - z) for v, z in zip(t.box, entry[-1])) < 0.5
            )
        ]
        require(
            len(candidates) == 1,
            "This picture has no unique placement. Use Edit embedded images to choose a placement.",
        )
        items.append(candidates[0])
    if a["operation"] == "Export":

        def exported(t):
            source = d.extract_image(t.image)
            if source.get("smask"):
                return f"Image-{t.ident}.png", picture(read_image(d, t.image))
            return f"Image-{t.ident}." + source["ext"], source["image"]

        return archive((exported(t) for t in items), "Pictures.zip")
    return tree.move(items, a, True)


def objects(d, a):
    i = a["i"]
    p = d[i]
    tree = Tree(d, i)
    r = rect(p, a, True)
    mode = a["operation"]
    lockset = set(a.get("locks", []))
    items = [t for t in tree.visible if (r + (-0.3, -0.3, 0.3, 0.3)).contains(t.box)]
    if "records" not in a:
        return rows(
            "Page|Type|Number|State",
            [
                [
                    i + 1,
                    t.kind,
                    t.ident,
                    "Locked" if t.lock(i) in lockset else "Available",
                    list(t.box),
                ]
                for t in items
            ],
            mode,
            note="Checked objects move together. Groups inside a clipped picture stay inside the original clipping boundary.",
        )
    chosen = {r[2] for r in a["records"]}
    items = [t for t in items if t.ident in chosen]
    require(items and len(items) == len(chosen), "Select these objects again.")
    if mode in ("Lock", "Unlock"):
        ids = {t.lock(i) for t in items}
        return reply(
            "locks",
            json.dumps(
                sorted(lockset | ids if mode == "Lock" else lockset - ids)
            ).encode(),
        )
    if mode in ("Front", "Back"):
        tree.check(items, a)
        target = []
        allrefs = []
        for node in tree.nodes:
            allrefs.append(node.ref)
            if any(t.ident in chosen for t in node.items):
                require(
                    not node.forms and all(t.ident in chosen for t in node.items),
                    "Select every object in the same graphics stream for stacking.",
                )
                ops = node.ops.operations
                require(
                    ops and ops[0][1] == b"q" and ops[-1][1] == b"Q",
                    "The selected object shares its drawing state with other objects.",
                )
                target.append(node.ref)
        require(
            target
            and set(chosen)
            == {
                t.ident for node in tree.nodes if node.ref in target for t in node.items
            },
            "Nested artwork must be arranged in the original form.",
        )
        rest = [x for x in allrefs if x not in target]
        from manuscript import reorder

        reorder(p, target + rest if mode == "Back" else rest + target)
        return
    return tree.move(items, a)


def resize(d, i, dest, a):
    require(a["xref"], "Inline images cannot be resized separately.")
    tree = Tree(d, i)
    src = a.get("source_box")
    items = [
        t
        for t in tree.visible
        if t.kind == "Image"
        and t.image == a["xref"]
        and (not src or max(abs(u - v) for u, v in zip(t.box, src)) < 0.5)
    ]
    require(
        len(items) == 1,
        "Select one visible picture. This placement is ambiguous or clipped.",
    )
    tree.check(items, a)
    require(
        min(dest.width, dest.height) > 0.5
        and (
            tree.page.rect * tree.page.derotation_matrix + (-0.2, -0.2, 0.2, 0.2)
        ).contains(dest),
        "Choose a size that fits the page.",
    )
    tree.apply(d, {items[0].ident: ("Resize", 0, 0, dest)})
