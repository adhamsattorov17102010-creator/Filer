# Filer for Android

Filer is a native PDF reader and editor for Android 8.0 and later. Document tools and OCR run offline. The optional updater checks GitHub. No account, subscriptions or ads. The Windows application has its own release track.

## Try it

If you have Filer 1.1 through 1.4.1, save your work and choose **Home → ⋮ → Updates → Check for updates**. You can also get **Filer.apk** from the [1.5.0 Android release](https://github.com/adhamsattorov17102010-creator/Filer/releases/tag/android-v1.5.0). Install over your existing app to keep preferences and recent files. Tap **Try a sample PDF** on the first screen to experiment with a two-page document. You can open the tour again from the home menu.

- Swipe at page fit to turn pages. Pinch or double-tap to zoom. Tap once in Read mode to hide the controls.
- Tap the filename to switch between up to six open documents. Recent files remember their page where Android grants continuing access.
- Scroll the tool strip sideways for photos, boxes, lines and the eraser. Tap **Text** and touch the page to start typing. Use **Move** to reposition a mark, or tap it to adjust its size.
- Open the grid to reorder, rotate, copy, insert, delete or extract pages. Hold a thumbnail to drag it. The grid menu accepts ranges such as `1-3,5,8-9`.
- Create a blank page, convert photos to a PDF or combine several PDFs. Search and copy selectable page text. Share, print or export a page as PNG.

## Touch update 1.5.0

- Press a button or card to see it respond right away. Sliding your finger to scroll cancels the tap.
- Pull past the first or last item on Home, in the page grid or in reading lists. Let go to see the edge settle. The horizontal tool strip works the same way.
- Touch a moving list to catch it. Hold to stop or flick in either direction. A zoomed page can coast in Read mode. A second touch stops the zoom spring so you can pinch or pan. Split view also supports catching a moving divider.
- Android’s disabled-animation setting takes priority. **Home → ⋮ → Reduce motion** can reduce movement in Filer alone. You still get immediate color feedback and direct scrolling. The setting survives a restart.
- Drawing, placing form fields, redacting and moving annotations finish at the finger position. Long-press a thumbnail to reorder it as before.

## Maintenance update 1.4.1

- Save a copy reads the PDF back from the chosen provider before clearing a draft or closing the tab. If Filer cannot verify the bytes, keep your tab open and save to another folder. Editing the tab while the picker is open keeps later changes marked as unsaved.
- Saving over a source document through a second Android picker path is blocked when both paths use the same provider and document ID.
- Rearranging pages keeps internal jumps to the included pages. Extraction removes links to excluded pages and fixes annotation references. Copies of ordinary text and checkbox fields can be edited independently after reopening. Keep the source and review complex forms after changing the page order.
- Page ranges handle pasted nonbreaking spaces, common dash variants, semicolons and full-width commas.

## Added in 1.4.0

### Read and study

- Choose **Tools → Search open PDFs** to find a phrase across open tabs. Filter the results by filename, page or text, then tap a match to jump to it. Protected documents and pages with pending redactions are skipped. Image scans need a text layer first.
- In **Scroll → Pages**, open reading settings and turn on **Trim white margins** to enlarge the printed area. The adjustment applies only to the preview. Turn it off to see faint edges or tap the page to see the full original in the editor.
- Select a passage and choose **Make a study card** to use the text as an answer, then write a question. You can also write both sides in **Tools → Study cards**. Use **Practice** to quiz yourself, repeat difficult cards or return to the source page. **Save a copy** keeps the cards as ordinary PDF notes. Anyone with the saved PDF can read their answers.
- Choose **Study cards → Export practice PDF** to create a fresh worksheet you can print or open on Windows. Choose **Questions only** for a worksheet without answers. The other option puts the key on separate pages in the same file.

### Check a scan

In **Tools → Scan & OCR**, recognize a page and tap **Review words**. Filer shows uncertain words first. Search for a term or tap a word to compare it with the scanned image. Check or correct the word, return to the results and tap **Add layer**. This updates the searchable text and keeps the scanned picture intact. Use **Save a copy** to keep the layer.

### Recover interrupted edits

Choose **Home → ⋮ → Draft recovery → Automatic recovery** to opt in. Filer starts a local draft after a short pause in editing or when leaving the app. Use **Review local drafts** to reopen a draft, check it and save a PDF copy. Recovery restores editable work including page order, notes, images and OCR. Undo history stays in the original session.

Recovery is off by default. Drafts contain the original files, including removed pages. Protected PDFs and documents with pending redactions are excluded. A successful full save or discarding the tab clears its draft. Turning recovery off stops new drafts. Use **Review local drafts** to delete existing ones. Drafts are limited to 96 MiB each and 256 MiB in total. Filer checks for drafts older than seven days on startup. Keep saving important work as recent edits can be lost before a write finishes.

## Added in 1.3.0

### Reading on a phone

- Tap **Scroll** on the toolbar or choose **Tools → Reading view**. **Pages** scrolls vertically through the original layouts. Tap any page to return to the editor there. Use the page number or slider to jump through longer documents.
- Choose **Text** for a selectable single column. The settings icon opens a live preview with adjustable text size, spacing, serif type, white, sepia and night colors. **Keep screen on** applies only to Reading view. Use the speaker to read the current page aloud with a local voice.
- Text mode uses the PDF text layer or OCR. A scan without text needs **Scan & OCR** first. Equations, figures, multi-column text and tables can lose structure. Switch to **Pages** to check the original. Protected documents have only the original layout. Text extraction is disabled for pages with pending redactions.
- Choose **Contents** to search a PDF's linked chapter outline. In the editor, use **Read** and tap an internal page link. Android Back returns to the previous page. Web addresses and executable actions are ignored. On duplicated pages a link goes to the first remaining copy. Local bookmarks still live in **Tools → Bookmarks**.

### Review and navigation

- Choose **Tools → Comments → Add a note**, then tap the page. You can also scroll the toolbar to **Note**. Use **Move**, **Erase** or Undo on new notes before saving. **Save a copy** writes standard PDF sticky notes. Open the saved copy and tap a marker in Read mode to review it. You can revise the text of unlocked Filer notes. Comments from other editors are shown for reading when supported.
- **Tools → Comments** filters by note text or author and opens the relevant page. **Export a copy → Comment summary** saves visible comment text and page numbers in a UTF-8 text file for ranges like `1-3,5`. Ink and highlighter strokes without written comments do not appear in the summary. Summary export is disabled during redaction. Image-only copies cannot preserve editable comments.
- **Tools → Customize toolbar** brings selected tools to the front after Read. Reset restores the default order. From Home, the magnifier next to Recent searches open tabs, pinned PDFs and recent files without scanning device storage.
- Rendering uses a bounded cache. The page count is limited to 5,000 per document. Large outlines or comment lists may show partial results, and malformed or hidden items can be skipped. Always review a copy before sending it.

## Added in 1.2.0

- **Split view** opens another document or a second page of the same PDF. Drag the divider, change the layout, swap views or tap **Link** to turn pages together. Each pane has its own zoom. Tap a pane to return to the full editor. Split mode is for reading.
- **Reopen saved tabs** is on by default. Leave with the phone's Home control to restore eligible tabs, pages, zoom and split layout on the next normal launch. Close a PDF from its menu to remove the tab. The reader's back arrow goes to Home and keeps the tab. Protected files, unsaved new documents, passwords and unsaved changes are excluded. Turn reopening off in **Home → ⋮**.
- Use the menu on a recent file to **Pin on Home**. Choose **Tools → Bookmarks** to save a named page locally. Bookmarks refer to page numbers. Check them after reordering a document. Pinning depends on ongoing permission from the file provider.
- Tap **Select** and drag across words to copy, highlight, underline or strike through. You can also hold a word in Read mode. The original text stays in the PDF. Use Redact to remove private information. Search lists matching pages with snippets. OCR and unusual layouts can affect text order and positioning.
- **Read aloud** uses the device's speech engine and requires a matching installed offline voice. Select a passage first, or read the current page.
- In **Tools**, tap the search icon to filter commands. **Compact toolbar** hides tool labels. Hold an icon for its name. Use **Show tool labels** to restore the labels.
- Create ruled or grid pages from Home or **Add pages**. Use **Headers and page numbers** for a repeated label or a template like `Page {n} of {total}`. Page selectors accept `odd`, `even`, `all` or ranges like `1-3,5,8-9`.
- **Export a copy** can save plain text or a ZIP with one PDF, PNG or JPEG per selected page. Splitting pages is an organization tool. Verify exported content before sharing. For sensitive information use the redaction tool first.
- **Compress** makes a separate image-only PDF for scans and shows the final size before saving. Text, links, forms and digital signatures are flattened. Some files may grow.
- **Protect a PDF** creates a separate AES-256 password-protected copy. Keep your password safe. Opening a protected PDF in Filer requires Android 15 or newer. Keep original signed files.
- **Skip** dismisses an update version from automatic reminders. A manual check still offers it.

## Other document tools

Tap **Tools** at the lower left of the reader.

- **Scan & OCR** recognizes English and Latin-script Uzbek. Start with **Scan** on Home for a camera capture, **Photos** for existing images or open a PDF. Pick up to 60 pages in one batch. The result includes a confidence estimate. Review the words, copy them, or tap **Add layer** and save a searchable copy. Filer skips words that overlap selectable text. Recognition accuracy depends on the document. Use upright, clear pages.
- **Edit existing text** lists supported horizontal lines and paragraphs. Filer removes the selected PDF text operations and places new black sans serif text in the available space. Check line breaks, sizing and spacing. Scans, paths, text inside drawing objects and some complex layouts cannot be replaced this way. Use **Text** to revise a replacement before saving.
- **Forms** creates editable text fields and checkboxes. Drag to draw and use **Move** to set an initial value. Save and reopen a copy to use **Fill an existing form**. This handles ordinary AcroForm text and checkbox fields. XFA and password fields are excluded.
- **Redact** covers the selected region and rebuilds every exported page as a flattened image. The exported copy has no original document metadata, text layers, live fields or embedded attachments. The original document and undo history still exist. Review every exported page before sharing. Ordinary drawing, highlighting and text editing do not redact information.
- **Sign with certificate** uses an RSA or EC identity selected through Android. Filer verifies the detached signature on the exported copy. Certificate trust depends on the recipient's trust settings. The handwritten **Sign** tool remains available. Keep original signed files. Editing or reorganizing a signed document can invalidate signatures.
- The Home menu contains **Updates**. Check manually or opt in to daily checks at startup. Android-specific release tags use the format `android-v1.5.0`. Filer checks the release digest, Android package, version and signing certificate before handing the file to the Android installer. A user action is required to download and install an update. 1.0.0 users need to install this update manually.

## Saving and privacy

Use **Save a copy** to keep your work. Check the copy before discarding the original. Undo and redo history lasts for the current session. Closing an edited PDF prompts you to save changes, but Android can reclaim background processes without that prompt. Ordinary drawings, text added with Text and highlight strokes become page content on export. Sticky notes are saved as PDF annotations in normal PDF copies. Keep original forms, bookmarks and attachments, especially when reorganizing pages. Protected PDFs open read-only on supported Android 15+ devices.

Document processing runs on this device. Read aloud sends the selected text to your Android speech engine. The file provider you choose may use cloud storage. See [Privacy](PRIVACY.md) for the camera, working files and the optional update connection.

## Build

Use Linux, Bash, JDK 21, curl, zip, unzip, sha256sum, Android SDK platform 36 and Build Tools 35.0.0. Set `ANDROID_HOME` to the SDK directory and run the commands in this folder.

- `bash build.sh` builds `out/Filer-unsigned.apk`. The script verifies checksums for PdfBox-Android, Bouncy Castle, Tesseract4Android and the bundled OCR models. The universal package includes ARM64, ARMv7, x86 and x86-64 libraries.
- For a signed build, set `FILER_KEYSTORE` and `FILER_PASSWORD_FILE` to absolute paths outside this repository, using your own PKCS12 keystore with alias `filer` and matching store and key passwords. Run `bash build.sh` to produce `out/Filer.apk`. Each Android installation expects future updates signed by the same key.
- After building, run `bash check.sh` for the JUnit and Robolectric suite. The first run downloads the Android 15 test runtime and dependencies pinned in `checks.lock`. Test output, screenshots and sample exports are under `out/check`. The tests use the Java rendering fallback and simulated providers. The test certificate is generated in memory. Test native rendering, local OCR, cameras, certificates, file providers, sharing, printing and update prompts on Android hardware before relying on the app for important documents.

Source is licensed under AGPL-3.0-or-later. See [NOTICE.txt](NOTICE.txt) for the license and third-party notices.
