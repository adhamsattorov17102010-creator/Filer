# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read existing structure tags and flag potential missing glyphs in a saved copy."""

import io, re, sys
from collections import defaultdict
from tasks import F


def missing(doc):
    problem = defaultdict(set)
    unavailable = []
    for page in doc:
        if len(doc) > 16 and page.number % 10 == 0:
            print(
                "@progress Checking page",
                page.number + 1,
                "of",
                len(doc),
                file=sys.stderr,
                flush=True,
            )
        try:
            for t in page.get_texttrace():
                if t["type"] == 3:
                    continue
                for code, gid, _, _ in t["chars"]:
                    if code in (0, 65533) or (
                        gid == 0 and 32 < code <= 0x10FFFF and not chr(code).isspace()
                    ):
                        problem[page.number + 1].add(t["font"])
                        break
        except Exception:
            unavailable.append(page.number + 1)
    result = []

    def names(items):
        return ", ".join(map(str, list(items)[:8])) + (
            " and more" if len(items) > 8 else ""
        )

    if problem:
        fonts = sorted(set().union(*problem.values()))
        result.append(
            "Some characters may be missing or have no text mapping. Review page(s) "
            + names(problem)
            + " and the fonts "
            + names(fonts)
            + "."
        )
    if unavailable:
        result.append(
            "The font check could not read page(s) " + names(unavailable) + "."
        )
    return result


def headings(doc):
    if doc.xref_get_key(doc.pdf_catalog(), "StructTreeRoot")[0] == "null":
        return []
    from pypdf import PdfReader
    from pypdf.generic import IndirectObject

    reader = PdfReader(io.BytesIO(F.snap(doc)), strict=False)

    def obj(x):
        return x.get_object() if isinstance(x, IndirectObject) else x

    root = reader.trailer["/Root"]["/StructTreeRoot"]
    roles = obj(root.get("/RoleMap", {}))
    lookup = {p.indirect_reference.idnum: i for i, p in enumerate(reader.pages)}
    tags = defaultdict(dict)
    seen = set()

    def walk(value, page=None, heading=None, depth=0):
        if depth > 60 or len(seen) > 150000:
            return
        if isinstance(value, IndirectObject):
            if value.idnum in seen:
                return
            seen.add(value.idnum)
        value = obj(value)
        if isinstance(value, list):
            for v in value:
                walk(v, page, heading, depth + 1)
        elif isinstance(value, int):
            if heading and page is not None:
                tags[page][int(value)] = heading
        elif isinstance(value, dict):
            if "/Pg" in value:
                page = lookup.get(getattr(value.get("/Pg"), "idnum", 0))
            role = str(value.get("/S", ""))
            role = str(roles.get(role, role))
            if re.fullmatch(r"/H[1-6]?", role):
                heading = (
                    int(role[-1]) if role[-1].isdigit() else 1,
                    str(value.get("/ActualText") or value.get("/T") or ""),
                )
            if "/MCID" in value and heading and page is not None:
                tags[page][int(value["/MCID"])] = heading
            walk(value.get("/K"), page, heading, depth + 1)

    walk(root.get("/K"))
    output = []
    for i, p in enumerate(reader.pages):
        selected = tags.get(i, {})
        stack = []
        groups = {}
        props = obj(obj(p.get("/Resources", {})).get("/Properties", {}))

        def before(op, args, *_):
            if op == b"EMC":
                if stack:
                    stack.pop()
            elif op in (b"BMC", b"BDC"):
                entry = stack[-1] if stack else None
                if len(args) == 2:
                    info = (
                        args[1]
                        if isinstance(args[1], dict)
                        else obj(props.get(args[1], {}))
                    )
                    mcid = info.get("/MCID") if isinstance(info, dict) else None
                    role = str(args[0])
                    direct = re.fullmatch(r"/H([1-6])", role)
                    if mcid in selected or direct:
                        level, label = selected.get(
                            mcid, (int(direct[1]) if direct else 1, "")
                        )
                        entry = len(groups)
                        groups[entry] = (level, label, [])
                stack.append(entry)

        def visit(text, *_):
            if stack and stack[-1] is not None and text.strip():
                groups[stack[-1]][2].append(text)

        p.extract_text(visitor_operand_before=before, visitor_text=visit)
        for level, title, parts in groups.values():
            title = " ".join((title or "".join(parts)).split())
            if title and len(title) <= 320:
                output.append(
                    [min(level, 1 + output[-1][0] if output else 1), title, i + 1]
                )
    return output
