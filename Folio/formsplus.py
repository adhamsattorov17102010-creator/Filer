from tasks import *


def widgets(d):
    for p in d:
        for field in p.widgets():
            yield p, field


def fielddata(d):
    import formlogic

    values = formlogic.values(d)
    return [
        [
            p.number + 1,
            w.xref,
            w.field_name,
            w.field_type_string,
            values.get(w.field_name, ""),
            w.field_label or "",
            list(w.rect),
        ]
        for p, w in widgets(d)
    ]


def fill(d, values, recalculate=True, calculated=False):
    count = 0
    radio = {}
    for p, w in widgets(d):
        if (
            w.field_name not in values
            or w.field_type in (1, 6)
            or (w.field_flags & 1 and not calculated)
        ):
            continue
        value = str(values[w.field_name])
        if w.field_type == 5:
            radio[w.field_name] = value
            continue
        if w.field_type == 2:
            value = (
                w.on_state()
                if value.lower()
                in ("1", "true", "on", "yes", str(w.on_state()).lower())
                else "Off"
            )
        if value == "" and w.field_type in (3, 4, 7):
            d.xref_set_key(w.xref, "V", "()")
            if w.field_type in (3, 4):
                d.xref_set_key(w.xref, "I", "null")
        w.field_value = value
        w.update()
        count += 1
    if radio:
        import formbuttons

        for name, value in radio.items():
            formbuttons.select(d, name, value)
            count += 1
    if count and recalculate:
        import formlogic

        formlogic.refresh(d, values.keys())
    return count


def add(p, box, name, kind="Text", choices=None, tip="", size=11, color="#1f334e"):
    typ = {
        "Text": 7,
        "Date": 7,
        "List": 4,
        "Dropdown": 3,
        "Checkbox": 2,
        "Button": 1,
        "Signature": 6,
        "Image button": 1,
        "Radio": 2,
    }[kind]
    w = f.Widget()
    w.field_name = name
    w.field_label = tip or name
    w.field_type = typ
    w.rect = f.Rect(box)
    w.text_fontsize = size
    w.text_color = rgb(color)
    w.border_width = 0.6
    w.border_color = (0.48, 0.53, 0.6)
    if typ in (3, 4):
        w.choice_values = choices
    if typ == 1:
        w.field_flags = 65536
        w.button_caption = tip or name
    if kind == "Date":
        w.script_format = 'AFDate_FormatEx("yyyy-mm-dd");'
        w.script_stroke = 'AFDate_KeystrokeEx("yyyy-mm-dd");'
    ann = p.add_widget(w)
    return ann.xref


@task(
    "distribution",
    "Prepare a form for distribution",
    "pages;mode=Inspect settings|Change settings|Check required fields;read_only=Keep|Yes|No;required=Keep|Yes|No;no_export:Do not export=Keep|Yes|No",
    "Choose Change settings and set each flag to Keep, Yes or No. Review shared fields and edit tooltips before preview. Exclusion covers Filer response exports. The field remains visible in the document.",
)
def distribution(d, a):
    from distribution import distribute

    return distribute(d, a)


@task(
    "fieldlist",
    "Field browser and layout",
    "action=Browse|Fill selected|Reset|Set properties|Align left|Align top|Match size|Tab by rows|Tab by columns|Tab by structure;read_only=no;required=no;size=11.0;color=#15385a;width=0.0;height=0.0",
    "Edit values or tooltips in the table. Set properties applies the selected flags and style to checked fields.",
)
def editfields(d, a):
    op = a["action"]
    if op.startswith("Tab"):
        for p in d:
            d.xref_set_key(
                p.xref,
                "Tabs",
                {"Tab by rows": "/R", "Tab by columns": "/C", "Tab by structure": "/S"}[
                    op
                ],
            )
        return
    if "records" not in a:
        return rows(
            "Page|ID|Field|Type|Value|Tooltip",
            fielddata(d),
            "" if op == "Browse" else op,
            editable=[4, 5],
            checked=op in ("Reset", "Fill selected"),
        )
    data = a["records"]
    if op in ("Fill selected", "Reset"):
        def initial(x):
            seen = set()
            while x and x not in seen:
                seen.add(x)
                kind,value = d.xref_get_key(x, "DV")
                if kind != "null":
                    require(kind in ("string","name","int","real"),
                            "This field has a complex default value. Reset it separately.")
                    return value[1:] if kind == "name" else value
                t,parent = d.xref_get_key(x,"Parent")
                x = int(parent.split()[0]) if t == "xref" else 0
            return ""
        fill(d, {r[2]: r[4] if op.startswith("Fill") else initial(r[1]) for r in data})
        return
    first = f.Rect(data[0][-1])
    for i, x, name, t, v, tip, box in data:
        p = d[i - 1]
        w = p.load_widget(x)
        r = w.rect
        if op == "Set properties":
            w.field_flags = (
                (w.field_flags & ~3) | int(a["read_only"]) | (2 * int(a["required"]))
            )
            w.field_label = tip
            w.text_color = rgb(a["color"])
            w.text_fontsize = max(1, a["size"])
            if a["width"] > 0:
                r.x1 = r.x0 + a["width"]
            if a["height"] > 0:
                r.y1 = r.y0 + a["height"]
        if op == "Align left":
            r += (first.x0 - r.x0, 0, first.x0 - r.x0, 0)
        if op == "Align top":
            r += (0, first.y0 - r.y0, 0, first.y0 - r.y0)
        if op == "Match size":
            r.x1 = r.x0 + first.width
            r.y1 = r.y0 + first.height
        w.rect = r
        w.update()


@task(
    "fieldgrid",
    "Add fields, choices and grids",
    "pages=@page;area;kind=Text|Radio|Dropdown|List|Button|Date|Signature|Image button|Checkbox;field=Answer;choices:Choices separated by commas=A,B,C;tooltip;columns=1;rows=1;size=11.0;color=#15385a;preset;store_style=no;load_style=no;image:Optional button artwork=@file",
    "Choose a rectangle for the grid. Radio options share one group per page. Date format is yyyy-mm-dd in compatible viewers.",
)
def fields(d, a):
    if a.get("preset"):
        fp = Path(a["home"]) / ("Field-" + safe(a["preset"]) + ".json")
        if a["load_style"]:
            a.update(json.loads(file(fp).read_text()))
        if a["store_style"]:
            fp.write_text(
                json.dumps(
                    {
                        k: a[k]
                        for k in (
                            "kind",
                            "choices",
                            "columns",
                            "rows",
                            "color",
                            "size",
                            "tooltip",
                        )
                    }
                )
            )
    options = [s.strip() for s in a["choices"].split(",") if s.strip()]
    targets = ids(d, a)
    dates = []
    require(a["field"].strip(), "Choose a field name.")
    if a["kind"] == "Date":
        require(
            len(targets) * a["rows"] * a["columns"] <= 300,
            "Use up to 300 dates per document.",
        )
    for i in targets:
        p = d[i]
        r = rect(p, a)
        require(r, "Choose the field area.")
        radio = a["kind"] == "Radio"
        cols = len(options) if radio else a["columns"]
        n = 1 if radio else a["rows"]
        require(
            0 < cols <= 50 and 0 < n <= 100 and r.width / cols > 5 and r.height / n > 5,
            "Choose a grid that fits the selection.",
        )
        w, h = r.width / cols, r.height / n
        refs = []
        for j in range(n):
            for k in range(cols):
                x, y = r.x0 + k * w, r.y0 + j * h
                box = f.Rect(x, y, x + w - 3, y + h - 3)
                name = (
                    a["field"]
                    + ("_" + str(1 + j * cols + k) if n * cols > 1 else "")
                    + ("_p" + str(i + 1) if len(targets) > 1 else "")
                )
                ref = add(
                    p,
                    box,
                    name,
                    a["kind"],
                    options,
                    a["tooltip"],
                    a["size"],
                    a["color"],
                )
                if a["kind"] == "Image button":
                    import formbuttons

                    d.xref_set_key(ref, "FolioImageButton", "true")
                    if a["image"]:
                        formbuttons.icon(d, ref, box, a["image"])
                if a["kind"] == "Date":
                    dates.append(name)
                refs.append(ref)
        if radio:
            parent = d.get_new_xref()
            groupname = f.get_pdf_str(a["field"] + f"_{i + 1}")
            kids = " ".join(f"{x} 0 R" for x in refs)
            d.update_object(
                parent,
                f"<< /FT /Btn /Ff 32768 /T {groupname} /V /Off /Kids [{kids}] >>",
            )
            import formbuttons

            formbuttons.radio(d, refs, options, parent)
            catalog = d.pdf_catalog()
            t, v = d.xref_get_key(catalog, "AcroForm/Fields")
            require(t == "array", "Use a new form for this radio group.")
            array = [x for x in re.findall(r"(\d+)\s+0\s+R", v) if int(x) not in refs]
            d.xref_set_key(
                catalog,
                "AcroForm/Fields",
                "[" + " ".join(f"{x} 0 R" for x in array + [parent]) + "]",
            )

    if dates:
        import formlogic

        state = formlogic.book(d)
        state["items"] = [
            r
            for r in state["items"]
            if r["mode"] not in formlogic.CHECKS or r["target"] not in dates
        ]
        state["items"].extend(
            dict(mode="Date", target=name, inputs=[], decimals=0) for name in dates
        )
        formlogic.save(d, state)


@task("replacebuttonimage", "Change button picture", group="_internal")
def replacebuttonimage(d, a):
    import formbuttons

    page = d[a["page_index"]]
    w = page.load_widget(a["xref"])
    require(
        w
        and w.field_type == 1
        and not w.field_flags & 1
        and formbuttons.control(d, w.xref)[0] == "image",
        "Choose an editable image button.",
    )
    formbuttons.icon(d, w.xref, w.rect, a["path"])


@task(
    "formaction",
    "Assign a PDF action",
    "trigger=Button click|Page opens|Page closes;button:Button name;source_page:Page for event=1;action=Go to page|Reset fields|Show field|Hide field|Remove action;destination:Destination page=1;field:Field to show or hide;allow:Allow this action when the PDF is used=no",
    "Filer runs only supported button clicks, with confirmation for changes. Page events for showing or hiding fields are exported for compatible readers. Review each action before saving.",
)
def formaction(d, a):
    require(
        a["allow"] or a["action"] == "Remove action",
        "Review the action and check Allow first.",
    )
    trigger = a["trigger"]
    action = a["action"]
    require(
        trigger == "Button click"
        or action in ("Show field", "Hide field", "Remove action"),
        "Page events support showing and hiding a field.",
    )
    if trigger == "Button click":
        refs = [
            w.xref
            for p, w in widgets(d)
            if w.field_type == 1 and w.field_name == a["button"]
        ]
        require(len(refs) == 1, "Choose a unique existing button.")
        ref, key = refs[0], "A"
    else:
        require(1 <= a["source_page"] <= len(d), "Check the page number.")
        ref, key = (
            d.page_xref(a["source_page"] - 1),
            ("AA/O" if trigger == "Page opens" else "AA/C"),
        )
    if action == "Go to page":
        require(1 <= a["destination"] <= len(d), "Check the destination page.")
        value = f"<< /S /GoTo /D [{d.page_xref(a['destination'] - 1)} 0 R /Fit] >>"
    elif action == "Reset fields":
        value = "<</S /ResetForm>>"
    elif action in ("Hide field", "Show field"):
        require(
            any(w.field_name == a["field"] for _, w in widgets(d)),
            "Select an existing field.",
        )
        value = f"<</S /Hide /T {f.get_pdf_str(a['field'])} /H {'true' if action == 'Hide field' else 'false'}>>"
    else:
        value = "null"
    d.xref_set_key(ref, key, value)


@task(
    "fieldrules",
    "Field calculations and validation",
    "target:Target field;mode=Sum|Average|Product|Minimum|Maximum|Difference|Divide|Percent|Number range|Date|Email|Required|Reset button|Page button;inputs:Comma-separated fields;decimals:Decimal places=2;minimum=0.0;maximum=100.0;page:Button destination=1;embed_rule=no",
    "Filer stores local rules and recalculates fields in dependency order. Divide and Percent use the first input divided by the second. Optional script export supports Sum, Average, Product, Date and Number range. Embedded JavaScript does not run in Filer.",
)
def rules(d, a):
    fields = {r[2]: r[4] for r in fielddata(d)}
    import formlogic

    target = a["target"].strip()
    op = a["mode"]
    require(target in fields, "No matching target field.")
    ins = [v.strip() for v in a["inputs"].split(",") if v.strip()]
    if op in formlogic.CALCS + formlogic.CHECKS:
        if a["embed_rule"]:
            require(
                op in ("Sum", "Average", "Product", "Date", "Number range"),
                "Uncheck script export to use this local rule.",
            )
        formlogic.define(d, a)
        if not a["embed_rule"]:
            return
    if op == "Page button":
        require(1 <= a["page"] <= len(d), "Choose an existing destination page.")
    for p, w in widgets(d):
        if w.field_name != target:
            continue
        if op in ("Page button", "Reset button"):
            require(w.field_type == 1, "Select a button field.")
            act = (
                "<< /S /ResetForm >>"
                if op == "Reset button"
                else f"<< /S /GoTo /D [{d.page_xref(a['page'] - 1)} 0 R /Fit] >>"
            )
            d.xref_set_key(w.xref, "A", act)
            continue
        if op == "Required":
            w.field_flags |= 2
        elif a["embed_rule"]:
            if op == "Number range":
                w.script_change = "AFRange_Validate(true,%g,true,%g);" % (
                    a["minimum"],
                    a["maximum"],
                )
            elif op == "Date":
                w.script_format = 'AFDate_FormatEx("yyyy-mm-dd");'
                w.script_stroke = 'AFDate_KeystrokeEx("yyyy-mm-dd");'
            else:
                w.script_calc = 'AFSimple_Calculate("%s",%s);' % (
                    {"Average": "AVG", "Sum": "SUM", "Product": "PRD"}[op],
                    json.dumps(ins),
                )
        w.update()


@task(
    "localrules",
    "Manage local form rules",
    "action=List rules|Recalculate|Pause|Resume|Remove calculation|Remove validation|Remove all local rules;target:Field to change",
    "Pause or remove Filer's local calculations and validation. Optional exported scripts for other readers are separate. Use Prepare a clean sharing copy to remove those scripts.",
)
def localrules(d, a):
    import formlogic

    if a["action"] == "List rules":
        return report(formlogic.status(d), "Local form rules")
    return formlogic.control(d, a)


@task(
    "responses",
    "Import and export form data",
    "format=CSV|Excel|XFDF|FDF|Import CSV|Import XFDF|Import FDF|Merge records;path:Input file=@file;flatten_copies=no",
    "CSV header names must match PDF fields. Merge records creates one personalized PDF per row.",
)
def responses(d, a):
    from lxml import etree as et
    import csv

    fmt = a["format"]
    if fmt in ("CSV", "Excel", "FDF", "XFDF"):
        from distribution import shareable

        vals = shareable(d)
        require(
            vals,
            "No exportable response fields. Review distribution settings and password fields.",
        )
    if fmt == "CSV":
        buf = io.StringIO()
        wr = csv.writer(buf)
        wr.writerow(vals)
        wr.writerow(vals.values())
        return output(buf.getvalue().encode("utf-8-sig"), "Responses.csv")
    if fmt == "Excel":
        import xlsxwriter

        b = io.BytesIO()
        x = xlsxwriter.Workbook(
            b,
            {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False},
        )
        ws = x.add_worksheet("Responses")
        ws.write_row(0, 0, list(vals))
        ws.write_row(1, 0, list(vals.values()))
        x.close()
        return output(b.getvalue(), "Responses.xlsx")
    if fmt == "XFDF":
        root = et.Element("xfdf", xmlns="http://ns.adobe.com/xfdf/")
        fs = et.SubElement(root, "fields")
        for key, v in vals.items():
            et.SubElement(et.SubElement(fs, "field", name=key), "value").text = v
        return output(
            et.tostring(root, encoding="UTF-8", xml_declaration=True), "Responses.xfdf"
        )
    if fmt == "FDF":

        def encode(s):
            return "<FEFF" + s.encode("utf-16-be").hex() + ">"

        payload = " ".join(
            f"<< /T {encode(k)} /V {encode(v)} >>" for k, v in vals.items()
        )
        return output(
            (
                "%FDF-1.2\n1 0 obj\n<< /FDF << /Fields ["
                + payload
                + "] >> >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"
            ).encode(),
            "Responses.fdf",
        )
    path = file(a["path"])
    if fmt == "Import XFDF":
        doc = et.fromstring(
            path.read_bytes(),
            parser=et.XMLParser(no_network=True, resolve_entities=False),
        )
        data = {
            el.get("name"): "".join(el.xpath('./*[local-name()="value"]/text()'))
            for el in doc.xpath('//*[local-name()="field"]')
        }
    elif fmt == "Import FDF":
        import fdfdata

        data = fdfdata.fields(path)
    else:
        with path.open(encoding="utf-8-sig", newline="") as inp:
            reader = csv.DictReader(inp)
            names = reader.fieldnames or []
            require(all(h.strip() for h in names) and len(set(names))==len(names),
                    "Every CSV column needs a unique, non-blank header.")
            records = list(reader)
        for n,rec in enumerate(records,2):
            require(None not in rec and None not in rec.values(),
                    f"CSV row {n} has a different column count from its header.")
        require(records, "This file contains no data rows.")
        fields = list(dict.fromkeys(w.field_name for p,w in widgets(d)
                                    if w.field_type not in (1,6) and not w.field_flags & 1))
        if "records" not in a:
            mapped = [[key,key if key in fields else "",records[0][key]] for key in names]
            missing = [key for key in fields if key not in names]
            return rows("CSV column|Destination field|First value", mapped,
                        "Apply mapping", editable=[1], checked=[bool(x[1]) for x in mapped],
                        note="Check columns to import. Edit a destination to map it by name. "
                         + ("One PDF per row. " if fmt == "Merge records" else "Only the first data row will be used. ")
                         + "Unmatched fields stay unchanged. Missing columns are " + (", ".join(missing) or "none") + ".")
        mapping = [(r[0],r[1]) for r in a["records"]]
        require(mapping and all(k in names and v in fields for k,v in mapping),
                "Check each selected column and enter an existing editable field name.")
        require(len({v for k,v in mapping}) == len(mapping), "Use each destination only once.")
        records = [{v: rec[k] for k,v in mapping} for rec in records]
        if fmt == "Merge records":

            def batch():
                for i, row in enumerate(records):
                    q = F.read(F.snap(d))
                    require(fill(q, row), "No fields match the CSV headers.")
                    if a["flatten_copies"]:
                        q.bake()
                    yield f"Response-{i + 1:04}.pdf", clean(q)

            return archive(batch(), "Responses.zip")
        data = records[0]
    require(fill(d, data), "No input fields matched this form.")


def qr(text):
    import segno

    out = io.BytesIO()
    segno.make(text, micro=False).save(out, kind="png", scale=6)
    return out.getvalue()


@task(
    "barcode",
    "QR code from form values",
    "area;fields:Field names separated by commas;include_names=yes;refresh:Update when form values change in Filer=yes",
    "Print a QR code in a square area. Leave the list blank for all exportable response fields. The code displays these values to anyone who scans it. Updates happen inside Filer.",
)
def barcode(d, a):
    import formqr

    p = d[a["i"]]
    box = rect(p, a)
    require(box, "Choose a rectangle for the QR code.")
    formqr.add(d, p, box, a)


@task(
    "formhistory",
    "Remember form entries",
    "action=Save current entries|Fill from saved entries|Delete saved entries;profile=Personal",
    "Only save non-sensitive entries. This optional profile is stored in a local plain-text file.",
)
def history(d, a):
    target = Path(a["home"]) / ("Form-" + safe(a["profile"]) + ".json")
    if a["action"].startswith("Delete"):
        target.unlink(missing_ok=True)
        return report("Saved entries removed.")
    if "records" not in a:
        values = (
            json.loads(file(target).read_text())
            if a["action"].startswith("Fill")
            else {
                w.field_name: str(w.field_value or "")
                for p, w in widgets(d)
                if w.field_type == 7 and not w.field_flags & (8192 | 4)
            }
        )
        return rows(
            "Field|Value",
            list(values.items()),
            "Use selected",
            editable=[1],
            checked=False,
        )
    if a["action"].startswith("Save"):
        target.write_text(json.dumps(dict(a["records"])))
        return report("Selected entries saved.")
    require(fill(d, dict(a["records"])), "No matching fields.")


@task(
    "xfa",
    "Inspect or convert XFA fields",
    "mode=Inspect|Build static AcroForm|Keep fixed layout|Flatten responses",
    "Convert eligible static fields and responses. Keep fixed layout needs one page with no rotation. Check the preview. Dynamic behavior and scripts are omitted.",
)
def xfa(d, a):
    import xfaforms

    return xfaforms.run(d, a)


@task(
    "inkid",
    "Saved signatures and initials",
    "area;operation=Place saved|Extract from image|Save initials|Remove;profile=My signature;image:Photo or signature image=@file;initials;threshold=185;save_mark=no",
    "Local visual marks are separate from certificate signatures. Anyone with access to this profile can reuse a saved mark.",
)
def ink(d, a):
    path = Path(a["home"]) / ("Ink-" + safe(a["profile"]) + ".png")
    op = a["operation"]
    if op == "Remove":
        path.unlink(missing_ok=True)
        return report("Mark removed.")
    if op == "Place saved":
        raw = file(path).read_bytes()
    elif op == "Extract from image":
        im = ImageOps.exif_transpose(Image.open(file(a["image"]))).convert("RGBA")
        alpha = im.convert("L").point(
            lambda x: min(255, max(0, (a["threshold"] - x) * 6))
        )
        im.putalpha(alpha)
        require(alpha.getbbox(), "No ink detected.")
        raw = picture(im.crop(alpha.getbbox()))
    else:
        require(a["initials"], "Enter initials.")
        doc = f.open()
        p = doc.new_page(width=250, height=90)
        p.insert_text((10, 61), a["initials"][:8], fontname="tiit", fontsize=52)
        raw = p.get_pixmap(matrix=f.Matrix(2, 2), alpha=True).tobytes()
    if a["save_mark"] or op == "Save initials":
        path.write_bytes(raw)
    p = d[a["i"]]
    r = rect(p, a)
    require(r, "Choose where to place the signature.")
    p.insert_image(r, stream=raw)


def identities(a):
    return Path(a["home"]) / "signing-identities.json"


def readids(a):
    p = identities(a)
    return (
        json.loads(p.read_text())
        if p.is_file()
        else {"default": "", "profiles": {}, "trust": {}}
    )


def windows_store(action, thumb="", payload=b""):
    require(os.name == "nt", "Windows certificate store requires Windows.")
    exe = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    script = r"""$ErrorActionPreference='Stop'
    $list=@(Get-ChildItem Cert:\CurrentUser\My | Where-Object {($_.PublicKey.Oid.Value -in @("1.2.840.113549.1.1.1","1.2.840.10045.2.1")) -and $_.HasPrivateKey -and $_.NotBefore -le (Get-Date) -and $_.NotAfter -gt (Get-Date)})
    if ($env:FOLIO_ACTION -eq 'list') { $list | ForEach-Object { Write-Output ($_.Thumbprint + '    ' + $_.Subject) };exit }
    $c=$list | Where-Object {$_.Thumbprint -eq $env:FOLIO_ID} | Select-Object -First 1
    if (!$c){throw 'Choose an existing certificate with a private key.'}
    if ($env:FOLIO_ACTION -eq 'cert') {[Convert]::ToBase64String($c.RawData);exit}
    $b=[Convert]::FromBase64String([Console]::In.ReadToEnd())
    if ($c.PublicKey.Oid.Value -eq "1.2.840.10045.2.1"){
        $key=[System.Security.Cryptography.X509Certificates.ECDsaCertificateExtensions]::GetECDsaPrivateKey($c)
        $sig=$key.SignData($b,[Security.Cryptography.HashAlgorithmName]::SHA256)
    } else {
        $key=[System.Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($c)
        $sig=$key.SignData($b,[Security.Cryptography.HashAlgorithmName]::SHA256,[Security.Cryptography.RSASignaturePadding]::Pkcs1)
    }
    $key.Dispose()
    [Convert]::ToBase64String($sig)"""
    proc = subprocess.run(
        [str(exe), "-NoProfile", "-NonInteractive", "-Command", script],
        input=base64.b64encode(payload),
        capture_output=True,
        env={**os.environ, "FOLIO_ACTION": action, "FOLIO_ID": thumb},
        creationflags=0x08000000,
        timeout=120,
    )
    require(
        not proc.returncode,
        "Windows could not access this signing identity or the operation was declined.",
    )
    return (
        proc.stdout.decode(errors="replace")
        if action == "list"
        else base64.b64decode(proc.stdout)
    )


@task(
    "identities",
    "Signing identities and trust",
    "action=List|Windows identities|Add PFX|Add Windows ID|Select default|Trust public certificate|Remove;profile;path:Certificate file=@file;thumbprint",
    "Only file paths and public identifiers are saved. Verify a certificate independently before trusting it.",
    needs=False,
)
def idsmanage(d, a):
    obj = readids(a)
    action = a["action"]
    key = a["profile"]
    if action == "Windows identities":
        return report(windows_store("list"))
    if action != "List":
        require(key, "Give this profile a name.")
    if action == "Add PFX":
        obj["profiles"][key] = {"path": str(file(a["path"]))}
    elif action == "Add Windows ID":
        require(a["thumbprint"].strip(), "Select a Windows certificate thumbprint.")
        obj["profiles"][key] = {"thumbprint": a["thumbprint"].strip()}
    elif action == "Select default":
        require(key in obj["profiles"], "Unknown identity.")
        obj["default"] = key
    elif action.startswith("Trust"):
        from pyhanko.keys import load_cert_from_pemder

        cert = load_cert_from_pemder(str(file(a["path"])))
        obj["trust"][key] = {"sha256": cert.sha256.hex(), "path": a["path"]}
    elif action == "Remove":
        obj["trust"].pop(key, None)
        obj["profiles"].pop(key, None)
        if obj["default"] == key:
            obj["default"] = ""
    if action != "List":
        identities(a).write_text(json.dumps(obj))
    return report(json.dumps(obj, indent=2))


def trust(a):
    from pyhanko.keys import load_cert_from_pemder

    certs = []
    for item in readids(a)["trust"].values():
        c = load_cert_from_pemder(item["path"])
        require(c.sha256.hex() == item["sha256"], "Trusted certificate has changed.")
        certs.append(c)
    return certs


@task(
    "signpdf",
    "Sign or certify a PDF",
    "area;field:New or existing field name;source=PFX file|Registered profile|Windows RSA or ECDSA;profile;cert=@file;password;thumbprint;reason;permissions=Sign only|No changes|Fill forms|Annotate;timestamp_url;online_evidence=no",
    "Choose a rectangle for a visible signature. An optional HTTPS timestamp server receives a digest. Online evidence enables certificate-network requests. A token may ask for your PIN.",
)
def signpdf(d, a):
    from pyhanko.sign import signers, fields
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko_certvalidator import ValidationContext

    key = a["cert"]
    thumb = ""
    if a["source"].startswith("Windows"):
        thumb = a["thumbprint"].strip()
        require(thumb, "Select a Windows certificate thumbprint.")
    if a["source"] == "Registered profile":
        obj = readids(a)
        item = obj["profiles"].get(a["profile"] or obj["default"])
        require(item, "Register an identity first.")
        key = item.get("path")
        thumb = item.get("thumbprint", "")
    if thumb:
        from asn1crypto import x509

        crt = x509.Certificate.load(windows_store("cert", thumb))

        class Store(signers.Signer):
            async def async_sign_raw(self, data, digest_algorithm, dry_run=False):
                require(digest_algorithm == "sha256", "This identity requires SHA-256.")
                from cryptography.hazmat.primitives.asymmetric.utils import (
                    encode_dss_signature,
                )

                ec = crt.public_key.algorithm == "ec"
                width = (crt.public_key.bit_size + 7) // 8
                if dry_run:
                    return bytes(2 * width + 10 if ec else width)
                raw = windows_store("sign", thumb, data)
                if ec:
                    require(
                        len(raw) == width * 2,
                        "Unexpected ECDSA signature size from Windows.",
                    )
                    return encode_dss_signature(
                        int.from_bytes(raw[:width], "big"),
                        int.from_bytes(raw[width:], "big"),
                    )
                return raw

        signer = Store(signing_cert=crt)
    else:
        signer = signers.SimpleSigner.load_pkcs12(
            str(file(key)), passphrase=a["password"].encode() or None
        )
    require(signer, "Unable to open the signing identity.")
    url = a.get("timestamp_url", "")
    require(not url or url.startswith("https://"), "Provide an HTTPS timestamp URL.")
    name = a["field"] or "Filer" + os.urandom(4).hex()
    perm = a["permissions"]
    online = a["online_evidence"]
    spec = None
    p = d[a["i"]]
    box = rect(p, a)
    if box and not any(w.field_name == name for _, w in widgets(d)):
        spec = fields.SigFieldSpec(
            name,
            on_page=a["i"],
            box=tuple(round(k) for k in box * ~p.transformation_matrix),
        )
    context = (
        ValidationContext(allow_fetching=True, extra_trust_roots=trust(a))
        if online
        else None
    )
    meta = signers.PdfSignatureMetadata(
        field_name=name,
        reason=a["reason"] or None,
        md_algorithm="sha256",
        certify=perm != "Sign only",
        docmdp_permissions=fields.MDPPerm(
            {"Sign only": 2, "No changes": 1, "Fill forms": 2, "Annotate": 3}[perm]
        ),
        embed_validation_info=online,
        validation_context=context,
        subfilter=fields.SigSeedSubFilter.PADES,
    )
    engine = signers.PdfSigner(
        meta,
        signer,
        timestamper=time_service(url) if url else None,
        new_field_spec=spec,
    )
    buf = io.BytesIO()
    engine.sign_pdf(IncrementalPdfFileWriter(io.BytesIO(F.snap(d))), output=buf)
    return output(buf.getvalue(), "Signed.pdf")


def time_service(url):
    from urllib.parse import urlsplit
    from pyhanko.sign.timestamps import HTTPTimeStamper

    parsed = urlsplit(url)
    require(
        url.startswith("https://")
        and parsed.hostname
        and parsed.username is None
        and not parsed.fragment,
        "Provide an HTTPS timestamp URL.",
    )

    class DirectTimeStamper(HTTPTimeStamper):
        # Do not forward a document digest to an unapproved redirect target.
        async def async_request_tsa_response(self, req):
            import asyncio, requests, governance
            from asn1crypto import tsp

            def post():
                governance.check("network", address=self.url)
                try:
                    with requests.Session() as client:
                        client.trust_env = False
                        with client.post(
                            self.url,
                            data=req.dump(),
                            headers=self.request_headers(),
                            stream=True,
                            timeout=self.timeout,
                            allow_redirects=False,
                        ) as response:
                            require(
                                response.status_code == 200
                                and response.headers.get("Content-Type", "")
                                .split(";")[0]
                                .strip()
                                .lower()
                                == "application/timestamp-reply",
                                "The timestamp service returned an unexpected response. Use its direct HTTPS endpoint.",
                            )
                            payload = bytearray()
                            for block in response.iter_content(65536):
                                payload.extend(block)
                                require(
                                    len(payload) <= 4194304,
                                    "The timestamp response is too large.",
                                )
                            return tsp.TimeStampResp.load(bytes(payload))
                except requests.RequestException:
                    raise ValueError("The timestamp service is unavailable.") from None

            return await asyncio.to_thread(post)

    return DirectTimeStamper(url, https=True, timeout=20)


@task(
    "timestamp",
    "Document timestamps and evidence",
    "action=Timestamp document|Embed validation evidence|Inspect evidence;timestamp_url;online_evidence=no",
    "Use a trusted HTTPS timestamp service. A timestamp sends the document digest. Online evidence allows issuer and revocation requests. Inspection works offline.",
)
def timestamp(d, a):
    from flows import progress
    from pyhanko.sign import signers, validation
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko_certvalidator import ValidationContext

    raw = F.snap(d)

    def read(raw):
        return PdfFileReader(io.BytesIO(raw), strict=False)

    reader = read(raw)
    action = a["action"]
    if action == "Inspect evidence":
        dss = reader.root.get("/DSS", {})
        if hasattr(dss, "get_object"):
            dss = dss.get_object()
        data = [
            ["Signatures", len(reader.embedded_regular_signatures)],
            ["Document timestamps", len(reader.embedded_timestamp_signatures)],
        ]
        for label, name in (
            ("Certificates", "/Certs"),
            ("OCSP responses", "/OCSPs"),
            ("Revocation lists", "/CRLs"),
            ("Signature references", "/VRI"),
        ):
            data.append([label, len(dss[name]) if name in dss else 0])
        return rows(
            "Evidence|Count",
            data,
            note="These are stored objects. Use Check PDF signatures to review integrity and trust.",
        )
    vc = ValidationContext(
        allow_fetching=bool(a.get("online_evidence")), extra_trust_roots=trust(a)
    )
    if action == "Timestamp document":
        tsa = time_service(a["timestamp_url"].strip())
        buf = io.BytesIO()
        signers.PdfTimeStamper(tsa).timestamp_pdf(
            IncrementalPdfFileWriter(io.BytesIO(raw)),
            "sha256",
            validation_context=vc,
            output=buf,
        )
        result = buf.getvalue()
        sig = read(result).embedded_timestamp_signatures[-1]
        check = validation.validate_pdf_timestamp(sig, vc)
        require(
            check.valid and check.intact and check.trusted,
            "This timestamp could not be verified with your trusted certificates.",
        )
        return output(
            result,
            "Timestamped.pdf",
            "Document timestamp verified. Recheck trust on the receiving device.",
        )
    require(action == "Embed validation evidence", "Select an evidence operation.")
    names = [sig.field_name for sig in reader.embedded_regular_signatures]
    require(
        names and len(set(names)) == len(names),
        "Select a document with uniquely named signatures.",
    )
    for pos, name in enumerate(names):
        progress(f"Verifying signature {pos + 1} of {len(names)}")
        sig = next(
            sig
            for sig in read(raw).embedded_regular_signatures
            if sig.field_name == name
        )
        check = validation.validate_pdf_signature(
            sig, signer_validation_context=vc, ts_validation_context=vc
        )
        require(
            check.valid and check.intact and check.trusted,
            "An intact signature with a trusted chain is required.",
        )
        out = io.BytesIO()
        validation.add_validation_info(sig, vc, output=out, force_write=True)
        raw = out.getvalue()
    return output(
        raw,
        "Evidence.pdf",
        "Available validation data was appended. Evidence can be incomplete when the issuer supplies no revocation data.",
    )


@task(
    "signinfo",
    "Check PDF signatures",
    "",
    "Inspects the saved document offline. Untrusted issuers and altered content are reported separately.",
)
def signinfo(d, a):
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature, validate_pdf_timestamp
    from pyhanko_certvalidator import ValidationContext

    reader = PdfFileReader(io.BytesIO(F.snap(d)), strict=False)
    vc = ValidationContext(allow_fetching=False, extra_trust_roots=trust(a))
    data = []
    for sig in reader.embedded_signatures:
        try:
            stamp = sig.sig_object_type == "/DocTimeStamp"
            s = (
                validate_pdf_timestamp(sig, vc)
                if stamp
                else validate_pdf_signature(
                    sig, signer_validation_context=vc, ts_validation_context=vc
                )
            )
            data.append(
                [
                    sig.field_name,
                    s.signing_cert.subject.human_friendly,
                    "Intact" if s.intact and s.valid else "Failed",
                    "Trusted" if s.trusted else "Untrusted or incomplete",
                    str(s.modification_level),
                    str(s.timestamp)
                    if stamp
                    else str(s.timestamp_validity or "No verified timestamp"),
                ]
            )
        except Exception as ex:
            data.append(
                [sig.field_name, "Unknown", "Could not verify", "Unknown", str(ex), ""]
            )
    return rows(
        "Field|Signer|Integrity|Trust|Later changes|Timestamp",
        data,
        note="Validation is offline. Trust, revocation status and content integrity are different checks.",
    )


@task(
    "recipients",
    "Encrypt for certificate recipients",
    "paths:Recipient certificates=@files",
    "Each recipient needs a compatible private key. Save a backup and include your own certificate if you need to reopen the encrypted copy.",
)
def recipients(d, a):
    from pyhanko.pdf_utils.writer import copy_into_new_writer
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.keys import load_cert_from_pemder

    require(a["paths"], "Select public recipient certificates.")
    dest = copy_into_new_writer(PdfFileReader(io.BytesIO(F.snap(d)), strict=False))
    dest.encrypt_pubkey([load_cert_from_pemder(str(file(p))) for p in a["paths"]])
    out = io.BytesIO()
    dest.write(out)
    return output(out.getvalue(), "Recipients.pdf")


def tab_order(page):
    fields = [(w.xref, w.field_label or w.field_name, w.rect) for w in page.widgets()
              if not w.field_flags & 1 and w.field_type != 6 and w.field_display not in (1,3)]
    mode = page.parent.xref_get_key(page.xref,"Tabs")[1]
    if mode in ("/R","/C"):
        def position(row):
            rect = row[2] * page.rotation_matrix
            return (rect.y0,rect.x0) if mode == "/R" else (rect.x0,rect.y0)
        fields.sort(key=position)
    return fields
