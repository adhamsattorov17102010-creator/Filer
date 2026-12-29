import pymupdf as f

d = f.open()
ink = (0.02, 0.06, 0.05)
green = (0.0, 0.38, 0.24)
muted = (0.24, 0.32, 0.30)
for j, (title, sub, items) in enumerate(
    [
        (
            "A page to play with",
            "Hover over an icon for its name. Press Ctrl+K to find a tool.",
            [
                (
                    "Select and search",
                    "Press Ctrl+Alt+S and drag to select text. Use Ctrl+F to find alpine.",
                ),
                (
                    "Make a change",
                    "Use Add text. Type, press Ctrl+Enter and click the new text to edit it again.",
                ),
                (
                    "Mark a passage",
                    "Choose Highlight and drag across the sentence below.",
                ),
                ("", "The alpine meadow holds the last light of the afternoon."),
                (
                    "Try a form",
                    "Choose Select and click the field below to type your name.",
                ),
            ],
        ),
        (
            "Your reading desk",
            "Keep the document in view and the controls out of the way.",
            [
                (
                    "Compare PDFs",
                    "Press Ctrl+2 for split view. Use Compare files to check two versions.",
                ),
                ("Focus", "Press F11 to hide the toolbar. Press Esc to bring it back."),
                (
                    "Adjust the layout",
                    "View > Quick toolbar moves the tools. Press Ctrl+Alt+T to minimize them.",
                ),
                (
                    "Organize pages",
                    "Press Ctrl+Shift+G. Select 1,3 or drag a thumbnail to a new position.",
                ),
                (
                    "Save a copy",
                    "Save with Ctrl+Shift+S. Reopen a closed tab with Ctrl+Shift+T.",
                ),
            ],
        ),
        (
            "Before you share",
            "Review your output in a separate tab.",
            [
                (
                    "Text edits",
                    "Replacement uses a substitute font. Check line lengths and spacing.",
                ),
                (
                    "Scans",
                    "Open a scan, press Ctrl+Shift+O and choose a language. Save the result.",
                ),
                (
                    "Signatures",
                    "Sign places ink on the page. It does not certify your identity.",
                ),
                (
                    "Privacy",
                    "Crop hides margins. Inspect redactions, metadata and comments separately.",
                ),
                (
                    "Protection",
                    "Use Ctrl+K to find Protect PDF and encrypt a new copy.",
                ),
            ],
        ),
    ]
):
    p = d.new_page(width=595, height=790)

    def line(x, y, s, sz=12, c=ink, font="helv"):
        p.insert_text((x, y), s, fontsize=sz, color=c, fontname=font)

    p.draw_rect((0, 0, 595, 176), color=None, fill=(0.88, 0.99, 0.93))
    line(46, 48, "F I L E R    /    Q U I C K   G U I D E", 10, green, "hebo")
    line(46, 108, title, 36, ink, "tiro")
    line(46, 141, sub, 14, muted)
    for n, (h, s) in enumerate(items):
        y = 231 + n * 93
        if h:
            line(46, y, h, 17, green, "hebo")
        line(46, y + 25, s, 12 if h else 17, ink, "helv" if h else "tiro")
    if j == 0:
        w = f.Widget()
        w.field_name = "Your name"
        w.field_type = f.PDF_WIDGET_TYPE_TEXT
        w.rect = f.Rect(46, 645, 331, 679)
        w.border_color = green
        w.border_width = 1
        w.text_fontsize = 14
        p.add_widget(w)
    p.draw_line((46, 719), (549, 719), color=(0.82, 0.84, 0.89))
    line(46, 746, "FILER    /    PRACTICE DOCUMENT", 9, muted)
    line(516, 746, f"{j + 1}  /  3", 10, green)
d.set_toc(
    [[1, s, j + 1] for j, s in enumerate(["Practice", "Reading desk", "Sharing"])]
)
d.set_metadata({"title":"Filer quick guide","creator":"Filer"})
d.save("Guide.pdf")
