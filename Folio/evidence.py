# SPDX-License-Identifier: AGPL-3.0-or-later
"""Local extractive answers. Every line of evidence points to its input document."""

from tasks import (
    F,
    Path,
    file,
    ids,
    require,
    report,
    reply,
    pdf,
    story,
    plain,
    re,
    math,
    sys,
    Counter,
    defaultdict,
)
import unicodedata
from dataclasses import dataclass

STOP = set(
    """a an about all and any are as at be by can could did do does for from has have how i in into is it its me of on or please show that the their these this to was were what when where which who why with would you your tell document file pdf page pages summarize answer question find explain much many give list my our compare
va ham yoki haqida nima qachon qaysi uchun qanday necha nechta kim menga bilan bor bir kerak
в на из по это что от как или для где кто когда сколько эта этот и к о за какой какие мне есть""".split()
)


def norm(s):
    return (
        unicodedata.normalize("NFKC", s)
        .translate(str.maketrans("’ʻ‘ʼ", "''''"))
        .casefold()
    )


def terms(s):
    result = []
    for word in re.findall(r"[^\W_]+(?:['.-][^\W_]+)*", norm(s)):
        if word in STOP:
            continue
        if (
            word.isascii()
            and len(word) > 4
            and word.endswith("s")
            and not word.endswith(("ss", "us", "is"))
        ):
            word = word[:-1]
        result.append(word)
    return result


def lines(text):
    result = []
    for part in re.split(r"\n\s*\n|(?<=[.!?])\s+(?=[A-ZА-ЯЎҚҒҲ0-9])", text):
        chunk = " ".join(part.split())
        if not chunk:
            continue
        while len(chunk) > 625:
            offset = chunk.rfind(" ", 0, 625)
            if offset < 1:
                offset = 625
            result.append(chunk[:offset])
            chunk = chunk[offset:].lstrip()
        if chunk:
            result.append(chunk)
    return result


@dataclass
class Passage:
    origin: str
    page: int
    body: str
    words: set
    score: float = 0
    match: int = 0


def rank(sources, question, count, compare=False):
    count = min(60, max(1, int(count)))
    key = norm(question.strip())
    wanted = set(terms(key))
    phrases = [x.strip() for x in re.findall('[“"]([^"”]+)[”"]', key)]
    if question.strip() and not (wanted or phrases):
        return []
    items = []
    names = []
    frequencies = Counter()
    seen = set()
    for name, n, text in sources:
        if name not in names:
            names.append(name)
        for piece in lines(text):
            lower = norm(piece)
            if phrases and not all(q in lower for q in phrases):
                continue
            if (name, lower) in seen:
                continue
            words = set(terms(piece))
            if not words:
                continue
            frequencies.update(words)
            if wanted and not wanted & words:
                continue
            seen.add((name, lower))
            require(len(items) < 180000, "Use a smaller page range or fewer books.")
            items.append(Passage(name, n, piece, words))
    if not items:
        return []
    askdate = bool(re.search(r"\b(when|date|year|qachon|yil|когда|год)\b", key))
    asknumber = bool(
        re.search(
            r"\b(how many|how much|cost|price|necha|nechta|qancha|сколько)\b", key
        )
    )
    for v in items:
        words = v.words
        if wanted:
            matches = wanted & words
            v.match = len(matches)
            coverage = v.match / len(wanted)
            weight = sum(1 + math.log1p(len(items) / frequencies[t]) for t in matches)
            v.score = 5 * coverage**2 + weight / (1 + math.log1p(len(words)) * 0.14)
            if asknumber and re.search(r"\d", v.body):
                v.score += 2 * coverage
            if askdate and re.search(
                r"\b(?:\d{1,2}[/-]\d{1,2}|\d{4}|january|february|march|april|may|june|july|august|september|october|november|december)\b",
                v.body,
                re.I,
            ):
                v.score += 2 * coverage
            if key in norm(v.body):
                v.score += 4
        else:
            v.score = sum(math.log1p(frequencies[t]) for t in words) / max(
                1, len(words) ** 0.67
            )
            if len(words) < 4:
                v.score *= 0.45
    groups = defaultdict(list)
    for item in sorted(items, key=lambda v: (v.match, v.score), reverse=True):
        groups[item.origin].append(item)
    # Rotate among files and penalize near-duplicate excerpts.
    selected = []
    used = Counter()
    for _ in range(count):
        choices = []
        for name, group in groups.items():
            if not group:
                continue
            for item in group[:12]:
                overlap = max(
                    (
                        len(item.words & other.words)
                        / max(1, len(item.words | other.words))
                        for other in selected
                        if item.origin == other.origin
                    ),
                    default=0,
                )
                score = (
                    item.score
                    * (1 - 0.75 * overlap)
                    / (1 + used[(name, item.page)] * 0.4)
                )
                choices.append((item, score))
        if not choices:
            break
        best = max(
            choices,
            key=lambda pair: (
                -used[pair[0].origin] if compare or not wanted else 0,
                pair[0].match,
                pair[1],
            ),
        )[0]
        groups[best.origin].remove(best)
        selected.append(best)
        used[best.origin] += 1
        used[(best.origin, best.page)] += 1
    return selected


def brief(values):
    return (
        "\n\n".join(
            x.body + "\n" + x.origin + "   ·   p. " + str(x.page) for x in values
        )
        or "No matching passages. Try another term or run OCR on scanned pages."
    )


def documents(d, a):
    query = a["question"].strip()
    mode = a.get("mode", "Answer")
    if mode == "Summary":
        query = ""
    compare = mode == "Compare files"
    sources = {a["name"]: ""}
    paths = set()
    for path in a.get("paths", []):
        p = file(path).resolve()
        if p in paths:
            continue
        paths.add(p)
        name = p.name
        j = 1
        while name in sources:
            j += 1
            name = f"{p.stem} ({j}){p.suffix}"
        sources[name] = str(p)
    require(
        not compare or len(sources) > 1,
        "Select at least one additional PDF to compare.",
    )

    def get():
        for name, path in sources.items():
            doc = F.read(Path(path).read_bytes()) if path else d
            try:
                for i in ids(doc, a) if not path else range(len(doc)):
                    if i % 16 == 0:
                        print(
                            "@progress Reading",
                            name,
                            "page",
                            i + 1,
                            "of",
                            len(doc),
                            file=sys.stderr,
                            flush=True,
                        )
                    yield name, i + 1, doc[i].get_text(sort=True)
            finally:
                if path:
                    doc.close()

    count = int(a["passages"])
    require(not compare or len(sources) <= 60, "Compare no more than 60 files at once.")
    results = rank(
        get(), query, max(count, len(sources)) if compare else count, compare
    )
    if not results:
        return report(brief([]))
    if compare:
        results.sort(key=lambda v: list(sources).index(v.origin))
    links = []
    items = []
    book = []
    heading = (
        "Compare sources"
        if compare
        else ("Evidence for your question" if query else "Summary from source passages")
    )
    items.append(heading + ("\n" + query if query else ""))
    book.append(
        "<h1>"
        + plain(heading)
        + "</h1>"
        + ("<p>" + plain(query) + "</p>" if query else "")
    )
    missing = set(terms(query)).copy()
    for j, v in enumerate(results, 1):
        missing.difference_update(v.words)
        title = f"{j}.   {v.origin}   ·   p. {v.page}"
        items.append(title + "\n" + v.body)
        book.append(
            "<section><h3>"
            + plain(title)
            + "</h3><p>"
            + plain(v.body)
            + "</p></section>"
        )
        links.append([title, sources[v.origin], v.page, v.body[:96]])
    if missing:
        note = "Some query terms did not occur in these passages. Check the source before relying on a partial match."
        items.insert(1, note)
        book.insert(1, "<p><em>" + plain(note) + "</em></p>")
    if compare:
        absent = [n for n in sources if not any(x.origin == n for x in results)]
        if absent:
            line = "No matching passage found in " + ", ".join(absent) + "."
            items.append(line)
            book.append("<p>" + plain(line) + "</p>")
    if a.get("output") == "PDF notes":
        return pdf(
            story(
                "".join(book),
                "h3{color:#15746b;margin:14pt 0 4pt} section{page-break-inside:avoid} p{margin:2pt 0}",
            ),
            "Reading notes.pdf",
            "Passages are quoted from the selected sources. Check wording and context against the cited pages.",
            copy=True,
        )
    return reply("report", "\n\n".join(items).encode("utf8"), sources=links)
