# SPDX-License-Identifier: AGPL-3.0-or-later
"""One immutable document per renderer. Pixel responses never go to disk."""

import sys, json, struct

out = sys.stdout.buffer
sys.stdout = sys.stderr
import folio as F

stream = sys.stdin.buffer
length = struct.unpack("<Q", stream.read(8))[0]
data = stream.read(length)
if len(data) != length:
    sys.exit(1)
doc = F.read(data)
for ln in stream:
    j, s, r, hide = json.loads(ln)
    p = doc[j].get_pixmap(
        matrix=F.f.Matrix(s, s),
        clip=F.f.Rect(r),
        annots=not hide,
        colorspace=F.f.csRGB,
        alpha=False,
    )
    if not (0 < p.width <= 1800 and 0 < p.height <= 1800 and p.n == 3):
        sys.exit(2)
    out.write(struct.pack("<II", p.width, p.height))
    out.write(p.samples_mv)
    out.flush()
    del p
