# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read signed Windows release metadata and acquire a verified installer."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

SOURCE_VERSION = "6.3.0"
CHANNEL = Path(__file__).with_name("update-channel.json")
MANIFEST = "Filer-update.json"
PRODUCT = "Filer.Desktop.Windows.x64/v1"
MAX_META = 32768
MAX_SIZE = 512 * 1024 * 1024
HOSTS = {"github.com", "release-assets.githubusercontent.com",
         "objects.githubusercontent.com", "github-releases.githubusercontent.com"}


class UpdateError(ValueError):
    pass


class Cancelled(Exception):
    pass


class Paused(Cancelled):
    """A user requested pause, or the application is shutting down."""


class RestartDownload(Exception):
    """The server cannot continue the exact byte range requested."""


class Interrupted(UpdateError):
    """A transport failure. Only partial, non-executable data may be retained."""


def version(s):
    if not isinstance(s, str) or not re.fullmatch(
        r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}", s
    ):
        raise UpdateError("Invalid Filer release version.")
    parts = tuple(map(int, s.split(".")))
    if max(parts) > 65535 or not parts[0]:
        raise UpdateError("Invalid Filer release version.")
    return parts


def validate_repo(repo):
    if not isinstance(repo, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9._-]{0,99}", repo
    ) or repo.lower().endswith(".git") or ".." in repo:
        raise UpdateError("Expected a GitHub repository in owner/name format.")
    return repo


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise UpdateError("Duplicate field in update information.")
    return obj


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")).encode("ascii")


def b64(data):
    return base64.b64encode(data).decode("ascii")


def unb64(text, length):
    if not isinstance(text, str) or len(text) > 160:
        raise UpdateError("Invalid update signature.")
    raw = base64.b64decode(text, validate=True)
    if len(raw) != length:
        raise UpdateError("Invalid update signature.")
    return raw


@dataclass(frozen=True)
class Channel:
    repository: str
    key: str
    installed: str

    def __post_init__(self):
        validate_repo(self.repository)
        version(self.installed)
        unb64(self.key, 32)

    @property
    def url(self):
        return f"https://github.com/{self.repository}/releases/latest/download/{MANIFEST}"


def channel():
    if not CHANNEL.exists():
        return None
    try:
        if CHANNEL.stat().st_size > 1024:
            raise ValueError()
        return Channel(**json.loads(CHANNEL.read_bytes(), object_pairs_hook=unique))
    except (TypeError, ValueError, OSError) as e:
        raise UpdateError("Update settings are damaged. Reinstall from the original source.") from e


def installed():
    try:
        ch = channel()
        return ch.installed if ch else SOURCE_VERSION
    except UpdateError:
        return "—"


@dataclass(frozen=True)
class Release:
    repository: str
    version: str
    size: int
    sha256: str
    notes: str

    @property
    def filename(self):
        return f"FilerSetup-{self.version}.exe"

    @property
    def url(self):
        return f"https://github.com/{self.repository}/releases/download/v{self.version}/{self.filename}"


def check_metadata(raw, ch, highest=""):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.exceptions import InvalidSignature

    try:
        if len(raw) > MAX_META:
            raise ValueError()
        data = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(data, dict) or set(data) != {"release", "signature"}:
            raise ValueError()
        info = data["release"]
        key = Ed25519PublicKey.from_public_bytes(unb64(ch.key, 32))
        key.verify(unb64(data["signature"], 64), canonical(info))
        if (not isinstance(info, dict) or info.pop("product") != PRODUCT
                or info.pop("repository") != ch.repository):
            raise ValueError()
        item = Release(repository=ch.repository, **info)
        new = version(item.version)
        if (type(item.size) is not int or not 1 <= item.size <= MAX_SIZE
                or not re.fullmatch("[0-9a-f]{64}", item.sha256)
                or not isinstance(item.notes, str) or len(item.notes) > 3000
                or any(ord(c) < 32 and c not in "\t\n" for c in item.notes)):
            raise ValueError()
    except (KeyError, ValueError, TypeError, RecursionError, InvalidSignature) as e:
        raise UpdateError("Could not authenticate this release. Nothing was installed.") from e
    if highest and new < version(highest):
        raise UpdateError("This release predates one Filer has already verified.")
    return item if new > version(ch.installed) else None


def check_cancel(cancel):
    if cancel.is_set():
        if getattr(cancel, "pause", False):
            raise Paused()
        raise Cancelled()


def network(url, limit, cancel, start=0):
    """TLS, fixed GitHub hosts, no credentials, explicit redirects and bounded reads."""
    import http.client
    import governance

    if not 0 <= start < limit:
        raise UpdateError("Invalid download offset.")
    deadline = time.monotonic() + (45 if limit == MAX_META else 1800)
    headers = {"User-Agent": "Filer-Windows-Updater", "Accept-Encoding": "identity"}
    if start:
        headers["Range"] = f"bytes={start}-"
    for _ in range(6):
        check_cancel(cancel)
        u = urlsplit(url)
        if (u.scheme != "https" or u.netloc.lower() not in HOSTS
                or not u.path.startswith("/") or u.fragment or len(url) > 8192):
            raise UpdateError("The update was redirected outside GitHub.")
        governance.check("network", address=url)
        conn = http.client.HTTPSConnection(u.hostname, timeout=15)
        try:
            conn.request("GET", u.path + ("?" + u.query if u.query else ""), headers=headers)
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                next_url = response.getheader("Location")
                if not next_url:
                    raise UpdateError("Missing update location.")
                url = urljoin(url, next_url)
                continue
            if response.status == 404:
                raise UpdateError("No published update was found at this repository.")
            if start and response.status in (200, 416):
                raise RestartDownload()
            if response.status != (206 if start else 200):
                raise UpdateError(f"GitHub returned HTTP {response.status}. Try again later.")
            if start and response.getheader("Content-Range") != f"bytes {start}-{limit-1}/{limit}":
                raise UpdateError("The server returned an unexpected download range.")
            length = response.getheader("Content-Length")
            if length is not None and (not length.isdigit() or int(length) > limit - start):
                raise UpdateError("Unexpected update size.")
            total = start
            while True:
                check_cancel(cancel)
                if time.monotonic() > deadline:
                    raise Interrupted("Update timed out. Please try again.")
                block = response.read(min(256 * 1024, limit + 1 - total))
                if not block:
                    if ((length is not None and total - start != int(length))
                            or (limit != MAX_META and total != limit)):
                        raise Interrupted("The download was interrupted.")
                    return
                total += len(block)
                if total > limit:
                    raise UpdateError("The download exceeded the expected size.")
                yield block
        except (OSError, http.client.HTTPException) as e:
            raise Interrupted("Could not reach GitHub. Check your connection and try again.") from e
        finally:
            conn.close()
    raise UpdateError("Too many redirects while checking for updates.")


def check(ch, highest, cancel):
    raw = b"".join(network(ch.url, MAX_META, cancel))
    check_cancel(cancel)
    return check_metadata(raw, ch, highest)


def local_blocks(path, cancel):
    with path.open("rb") as source:
        while True:
            check_cancel(cancel)
            part = source.read(256 * 1024)
            if not part:
                return
            yield part


def store(blocks, output, release, progress, cancel):
    digest = hashlib.sha256()
    written = 0
    prefix = b""
    for block in blocks:
        check_cancel(cancel)
        if written < 2:
            prefix = (prefix + block)[:2]
        written += len(block)
        if written > release.size:
            raise UpdateError("The installer exceeds its signed size.")
        digest.update(block)
        if output is not None:
            output.write(block)
        progress(written * 100 // release.size)
    check_cancel(cancel)
    if prefix != b"MZ" or written != release.size or digest.hexdigest() != release.sha256:
        raise UpdateError("The installer failed verification. Nothing was installed.")


def mark_download(path, source_url):
    # Preserve Windows internet-zone checks for files written by the app.
    if os.name == "nt":
        with open(str(path) + ":Zone.Identifier", "w", encoding="ascii", newline="") as zone:
            zone.write("[ZoneTransfer]\r\nZoneId=3\r\nHostUrl=" + source_url + "\r\n")


def redirected(path):
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def folder_for(release, cache):
    # Scope partial downloads to the exact installer authenticated by the feed.
    if not re.fullmatch(r"[0-9a-f]{64}", release.sha256):
        raise UpdateError("Invalid installer digest.")
    folder = cache / ("filer-" + release.sha256)
    if redirected(cache) or redirected(folder):
        raise UpdateError("Invalid update cache location.")
    return folder


def regular(path):
    return not redirected(path) and path.is_file() and path.stat().st_nlink == 1


def partial_size(release, cache):
    part = folder_for(release, cache) / "download.part"
    if regular(part):
        size = part.stat().st_size
        if 0 < size < release.size:
            return size
    return 0


def cached(release, cache, cancel):
    """Don't trust an executable just because a previous run saved it."""
    target = folder_for(release, cache) / release.filename
    if regular(target):
        try:
            store(local_blocks(target, cancel), None, release, lambda _: None, cancel)
        except UpdateError:
            target.unlink(missing_ok=True)
            return None
        mark_download(target, release.url)
        return target
    return None


def transfer(release, output, start, progress, cancel):
    # Resume only against the signed object. Some hosts ignore Range. In that
    # case truncate and issue a new full request, never append the whole file.
    output.seek(start)
    while True:
        written = start
        progress(start * 100 // release.size)
        try:
            for block in network(release.url, release.size, cancel, start=start):
                check_cancel(cancel)
                written += len(block)
                if written > release.size:
                    raise UpdateError("The installer exceeds its signed size.")
                output.write(block)
                progress(min(99, written * 100 // release.size))
            return
        except RestartDownload:
            if not start:
                raise UpdateError("The download could not be restarted.")
            start = 0
            output.seek(0)
            output.truncate()


def acquire(release, cache, downloads, progress, cancel):
    check_cancel(cancel)
    cache.mkdir(parents=True, exist_ok=True)
    folder = folder_for(release, cache)
    target = folder / release.filename
    part = folder / "download.part"
    saved = cached(release, cache, cancel)
    if saved:
        progress(100)
        return saved
    start = partial_size(release, cache)
    if shutil.disk_usage(cache).free < release.size - start + 8 * 1024**2:
        raise UpdateError("Free up disk space before downloading the update.")
    folder.mkdir(mode=0o700, exist_ok=True)
    if redirected(part) or redirected(target) or (part.exists() and not regular(part)):
        raise UpdateError("Invalid update cache location.")
    try:
        existing = downloads / release.filename if downloads else None
        if not start and part.exists():
            part.unlink()
        with part.open("r+b" if start else "xb") as output:
            copied = False
            if not start and existing and existing.is_file() and not redirected(existing):
                # A stale or damaged installer in Downloads must not block
                # recovery. Do not change the user's file.
                try:
                    if existing.stat().st_size == release.size:
                        store(local_blocks(existing, cancel), output, release,
                              lambda p: progress(min(99, p)), cancel)
                        copied = True
                except (OSError, UpdateError):
                    output.seek(0)
                    output.truncate()
            if not copied:
                transfer(release, output, start, progress, cancel)
            output.flush()
            os.fsync(output.fileno())
        # Re-read the entire file from disk, including bytes from previous runs.
        store(local_blocks(part, cancel), None, release, lambda _: None, cancel)
        mark_download(part, release.url)
        check_cancel(cancel)
        part.replace(target)
        progress(100)
        return target
    except (Interrupted, Paused):
        if not partial_size(release, cache):
            discard(folder)
        raise
    except BaseException:
        discard(folder)
        raise


def discard(folder):
    # Remove only our own temporary downloads, never files in Downloads.
    try:
        if not re.fullmatch(r"filer-(?:[a-z0-9_]{8}|[a-f0-9]{64})", folder.name) or redirected(folder):
            return
        for p in folder.iterdir():
            if re.fullmatch(r"FilerSetup-[0-9.]+\.exe|download\.part", p.name):
                p.unlink(missing_ok=True)
        folder.rmdir()
    except OSError:
        pass


def cleanup(cache, installed_version=None):
    if not cache.is_dir() or redirected(cache):
        return
    for folder in cache.glob("filer-*"):
        try:
            if redirected(folder) or not folder.is_dir():
                continue
            used = installed_version and (folder / f"FilerSetup-{installed_version}.exe").is_file()
            if used or time.time() - folder.stat().st_mtime > 7 * 86400:
                discard(folder)
        except OSError:
            pass


@contextmanager
def locked(path):
    """Deny writes and deletion during final verification and Windows handoff."""
    if os.name != "nt":
        with path.open("rb") as f:
            yield f
        return
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_file = kernel.CreateFileW
    open_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                          wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    open_file.restype = wintypes.HANDLE
    handle = open_file(str(path), 0x80000000, 1, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(wintypes.HANDLE(handle))
        raise
    with os.fdopen(fd, "rb") as f:
        yield f


def launch(release, path, portable, progress, cancel):
    if path.name != release.filename or not path.is_absolute() or path.is_symlink():
        raise UpdateError("Invalid installer location.")
    with locked(path) as stream:
        store(iter(lambda: stream.read(256 * 1024), b""), None, release, progress, cancel)
        check_cancel(cancel)
        if os.name != "nt":
            raise UpdateError("Run the update from the Windows version of Filer.")
        # Normal Windows shell execution with the user's security settings.
        os.startfile(str(path), "open", "/FilerPortable" if portable else "/FilerUpdate",
                     str(path.parent))
