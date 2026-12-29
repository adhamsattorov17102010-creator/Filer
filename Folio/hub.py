# SPDX-License-Identifier: AGPL-3.0-or-later
"""One isolated, short-lived workspace with an explicit selection of shared inputs."""

import json, base64, secrets, ssl, ipaddress, datetime, time, hashlib, sys, threading, queue
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
import tasks as T, governance as G
import agreement
import teamrecord, jobrunner
from tasks import f, F, require
from flows import write_new, transform, steps
from connected import extracts, pages, https

ROLES = ("Review", "Sign", "Form", "Phone", "Process")
TOOLS = {
    "Searchable copy": "ocr\ncompress",
    "Compress": "compress",
    "Extract text": "transcript",
    "Rotate right": "rotate 90",
    "Clean copy": "clean\ncompress",
}


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def send(event, **data):
    print(json.dumps(dict(event=event, **data)), flush=True)


def b64(data):
    return base64.b64encode(data).decode("ascii")


def snapshot(raw):
    with F.read(raw) as doc:
        require(
            len(doc) <= 2500 and doc.is_pdf,
            "Only PDF documents of up to 2,500 pages are supported.",
        )
        return len(doc), teamrecord.fields(doc)


class Workspace:
    def __init__(self, options, policy=None, update=lambda *args, **kw: None):
        self.opts = options
        self.policy = G.settings() if policy is None else policy
        self.role = options["role"]
        self.update = update
        self.events = []
        self.jobs = {}
        self.runner = jobrunner.Runner(self)
        self.uploaded = 0
        require(self.role in ROLES, "Select a workspace type.")
        G.check(
            {"Phone": "phonescan", "Process": "api"}.get(self.role, "team"), self.policy
        )
        self.dest = T.folder(options["dest"]) / (
            "Filer-"
            + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            + "-"
            + secrets.token_hex(3)
        )
        G.check("export", self.policy, destination=self.dest)
        self.dest.mkdir(mode=0o700)
        self.docs = []
        self.brand = self.policy.get("organization") or options.get("brand") or "Filer"
        self.logo = agreement.logo(self.policy.get("logo") or options.get("logo"))
        self.payment = (
            https(options["payment"])
            if options.get("payment") and self.role in ("Form", "Sign")
            else ""
        )
        if self.payment:
            G.check("network", self.policy, address=self.payment)
        if self.role != "Phone":
            paths = options["paths"]
            require(1 <= len(paths) <= 25, "Share between 1 and 25 PDFs.")
            require(
                sum(T.file(x).stat().st_size for x in paths) < 256 * 1048576,
                "Select less than 256 MB in total.",
            )
            for path in paths:
                p = T.file(path)
                raw = p.read_bytes()
                require(raw.startswith(b"%PDF-"), "Select PDF files only.")
                n, fields = snapshot(raw)
                if self.role == "Form":
                    require(
                        fields,
                        "Each form needs a supported editable response field.",
                    )
                self.docs.append(
                    dict(
                        name=p.name,
                        raw=raw,
                        n=n,
                        fields=fields,
                        digest=hashlib.sha256(raw).hexdigest(),
                    )
                )
        names = list(
            dict.fromkeys(
                x.strip() for x in options["people"].splitlines() if x.strip()
            )
        )
        require(
            1 <= len(names) <= 100
            and all(len(n) <= 80 and n.isprintable() for n in names),
            "Enter a name per participant. Limit names to 80 characters.",
        )
        if self.policy.get("allowedParticipants"):
            require(
                set(names) <= set(self.policy["allowedParticipants"]),
                "One or more names are not permitted.",
            )
        self.keys = {n: secrets.token_urlsafe(32) for n in names}
        ttl = min(
            int(self.policy.get("maxSessionMinutes", 480)),
            int(options.get("minutes", 30)),
            480,
        )
        require(ttl >= 1, "Choose a duration from 1 to 480 minutes.")
        self.expiry = time.monotonic() + ttl * 60
        self.tools = list(
            dict.fromkeys(
                t.strip()
                for t in options.get("tools", "").splitlines()
                if t.strip() in TOOLS
            )
        )
        if self.role == "Process":
            require(self.tools, "Select allowed tasks.")
        self.resources = []
        if self.role == "Review":
            for line in options.get("resources", "").splitlines():
                if line.strip():
                    require(
                        len(self.resources) < 20 and len(line) < 2000,
                        "Share up to 20 reference addresses.",
                    )
                    G.check("network", self.policy, address=line.strip())
                    self.resources.append(https(line.strip()))
        teamrecord.roster(self)
        self.record("Host", "Started")

    def record(self, actor, status, doc=-1, **extra):
        entry = dict(when=now(), actor=actor, status=status, doc=doc, **extra)
        if doc >= 0:
            entry["title"] = self.docs[doc]["name"]
        with (self.dest / "activity.jsonl").open("a", encoding="utf8") as log:
            log.write(json.dumps(entry) + "\n")
        self.events.append(entry)
        self.update("event", entry=entry)

    def auth(self, key, peer=""):
        if time.monotonic() < self.expiry and isinstance(key, str) and key.isascii():
            for name, secret in self.keys.items():
                if secrets.compare_digest(key, secret):
                    if self.policy.get("requireClientCertificates") and peer != name:
                        break
                    return name
        raise PermissionError("The invitation is invalid or expired.")

    def revoke(self, name):
        if self.keys.pop(name, None):
            for key, job in self.jobs.items():
                if job["owner"] == name and job["status"] in ("Queued", "Running"):
                    self.runner.cancel(key)
            self.record(name, "Revoked")

    def api(self, name, req):
        require(
            name in self.keys and time.monotonic() < self.expiry,
            "This session is closed.",
        )
        require(len(self.events) < 5000, "Session event limit reached.")
        op = req["action"]
        if op == "list":
            status, _ = teamrecord.state(self.events)
            return dict(
                resources=self.resources,
                progress=[
                    status.get((name, i), "Waiting") for i in range(len(self.docs))
                ],
                role=self.role,
                brand=self.brand,
                logo=self.logo,
                payments={
                    str(e["doc"]): agreement.link(self.payment, e["reference"])
                    for e in self.events
                    if e["actor"] == name and e.get("reference")
                },
                user=name,
                tools=self.tools,
                docs=[
                    dict(
                        name=z["name"],
                        n=z["n"],
                        fields=z["fields"] if self.role == "Form" else [],
                    )
                    for z in self.docs
                ],
                events=[
                    e
                    for e in self.events
                    if (e["actor"] == name and e["status"] != "Opened")
                    or (
                        self.role == "Review"
                        and e["status"]
                        in ("Comment", "Reviewed", "Reply", "Resolved", "Reopened")
                    )
                ],
            )
        if self.role == "Phone":
            require(
                op == "upload" and self.uploaded < 250 * 1024**2,
                "Photo upload unavailable.",
            )
            data = base64.b64decode(req["image"], validate=True)
            require(len(data) <= 12000000, "Image too large.")
            from PIL import Image, ImageOps
            import io

            with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as img:
                require(img.width * img.height <= 28000000, "Use a smaller image.")
                out = T.picture(
                    ImageOps.exif_transpose(img).convert("RGB"), "JPEG", quality=94
                )
            self.uploaded += len(out)
            path = write_new(self.dest, f"Photo {len(self.events):04}.jpg", out)
            self.record(name, "Received", file=path.name)
            return {"note": "Photo received"}
        if self.role == "Review" and op == "ask":
            query = str(req["question"])[:240]

            def source():
                for z in self.docs:
                    with F.read(z["raw"]) as d:
                        yield from pages(d, z["name"])

            text = extracts(source(), query, 6)
            index = int(req.get("doc", 0))
            require(0 <= index < len(self.docs), "Choose a document.")
            num = int(req.get("page", 1))
            require(1 <= num <= self.docs[index]["n"], "Choose a page.")
            self.record(
                name,
                "Comment",
                index,
                text=query + "\n" + text,
                page=num,
                id=secrets.token_hex(8),
            )
            return {"note": text}
        if self.role == "Process" and op == "jobs":
            return {
                "jobs": [
                    dict(id=k, status=v["status"], document=v["index"], tool=v["tool"])
                    for k, v in self.jobs.items()
                    if v["owner"] == name
                ]
            }
        if self.role == "Process" and op in ("download", "cancel", "retry"):
            require(req.get("id") in self.jobs, "Unknown job.")
            job = self.jobs[req["id"]]
            require(job["owner"] == name, "Unknown job.")
            if op == "cancel":
                self.runner.cancel(req["id"])
                return {"note": "Cancelled"}
            if op == "retry":
                require(
                    job["status"] in ("Failed", "Cancelled"),
                    "Retry a failed or cancelled job.",
                )
                return self.api(
                    name, dict(action="queue", doc=job["index"], tool=job["tool"])
                )
            require(job["status"] == "Done", "The job is not complete.")
            return {"file": b64(job["file"].read_bytes()), "name": job["file"].name}
        index = int(req.get("doc", 0))
        require(0 <= index < len(self.docs), "Select a document.")
        item = self.docs[index]
        pg = int(req.get("page", 1))
        require(1 <= pg <= item["n"], "Invalid page.")
        if op == "page":
            with F.read(item["raw"]) as d:
                im = T.pixels(d[pg - 1], 108)
                im.thumbnail((1600, 1900))
                if not any(
                    e["actor"] == name and e["doc"] == index and e["status"] == "Opened"
                    for e in self.events
                ):
                    self.record(name, "Opened", index)
                return dict(image=b64(T.picture(im, "JPEG", quality=86)))
        if self.role == "Process" and op == "queue":
            require(
                len(self.jobs) < 60 and req["tool"] in self.tools,
                "Task is not allowed or the job quota is full.",
            )
            jid = secrets.token_hex(8)
            self.jobs[jid] = dict(
                status="Queued", index=index, owner=name, tool=req["tool"]
            )
            self.record(name, "Queued", index, id=jid)
            return {"id": jid}
        if self.role == "Review" and op in ("reply", "resolve", "reopen"):
            tid = req.get("thread", "")
            root = next(
                (
                    e
                    for e in self.events
                    if e["status"] == "Comment"
                    and e.get("id") == tid
                    and e["doc"] == index
                ),
                None,
            )
            require(root, "This thread is not on the selected document.")
            active, resolved = teamrecord.state(self.events)
            if op == "reply":
                require(
                    not resolved.get(tid), "Reopen this discussion before replying."
                )
                msg = str(req.get("text", "")).strip()
                require(
                    1 <= len(msg) <= 2000, "Write a reply of up to 2,000 characters."
                )
                self.record(
                    name,
                    "Reply",
                    index,
                    id=secrets.token_hex(8),
                    text=msg,
                    thread=tid,
                    page=root["page"],
                )
            else:
                require(
                    (op == "reopen") == bool(resolved.get(tid)),
                    "This discussion has already changed.",
                )
                self.record(
                    name,
                    "Resolved" if op == "resolve" else "Reopened",
                    index,
                    thread=tid,
                    page=root["page"],
                )
            return {"note": "Discussion updated"}
        if self.role == "Review" and op in ("comment", "reviewed"):
            text = str(req.get("text", "")).strip()[:2000]
            require(text or op == "reviewed", "Write a comment.")
            self.record(
                name,
                "Comment" if op == "comment" else "Reviewed",
                index,
                text=text,
                page=pg,
                id=secrets.token_hex(8),
            )
            return {"note": "Saved"}
        if self.role == "Sign" and op == "decline":
            reason = str(req.get("reason", "")).strip()
            require(
                len(reason) <= 500 and req.get("confirm") is True,
                "Confirm the decision and keep the reason under 500 characters.",
            )
            require(
                not any(
                    e["actor"] == name
                    and e["doc"] == index
                    and e["status"] in ("Signed", "Declined")
                    for e in self.events
                ),
                "Already submitted.",
            )
            self.record(name, "Declined", index, text=reason, digest=item["digest"])
            return {"note": "Decision recorded. No signature was applied."}
        if self.role in ("Form", "Sign") and op == "submit":
            require(
                not any(
                    e["actor"] == name
                    and e["doc"] == index
                    and e["status"] in ("Signed", "Submitted", "Declined")
                    for e in self.events
                ),
                "Already submitted.",
            )
            details = {"digest": item["digest"]}
            with F.read(item["raw"]) as d:
                if self.role == "Form":
                    from formsplus import fill

                    vals = teamrecord.validate(req["values"], item["fields"])
                    fill(d, vals)
                    details["values"] = vals
                    status = "Submitted"
                else:
                    typed = str(req["typed"]).strip()
                    require(
                        1 < len(typed) < 100
                        and typed.isprintable()
                        and req["agree"] is True,
                        "Enter your name and confirm agreement.",
                    )
                    details.update(typed=typed, accepted=True)
                    status = "Signed"
                    p = d.new_page()
                    T.place(p, f.Rect(46, 52, 548, 128), self.brand, 26)
                    T.place(
                        p,
                        f.Rect(46, 144, 548, 580),
                        "Agreement record\n\n"
                        + item["name"]
                        + "\n\nI have reviewed this document and agree to sign it.\n\nTyped signature   "
                        + typed
                        + "\nInvitation   "
                        + name
                        + "\nTime   "
                        + now()
                        + "\n\nSHA-256 of the original\n"
                        + item["digest"][:32]
                        + "\n"
                        + item["digest"][32:]
                        + "\n\nThis typed acknowledgement has no certificate signature.",
                        13,
                    )
                out = write_new(
                    self.dest,
                    status + "-" + str(index + 1) + "-" + T.safe(name)[:55] + ".pdf",
                    T.clean(d),
                )
            if self.payment:
                details["reference"] = "folio_" + secrets.token_hex(14)
            self.record(name, status, index, file=out.name, **details)
            return {
                "note": "Received. You can close this page.",
                "payment": agreement.link(self.payment, details.get("reference")),
            }
        raise PermissionError("Action unavailable for this invitation.")

    def run_one(self):
        # Synchronous entry point for local callers only. The server pumps step().
        self.runner.step()
        while self.runner.active:
            time.sleep(0.02)
            self.runner.step()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_bytes(self, status, raw, ctype):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        kind = {
            "/": "text/html; charset=utf-8",
            "/portal.js": "text/javascript",
            "/portal.css": "text/css",
        }.get(self.path)
        if not kind:
            return self.send_bytes(404, b"Not found", "text/plain")
        self.send_bytes(
            200,
            (
                F.root / ("portal.html" if self.path == "/" else self.path[1:])
            ).read_bytes(),
            kind,
        )

    def do_POST(self):
        try:
            require(
                self.path == "/api"
                and self.headers.get_content_type() == "application/json",
                "Expected JSON.",
            )
            peer = ""
            if self.server.space.policy.get("requireClientCertificates"):
                peer = dict(
                    t
                    for group in self.connection.getpeercert()["subject"]
                    for t in group
                ).get("commonName", "")
            auth = self.headers.get("Authorization", "")
            if not auth.startswith("Bearer "):
                raise PermissionError()
            user = self.server.space.auth(auth[7:], peer)
            n = int(self.headers["Content-Length"])
            require(
                0 < n < 16500000 and not self.headers.get("Transfer-Encoding"),
                "Check request size.",
            )
            args = json.loads(self.rfile.read(n))
            result = self.server.space.api(user, args)
            code = 200
        except PermissionError:
            result = {"error": "Invitation unavailable or action not allowed."}
            code = 403
        except Exception:
            result = {
                "error": "Could not process the request. Check required fields, size and document selection."
            }
            code = 400
        self.send_bytes(code, json.dumps(result).encode(), "application/json")


class Server(HTTPServer):
    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(12)
        if self.tls:
            sock = self.tls.wrap_socket(sock, server_side=True)
        return sock, addr


def serve(a):
    s = G.settings()
    address = ipaddress.IPv4Address(a.get("address") or "127.0.0.1")
    network = not address.is_loopback
    if network:
        require(
            s.get("allowPrivateNetwork", True)
            and any(
                address in ipaddress.ip_network(n)
                for n in ("10.0.0.0/8", "192.168.0.0/16", "172.16.0.0/12")
            ),
            "Choose a private IPv4 address on this machine.",
        )
    tls = None
    if network or s.get("requireClientCertificates") or a.get("certificate"):
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(
            str(T.file(a["certificate"])), str(T.file(a["private_key"])), password=""
        )
        if s.get("requireClientCertificates"):
            tls.verify_mode = ssl.CERT_REQUIRED
            tls.load_verify_locations(cafile=str(T.file(s["clientAuthority"])))
    with Server((str(address), int(a.get("port", 0))), Handler) as server:
        server.timeout = 0.25
        server.tls = tls
        server.space = space = Workspace(a, s, send)
        url = (
            ("https://" if tls else "http://")
            + str(address)
            + ":"
            + str(server.server_port)
            + "/#"
        )
        send(
            "ready",
            links={k: url + v for k, v in space.keys.items()},
            folder=str(space.dest),
        )
        commands = queue.Queue()

        def reader():
            for line in sys.stdin.buffer:
                commands.put(json.loads(line))
            commands.put({"stop": True})

        threading.Thread(target=reader, daemon=True).start()
        try:
            while time.monotonic() < space.expiry and space.keys:
                server.handle_request()
                while not commands.empty():
                    cmd = commands.get()
                    if cmd.get("stop"):
                        return
                    if cmd.get("cancel") in space.jobs:
                        job = space.jobs[cmd["cancel"]]
                        if job["status"] in ("Queued", "Running"):
                            space.runner.cancel(cmd["cancel"])
                    space.revoke(cmd.get("revoke"))
                space.runner.step()
        finally:
            space.runner.close()
        send("end")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        jobrunner.process(sys.argv[2], TOOLS)
        sys.exit(0)
    try:
        serve(json.loads(sys.stdin.buffer.readline()))
    except Exception as e:
        send("error", message=str(e)[:400])
        sys.exit(2)
