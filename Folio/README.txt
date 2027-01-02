FILER   /   WINDOWS DESKTOP   6.3.0
============================
Touch update. Save your work and exit Filer before running setup.
This version is a manual upgrade. The existing update key is unchanged.

Buttons and cards respond as you press. Pull a list past an edge to
stretch it, then release to let it settle. Grab moving content to steer
it or hold to stop it. In a PDF, drag with the Hand tool or the middle
mouse button. Drawing and editing stop at the release point.

Open Appearance and settings, select Reduce motion and save to keep
color feedback without spring motion or coasting. Filer also respects
the Windows animation setting.

Run the Filer installer on Windows 10 or 11 x64. Standard setup adds Filer
to Start and installs the app for your Windows account in
%LOCALAPPDATA%\Programs\Filer. Run Filer from Start after installation.
To pin it, right-click Filer in Start and choose Pin to taskbar. The
command may appear under More. To remove it, open Installed apps or
Programs and Features and choose Filer > Uninstall. Your documents are
separate from the application. The uninstaller removes program files,
saved preferences and the recent-file list. It leaves your PDFs alone.
The installer does not change your default PDF reader. You can use
Open with in Explorer. No separate browser, Office or Python is needed.

UPDATES
Use Help > Check for updates. Builds linked to a release repository check
GitHub after startup and once per day while open. Turn off automatic checks
in that window. You can postpone the update or skip one release. A manual
check shows skipped releases again. Filer sends no PDFs, filenames or
account credentials. GitHub still sees ordinary network request details.
The updater checks the signed release information, the installer size and
its SHA-256 digest. The publisher's update key is separate from Windows
Authenticode. The first update-enabled version must be installed manually.
If you already have the matching installer in Downloads, Filer can reuse it.
Use Run in background to keep reading. Return via Help > Check for updates.
You can pause and resume. Filer keeps interrupted downloads for up to a
week, checks the full file again and asks before running the installer.
Finish background jobs and save your changes in all windows first.
Install and restart keeps your existing settings on standard installs.
Setup displays progress and opens Filer after a successful update.
Portable users should create a new separate
portable folder and keep their old copy until they verify the new one.
Development builds with no trusted channel make no online update checks.

To check a Windows signature, right-click
the installer, choose Properties and review Digital Signatures. Check that
Windows reports a valid signature from the publisher you expect. Test builds
can be unsigned. Leave Windows protections enabled if a warning appears.

ADVANCED TOOLS
Open All tools in the menu or press Ctrl+Shift+K. Search for a tool by
name or select a category. Preview the result before applying edits or
saving a separate copy. A page field accepts 1-3,5,8-9, odd, even or all.
For a selected region, drag a rectangle in the area picker. When a table
is shown, only checked, visible rows are submitted. Double-click an
editable cell to change it. Layer checklists preserve selections while
filtering. Clear the filter to review all layers.

Rotate reading view changes the angle of this pane for this session.
The file stays unchanged. Start typing or use Restore reading angle to
return to the document angle. For a permanent change use Organize pages.

Select and arrange page objects works on complete text groups, vector
paths and image placements. Select the group with a rectangle, then
check the rows to include. Lock keeps a placement fixed in the object
and picture tools during this session. After structural page changes,
recheck locks. Front and Back require self-contained drawing streams.
A form may clip objects at its boundaries. Edit embedded images can
replace one occurrence of a picture even if it appears on other pages.
Use Redact for sensitive information. Ordinary edits can retain old data.

Manage artwork layers can flatten selected layers as permanently visible
text, vectors and images. Check the preview before saving a copy.
Conditional or locked groups may require rendering visible artwork as
page images. Layered print previews use image output to reproduce the
selected layers. Use Choose layers to change them only for that print.

Reflow a text block loads the original paragraph from your selection.
Edit its text, width or size. Grow to fit text expands the box when the
paragraph wraps. Shift following moves lower text in the same column.
Keep exact type size stops if the new text would overflow. Check the
preview for images and complicated column layouts before applying.

Create or edit a table can recognize a ruled grid or aligned text.
Select one region and specify the table number if it contains several.
In the table preview, use Column to insert after the active cell.
Uncheck unwanted rows. Filtering keeps checked rows in the result.
Use a unique table name to reopen and resize it on the same page.

Backgrounds and repeating elements can also find printed headings,
footers and text watermarks. Check individual rows to replace or remove
the matching source text. Use a short text fragment to find a one-off
occurrence. The tool skips unsupported outlines and scanned pictures.
Use Redact for private material.

Group text or split into editable lines creates editable objects from
complete horizontal text lines using the selected type size. Reflow a
text block accepts line spacing, paragraph gaps, character spacing and
horizontal scaling for upright text. Use the character formatter for
formulas. FDF and XFDF comment exchange supports common annotation
types. Direct and referenced FDF notes and form values are supported.
When both ends of a reply are present, import can restore the reply
link. Check unsupported custom annotations before sharing.

PDF revision history lists readable versions and compares their page
content, comments, forms and other properties. A signature field is
matched by its declared byte range. Use a separate certificate check
to confirm trust and integrity. Exporting an earlier revision can reveal
content later removed from the file. A revision comparison may miss
some changes, including small graphical differences.

Save incremental revision appends supported additions to a copy, such
as text, pictures, annotations, empty fields, rotation and bookmarks.
It requires an unchanged, unprotected original on disk. Use a full
save after removing content, redacting, sanitizing or changing answers.
Always inspect the resulting copy. The missing-character check flags
possible mapping problems, including a replacement character or an
absent glyph. It cannot identify every substitution.

Use Review OCR to check uncertain words against an enlarged part of
the scan. Double-click a corrected word to edit it. The filter changes
what you see. All checked rows are included. Searchable layer retains
the original appearance. Editable reconstruction adds editable lines
on sampled paper and keeps the rest of the page. It works best with
plain backgrounds. Text-only reconstruction omits the original artwork.
Replace a printed scan line fits one line to the selected area. Ordinary
scan edits may retain the original image. Use Redact for sensitive data.

The searchable PDF with transcript tool writes both items to one ZIP.
Scanner image conversion and OCR run in worker processes. You can stop
a job using Cancel. If a device stops responding, try a smaller capture
or open a saved scan. Capture multiple pages supports Windows WIA or a
preconfigured NAPS2 TWAIN profile. You can keep completed pages if
acquisition stops. The optional second OCR engine uses languages
installed in Windows. Check mixed-language results before saving.

FORMS
Choose Select and click a field to enter a value. Click an image button
to put a picture inside it. Actions can link to a page or ask before
resetting or hiding answers. Page-open and page-close visibility events
are exported for supporting readers. Filer does not run PDF JavaScript.

Field calculations and validation can link fields by name. Enter input
names separated by commas. Dependencies determine calculation order.
Percent divides the first value by the second and multiplies by 100.
Manage local form rules lists, pauses or removes local rules. The
optional embedded scripts target other readers and are independent of
the Filer controls. Remove scripts on a sharing copy when necessary.

QR code from form values creates a printable code. When updating is on,
editing fields inside Filer updates the code. Anyone can scan its
contents. Use only the values that should be shared. Clear forms in a
sharing copy clears linked codes and Filer picture fields. Review
unlinked QR codes, printed content, previously flattened fields and
other pictures separately before sharing.

Inspect or convert XFA fields reads simple template and dataset entries.
Keep fixed layout is for one unrotated page with supported nonoverlapping
fields. Check the placement and answers in the preview. Dynamic scripts,
repeating subforms and signature validity are not carried across.

RECOVERY
Use Recovery and version history to change the recovery setting or keep
up to eight previous versions. Recovery files remain local. Closing a
document normally clears its pending recovery copy. Retained versions
can preserve content removed from later copies. Clear history before
handing a computer to another person. Restricted viewing renders images in a
separate process with limits. It does not isolate all network or file access.

For booklet, handout or poster output use Sheet preview and advanced
print. Select a printer or PDF copy before choosing the paper size and
layout. For editable presentation layouts use Design. Some conversions
use optional local applications, including LibreOffice, Ghostscript,
veraPDF and DjVuLibre. Review accessibility and print-production results
with the required external validation software. A suggested tag tree
does not establish standards compliance. In the tag editor set a row
number for each TH or TD. Place a Caption right after a Figure to link
them. Spot inks and overprint preview can show individual channels.
3D views and model comments records a note for the specified named
view without rendering the model. PostScript presets require a local
Ghostscript installation.

BATCH PROCESSING AND COMMAND LINE
Choose and edit a workflow starts from an editable recipe or a saved
one. One step goes on each line. The selected output folder must differ
from the input. Previous outputs are preserved under unique filenames.
Each run produces a JSONL activity log. OCR languages include eng, rus,
uzb and uzb_cyrl. The standard OCR step skips pages already containing
text. Clean removes comments, field data and other content. Grayscale
converts pages to pictures. Check all copies before distribution.

Watch folders and print inbox runs while Filer stays open. The default
ignores existing files. Enter a local time such as 15:30 under Daily
for one check per day. The CLI accepts --daily "15:30". New PDFs must remain stable across two checks.
To print from another app, select Microsoft Print to PDF and save into
the input folder. Filer does not install a printer driver. Stop the
watcher from the same dialog. Restarting the app requires starting the
watcher again.

From Command Prompt in the installed folder, for example
  FilerCLI.cmd --schema
  FilerCLI.cmd --input "C:\Input" --dest "C:\Output" --steps "ocr eng|transcript|compress"
  FilerCLI.cmd --input "C:\Input" --dest "C:\Output" --steps "number|compress" --watch
  FilerCLI.cmd --input "C:\Input" --dest "C:\Output" --stdio
The last command reads one JSON object per line and writes one JSON
result per line. It accepts PDF filenames in the selected input folder.
Example JSON
  {"files":["Exam.pdf"],"steps":"keep 1-3,5\ncompress"}
Use existing folders. The --recipe option accepts a saved workflow JSON.

CONNECTED TOOLS
Normal reading, editing, OCR and local searches do not need an account.
Cloud tools let you sign in with a registered desktop client or supply
a temporary OAuth token. Filer does not save tokens. Only upload a document after reviewing the
entire file, including its metadata and attachments. These connections,
web imports, optional language downloads and online certificate services
need network access. Use a dedicated trusted network for shared work.

Share for review, signatures or forms creates a temporary service. It
uses only the saved PDFs you select. Each invitation grants access to
all files in that session. Give a private link directly to its intended
recipient. The host chooses a local output folder for responses, phone
photos and activity logs. End the session or revoke individual links.
A typed agreement records an acknowledgement without validating a
person's identity. A payment link opens an external checkout. Filer
does not accept card details or verify payment. Form collection accepts
ordinary text fields and checkboxes. Keep response logs private.

The default 127.0.0.1 address serves this PC only. For another device,
including a phone, choose a private IPv4 address assigned to the PC
and supply a matching trusted PEM certificate and its unencrypted
private key. Keep that key private. Do not expose the service to the
public internet. A trusted certificate may need local administration.
The invitation contains a temporary secret. Do not publish links or
screenshots. Mobile visitors use their browser. Filer itself is a
desktop program.

The private processing service accepts only the tools selected at
startup. Clients POST application/json to /api with an Authorization
header containing Bearer followed by the invitation secret after #.
The list action returns document and tool names. Send action queue with
a zero-based doc index and tool name. Use jobs for status, then download
or cancel with the job id. Example request bodies
  {"action":"list"}
  {"action":"queue","doc":0,"tool":"Compress"}
  {"action":"jobs"}
  {"action":"download","id":"job-id"}
Cancel applies to queued and running work. Closing the session ends access.
source/example-policy.json documents Windows account roles, audit,
client certificates and restrictions for connected and advanced tools.
An administrator can install a private policy in the ProgramData Folio
folder. This does not enforce information controls in other software.

HOME AND WORKSPACE
Press Ctrl+Alt+, or choose Menu > Workspace > Workspace. Choose a
language, split direction and positions for the tabs, tools panel,
document details and navigation controls. Pick System in Appearance
to follow the Windows color scheme. Home, menus and workspace controls
use English by default. Uzbek and Russian are optional. Some advanced dialogs, messages and the guide remain in English.

On Home, pin a folder to see the eight most recently modified PDFs in
that folder. Subfolders are skipped. Click the folder name to browse
all files. The list refreshes while Home is visible. Unpin removes the
shortcut and leaves your files alone. Favorite tools can include a group
or a single command. Clearing recent files keeps your explicit pins.

Type in the top search field to find a command and press Enter to run
it. On narrower screens, use the wrench icon or Ctrl+K. Ctrl+/ opens
Keyboard shortcuts. Click an entry, press a key combination, then Apply.
Clear a binding to free it for another command. The shortcuts in this
guide are the defaults. Choose Workspace > Right-click menu to reorder
or hide commands. Selection and object commands depend on the target.
Group related tools combines the quick buttons for a family of tools.
Choose from the small arrow or right-click a grouped button. The most
recent choice becomes the default for that group.

Right-click a tab to pin it, add it to a named group, or close several
tabs. Close other tabs and Close tabs to the right skip pinned tabs.
Close group includes its pinned members. Cancel stops further closing.
Drag a tab away from its strip to open another window. Drop it on a
different Filer window to move it there. The same commands are on the
tab menu. Choose File > Exit to close all windows. With session restore
enabled the saved tabs return in a single window. Minimize to system
tray is optional. Click the tray icon to bring back the window or
right-click it to exit Filer.

Use Ctrl+Shift+2 to read two parts of the same document. Each view has
its own position and zoom. Edits affect the shared file. Use Workspace
> Stacked for top and bottom views, or Side by side for left and right.
Use the tab strip inside a pane to change the file that pane displays.

OPTIONAL WINDOWS FEATURES
Choose Create a portable copy during Setup to make a Filer Portable
folder on a writable drive. Start Filer.exe there. Move the whole folder,
including UserData, with the app. It keeps its own settings and history.
Help > Install Filer on this PC runs standard setup. It does not copy
portable preferences or your documents into the installed profile.

For 64-bit File Explorer and classic Outlook, standard setup has an
optional preview handler. Close all active previews before updating.
In Explorer, press Alt+P to show the preview pane and select a PDF.
In classic Outlook, select a PDF attachment when preview is enabled.
Use the arrows or wheel for pages, plus and minus or Ctrl+wheel for
zoom, and drag to pan. Fit restores the full page. The preview supports
unencrypted files up to 128 MiB and depends on the preview host and
system settings. To disable it, rerun Setup and clear the option.
Filer restores the previous per-user handler if Filer is still selected.
The setting does not change your default application for opening PDFs.

UPDATING AND REOPENING
Save your work and close Filer or its predecessor Folio before updating.
A standard update keeps the original program folder and Windows app entry.
Folio users keep their existing preferences, recovery folder, saved tabs
and file associations. The Start menu shortcut is now called Filer.
Older portable folders stay separate.
Opening Filer again brings the open window back. New files open as tabs.
On a normal exit, saved files can reopen with their page, zoom and split
layout. Passwords are not stored. Missing files are skipped. Use Settings
to turn off reopening tabs or file history. Ctrl+Shift+T reopens a closed
file in the current session. Unsaved edits are never stored in the tab list.
When closing a changed file, choose Save as to write a copy, Don't save to
discard those edits, or Cancel to return to the document. Keep a copy of
your original file. Changing a signed document can invalidate a signature.

GET STARTED
Press F1 for a practice PDF. Drag one or several files into Filer.
Use the plus button for another tab. Click the Filer icon to return home.
Open the menu in the top-left corner with Alt+M. Hover over any icon to
see its name. Ctrl+K searches all tools. Quick tools are on the left,
navigation on the right. Use the sliders icon or Tools > Customize quick
tools to choose and reorder buttons. The three-dot icon shows overflow.
Tabs can be reordered. Ctrl+Tab switches between them. Ctrl+2 opens
split view. With only one file open, select the second in the picker.
You can also right-click a tab to open it beside the current document.
Click either page to target it for edits. Its title bar is highlighted.
Each pane has its own tabs, scroll position and magnification.
Use the double arrow to swap documents. Sync links page numbers. Ctrl+2
returns to one document without closing the other tab.
F11 enters focus mode. Esc exits.
Double-click a word or drag a selection to show a small row of markup
and copy buttons. Ctrl+C copies. Select also activates supported fields,
comments and internal links. Use the hand tool or middle button to pan.
Ctrl+Alt+S switches to Select text without opening links or form fields.
Drag over individual letters. Ctrl+A in this mode selects the current
page. Use OCR first on scans with no text layer.
Ctrl+F finds text. Enter, F3 or Shift+F3 navigates matches. Select a page
in the list to go directly to its first match.
Use View > Read page aloud with an installed Windows SAPI voice.
File > Open containing folder opens the location in Windows Explorer.

LIVE WRITING
Choose Add text and click on the document. Type at the caret. For existing
text, choose Edit and select a horizontal line. The selected text can
be overwritten immediately. Text color, size and font are shown live.
Enter inserts a new line. Ctrl+Enter or Apply commits the change. Esc
cancels the current edit. Clicking elsewhere, changing tools and saving
also apply pending edits. Break long lines with Enter to fit the page.
Use Ctrl+Z to undo a committed edit. Font metrics can shift slightly.

Click text added in this version with Select or Add text to type in it
again. This works after saving a regular PDF. A printout, a flattened
copy or a rewritten page can lose Filer editing information. Alt+drag
the text editor to reposition it. Ctrl+J opens editing tools.
Paste an image with Ctrl+V or choose Insert image, then click or drag
to place it. Right-click an inserted item for available actions.
Use Draw for ink and the highlighter for freehand marks. Select a passage
to align a highlight with text. Erase removes supported markups.

SIZE AND APPEARANCE
Use View > Quick toolbar for Left, Right or Floating. Ctrl+Alt+T minimizes
or expands the toolbar. Drag the grip above a floating toolbar to move
it. Double-click the grip to dock it. Drag the edge of a docked toolbar
to resize it.
Drag the edge of either side panel to resize it. Ctrl+3 toggles the
Document panel. The divider between two pages can be dragged.
Double-click handles to reset. Panel widths and toolbar size are saved.
Ctrl+, previews themes, accent colors and sizes as you change them.
Cancel restores your original settings. Save settings keeps the preview.
Resize pages changes the dimensions of the actual PDF pages.
Choose a preset or type width and height in millimeters. Enter a range
such as 1,3-5 or clear the range for the whole document. Resized pages
have static fields and annotations. Links and bookmarks can be affected.
Use Edit and click a text span to change its text, size, font or color.
Text adds new content. Use Enter for line breaks. Tools > Edit PDF >
Resize image works on standalone upright images without a separate mask.
Draw and shape tools have width controls. To size a new image, stamp
or drawn signature, drag a rectangle on the page.
Ctrl+wheel or the zoom box changes magnification from 10 to 800%.
Ctrl+0 fits a page. Ctrl+1 chooses 100%. Ctrl+, opens settings with 15
themes and System mode, interface size, default zoom, toolbar pinning and recent files.
Ctrl+T hides or restores the toolbar. Ctrl+I inverts the page display.
Recent paths and preferences use your Windows account settings.
Clear recent files under Settings or turn off history.

DOCUMENTS
Ctrl+N creates a PDF with plain, ruled or grid paper. Ctrl+O opens PDFs,
images and supported text documents. Opening a DOCX extracts paragraphs
and table text to create a PDF. It does not reproduce Word layout.
Press Ctrl+Shift+G to organize pages. Type 1-3,5,8-9 to select six pages.
Print and page range tools accept the same format, plus odd, even and all.
Ctrl+click toggles a page and Shift+click extends a selection. Hold and
drag to reorder. Double-click for a preview. Hover over a thumbnail for
copy, rotate and delete. Drop more files to merge them or add an open tab.
Undo and redo work inside the grid. Apply changes updates the open file
as a single undoable edit. Extract writes a new PDF. Split creates a new
folder with one file per page, per continuous range or per group of N.
Check page labels, forms and links after making structural changes.
Create text fields or checkboxes under Tools > Fill and sign, then drag
out their bounds. Switch to Select to fill them. Advanced XFA forms
and embedded scripts are unsupported. Comments can be edited or removed
from the Comments panel. Ctrl+F searches up to 3,000 matches.
Compare files checks the text of two revisions, can detect some visible
changes, and lists added or removed pages. Open a match side by side or
save a text report. This is a comparison of extracted words and sampled
page images. It may miss small changes, metadata and reading order.
Header or footer and Bates numbering label a page range in one pass.
Detect form fields suggests empty vector boxes, lines and underscores.
Review candidates and uncheck false matches. On scans draw fields by hand.
Find and redact lets you review matching regions before removing content.
Search depends on the underlying text and can miss words. Image-only PDF
creates a separate, flattened JPEG copy without the original text layer.

SCAN AND OCR
Choose Scan and OCR on the home screen to open a PDF or photo, or use
File > Scan from device to acquire one image from a Windows WIA scanner.
If your scanner uses its own software, save the scan there and open it
in Filer. Combine files can assemble multiple pages before recognition.
Ctrl+Shift+O opens recognition for the active document. Choose English,
Russian, Uzbek in either alphabet, or the combined Latin Uzbek, Russian
and English model. Leave the range blank for all pages. Start with Fast
on long files. Fine print takes longer. Large pages are downsampled for
recognition. The original image stays in place. Rotate sideways pages
upright first. Pages with selectable text are skipped by default. If the
only existing text is a page number, uncheck this option. Reprocessing
text can introduce duplicate words. Recognition can make mistakes.

A separate process performs recognition while you read or work on other
tabs. See progress and elapsed time above the page. Cancel discards all
pending results. Only one background job can run at a time. When OCR
finishes use Ctrl+F to check the result and Ctrl+Shift+S to save a copy.
Large files can use substantial RAM. Loading, saving and some edits can
still take time. Undo stores up to 40 edits
per document subject to the memory budget. Filer keeps local recovery copies of changed, unencrypted documents by default.

REVIEW, SEPARATORS AND PORTFOLIOS
In Review discussions, use your name in Author to separate your read
status and reactions. These names are labels saved in the PDF. A reply
or edit makes a comment unread for other reviewers. To clear your own
reaction, use React with an empty message. Review the original wording
beside spelling suggestions and check only the corrections you want.
Personal review dictionary keeps chosen words locally, by language.

Use Create QR separator sheets to print one named divider per section.
Scan each divider before the pages it introduces. Use Split at bookmarks,
size or QR sheets and choose QR dividers. Match your prefix to ignore
unrelated codes. Check matches, edit output names and decide whether to
keep the sheets. Unchecked divider pages stay in the current document.

Create a PDF portfolio keeps the source files intact. Attachment browser
can check sizes, show SHA-256 fingerprints, open one embedded PDF as a
separate copy or export checked files. Duplicate names get distinct
archive names. The cover lists the contents at creation time.

EMAIL, WEB PAGES AND BOOKS
Use Open for saved EML or MSG, HTML, SVG, Markdown and book files. Use
Email to PDF for control over mail headers, plain or formatted bodies and
embedded pictures. Remote images are skipped. The default attachment list
is text only. Choose Embed selected to review and include original files.
RTF-only MSG, nested messages and encrypted mail require conversion first.
Local MSG reading uses olefile 0.47. See olefile/LICENSE.txt for notices.

Web page or Markdown to PDF accepts a public HTTPS address or pasted
content. Only the address and HTTPS redirects are fetched. Local HTML and
Markdown can include embedded image data. Scripts and external assets
are omitted. Self-contained SVG preserves paths at its own canvas size.

Publish an e-book or comic follows the page order you enter. EPUB and FB2
reflow text and include pictures. Fixed EPUB and CBZ render each page as
an image for illustrated layouts. A higher DPI makes larger files. Check
the exported book on the target reader. MOBI is an import format only.

PRINT AND ACCESSIBILITY REVIEW
In Preflight and accessibility report choose a profile, page range, and
line and image thresholds. Double-click a finding to visit its page. Use
Export report to save the object list as CSV. In Guided fixes check the
changes to include and review every proposed label or description.
Thicken fine lines only changes explicit line widths at page level.

Tag tree, language and reading order can suggest tags for unmarked text
blocks, pictures and widgets. Inspect existing tree follows logical order.
Use Add missing tags after adding text or fields to a tagged document.
Decorative content should be marked Artifact. For tables, give each cell
a row number and use TH for headers or TD for data. A header can apply
to its Row, Column or Both. A merged cell can span multiple rows and
columns. Edit existing accessibility tags can revise those attributes,
linked widget tooltips and sibling order. Swap two siblings by exchanging
their order numbers. Keep inline and mixed-content structures intact.

Run checks again on the final copy. Check nested graphics, reading order,
link purpose, structural semantics, table relationships and captions with
a person and assistive software. This report does not certify conformance.

FORM DISTRIBUTION
Use Prepare a form for distribution to inspect read-only, required and
Do not export flags, edit field labels and locate missing required values.
Change settings leaves each flag as it is unless you choose Yes or No.
Widgets with the same field name represent one response. The preview is
a separate copy. Do not export omits that response from CSV, Excel, FDF,
XFDF, new histories and hosted entry lists. Linked Filer QR codes are
updated or cleared when this setting changes. The original PDF still
contains the visible values. Check static QR codes and old exports.

GEOGRAPHIC MAPS AND MEDIA
Geographic maps and distances reads geographic viewports on the current
page. Choose the map number. To locate a point, draw a small rectangle
around it and choose Read point. To calibrate a flat north-up map on an
unrotated page, choose the map area and enter two longitude,latitude pairs
in southwest then northeast order. Separate pairs with spaces. Import
GeoJSON points, lines and polygon boundaries, measure approximate paths or
export stored coordinates. Geometry is a snapshot and does not move with
annotation edits. Confirm the projection and all control points. These
approximate tools do not replace survey or navigation software.

Add media or a 3D model uses a local asset and a static poster. Use Browse
embedded media to inspect or extract supported streams. Use 3D views and
model comments to select a named opening camera or attach a comment to a
view. A compatible independent reader is required for playback and 3D
rendering. Test scale and orientation of the model in the intended reader.

READING SOURCES AND REVIEWING INSTRUCTIONS
Ask documents and summarize finds supporting passages locally. Enter a
question or quote an exact phrase. Compare files includes each matched
source. The Pages field applies to the current document. Use Go to source
to open a cited page. Save PDF notes or listen using the Windows voice.
Results are taken from extracted text and can miss tables or scans. Check
the context and try OCR first if a page has no selectable text.

Describe a change accepts one instruction per line. Some examples follow.

Replace "Draft" with "Final" on pages 1-3,5
Highlight "sodium chloride" in green
Make "Introduction" bold on page 2
Rotate pages 3,5 left

Review the matched rows. Only checked changes are previewed. The Pages
field limits instructions to that selection. Use Original to compare and
Next change to visit changed pages. Use separate steps for overlapping
edits. Redactions are reviewed separately. With cleanup enabled, fields,
attachments and hidden content across the document can be affected.
Inspect the output before sharing. Unsupported requests stop without
running commands or sending documents anywhere.

WORKSPACE PROGRESS AND RESPONSES
Use Progress during a live session for each participant and PDF. A
participant may reply to review comments, resolve a thread or reopen it.
Optional HTTPS reference links in a Review workspace open only when
selected. Share only public addresses intended for the whole group.

For a session started with this build, keep Roster.json and activity.jsonl
together in the host folder. Open Workspace progress and responses and
select the activity log. Export workbook produces a private local progress
register plus the discussions, form answers or agreement decisions. To
collect PDF comments choose the matching original PDF and its document
number. Filer checks the file before attaching the page notes and replies.

Form supports ordinary text, checkboxes, radio groups and simple choice
lists. Sign records a typed acknowledgement or an explicit decline for
each PDF and invitation. A private link identifies an invitation. It does
not verify a person's legal identity or create a certificate signature.
Do not share the activity log, roster or exported responses publicly.

TOOL LANGUAGES, DESIGN TEMPLATES AND PROCESSING
Select a language in Workspace. Search the catalog by the translated
name or the English name. Some
advanced dialog options, directions and diagnostic messages use English.
Command phrases are in English regardless of the display language.

In Design a presentation or handout, choose Illustrated presentation,
Reading sheets or Landscape brief to put the source pages next to your
notes. Review titles and notes first. These templates include all visible
page content, including pages without machine-readable text. Slide text
and speaker notes are editable. The source illustration is a picture.

The private processing service allows only the host's chosen tasks.
The host must keep the session open. Check queued or running jobs, cancel
them or retry a cancelled or failed job. Success produces a downloadable
copy. Revocation or session end stops outstanding work. Running jobs
are limited to ten minutes. Each participant sees their own jobs only.

PROTECTED COPIES, TIME AND ACCESSIBILITY
Open a restricted image copy before opening an unfamiliar PDF normally. The
separate Windows renderer lowers its integrity and uses a job object to
restrict memory, child processes and desktop access. It stops on setup
failure. No complete filesystem or network isolation is promised. The
optional list of destinations and attachments is plain text. Use Open
separately to trust the original.
Document timestamps and evidence uses the trusted certificates from Signing
identities. Only provide a trusted HTTPS time service. Online evidence may
contact issuers and revocation services. Trust can differ between devices.
Store keys remain with the Windows provider. Some hardware and middleware
may not be supported.
Print production and archiving offers a guided PDF/UA-1 reading copy with
editable text, headings and descriptions via LibreOffice Writer. Use Draw
with PDF import for the layout candidate. Always check reading order,
figures, metadata and signature loss. Test with a screen reader and a
separate validator before making a conformance claim.

PRINT INBOX, PRESENTATIONS AND STORAGE
Open Watch folders and print inbox, then Print inbox. Pick an input folder
and save Microsoft Print to PDF jobs there. Review printouts imports one or
combines several without deleting originals. No additional printer driver is
installed. To use a PowerPoint palette, select that theme and a PPTX, POTX
or THMX. Optionally open the saved PPTX with your registered editor.
Google Drive and OneDrive accept a temporary access token. Browser sign-in
requires your own desktop app registration. Enter a desktop client ID, and
the client secret if required for Google. Use a Google installed app with a
loopback redirect to 127.0.0.1, or a Microsoft public desktop client with
http://localhost registered. Browse requests read access, upload requests
write access and confirmation. Google upload uses drive.file, so only
allowed folders are available. Tokens are used for this operation only.
Local synced folders work through File > Open.
For a Form or Sign session, use an optional local logo and HTTPS payment
link. After a submission, Filer assigns a separate reference. Stripe payment
links on buy.stripe.com receive client_reference_id. Other providers show
the reference for manual matching. Compare payment records in Workspace
progress with a UTF-8 CSV including Reference and Status, optionally Amount
and Currency. Filer never collects card details. Check the seller account
independently before fulfilling an order.

MANAGED WINDOWS INSTALLATIONS
Personal installations require no setup. Filer reads a JSON policy from the
64-bit HKLM\SOFTWARE\Policies\Folio value Policy (REG_SZ) when configured,
otherwise from the common ProgramData folder in Folio\policy.json. See
source/example-policy.json. Protect the policy and audit destinations with
appropriate Windows permissions. Accounts and groupSids map a Windows
account or a group SID to a role. Matching restrictions accumulate. When
either list is populated, unassigned users cannot start the workspace.
Central identity provisioning belongs to the Windows domain administrator.
No password is collected by Filer.
Relevant disabledTools include workspace, open, copy, save, export, print,
network and individual advanced tools. Optional approvedOutputFolders lists
absolute output roots. Optional allowedPrinters lists exact printer names.
Optional allowedDomains lists exact HTTPS hosts for web imports, storage,
payment and shared reference links. Include provider login, API and download
hosts. Remove an optional list to remove that restriction. Automatic
certificate evidence requests and language downloads require network access
without a host list. Set disableRecovery to true to stop new recovery and
local version writes. Use appropriate controls for existing local copies and
settings. Audit records contain account, roles, tool, time and decision.
These controls are scoped to Filer commands. They cannot restrict unrelated
apps, screenshots, native editor controls, printer drivers, the system
browser or copies already shared.

LANGUAGE AND PAGE RANGES
The desktop interface supports English, Uzbek and Russian. In
translated interfaces, localized tool guidance includes access to the full
original English instructions. Search by a translated or English tool name.
Page selectors accept ranges such as 1-3,5,8-9, local odd and even page
words and comma-separated page numbers. OCR languages are selected separately.
Command recipes use English keywords. Some additional dialogs, reports,
activity logs, provider messages and the invitation site still use English.
A change of interface language does not translate a PDF.

WORKSPACE LANGUAGE
Filer starts in English. You can switch to Uzbek or Russian in Workspace.
Older unsupported interface selections reset to English. The language of
your existing PDFs, comments and personal files stays as written.

SAVING SAFELY IN FILER 6
If another application has changed an open PDF, choose Save as and give
your work a different filename. Recovery copies of eligible edited
documents stay local. Always save important edits before closing.
When OCR takes longer than usual, use the running timer and Cancel
control. With a physical scanner, check its Windows device dialog.
A rotated page may take longer while Filer compares text directions.
Check text selection and spelling on the output before relying on it.
Large scans render in a separate process automatically. Use Toggle
background rendering in the tools menu to change this behavior. If the
renderer stops, Filer uses standard rendering for that document view.
In Review and apply redactions, Strip extras applies across the entire
copy. It removes comments, forms, links, bookmarks, accessibility tags,
attachments, metadata and hidden text including OCR. Inspect the result,
including pictures. A black drawing is not a redaction.

SAVING AND EXPORT
Ctrl+S saves, asking before replacing an edited source. Ctrl+Shift+S
saves as a new PDF. Keep a separate original. Ctrl+P prints rendered
pages. Ctrl+E exports to PDF, Word, Excel, PowerPoint, HTML, RTF, plain
text, a comments list or zipped PNG, JPEG, SVG, WebP and PDF pages.
Word output favors editable text. Complex pages may reflow, mixed-page
images may be omitted, and scans without text become pictures. Excel
uses table detection or lines of text. PowerPoint slides use page images.
HTML uses positioned PDF content. These conversions approximate layout.
Compress PDF offers lossless optimization and three resampling settings.
Some documents may grow. Inspect size and quality before replacing a file.

PRIVACY AND SIGNING
A drawn signature is an image. To sign digitally use Tools > Fill and
sign > Sign with certificate. Choose your own PKCS#12 certificate and
private key (.pfx or .p12). Sign an unsigned document as the last step.
The signature is embedded without a visible mark. Certificate trust
depends on the recipient. The advanced signature inspector distinguishes document integrity from issuer trust. Filer does not issue certificates. Subsequent edits or saving again can invalidate signatures.
Ordinary exports have no password even after opening a protected source.
Use Protect PDF to save an AES-256 password-protected copy.
Crop only hides margins. Redact removes overlapping page content, but
other information can remain in attachments, metadata or hidden layers.
Do not rely on it alone for sensitive disclosures. Review outputs.
Check spacing after editing. Font substitution, rotated text, specialized
scripts, complex forms and document links have limitations.

TESTING AND SOURCE
The UI and engine were exercised on Linux using Qt offscreen and sample
documents. Windows setup, preview handlers, system tray, hardware scanning,
printing and speech were not verified on a Windows PC. Included regression checks can be
run from this folder with runtime\python.exe -B verify.py and
runtime\python.exe -B verify_extra.py. The latter makes a temporary
self-signed certificate solely for checking the signing path.

Filer application source is included under AGPL v3 or later (COPYING.txt).
See desktop.py, workspace.py, words.py, folio.py, extras.py, jobs.py,
recognize.py and source/. The preview handler is in source/preview.cpp.
PDFium x64 from pypdfium2 5.16.1 is used for the optional preview.
See source/pdfium-licenses for its license and third-party notices.
Setup uses NSIS 3, CPython 3.12 and ziglang 0.14.1. Run the following from the
parent of Folio in a clean working copy. Use a new directory for staging.
python -B Folio/source/installer.py --stage-only check
This checks the payload without compiling the native Windows components
or creating an installer. Only an explicit build compiles the new launcher,
scan helper and preview handler before packaging. Pure Python
dependencies in runtime/folio-libs.zip load directly. The original Filer
modules accompany their source-checked startup caches. Stage from the full
development source to include removal of files retired from older versions.

For a signed release on Windows, install the Windows SDK and configure
FOLIO_SIGNTOOL with the full path to signtool.exe, FOLIO_SIGN_CERT with the
certificate thumbprint from the current user's Personal store, and
FOLIO_TIMESTAMP_URL with the HTTPS RFC 3161 URL supplied by the provider.
Keep the private signing key with the provider. Never put keys in Filer.
python -B Folio/source/installer.py --signed --output FilerSetup.exe
SignTool signs and verifies the launcher, scan helper, preview DLL, embedded
uninstaller and installer. An unsuccessful check stops the release. Use
--unsigned-test only for explicitly unsigned development builds. The launcher
build recipe and sample guide generator are in source.
Third-party components retain their licenses. DLLs are dynamically loaded.
Qt and PySide6 are used under LGPL v3. Replacement and reverse engineering
for debugging modifications to LGPL libraries are permitted. See LGPL-3
and GPL-3. Package metadata and available notices are under runtime.

CPython embedded x64 3.12.10, PSF license in runtime/LICENSE.txt
https://www.python.org/ftp/python/3.12.10/
Qt 6.8.3, PySide6 Essentials, speech and multimedia modules, Shiboken
https://download.qt.io/archive/qt/6.8/6.8.3/single/
https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.8.3-src/
PyMuPDF 1.26.6, MuPDF, AGPL v3
https://github.com/pymupdf/PyMuPDF/tree/1.26.6
https://github.com/ArtifexSoftware/mupdf/tree/1.26.11
Lucide 0.468.0 icon definitions in art.json, see Lucide-LICENSE.txt
https://www.npmjs.com/package/lucide/v/0.468.0
Tesseract fast models, Apache 2.0, see OCR-LICENSE.txt
https://github.com/tesseract-ocr/tessdata_fast
pyHanko 0.29.1, python-docx, python-pptx, openpyxl, Pillow and other
dependencies are supplied from PyPI. See individual dist-info folders.
Microsoft C++ runtime files, see MSVC-LICENSE.txt
