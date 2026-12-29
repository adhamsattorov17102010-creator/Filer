# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prepare a GitHub release locally. Publishing is a separate, deliberate step."""
import argparse
import getpass
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import installer
import updatefeed as feed

RELEASE_REPOSITORY = "adhamsattorov17102010-creator/Filer"
# Public verification key embedded in the first installed Filer release.
RELEASE_PUBLIC_KEY = "o3GUGvDJ5lMxWF6GbZ/YVe+JpfO+zOb/wAy3LZCWPlI="


def release_channel(key, repository, version):
    public_key = feed.b64(key.public_key().public_bytes_raw())
    if (repository.casefold() == RELEASE_REPOSITORY.casefold()
            and (repository != RELEASE_REPOSITORY or public_key != RELEASE_PUBLIC_KEY)):
        raise ValueError("This repository requires its original release key and exact name.")
    return feed.Channel(repository, public_key, version)


def external_key(name):
    path = Path(name).expanduser().resolve()
    if path.is_relative_to(ROOT):
        raise ValueError("Keep the private update key outside this working tree.")
    return path


def init_key(name):
    path = external_key(name)
    if path.exists():
        raise FileExistsError("Refusing to replace a signing key.")
    password = getpass.getpass("New update key passphrase: ").encode()
    if len(password) < 12 or password != getpass.getpass("Repeat passphrase: ").encode():
        raise ValueError("Use a matching passphrase of 12 or more characters.")
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.BestAvailableEncryption(password))
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(raw)
    print("Public key:", feed.b64(key.public_key().public_bytes_raw()))


def make_metadata(key, channel, package, notes):
    digest = hashlib.sha256()
    with package.open("rb") as stream:
        if stream.read(2) != b"MZ":
            raise ValueError("Expected a Windows installer.")
        stream.seek(0)
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    info = dict(product=feed.PRODUCT, repository=channel.repository, version=channel.installed,
                notes=notes, size=package.stat().st_size, sha256=digest.hexdigest())
    raw = feed.canonical(dict(release=info, signature=feed.b64(key.sign(feed.canonical(info)))))
    # The same parser and pinned key as the installed client must accept the metadata.
    if feed.check_metadata(raw, channel) is not None:
        raise ValueError("Release metadata is inconsistent.")
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--init-key", action="store_true")
    modes.add_argument("--signed", action="store_true", help="Also use Windows Authenticode.")
    modes.add_argument("--without-authenticode", action="store_true")
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--repo", default=RELEASE_REPOSITORY,
                        help="GitHub owner/repository for this build's signed updates")
    parser.add_argument("--version")
    parser.add_argument("--notes", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.init_key:
        return init_key(args.key)
    if not all((args.repo, args.version, args.notes, args.out)):
        parser.error("Specify --version, --notes and a new --out directory.")
    if Path.cwd().resolve() != ROOT:
        parser.error("Run from the repository root.")
    feed.validate_repo(args.repo)
    feed.version(args.version)
    output = args.out.resolve()
    if output.exists() or output.is_relative_to(HERE.parent):
        parser.error("Use a new output directory outside the application.")
    notes = args.notes.read_text(encoding="utf8").strip()
    if not notes or len(notes) > 3000:
        parser.error("Give the release 1–3000 characters of plain text notes.")
    compiler = shutil.which("makensis")
    if not compiler:
        parser.error("NSIS 3 is required.")
    encoded = external_key(args.key).read_bytes()
    key = serialization.load_pem_private_key(encoded, getpass.getpass("Update key passphrase: ").encode())
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Select the original Filer update key.")
    channel = release_channel(key, args.repo, args.version)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        tmp = Path(folder)
        assets = tmp / "assets"
        assets.mkdir()
        setup = assets / f"FilerSetup-{args.version}.exe"
        installer.build(tmp / "stage", signed=args.signed, compiler=compiler,
                        output=setup, channel=channel)
        (assets / feed.MANIFEST).write_bytes(make_metadata(key, channel, setup, notes))
        assets.rename(output)
    print("Prepared", args.repo, "v" + args.version, "in", output)
    print("Update verification key:", channel.key)
    print("Publish both files together after review. No upload was performed.")


if __name__ == "__main__":
    main()
