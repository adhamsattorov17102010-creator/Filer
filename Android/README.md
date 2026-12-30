# Filer for Android

Filer is a native PDF reader and editor for Android 8.0 and later. This first Android preview runs offline and uses the Android document picker. No account, subscriptions or ads. The Windows application has its own release track.

## Try it

Install **Filer.apk** from the [Android preview](https://github.com/adhamsattorov17102010-creator/Filer/releases/tag/android-v1.0.0). Tap **Try a sample PDF** on the first screen to experiment with a two-page document. You can open the tour again from the home menu.

- Swipe at page fit to turn pages. Pinch or double-tap to zoom. Tap once in Read mode to hide the controls.
- Tap the filename to switch between up to six open documents. Recent files remember their page where Android grants continuing access.
- Scroll the tool strip sideways for photos, boxes, lines and the eraser. Tap **Text** and touch the page to start typing. Use **Move** to reposition a mark, or tap it to adjust its size.
- Open the grid to reorder, rotate, copy, insert, delete or extract pages. Hold a thumbnail to drag it. The grid menu accepts ranges such as `1-3,5,8-9`.
- Create a blank page, convert photos to a PDF or combine several PDFs. Search and copy selectable page text. Share, print or export a page as PNG.

## What to keep in mind

Use **Save a copy** to keep your work. Check the copy before discarding the original. Edit history lives in the current session. Closing a PDF prompts you to save unsaved work. Android can reclaim background processes without that prompt. Marks become page content in the saved PDF. Editing existing PDF paragraphs, OCR, certificate signing, redaction, interactive form creation and automatic app updates are outside this preview. Handwritten marks are visual signatures. A box over text does not remove the text. Keep original signed documents, forms, bookmarks and attachments, especially when reorganizing pages. Password-protected PDFs open read-only on supported Android 15+ devices.

Documents use private working copies. Sharing creates a temporary PDF and grants read access to the chosen recipient. Files selected through a cloud provider may require that provider's connection. The menu opens GitHub in an external browser for manual downloads.

## Build

Use Linux, Bash, JDK 21, curl, zip, unzip, sha256sum, Android SDK platform 35 and Build Tools 35.0.0. Set `ANDROID_HOME` to the SDK directory and run the commands in this folder.

- `bash build.sh` builds `out/Filer-unsigned.apk`. The script verifies checksums for PdfBox-Android and the Bouncy Castle libraries.
- For a signed build, set `FILER_KEYSTORE` and `FILER_PASSWORD_FILE` to absolute paths outside this repository, using your own PKCS12 keystore with alias `filer` and matching store and key passwords. Run `bash build.sh` to produce `out/Filer.apk`. Each Android installation expects future updates signed by the same key.
- After building, run `bash check.sh` for the JUnit and Robolectric suite. The first run downloads the Android 15 test runtime and dependencies pinned in `checks.lock`. Test output, screenshots and sample exports are under `out/check`. Tests use the Java rendering fallback and simulated document providers. A hardware pass is still required for Android's system renderer, file providers, on-screen keyboard, password handling, sharing and printing.

Source is licensed under AGPL-3.0-or-later. See [NOTICE.txt](NOTICE.txt) for the license and third-party notices.
