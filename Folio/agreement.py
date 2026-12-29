# SPDX-License-Identifier: AGPL-3.0-or-later
"""Only seller-supplied records can describe payment. A click proves nothing."""

import io, base64, csv, re
from urllib.parse import urlsplit, parse_qsl, urlencode
from collections import defaultdict
from tasks import file, require, rows


def logo(path):
    if not path:
        return ""
    from PIL import Image, ImageOps

    p = file(path)
    require(p.stat().st_size <= 5 * 1024 * 1024, "Use a logo below 5 MB.")
    with Image.open(p) as image:
        require(
            image.format in ("JPEG", "PNG", "WEBP")
            and image.width * image.height <= 12000000,
            "Use a PNG, WebP or JPEG logo under 12 megapixels.",
        )
        image.thumbnail((440, 96))
        clean = ImageOps.exif_transpose(image).convert("RGBA")
        clean.info.clear()
        buf = io.BytesIO()
        clean.save(buf, "PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(
            "ascii"
        )


def link(payment, ref):
    if not payment or not ref:
        return None
    split = urlsplit(payment)
    if split.hostname == "buy.stripe.com":
        query = [
            (k, v)
            for k, v in parse_qsl(split.query, keep_blank_values=True)
            if k != "client_reference_id"
        ]
        payment = split._replace(
            query=urlencode(query + [("client_reference_id", ref)])
        ).geturl()
    return dict(url=payment, reference=ref)


def records(events):
    return [
        [e["title"], e["actor"], e["reference"], e["when"]]
        for e in events
        if e.get("reference") and e["status"] in ("Signed", "Submitted")
    ]


def compare(events, path):
    p = file(path)
    require(p.stat().st_size <= 8 * 1024**2, "Choose a CSV smaller than 8 MB.")
    index = defaultdict(list)
    with p.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)

        def key(k):
            return re.sub("[^a-z0-9]", "", k.lower())

        fields = {key(k): k for k in reader.fieldnames or []}
        ref = fields.get("clientreferenceid", fields.get("reference"))
        status = fields.get("paymentstatus", fields.get("status"))
        require(
            ref and status,
            "CSV needs Reference and Status columns. Amount and Currency are optional.",
        )
        for n, row in enumerate(reader):
            require(n < 50000, "Use up to 50,000 records.")
            value = (row.get(ref) or "").strip()
            if value:
                index[value].append(
                    [
                        (row.get(k) or "").strip()[:120]
                        for k in (
                            status,
                            fields.get("amount", ""),
                            fields.get("currency", ""),
                        )
                    ]
                )
    out = []
    for title, actor, ref, _ in records(events):
        matches = index.get(ref, [])
        info = (
            matches[0]
            if len(matches) == 1
            else ["Multiple entries" if matches else "No match", "", ""]
        )
        out.append([title, actor, ref, *info])
    require(out, "No completed submissions with payment references were found.")
    return rows(
        "Document|Participant|Reference|CSV status|Amount|Currency",
        out,
        note="Only the supplied CSV is compared. Confirm payment, amount, currency and any refunds in the provider account.",
    )
