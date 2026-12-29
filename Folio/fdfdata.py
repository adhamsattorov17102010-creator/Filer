# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read FDF dictionaries in memory. Never follow /F, /A, script or URL entries."""

import io, re
from pypdf.generic import read_object, IndirectObject, NameObject, ArrayObject
from folio import require


class Table:
    strict = False

    def __init__(self, raw):
        require(
            raw.startswith(b"%FDF") and len(raw) <= 64 * 1024**2,
            "Choose an FDF data file under 64 MB.",
        )
        self.source = io.BytesIO(raw)
        self.cache = {}
        self.active = set()
        self.offsets = {
            (int(m[1]), int(m[2])): m.end()
            for m in re.finditer(
                rb"(?m)(?:^|[\r\n])[\t ]*(\d{1,9})\s+(\d{1,6})\s+obj\b\s*", raw
            )
        }
        require(0 < len(self.offsets) <= 100000, "Invalid FDF object table.")
        index = raw.rfind(b"trailer")
        if index >= 0:
            self.source.seek(raw.index(b"<<",index+7))
            trailer = read_object(self.source, self)
            root = self.resolve(trailer.get("/Root"))
        else:
            root = self.get_object(IndirectObject(*next(iter(self.offsets)), self))
        require(
            isinstance(root, dict) and "/FDF" in root, "Missing FDF root dictionary."
        )
        self.data = self.resolve(root.get("/FDF"))
        require(isinstance(self.data, dict), "Missing FDF data.")

    def get_object(self, ref):
        key = (ref.idnum, ref.generation)
        require(
            key in self.offsets and key not in self.active and len(self.active) < 40,
            "Invalid FDF reference.",
        )
        if key not in self.cache:
            pos = self.source.tell()
            self.active.add(key)
            try:
                self.source.seek(self.offsets[key])
                self.cache[key] = read_object(self.source, self)
            finally:
                self.active.remove(key)
                self.source.seek(pos)
        return self.cache[key]

    def resolve(self, v):
        for i in range(20):
            if not isinstance(v, IndirectObject):
                return v
            v = self.get_object(v)
        raise ValueError("Too many nested FDF references.")

    def text(self, obj, k):
        v = self.resolve(obj.get(k, ""))
        if isinstance(v, NameObject):
            return str(v)[1:]
        if isinstance(v, bytes):
            return v.decode("latin1")
        if isinstance(v, (str, float, int)):
            return str(v)
        return ""

    def array(self, obj, k):
        seq = self.resolve(obj.get(k, []))
        require(isinstance(seq, list), "Invalid FDF array.")
        return [self.resolve(item) for item in seq]


def fields(path):
    t = Table(path.read_bytes())
    result = {}

    def visit(obj, prefix, depth):
        require(
            isinstance(obj, dict) and depth < 30, "Invalid or nested field reference."
        )
        node = t.text(obj, "/T")
        name = ".".join(x for x in (prefix, node) if x)
        if name and "/V" in obj:
            result[name] = t.text(obj, "/V")
        for child in t.array(obj, "/Kids"):
            visit(child, name, depth + 1)

    for obj in t.array(t.data, "/Fields"):
        visit(obj, "", 0)
    return result
