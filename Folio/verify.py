"""Folio engine regression tests. Run with python verify.py beside folio.py."""

import base64, io, zipfile
import folio as F

f = F.f
v = F.api(dict(op="demo"))


def run(op, **kw):
    return F.api(dict(id=v["id"], op=op, **kw))


def out():
    return f.open(stream=run("export", kind="save"))


def enc(b):
    return base64.b64encode(b).decode()


initial = run("export", kind="save")
r, t, fs, c, o, di, font = run("layer")["spans"][1]
run("replace", r=r, dir=di, text="Sample", origin=o, font="sans", size=fs)
assert "Sample" in out()[0].get_text() and t not in out()[0].get_text()
run("undo")
assert t in out()[0].get_text()
run("redo")
assert "Sample" in out()[0].get_text()
run("undo")
run("text", at=[50, 702], text="Additional line", font="bold")
assert "Additional line" in out()[0].get_text()
run("move", to=3)
assert t in out()[2].get_text()
run("move", i=2, to=1)
assert t in out()[0].get_text()
run("duplicate")
assert len(out()) == 4
run("delete", range="2")
assert len(out()) == 3
run("rotate", range="1-2", angle=90)
assert out()[1].rotation == 90
run("undo")
run("blank", paper="A4", style="Grid")
assert len(out()) == 4
run("merge", sources=[enc(initial), enc(initial)], here=False)
assert len(out()) == 10
run("undo")
run("textbox", i=1, text="School", r=[20, 50, 240, 80])
run("checkbox", i=1, text="Done", r=[30, 100, 55, 125])
for r, x, n, val, kind, options in run("layer", i=1)["fields"]:
    run("field", i=1, xref=x, value=True if kind == 2 else "Folio")
q = out()
p = q[1]
values = [w.field_value for w in p.widgets()]
print("Fields:", values)
assert "Folio" in values and "Yes" in values
r = [42, 505, 320, 534]
for k in ["highlight", "strikeout", "underline", "ellipse", "rectangle"]:
    run(k, r=r)
for k in ["line", "arrow"]:
    run(k, at=[40, 300], end=[120, 360])
run("pen", points=[[50, 50], [100, 75], [50, 80]])
run("note", at=[45, 100], text="Check this")
assert len(run("notes")) == 9
assert b"Check this" in run("export", kind="comments")
run("remove", xref=run("notes")[-1][1])
assert len(run("notes")) == 8
run("bookmark", text="Entry")
assert out().get_toc()[-1][1] == "Entry"
run("unmark", index=3)
run("metadata", meta=dict(author="Folio"))
assert out().metadata["author"] == "Folio"
for k in ("numbers", "watermark"):
    run(k, range="", text="Example {page}")
assert "Example 2" in out()[1].get_text()
run("flatten")
assert not run("notes")
run("undo")
run("redact", r=[40, 76, 480, 115])
assert t not in out()[0].get_text()
run("undo")
run("crop", r=[20, 20, 520, 720])
assert out()[0].rect.width == 500
run("undo")
for kind in ("png", "jpg", "split"):
    z = zipfile.ZipFile(io.BytesIO(run("export", kind=kind, range="1,3-4")))
    assert len(z.namelist()) == 3 and not z.testzip()
for kind in ("compact", "small", "extract"):
    b = run("export", kind=kind, range="2-3")
    assert len(f.open(stream=b)) == (2 if kind == "extract" else 4)
b = run("export", kind="protect", password="test123")
q = f.open(stream=b)
assert q.needs_pass and not q.authenticate("bad") and q.authenticate("test123")
expected = out()
src = F.api({"op": "open", "name": "roundtrip.pdf", "password": "test123"}, b)
assert src["encrypted"]
document = F.docs[src["id"]]["d"]
assert len(expected) == len(document)
for i in range(len(document)):
    assert document[i].get_text() == expected[i].get_text()
    assert document[i].get_pixmap().digest == expected[i].get_pixmap().digest
F.api(dict(id=src["id"], op="note", at=(40, 100), text="Test"))
F.api(dict(id=src["id"], op="undo"))
assert F.docs[src["id"]]["d"][0].get_text() == expected[0].get_text()
print("Protected file reopened with matching text and page images.")
scan = f.open()
scan.new_page(width=440, height=200).insert_text(
    (20, 100), "ALPINE FOREST", fontsize=36
)
img = scan[0].get_pixmap(matrix=f.Matrix(2, 2)).tobytes()
run("image", r=[40, 30, 400, 230], data=enc(img))
assert out()[0].get_images()
v = F.api(dict(op="open", name="scan.png"), img)
assert not run("find", q="alpine")
run("ocr", range="1")
print("OCR:", out()[0].get_text())
assert run("find", q="alpine")
print("All engine checks passed.")
