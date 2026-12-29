# SPDX-License-Identifier: AGPL-3.0-or-later
"""Review participants are local labels. Only explicitly added vocabulary goes on disk."""

from tasks import json, re, f, require, report, rows, Path
from functools import lru_cache


def details(d, x):
    kind, raw = d.xref_get_key(x, "FolioFeedback")
    if kind == "string" and len(raw) <= 65536:
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and all(
                isinstance(v, dict) and isinstance(v.get("reaction", ""), str)
                for v in data.values()
            ):
                return data
        except ValueError:
            pass
    kind, msg = d.xref_get_key(x, "FolioReaction")
    ready = d.xref_get_key(x, "FolioRead")[1] == "true"
    return (
        {"Reviewer": {"read": ready, "reaction": msg if kind == "string" else ""}}
        if ready or kind == "string"
        else {}
    )


def actor(a):
    return (a.get("author", "").strip() or "Reviewer")[:90]


def summary(data):
    values = [
        (author, value["reaction"])
        for author, value in data.items()
        if value.get("reaction")
    ]
    if len(values) == 1 and values[0][0] == "Reviewer":
        return values[0][1]
    return "   ·   ".join(name + " — " + text for name, text in values)


def update(d, x, a, op):
    data = details(d, x)
    who = actor(a)
    if op in ("Reply", "Edit comment", "Spelling"):
        for value in data.values():
            value["read"] = False
    entry = data.setdefault(who, {})
    entry["read"] = op != "Mark unread"
    if op == "React":
        entry["reaction"] = a.get("message", "").strip()[:120]
    raw = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    require(
        len(raw) <= 65536,
        "Too much feedback on this annotation. Start another comment.",
    )
    d.xref_set_key(x, "FolioFeedback", f.get_pdf_str(raw))
    d.xref_set_key(
        x, "FolioRead", "true" if data.get("Reviewer", {}).get("read") else "false"
    )
    d.xref_set_key(x, "FolioReaction", f.get_pdf_str(summary(data)))


def words(a):
    lang = a["language"]
    require(lang in "en ru de fr es it pt nl fa eu lv".split(), "Choose a dictionary language.")
    root = Path(a["home"])
    root.mkdir(parents=True, exist_ok=True)
    target = root / ("Review-" + lang + ".json")
    entries = json.loads(target.read_text(encoding="utf8")) if target.exists() else []
    require(
        isinstance(entries, list) and all(isinstance(t, str) for t in entries),
        "Invalid vocabulary file.",
    )
    return target, set(entries)


def vocabulary(a):
    target, current = words(a)
    if a["action"] == "Add words":
        new = {
            w.casefold()
            for w in re.findall(r"[^\W\d_]+(?:['’ʻ-][^\W\d_]+)*", a["words"])
            if 1 < len(w) <= 80
        }
        require(new, "Enter a few words or names to keep.")
        current.update(new)
    elif "records" not in a:
        if not current:
            return report("No saved words for this language.")
        return rows(
            "Saved word",
            [[name] for name in sorted(current)],
            "Remove selected",
            checked=False,
        )
    else:
        current.difference_update(row[0] for row in a["records"])
    require(len(current) <= 20000, "Keep up to 20,000 words per language.")
    tmp = target.with_suffix(".new")
    tmp.write_text(json.dumps(sorted(current), ensure_ascii=False), encoding="utf8")
    tmp.replace(target)
    return report(f"{len(current)} words saved in this local dictionary.")


def spellcheck(data, a):
    from spellchecker import SpellChecker

    _, saved = words(a)
    spell = SpellChecker(language=a["language"], distance=1)
    spell.word_frequency.load_words(saved)

    @lru_cache(maxsize=20000)
    def suggestion(word):
        small = word.casefold()
        if word.isupper() or small in saved or small in spell:
            return word
        s = spell.correction(small) or word
        return s.capitalize() if word.istitle() else s

    for row in data:
        msg = row[4]
        row.insert(-1, msg)
        row[4] = re.sub(
            r"(?<![\w@./-])[^\W\d_]{3,22}(?![\w@/-])", lambda m: suggestion(m[0]), msg
        )
