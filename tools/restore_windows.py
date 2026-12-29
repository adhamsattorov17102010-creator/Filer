# SPDX-License-Identifier: AGPL-3.0-or-later
"""Restore the exact approved Windows runtime from local files or wheel archives.

Only paths and hashes in windows-inputs.sha256 are accepted. Existing files
are checked in place. This tool never launches anything from the input.
"""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "Folio"
SITE = "runtime/Lib/site-packages/"


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def restore(sources):
    expected = {}
    for row in Path(__file__).with_name("windows-inputs.sha256").read_text().splitlines():
        digest, path = row.split("  ",1)
        target = (APP / path).resolve()
        if not target.is_relative_to(APP) or target.is_symlink():
            raise ValueError("Unexpected runtime path")
        if target.is_file():
            if fingerprint(target.read_bytes()) != digest:
                raise ValueError("Different file already present: " + path)
            continue
        expected[path] = digest
    start = len(expected)
    def take(name, read):
        candidates = [name, "runtime/" + name, SITE + name]
        if name == "pypdfium2_raw/pdfium.dll":
            candidates.append("runtime/pdfium.dll")
        if name.endswith(".dll"):
            candidates.append("runtime/" + Path(name).name)
        for path in candidates:
            if path not in expected:
                continue
            data = read()
            if fingerprint(data) != expected[path]:
                continue
            target = APP / path
            target.parent.mkdir(exist_ok=True, parents=True)
            with target.open("xb") as dest:
                dest.write(data)
            del expected[path]
            break
    take("python312._pth", lambda: b"python312.zip\n.\nLib/site-packages\n..\n")
    for source in sources:
        for entry in (source.rglob("*") if source.is_dir() else [source]):
            if entry.is_symlink() or not entry.is_file():
                continue
            if entry.suffix.lower() in (".zip", ".whl"):
                with ZipFile(entry) as archive:
                    for info in archive.infolist():
                        if not info.is_dir() and info.file_size < 128*1024**2:
                            take(info.filename, lambda: archive.read(info))
            name = entry.relative_to(source).as_posix() if source.is_dir() else entry.name
            take(name, entry.read_bytes)
            if entry.name.endswith(".traineddata"):
                take(entry.name, entry.read_bytes)
    if expected:
        raise SystemExit(f"Missing or different inputs ({len(expected)}):\n" +
                         "\n".join(sorted(expected)[:18]))
    print(f"Windows inputs verified. Restored {start} files without replacing existing files.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sources", type=Path, nargs="*")
    restore(p.parse_args().sources)
