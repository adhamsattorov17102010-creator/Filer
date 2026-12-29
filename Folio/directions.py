# SPDX-License-Identifier: AGPL-3.0-or-later
"""Parse only local document instructions and build a reviewable plan of exact matches."""

import re
from tasks import f, F, require, rows, pdf, rmtext, place, rgb, defaultdict
from inspectpdf import found, redact

COLORS = {
    "blue": "#1659b5",
    "green": "#15845b",
    "red": "#ba2d40",
    "black": "#111111",
    "orange": "#dc7200",
    "purple": "#7c43b9",
    "yellow": "#ffdf52",
    "pink": "#ff95b4",
    "cyan": "#51daf8",
    "gray": "#64686b",
    "grey": "#64686b",
}
RANGE = r"(?:odd|even|all|current|\d+(?:\s*-\s*\d+)?(?:\s*,\s*\d+(?:\s*-\s*\d+)?)*)"
PLAIN = {"bold", "italic", "uppercase", "lowercase", "title case"}
MARKS = {"highlight", "underline", "strike out", "squiggly underline"}


def stripq(v):
    v = v.strip()
    if len(v) > 1 and v[0] in "\"'" and v[0] == v[-1]:
        v = v[1:-1]
    require(v.strip(), "Choose nonempty text.")
    return v


def pages(d, raw, options):
    allowed = F.pages(options.get("pages", ""), len(d))
    if raw:
        raw = raw.casefold().strip()
        requested = [options["i"]] if raw == "current" else F.pages(raw, len(d))
        requested = set(requested)
        allowed = [p for p in allowed if p in requested]
        require(
            allowed,
            "The instruction and Pages field do not include any of the same pages.",
        )
    return allowed


def commands(line):
    s = line.strip().translate(str.maketrans("“”–—", '""--'))
    s = re.sub(r"^(?:(?:can|could|would) you\s+)?(?:please\s+)?", "", s, flags=re.I)
    s = re.sub(r'(?<=")\.$', "", s)
    require(s and s.count('"') % 2 == 0, "Check your quotation marks.")
    scope = None
    match = re.search(
        r"\s+(?:on|in|from|across)\s+(?:the\s+)?(?:pages?\s+)?("
        + RANGE
        + r")(?:\s+pages?)?\.?$",
        s,
        re.I,
    )
    if match and (
        re.search(r"\bpages?\b", match[0], re.I)
        or match[1].lower() in ("all", "current", "even", "odd")
    ):
        scope = match[1]
        s = s[: match.start()].strip()
    prefix = re.match(r"^(?:on\s+)?pages?\s+(" + RANGE + r")\s*[:,]\s*", s, re.I)
    if prefix:
        require(not scope, "Use a single page range per instruction.")
        scope = prefix[1]
        s = s[prefix.end() :]
    turn = re.fullmatch(
        r"(?:rotate|turn)(?:\s+(?:the\s+)?(?:pages?\s+)?("
        + RANGE
        + r"))?(?:\s+(?:by\s+)?(left|right|clockwise|counterclockwise|counter-clockwise|90|180|270)(?:\s+degrees?)?)?\.?",
        s,
        re.I,
    )
    if turn:
        require(not (scope and turn[1]), "Use one page range.")
        angle = {
            "left": 270,
            "counterclockwise": 270,
            "counter-clockwise": 270,
            "180": 180,
            "270": 270,
        }.get((turn[2] or "").lower(), 90)
        return "rotate", "", str(angle), scope or turn[1]
    replacement = re.fullmatch(
        r'(?:replace|change|swap)\s+(?:(?:all\s+)?(?:occurrences|instances)\s+of\s+)?("[^"]+"|.+?)\s+(?:with|to|for|into)\s+(.+)',
        s,
        re.I,
    )
    if replacement:
        return "replace", stripq(replacement[1]), stripq(replacement[2]), scope
    mark = re.fullmatch(
        r"(highlight|underline|squiggly underline|strike out|strike through|strikethrough|redact|black out|bold|italicize|capitalize|uppercase|lowercase|title case|make|color|colour)\s+(.+)",
        s,
        re.I,
    )
    require(
        mark,
        'Try replace "A" with "B", highlight "iron" in blue, make "Unit" bold or rotate pages 2-4 left.',
    )
    op = mark[1].lower()
    op = {
        "black out": "redact",
        "strikethrough": "strike out",
        "strike through": "strike out",
        "italicize": "italic",
        "capitalize": "uppercase",
        "colour": "color",
    }.get(op, op)
    target = mark[2].strip()
    arg = ""
    if op in MARKS or op in ("color", "make"):
        code = re.search(
            r"\s+(?:(?:in|to)\s+)?(#[a-fA-F\d]{6}|[A-Za-z]+|title case)$", target, re.I
        )
        if code and (op in ("color", "make") or re.match(r"\s+in\s+", code[0], re.I)):
            val = code[1].lower()
            if op == "make" and val in PLAIN:
                op = val
            else:
                require(
                    val in COLORS or val.startswith("#"),
                    "Choose a color name or a six-digit hex color.",
                )
                arg = COLORS.get(val, val)
                if op == "make":
                    op = "color"
            target = target[: code.start()]
        else:
            require(op not in ("make", "color"), "Specify a text effect or color.")
    if op == "redact" and not target.startswith(('"', "'")):
        name = re.sub(r"^all\s+", "", target.lower())
        group = {
            "email": "Email",
            "emails": "Email",
            "email addresses": "Email",
            "phone numbers": "Phone",
            "phones": "Phone",
            "credit card numbers": "Card-like number",
            "card numbers": "Card-like number",
            "identifiers": "Identifier",
        }.get(name)
        if group:
            return "redact", name, group, scope
    return op, stripq(target), arg, scope


def plan(d, a):
    requests = [commands(s) for s in a["prompt"].splitlines() if s.strip()]
    require(1 <= len(requests) <= 20, "Use one instruction per line, up to 20 lines.")
    sensitive = any(k == "redact" for k, *rest in requests)
    require(
        not sensitive or all(k == "redact" for k, *rest in requests),
        "Review redactions separately from ordinary edits. Use only redaction instructions together.",
    )
    actions = []
    for k, target, arg, scope in requests:
        selection = pages(d, scope, a)
        if k == "rotate":
            actions.extend(
                [
                    [
                        i + 1,
                        k,
                        str(d[i].rotation) + "°",
                        str((d[i].rotation + int(arg)) % 360) + "°",
                        0,
                        "",
                        arg,
                        None,
                    ]
                    for i in selection
                ]
            )
            continue
        option = dict(
            pages=",".join(str(i + 1) for i in selection),
            find=target,
            match_case=a.get("match_case", False),
            mode="Literal",
        )
        if k == "redact" and arg:
            option["mode"] = arg
        elif a.get("whole_word"):
            option.update(
                mode="Regular expression",
                find=r"(?<!\w)" + re.escape(target) + r"(?!\w)",
            )
        count = len(actions)
        for i, m, r, span in found(d, option):
            require(
                len(actions) < 5000, "More than 5,000 matches. Narrow the selection."
            )
            result = {
                "uppercase": m.upper(),
                "lowercase": m.lower(),
                "title case": m.title(),
                "redact": "Remove content",
            }.get(k, arg or k)
            actions.append(
                [
                    i + 1,
                    k,
                    m,
                    result,
                    float(span["size"]),
                    f"#{int(span['color']) & 0xFFFFFF:06x}",
                    arg,
                    list(r),
                ]
            )
        require(
            len(actions) > count,
            "No matching text for "
            + target[:80]
            + ". Check the page range or run OCR first.",
        )
    note = "Only checked changes are previewed. Each instruction uses the original text. Apply overlapping changes in separate steps."
    if sensitive:
        note = "Inspect each match. Redactions remove content. Preview and save only as a separate copy."
        if a.get("clean_after_redaction", True):
            note += " Document cleanup also resets fields and removes attachments, hidden text, scripts and metadata across the entire PDF."
    return rows(
        "Page|Change|Original|Proposed",
        actions,
        "Preview changes",
        note=note,
        keepFiltered=True,
    )


def apply(d, a):
    if "records" not in a:
        return plan(d, a)
    edits = a["records"]
    require(edits, "Select at least one change.")
    chosen = sorted({r[0] for r in edits})
    if any(r[1] == "redact" for r in edits):
        require(
            all(r[1] == "redact" for r in edits),
            "Separate redactions from ordinary edits.",
        )
        options = dict(
            records=[[r[0], r[2], "", r[-1]] for r in edits],
            strip_extras=a.get("clean_after_redaction", True),
            color="#111111",
        )
        meta, data = redact(d, options)
        meta["changed"] = chosen
        return meta, data
    groups = defaultdict(list)
    for r in edits:
        groups[r[0]].append(r)
    for n, ops in groups.items():
        p = d[n - 1]
        turns = [r for r in ops if r[1] == "rotate"]
        require(len(turns) <= 1, "Choose one rotation per page.")
        changes = [r for r in ops if r[1] in PLAIN or r[1] in ("color", "replace")]
        boxes = []
        for row in changes:
            rect = f.Rect(row[-1])
            for other in boxes:
                require(
                    (rect & other).get_area()
                    <= 0.02 * min(rect.get_area(), other.get_area()),
                    "Two text edits overlap. Choose one change for this text.",
                )
            boxes.append(rect)
        if boxes:
            rmtext(p, boxes)
        for pg, op, s, value, size, color, arg, box in ops:
            if op in MARKS:
                an = {
                    "highlight": p.add_highlight_annot,
                    "underline": p.add_underline_annot,
                    "strike out": p.add_strikeout_annot,
                    "squiggly underline": p.add_squiggly_annot,
                }[op](f.Rect(box))
                if arg:
                    an.set_colors(stroke=rgb(arg))
                    an.update()
            elif op != "rotate":
                require(
                    op in PLAIN or op in ("color", "replace"), "Unsupported request."
                )
                style = {"bold": "font-weight:bold", "italic": "font-style:italic"}.get(
                    op, ""
                )
                result = s if op in ("color", "bold", "italic") else value
                place(
                    p,
                    f.Rect(box),
                    result,
                    size,
                    arg if op == "color" else color,
                    extra=style,
                )
        if turns:
            p.set_rotation((p.rotation + int(turns[0][-2])) % 360)
    return pdf(
        d,
        "Proposed edits.pdf",
        "Compare against the original before applying. Text is refitted into the selected boxes and may use a substitute font.",
        changed=chosen,
    )
