# SPDX-License-Identifier: AGPL-3.0-or-later
"""One non-blocking update check per profile, with an explicit Windows handoff."""
from pathlib import Path
import queue
import threading
import time

from PySide6.QtCore import QDateTime, QLocale, QObject, QPoint, QTimer, QStandardPaths, Qt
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
    def __init__(self, manager, parent, quiet=False):
        super().__init__(parent)
        self.manager = manager
        self.compact = quiet
        if quiet:
            self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint)
            self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle(L("Filer updates"))
        self.setMinimumWidth(350 if quiet else 464)
        self.resize(385 if quiet else 526, 135 if quiet else 254)
        self.setStyleSheet("""
            QPushButton#updateAction {background:#08754a;color:#fff;padding:10px 17px;
                border-radius:7px;font-weight:600}
            QPushButton#updateAction:hover {background:#09603e}
            QPushButton#updateAction:focus {border:2px solid #47d698;padding:8px 15px}
            QPushButton#updateAction:disabled {background:#49675c;color:#e4eee9}
            QProgressBar::chunk {background:#12aa68;border-radius:3px}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*(16, 14, 16, 10) if quiet else (24, 24, 24, 18))
        layout.setSpacing(13)
        row = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(parent.windowIcon().pixmap(48, 48))
        row.addWidget(logo)
        names = QVBoxLayout()
        self.heading = QLabel()
        self.heading.setTextFormat(Qt.PlainText)
        self.heading.setStyleSheet("font-size:16px;font-weight:600" if quiet
                                   else "font-size:20px;font-weight:600")
        self.heading.setWordWrap(True)
        names.addWidget(self.heading)
        self.caption = QLabel()
        self.caption.setObjectName("muted")
        self.caption.setTextFormat(Qt.PlainText)
        self.caption.setWordWrap(True)
        names.addWidget(self.caption)
        row.addLayout(names, 1)
        row.setSpacing(14)
        layout.addLayout(row)
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.changes = QLabel(L("What changed"))
        self.changes.setStyleSheet("font-weight:600")
        layout.addWidget(self.changes)
        self.notes = QPlainTextEdit()
        self.notes.setTabChangesFocus(True)
        self.notes.setReadOnly(True)
        self.notes.setAccessibleName(L("What changed"))
        self.notes.setMaximumHeight(155)
        self.notes.setMinimumHeight(100)
        layout.addWidget(self.notes)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(7)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName(L("Update progress"))
        layout.addWidget(self.progress)
        self.detail = QLabel()
        self.detail.setObjectName("muted")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        layout.addStretch()
        self.checked = QLabel()
        self.checked.setObjectName("muted")
        self.checked.setTextFormat(Qt.PlainText)
        layout.addWidget(self.checked)
        self.auto = QCheckBox(L("Check GitHub automatically once a day"))
        self.auto.setChecked(manager.automatic())
        self.auto.toggled.connect(manager.set_auto)
        layout.addWidget(self.auto)
        actions = QHBoxLayout()
        self.skip = QPushButton(L("Skip this version"))
        self.secondary = QPushButton()
        self.primary = QPushButton()
        self.primary.setObjectName("updateAction")
        for b in (self.skip, self.secondary, self.primary):
            b.setCursor(Qt.PointingHandCursor)
            b.setAutoDefault(False)
        self.skip.clicked.connect(manager.skip)
        self.secondary.clicked.connect(manager.secondary)
        self.primary.clicked.connect(self.review if quiet else manager.primary)
        actions.addWidget(self.skip)
        actions.addStretch()
        actions.addWidget(self.secondary)
        actions.addWidget(self.primary)
        layout.addLayout(actions)

    def review(self):
        window = self.parentWidget()
        self.reject()
        self.manager.manual = True
        self.manager.show(window)

    def place_notice(self, window):
        # Keep a passive notification at the edge of the document window.
        self.adjustSize()
        screen = window.screen().availableGeometry()
        pos = window.mapToGlobal(QPoint(window.width() - self.width() - 20, 60))
        self.move(max(screen.left(), min(pos.x(), screen.right() - self.width())),
                  max(screen.top(), min(pos.y(), screen.bottom() - self.height())))

    def update_progress(self):
        m = self.manager
        self.progress.setValue(m.progress)
        if not m.item or m.phase not in ("download", "install"):
            return
        mb = m.item.size / 1e6
        done = mb * m.progress / 100
        detail = f"{m.progress}%    ·    {done:.1f} / {mb:.1f} MB"
        elapsed = time.monotonic() - m.started
        if m.phase == "download" and elapsed > 1 and done > m.offset / 1e6:
            speed = (done - m.offset / 1e6) / elapsed
            detail += f"    ·    {speed:.2f} MB/s"
        self.detail.setText(detail)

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
            "paused": "Download paused",
        }
        self.heading.setText(L(titles[phase]))
        caption = f"Filer {feed.installed()}"
        if item:
            caption += f"   →   {item.version}    ·    {item.size / 1e6:.1f} MB"
        self.caption.setText(caption)
        self.message.setText(L(m.message))
        notes = item.notes if item else ""
        if self.notes.toPlainText() != notes:
            self.notes.setPlainText(notes)
        self.notes.setVisible(bool(notes))
        self.changes.setVisible(bool(notes))
        stamp = m.settings.value("updates/checked", 0)
        try:
            stamp = QDateTime.fromSecsSinceEpoch(int(stamp)) if stamp else None
        except (ValueError, OverflowError, TypeError):
            stamp = None
        self.checked.setVisible(bool(stamp and stamp.isValid()))
        if stamp:
            self.checked.setText(L("Last checked") + "   " + QLocale().toString(stamp, QLocale.ShortFormat))
        self.progress.setVisible(m.busy)
        self.progress.setRange(0, 0 if phase == "check" else 100)
        self.detail.setVisible(phase in ("download", "install"))
        self.update_progress()
        self.skip.setVisible(phase in ("available", "paused"))
        self.skip.setText(L("Discard download" if phase == "paused" else "Skip this version"))
        self.secondary.setEnabled(phase != "install")
        self.secondary.setText(L("Pause" if phase == "download" else "Cancel" if m.busy
                                 else "Later" if item else "Close"))
        self.primary.setVisible(not m.busy or phase == "download")
        self.primary.setEnabled(not m.busy or phase == "download")
        self.primary.setText(L({"available": "Download update", "paused": "Resume",
                                "download": "Run in background",
                                "ready": "Install and close" if W.portable() else "Install and restart"}
                               .get(phase, "Check again")))
        self.auto.setEnabled(phase != "install")
        if self.compact:
            for w in (self.changes, self.notes, self.auto, self.checked,
                      self.message, self.progress, self.detail, self.skip):
                w.hide()
            self.primary.setText(L("Review update"))


class Manager(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.settings = W.settings()
        self.dialog = None
        self.item = self.path = None
        self.phase = "idle"
        self.message = ""
        self.progress = 0
        self.offset = 0
        self.started = time.monotonic()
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
        self.reminder = QTimer(self)
        self.reminder.setSingleShot(True)
        self.reminder.timeout.connect(self.notify)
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
            if not self.manual:
                self.pending = False
            if self.busy and not self.manual and self.phase == "check":
                self.stop.set()

    def scheduled(self):
        if not self.automatic() or self.busy:
            return
        if self.pending:
            self.notify()
            return
        if self.dialog and self.dialog.isVisible():
            return
        try:
            due = int(self.settings.value("updates/due", 0))
        except (TypeError, ValueError):
            due = 0
        if 0 < due - time.time() <= DAY:
            return
        self.check(False)

    def notify(self):
        if not self.pending or not self.item or not (self.manual or self.automatic()):
            return
        if not self.manual and self.settings.value("updates/skip", "") == self.item.version:
            self.pending = False
            return
        window = QApplication.activeWindow()
        if (window not in W.windows or QApplication.activeModalWidget()
                or QApplication.activePopupWidget() or window.isMinimized()
                or window.jobs.proc or window.focusmode or window.typing):
            self.reminder.start(30000)
            return
        self.pending = False
        self.show(window, quiet=True)

    def show(self, window, quiet=False):
        if self.dialog and self.dialog.compact and not quiet:
            self.dialog.reject()
        if not self.dialog:
            box = self.dialog = UpdateDialog(self, window, quiet)
            box.setAttribute(Qt.WA_DeleteOnClose)
            box.destroyed.connect(lambda *_: self.drop(box))
            box.finished.connect(lambda *_: self.drop(box))
        self.dialog.setAttribute(Qt.WA_ShowWithoutActivating, quiet)
        self.dialog.render()
        if quiet:
            self.dialog.place_notice(window)
        self.dialog.show()
        if not quiet:
            self.dialog.raise_()
            self.dialog.activateWindow()

    def drop(self, box):
        if self.dialog is box:
            self.dialog = None

    def open(self, window):
        review = self.dialog and self.dialog.compact
        self.manual = True
        self.pending = False
        self.show(window)
        if not review and not self.busy and not self.path and self.phase != "paused":
            self.check(True)

    def state(self, phase, message):
        self.phase, self.message = phase, message
        if self.dialog:
            self.dialog.render()

    def worker(self, fn):
        self.stop = stop = threading.Event()
        self.progress = 0
        self.started = time.monotonic()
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
            except (feed.Paused, feed.Interrupted) as e:
                events.put(("paused" if isinstance(e, feed.Paused) else "interrupted", str(e)))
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
        self.path = None
        self.offset = 0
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
            feed.cleanup(cache, ch.installed)
            item = feed.check(ch, highest, stop)
            path = feed.cached(item, cache, stop) if item else None
            offset = feed.partial_size(item, cache) if item and not path else 0
            return item, path, offset

        self.worker(fetch)

    def skip(self):
        if self.item and self.phase == "paused":
            feed.discard(feed.folder_for(self.item, cache_path()))
            self.offset = 0
            self.state("available", "Cancelled. Nothing was installed.")
        elif self.item and self.phase == "available":
            self.settings.setValue("updates/skip", self.item.version)
            self.dialog.reject()

    def secondary(self):
        if self.busy and self.phase != "install":
            self.stop.pause = self.phase == "download"
            self.stop.set()
            self.dialog.secondary.setEnabled(False)
            self.dialog.message.setText(L("Pausing…" if self.stop.pause else "Cancelling…"))
        elif not self.busy:
            self.dialog.reject()

    def primary(self):
        if self.phase == "download" and self.dialog:
            self.dialog.reject()
            return
        if self.busy:
            return
        if self.phase in ("available", "paused"):
            self.manual = True
            self.settings.remove("updates/skip")
            release = self.item
            cache = cache_path()
            location = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
            downloads = Path(location) if location else None
            self.progress = 0
            self.state("download", "Keep working in Filer. You’ll be asked before installation.")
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

    def ready(self):
        self.offset = 0
        self.state("ready", "Create a new portable copy in Setup. Your current folder is unchanged."
                   if W.portable() else "Installer verified. Filer will close, update and reopen with your settings.")

    def offer_resume(self):
        self.state("paused", L("Saved on this device") + f"   {self.offset / 1e6:.1f} / "
                   f"{self.item.size / 1e6:.1f} MB")

    def process(self):
        while True:
            try:
                event, value = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "progress":
                self.progress = value
                if self.dialog:
                    self.dialog.update_progress()
                continue
            self.poll.stop()
            phase = self.phase
            if phase == "install" and self.dialog:
                self.dialog.hide()
                self.dialog.setWindowModality(Qt.NonModal)
                self.dialog.show()
            if event == "cancelled" or self.stop.is_set() and phase == "check":
                self.state("available" if self.item else "idle", "Cancelled. Nothing was installed.")
            elif event in ("paused", "interrupted") and phase == "download":
                try:
                    self.offset = feed.partial_size(self.item, cache_path())
                except (OSError, feed.UpdateError):
                    self.offset = 0
                if self.offset:
                    self.offer_resume()
                else:
                    self.state("available", value or "Cancelled. Nothing was installed.")
            elif event in ("error", "interrupted", "paused"):
                if phase == "install":
                    # A damaged or removed package must have a route back to
                    # downloading. Keep a good copy if Windows cancelled setup.
                    self.path = None
                    self.state("available", value)
                else:
                    self.state("available" if self.item else "failed", value)
            elif phase == "check":
                self.settings.setValue("updates/checked", int(time.time()))
                self.settings.setValue("updates/due", int(time.time()) + DAY)
                self.item, self.path, self.offset = value
                if not self.item:
                    self.state("current", "You have the latest published version.")
                else:
                    self.settings.setValue(self.high_key, self.item.version)
                    if self.path:
                        self.ready()
                    elif self.offset:
                        self.offer_resume()
                    else:
                        self.state("available", "Review the changes below. Your PDFs stay on this PC.")
                    if not self.manual:
                        self.pending = True
                        self.notify()
            elif phase == "download":
                self.path = value
                self.ready()
            elif phase == "install":
                self.path = None
                self.state("idle", "Windows Setup is open.")
                if self.dialog:
                    self.dialog.accept()
                if W.windows:
                    W.quit_all(W.windows[-1])
            if phase == "download" and not self.dialog:
                self.pending = True
                self.notify()
            return

    def shutdown(self):
        self.stop.pause = self.phase == "download"
        self.stop.set()
        self.reminder.stop()
        self.periodic.stop()
        self.poll.stop()


def start():
    app = QApplication.instance()
    if not hasattr(app, "filer_updates"):
        app.filer_updates = Manager(app)
    return app.filer_updates


def show(window):
    start().open(window)
