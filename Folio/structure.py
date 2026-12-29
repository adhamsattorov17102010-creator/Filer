# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read structure in logical order and preserve the existing parent associations."""

from tasks import F, f, io, re, require, rows
from collections import defaultdict
from pypdf import PdfReader
from pypdf.generic import IndirectObject


def resolve(x):
    return x.get_object() if isinstance(x, IndirectObject) else x


def refnum(x):
    return getattr(x, "idnum", 0)


def array(value):
    if value is None:
        return []
    v = resolve(value)
    return v if isinstance(v, list) else [value]


def label(value):
    return "" if value is None else str(value)


def language(value):
    require(
        re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", value),
        "Use a language such as en, uz or en-GB.",
    )
    return f.get_pdf_str(value)


def cell_values(val):
    attrs = [resolve(a) for a in array(val.get("/A"))]
    info = next(
        (x for x in attrs if isinstance(x, dict) and str(x.get("/O")) == "/Table"), {}
    )
    return [
        label(info.get("/Scope")).lstrip("/"),
        str(info.get("/RowSpan", 1)),
        str(info.get("/ColSpan", 1)),
    ]


def cell_attrs(role, scope, rs, cs):
    if role not in ("TH", "TD"):
        return ""
    scope = scope.strip().title() if role == "TH" else ""
    if role == "TH" and not scope:
        scope = "Column"
    require(
        scope in ("", "Row", "Column", "Both"),
        "Use Row, Column or Both as a header scope.",
    )
    dims = []
    for v in (rs, cs):
        raw = str(v or "1").strip() or "1"
        require(
            raw.isdecimal() and 1 <= int(raw) <= 1000,
            "Cell spans must be numbers from 1 to 1,000.",
        )
        dims.append(int(raw))
    return (
        "<< /O /Table"
        + (f" /Scope /{scope}" if scope else "")
        + f" /RowSpan {dims[0]} /ColSpan {dims[1]} >>"
    )


class Tree:
    def __init__(self, d):
        self.nodes = []
        self.by_id = {}
        self.widgets = {}
        self.mcids = defaultdict(dict)
        self.problems = []
        self.pages = {p.xref: p.number + 1 for p in d}
        self.references = set()
        self.seen = set()
        self.root_id = 0
        self.root = {}
        self.roles = {}
        self.reader = PdfReader(io.BytesIO(F.snap(d)), strict=False)
        catalog = self.reader.trailer["/Root"]
        element = catalog.get("/StructTreeRoot")
        self.root_id = refnum(element)
        if not element:
            return
        self.root = resolve(element)
        if not isinstance(self.root, dict):
            self.problems.append("Invalid structure root.")
            self.root = {}
            return
        self.roles = resolve(self.root.get("/RoleMap", {})) or {}
        self.walk(self.root.get("/K"))
        for item in reversed(self.nodes):
            if item["page"] is None:
                item["page"] = next(
                    (x["page"] for x in item["children"] if x["page"]), None
                )

    def walk(self, entries, parent=None, page=None, path=()):
        if len(path) > 80 or len(self.nodes) > 150000:
            require(False, "The structure is unusually large or deeply nested.")
        for j, element in enumerate(array(entries), 1):
            n = refnum(element)
            value = resolve(element)
            if isinstance(value, list):
                self.walk(value, parent, page, path + (j,))
                continue
            if isinstance(value, int):
                if page and parent:
                    self.mcids[page][int(value)] = parent
                continue
            if not isinstance(value, dict):
                continue
            pg = self.pages.get(refnum(value.get("/Pg")), page)
            if str(value.get("/Type", "")) == "/OBJR":
                obj = refnum(value.get("/Obj"))
                if parent and obj:
                    parent["objects"].append(obj)
                    self.widgets[obj] = parent
                continue
            if "/MCID" in value:
                if pg and parent and not value.get("/Stm"):
                    self.mcids[pg][int(value["/MCID"])] = parent
                continue
            if n and n in self.seen:
                self.problems.append(
                    f"Tag {n} is referenced more than once or forms a loop."
                )
                continue
            if n:
                self.seen.add(n)
            role = str(value.get("/S", ""))
            role = str(self.roles.get(role, role)).lstrip("/")
            where = path + (j,)
            node = dict(
                id=n,
                role=role,
                path=where,
                page=pg,
                lang=label(value.get("/Lang")),
                alt=label(value.get("/Alt")),
                text=label(value.get("/ActualText") or value.get("/T")),
                children=[],
                objects=[],
                parent=parent,
                value=value,
                attrs=cell_values(value),
            )
            self.nodes.append(node)
            if parent:
                parent["children"].append(node)
            if n:
                self.by_id[n] = node
            self.walk(value.get("/K"), node, pg, where)

    def describe(self):
        records = []
        for node in self.nodes:
            pg = node["page"] or 1
            path = ".".join(map(str, node["path"]))
            role = "    " * (len(node["path"]) - 1) + (node["role"] or "Unmapped")
            records.append(
                [
                    pg,
                    path,
                    role,
                    node["id"] or "Inline",
                    node["alt"] or node["text"],
                    node["lang"],
                    ", ".join(map(str, node["objects"])),
                ]
            )
        require(records, "No structure entries. Use Suggest tags first.")
        return rows(
            "Page|Order|Tag|Object|Description|Language|Linked objects",
            records,
            note="Logical order follows the tag hierarchy. Double-click a row to visit its page. Inline and container tags may inherit a page from their parent or first child.",
        )

    def parent_map(self):
        found = {}
        visited = set()

        def descend(entry, level=0):
            require(level < 60, "Parent tree exceeds the supported depth.")
            n = refnum(entry)
            if n:
                require(n not in visited, "Invalid loop in the parent tree.")
                visited.add(n)
            node = resolve(entry)
            require(isinstance(node, dict), "Invalid structure parent tree.")
            nums = resolve(node.get("/Nums", []))
            require(len(nums) % 2 == 0, "Incomplete parent mapping.")
            for i in range(0, len(nums), 2):
                key = int(nums[i])
                require(key not in found, "Duplicate parent key.")
                found[key] = nums[i + 1]
            for child in array(node.get("/Kids")):
                descend(child, level + 1)

        if self.root.get("/ParentTree"):
            descend(self.root["/ParentTree"])
        return found


def edit_cell(doc, node, attrs):
    n = node["id"]
    role = node["role"]
    value = node["value"]
    old = node["attrs"]
    if role not in ("TH", "TD") or old == attrs:
        return
    require(n, "Inline cells cannot be rewritten independently.")
    owner = resolve(value.get("/A"))
    require(
        owner is None or (isinstance(owner, dict) and owner.get("/O") == "/Table"),
        "Preserve complex cell attributes. Change only simple table cells here.",
    )
    spec = cell_attrs(role, *attrs)
    if owner:
        safe_keys = {"/O", "/RowSpan", "/ColSpan", "/Scope"}
        if set(map(str, owner)) - safe_keys:
            require(
                False, "This cell has extra associations. Keep its current attributes."
            )
    doc.xref_set_key(n, "A", spec)
