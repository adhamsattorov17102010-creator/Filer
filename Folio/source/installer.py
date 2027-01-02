# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stage Filer from the existing Folio source tree. Only a build invokes NSIS."""
import argparse
import importlib.util
import os
from pathlib import Path
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

SITE = Path("runtime/Lib/site-packages")
ARCHIVE = Path("runtime/folio-libs.zip")
# Only pure Python libraries with no dependency on absolute resource paths.
# Extensions, Office templates, certificates and all license notices stay loose.
PURE = frozenset("""
    tzdata openpyxl et_xmlfile xlsxwriter pypdf asn1crypto oscrypto
    markdown_it mdurl idna urllib3 requests uritools tzlocal segno
""".split())
RETIRED = {"numpy", "numpy.libs", "numpy-2.2.6.dist-info"}
NATIVE = ("Filer.exe", "FilerPreview.dll", "FilerScan.exe")
LEGACY = ("Folio.exe", "FolioPreview.dll", "FolioScan.exe")
RENAMED = {"Folio._pth": "Filer._pth", "FolioCLI.cmd": "FilerCLI.cmd"}
STARTUP = """
    desktop motion sessions folio governance saveguard lifeline studio workspace reading
    author services formats tasks editing jobs vocabulary words formsplus scanplus
    manuscript flows assemble teamrecord inspectpdf review press connected feedback
    pagework
""".split()
PRIVATE = {"UserData", ".git", "__pycache__", ".pytest_cache", ".ruff_cache",
           "portable.flag", "InstallFolio.exe", "Uninstall.exe", "FolioSetup.exe",
           "FilerSetup.exe", "InstallFiler.exe", "policy.json", "update-channel.json"}
SIGN_KEYS = ("FOLIO_SIGNTOOL", "FOLIO_SIGN_CERT", "FOLIO_TIMESTAMP_URL")


def sign_options(env):
    tool, cert, url = [env.get(key, "").strip() for key in SIGN_KEYS]
    if not re.fullmatch(r"[0-9a-fA-F]{40}", cert):
        raise ValueError("Select a code signing identity in the Windows Personal store.")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Set a valid HTTPS RFC 3161 timestamp service.")
    binary = Path(tool)
    if not binary.is_absolute() or binary.name.lower() != "signtool.exe" or not binary.is_file():
        raise ValueError("Set FOLIO_SIGNTOOL to the full Windows SDK SignTool path.")
    return str(binary), cert, url


def sign(path):
    # The private key stays with the publisher's Windows certificate provider.
    # /sha1 selects its certificate by thumbprint. Both digests use SHA-256.
    tool, cert, url = sign_options(os.environ)
    path = str(path.resolve(strict=True))
    subprocess.run([tool, "sign", "/sha1", cert, "/fd", "SHA256", "/tr", url,
                    "/td", "SHA256", "/d", "Filer", path], check=True)
    subprocess.run([tool, "verify", "/pa", "/all", "/tw", "/v", path], check=True)


def removal_script(dest, paths):
    # Old versions used loose dependency files. Never remove entire folders
    # recursively or match arbitrary files left by a user.
    with dest.open("w", encoding="utf8") as out:
        for path, directory in sorted(paths, key=lambda pair: (-len(pair[0].parts), pair[0].as_posix())):
            rel = path.as_posix().replace("/", "\\").replace("$", "$$")
            if any(c in rel for c in '"*?\r\n') or ".." in path.parts or path.is_absolute():
                raise ValueError(f"Invalid setup path {rel!r}.")
            out.write(('RMDir' if directory else 'Delete') + ' "$INSTDIR\\' + rel + '"\n')


def archive_libs(app, original):
    libs = app / ARCHIVE
    if libs.exists():
        if any((original / SITE / name).exists() for name in PURE):
            raise ValueError("Mixed loose and packed dependency sets.")
        with ZipFile(libs) as z:
            if z.testzip() or not all(f"{k}/__init__.py" in z.namelist() for k in PURE):
                raise ValueError("Incomplete runtime archive.")
        return
    with ZipFile(libs, "w") as z:
        for package in sorted(PURE):
            root = original / SITE / package
            if not (root / "__init__.py").is_file():
                raise ValueError(f"Missing dependency {package}")
            for p in sorted(root.rglob("*")):
                rel = p.relative_to(original / SITE)
                if PRIVATE.intersection(rel.parts) or p.suffix in (".pyc", ".pyo") or p.is_dir():
                    continue
                if p.suffix.lower() in (".pyd", ".exe", ".dll", ".so"):
                    raise ValueError(f"Native dependency must remain loose: {rel}")
                # Fixed entry dates make the archive reproducible across hosts.
                entry = ZipInfo(rel.as_posix())
                entry.external_attr = 0o100644 << 16
                z.writestr(entry, p.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=7)
    with ZipFile(libs) as z:
        if z.testzip():
            raise ValueError("Runtime archive did not pass verification.")
        for entry in z.namelist():
            if z.read(entry) != (original / SITE / entry).read_bytes():
                raise ValueError(f"Dependency changed during packaging: {entry}")


def prepare_startup(app):
    # Never copy caches from the build machine. Keep readable sources and
    # regenerate only these hot imports for the exact bundled bytecode format.
    with ZipFile(app / "runtime/python312.zip") as runtime:
        magic = runtime.read("os.pyc")[:4]
    if sys.version_info[:2] != (3, 12) or magic != importlib.util.MAGIC_NUMBER:
        raise RuntimeError("Stage Filer with CPython 3.12 matching the embedded runtime.")
    for name in STARTUP:
        src = app / (name + ".py")
        cache = Path(py_compile.compile(
            str(src), dfile="Filer/" + src.name, doraise=True, optimize=0,
            cfile=str(src.parent / "__pycache__" / f"{name}.cpython-312.pyc"),
            invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH,
        ))
        expected = magic + b"\x03\x00\x00\x00" + importlib.util.source_hash(src.read_bytes())
        if cache.read_bytes()[:16] != expected:
            raise RuntimeError(f"Invalid compiled module: {name}")


def native_files(app):
    """Rebuild from the current artwork and source, never rebrand a stale binary."""
    app = app.resolve()
    if (app / "folio.ico").read_bytes() != (app / "source/folio.ico").read_bytes():
        raise ValueError("Window and launcher icons differ.")
    specs = {
        NATIVE[0]: ("cc", "-municode", "-Wl,--subsystem,windows", "source/launcher.c",
                    "source/launcher.rc", "-luser32", "-lshell32", "-lole32", "-luuid"),
        NATIVE[1]: ("c++", "-shared", "-U_WIN32_WINNT", "-D_WIN32_WINNT=0x0a00",
                    "-fno-rtti", "-fno-exceptions", "-nostdlib++", "source/preview.cpp",
                    "-lole32", "-luuid", "-lgdi32", "-luser32"),
        NATIVE[2]: ("cc", "source/scan.c", "-lole32", "-loleaut32", "-luuid"),
    }
    with tempfile.TemporaryDirectory(dir=app.parent, prefix="filer-native-") as temp:
        for name, (driver, *flags) in specs.items():
            subprocess.run([sys.executable, "-B", "-m", "ziglang", driver, "-target",
                            "x86_64-windows-gnu", "-Os", "-s", *flags, "-o",
                            str(Path(temp) / name)], cwd=app, check=True)
        for name in specs:
            (Path(temp) / name).replace(app / name)


def set_channel(app, channel):
    # Private signing material is never supplied to staging.
    import json
    import updatefeed
    source_version = updatefeed.SOURCE_VERSION
    release = channel.installed
    (app / "update-channel.json").write_text(json.dumps(vars(channel)), encoding="ascii")
    for filename in ("source/launcher.rc", "source/setup.nsi", "README.txt"):
        p = app / filename
        value = p.read_bytes().decode("utf-8")
        value = re.sub(r"(?m)((?:FILE|PRODUCT)VERSION )\d+,\d+,\d+,0",
                       lambda m: m[1] + release.replace(".", ",") + ",0", value)
        template = re.escape(source_version)
        value = re.sub(r"(?<![.\d])" + template + r"(?!\d)", release, value)
        p.write_bytes(value.encode("utf-8"))


def stage(original, work, *, native=False, channel=None):
    original = original.resolve()
    work = work.resolve()
    if work.is_relative_to(original):
        raise ValueError("The staging area must be outside the source tree.")
    app = work / "Folio"
    app.mkdir(parents=True, exist_ok=False)
    retired = []
    for p in original.rglob("*"):
        rel = p.relative_to(original)
        if PRIVATE.intersection(rel.parts) or p.suffix.lower() in (".pyc", ".pyo"):
            continue
        if p.is_symlink() or (p.suffix.lower() in (".pfx", ".p12", ".key", ".pem")
                              and rel != SITE / "certifi/cacert.pem"):
            raise ValueError(f"Unexpected local or private asset: {rel}")
        if rel.as_posix() in (*NATIVE, *LEGACY, "preview.lib", "FilerPreview.lib"):
            continue
        if rel.is_relative_to(SITE) and rel != SITE:
            component = rel.relative_to(SITE).parts[0]
            if component in PURE or component in RETIRED:
                retired.append((rel, p.is_dir()))
                continue
        if p.is_file():
            dest = app / RENAMED.get(rel.as_posix(), rel)
            if dest.exists():
                raise ValueError(f"Duplicate staged asset: {rel}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)
    archive_libs(app, original)
    prepare_startup(app)
    for name, entry in (("Filer._pth", ARCHIVE.as_posix()),
                        ("runtime/python312._pth", ARCHIVE.name)):
        f = app / name
        lines = f.read_text().splitlines()
        if entry not in lines:
            lines.insert(lines.index(entry.replace(ARCHIVE.name, "Lib/site-packages")), entry)
            f.write_text("\n".join(lines) + "\n", encoding="utf8")
    if channel:
        set_channel(app, channel)
    if native:
        native_files(app)
    current = [(p.relative_to(app), p.is_dir()) for p in app.rglob("*")]
    removal_script(work / "remove.nsh", current)
    removal_script(work / "retired.nsh", retired)
    size = sum((app / path).stat().st_size for path, isdir in current if not isdir)
    header = f"!define FOLIO_SIZE_MB {(size + 999999) // 1000000}\n".encode("ascii")
    (work / "build.nsi").write_bytes(header + (app / "source/setup.nsi").read_bytes())
    print("Staged", sum(1 for _, isdir in current if not isdir), "files,", size, "bytes.")
    if not native:
        print("Preflight only. The three Windows components are compiled at build time.")
    return app


def build(work, *, signed, compiler, output, channel=None):
    if output.exists():
        raise FileExistsError("Choose a new output path to preserve the earlier setup file.")
    env = os.environ.copy()
    if signed:
        if os.name != "nt":
            raise OSError("Run signed release builds on a Windows signing host.")
        sign_options(env)
    app = stage(Path("Folio"), work, native=True, channel=channel)
    args = [compiler, "-V3"]
    if signed:
        for name in NATIVE:
            sign(app / name)
        env["FOLIO_SIGN_PYTHON"] = sys.executable
        # NSIS invokes this after creating the uninstaller and before embedding it.
        (work / "sign-folio.cmd").write_text(
            '@"%FOLIO_SIGN_PYTHON%" -I -B "Folio\\source\\installer.py" --sign-one "%~1"\n'
            '@exit /b %errorlevel%\n', encoding="ascii")
        args.append("-DFOLIO_SIGNED")
    else:
        print("Unsigned development build. No publisher verification.")
    subprocess.run([*args, "build.nsi"], cwd=work, env=env, check=True)
    package = work / "FilerSetup.exe"
    if signed:
        sign(package)
    with package.open("rb") as src, output.open("xb") as dst:
        shutil.copyfileobj(src, dst, 1024 * 1024)
    print("Verified signed release." if signed else "Unsigned development setup.", output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stage-only", type=Path, metavar="DIR")
    mode.add_argument("--native-only", action="store_true")
    mode.add_argument("--signed", action="store_true")
    mode.add_argument("--unsigned-test", action="store_true")
    mode.add_argument("--sign-one", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--output", type=Path, default=Path("FilerSetup.exe"))
    args = parser.parse_args()
    if args.sign_one is not None:
        sign(args.sign_one)
        return
    if args.native_only:
        native_files(Path(__file__).resolve().parent.parent)
        return
    if args.stage_only is not None:
        stage(Path("Folio"), args.stage_only)
        return
    compiler = shutil.which("makensis")
    if not compiler:
        parser.error("NSIS 3 is required.")
    if args.stage:
        build(args.stage, signed=args.signed, compiler=compiler, output=args.output)
    else:
        with tempfile.TemporaryDirectory(prefix="folio-setup-") as tmp:
            build(Path(tmp), signed=args.signed, compiler=compiler, output=args.output)


if __name__ == "__main__":
    main()
