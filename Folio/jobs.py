# SPDX-License-Identifier: AGPL-3.0-or-later
"""Responsive, cancellable PDF work through a child process with anonymous pipes."""

from words import tr as L
import json, sys, time
import folio as F
import saveguard
from PySide6.QtCore import Qt, QProcess, QTimer, QSignalBlocker
from PySide6.QtWidgets import (
    QWidget,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
)


class JobStrip(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.proc = None
        self.last = {}
        self.setObjectName("job")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 5, 12, 5)
        self.title = QLabel()
        self.title.setTextFormat(Qt.PlainText)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(self.title, 3)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        row.addWidget(self.progress, 2)
        self.timing = QLabel()
        row.addWidget(self.timing)
        self.stop = QPushButton(L("Cancel"))
        self.stop.setCursor(Qt.PointingHandCursor)
        row.addWidget(self.stop)
        self.stop.clicked.connect(self.cancel)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.hide()

    def tick(self):
        now = time.monotonic()
        sec = int(now - self.began)
        if (
            self.proc
            and not self.canceled
            and now - self.activity >= 12
            and not self.delayed
        ):
            self.delayed = True
            if self.task == "scan":
                msg = L("Check the scanner dialog or cancel to retry.")
            elif self.page:
                msg = L("Still working on page {page}. You can cancel.").format(
                    page=self.page
                )
            else:
                msg = L("Still working. You can cancel and retry.")
            self.title.setText(msg)
        self.timing.setText("%02d:%02d" % divmod(sec, 60))

    def available(self):
        F.require(
            self.proc is None,
            "A PDF task is running. Finish or cancel that task first.",
        )

    def start(self, task, options, other=b"", path=None):
        self.available()
        w = self.window
        w.committyping()
        self.target = w.v
        self.revision = w.v["rev"] if w.v else None
        self.task = task
        self.options = options
        self.path = path
        self.expected = (
            saveguard.current(path)
            if task == "export" and path
            else saveguard.UNTRACKED
        )
        self.before = (
            other if task == "scanconvert" else F.snap(w.doc) if task != "scan" else b""
        )
        if task == "scanconvert":
            other = b""
        self.pipe_parts = []
        self.other = other
        self.error = ""
        self.canceled = False
        self.events = []
        self.last = {}
        self.partial = bytearray()
        self.data = bytearray()
        self.page = 0
        self.words = 0
        self.title.setText(
            L("Waiting for Windows scanner…")
            if task == "scan"
            else L("Preparing scanned pages…")
            if task == "scanconvert"
            else L(
                {
                    "ocr": "Starting OCR",
                    "compare": "Comparing versions",
                    "export": "Preparing export",
                    "review": "Finding matches",
                    "apply": "Applying changes",
                }[task]
            )
            + "   ·   "
            + w.v["name"]
        )
        self.progress.setRange(0, 0)
        self.stop.setEnabled(True)
        self.show()
        self.delayed = False
        self.activity = self.began = time.monotonic()
        self.tick()
        self.timer.start(250)
        proc = QProcess(self)
        self.proc = proc
        proc.setWorkingDirectory(str(F.root))
        proc.setProcessChannelMode(QProcess.SeparateChannels)
        proc.started.connect(self.feed)
        proc.finished.connect(self.finished)
        proc.errorOccurred.connect(self.failed)
        proc.readyReadStandardOutput.connect(self.drain)
        proc.readyReadStandardError.connect(self.events_ready)
        if task == "scan":
            proc.start(str(F.root / "FilerScan.exe"), [])
            return
        exe = str(F.root / "runtime/python.exe") if F.win else sys.executable
        proc.start(exe, ["-B", "-u", str(F.root / "recognize.py")])

    def feed(self):
        if self.proc is None or self.sender() != self.proc:
            return
        if self.canceled:
            return self.proc.kill()
        if self.task == "scan":
            return
        header = dict(size=len(self.before), task=self.task, options=self.options)
        self.proc.write((json.dumps(header) + "\n").encode())
        self.pipe_parts = [
            memoryview(item) for item in (self.before, self.other) if item
        ]
        self.proc.bytesWritten.connect(self.pump)
        self.pump()

    def pump(self, *_):
        if self.proc is None or self.canceled or self.sender() not in (None, self.proc):
            return
        while self.pipe_parts and self.proc.bytesToWrite() < 1048576:
            buf = self.pipe_parts[0]
            n = self.proc.write(bytes(buf[:262144]))
            if n <= 0:
                return
            if n == len(buf):
                self.pipe_parts.pop(0)
            else:
                self.pipe_parts[0] = buf[n:]
        if not self.pipe_parts:
            self.proc.bytesWritten.disconnect(self.pump)
            self.proc.closeWriteChannel()

    def drain(self):
        if self.proc is None or self.sender() not in (None, self.proc):
            return
        chunk = self.proc.readAllStandardOutput()
        if self.canceled or self.error or not chunk:
            return
        if self.task == "scan" and len(self.data) + chunk.size() > 256 * 1024**2:
            self.error = "This scan exceeds 256 MB. Choose a lower resolution."
            self.proc.kill()
            return
        self.activity = time.monotonic()
        self.data.extend(bytes(chunk))

    def events_ready(self):
        if self.proc is None or self.sender() not in (None, self.proc):
            return
        block = self.proc.readAllStandardError()
        if self.canceled or not block:
            return
        self.partial.extend(bytes(block))
        lines = self.partial.split(b"\n")
        self.partial = lines.pop()
        if len(self.partial) > 65536:
            self.partial.clear()
        for raw in lines:
            if not raw.startswith(b"@folio ") or len(raw) > 65536:
                continue
            try:
                ev = json.loads(raw[7:])
            except (ValueError, RecursionError):
                continue
            if not isinstance(ev, dict):
                continue
            kind = ev.get("event")
            required = {
                "start": ("total",),
                "page": ("page", "step"),
                "done": ("page", "step"),
                "result": ("length",),
                "finishing": (),
                "error": (),
            }
            if not isinstance(kind, str) or kind not in required:
                continue
            if any(
                type(ev.get(k)) is not int or not 0 <= ev[k] <= 2147483647
                for k in required[kind]
            ):
                continue
            if kind == "error" and not isinstance(ev.get("message"), str):
                continue
            self.delayed = False
            self.activity = time.monotonic()
            self.events.append(ev)
            if len(self.events) > 512:
                del self.events[:256]
            if kind == "error":
                self.error = ev["message"]
                continue
            if kind == "start":
                total = ev["total"]
                self.progress.setRange(0, total)
                self.progress.setValue(0)
            elif kind in ("page", "done"):
                self.page = ev["page"]
                self.words = ev.get("words", 0)
                step = ev["step"]
                action = "Reading" if self.task == "ocr" else "Comparing"
                self.title.setText(
                    L(action + " page {page}   ·   {step} of {total}").format(
                        page=self.page, step=step, total=self.progress.maximum()
                    )
                    + (
                        "   ·   " + L("{n} words").format(n=self.words)
                        if self.words
                        else ""
                    )
                )
                self.progress.setValue(step - int(kind == "page"))
            elif kind == "finishing":
                self.title.setText(L("Finishing searchable PDF…"))
            elif kind == "result":
                self.last = ev

    def failed(self, reason):
        if self.proc is None or self.sender() != self.proc:
            return
        if reason == QProcess.FailedToStart:
            self.error = self.proc.errorString()
            self.finished(1, QProcess.CrashExit)

    def cancel(self):
        if not self.proc:
            return
        self.canceled = True
        self.stop.setEnabled(False)
        self.title.setText(L("Canceling…"))
        self.proc.kill()

    def shutdown(self):
        proc = self.proc
        if proc:
            self.cancel()
            proc.waitForFinished(1500)

    def locked(self, v):
        return (
            self.proc is not None
            and self.task in ("ocr", "apply", "review")
            and self.target is v
        )

    def finished(self, code, status):
        if self.proc is None or self.sender() not in (None, self.proc):
            return
        self.events_ready()
        self.drain()
        self.proc.deleteLater()
        self.proc = None
        self.timer.stop()
        self.hide()
        w = self.window
        try:
            if self.canceled:
                self.last = {"canceled": True}
                w.notice("Canceled. Your document is unchanged.")
                return
            if self.error:
                raise ValueError(self.error)
            if self.task == "scan":
                if code == 2:
                    w.notice("Scan canceled.")
                    return
                messages = {
                    10: "Windows Image Acquisition is unavailable.",
                    11: "Windows could not reach a scanner.",
                    12: "The scanner returned an unsupported image.",
                    13: "This scan exceeds 256 MB. Choose a lower resolution.",
                }
                if code or not self.data or status != QProcess.NormalExit:
                    raise ValueError(
                        messages.get(code, "Scanning stopped.")
                        + " Check the scanner or open an existing scan with Ctrl+O."
                    )
                # Keep the window responsive while decoding, compressing and
                # converting the captured bitmap. Stay cancelable across stages.
                self.start("scanconvert", {}, other=self.data)
                return
            if (
                code
                or status != QProcess.NormalExit
                or self.last.get("length") != len(self.data)
            ):
                raise ValueError(
                    f"Stopped on page {self.page}. Try a smaller range or lower quality."
                    if self.page
                    else "Could not finish this task. Please check the input."
                )
            data = bytes(self.data)
            if self.task == "scanconvert":
                w.open_scan(data)
                return
            if self.task == "review":
                report = json.loads(data)
                v = self.target
                rev = self.revision
                opts = self.options
                QTimer.singleShot(0, lambda: w.review_candidates(v, rev, opts, report))
                return
            if self.task in ("ocr", "apply"):
                if self.task == "ocr" and not self.last["words"]:
                    if self.last["skipped"] == self.last["total"]:
                        w.notice(
                            "All selected pages already have text. Use Find to search them."
                        )
                    else:
                        w.notice(
                            "No words found. Try a different language or higher scan quality."
                        )
                    return
                v = self.target
                if w.files.get(v["id"]) is not v:
                    return
                info = F.apply_result(v["id"], self.revision, self.before, data)
                v.update(info, dirty=True)
                if w.v is v:
                    w.refresh_change(
                        self.task,
                        v["i"],
                        True,
                        w.view.verticalScrollBar().value(),
                        w.view.horizontalScrollBar().value(),
                    )
                else:
                    from lifeline import changed

                    changed(w, self.task, v)
                    for idx in range(w.tabs.count()):
                        if w.tabs.tabData(idx) == v["id"]:
                            from workspace import title

                            w.tabs.setTabText(idx, title(v))
                    if w.dual and w.ref.v is v:
                        w.ref.bind(v)
                    w.headers()
                if self.task == "apply":
                    w.notice(
                        "Changes applied to " + v["name"] + "   ·   Ctrl+Z to undo"
                    )
                    return
                summary = f"OCR complete   ·   {self.last['words']:,} words"
                if self.last["skipped"]:
                    summary += f"   ·   {self.last['skipped']} skipped"
                if self.last["empty"]:
                    summary += f"   ·   {self.last['empty']} without text"
                w.notice(summary + "   ·   Ctrl+F to search")
            elif self.task == "compare":
                report = json.loads(data)
                opts = self.options
                QTimer.singleShot(0, lambda: w.show_compare(opts, report))
            else:
                import desktop as D

                F.require(
                    not any(
                        saveguard.same(v.get("path"), self.path)
                        for v in w.all_documents()
                    ),
                    "This output is open in a tab. Choose a different filename.",
                )
                D.save_file(self.path, data, expected=self.expected)
                if self.path.suffix.lower() == ".pdf":
                    w.remember(self.path)
                if self.options["kind"] == "compress":
                    w.notice(
                        f"Saved {self.path.name}   ·   {len(self.before) / 1048576:.2f} → {len(data) / 1048576:.2f} MB"
                    )
                else:
                    w.notice(f"Saved {self.path.name}   ·   {len(data) / 1024:,.0f} KB")
        except Exception as ex:
            self.error = str(ex) or "Could not finish processing."
            w.notice(self.error, True)
        finally:
            if self.proc is None:
                self.data.clear()
                self.pipe_parts = []
                self.before = self.other = None
                self.target = None
