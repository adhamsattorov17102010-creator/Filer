# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reopen saved local tabs and pass new launches to the active window."""

import json, os, secrets, time
from pathlib import Path
from PySide6.QtCore import (
    QTimer,
    QObject,
    Qt,
    QStandardPaths,
    QLockFile,
    QSaveFile,
    QIODevice,
    QFileSystemWatcher,
)
from PySide6.QtWidgets import QApplication


def begin(argv):
    import governance

    app = QApplication(argv)
    # Keep the profile path, recovery drafts and single-instance channel stable.
    app.setApplicationName("Folio")
    app.setApplicationDisplayName("Filer")
    from PySide6.QtGui import QIcon
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("folio.ico"))))
    app.setStyle("Fusion")
    if not governance.permit(None, "workspace"):
        return None
    server = LaunchServer(app)
    if server.start(argv[1:]):
        return app, server


class LaunchServer(QObject):
    """Per-profile process lock and atomic, single-use file-open requests."""

    def __init__(self, app):
        super().__init__(app)
        self.window = None
        self.waiting = []
        self.dir = (
            Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
            / "Instance"
        )
        base = Path(__file__).resolve().parent
        if (base / "portable.flag").exists():
            self.dir = base / "UserData" / "Instance"
        self.timer = QTimer(self)
        self.timer.setInterval(850)
        self.timer.timeout.connect(self.process)
        self.watcher = QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(
            lambda *_: QTimer.singleShot(60, self.process)
        )
        self.processing = False
        app.aboutToQuit.connect(self.shutdown)

    def start(self, paths):
        try:
            self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.lock = QLockFile(str(self.dir / "window.lock"))
            self.lock.setStaleLockTime(0)
            # A valid lock identifies a live recipient immediately. Only wait
            # on a simultaneous startup that hasn't yet written its lock info.
            locked = self.lock.tryLock(0)
            if not locked:
                info = self.lock.getLockInfo()
                pid = info[-3] if info else 0
                if not pid or pid <= 0:
                    locked = self.lock.tryLock(180)
                    info = self.lock.getLockInfo()
                    pid = info[-3] if info else 0
            if not locked:
                if not pid or pid <= 0:
                    return True
                raw = json.dumps([str(Path(p).absolute()) for p in paths]).encode()
                out = QSaveFile(
                    str(
                        self.dir
                        / f"open-{pid}-{time.time_ns()}-{secrets.token_hex(5)}.json"
                    )
                )
                if (
                    not out.open(QIODevice.WriteOnly)
                    or out.write(raw) != len(raw)
                    or not out.commit()
                ):
                    return True
                if os.name == "nt":
                    try:
                        import ctypes

                        ctypes.windll.user32.AllowSetForegroundWindow(pid)
                    except Exception:
                        pass
                return False
            for p in self.dir.glob("open-*.json"):
                if not p.name.startswith(f"open-{os.getpid()}-"):
                    try:
                        p.unlink()
                    except OSError:
                        pass
            self.watcher.addPath(str(self.dir))
            self.timer.start()
        except OSError:
            pass
        return True

    def shutdown(self):
        self.timer.stop()
        if hasattr(self, "lock") and self.lock.isLocked():
            self.lock.unlock()

    def process(self):
        w = self.window
        if not w or self.processing:
            return
        self.processing = True
        try:
            for p in sorted(self.dir.glob(f"open-{os.getpid()}-*.json")):
                try:
                    if p.is_symlink() or p.stat().st_size > 1048576:
                        continue
                    paths = json.loads(p.read_bytes())
                    p.unlink()
                    if isinstance(paths, list) and all(
                        isinstance(x, str) and Path(x).is_absolute() for x in paths
                    ):
                        self.waiting.append(paths)
                except (OSError, TypeError, ValueError):
                    pass
            if not self.waiting:
                return
            top = QApplication.activeModalWidget()
            if top:
                top.raise_()
                top.activateWindow()
                return
            paths = self.waiting.pop(0)
            if w.isMinimized():
                w.setWindowState(
                    (w.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive
                )
            w.show()
            w.raise_()
            w.activateWindow()
            QApplication.alert(w, 1400)
            if paths:
                w.openpaths(paths)
            elif not w.v and w.tabs.count():
                w.tabchanged(max(0, w.tabs.currentIndex()))
        finally:
            self.processing = False


def remember_allowed(w):
    return (
        w.settings.value("history", "yes") == "yes"
        and w.settings.value("restoreTabs", "yes") == "yes"
    )


def record(v, pane=None):
    if not v or not v.get("path"):
        return
    r = dict(
        path=str(v["path"]),
        group=v.get("group", ""),
        pinned=bool(v.get("pinned")),
        page=v.get("i", 0),
        zoom=v.get("zoom", "Fit width"),
        offset=v.get("offset", 0.0),
    )
    if pane is not None and pane.v is v and pane.boxes and pane.page < len(pane.boxes):
        j = pane.page
        b = pane.boxes[j]
        r.update(
            page=j,
            zoom=pane.mode,
            offset=(pane.verticalScrollBar().value() - b[1]) / max(1, b[3]),
        )
    return r


def remember_position(w):
    if w.v and w.view.v is w.v:
        r = record(w.v, w.view)
        if r:
            w.v["offset"] = r["offset"]


def to_position(pane, r):
    if not pane.v or not pane.boxes:
        return
    try:
        page = max(0, min(len(pane.boxes) - 1, int(r["page"])))
        mode = r.get("zoom", "Fit width")
        if mode != pane.mode:
            pane.setzoom(mode)
        pane.go(page)
        off = max(-0.1, min(1, float(r.get("offset", 0))))
        if off > 0:
            box = pane.boxes[page]
            pane.verticalScrollBar().setValue(round(box[1] + off * box[3]))
    except (ValueError, TypeError, KeyError):
        pass


def snapshot(w):
    tabs = [
        w.files[w.tabs.tabData(i)]
        for i in range(w.tabs.count())
        if w.tabs.tabData(i) in w.files
    ]
    active = w.v
    if not active and w.tabs.count():
        active = w.files.get(w.tabs.tabData(w.tabs.currentIndex()))
    records = []
    for v in tabs:
        pane = w.view if v is w.view.v else w.ref if w.dual and v is w.ref.v else None
        records.append((v, record(v, pane)))
    split = [(a.v, record(a.v, a)) for a in (w.left, w.right)] if w.dual else []
    return records, active, split, w.view is w.right, w.follow.isChecked()


def save_session(w, state):
    if not remember_allowed(w):
        w.settings.remove("workspace")
        return
    records, active, split, right, linked = state

    def saved(v, entry):
        if not v or not v.get("path"):
            return
        result = entry or record(v)
        return dict(result, path=str(v["path"]))

    data = {
        "tabs": [r for v, s in records if (r := saved(v, s))],
        "active": str((active or {}).get("path", "")),
        "split": [saved(v, s) for v, s in split],
        "right": right,
        "linked": linked,
    }
    w.settings.setValue("workspace", json.dumps(data, ensure_ascii=False))
    w.settings.sync()


def reopen(w, r):
    path = Path(r["path"])
    if not path.is_file():
        return False
    w.openpaths([str(path)])
    if not w.v or w.v.get("path") != path:
        return False
    w.v.update(group=str(r.get("group", ""))[:40], pinned=bool(r.get("pinned")))
    w.tabstatus()
    to_position(w.view, r)
    return True


def restore(w):
    if not remember_allowed(w):
        return
    try:
        data = json.loads(w.settings.value("workspace", "{}"))
        if not isinstance(data, dict):
            return
        skipped = 0
        opened = {}
        for r in data.get("tabs", []):
            if not reopen(w, r):
                skipped += 1
                continue
            opened[r["path"]] = w.v
        active = opened.get(data.get("active"))
        split = data.get("split", [])
        if len(split) == 2 and all(r and r["path"] in opened for r in split):
            a, b = split
            w.activate(opened[a["path"]])
            w.follow.setChecked(False)
            w.compare(opened[b["path"]])
            to_position(w.left, a)
            to_position(w.right, b)
            if data.get("right"):
                w.activepane(w.right)
            w.follow.setChecked(bool(data.get("linked")))
        elif active:
            w.activate(active)
        if skipped:
            w.notice(f"Skipped {skipped} missing or locked file(s).")
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        w.notice("Some previous tabs could not be restored.", True)
