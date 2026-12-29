# SPDX-License-Identifier: AGPL-3.0-or-later
from words import tr as L
import os, sys, json, time, hashlib, shutil, tempfile, struct
from pathlib import Path
from PySide6.QtCore import *
from PySide6.QtGui import QImage
from PySide6.QtWidgets import *
import tasks as T, folio as F, desktop as D, studio as S, workspace as W

f = F.f


def path(name):
    p = S.userdir() / name
    p.mkdir(exist_ok=True, mode=0o700)
    return p


def active(w):
    return w.settings.value("recovery", "yes") == "yes"


def init(w):
    w.safety = QTimer(w)
    w.safety.setInterval(4000)
    w.safety.timeout.connect(lambda: flush(w))
    w.safety.start()
    w.pending = set()
    w.safe_restart = False


def changed(w, label, v=None):
    v = w.v if v is None else v
    if not v:
        return
    state = F.docs[v["id"]]
    if state.get("steps") and state["steps"][-1] == "Apply" and label not in ("undo", "redo"):
        state["steps"][-1] = "OCR" if label == "ocr" else label.capitalize()
    if v.get("dirty"):
        w.pending.add(v["id"])
    else:
        w.pending.discard(v["id"])
        clear(v)
    if w.v is v:
        named(w)


def named(w):
    if not w.v:
        return
    state = F.docs[w.v["id"]]
    for key, history, cap in [("undo", "steps", "Undo"), ("redo", "forward", "Redo")]:
        if key in getattr(w, "toolbuttons", {}):
            name = (state.get(history) or [""])[-1]
            w.toolbuttons[key].setToolTip(
                W.tip(cap + "   " + ("Ctrl+Z" if key == "undo" else "Ctrl+Y"))
                + ("  ·  " + name if name else "")
            )


def clear(v):
    if not v:
        return
    for ext in (".json", ".pdf"):
        try:
            (S.userdir() / "Recovery" / (v["id"] + ext)).unlink(missing_ok=True)
        except OSError:
            pass


def flush(w, force=False):
    import governance
    try:
        if governance.settings().get("disableRecovery"):return
    except ValueError:return
    for v in list(w.files.values()):
        if not v.get("dirty") or (
            v["id"] not in w.pending and not force and v.get("cached")
        ):
            continue
        if v.get("encrypted") or not active(w):
            continue
        try:
            payload = F.snap(F.docs[v["id"]]["d"])
            store = path("Recovery") / v["id"]
            D.save_file(store.with_suffix(".pdf"), payload,recovery=True)
            info = dict(name=v["name"], page=v.get("i", 0), timestamp=time.time())
            D.save_file(store.with_suffix(".json"), json.dumps(info).encode(),recovery=True)
            v["cached"] = True
            w.pending.discard(v["id"])
            if W.enabled(w, "timeline"):
                group = (
                    path("Versions")
                    / hashlib.sha256(
                        str(v.get("path") or v["name"]).encode()
                    ).hexdigest()[:20]
                )
                group.mkdir(exist_ok=True)
                target = group / (
                    str(time.time_ns()) + "-" + T.safe(v["name"]) + ".pdf"
                )
                D.save_file(target, payload,recovery=True)
                for p in sorted(group.glob("*.pdf"))[:-8]:
                    p.unlink()
        except Exception as e:
            w.notice("Could not save recovery data. " + str(e), True)


def close(w):
    import services

    services.stop(w)
    w.safety.stop()
    for view in (w.view, w.ref):
        if hasattr(view, "tiles"):
            view.tiles.stop(closing=True)
    if not w.safe_restart:
        for v in w.files.values():
            clear(v)


def recover(w, start=False):
    files = list(path("Recovery").glob("*.json"))
    current = {v["id"] for v in w.all_documents()}
    for p in files:
        if p.stem in current:
            continue
        try:
            info = json.loads(p.read_text())
            data = p.with_suffix(".pdf")
            if not data.exists():
                continue
            box = QMessageBox(
                QMessageBox.Question,
                "Recover work",
                "Open the unsaved copy of " + info["name"] + "?",
                parent=w,
            )
            box.setTextFormat(Qt.PlainText)
            b = box.addButton("Recover", QMessageBox.AcceptRole)
            c = box.addButton("Discard", QMessageBox.DestructiveRole)
            box.addButton("Later", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is b:
                S.new(w, data.read_bytes(), "Recovered " + info["name"])
                w.view.go(info["page"])
                flush(w, True)
                if not w.v.get("cached"):
                    continue
            elif box.clickedButton() is not c:
                continue
            data.unlink()
            p.unlink()
        except Exception as e:
            w.notice(str(e), True)
    if not start and not files:
        w.notice("There are no pending recovery files.")


def timeline(w):
    d, l = S.dialog(w, "Recovery and version history", 615, 560)
    S.hint(
        l,
        "Filer stores recovery files locally for changed, unencrypted PDFs. Version history keeps up to eight snapshots per document, including content subsequently removed. Turn it off for sensitive files.",
    )
    recoverbox = QCheckBox(L("Recover unsaved edits after interruptions"))
    recoverbox.setChecked(active(w))
    l.addWidget(recoverbox)
    hist = QCheckBox(L("Keep snapshots after closing a document"))
    hist.setChecked(W.enabled(w, "timeline"))
    l.addWidget(hist)
    tree = QListWidget()
    l.addWidget(tree, 1)
    import datetime

    for p in sorted(path("Versions").glob("*/*.pdf"), key=lambda x: -x.stat().st_mtime):
        item = QListWidgetItem(
            datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime(
                "%d %b %Y  %H:%M:%S"
            )
            + "   "
            + p.stem.partition("-")[2]
        )
        item.setData(Qt.UserRole, str(p))
        tree.addItem(item)

    def op():
        if tree.currentItem():
            p = Path(tree.currentItem().data(Qt.UserRole))
            S.new(w, p.read_bytes(), p.name)
            d.reject()

    def purge():
        if D.confirm("Clear history", "Remove snapshots from version history?"):
            shutil.rmtree(path("Versions"))
            tree.clear()

    r = S.buttons(l, d, "Apply")
    r.insertWidget(0, D.btn("Open copy", None, op))
    r.insertWidget(1, D.btn("Clear history", None, purge))
    if d.exec():
        w.settings.setValue("recovery", "yes" if recoverbox.isChecked() else "no")
        w.settings.setValue("timeline", "yes" if hist.isChecked() else "no")
        if not active(w):
            for v in w.all_documents():
                clear(v)
    d.deleteLater()


def revert(w):
    p = w.v.get("path")
    T.require(
        p and p.suffix.lower() == ".pdf" and not w.v.get("encrypted"),
        "Revert requires an open, unencrypted PDF saved on disk.",
    )
    if D.confirm(
        "Restore from disk",
        "Replace the current version with the last saved PDF? You can undo this step.",
    ):
        import saveguard
        data = p.read_bytes()
        S.apply(w, F.snap(w.doc), data, "Restore saved version")
        w.v["disk_hash"] = saveguard.digest(data)


def restart(w):
    T.require(
        all(not x.jobs.proc for x in W.windows),
        "Finish background jobs before restarting.",
    )
    for x in W.windows:
        x.committyping()
        T.require(
            active(x)
            and all(
                not v.get("encrypted") or not v.get("dirty") for v in x.files.values()
            ),
            "Save protected files and enable recovery before restarting.",
        )
        flush(x, True)
        T.require(
            all(
                not v.get("dirty") or (v.get("cached") and v["id"] not in x.pending)
                for v in x.files.values()
            ),
            "Save all changes first.",
        )
    if not D.confirm(
        "Restart Filer",
        "Restart in software rendering mode? Reopen the recovery copies when prompted.",
    ):
        return
    command = (
        [str(F.root / "Filer.exe")]
        if F.win
        else [sys.executable, "-B", str(F.root / "folio.py")]
    )
    env = os.environ.copy()
    env["QT_OPENGL"] = "software"
    import subprocess

    exe = str(F.root / "runtime/python.exe") if F.win else sys.executable
    subprocess.Popen(
        [
            exe,
            "-B",
            "-c",
            "import sys,time,subprocess;time.sleep(3);subprocess.Popen(sys.argv[1:])",
            *command,
        ],
        env=env,
        creationflags=0x08000000 if F.win else 0,
    )
    for x in W.windows:
        x.safe_restart = True
    W.quit_all(w)


def incremental(w):
    v = w.v
    p = v.get("path")
    T.require(
        p and p.suffix.lower() == ".pdf" and not v.get("encrypted") and v.get("dirty"),
        "Use an edited, unprotected PDF opened from disk.",
    )
    state = F.docs[v["id"]]
    T.require(
        state.get("incremental_safe") and state.get("basis"),
        "Only added markup, new content, new fields, bookmarks and rotation qualify. Use Save as for other changes.",
    )
    if not D.confirm(
        "Append changes to a copy",
        "The copy retains all original content and prior revisions. Digital signatures can be affected. Continue?",
    ):
        return
    result = S.work(
        w,
        "writeincrement",
        dict(source_path=str(p), basis=state["basis"]),
        F.snap(w.doc),
    )
    if result:
        S.save(w, result[1], p.stem + " revision.pdf")


def register():
    for k, name, fn, needs in [
        ("recover", "Recover interrupted work", recover, False),
        ("versions", "Recovery and version history", timeline, False),
        ("revert", "Revert to saved PDF", revert, True),
        ("restart", "Restart after display trouble", restart, False),
        ("incremental", "Save incremental revision", incremental, True),
        ("tiles", "Toggle background rendering", tiles, False),
    ]:
        T.ui(k, name, "flows", fn, needs)


def tiles(w):
    mode = w.settings.value("tileworker", "auto")
    active = mode == "yes" or (mode == "auto" and getattr(w.view, "scan_large", False))
    w.settings.setValue("tileworker", "no" if active else "yes")
    for v in (w.view, w.ref):
        if hasattr(v, "tiles"):
            v.tiles.stop()
        v.cache.clear()
        v.viewport().update()
    w.notice("Background rendering " + ("disabled" if active else "enabled"))


def needs_worker(v, doc, page):
    if v.win.typing or v.v.get("layer_override"):
        return False
    mode = v.win.settings.value("tileworker", "auto")
    if mode != "auto":
        return mode == "yes"
    if not getattr(v, "scan_large", False) and page not in v.probed_pages:
        v.probed_pages.add(page)
        # Read image dimensions from the resource dictionary without decoding pixels.
        try:
            v.scan_large = any(
                x[2] * x[3] >= 4000000 for x in doc.get_page_images(page)
            )
        except Exception:
            return False
    return v.scan_large


def cache_tile(v, key, image):
    v.cache[key] = image
    v.cache.move_to_end(key)
    total = sum(i.sizeInBytes() for i in v.cache.values())
    # Always keep visible tiles, even on exceptionally large screens.
    for k in list(v.cache):
        if len(v.cache) <= 24 and total <= 64 * 1024**2:
            break
        if k not in v.visible_keys and k != key:
            total -= v.cache.pop(k).sizeInBytes()


class Tiles(QObject):
    def __init__(self, v):
        super().__init__(v)
        self.v = v
        self.proc = None
        self.failed = False
        self.buf = bytearray()
        self.todo = {}
        self.thumbs = {}
        self.busy = None
        self.token = None
        self.source = None
        self.watch = QTimer(self)
        self.watch.setSingleShot(True)
        self.watch.timeout.connect(self.fail)

    def stop(self, closing=False):
        self.watch.stop()
        self.token = None
        self.todo.clear()
        self.thumbs.clear()
        self.busy = None
        self.buf.clear()
        self.source = None
        self.failed = False
        proc, self.proc = self.proc, None
        if proc:
            if proc.state() != QProcess.NotRunning:
                proc.kill()
                if closing:
                    proc.waitForFinished(250)
            else:
                proc.deleteLater()

    def fail(self):
        if self.proc is None:
            return
        self.stop()
        self.failed = True
        self.v.viewport().update()
        if self.v is self.v.win.view:
            self.v.win.notice(
                "Background rendering stopped. Using the standard view for this tab."
            )

    def error(self, *_):
        if self.sender() == self.proc and self.proc is not None:
            self.fail()

    def enqueue(self, doc, key, clip, thumbnail=False):
        token = (self.v.v["id"], self.v.v["rev"], self.v.hide_notes)
        if token != self.token:
            self.stop()
            self.token = token
            self.source = memoryview(F.snap(doc))
            proc = self.proc = QProcess(self)
            proc.readyReadStandardOutput.connect(self.receive)
            proc.started.connect(self.begin)
            proc.bytesWritten.connect(self.pump)
            proc.errorOccurred.connect(self.error)
            proc.finished.connect(self.error)
            proc.finished.connect(proc.deleteLater)
            proc.setWorkingDirectory(str(F.root))
            self.watch.start(20000)
            proc.start(
                str(F.root / "runtime/python.exe") if F.win else sys.executable,
                ["-B", "-u", str(F.root / "tiles.py")],
            )
        if key != self.busy:
            q = self.thumbs if thumbnail else self.todo
            q[key] = list(clip)
        self.send()

    def begin(self):
        if self.sender() != self.proc:
            if self.sender():
                self.sender().kill()
            return
        self.proc.write(struct.pack("<Q", len(self.source)))
        self.pump()

    def pump(self, *_):
        if not self.proc or self.sender() != self.proc or self.source is None:
            return
        while self.source and self.proc.bytesToWrite() < 1048576:
            n = self.proc.write(bytes(self.source[:262144]))
            if n <= 0:
                return self.fail()
            self.source = self.source[n:]
            self.watch.start(20000)
        if not self.source:
            self.source = None
            self.send()

    def send(self):
        if self.busy or not self.proc or self.source is not None:
            return
        pending = self.todo or self.thumbs
        if not pending:
            return
        # Render the top-left of the visible page first.
        self.busy = next(iter(pending))
        clip = pending.pop(self.busy)
        j, x, y, s, scale, night, rev = self.busy
        header = (
            json.dumps(
                [j, s * scale, clip, False if x == -1 else self.v.hide_notes]
            ).encode()
            + b"\n"
        )
        if self.proc.write(header) != len(header):
            return self.fail()
        self.watch.start(20000)

    def receive(self):
        v = self.v
        current = v.v
        if not self.proc or self.sender() != self.proc:
            return
        if (
            not current
            or not self.busy
            or current.get("layer_override")
            or v.win.typing
            or v.win.settings.value("tileworker", "auto") == "no"
            or self.token != (current["id"], current["rev"], v.hide_notes)
        ):
            self.stop()
            v.viewport().update()
            return
        self.buf.extend(bytes(self.proc.readAllStandardOutput()))
        if len(self.buf) < 8:
            return
        w, h = struct.unpack_from("<II", self.buf)
        if not (0 < w <= 1800 and 0 < h <= 1800):
            return self.fail()
        size = w * h * 3 + 8
        if len(self.buf) < size:
            return
        if len(self.buf) != size:
            return self.fail()
        self.watch.stop()
        key = self.busy
        self.busy = None
        frame, self.buf = self.buf, bytearray()
        thumb = key[1] == -1
        if thumb or key in v.visible_keys:
            im = QImage(memoryview(frame)[8:], w, h, 3 * w, QImage.Format_RGB888).copy()
            if im.isNull():
                return self.fail()
            if thumb:
                win = v.win
                if (
                    v is win.view
                    and win.side == "Pages"
                    and win.panel.widget()
                    and win.panel.widget().findChild(QListWidget)
                    is getattr(win, "thumbs", None)
                ):
                    item = win.thumbs.item(key[0])
                    if item:
                        from PySide6.QtGui import QIcon, QPixmap

                        item.setIcon(QIcon(QPixmap.fromImage(im)))
                        win.thumb_rows.add(key[0])
            else:
                if key[5]:
                    im.invertPixels()
                cache_tile(v, key, im)
        self.send()
        if not thumb:
            v.viewport().update()


def async_tile(v, doc, key, clip, thumbnail=False):
    if not needs_worker(v, doc, key[0]):
        return False
    if not hasattr(v, "tiles"):
        v.tiles = Tiles(v)
    if v.tiles.failed:
        return False
    v.tiles.enqueue(doc, key, clip, thumbnail)
    return True
