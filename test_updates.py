"""Updater acceptance tests. No live GitHub requests or Windows installers."""
import hashlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "Folio"))
import updatefeed as feed
from source.release import make_metadata, external_key


class Sample:
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.key = Ed25519PrivateKey.generate()
        self.channel = feed.Channel("example/Filer", feed.b64(self.key.public_key().public_bytes_raw()), "6.9.1")
        self.next = feed.Channel("example/Filer", self.channel.key, "6.10.0")
        self.sample = self.directory / "fixture.bin"
        self.bytes = b"MZ" + (b"mock bytes only - not executable" * 22000)
        self.sample.write_bytes(self.bytes)
        self.raw = make_metadata(self.key, self.next, self.sample, "Faster startup\nSafer updates")
        self.item = feed.check_metadata(self.raw, self.channel)
        self.cancel = threading.Event()
        self.cache = self.directory / "cache"

    def download(self, blocks=None, downloads=None):
        with patch.object(feed, "network", return_value=iter(blocks if blocks is not None else [self.bytes])):
            return feed.acquire(self.item, self.cache, downloads, lambda p: None, self.cancel)


class Feed(Sample, unittest.TestCase):
    def test_known_key_and_numeric_versions(self):
        self.assertEqual(self.item.version, "6.10.0")
        self.assertTrue(self.item.url.endswith("/releases/download/v6.10.0/FilerSetup-6.10.0.exe"))
        self.assertTrue(self.channel.url.endswith("/releases/latest/download/Filer-update.json"))
        self.assertIsNone(feed.check_metadata(self.raw, self.next))
        self.assertIsNone(feed.check_metadata(self.raw, feed.Channel("example/Filer", self.channel.key, "7.0.0")))
        self.assertRaises(feed.UpdateError, feed.check_metadata, self.raw, self.channel, "6.10.1")
        self.assertEqual(self.item.sha256, hashlib.sha256(self.bytes).hexdigest())

    def test_release_signature_and_source(self):
        for invalid in [b"", b"[0]", b"{", self.raw.replace(b"6.10.0", b"7.20.0"),
                        self.raw.replace(b"Faster", b"Slower"), self.raw + b" " * feed.MAX_META,
                        b'{"release":1,' + self.raw[1:], self.raw[:-40]]:
            self.assertRaises(feed.UpdateError, feed.check_metadata, invalid, self.channel)
        wrong = feed.Channel("other/Filer", self.channel.key, "6.0.0")
        self.assertRaises(feed.UpdateError, feed.check_metadata, self.raw, wrong)
        wrongkey = feed.Channel("example/Filer", feed.b64(bytes(32)), "6.0.0")
        self.assertRaises(feed.UpdateError, feed.check_metadata, self.raw, wrongkey)

    def test_metadata_constraints(self):
        for name, val in (("product", "another"), ("version", "v6.0"), ("size", True),
                          ("size", feed.MAX_SIZE+1), ("sha256", None), ("notes", "a"*3001),
                          ("url", "https://unexpected.invalid/")):
            info = json.loads(self.raw)["release"]
            info[name] = val
            signed = feed.canonical({"release":info, "signature":feed.b64(self.key.sign(feed.canonical(info)))})
            self.assertRaises(feed.UpdateError, feed.check_metadata, signed, self.channel)

    def test_version_and_location_validation(self):
        for value in ("7.01.0", "7.0", "7.0.0-beta", "7.0.0/../file", "0.0.0", "7.0.65536", None):
            self.assertRaises(feed.UpdateError, feed.version, value)
        for repo in ("a/..", "a/b/c", "a/b.git", "../x", "https://github.com/a/b", "a?b/x"):
            self.assertRaises(feed.UpdateError, feed.validate_repo, repo)
        self.assertRaises(ValueError, external_key, ROOT/"private.pem")

    def test_host_boundary_and_network_policy(self):
        with patch("http.client.HTTPSConnection") as connect:
            for uri in ["http://github.com/a", "https://github.com.example.org/a",
                        "https://user@github.com/a", "https://github.com:443/a", "file:///c:/test"]:
                with self.assertRaises(feed.UpdateError):
                    list(feed.network(uri, feed.MAX_META, self.cancel))
            with patch("governance.settings", return_value={"offline":True}):
                with self.assertRaisesRegex(ValueError, "Network tools"):
                    feed.check(self.channel, "", self.cancel)
            connect.assert_not_called()

    def test_bounded_download_and_redirects(self):
        class Response(io.BytesIO):
            def __init__(self, body, code=200, location=None, size=None):
                super().__init__(body)
                self.status = code
                self.headers = {"Location": location, "Content-Length":size}
            def getheader(self, name):
                return self.headers.get(name)
        with patch("http.client.HTTPSConnection") as connect:
            conn = connect.return_value
            conn.getresponse.side_effect = [Response(b"", 302, "https://release-assets.githubusercontent.com/a"),
                                            Response(self.raw)]
            self.assertEqual(feed.check(self.channel, "", self.cancel), self.item)
            self.assertEqual(conn.close.call_count, 2)
            for resp in (Response(b"", 302, "http://github.com/a"), Response(b"", 404),
                         Response(b"xx", size="12"), Response(b"x"*(feed.MAX_META+1))):
                conn.getresponse.side_effect = [resp]
                self.assertRaises(feed.UpdateError, feed.check, self.channel, "", self.cancel)

    def test_bad_downloads_and_cancellation_leave_no_files(self):
        for invalid in ([], [self.bytes[:-1]], [self.bytes+b"x"], [b"NZ"+self.bytes[2:]]):
            self.assertRaises(feed.UpdateError, self.download, invalid)
            self.assertEqual(list(self.cache.iterdir()), [])
        def chunks():
            yield self.bytes[:99]
            self.cancel.set()
            yield self.bytes[99:]
        self.assertRaises(feed.Cancelled, self.download, chunks())
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_cached_installer_and_last_check(self):
        local = self.directory / self.item.filename
        local.write_bytes(self.bytes)
        with patch.object(feed, "network", side_effect=AssertionError("No network")):
            p = feed.acquire(self.item, self.cache, self.directory, lambda p: None, self.cancel)
        self.assertEqual(p.read_bytes(), self.bytes)
        p.write_bytes(self.bytes[:-1]+b"!")
        with patch.object(os,"startfile",create=True) as launch:
            with self.assertRaisesRegex(feed.UpdateError, "failed verification"):
                feed.launch(self.item, p, False, lambda p: None, self.cancel)
            launch.assert_not_called()
        feed.discard(p.parent)
        self.assertFalse(p.exists())
        self.assertTrue(local.exists())

    def test_temporary_files_and_neighbouring_data(self):
        seen = []
        with patch.object(feed, "network", return_value=[b"M", self.bytes[1:]]):
            p = feed.acquire(self.item, self.cache, None, seen.append, self.cancel)
        self.assertEqual(seen[-1],100)
        extra = p.parent/"keep.txt"
        extra.write_text("me")
        os.utime(p.parent, (1,1))
        feed.cleanup(self.cache)
        self.assertTrue(extra.exists())
        self.assertFalse(p.exists())

    def test_misconfigured_build(self):
        with patch.object(feed, "CHANNEL", self.directory/"channel.json"):
            self.assertIsNone(feed.channel())
            feed.CHANNEL.write_text("bad")
            self.assertRaises(feed.UpdateError, feed.channel)


class Desktop(Sample, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        import desktop as D
        cls.app = D.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        super().setUp()
        import desktop as D, updates as U
        from PySide6.QtCore import QSettings
        self.U = U
        self.settings = QSettings(str(self.directory/"prefs.ini"), QSettings.IniFormat)
        for change in (patch.object(D.W,"settings",return_value=self.settings),
                       patch.object(feed,"channel",return_value=self.channel),
                       patch.object(U,"cache_path",return_value=self.cache)):
            change.start()
            self.addCleanup(change.stop)
        self.window = D.win = D.Window()
        self.window.show()
        self.app.processEvents()
        self.manager = U.Manager(self.app)

    def tearDown(self):
        self.manager.shutdown()
        if self.manager.dialog:
            self.manager.dialog.reject()
        self.manager.deleteLater()
        self.window.close()
        self.app.processEvents()

    def wait(self):
        from PySide6.QtTest import QTest
        end = time.monotonic() + 6
        while self.manager.busy and time.monotonic() < end:
            QTest.qWait(30)
        self.assertFalse(self.manager.busy)

    def test_check_skip_and_manual_override(self):
        m = self.manager
        self.assertIn("Check for updates…",self.window.commands)
        with patch.object(feed, "check", return_value=self.item) as check:
            m.set_auto(False)
            m.scheduled()
            check.assert_not_called()
            m.set_auto(True)
            self.window.activateWindow()
            self.app.processEvents()
            m.scheduled()
            m.scheduled()
            self.wait()
            self.assertEqual(m.phase, "available")
            self.assertEqual(check.call_count,1)
            self.assertIsNotNone(m.dialog)
            self.assertEqual(m.dialog.notes.toPlainText(),self.item.notes)
            m.skip()
            m.scheduled()
            self.assertEqual(check.call_count,1)
            self.assertEqual(m.settings.value("updates/skip"),self.item.version)
            m.open(self.window)
            self.wait()
            self.assertEqual(check.call_count,2)
            self.assertEqual(m.phase, "available")
            self.assertTrue(m.dialog.isVisible())

    def test_worker_and_save_guard(self):
        from PySide6.QtCore import QTimer
        from unittest.mock import Mock
        m = self.manager
        ticks = []
        QTimer.singleShot(10,lambda: ticks.append(1))
        def slow(*args):
            time.sleep(.15)
            return self.item
        with patch.object(feed,"check",side_effect=slow):
            m.open(self.window)
            self.assertTrue(m.busy)
            self.wait()
            self.assertTrue(ticks)
        with patch.object(feed,"network",return_value=[self.bytes]):
            m.primary()
            self.wait()
        self.assertEqual(m.phase,"ready")
        other = Mock()
        other.jobs.proc = object()
        other.files = {}
        self.assertRaises(feed.UpdateError, self.U.check_windows,[self.window,other])
        self.window.demo()
        self.window.v["dirty"]=True
        try:
            with patch.object(feed,"launch") as launch:
                m.primary()
                self.assertEqual(m.phase, "ready")
                self.assertIn("Save", m.message)
                launch.assert_not_called()
        finally:
            self.window.v["dirty"]=False
        with patch.object(feed,"launch") as launch, patch.object(self.U.W,"quit_all") as close:
            m.primary()
            self.wait()
            launch.assert_called_once()
            close.assert_called_once()

    def test_no_channel_never_contacts_a_server(self):
        with patch.object(feed,"channel",return_value=None), patch.object(feed,"network") as remote:
            self.manager.open(self.window)
            self.assertEqual(self.manager.phase,"failed")
            remote.assert_not_called()


if __name__=="__main__":
    unittest.main(verbosity=2)
