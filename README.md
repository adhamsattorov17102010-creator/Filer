# Filer

<img src="Folio/folio.svg" alt="Green F with a folded page corner on a black square" width="92" height="92">

Filer is a free PDF reader and editor for [Android](Android/) and [Windows](#windows). Both apps work offline and have separate updates.

## Touch and motion

[Android 1.5.0](https://github.com/adhamsattorov17102010-creator/Filer/releases/tag/android-v1.5.0) and [Windows 6.3.0](https://github.com/adhamsattorov17102010-creator/Filer/releases/tag/v6.3.0) add feedback as soon as you press a button or card. Pull a list beyond an edge and release it to see the content settle. Catch a moving list, hold it to stop, or flick in either direction. The Hand tool supports momentum in a zoomed document. Ink, selections, redactions and annotations stay where you put them.

| Platform | How to reduce motion |
| --- | --- |
| Android | Open **Home → ⋮ → Reduce motion**. |
| Windows | Choose **Appearance and settings → Reduce motion → Save settings**. |

Filer follows each system’s animation preference. Enabling the extra setting in Filer keeps the color feedback and direct dragging, with no added press scaling, edge stretch or momentum. Native scrollbars, trackpad gestures and system dialogs can behave differently.

## Android

[Get Filer for Android](Android/#try-it) for Android 8 or newer. Install the signed APK over your previous version to keep your preferences. Starting with 1.1.0, you can check for new versions from **Home → ⋮ → Updates**. Android releases use the `android-v` tag prefix and appear under pre-releases so the Windows updater can keep using the latest release.

## Windows

Filer for Windows works with local documents. Read two files side by side, annotate pages, fill forms, run offline OCR and rearrange pages. The desktop app uses Python, Qt for Python, MuPDF and a native Windows launcher.

The [user guide](Folio/README.txt) covers tools, supported formats and limitations. The source directory and several Windows profile identifiers retain the earlier name Folio so upgrades can find existing settings and recovery data.

### Updates

[Windows 6.3.0 manual upgrade](https://github.com/adhamsattorov17102010-creator/Filer/releases/tag/v6.3.0) for Windows 10 or 11 x64. Save your work and close Filer. Run the installer over the standard installation to keep your settings. Windows may display an unknown-publisher warning because this build has no Authenticode signature.

The 6.2.1 maintenance release fixed gaps in multi-range and reverse printing, protected extraction destinations against concurrent changes and preserved jumps between selected pages. The signed in-app feed still points to [Windows 6.2.0](https://github.com/adhamsattorov17102010-creator/Filer/releases/tag/v6.2.0). The public verification key is unchanged. GitHub lists manual Windows upgrades and Android updates under pre-releases to keep the signed feed separate.

For releases on the signed feed, choose the file named `FilerSetup-<version>.exe`. Setup can upgrade the standard Folio installation in place. The first Filer package has no Windows publisher signature.

The first update-enabled copy must be installed manually. After that, open **Help → Check for updates** to check immediately, change the daily check setting, or review a new version. An update requires approval before download and again before opening Windows Setup. Save edits and allow active jobs to finish first.

Choose **Run in background** to keep reading, or **Pause** to save progress. Open the update window again to resume, review the release notes or install. After a disconnection, Filer requests just the remaining bytes if the server supports it. Filer rechecks the complete file even if part of it came from a previous session. **Install and restart** reuses the registered installation and preview preference. Portable copies use the folder picker.

Each enabled build contains its public update key and GitHub repository. The updater retrieves a signed release description, checks the product, repository and version, and verifies the installer size and SHA-256 digest before launch. The release description cannot supply an arbitrary download URL. The app can reuse the exact installer in Downloads. Ordinary Windows security checks still apply. Microsoft Authenticode and the Filer update signature are independent.

A development build with no public update key makes no automatic requests. The app has no GitHub access token and sends no document data during update checks.

### Development

Use CPython 3.12 in an isolated environment. Run commands from the repository root. Install the Python dependencies and run the updater tests with the following commands.

```sh
python -m pip install -r requirements.txt
python -B test_updates.py
python -B test_maintenance.py
python -B test_motion.py
```

The tests use simulated network responses, temporary settings and ephemeral keys. They never run an installer. The Windows shell, physical scanning, OS prompts and installation still need testing on Windows.

### Windows build inputs

The public source excludes third-party Windows binaries, downloaded OCR data, generated installers, credentials and user documents. For a local build, collect these inputs in a directory outside the checkout.

- [CPython 3.12.10 Windows x64 embeddable package](https://www.python.org/downloads/release/python-31210/).
- Windows x64 wheels for the versions in [requirements.txt](requirements.txt).
- The four [Tesseract fast models](https://github.com/tesseract-ocr/tessdata_fast) named eng, rus, uzb and uzb_cyrl with the traineddata extension.
- The x64 Microsoft Visual C++ runtime files from the approved redistributable set. Review their redistribution terms before publishing.

Use the following commands to collect the wheels and restore the approved inputs. The restore command accepts multiple local folders, wheel files and archives. It also accepts a complete unpacked development runtime. It checks the [file inventory](tools/windows-inputs.sha256) and stops on missing or different files. Review upstream changes before updating any expected hashes.

```sh
python -m pip download --only-binary=:all: --no-deps --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 -r requirements.txt --dest ../vendor
python -B tools/restore_windows.py ../vendor
python -B Folio/source/installer.py --stage-only ../filer-check
```

Install NSIS 3 and the ziglang 0.14.1 Python package to compile the Windows components. The staging check omits the native launcher, scanner and preview handler. For a local development installer without update checks, run the following command with a new output path.

```sh
python -B Folio/source/installer.py --unsigned-test --output ../FilerTestSetup.exe
```

To reproduce the manual Windows package from the restored inputs, run `python -B build_manual.py ../FilerSetup-6.3.0.exe` from the repository root. This keeps the public verification key and creates no signed update manifest. The package requires a manual install.

## Maintainer release process

The official channel already has a pinned public key. Use the original signing key for future versions. For a new fork, generate a passphrase-protected update key once on a trusted release machine. Keep a secure backup outside this repository. The same private key must sign each later release for existing clients to recognize it. Never upload it to GitHub or include it in a package.

```sh
python -B Folio/source/release.py --init-key --key ../filer-release.pem
```

Choose a higher three-part version number and a new output directory. The release script defaults to this repository. If you maintain a fork, pass your own repository with `--repo owner/name`. The notes file contains plain text. For Windows publisher signing, configure the signing provider as described in the [build guide](Folio/README.txt).

```sh
python -B Folio/source/release.py --version 6.2.0 --key ../filer-release.pem --notes ../release-notes.txt --signed --out ../release-6.2.0
```

Use `--without-authenticode` only for a deliberately unsigned Windows build. Filer's release signature remains required. Compare the printed public key to the previous release. Test the result on Windows before distribution.

Create a draft GitHub release from the reviewed commit using a tag that exactly matches the version, such as `v6.2.0`. Attach both `Filer-update.json` and `FilerSetup-6.2.0.exe` from that output directory. Publish both together as the latest stable release when ready. Replacing either asset independently can invalidate the update. The build scripts never upload files automatically.

## License

Filer application code is available under [AGPL-3.0-or-later](LICENSE). Third-party components retain their licenses. See the [credits and source locations](Folio/README.txt).
