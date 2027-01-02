# SPDX-License-Identifier: AGPL-3.0-or-later
"""Regression checks for actual save, export, print and navigation paths."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).absolute().parent / "Folio"))
import desktop as D
import folio as F
import organizer
import saveguard
from PySide6.QtGui import QPageRanges
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtCore import QProcess

app = D.app = D.QApplication.instance() or D.QApplication([])


def sample():
    doc = F.f.open()
    for i in range(5):
        p = doc.new_page(width=180, height=220)
        p.insert_text((15, 32), f"Page {i+1}")
    doc.set_toc([[1, "Opening", 1], [2, "Removed", 2], [1, "Conclusion", 5]])
    doc.set_page_labels([dict(startpage=0, prefix="Unit-", style="D", firstpagenum=1)])
    doc[0].insert_link({"kind": F.f.LINK_GOTO, "from": F.f.Rect(5, 5, 95, 36),
                        "page": 4, "to": F.f.Point(10, 20)})
    doc[4].add_text_annot((30, 60), "Keep this note")
    return F.f.open(stream=doc.tobytes())


class Maintenance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest = Path(temp.name) / "copy.pdf"
        self.doc = sample()
        self.addCleanup(self.doc.close)

    def test_extract_reordered_keeps_jump(self):
        with F.f.open(stream=F.export(self.doc, dict(kind="extract", range="5,1,3"))) as out:
            self.assertEqual([p.get_text().strip() for p in out], ["Page 5", "Page 1", "Page 3"])
            self.assertEqual([link["page"] for link in out[1].get_links()], [0])

    def test_extract_retains_page_labels_and_outline(self):
        with F.f.open(stream=F.export(self.doc, dict(kind="extract", range="1,5"))) as out:
            self.assertEqual(out.get_toc(), [[1, "Opening", 1], [1, "Conclusion", 2]])
            self.assertEqual([p.get_label() for p in out], ["Unit-1", "Unit-5"])
            page = out[1]
            self.assertEqual(next(page.annots()).info["content"], "Keep this note")

    def test_extract_removed_target(self):
        with F.f.open(stream=F.export(self.doc, dict(kind="extract", range="1-2"))) as out:
            self.assertEqual(out[0].get_links(), [])
        self.assertEqual(self.doc[0].get_links()[0]["page"], 4)

    def extract(self, expected, opened=()):
        view = NS(all_documents=lambda: list(opened), remember=lambda p: None)
        dialog = NS(proc=True, receive=lambda: None, messages=lambda: None, aborted=False,
                    kind_running="extract", output=self.doc.tobytes(), sel=set(range(5)),
                    destination=self.dest, expected=expected, w=view, error="",
                    cleanup=lambda: None, status_text=lambda *a: None)
        organizer.Organizer.finished_task(dialog, 0, QProcess.NormalExit)
        return dialog.error

    def test_conflicting_extract(self):
        self.dest.write_bytes(b"old file")
        expected = saveguard.current(self.dest)
        self.dest.write_bytes(b"newer external edit")
        self.assertTrue(self.extract(expected))
        self.assertEqual(self.dest.read_bytes(), b"newer external edit")

    def test_competing_new_file(self):
        self.dest.write_bytes(b"another app created this file")
        self.assertTrue(self.extract(None))
        self.assertEqual(self.dest.read_bytes(), b"another app created this file")

    def test_extract_while_destination_open(self):
        self.dest.write_bytes(b"Unchanged")
        self.assertTrue(self.extract(saveguard.current(self.dest), [{"path":self.dest}]))
        self.assertEqual(self.dest.read_bytes(), b"Unchanged")

    def test_regular_extract(self):
        self.assertEqual("", self.extract(None))
        with F.f.open(self.dest) as out:
            self.assertEqual(len(out), 5)

    def test_save_conflict(self):
        self.dest.write_bytes(b"externally saved")
        with self.assertRaises(ValueError):
            D.save_file(self.dest, self.doc.tobytes(), expected=None)
        self.assertEqual(self.dest.read_bytes(), b"externally saved")

    def print_order(self, ranges, reverse=False, selected=None):
        printer = QPrinter()
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(str(self.dest))
        printer.setPrintRange(QPrinter.PageRange)
        printer.setPageRanges(QPageRanges.fromString(ranges))
        if reverse:
            printer.setPageOrder(QPrinter.LastPageFirst)
        dialog = NS(setMinMax=lambda *args: None, setFromTo=lambda *args: None, exec=lambda: True)
        order = []
        original = D.image
        def render(page, scale):
            order.append(page.number + 1)
            return original(page, scale)
        with patch.object(D, "QPrinter", return_value=printer), \
             patch.object(D, "QPrintDialog", return_value=dialog), \
             patch.object(D.policy, "permit", return_value=True), patch.object(D, "image", render):
            D.Window.print_selection(NS(doc=self.doc), selected or list(range(5)))
        with F.f.open(self.dest) as doc:
            self.assertEqual(len(doc), len(order))
        return order

    def test_print_non_contiguous(self):
        self.assertEqual(self.print_order("1-2,5"), [1, 2, 5])

    def test_print_reverse(self):
        self.assertEqual(self.print_order("2-4", True), [4, 3, 2])

    def test_print_preserves_custom_selection(self):
        self.assertEqual(self.print_order("1-3", selected=[4,0,2]), [5,1,3])

    def test_tab_reopen_and_split_session(self):
        from PySide6.QtCore import QSettings
        from contextlib import ExitStack
        import sessions
        left = self.dest.with_name("a & b.pdf")
        right = self.dest.with_name("science.pdf")
        data = self.doc.tobytes()
        left.write_bytes(data)
        right.write_bytes(data)
        state = QSettings(str(self.dest.with_name("test.ini")), QSettings.IniFormat)
        with ExitStack() as stack:
            stack.enter_context(patch.object(D.W, "settings", return_value=state))
            stack.enter_context(patch.object(D.QMessageBox, "warning", side_effect=AssertionError))
            stack.enter_context(patch.object(D.policy, "permit", return_value=True))
            w = D.Window()
            w.show()
            app.processEvents()
            w.openpaths([str(left), str(right), str(left)])
            app.processEvents()
            self.assertEqual(w.tabs.count(), 2)
            self.assertEqual(w.v["path"], left)
            w.compare()
            app.processEvents()
            self.assertTrue(w.dual)
            self.assertEqual(w.ref.v["path"], right)
            w.activepane(w.ref)
            w.follow.setChecked(False)
            w.view.go(2)
            app.processEvents()
            self.assertIs(w.view, w.right)
            self.assertEqual(w.v["path"], right)
            w.swap()
            app.processEvents()
            self.assertIs(w.view, w.left)
            self.assertTrue(w.close())
            app.processEvents()
            restored = D.Window()
            restored.show()
            try:
                sessions.restore(restored)
                app.processEvents()
                self.assertEqual(restored.tabs.count(), 2)
                self.assertTrue(restored.dual)
                self.assertEqual(restored.left.v["path"], right)
                self.assertEqual(restored.right.v["path"], left)
                self.assertEqual(restored.v["path"], right)
                self.assertFalse(restored.follow.isChecked())
                restored.endsplit()
                restored.closefile(restored.tabs.currentIndex())
                self.assertEqual(restored.tabs.count(), 1)
                restored.restoreclosed()
                self.assertEqual(restored.tabs.count(), 2)
            finally:
                restored.close()
                app.processEvents()

    def test_range_order_and_validation(self):
        self.assertEqual(F.pages("1–3, 5,8-9,3",9), [0,1,2,4,7,8])
        self.assertEqual(F.pages("5,1-2",5), [4,0,1])
        for pick in ("0", "1,,3", "5-2", "7", "2-", "1 1"):
            with self.assertRaises(ValueError):
                F.pages(pick, 5)

if __name__ == "__main__":
    unittest.main(verbosity=2)
