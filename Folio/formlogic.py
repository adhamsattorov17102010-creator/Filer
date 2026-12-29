# SPDX-License-Identifier: AGPL-3.0-or-later
"""Declarative local form rules. Nothing here evaluates document code."""

from decimal import Decimal, InvalidOperation, localcontext
import datetime, json, math, re
from folio import f, require

CALCS = (
    "Sum",
    "Product",
    "Average",
    "Difference",
    "Divide",
    "Minimum",
    "Maximum",
    "Percent",
)
CHECKS = ("Date", "Number range", "Email")
KEY = "FolioRuleBook"


def book(d):
    typ, s = d.xref_get_key(d.pdf_catalog(), KEY)
    if typ == "null":
        return {"enabled": True, "items": []}
    require(
        typ == "string" and len(s) <= 256000,
        "Invalid local form data. Clear local rules before editing.",
    )
    obj = json.loads(s)
    require(
        isinstance(obj, dict)
        and isinstance(obj.get("enabled"), bool)
        and isinstance(obj.get("items"), list)
        and len(obj["items"]) <= 300,
        "Invalid local form rules.",
    )
    for rule in obj["items"]:
        require(
            isinstance(rule, dict)
            and rule.get("mode") in CALCS + CHECKS
            and isinstance(rule.get("target"), str)
            and isinstance(rule.get("inputs"), list)
            and len(rule["inputs"]) <= 200
            and all(isinstance(x, str) for x in rule["inputs"])
            and type(rule.get("decimals")) == int
            and 0 <= rule["decimals"] <= 10,
            "Unsupported local form rule.",
        )
    return obj


def save(d, data):
    encoded = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    require(
        len(encoded) <= 256000 and len(data["items"]) <= 300,
        "Too many rules in this form.",
    )
    d.xref_set_key(
        d.pdf_catalog(), KEY, f.get_pdf_str(encoded) if data["items"] else "null"
    )


def order(items):
    byname = {rule["target"]: rule for rule in items if rule["mode"] in CALCS}
    require(
        len(byname) == sum(rule["mode"] in CALCS for rule in items),
        "A target can have only one calculation.",
    )
    plan = []
    while byname:
        ready = [
            k
            for k, r in byname.items()
            if all(source not in byname for source in r["inputs"])
        ]
        require(
            ready, "These fields depend on each other in a cycle. Change the inputs."
        )
        for name in ready:
            plan.append(byname.pop(name))
    return plan


def number(value, name):
    s = str(value).strip() or "0"
    require(
        len(s) <= 96
        and bool(re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", s)),
        f"Enter a number in {name} using a decimal point.",
    )
    v = Decimal(s)
    require(
        v.is_finite() and abs(v) < Decimal("1e35"), f"The value in {name} is too large."
    )
    return v


def calc(rule, vals):
    mode = rule["mode"]
    with localcontext() as context:
        context.prec = 80
        ns = [number(vals[k], k) for k in rule["inputs"]]
        require(ns, "Select at least one input field.")
        if mode in ("Difference", "Divide", "Percent"):
            require(len(ns) == 2, "This calculation needs two input fields.")
        if mode == "Sum":
            result = sum(ns)
        elif mode == "Average":
            result = sum(ns) / len(ns)
        elif mode == "Product":
            result = math.prod(ns)
        elif mode == "Minimum":
            result = min(ns)
        elif mode == "Maximum":
            result = max(ns)
        elif mode == "Difference":
            result = ns[0] - ns[1]
        else:
            if not str(vals[rule["inputs"][1]]).strip():
                return ""
            require(ns[1] != 0, "Division by zero. Change the second input.")
            result = ns[0] / ns[1] * (100 if mode == "Percent" else 1)
        require(abs(result) < Decimal("1e35"), "The calculated result is too large.")
        return f"{result:.{rule['decimals']}f}"


def check(rule, vals):
    name = rule["target"]
    value = vals[name].strip()
    mode = rule["mode"]
    if not value:
        return
    if mode == "Date":
        try:
            if datetime.date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except ValueError:
            raise ValueError(f"Enter a valid date in {name} using yyyy-mm-dd.")
    if mode == "Email":
        require(
            len(value) <= 254
            and re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", value),
            f"Check the email address in {name}.",
        )
    if mode == "Number range":
        lo = number(rule["minimum"], name)
        hi = number(rule["maximum"], name)
        require(
            lo <= number(value, name) <= hi, f"{name} must be between {lo} and {hi}."
        )


def values(d):
    from formsplus import widgets

    vals = {}
    for p, w in widgets(d):
        if w.field_type in (1, 6) or w.field_flags & 8192:
            continue
        text = str(w.field_value or "")
        if w.field_type == 5 and text == "Off" and w.field_name in vals:
            continue
        if w.field_type == 5 and text != "Off":
            kind, display = d.xref_get_key(w.xref, "FolioChoice")
            if kind == "string":
                text = display
        vals[w.field_name] = text
    return vals


def refresh(d, changed=None, force=False):
    from formsplus import fill
    import formqr

    current = book(d)
    if not current["items"] and not formqr.enabled(d):
        return
    vals = values(d)
    if current["enabled"] or force:
        rules = current["items"]
        updates = {}
        affected = set(changed or ())
        for rule in order(rules):
            field = rule["target"]
            if (
                changed is not None
                and field not in affected
                and not any(v in affected for v in rule["inputs"])
            ):
                continue
            require(
                field in vals and all(n in vals for n in rule["inputs"]),
                "A calculated field is missing. Update or remove its local rule.",
            )
            result = calc(rule, vals)
            if result != vals[field]:
                vals[field] = result
                updates[field] = result
            affected.add(field)
        for rule in rules:
            name = rule["target"]
            if rule["mode"] in CHECKS and (changed is None or name in affected):
                require(name in vals, f"The validated field {name} is missing.")
                check(rule, vals)
        if updates:
            fill(d, updates, recalculate=False, calculated=True)
    if formqr.enabled(d):
        formqr.refresh(d, vals)


def define(d, a):
    from formsplus import widgets

    op = a["mode"]
    target = a["target"].strip()
    current = book(d)
    items = current["items"]
    vals = values(d)
    require(target in vals, "Choose a non-password form field.")
    inputs = (
        [n.strip() for n in a.get("inputs", "").split(",") if n.strip()]
        if op in CALCS
        else []
    )
    require(
        len(inputs) <= 200 and all(n in vals for n in inputs),
        "Choose valid field names.",
    )
    require(
        op in CALCS + CHECKS and target not in inputs,
        "The target cannot be its own input.",
    )
    prec = int(a.get("decimals", 2))
    require(0 <= prec <= 10, "Choose between 0 and 10 decimal places.")
    rule = dict(
        mode=op,
        target=target,
        inputs=inputs,
        minimum=a.get("minimum", 0),
        maximum=a.get("maximum", 100),
        decimals=prec,
    )
    if op == "Number range":
        require(rule["minimum"] <= rule["maximum"], "Minimum must be at most maximum.")
    if op in CALCS:
        require(
            all(w.field_type == 7 for p, w in widgets(d) if w.field_name == target),
            "Use a text field to show a calculation.",
        )
        calc(rule, vals)
    items[:] = [
        x
        for x in items
        if not (x["target"] == target and (x["mode"] in CALCS) == (op in CALCS))
    ]
    items.append(rule)
    order(items)
    save(d, current)
    refresh(d, force=True)


def status(d):
    data = book(d)
    lines = [
        "Automatic calculation and validation are "
        + ("on" if data["enabled"] else "paused")
        + ".",
        "",
    ]
    for i, r in enumerate(order(data["items"]), 1):
        lines.append(
            f"{i}. {r['target']} = {r['mode']} ({', '.join(r['inputs'])})   ·   {r['decimals']} decimal places"
        )
    for r in data["items"]:
        if r["mode"] in CHECKS:
            detail = (
                f"   {r['minimum']} to {r['maximum']}"
                if r["mode"] == "Number range"
                else ""
            )
            lines.append(r["target"] + "   ·   " + r["mode"] + detail)
    return "\n".join(lines) if data["items"] else "No local rules on this form."


def control(d, a):
    op = a["action"]
    if op == "Remove all local rules":
        return save(d, {"enabled": True, "items": []})
    data = book(d)
    if op in ("Pause", "Resume"):
        data["enabled"] = op == "Resume"
    elif op.startswith("Remove"):
        before = len(data["items"])
        data["items"] = [
            r
            for r in data["items"]
            if not (
                r["target"] == a["target"]
                and (r["mode"] in CALCS) == (op == "Remove calculation")
            )
        ]
        require(len(data["items"]) != before, "No matching rule for that field.")
    save(d, data)
    if op in ("Resume", "Recalculate"):
        refresh(d, force=True)
