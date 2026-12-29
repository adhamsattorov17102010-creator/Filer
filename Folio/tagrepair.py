# SPDX-License-Identifier: AGPL-3.0-or-later
"""Incremental tag additions and sibling order edits on the working copy."""

from tasks import f, io, rows, require
from structure import Tree, array, refnum, resolve, language, edit_cell, cell_attrs
from pypdf.generic import NullObject


def encoded(value):
    buf = io.BytesIO()
    value.write_to_stream(buf)
    return buf.getvalue().decode("latin1")


class State:
    def __init__(self, d, tree):
        self.doc = d
        self.tree = tree
        self.root = tree.root_id if tree else d.get_new_xref()
        if not tree:
            d.update_object(self.root, "<< /Type /StructTreeRoot >>")
        self.kids = []
        self.anchor = self.root
        self.positions = []
        self.numbers = []
        self.previous = {}
        self.taken = set()
        self.nextkey = 0
        if tree:
            prior = array(tree.root.get("/K"))
            if len(prior) == 1:
                container = tree.by_id.get(refnum(prior[0]))
                if container and container["role"] == "Document":
                    self.anchor = container["id"]
                    prior = array(container["value"].get("/K"))
            self.kids = [encoded(v) for v in prior]
            self.positions = [
                tree.by_id.get(refnum(v), {}).get("page") or 0 for v in prior
            ]
            self.previous = tree.parent_map()
            self.numbers.extend((n, encoded(v)) for n, v in self.previous.items())
            self.nextkey = max(
                int(tree.root.get("/ParentTreeNextKey", 0)),
                max(self.previous, default=-1) + 1,
            )
        for p in d:
            value = d.xref_get_key(p.xref, "StructParents")[1]
            if value.isdigit():
                self.nextkey = max(self.nextkey, int(value) + 1)

    def allocate(self):
        n = self.nextkey
        self.nextkey += 1
        return n

    def page(self, p):
        typ, raw = self.doc.xref_get_key(p.xref, "StructParents")
        if self.tree and typ == "int":
            key = int(raw)
            require(
                key in self.previous and key not in self.taken,
                "The page has a missing or shared parent array. Inspect its structure before appending.",
            )
            values = resolve(self.previous[key])
            require(
                isinstance(values, list)
                and all(refnum(e) or isinstance(e, NullObject) for e in values),
                "Cannot extend this parent mapping safely.",
            )
            refs = [encoded(e) for e in values]
            self.taken.add(key)
        else:
            key = self.allocate()
            refs = []
        if self.tree:
            for i, node in self.tree.mcids[p.number + 1].items():
                require(
                    0 <= i < len(refs) and refnum(values[i]) == node["id"],
                    "A content ID points to a different parent. Resolve the tag association first.",
                )
        self.start = len(self.kids)
        self.pg = p.number + 1
        return key, refs

    def mapping(self, key, refs):
        # Preserve the existing relative order. Place additions before the next page.
        added = self.kids[self.start :]
        del self.kids[self.start :]
        last = max(
            (i + 1 for i, v in enumerate(self.positions) if v == self.pg), default=0
        )
        slot = last or next(
            (i for i, v in enumerate(self.positions) if v > self.pg), self.start
        )
        self.kids[slot:slot] = added
        self.positions[slot:slot] = [self.pg] * len(added)
        self.numbers[:] = [(i, v) for i, v in self.numbers if i != key]
        self.numbers.append((key, "[" + " ".join(refs) + "]"))

    def save(self, a):
        d = self.doc
        cat = d.pdf_catalog()
        require(self.kids, "Include at least one semantic tag.")
        parent = d.get_new_xref()
        d.update_object(
            parent,
            "<< /Nums ["
            + " ".join(str(k) + " " + v for k, v in sorted(self.numbers))
            + "] >>",
        )
        d.xref_set_key(self.anchor, "K", "[" + " ".join(self.kids) + "]")
        d.xref_set_key(self.root, "ParentTree", f"{parent} 0 R")
        d.xref_set_key(self.root, "ParentTreeNextKey", str(self.nextkey))
        if not self.tree:
            d.xref_set_key(cat, "StructTreeRoot", f"{self.root} 0 R")
        if not self.tree or d.xref_get_key(cat, "Lang")[0] == "null":
            d.xref_set_key(cat, "Lang", language(a["language"].strip()))
        kind, info = d.xref_get_key(cat, "MarkInfo")
        if kind == "xref":
            d.xref_set_key(int(info.split()[0]), "Marked", "true")
        else:
            d.xref_set_key(cat, "MarkInfo/Marked", "true")


def revise(d, a):
    tree = Tree(d)
    records = []
    values = {}
    parents = {}
    for node in tree.nodes:
        n = node["id"]
        if not n:
            continue
        parent = refnum(node["value"].get("/P"))
        vals = [
            n,
            str(node["value"].get("/S", "")).lstrip("/"),
            node["alt"],
            node["lang"],
            parent,
            str(node["path"][-1]),
            node["page"] or "",
            *(node["attrs"] if node["role"] in ("TH", "TD") else ["", "", ""]),
        ]
        records.append(vals)
        values[n] = vals
        parents[n] = parent
    require(records, "Use Suggest tags to create a structure before editing.")
    if "records" not in a:
        return rows(
            "Object|Role|Description|Language|Parent|Order|Page|Header scope|Row span|Column span",
            records,
            "Preview changes",
            editable=[1, 2, 3, 5, 7, 8, 9],
            keepFiltered=True,
            note="Edit sibling order within a parent. Use TH and TD for cell roles and Row, Column or Both for header scope. Use the description for figure alternatives or form tooltips. Keep other container roles.",
        )
    text_roles = "H H1 H2 H3 H4 H5 H6 P Span Quote BlockQuote Code Note Caption".split()
    swaps = {}
    for item in a["records"]:
        n, role, alt, lang, parent, order, pg, scope, rs, cs = item
        require(n in values, "Tag is no longer present.")
        old = values[n]
        if item == old:
            continue
        node = tree.by_id[n]
        if role != old[1]:
            if role in ("TH", "TD") and old[1] in ("TH", "TD"):
                node["role"] = role
                node["attrs"] = ["-", "", ""]
            else:
                require(
                    old[1] in text_roles and role in text_roles,
                    "Change text roles or TH and TD cells only.",
                )
            d.xref_set_key(n, "S", "/" + role)
        if node["role"] in ("TH", "TD"):
            edit_cell(d, node, [scope, rs, cs])
        else:
            require(not (scope or rs or cs), "Only TH and TD accept table attributes.")
        if alt != old[2]:
            d.xref_set_key(n, "Alt", f.get_pdf_str(alt) if alt else "null")
            if node["role"] == "Form":
                require(alt.strip(), "Give the field a meaningful description.")
                for obj in node["objects"]:
                    if d.xref_get_key(obj, "Subtype")[1] == "/Widget":
                        d.xref_set_key(obj, "TU", f.get_pdf_str(alt))
        if lang != old[3]:
            d.xref_set_key(n, "Lang", language(lang) if lang else "null")
        if order != old[5]:
            require(
                parent
                and parents[n] == parent
                and str(order).isdecimal()
                and int(order) > 0,
                "Order must be a positive position within a parent.",
            )
            swaps.setdefault(parent, {})[n] = int(order)
    for parent, changes in swaps.items():
        value = tree.root if parent == tree.root_id else tree.by_id[parent]["value"]
        entries = list(array(value.get("/K")))
        keys = [refnum(e) for e in entries]
        require(
            all(k and k in tree.by_id for k in keys) and set(changes) <= set(keys),
            "This parent mixes inline content and tags. Preserve its original order.",
        )
        positions = [changes.get(k, j) for j, k in enumerate(keys, 1)]
        require(
            len(positions) == len(set(positions)),
            "Give each sibling a distinct order. To swap two, edit both positions.",
        )
        d.xref_set_key(
            parent,
            "K",
            "["
            + " ".join(
                encoded(e)
                for _, e in sorted(zip(positions, entries), key=lambda z: z[0])
            )
            + "]",
        )
    if a["title"].strip():
        d.set_metadata({**d.metadata, "title": a["title"].strip()})
    if a["language"].strip():
        d.xref_set_key(d.pdf_catalog(), "Lang", language(a["language"].strip()))
