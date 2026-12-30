# Filer for Android

Filer is a native PDF reader and editor for Android 8.0 and later. Document tools and OCR run offline. The optional updater checks GitHub. No account, subscriptions or ads. The Windows application has its own release track.

## Try it

Install **Filer.apk** from the [1.1.0 Android release](https://github.com/adhamsattorov17102010-creator/Filer/releases/tag/android-v1.1.0). Install over 1.0.0 to keep preferences and recent files. Tap **Try a sample PDF** on the first screen to experiment with a two-page document. You can open the tour again from the home menu.

- Swipe at page fit to turn pages. Pinch or double-tap to zoom. Tap once in Read mode to hide the controls.
- Tap the filename to switch between up to six open documents. Recent files remember their page where Android grants continuing access.
- Scroll the tool strip sideways for photos, boxes, lines and the eraser. Tap **Text** and touch the page to start typing. Use **Move** to reposition a mark, or tap it to adjust its size.
- Open the grid to reorder, rotate, copy, insert, delete or extract pages. Hold a thumbnail to drag it. The grid menu accepts ranges such as `1-3,5,8-9`.
- Create a blank page, convert photos to a PDF or combine several PDFs. Search and copy selectable page text. Share, print or export a page as PNG.

## Tools in 1.1.0

Tap **Tools** at the lower left of the reader.

- **Scan & OCR** recognizes English and Latin-script Uzbek. Start with **Scan** on Home for a camera capture, **Photos** for existing images or open a PDF. Pick up to 60 pages in one batch. The result includes a confidence estimate. Review the words, copy them, or tap **Add layer** and save a searchable copy. Filer skips words that overlap selectable text. Recognition accuracy depends on the document. Use upright, clear pages.
- **Edit existing text** lists supported horizontal lines and paragraphs. Filer removes the selected PDF text operations and places new black sans serif text in the available space. Check line breaks, sizing and spacing. Scans, paths, text inside drawing objects and some complex layouts cannot be replaced this way. Use **Text** to revise a replacement before saving.
- **Forms** creates editable text fields and checkboxes. Drag to draw and use **Move** to set an initial value. Save and reopen a copy to use **Fill an existing form**. This handles ordinary AcroForm text and checkbox fields. XFA and password fields are excluded.
- **Redact** covers the selected region and rebuilds every exported page as a flattened image. The exported copy has no original document metadata, text layers, live fields or embedded attachments. The original document and undo history still exist. Review every exported page before sharing. Ordinary drawing, highlighting and text editing do not redact information.
- **Sign with certificate** uses an RSA or EC identity selected through Android. Filer verifies the detached signature on the exported copy. Certificate trust depends on the recipient's trust settings. The handwritten **Sign** tool remains available. Keep original signed files. Editing or reorganizing a signed document can invalidate signatures.
- The Home menu contains **Updates**. Check manually or opt in to daily checks at startup. Android-specific release tags use the format `android-v1.1.0`. Filer checks the release digest, Android package, version and signing certificate before handing the file to the Android installer. A user action is required to download and install an update. 1.0.0 users need to install this update manually.

## Saving and privacy

Use **Save a copy** to keep your work. Check the copy before discarding the original. History is session-only. Closing an edited PDF prompts you to save changes, but Android can reclaim background processes without that prompt. Annotations become page content on export. Keep original forms, bookmarks and attachments, especially when reorganizing pages. Protected PDFs open read-only on supported Android 15+ devices.

Files stay on the device unless you select a cloud provider, printing or sharing. See [Privacy](PRIVACY.md) for the camera, working files and the optional update connection.

## Build

Use Linux, Bash, JDK 21, curl, zip, unzip, sha256sum, Android SDK platform 36 and Build Tools 35.0.0. Set `ANDROID_HOME` to the SDK directory and run the commands in this folder.

- `bash build.sh` builds `out/Filer-unsigned.apk`. The script verifies checksums for PdfBox-Android, Bouncy Castle, Tesseract4Android and the bundled OCR models. The universal package includes ARM64, ARMv7, x86 and x86-64 libraries.
- For a signed build, set `FILER_KEYSTORE` and `FILER_PASSWORD_FILE` to absolute paths outside this repository, using your own PKCS12 keystore with alias `filer` and matching store and key passwords. Run `bash build.sh` to produce `out/Filer.apk`. Each Android installation expects future updates signed by the same key.
- After building, run `bash check.sh` for the JUnit and Robolectric suite. The first run downloads the Android 15 test runtime and dependencies pinned in `checks.lock`. Test output, screenshots and sample exports are under `out/check`. The tests use the Java rendering fallback and simulated providers. The test certificate is generated in memory. Test native rendering, local OCR, cameras, certificates, file providers, sharing, printing and update prompts on Android hardware before relying on the app for important documents.

Source is licensed under AGPL-3.0-or-later. See [NOTICE.txt](NOTICE.txt) for the license and third-party notices.
