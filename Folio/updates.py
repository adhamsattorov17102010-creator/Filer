# SPDX-License-Identifier: AGPL-3.0-or-later
"""One non-blocking update check per profile, with an explicit Windows handoff."""
from pathlib import Path
import queue
import threading
import time

from PySide6.QtCore import QObject, QTimer, QStandardPaths, Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel,
    QProgressBar, QPushButton, QVBoxLayout, QPlainTextEdit,
)

import updatefeed as feed
import workspace as W
from words import tr as L

DAY = 86400


def cache_path():
    if W.portable():
        import desktop
        return desktop.root / "UserData" / "Updates"
    return Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)) / "Updates"


def check_windows(windows):
    # Do not use a forced restart or remove recovery files. Users can save or
    # discard normally in the editor, with every tab still open.
    if any(w.jobs.proc for w in windows):
        raise feed.UpdateError("Finish running tasks before installing the update.")
    for w in windows:
        w.committyping()
        if any(v.get("dirty") for v in w.files.values()):
            raise feed.UpdateError("Save your changes in all windows, then select Install again.")


class UpdateDialog(QDialog):
    def __init__(self, manager, parent):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle(L("Filer updates"))
        self.setMinimumWidth(430)
        self.resize(478, 280)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 22, 23, 18)
        layout.setSpacing(12)
        row = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(parent.windowIcon().pixmap(42, 42))
        row.addWidget(logo)
        names = QVBoxLayout()
        self.heading = QLabel()
        self.heading.setTextFormat(Qt.PlainText)
        self.heading.setStyleSheet("font-size:18px;font-weight:600")
        self.heading.setWordWrap(True)
        names.addWidget(self.heading)
        self.caption = QLabel()
        self.caption.setObjectName("muted")
        self.caption.setTextFormat(Qt.PlainText)
        names.addWidget(self.caption)
        row.addLayout(names, 1)
        row.setSpacing(14)
        layout.addLayout(row)
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setAccessibleName(L("What changed"))
        self.notes.setMaximumHeight(140)
        self.notes.setMinimumHeight(74)
        layout.addWidget(self.notes)
        self.progress = QProgressBar()
        self.progress.setAccessibleName(L("Update progress"))
        layout.addWidget(self.progress)
        layout.addStretch()
        self.auto = QCheckBox(L("Check GitHub automatically once a day"))
        self.auto.setChecked(manager.automatic())
        self.auto.toggled.connect(manager.set_auto)
        layout.addWidget(self.auto)
        actions = QHBoxLayout()
        self.skip = QPushButton(L("Skip this version"))
        self.secondary = QPushButton()
        self.primary = QPushButton()
        self.primary.setObjectName("primary")
        for b in (self.skip, self.secondary, self.primary):
            b.setCursor(Qt.PointingHandCursor)
            b.setAutoDefault(False)
        self.skip.clicked.connect(manager.skip)
        self.secondary.clicked.connect(manager.secondary)
        self.primary.clicked.connect(manager.primary)
        actions.addWidget(self.skip)
        actions.addStretch()
        actions.addWidget(self.secondary)
        actions.addWidget(self.primary)
        layout.addLayout(actions)

    def reject(self):
        if self.manager.phase != "install":
            super().reject()

    def closeEvent(self, event):
        if self.manager.phase == "install":
            event.ignore()
        else:
            super().closeEvent(event)

    def render(self):
        m = self.manager
        phase = m.phase
        item = m.item
        titles = {
            "check": "Checking for updates…", "idle": "Filer updates",
            "current": "Filer is up to date", "failed": "Update unavailable",
            "available": "A new version is available", "download": "Downloading update…",
            "ready": "Ready to install", "install": "Verifying installer…",
        }
        self.heading.setText(L(titles[phase]))
        caption = f"Filer {feed.installed()}"
        if item:
            caption += f"   →   {item.version}    ·    {item.size / 1e6:.1f} MB"
        self.caption.setText(caption)
        self.message.setText(L(m.message))
        self.notes.setPlainText(item.notes if item else "")
        self.notes.setVisible(bool(item and item.notes))
        self.progress.setVisible(m.busy)
        self.progress.setRange(0, 0 if phase == "check" else 100)
        self.progress.setValue(m.progress)
        self.skip.setVisible(phase == "available")
        self.secondary.setEnabled(phase != "install")
        self.secondary.setText(L("Cancel" if m.busy else "Later" if item else "Close"))
        self.primary.setVisible(not m.busy)
        self.primary.setEnabled(not m.busy)
        self.primary.setText(L({"available": "Download update", "ready": "Install and close"}
                               .get(phase, "Check again")))
        self.auto.setEnabled(phase != "install")


class Manager(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.settings = W.settings()
        self.dialog = None
        self.item = self.path = None
        self.phase = "idle"
        self.message = ""
        self.progress = 0
        self.manual = False
        self.pending = False
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.poll = QTimer(self)
        self.poll.setInterval(80)
        self.poll.timeout.connect(self.process)
        self.periodic = QTimer(self)
        self.periodic.setInterval(15 * 60 * 1000)
        self.periodic.timeout.connect(self.scheduled)
        self.periodic.start()
        app.aboutToQuit.connect(self.shutdown)
        QTimer.singleShot(8000, self, self.scheduled)

    @property
    def busy(self):
        return self.phase in ("check", "download", "install")

    def automatic(self):
        return self.settings.value("updates/automatic", "yes") == "yes"

    def set_auto(self, value):
        self.settings.setValue("updates/automatic", "yes" if value else "no")
        if not value:
            self.pending = False
            if self.busy and not self.manual and self.phase == "check":
                self.stop.set()

    def scheduled(self):
        if not self.automatic() or self.busy:
            return
        if self.pending:
            self.notify()
            return
        if self.dialog and self.dialog.isVisible() or self.path:
            return
        try:
            due = int(self.settings.value("updates/due", 0))
        except (TypeError, ValueError):
            due = 0
        if 0 < due - time.time() <= DAY:
            return
        self.check(False)

    def notify(self):
        if not self.pending or not self.automatic() or not self.item:
            return
        if self.settings.value("updates/skip", "") == self.item.version:
            self.pending = False
            return
        window = QApplication.activeWindow()
        if (window not in W.windows or QApplication.activeModalWidget()
                or QApplication.activePopupWidget() or window.isMinimized()
                or window.jobs.proc or window.focusmode or window.typing):
            QTimer.singleShot(30000, self, self.notify)
            return
        self.pending = False
        self.show(window)

    def show(self, window):
        if not self.dialog:
            box = self.dialog = UpdateDialog(self, window)
            box.setAttribute(Qt.WA_DeleteOnClose)
            box.destroyed.connect(lambda *_: self.drop(box))
            box.finished.connect(lambda *_: self.drop(box))
        self.dialog.render()
        self.dialog.show()
        self.dialog.raise_()

    def drop(self, box):
        if self.dialog is box:
            self.dialog = None
            if self.phase == "download":
                self.stop.set()

    def open(self, window):
        self.manual = True
        self.pending = False
        self.show(window)
        if not self.busy and not self.path:
            self.check(True)

    def state(self, phase, message):
        self.phase, self.message = phase, message
        if self.dialog:
            self.dialog.render()

    def worker(self, fn):
        self.stop = stop = threading.Event()
        self.progress = 0
        self.poll.start()
        events = self.events

        def run():
            last = -1

            def progress(value):
                nonlocal last
                if value != last:
                    last = value
                    events.put(("progress", value))

            try:
                result = fn(stop, progress)
                events.put(("done", result))
            except feed.Cancelled:
                events.put(("cancelled", None))
            except (feed.UpdateError, ValueError) as e:
                # Do not display raw URLs, GitHub redirect tokens or HTML errors.
                message = str(e) if isinstance(e, feed.UpdateError) or str(e).startswith(
                    "Organization policy.") else "The update information is invalid."
                events.put(("error", message))
            except Exception:
                events.put(("error", "Could not finish the update. Check your connection and disk space."))

        threading.Thread(target=run, daemon=True, name="Filer updates").start()

    def check(self, manual):
        if self.busy:
            return
        self.manual = manual
        self.item = None
        try:
            ch = feed.channel()
        except feed.UpdateError as e:
            self.state("failed", str(e))
            return
        if ch is None:
            self.state("failed", "This copy has no release channel. Install the first update-enabled version of Filer.")
            return
        self.progress = 0
        self.state("check", "Looking for the latest release on GitHub.")
        self.settings.setValue("updates/due", int(time.time()) + 3600)
        self.high_key = "updates/highest/" + ch.repository
        highest = self.settings.value(self.high_key, "")
        cache = cache_path()

        def fetch(stop, progress):
            feed.cleanup(cache)
            return feed.check(ch, highest, stop)

        self.worker(fetch)

    def skip(self):
        if self.item and self.phase == "available":
            self.settings.setValue("updates/skip", self.item.version)
            self.dialog.reject()

    def secondary(self):
        if self.busy and self.phase != "install":
            self.stop.set()
            self.dialog.secondary.setEnabled(False)
            self.dialog.message.setText(L("Cancelling…"))
        elif not self.busy:
            self.dialog.reject()

    def primary(self):
        if self.busy:
            return
        if self.phase == "available":
            self.manual = True
            release = self.item
            cache = cache_path()
            location = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
            downloads = Path(location) if location else None
            self.progress = 0
            self.state("download", "Checking the installer against the signed release.")
            self.worker(lambda stop, progress: feed.acquire(release, cache, downloads, progress, stop))
        elif self.phase == "ready":
            try:
                check_windows(list(W.windows))
            except feed.UpdateError as e:
                self.state("ready", str(e))
                return
            release, path = self.item, self.path
            portable = W.portable()
            self.progress = 0
            self.state("install", "Keep Filer open while the final check runs.")
            self.dialog.hide()
            self.dialog.setWindowModality(Qt.ApplicationModal)
            self.dialog.show()
            self.worker(lambda stop, progress: feed.launch(release, path, portable, progress, stop))
        else:
            self.check(True)

    def process(self):
        while True:
            try:
                event, value = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "progress":
                self.progress = value
                if self.dialog:
                    self.dialog.progress.setValue(value)
                continue
            self.poll.stop()
            phase = self.phase
            if phase == "install" and self.dialog:
                self.dialog.hide()
                self.dialog.setWindowModality(Qt.NonModal)
                self.dialog.show()
            if event == "cancelled" or self.stop.is_set() and phase != "install":
                if phase == "download" and event == "done":
                    feed.discard(value.parent)
                self.state("available" if self.item else "idle", "Cancelled. Nothing was installed.")
            elif event == "error":
                if phase == "install":
                    self.state("ready", value)
                else:
                    self.state("available" if self.item else "failed", value)
            elif phase == "check":
                self.settings.setValue("updates/due", int(time.time()) + DAY)
                if not value:
                    self.state("current", "You have the latest published version.")
                else:
                    self.item = value
                    self.settings.setValue(self.high_key, value.version)
                    self.state("available", "Review the changes before downloading. Your PDFs stay on this PC.")
                    if not self.manual:
                        self.pending = True
                        self.notify()
            elif phase == "download":
                self.path = value
                self.state("ready", "Create a new portable copy in Setup. Your current folder is unchanged."
                           if W.portable() else "Filer will close and open Windows Setup. Your saved tabs and settings are kept.")
            elif phase == "install":
                self.path = None
                self.state("idle", "Windows Setup is open.")
                if self.dialog:
                    self.dialog.accept()
                if W.windows:
                    W.quit_all(W.windows[-1])
            return

    def shutdown(self):
        self.stop.set()
        self.periodic.stop()
        self.poll.stop()
        if self.path and self.phase != "install":
            feed.discard(self.path.parent)


def start():
    app = QApplication.instance()
    if not hasattr(app, "filer_updates"):
        app.filer_updates = Manager(app)
    return app.filer_updates


def show(window):
    start().open(window)
