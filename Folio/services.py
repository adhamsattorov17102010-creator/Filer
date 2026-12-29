# SPDX-License-Identifier: AGPL-3.0-or-later
import os, sys, time, json, tempfile
from pathlib import Path
from PySide6.QtCore import *
from PySide6.QtGui import *
from PySide6.QtWidgets import *
import tasks as T, studio as S, desktop as D, folio as F, flows


def run(w):
    book = flows.library(dict(home=str(S.userdir())))
    recipes = list(flows.PRESETS) + [
        "Saved   " + p.stem for p in sorted(book.glob("*.json"))
    ]
    suggestion = []
    if getattr(w,"v",None):
        for label in F.docs[w.v["id"]].get("steps",[]):
            lower = label.casefold()
            for phrase,step in (("ocr","ocr"),("recognize","ocr"),("compress","compress"),
                                ("optimize","compress"),("sanitize","clean"),("clean","clean"),
                                ("bates","bates"),("page numbers","number")):
                if phrase in lower and step not in suggestion:
                    suggestion.append(step)
                    break
    suggested = "Suggested from this tab"
    if suggestion:
        recipes.insert(0,suggested)
    pick = S.options(
        w,
        "Workflows",
        "recipe=" + "|".join(recipes),
        "Pick a starting recipe and adjust it before running. To keep a custom recipe, give it a name when you run the job.",
    )
    if not pick:
        return
    name = pick["recipe"]
    data = {"steps": flows.PRESETS.get(name, "")}
    if name == suggested and suggestion:
        data["steps"] = "\n".join(suggestion)
    elif name not in flows.PRESETS:
        data = json.loads((book / (name[8:] + ".json")).read_text(encoding="utf8"))
    data["steps"] = "~" + data["steps"]
    for key in ("min_pages", "max_pages", "dpi", "max_mb", "start"):
        if key in data:
            data[key] = str(data[key])
    if "images" in data:
        data["images"] = "|".join(
            dict.fromkeys([data["images"], "Any", "Required", "Absent"])
        )
    spec = T.CAT["batch"]
    a = S.options(w, spec["title"], spec["fields"], spec["help"], data)
    if a is not None:
        S.launch(w, "batch", a)


def stop(w):
    proc = getattr(w, "watchproc", None)
    if proc is not None:
        if proc.state() != QProcess.NotRunning:
            proc.kill()
            proc.waitForFinished(1500)
        proc.deleteLater()
        w.watchproc = None


def watch(w):
    d, l = S.dialog(w, "Folder automation", 620, 477)
    S.hint(
        l,
        "Runs while this window or the main Filer window is open. To print here from other Windows apps, select Microsoft Print to PDF and save into the input folder. Files are processed after two unchanged checks. Start with a separate, empty output folder.",
    )
    log = QPlainTextEdit()
    log.setReadOnly(True)
    log.setMaximumBlockCount(350)
    l.addWidget(log, 1)
    if not hasattr(w, "watchlog"):
        w.watchlog = []

    def show():
        log.setPlainText("\n".join(w.watchlog))
        log.verticalScrollBar().setValue(log.verticalScrollBar().maximum())

    timer = QTimer(d)
    timer.timeout.connect(show)
    timer.start(2000)
    show()

    def start():
        if getattr(w, "watchproc", None) and w.watchproc.state() != QProcess.NotRunning:
            return w.notice("Stop the current watcher first.")
        a = S.options(
            w,
            "Watch for PDFs",
            "folder:Input folder=@folder;dest=@folder;interval:Check every (seconds)=10;daily:Or daily at HH:MM (local time);existing:Include existing files on first run=no;"
            + flows.FIELDS,
            flows.HELP,
            dict(steps="~ocr\ncompress"),
        )
        if not a:
            return
        try:
            from automation import checks, next_run

            if a["daily"].strip():
                next_run(a["daily"].strip())

            checks(a["folder"], a["dest"])
            flows.steps(a["steps"])
            a["home"] = str(S.userdir())
            stop(w)
            proc = w.watchproc = QProcess(w)
            proc.setProcessChannelMode(QProcess.MergedChannels)

            def line(text):
                w.watchlog = (w.watchlog + [text])[-300:]

            proc.readyReadStandardOutput.connect(
                lambda: line(
                    bytes(proc.readAllStandardOutput()).decode(errors="replace").strip()
                )
            )
            proc.finished.connect(lambda *_: line("Stopped"))
            proc.errorOccurred.connect(lambda *_: line(proc.errorString()))
            proc.started.connect(
                lambda: (
                    proc.write(json.dumps(a).encode() + b"\n"),
                    proc.closeWriteChannel(),
                )
            )
            proc.start(
                str(F.root / "runtime/python.exe") if F.win else sys.executable,
                ["-B", "-u", str(F.root / "automation.py"), "--internal-watch"],
            )
        except Exception as e:
            QMessageBox.warning(w, "Watch folder", str(e))

    r = S.buttons(l, d, None)
    if F.win:
        r.insertWidget(
            0,
            D.btn(
                "Printers",
                None,
                lambda: QDesktopServices.openUrl(QUrl("ms-settings:printers")),
            ),
        )
    r.insertWidget(0, D.btn("Stop", None, lambda: stop(w)))
    r.insertWidget(0, D.btn("Start…", "Play", start))
    r.insertWidget(0, D.btn("Print inbox", "FolderOpen", lambda: print_inbox(w)))
    d.exec()
    d.deleteLater()


def register():
    T.ui("reasons", "Redaction reasons and colors", "inspectpdf", reasons)
    T.ui("recipes", "Choose and edit a workflow", "flows", run, False)
    T.ui("watch", "Watch folders and print inbox", "flows", watch, False)
    T.ui(
        "team",
        "Share for review, signatures or forms",
        "services",
        lambda w: session(w, "Review"),
        False,
    )
    T.ui(
        "phonescan",
        "Receive phone scans",
        "scanplus",
        lambda w: session(w, "Phone"),
        False,
    )
    T.ui(
        "api",
        "Private processing service",
        "services",
        lambda w: session(w, "Process"),
        False,
    )
    T.ui("org", "Managed workspace settings", "services", organization, False)
    T.ui("activity", "Review session activity", "services", history, False)


def organization(w):
    import governance as g

    a = g.settings()
    information = [
        "Current Windows account   " + g.identity(),
        "Policy location   "
        + ("HKLM\\" + g.REGISTRY if g.machine() is not None else str(g.filename())),
        "Assigned roles   " + ", ".join(g.roles(a, g.identity())),
        "Approved folders   "
        + ", ".join(a.get("approvedOutputFolders", ["No restriction"])),
        "Approved web hosts   "
        + ", ".join(a.get("allowedDomains", ["No restriction"])),
        "Approved printers   "
        + ", ".join(a.get("allowedPrinters", ["No restriction"])),
        "Organization   " + a.get("organization", "Personal installation"),
        "Network tools   " + ("Restricted" if a.get("offline") else "On request"),
        "Client certificate required   "
        + ("Yes" if a.get("requireClientCertificates") else "No"),
        "Audit folder   " + a.get("auditFolder", ""),
        "",
        "Administrators can configure the shared workspace using source/example-policy.json in the app folder. Settings apply to connected tools and the advanced tool menu. Local files remain subject to your Windows account permissions.",
    ]
    S.showtext(w, "Managed workspace", "\n".join(information))


def history(w):
    path = QFileDialog.getOpenFileName(
        w, "Choose a session or batch log", str(Path.home()), "Filer activity (*.jsonl)"
    )[0]
    if not path:
        return
    entries = [
        json.loads(x)
        for x in Path(path).read_text(encoding="utf8").splitlines()
        if x.strip()
    ]
    keys = list(dict.fromkeys(k for t in entries for k in t))
    T.require(keys, "No entries in this log.")
    S.table(
        w,
        "Activity",
        dict(headers=[k.capitalize() for k in keys], external=True),
        json.dumps([[t.get(k, "") for k in keys] for t in entries]).encode(),
    )


def session(w, kind):
    import governance as g

    policy = g.settings()
    setup = ""
    if kind == "Review":
        setup += "role=Review|Sign|Form;brand:Organization name;logo:Optional logo image=@file;resources:Review reference links (one HTTPS address per line)=~;payment:Optional HTTPS payment link;"
    if kind == "Process":
        setup += "tools:Allowed tasks (one per line)=~Searchable copy\nCompress\nExtract text\nRotate right\nClean copy;"
    if kind != "Phone":
        setup += "paths:PDFs to share=@files;"
    setup += (
        "dest:Save responses here=@folder;people:Invitation names, one per line=~"
        + ("Phone" if kind == "Phone" else "")
        + ";minutes:Expires in minutes=30;address:Host IPv4=127.0.0.1;port:Port (0 for automatic)=0;certificate:TLS certificate (PEM)=@file;private_key:TLS key (PEM)=@file;agree:Allow link holders to use this session=no"
    )
    text = "Invitations are private links. Share them individually. Anyone with a valid link can use that invitation unless the organization requires client certificates. For another device, enter this PC’s private IPv4 address and use a matching trusted TLS certificate and key. The default address works only on this PC."
    if kind == "Review":
        text += " Sign collects a typed acknowledgement. Form supports text, checkboxes, radio buttons and simple single-choice lists. A payment link opens a separate provider after submission."
    a = S.options(
        w,
        {
            "Phone": "Receive scans",
            "Process": "Private processing",
            "Review": "Start a workspace",
        }[kind],
        setup,
        text,
    )
    if not a:
        return
    a.setdefault("role", kind)
    T.require(a["agree"], "Review access and confirm before starting a session.")
    T.require(
        a["people"].strip() and a["dest"],
        "Enter a participant name and select an output folder.",
    )
    if kind == "Phone":
        T.require(
            a["address"] != "127.0.0.1",
            "A phone needs a private network address and trusted TLS certificate for the host PC.",
        )
    host(w, a)


def host(w, a):
    from formsplus import qr

    d, l = S.dialog(w, "Filer  ·  " + a["role"], 780, 645)
    stat = D.label("Starting a private session…", "panelTitle")
    stat.setWordWrap(True)
    l.addWidget(stat)
    S.hint(
        l,
        "Closing this window ends access. Share each individual link only with its recipient. Completed responses stay in the output folder.",
    )
    row, r = D.box(row=True)
    l.addWidget(row, 1)
    users = QListWidget()
    users.setMinimumWidth(180)
    r.addWidget(users, 1)
    code = QLabel()
    code.setMinimumSize(200, 200)
    code.setAlignment(Qt.AlignCenter)
    r.addWidget(code, 1)
    panel, b = D.box(row=True)
    l.addWidget(panel)
    log = QPlainTextEdit()
    log.setReadOnly(True)
    log.setMaximumBlockCount(500)
    l.addWidget(log, 1)
    proc = QProcess(d)
    links = {}
    state = {}
    arrivals = []

    def selected():
        return users.currentItem().data(Qt.UserRole) if users.currentItem() else None

    def show(*_):
        code.clear()
        link = links.get(selected())
        if not link:
            return
        pix = QPixmap()
        pix.loadFromData(qr(link), "PNG")
        code.setPixmap(pix.scaled(216, 216, Qt.KeepAspectRatio, Qt.FastTransformation))

    def copy():
        link = links.get(selected())
        if link:
            if not g.permit(w, "copy"):
                return
            D.app.clipboard().setText(link)
            log.appendPlainText("Copied private link for " + selected())

    def revoke():
        name = selected()
        if name in links:
            proc.write(json.dumps({"revoke": name}).encode() + b"\n")
            links.pop(name)
            show()
            users.currentItem().setText(name + "    ·    Revoking")

    def directory():
        if state.get("folder"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(state["folder"]))

    def progress():
        if not state.get("folder"):
            return
        import teamrecord

        meta, events = teamrecord.read_log(Path(state["folder"]) / "activity.jsonl")
        records = teamrecord.progress(meta, events)
        S.table(
            w,
            "Workspace progress",
            dict(
                headers=teamrecord.STATUS.split("|"),
                note="Current snapshot. Reopen to refresh. Open threads are counted for the whole document.",
            ),
            json.dumps(records).encode(),
        )

    users.currentRowChanged.connect(show)
    for label, fn in [
        ("Copy private link", copy),
        ("Revoke", revoke),
        ("Open output folder", directory),
    ]:
        b.addWidget(D.btn(label, None, fn))
    if a["role"] != "Phone":
        b.addWidget(D.btn("Progress", None, progress))
    b.addStretch()

    def incoming():
        while proc.canReadLine():
            line = bytes(proc.readLine())
            try:
                o = json.loads(line)
            except Exception:
                continue
            if o["event"] == "ready":
                state["folder"] = o["folder"]
                links.update(o["links"])
                for name in links:
                    item = QListWidgetItem(name + "    ·    Waiting")
                    item.setData(Qt.UserRole, name)
                    users.addItem(item)
                users.setCurrentRow(0)
                stat.setText("Session open   ·   " + str(len(links)) + " invitations")
            elif o["event"] == "event":
                e = o["entry"]
                actor = e["actor"]
                log.appendPlainText(
                    "   ·   ".join(
                        str(t)
                        for t in (
                            e["when"],
                            actor,
                            e["status"],
                            e.get("title"),
                            e.get("text"),
                            e.get("file"),
                        )
                        if t
                    )
                )
                if e["status"] == "Received":
                    arrivals.append(e["file"])
                for i in range(users.count()):
                    item = users.item(i)
                    if item.data(Qt.UserRole) == actor:
                        item.setText(actor + "    ·    " + e["status"])
            elif o["event"] == "error":
                log.appendPlainText(o["message"])
                state["error"] = True

    def ended(*_):
        incoming()
        links.clear()
        code.clear()
        stat.setText(
            "Session could not start" if state.get("error") else "Session ended"
        )
        errors = (
            bytes(proc.readAllStandardError())
            .decode(errors="replace")
            .strip()
            .splitlines()
        )
        if errors:
            log.appendPlainText(errors[-1][:500])

    proc.started.connect(lambda: proc.write(json.dumps(a).encode() + b"\n"))
    proc.readyReadStandardOutput.connect(incoming)
    proc.finished.connect(ended)
    proc.errorOccurred.connect(lambda *_: log.appendPlainText(proc.errorString()))
    S.buttons(l, d, "End session", d.accept)
    QTimer.singleShot(
        0,
        d,
        lambda: proc.start(
            str(F.root / "runtime/python.exe") if F.win else sys.executable,
            ["-B", "-u", str(F.root / "hub.py")],
        ),
    )
    d.exec()
    if proc.state() != QProcess.NotRunning:
        proc.write(b'{"stop":true}\n')
        proc.closeWriteChannel()
        if not proc.waitForFinished(800):
            proc.kill()
            proc.waitForFinished(1200)
    d.deleteLater()
    if (
        arrivals
        and state.get("folder")
        and D.confirm(
            "Received scans", f"Combine {len(arrivals)} received pages into a new PDF?"
        )
    ):
        paths = [str(Path(state["folder"]) / name) for name in arrivals]
        S.launch(
            w,
            "bulkcreate",
            dict(
                paths=paths,
                output="Combine",
                preserve_office_layout=True,
                name_by_heading=False,
            ),
        )


def reasons(w):
    from PySide6.QtGui import QColor

    settings = w.settings
    try:
        saved = json.loads(settings.value("redactionReasons", "{}"))
    except ValueError:
        saved = {}
    if not saved:
        saved = {
            "Personal data": "#111111",
            "Confidential": "#182336",
            "Financial details": "#263340",
        }
    names = ["New reason…", *sorted(saved)]
    choice, ok = QInputDialog.getItem(
        w, "Redaction reasons", "Choose a reason or create one", names, 0, False
    )
    if not ok:
        return
    opts = S.options(
        w,
        "Redaction reason",
        "reason;fill:Fill color=#111111;action=Use|Save and use|Save only|Remove",
        "Reason labels are printed on the redacted page. Use a dark fill so the white label can be read.",
        dict(
            reason=choice if choice in saved else "", fill=saved.get(choice, "#111111")
        ),
    )
    if not opts:
        return
    color = QColor(opts["fill"])
    label = opts["reason"].strip()
    T.require(
        label and len(label) <= 90 and color.isValid(),
        "Enter a reason and choose a fill color.",
    )
    if opts["action"] == "Remove":
        saved.pop(choice, None)
    elif opts["action"].startswith("Save"):
        if choice in saved and choice != label:
            saved.pop(choice)
        saved[label] = color.name()
    settings.setValue("redactionReasons", json.dumps(saved))
    if opts["action"] in ("Use", "Save and use"):
        spec = T.CAT["redactmarks"]
        args = S.options(
            w,
            spec["title"],
            spec["fields"],
            spec["help"],
            dict(label=label, color=color.name()),
        )
        if args:
            S.launch(w, "redactmarks", args)


def print_inbox(w):
    import governance

    governance.check("watch")
    docs = Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation))
    previous = docs / "Folio" / "Print inbox"
    default = previous if previous.is_dir() else docs / "Filer" / "Print inbox"
    directory = Path(w.settings.value("printInbox", str(default)))
    try:
        directory.mkdir(exist_ok=True, parents=True)
    except OSError:
        directory = docs
    dlg, layout = S.dialog(w, "Print inbox", 540, 305)
    S.hint(
        layout,
        "Select Microsoft Print to PDF in another app. Save to this folder, then review or combine the finished printouts.",
    )
    path = QLineEdit(str(directory))
    path.setReadOnly(True)
    layout.addWidget(path)
    row, bar = D.box(row=True)
    layout.addWidget(row)

    def change():
        new = QFileDialog.getExistingDirectory(dlg, S.L("Print inbox"), path.text())
        if new:
            w.settings.setValue("printInbox", new)
            path.setText(new)

    def review():
        try:
            a = {"folder": path.text()}

            def collect():
                return S.work(w, "_printlist", a, title="Print inbox")

            result = collect()
            if not result:
                return
            chosen = S.table(w, "Print inbox", *result)
            if chosen:
                a["records"] = chosen
                copy = collect()
                if copy:
                    S.preview(w, "watch", *copy, None, None)
        except Exception as ex:
            QMessageBox.warning(dlg, "Filer", str(ex))

    bar.addWidget(D.btn("Change folder", None, change))
    bar.addWidget(
        D.btn(
            "Open folder",
            None,
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path.text())),
        )
    )
    bar.addWidget(
        D.btn("Copy path", None, lambda: D.app.clipboard().setText(path.text()))
    )
    S.buttons(layout, dlg, "Review printouts", review)
    dlg.exec()
    dlg.deleteLater()
