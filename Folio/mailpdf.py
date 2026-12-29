# SPDX-License-Identifier: AGPL-3.0-or-later
"""Make a static, local PDF from saved Internet and Outlook messages."""

from dataclasses import dataclass, field
from email.parser import BytesParser, Parser
from email import policy
import datetime, io, re, hashlib
from tasks import f, require, file, safe, story, plain, pdf, rows
import webprint


@dataclass
class Letter:
    headers: dict
    text: str = ""
    html: str = ""
    attachments: list = field(default_factory=list)
    inline: dict = field(default_factory=dict)
    omitted: int = 0


def headers(msg):
    return {
        k: " ".join(str(msg.get(k, "")).split())
        for k in ("Subject", "From", "To", "Cc", "Date", "Reply-To", "Message-ID")
    }


def decode(raw, encoding="utf8"):
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", "replace").rstrip("\0")
    try:
        return raw.decode(encoding or "utf8").rstrip("\0")
    except (LookupError, UnicodeError):
        return raw.decode("cp1252", "replace").rstrip("\0")


def internet(raw):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    letter = Letter(headers(msg))
    require(
        any(letter.headers.values()) or msg.get("MIME-Version"),
        "Choose a saved Internet mail message.",
    )

    def visit(part):
        cid = str(part.get("Content-ID", "")).strip().strip("<>")
        typ = part.get_content_type()
        attach = part.get_content_disposition() == "attachment" or part.get_filename()
        if (
            part.is_multipart()
            and not attach
            and part.get_content_maintype() == "multipart"
        ):
            for item in part.iter_parts():
                visit(item)
            return
        if part.is_multipart():
            letter.omitted += 1
            return
        data = part.get_payload(decode=True)
        if data is None:
            return
        if not attach and typ in ("text/plain", "text/html"):
            attr = "html" if typ == "text/html" else "text"
            value = decode(data, part.get_content_charset())
            if getattr(letter, attr):
                value = ("\n" if attr == "text" else "<br>") + value
            setattr(letter, attr, getattr(letter, attr) + value)
            return
        if cid and typ.startswith("image/"):
            letter.inline[cid] = data
            if part.get_content_disposition() != "attachment":
                return
        if data:
            letter.attachments.append(
                (
                    safe(
                        part.get_filename()
                        or "Part-%d.bin" % (len(letter.attachments) + 1)
                    ),
                    data,
                )
            )

    visit(msg)
    return letter


def outlook(raw):
    import olefile

    require(
        olefile.isOleFile(io.BytesIO(raw)),
        "This is not a supported Outlook MSG document.",
    )
    with olefile.OleFileIO(io.BytesIO(raw)) as ole:
        paths = ole.listdir()
        mapping = {tuple(x.upper() for x in p): p for p in paths if len(p) <= 2}

        def binary(name, sub=()):
            path = mapping.get(sub + (name.upper(),))
            if path:
                with ole.openstream(path) as stream:
                    return stream.read()
            return b""

        def prop(key, sub=()):
            return binary("__substg1.0_" + key, sub)

        fixed = binary("__properties_version1.0")
        fields = {
            int.from_bytes(fixed[i : i + 4], "little"): int.from_bytes(
                fixed[i + 8 : i + 16], "little"
            )
            for i in range(32, len(fixed) - 15, 16)
        }
        cp = fields.get(0x3FFD0003, 1252) & 0xFFFFFFFF

        def value(key, sub=()):
            wide = prop(key + "001F", sub)
            if wide:
                return wide.decode("utf-16le", errors="replace").rstrip("\0")
            return decode(prop(key + "001E", sub), "cp" + str(cp))

        info = headers(
            Parser(policy=policy.default).parsestr(value("007D"), headersonly=True)
        )
        for k, tag in (
            ("Subject", "0037"),
            ("From", "0C1A"),
            ("To", "0E04"),
            ("Cc", "0E03"),
            ("Message-ID", "1035"),
        ):
            info[k] = info.get(k) or value(tag)
        addr = value("5D01") or value("0C1F")
        if "@" in addr and addr not in info["From"]:
            info["From"] = (info["From"] + " <" + addr + ">").strip()
        if not info["Date"]:
            ticks = fields.get(0x00390040) or fields.get(0x0E060040)
            if ticks and ticks < 2650467744000000000:
                info["Date"] = (
                    datetime.datetime(1601, 1, 1)
                    + datetime.timedelta(microseconds=ticks // 10)
                ).strftime("%Y-%m-%d %H:%M UTC")
        rich = prop("10130102")
        charset = re.search(rb"charset\s*=\s*['\" ]?([\w-]{2,25})", rich[:4000], re.I)
        encoding = (
            charset.group(1).decode()
            if charset
            else "cp" + str(fields.get(0x3FDE0003, 65001) & 0xFFFFFFFF)
        )
        message = Letter(info, value("1000"), value("1013") or decode(rich, encoding))
        roots = sorted(
            {
                p[0].upper()
                for p in paths
                if len(p) >= 2 and p[0].lower().startswith("__attach_version1.0_#")
            }
        )
        for name in roots:
            sub = (name,)
            data = prop("37010102", sub)
            if not data:
                message.omitted += 1
                continue
            cid = value("3712", sub).strip("<>")
            if cid and "cid:" + cid in message.html:
                message.inline[cid] = data
                continue
            filename = (
                value("3707", sub)
                or value("3704", sub)
                or "Attachment-%d.bin" % (len(message.attachments) + 1)
            )
            message.attachments.append((safe(filename), data))
        require(
            message.text.strip() or message.html.strip(),
            "This MSG has no supported plain text or HTML body. Save RTF-only mail as EML first.",
        )
        return message


def parse(ext, raw):
    require(ext in (".eml", ".msg"), "Select an EML or Outlook MSG file.")
    require(0 < len(raw) <= 100_000_000, "Choose a message below 100 MB.")
    m = internet(raw) if ext == ".eml" else outlook(raw)
    require(
        m.text.strip() or m.html.strip() or m.attachments,
        "No readable message body or attachments.",
    )
    return m


def make(m, options=None):
    a = options or {}
    style = a.get("headers", "Standard")
    heading = []
    if style != "None":
        heading.append("<h1>" + plain(m.headers.get("Subject") or "Message") + "</h1>")
        if style != "Subject only":
            keys = ["From", "To", "Cc", "Date"]
            if style == "Detailed":
                keys += ["Reply-To", "Message-ID"]
            heading.extend(
                "<p><strong>" + k + "</strong> &nbsp; " + plain(m.headers[k]) + "</p>"
                for k in keys
                if m.headers[k]
            )
        heading.append("<hr>")
    if m.html and (a.get("body") != "Plain text" or not m.text):
        body = webprint.fragment(
            m.html, inline=m.inline, images=a.get("inline_pictures", True)
        )
        if not re.sub("<[^>]*>", "", body).strip() and "<img " not in body:
            body = plain(m.text)
    else:
        body = plain(m.text)
    require(
        body.strip() or m.attachments,
        "No printable mail body. Try plain text or include embedded images.",
    )
    mode = a.get("attachments", "List only")
    files = m.attachments if mode != "Omit" else []
    if mode == "Embed selected":
        chosen = {int(v[0]) for v in a.get("records", [])}
        files = [v for i, v in enumerate(files, 1) if i in chosen]
        require(files, "Choose at least one available attachment.")
    footer = ""
    if files:
        footer = "<hr><h2>Attachments</h2>" + "".join(
            "<p>" + plain(name) + f" &nbsp; {len(data):,} bytes</p>"
            for name, data in files
        )
    if m.omitted and mode != "Omit":
        footer += f"<p>Nested or unsupported items skipped &nbsp; {m.omitted}</p>"
    converted = story(
        "".join(heading) + "<section>" + body + "</section>" + footer,
        "h1{font-size:19pt}h2{font-size:13pt}p{margin:5pt 0}hr{color:#bfcadd}",
    )
    if mode == "Embed selected":
        with f.open(stream=converted) as doc:
            for i, (n, b) in enumerate(files, 1):
                key = f"{i:04} {n}"
                doc.embfile_add(key, b, filename=n, ufilename=n)
                require(
                    doc.embfile_get(key) == b, "Unable to preserve the selected file."
                )
            return doc.tobytes(garbage=4, deflate=True)
    return converted


def convert(a):
    path = file(a["path"])
    raw = path.read_bytes()
    m = parse(path.suffix.lower(), raw)
    if a["attachments"] == "Embed selected":
        require(
            m.attachments,
            "No supported file attachments found. Choose List only or Omit.",
        )
        digest = hashlib.sha256(raw).hexdigest()
        if "records" not in a:
            return rows(
                "Number|File|Bytes",
                [[i, n, len(raw)] for i, (n, raw) in enumerate(m.attachments, 1)],
                "Embed checked files",
                "Only selected originals will be inside this PDF. Review the names and share only files you intend to include.",
                checked=False,
                again={"mail_hash": digest},
            )
        require(
            a.get("mail_hash") == digest,
            "The message changed. Select its attachments again.",
        )
    return pdf(
        make(m, a),
        safe(path.stem) + ".pdf",
        "Check the converted message before sharing. Remote resources and active content are omitted.",
        copy=True,
    )
