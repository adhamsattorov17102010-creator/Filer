# SPDX-License-Identifier: AGPL-3.0-or-later
"""Isolated scanner image import. Scanner bytes come over the private job pipe."""

from pathlib import Path
import folio as F
from folio import require, f


def open_scan(raw):
    require(len(raw) <= 512 * 1024**2, "Choose a scan smaller than 512 MB.")
    # Inspect image headers before converting. A very small compressed input
    # may otherwise expand to a bitmap too large for the scan worker.
    if not raw.startswith(b"%PDF"):
        from PIL import Image, UnidentifiedImageError
        from io import BytesIO

        try:
            with Image.open(BytesIO(raw)) as image:
                require(
                    image.width * image.height <= 100_000_000,
                    "Scan is too large. Reduce scanner resolution.",
                )
        except Image.DecompressionBombError as exc:
            raise ValueError("Scan is too large. Reduce scanner resolution.") from exc
        except UnidentifiedImageError:
            pass  # Let MuPDF try other supported scanner formats.
    return F.read(raw)


def convert(raw=b"", path=None):
    if path:
        filename = Path(path)
        require(filename.is_file(), "This scan is no longer available.")
        require(
            filename.stat().st_size <= 512 * 1024**2,
            "Choose a scan smaller than 512 MB.",
        )
        raw = filename.read_bytes()
    require(raw, "The scanner did not return an image.")
    with open_scan(raw) as doc:
        require(
            len(doc) > 0 and all(min(p.rect.width, p.rect.height) > 0 for p in doc),
            "This scan contains an invalid page.",
        )
        return F.snap(doc), len(doc)


def combine(items, progress):
    require(items, "No pages have been captured.")
    with f.open() as result:
        for i, raw in enumerate(items):
            progress(i + 1)
            with open_scan(raw) as doc:
                result.insert_pdf(doc)
        return result.tobytes(garbage=2, deflate=True)
