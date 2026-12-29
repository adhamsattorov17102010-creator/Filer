# SPDX-License-Identifier: AGPL-3.0-or-later
"""Host-only status and response registers reconstructed from local session logs."""

from tasks import require, json, Path, rows, output, io, f, pdf, hashlib, file, task
from collections import defaultdict, Counter


def roster(space):
    data = {
        "role": space.role,
        "people": list(space.keys),
        "documents": [[z["name"], z["digest"]] for z in space.docs],
    }
    (space.dest / "Roster.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf8"
    )


def read_log(path):
    path = file(path)
    info = json.loads(file(path.parent / "Roster.json").read_text(encoding="utf8"))
    events = [
        json.loads(line)
        for line in path.read_text(encoding="utf8").splitlines()
        if line.strip()
    ]
    require(
        isinstance(info, dict)
        and len(info["people"]) <= 100
        and len(info["documents"]) <= 25
        and len(events) <= 5200,
        "Choose a Filer workspace activity log.",
    )
    return info, events


def state(events):
    active = {}
    resolved = {}
    for e in events:
        pos = (e["actor"], e["doc"])
        if e["status"] in (
            "Opened",
            "Comment",
            "Reply",
            "Reviewed",
            "Signed",
            "Submitted",
            "Declined",
            "Queued",
            "Done",
            "Cancelled",
            "Failed",
            "Running",
        ):
            if e["status"] != "Opened" or pos not in active:
                active[pos] = e["status"]
        if e["status"] in ("Resolved", "Reopened"):
            resolved[e["thread"]] = e["status"] == "Resolved"
    return active, resolved


def review(events):
    active, resolved = state(events)
    result = []
    for e in events:
        if e["status"] not in ("Comment", "Reply"):
            continue
        root = e.get("thread") or e.get("id", "")
        result.append(
            [
                e["title"],
                e["page"],
                e["actor"],
                e["status"],
                "Resolved" if resolved.get(root) else "Open",
                e["text"],
                e["when"],
                root,
                e["doc"],
            ]
        )
    return result


STATUS = "Document|Participant|Progress|Comments|Open threads|Last activity (UTC)|Access|Document number"
COMMENTS = "Document|Page|Participant|Type|Status|Discussion|Time (UTC)|Thread"


def progress(info, events):
    active, resolved = state(events)
    revoked = set()
    feedback = Counter()
    pending = Counter()
    latest = {}
    for e in events:
        k = e["actor"], e["doc"]
        if e["status"] == "Revoked":
            revoked.add(e["actor"])
        if e["status"] in ("Comment", "Reply"):
            feedback[k] += 1
        if e["status"] == "Comment" and not resolved.get(e.get("id")):
            pending[e["doc"]] += 1
        latest[k] = e["when"]
    result = []
    for i, (name, _) in enumerate(info["documents"]):
        for user in info["people"]:
            k = user, i
            result.append(
                [
                    name,
                    user,
                    active.get(k, "Waiting"),
                    feedback[k],
                    pending[i],
                    latest.get(k, ""),
                    "Revoked" if user in revoked else "Invited",
                    i + 1,
                ]
            )
    return result


def workbook(info, events):
    import xlsxwriter

    buf = io.BytesIO()
    book = xlsxwriter.Workbook(
        buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    )
    header = book.add_format(
        {
            "font_color": "#FFFFFF",
            "bg_color": "#183649",
            "bold": True,
            "valign": "vcenter",
        }
    )
    cell = book.add_format({"valign": "top", "text_wrap": True})

    def sheet(title, columns, records, widths):
        ws = book.add_worksheet(title)
        ws.freeze_panes(1, 2)
        ws.set_row(0, 25)
        ws.write_row(0, 0, columns, header)
        for i, w in enumerate(widths):
            ws.set_column(i, i, w)
        for j, r in enumerate(records, 1):
            ws.write_row(j, 0, r[: len(columns)], cell)
            ws.set_row(j, 42 if max(len(str(x)) for x in r) > 42 else 22)
        ws.autofilter(0, 0, len(records), len(columns) - 1)
        ws.hide_gridlines(2)

    sheet(
        "Progress",
        STATUS.split("|"),
        progress(info, events),
        [29, 21, 17, 13, 17, 29, 15, 20],
    )
    if info["role"] == "Review":
        sheet(
            "Discussions",
            COMMENTS.split("|"),
            review(events),
            [26, 9, 18, 13, 13, 68, 29, 20],
        )
    if info["role"] == "Form":
        sheet(
            "Responses",
            ["Document", "Participant", "Field", "Answer", "Time (UTC)", "PDF file"],
            [
                [e["title"], e["actor"], key, val, e["when"], e.get("file", "")]
                for e in events
                if e["status"] == "Submitted"
                for key, val in e["values"].items()
            ],
            [27, 19, 26, 48, 28, 28],
        )
    if info["role"] == "Sign":
        sheet(
            "Agreements",
            [
                "Document",
                "Participant",
                "Decision",
                "Typed name",
                "Reason",
                "Time (UTC)",
                "Record",
                "Original SHA-256",
            ],
            [
                [
                    e["title"],
                    e["actor"],
                    e["status"],
                    e.get("typed", ""),
                    e.get("text", ""),
                    e["when"],
                    e.get("file", ""),
                    e.get("digest", ""),
                ]
                for e in events
                if e["status"] in ("Signed", "Declined")
            ],
            [25, 18, 15, 26, 38, 30, 30, 40],
        )
    import agreement

    refs = agreement.records(events)
    if refs:
        sheet(
            "Payment references",
            ["Document", "Participant", "Reference", "Time (UTC)"],
            refs,
            [29, 21, 42, 29],
        )
    book.close()
    return buf.getvalue()


def consolidate(source, info, events, number):
    idx = int(number) - 1
    require(
        0 <= idx < len(info["documents"]), "Use a document number listed in Progress."
    )
    raw = file(source).read_bytes()
    title, digest = info["documents"][idx]
    require(
        hashlib.sha256(raw).hexdigest() == digest,
        "Choose the exact PDF shared for this document number.",
    )
    threads = defaultdict(list)
    for row in review(events):
        if row[-1] == idx:
            threads[row[7]].append(row)
    require(threads, "There are no comments for this document.")
    q = f.open(stream=raw, filetype="pdf")
    counts = Counter()
    for items in threads.values():
        parent = 0
        for row in items:
            _, num, actor, role, status, body, when, *_ = row
            pg = q[num - 1]
            x, y = 14 + 26 * (counts[num] // 15), 16 + 26 * (counts[num] % 15)
            mark = pg.add_text_annot(
                (
                    min(x, max(1, pg.cropbox.width - 20)),
                    min(y, max(1, pg.cropbox.height - 20)),
                ),
                body,
            )
            mark.set_info(title=actor, subject="Team review · " + status)
            if parent:
                mark.set_irt_xref(parent)
            else:
                parent = mark.xref
                counts[num] += 1
            mark.update()
            if status == "Resolved" and role == "Comment":
                q.xref_set_key(mark.xref, "StateModel", "(Review)")
                q.xref_set_key(mark.xref, "State", "(Accepted)")
    return pdf(
        q,
        "Review notes.pdf",
        "Page comments are placed in the margin. Replies are linked to their original comment. Confirm the copy before saving.",
        copy=True,
    )


@task(
    "teamlog",
    "Workspace progress and responses",
    "path:Session activity.jsonl=@file;mode=Progress|Discussions|Export workbook|Collect PDF comments|Compare payment records;payment_csv:Provider records CSV=@file;source:Original PDF for comments=@file;number:Document number=1",
    "Review all participants and documents. To collect comments, select the original shared PDF and its number from Progress. The workbook may contain personal responses.",
    group="services",
    needs=False,
)
def review_log(d, a):
    info, events = read_log(a["path"])
    if a["mode"] == "Compare payment records":
        import agreement

        return agreement.compare(events, a["payment_csv"])
    if a["mode"] == "Export workbook":
        return output(
            workbook(info, events),
            "Workspace.xlsx",
            "The file contains private session records. Store it in a trusted folder.",
        )
    if a["mode"] == "Collect PDF comments":
        return consolidate(a["source"], info, events, a["number"])
    if a["mode"] == "Discussions":
        return rows(COMMENTS, review(events))
    return rows(
        STATUS,
        progress(info, events),
        note="Progress is per participant and document. Open thread counts are shared by the document. Invitations stop working when the session closes.",
    )


def fields(d):
    from distribution import excluded

    skip = excluded(d)
    result = {}
    for p in d:
        for w in p.widgets():
            name = w.field_name
            k = w.field_type
            if (
                not name
                or name in skip
                or w.field_flags & 1
                or k not in (2, 3, 4, 5, 7)
                or (k == 7 and w.field_flags & 8192)
                or (k == 4 and w.field_flags & 2097152)
            ):
                continue
            entry = result.setdefault(
                name,
                dict(
                    name=name,
                    label=(w.field_label if k != 5 else "") or name,
                    required=False,
                    check=k == 2,
                    options=[],
                    multiline=k == 7 and bool(w.field_flags & 4096),
                    limit=4096,
                ),
            )
            entry["required"] |= bool(w.field_flags & 2)
            if k == 7:
                entry["limit"] = min(4096, w.text_maxlen or 4096)
            if k in (3, 4):
                opts = w.choice_values or []
                if not opts or not all(isinstance(x, str) for x in opts):
                    result.pop(name, None)
                    continue
                entry["options"] = opts
            if k == 5:
                flag, val = d.xref_get_key(w.xref, "FolioChoice")
                entry["options"].append(val if flag == "string" else w.on_state())
    return list(result.values())


def validate(values, fields):
    require(isinstance(values, dict) and values, "Enter the form answers.")
    require(set(values) <= {field["name"] for field in fields},
            "The answers contain an unknown field. Reload the current form.")
    checked = {}
    for field in fields:
        val = values.get(field["name"], "")
        require(
            isinstance(val, str)
            and len(val) <= field["limit"]
            and (val.strip() or not field["required"]),
            "Review required fields and response lengths.",
        )
        if field["check"]:
            require(val in ("", "yes"), "Select a valid checkbox response.")
        if field["options"]:
            require(not val or val in field["options"], "Select a listed choice.")
        checked[field["name"]] = val
    return checked
