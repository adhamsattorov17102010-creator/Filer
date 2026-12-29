# SPDX-License-Identifier: AGPL-3.0-or-later
"""Flatten selected PDF optional-content groups without rasterizing other artwork."""

import io
from pypdf import PdfReader
from pypdf.generic import ArrayObject, NameObject
from tasks import require, F, pdf
from objectops import copied, serialize, resolve, stream, encoded, clone


def refid(value):
    return getattr(value, "idnum", 0)


def flatten(d, selected):
    selected = set(selected)
    require(
        selected and selected <= d.get_ocgs().keys(),
        "Select at least one existing layer.",
    )
    reader = PdfReader(io.BytesIO(F.snap(d)), strict=False)
    oc = copied(reader.trailer["/Root"]["/OCProperties"])
    default = copied(oc["/D"])
    require(
        not oc.get("/Configs")
        and not default.get("/AS")
        and not default.get("/RBGroups"),
        "This file has alternate or conditional layer configurations. Choose visible artwork output instead.",
    )
    require(
        not any(refid(x) in selected for x in default.get("/Locked", [])),
        "Locked layers cannot be flattened.",
    )
    seen = set()

    def filter_refs(seq):
        out = ArrayObject()
        for entry in resolve(seq):
            if refid(entry) in selected:
                continue
            if isinstance(entry, ArrayObject):
                sub = filter_refs(entry)
                if len(sub):
                    out.append(sub)
            else:
                out.append(entry)
        return out

    # Preserve the content stream of a shared page. Only replace a reference on
    # a page whose resource dictionary identifies one of the chosen groups.
    def rewrite(refs, resources, form=False):
        props = copied(resources.get("/Properties", {}))
        names = {k for k, val in props.items() if refid(val) in selected}
        if not names:
            return None
        for name in names:
            del props[name]
        resources[NameObject("/Properties")] = props
        out = []
        for x in refs:
            ops = stream(d.xref_stream(x)).operations
            changed = False
            for n, (args, op) in enumerate(ops):
                if (
                    op == b"BDC"
                    and len(args) == 2
                    and args[0] == "/OC"
                    and isinstance(args[1], NameObject)
                    and args[1] in names
                ):
                    ops[n] = ([NameObject("/Span")], b"BMC")
                    changed = True
                    seen.add(x)
            if changed:
                if not form:
                    x = clone(d, x)
                d.update_stream(x, encoded(ops))
            out.append(x)
        return out

    count = d.xref_length()
    for x in range(1, count):
        typ = d.xref_get_key(x, "Type")[1]
        require(
            typ != "/OCMD",
            "This file uses conditional membership. Choose visible artwork output instead.",
        )
        if d.xref_get_key(x, "S")[1] == "/SetOCGState":
            raise ValueError(
                "Interactive layer actions are present. Choose visible artwork output instead."
            )
        how, val = d.xref_get_key(x, "OC")
        if how == "xref" and int(val.split()[0]) in selected:
            d.xref_set_key(x, "OC", "null")
            seen.add(x)
        if d.xref_get_key(x, "Subtype")[1] == "/Form" and d.xref_is_stream(x):
            obj = reader.get_object(x)
            res = copied(obj.get("/Resources", {}))
            if rewrite([x], res, True) is not None:
                d.xref_set_key(x, "Resources", serialize(res))
    for i, p in enumerate(d):
        res = copied(reader.pages[i].get("/Resources", {}))
        refs = rewrite(p.get_contents(), res)
        if refs is not None:
            d.xref_set_key(p.xref, "Resources", serialize(res))
            d.xref_set_key(
                p.xref, "Contents", "[" + " ".join(f"{x} 0 R" for x in refs) + "]"
            )
    require(seen, "No supported artwork was found in these layers.")
    for key in ("/ON", "/OFF", "/Order", "/Locked"):
        if key in default:
            default[NameObject(key)] = filter_refs(default[key])
    oc[NameObject("/OCGs")] = filter_refs(oc["/OCGs"])
    oc[NameObject("/D")] = default
    d.xref_set_key(
        d.pdf_catalog(), "OCProperties", serialize(oc) if oc["/OCGs"] else "null"
    )
    return pdf(
        d,
        "Flattened selection.pdf",
        "Selected artwork is permanently visible. Check the remaining layer switches before saving.",
        copy=True,
    )


def transfer(d, selected, name):
    """Reassign marked content and XObject membership, leaving both layers editable."""
    from pypdf.generic import IndirectObject
    layer_ids = d.get_ocgs()
    candidates = [x for x, group in layer_ids.items() if group["name"] == name]
    require(name and len(candidates) == 1, "Enter a unique existing target layer name.")
    dest = candidates[0]
    selected = set(selected)
    require(selected and selected <= layer_ids.keys() and dest not in selected,
            "Check only source layers, excluding the destination.")
    reader = PdfReader(io.BytesIO(F.snap(d)), strict=False)
    settings = reader.trailer["/Root"]["/OCProperties"]
    cfg = settings["/D"]
    require(not settings.get("/Configs") and not cfg.get("/AS") and not cfg.get("/RBGroups")
            and not any(refid(x) in selected | {dest} for x in cfg.get("/Locked",[])),
            "Locked or conditional layer configurations cannot be transferred.")
    hit = False
    for x in range(1, d.xref_length()):
        if d.xref_get_key(x, "Type")[1] == "/OCMD":
            raise ValueError("Conditional memberships cannot be reassigned safely.")
        key, val = d.xref_get_key(x,"OC")
        if key == "xref" and int(val.split()[0]) in selected:
            d.xref_set_key(x, "OC", f"{dest} 0 R")
            hit = True
        if d.xref_get_key(x,"Properties")[0] not in ("dict","xref"):
            continue
        entry = reader.get_object(IndirectObject(x,0,reader))
        props = copied(entry["/Properties"])
        changed = False
        for k, v in list(props.items()):
            if refid(v) in selected:
                props[k] = IndirectObject(dest,0,reader)
                changed = True
        if changed:
            d.xref_set_key(x, "Properties", serialize(props))
            hit = True
    require(hit, "No transferable layer artwork found.")
    return pdf(d, "Transferred.pdf", "Check the destination layer visibility before saving.")
