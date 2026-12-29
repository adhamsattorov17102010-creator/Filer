# SPDX-License-Identifier: AGPL-3.0-or-later
"""Headless recipes. No scripts, sockets, or arbitrary file paths in --stdio mode."""

import sys, os, time, json, argparse, hashlib
from pathlib import Path
from flows import steps, batchrun, ACTIONS, folder, require, write_new


def schema():
    return {
        "protocol": 1,
        "operations": ACTIONS,
        "request": {
            "type": "object",
            "additionalProperties": False,
            "required": ["files", "steps"],
            "properties": {
                "files": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 200,
                    "items": {"type": "string", "pattern": "^[^/\\\\:]+[.]pdf$"},
                },
                "steps": {"type": "string", "maxLength": 2048},
            },
        },
        "examples": [{"files": ["exam.pdf"], "steps": "ocr eng\ntranscript\ncompress"}],
    }


def restricted(root, dest, job):
    require(
        isinstance(job, dict) and set(job) == {"files", "steps"},
        "Expected files and steps.",
    )
    documents = job["files"]
    require(
        isinstance(documents, list) and 0 < len(documents) <= 200, "Choose 1–200 files."
    )
    seq = job["steps"]
    require(isinstance(seq, str) and len(seq) <= 2048, "Invalid recipe.")
    steps(seq)
    paths = []
    for name in documents:
        require(
            isinstance(name, str)
            and name.lower().endswith(".pdf")
            and not any(c in name for c in "/\\:\0"),
            "Only direct PDF filenames are accepted.",
        )
        path = root / name
        require(
            path.resolve().parent == root
            and path.is_file()
            and not path.is_symlink()
            and path.stat().st_nlink == 1,
            "Input must be a regular PDF in the selected folder.",
        )
        paths.append(path)
    return batchrun(paths, dest, job)[0]


def checks(src, dest):
    inbox = folder(src).resolve()
    out = folder(dest).resolve()
    require(inbox != out, "Select a separate destination.")
    return inbox, out


def scan(inbox):
    for p in sorted(inbox.iterdir()):
        if p.suffix.lower() == ".pdf" and not p.is_symlink() and p.is_file():
            try:
                st = p.stat()
                if st.st_size:
                    yield p, [st.st_size, st.st_mtime_ns]
            except OSError:
                continue


def next_run(schedule, clock=None):
    from datetime import datetime, timedelta
    import re

    require(
        re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", schedule),
        "Use a 24-hour time such as 08:30.",
    )
    now = clock or datetime.now()
    hour, minute = map(int, schedule.split(":"))
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return when if when > now else when + timedelta(days=1)


def watch(args):
    inbox, dest = checks(args["folder"], args["dest"])
    steps(args["steps"])
    interval = int(args.get("interval", 10))
    require(3 <= interval <= 86400, "Check interval must be 3–86400 seconds.")
    state = Path(args["home"]) / "Workflows"
    state.mkdir(exist_ok=True, parents=True)
    key = hashlib.sha256(json.dumps(args, sort_keys=True).encode()).hexdigest()
    checkpoint = state / (key + ".state")
    initial = dict(scan(inbox))
    seen = {} if args.get("existing") else {p.name: z for p, z in initial.items()}
    if checkpoint.exists():
        saved = json.loads(checkpoint.read_text())
        seen = saved["seen"]
        args["start"] = saved["next"]

    def save():
        temp = checkpoint.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(seen=seen, next=args.get("start", 1))))
        os.replace(temp, checkpoint)

    save()
    print("Watching " + str(inbox), flush=True)
    daily = args.get("daily", "").strip()
    while True:
        if daily:
            when = next_run(daily)
            print("Next folder run   " + when.strftime("%Y-%m-%d %H:%M"), flush=True)
            while when.timestamp() > time.time():
                time.sleep(max(0.05, min(30, when.timestamp() - time.time())))
            initial = dict(scan(inbox))
            time.sleep(3)
        else:
            time.sleep(interval)
        current = dict(scan(inbox))
        pending = [
            p
            for p, z in current.items()
            if initial.get(p) == z and seen.get(p.name) != z and complete_print(p)
        ]
        for p in pending:
            result, log = batchrun([p], dest, args)
            r = result[0]
            args["start"] = r["next"]
            seen[p.name] = current[p]
            save()
            print(
                time.strftime("%H:%M:%S")
                + "  "
                + p.name
                + "  ·  "
                + r["status"]
                + "  "
                + (r["message"] or r["output"]),
                flush=True,
            )
        initial = current


def main():
    ap = argparse.ArgumentParser(
        description="Process local documents into a separate output directory."
    )
    ap.add_argument("files", nargs="*")
    ap.add_argument("--dest")
    ap.add_argument("--input")
    ap.add_argument(
        "--daily", default="", help="Run the watched workflow at local time HH:MM"
    )
    ap.add_argument(
        "--steps",
        default="compress",
        help="One operation per line or separate them with |",
    )
    ap.add_argument("--recipe")
    ap.add_argument("--start", type=int)
    for flag in ["schema", "stdio", "watch", "existing", "internal-watch"]:
        ap.add_argument("--" + flag, action="store_true")
    opt = ap.parse_args()
    if opt.schema:
        print(json.dumps(schema(), indent=2))
        return
    if opt.internal_watch:
        return watch(json.loads(sys.stdin.buffer.readline()))
    out = folder(opt.dest).resolve()
    if opt.stdio:
        root, out = checks(opt.input, opt.dest)
        for line in sys.stdin:
            try:
                require(len(line) < 65536, "Request too large.")
                result = {"results": restricted(root, out, json.loads(line))}
            except Exception as e:
                result = {"error": str(e)}
            print(json.dumps(result), flush=True)
        return
    job = (
        json.loads(Path(opt.recipe).read_text(encoding="utf8"))
        if opt.recipe
        else dict(steps=opt.steps.replace("|", "\n"))
    )
    if opt.start is not None:
        job["start"] = opt.start
    if opt.watch or opt.daily:
        job.update(
            daily=opt.daily,
            home=str(Path.home() / ".folio"),
            folder=opt.input,
            dest=opt.dest,
            existing=opt.existing,
        )
        return watch(job)
    sources = opt.files or [p for p, _ in scan(folder(opt.input))]
    result, _ = batchrun(sources, out, job)
    print(json.dumps(result, indent=2))
    return int(any(item["status"] == "Error" for item in result))


def printed(options):
    """Check a stable print output before offering a new, independent copy."""
    from tasks import F, rows, pdf

    root = folder(options["folder"]).resolve()
    if "records" not in options:
        start = dict(scan(root))
        time.sleep(0.45)
        records = []
        waiting = 0
        for path, stamp in sorted(scan(root), key=lambda pair: -pair[1][1]):
            if start.get(path) != stamp or not complete_print(path):
                waiting += 1
                continue
            records.append(
                [
                    path.name,
                    time.strftime("%Y-%m-%d %H:%M", time.localtime(stamp[1] / 1e9)),
                    f"{stamp[0] / 1024:.1f}",
                    stamp,
                ]
            )
        require(
            records,
            "No completed printouts yet. Finish printing to this folder and refresh.",
        )
        return rows(
            "Document|Modified|KB",
            records,
            "Open copy",
            checked=False,
            note="Select one printout or several to combine in the order shown. Originals stay in the inbox. Files still being written or incomplete   "
            + str(waiting),
        )
    selected = options["records"]
    require(1 <= len(selected) <= 100, "Choose 1–100 printouts.")
    total = 0
    combined = F.f.open()
    for name, _, _, stamp in selected:
        path = root / name
        require(
            path.parent == root
            and path.name == name
            and ":" not in name
            and path.suffix.lower() == ".pdf"
            and not path.is_symlink()
            and path.is_file()
            and path.resolve().parent == root,
            "Select a file inside the print inbox.",
        )
        info = path.stat()
        total += info.st_size
        require(total <= 256 * 1024**2, "Select less than 256 MB of printouts.")
        require(
            [info.st_size, info.st_mtime_ns] == stamp and complete_print(path),
            "A printout has changed. Refresh the inbox.",
        )
        raw = path.read_bytes()
        info = path.stat()
        require([len(raw), info.st_mtime_ns] == stamp, "A printout is still changing.")
        with F.read(raw) as doc:
            require(
                not doc.is_repaired, "A damaged printout needs review before importing."
            )
            if len(selected) == 1:
                return pdf(
                    raw,
                    "Copy of " + name,
                    "Review this copy. The printout remains in the inbox.",
                    True,
                )
            combined.insert_pdf(doc)
    return pdf(
        combined,
        "Printouts.pdf",
        "Review the combined pages. Use Organize pages to change their order.",
        True,
    )


def complete_print(path):
    try:
        with path.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                return False
            stream.seek(max(0, path.stat().st_size - 2048))
            return stream.read().rstrip().endswith(b"%%EOF")
    except OSError:
        return False


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(str(e), file=sys.stderr)
        sys.exit(2)
