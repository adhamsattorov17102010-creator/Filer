# SPDX-License-Identifier: AGPL-3.0-or-later
"""Validate Windows output paths and detect changes made by other programs."""

import hashlib
import os
import re
from pathlib import Path

UNTRACKED = object()
_RESERVED = re.compile(r"(?i)(CON|AUX|PRN|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])")
CHANGED = "This file changed outside Filer. Your edits are still open. Use Save as and choose a new name."


def validate(path):
    name = Path(path).name
    if (
        not name
        or name.endswith((".", " "))
        or _RESERVED.fullmatch(name.split(".")[0].rstrip())
        or re.search(r'[\x00-\x1f<>:"/\\|?*]', name)
    ):
        raise ValueError("Choose a filename that Windows can save.")


def same(a, b):
    if not a or not b:
        return False
    if Path(a).absolute() == Path(b).absolute():
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def digest(data):
    return hashlib.sha256(data).digest()


def current(path):
    try:
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").digest()
    except FileNotFoundError:
        return None


def check(path, expected):
    if expected is not UNTRACKED and current(path) != expected:
        raise ValueError(CHANGED)
