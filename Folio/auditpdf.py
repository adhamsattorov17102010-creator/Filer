# SPDX-License-Identifier: AGPL-3.0-or-later
"""Object-level findings. Every proposed change needs deliberate selection and a PDF preview."""

from tasks import f, require, rows, output, pdf, Path, ids, io, re, sys
from structure import Tree, resolve, refnum, language
import csv


def scan(d, a):
    kind = a["profile"]
    selected = ids(d, a)
    target = set(i + 1 for i in selected)
    issues = []
    fixes = []

    def finding(pg, priority, category, obj, problem, action, box=None, fix=None):
        if pg and pg not in target:
            return
        num = pg or selected[0] + 1
        rect = list(box) if box is not None else None
        issues.append([num, priority, category, str(obj), problem, action, rect])
        if fix is not None:
            key, xref, value = fix
            fixes.append([num, category, str(obj), problem, value, key, xref, rect])

    cat = d.pdf_catalog()
    access = kind != "Print"
    printing = kind != "Accessibility"
    min_dpi = int(a.get("minimum_dpi", 145))
    line = float(a["minimum_width"])
    if printing:
        require(
            30 <= min_dpi <= 1200 and 0 < line <= 5,
            "Choose 30–1,200 DPI and a line width above 0 and up to 5 pt.",
        )
    tree = None
    tagged = False
    if access:
        if not (d.metadata.get("title") or "").strip():
            finding(
                None,
                "Fix",
                "Document",
                cat,
                "Missing document title",
                "Enter a meaningful title.",
                fix=(
                    "Title",
                    cat,
                    a.get("title", "").strip() or Path(a.get("name", "")).stem,
                ),
            )
        if d.xref_get_key(cat, "ViewerPreferences/DisplayDocTitle")[1] != "true":
            finding(
                None,
                "Review",
                "Document",
                cat,
                "Title display is disabled",
                "Show the title in the reader window.",
                fix=("DisplayTitle", cat, "Show title"),
            )
        t, v = d.xref_get_key(cat, "Lang")
        if t != "string" or not re.fullmatch(r"[A-Za-z]{2,8}(-[a-zA-Z0-9]{1,8})*", v):
            finding(
                None,
                "Fix",
                "Language",
                cat,
                "Missing or invalid document language",
                "Set the language of the main text.",
                fix=("Lang", cat, a["language"]),
            )
        if d.xref_get_key(cat, "StructTreeRoot")[0] == "null":
            finding(
                None,
                "Fix",
                "Structure",
                cat,
                "No tag tree",
                "Run Suggest tags, then check the reading order.",
            )
        else:
            try:
                tree = Tree(d)
                tagged = bool(tree.nodes)
                if not tagged:
                    finding(
                        None,
                        "Fix",
                        "Structure",
                        cat,
                        "Empty structure hierarchy",
                        "Inspect the tag tree and add the missing content.",
                    )
                for issue in tree.problems:
                    finding(
                        None,
                        "Fix",
                        "Structure",
                        cat,
                        issue,
                        "Review the tag tree before remediation.",
                    )
                if d.xref_get_key(cat, "MarkInfo/Marked")[1] != "true":
                    finding(
                        None,
                        "Fix",
                        "Structure",
                        cat,
                        "MarkInfo does not declare tagged content",
                        "Inspect the tree and marked contents.",
                    )
                prev = 0
                for node in tree.nodes:
                    pg, n, role = node["page"], node["id"], node["role"]
                    if role == "Figure" and not (node["alt"] or node["text"]).strip():
                        finding(
                            pg,
                            "Fix",
                            "Figure",
                            n,
                            "Missing image description",
                            "Describe the purpose, or mark decoration as an artifact.",
                            fix=("Alt", n, "") if n else None,
                        )
                    if re.fullmatch(r"H[1-6]", role):
                        level = int(role[-1])
                        if level > prev + 1:
                            finding(
                                pg,
                                "Review",
                                "Heading",
                                n,
                                f"Heading level jumps from {prev} to {level}",
                                "Check the hierarchy in Edit existing accessibility tags.",
                            )
                        prev = level
                    if role == "TH" and node["attrs"][0] not in (
                        "Column",
                        "Row",
                        "Both",
                    ):
                        finding(
                            pg,
                            "Review",
                            "Table",
                            n,
                            "Header scope not declared",
                            "Set a row or column scope, or check explicit header IDs.",
                        )
                    if role == "Table":
                        children = list(node["children"])
                        roles = set()
                        while children:
                            child = children.pop()
                            roles.add(child["role"])
                            if child["role"] != "Table":
                                children.extend(child["children"])
                        if "TR" not in roles or "TH" not in roles:
                            finding(
                                pg,
                                "Review",
                                "Table",
                                n,
                                "No header cells or no rows",
                                "Identify header cells and check spans.",
                            )
                    if node["lang"] and not re.fullmatch(
                        r"[A-Za-z]{2,8}(-[a-zA-Z0-9]{1,8})*", node["lang"]
                    ):
                        finding(
                            pg,
                            "Review",
                            "Language",
                            n,
                            "Unrecognized tag language",
                            "Change the language in Edit existing accessibility tags.",
                        )
                try:
                    parent_map = tree.parent_map()
                    for pg, refs in tree.mcids.items():
                        value = d.xref_get_key(d[pg - 1].xref, "StructParents")[1]
                        actual = (
                            resolve(parent_map.get(int(value)))
                            if value.isdigit()
                            else None
                        )
                        if not isinstance(actual, list):
                            finding(
                                pg,
                                "Fix",
                                "Structure",
                                d[pg - 1].xref,
                                "Missing page parent mapping",
                                "Reconcile the page with the structure tree.",
                            )
                        else:
                            for k, v in refs.items():
                                if (
                                    not 0 <= k < len(actual)
                                    or refnum(actual[k]) != v["id"]
                                ):
                                    finding(
                                        pg,
                                        "Fix",
                                        "Structure",
                                        v["id"],
                                        f"Broken content association for MCID {k}",
                                        "Review this page's structure mappings.",
                                    )
                except Exception:
                    finding(
                        None,
                        "Fix",
                        "Structure",
                        cat,
                        "Cannot resolve the parent tree",
                        "Check the tag-to-content associations.",
                    )
            except Exception:
                finding(
                    None,
                    "Fix",
                    "Structure",
                    cat,
                    "Could not inspect the full tag hierarchy",
                    "Review this PDF with a dedicated validator.",
                )
    fonts = {}
    for j, i in enumerate(selected, 1):
        if j % 10 == 0:
            print(
                "@progress Inspecting page",
                j,
                "of",
                len(selected),
                file=sys.stderr,
                flush=True,
            )
        p = d[i]
        pg = i + 1
        if access:
            if not p.get_text().strip():
                finding(
                    pg,
                    "Review",
                    "Text",
                    p.xref,
                    "No extractable text",
                    "Check for a blank page or run OCR on a scan.",
                )
            if tagged:
                from press import tag_units

                _, units = tag_units(p)
                if units:
                    finding(
                        pg,
                        "Fix",
                        "Structure",
                        p.xref,
                        f"{len(units)} unmarked text or picture blocks",
                        "Use Add missing tags. Check artifacts and reading order.",
                    )
            elif p.get_image_info():
                finding(
                    pg,
                    "Review",
                    "Figure",
                    p.xref,
                    "Pictures on an untagged page",
                    "Add descriptions for informative pictures.",
                )
            widgets = list(p.widgets())
            if widgets and d.xref_get_key(p.xref, "Tabs")[1] != "/S" and tagged:
                finding(
                    pg,
                    "Review",
                    "Form",
                    p.xref,
                    "Page tab order does not follow the structure",
                    "Confirm the reading order first.",
                    fix=("TabOrder", p.xref, "Use structure order"),
                )
            for w in widgets:
                if not (w.field_label or "").strip():
                    finding(
                        pg,
                        "Fix",
                        "Form",
                        w.xref,
                        "Missing tooltip for " + str(w.field_name),
                        "Write a descriptive label.",
                        w.rect,
                        ("Tooltip", w.xref, w.field_name or ""),
                    )
                if tagged and (
                    w.xref not in tree.widgets or tree.widgets[w.xref]["role"] != "Form"
                ):
                    finding(
                        pg,
                        "Fix",
                        "Form",
                        w.xref,
                        "Widget has no Form association",
                        "Use Add missing tags, then check keyboard order.",
                        w.rect,
                    )
            for link in p.get_links():
                x = link.get("xref")
                if tagged and x and x not in tree.widgets:
                    finding(
                        pg,
                        "Review",
                        "Link",
                        x,
                        "Link is missing a structural association",
                        "Check the link text and reading order.",
                        link.get("from"),
                    )
        if printing:
            for x, _, _, name, *rest in p.get_fonts():
                if x not in fonts:
                    try:
                        fonts[x] = bool(d.extract_font(x)[3])
                    except Exception:
                        fonts[x] = False
                if not fonts[x]:
                    finding(
                        pg,
                        "Review",
                        "Font",
                        x,
                        name + " is not embedded",
                        "Embed the font when exporting the source, or check substitution.",
                    )
            for image in p.get_image_info(xrefs=True):
                box = f.Rect(image["bbox"])
                matrix = image["transform"]
                xlength = max((matrix[0] ** 2 + matrix[1] ** 2) ** 0.5, 0.01)
                ylength = max((matrix[2] ** 2 + matrix[3] ** 2) ** 0.5, 0.01)
                x, y = image["width"] * 72 / xlength, image["height"] * 72 / ylength
                if min(x, y) < min_dpi:
                    finding(
                        pg,
                        "Review",
                        "Image",
                        image.get("xref") or "Inline",
                        f"{x:.0f} × {y:.0f} DPI, below {min_dpi} DPI",
                        "Use a higher-resolution original or reduce its print size.",
                        box,
                    )
            for path in p.get_drawings():
                width = path.get("width")
                if "s" in path["type"] and width is not None and width < line:
                    r = path["rect"] + (-2, -2, 2, 2)
                    finding(
                        pg,
                        "Review",
                        "Stroke",
                        f"Path {path.get('seqno', '')}",
                        f"{width:.3g} pt stroke below {line:g} pt",
                        "Preview Thicken fine lines. Nested or scaled strokes need a manual check.",
                        r,
                    )
            if (
                p.trimbox.is_empty
                or p.bleedbox.is_empty
                or not p.bleedbox.contains(p.trimbox)
            ):
                finding(
                    pg,
                    "Review",
                    "Page boxes",
                    p.xref,
                    "Trim area lies outside bleed area",
                    "Check TrimBox and BleedBox before printing.",
                )
    return issues, fixes


def run(d, a):
    headers = "Page|Priority|Category|Object|Finding|Action"
    plan = a["plan"]
    if "records" not in a:
        issues, fixes = scan(d, a)
        if plan == "Guided fixes":
            require(
                fixes,
                "No supported guided fixes for this selection. Review the report for manual checks.",
            )
            return rows(
                "Page|Category|Object|Finding|New value",
                fixes,
                "Preview checked fixes",
                "Check the changes to include. Edit the proposed title, language, descriptions and tooltips. Blank values will not be accepted. Tab order and title display act as switches.",
                editable=[4],
                checked=False,
                keepFiltered=True,
            )
        if plan == "Export report":
            buf = io.StringIO(newline="")
            writer = csv.writer(buf)
            writer.writerow(headers.split("|"))
            for line in issues:
                writer.writerow(
                    [
                        "'" + v
                        if isinstance(v, str)
                        and v.lstrip().startswith(("=", "+", "-", "@"))
                        else v
                        for v in line[:6]
                    ]
                )
            return output(
                buf.getvalue().encode("utf-8-sig"),
                "Preflight.csv",
                "Includes the object references at the time of inspection. Check the result again after repairs.",
            )
        return rows(
            headers,
            issues
            or [
                [
                    1,
                    "Review",
                    "Manual",
                    "",
                    "No automated findings",
                    "Check content, reading order and layout manually.",
                ]
            ],
            note="Double-click a row to visit the page. This is a diagnostic report. Formal conformance requires independent validation.",
        )
    require(plan == "Guided fixes", "Start a guided repair plan.")
    for pg, kind, obj, problem, v, key, x, box in a["records"]:
        value = v.strip()
        require(value, "Enter a value for each selected fix.")
        if key == "Title":
            d.set_metadata({**d.metadata, "title": value})
        elif key == "Lang":
            d.xref_set_key(x, key, language(value))
        elif key == "DisplayTitle":
            display_title(d)
        elif key == "Tooltip":
            d.xref_set_key(x, "TU", f.get_pdf_str(value))
        elif key == "Alt":
            d.xref_set_key(x, "Alt", f.get_pdf_str(value))
        elif key == "TabOrder":
            d.xref_set_key(x, "Tabs", "/S")
        else:
            raise ValueError("Unknown proposed correction.")
    return pdf(
        d,
        "Preflight repairs.pdf",
        "Review the checked fixes. Run the report again to confirm them.",
        copy=True,
    )


def display_title(d):
    cat = d.pdf_catalog()
    kind, value = d.xref_get_key(cat, "ViewerPreferences")
    if kind == "xref":
        d.xref_set_key(int(value.split()[0]), "DisplayDocTitle", "true")
    else:
        d.xref_set_key(cat, "ViewerPreferences/DisplayDocTitle", "true")
