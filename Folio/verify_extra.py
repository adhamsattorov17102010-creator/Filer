import folio as F, io, zipfile, tempfile, datetime
from pathlib import Path

f = F.f
v = F.api({"op": "demo"})


def run(op, **kw):
    return F.api(dict(op=op, id=v["id"], **kw))


for kind in ["docx", "pptx", "xlsx", "svg", "webp", "rtf", "html", "compress"]:
    b = run("export", kind=kind, quality=(120, 70))
    print(kind, len(b))
    if kind == "docx":
        assert "A page to play" in F.import_file("test.docx", b, "")[0].get_text()
    if kind in ["docx", "pptx", "xlsx", "svg", "webp"]:
        assert zipfile.ZipFile(io.BytesIO(b)).testzip() is None
    if kind == "compress":
        assert len(f.open(stream=b)) == 3
run("resize", dimensions=(410, 650), range="1,3", proportional=True)
run("stamp", r=[50, 50, 200, 100], text="APPROVED")
q = f.open(stream=run("export", kind="save"))
assert (
    q[0].rect.width == 410 and q[1].rect.width == 595 and "APPROVED" in q[0].get_text()
)
assert "A page to play" in q[0].get_text()
print("Resize and stamp passed")
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from pyhanko.pdf_utils.reader import PdfFileReader

key = rsa.generate_private_key(65537, 2048)
name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Folio test only")])
now = datetime.datetime.now(datetime.timezone.utc)
cert = (
    x509.CertificateBuilder()
    .subject_name(name)
    .issuer_name(name)
    .public_key(key.public_key())
    .serial_number(1)
    .not_valid_before(now)
    .not_valid_after(now + datetime.timedelta(days=1))
    .sign(key, hashes.SHA256())
)
with tempfile.TemporaryDirectory() as folder:
    p = Path(folder) / "test.pfx"
    p.write_bytes(
        pkcs12.serialize_key_and_certificates(
            b"Test", key, cert, None, serialization.BestAvailableEncryption(b"test")
        )
    )
    signed = F.certificate(
        run("export", kind="save"), str(p), "test", "Regression check"
    )
    assert len(PdfFileReader(io.BytesIO(signed)).embedded_signatures) == 1
    print("Signed PDF reopened with embedded signature")
for lang, word in [
    ("eng", "DOCUMENT"),
    ("uzb", "O‘zbekiston"),
    ("rus", "ДОКУМЕНТ"),
    ("uzb_cyrl", "ЎЗБЕКИСТОН"),
]:
    d = f.open()
    p = d.new_page(width=470, height=160)
    p.insert_text((20, 95), word, fontsize=52, fontfile=F.fontpath(), fontname="Test")
    b = p.get_pixmap(matrix=f.Matrix(2, 2)).tobytes()
    v = F.api(dict(op="open", name="example.png"), b)
    run("ocr", range="1", language=lang)
    result = f.open(stream=run("export", kind="save"))[0].get_text().strip()
    print(lang, result)
    assert result
v = F.api(dict(op="new", paper="A4", style="Plain"))
run("image", data=F.base64.b64encode(b).decode(), r=[20, 20, 300, 150])
ref = F.docs[v["id"]]["d"][0].get_image_info(xrefs=True)[0]["xref"]
run("resizeimage", xref=ref, r=[20, 20, 209, 80])
page = f.open(stream=run("export", kind="save"))[0]
print("New image bounds", [a["bbox"] for a in page.get_image_info()])
assert any(abs(a["bbox"][2] - 209) < 1 for a in page.get_image_info())
