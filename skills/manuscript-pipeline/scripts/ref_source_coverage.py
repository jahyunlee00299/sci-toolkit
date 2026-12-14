#!/usr/bin/env python3
"""Does EVERY reference in the manuscript's reference LIST have a CORROBORATED local source?

The invariant: every reference a manuscript carries must have its original stored locally, so a
cited claim can be checked against the source rather than against a title or an abstract.

Why this exists beside the other reference tools in this folder -- it is the only one that sweeps
the formatted reference LIST:
  * `ref_pdf_locate.py`        answers ONE query (a DOI or "Author Year") at a time.
  * `citation_source_check.py` works per CITATION; a reference that no parsed citation reaches is
                               never looked at, so its `PDF_MISSING` only covers reachable ones.
  * `reference_validator.py`   checks EndNote field integrity and CrossRef DOIs; its `--pdf-dir`
                               matches cited DOIs against DOIs parsed from PDF *filenames*, so on
                               a store named `34_Smith_2015.pdf`-style it matches nothing at all.
A reference that no citation points at, or whose stored filename carries no DOI, can therefore
have no local source while every one of them reports clean.

Author+year is not evidence of identity. The failure this gate exists to prevent is a false
ALL CLEAR on provenance, and author+year matching does not merely fail to find a file -- it finds
the WRONG one and counts it as present. So a reference counts as sourced only when a second,
independent axis corroborates it: the DOI, the record identifier, the entry's volume + first page,
its journal name, or a co-author surname set. An author+year-only match is reported as
UNCORROBORATED and counts as a finding, never as a pass.

Exit: 0 every reference has a corroborated source | 1 findings | 2 BLIND (never a pass).

Eight traps this encodes:

1. The numeric filename prefix is STALE. `34_Smith_2015.pdf` and `34_Jones_2021.pdf` may both claim
   34, because the prefixes were written against an older reference numbering. A prefix is never
   evidence of a reference number; it is ignored entirely, and matching keys on author + year + DOI.
2. A source is not always a PDF. A store may also hold EuropePMC `*-fulltext.xml`, patent
   `*-text.html`, a clinical-trial `*.json` and a `*fulltext.txt`. Counting only `*.pdf` reports
   references missing that are sitting there as full-text XML or a registry record. Any format that
   yields searchable text satisfies the invariant; a PDF is preferred.
3. Substring matching lies. Matching the surname "Li" as a substring of lowercased PDF text hits
   a large share of any store. Every author/year test here is word-boundary anchored, and the
   first author's surname is taken from the FIRST name in the author block, not the last (RSC
   style lists "A. Alpha and B. Beta", where a naive last-token read yields Beta).
4. A record-type reference (trial registry entry, patent, regulatory opinion) has no author and
   no year to key on. Keyed on author+year it is matched to an unrelated file AND reported as
   unparsable: a reference the author/year matcher cannot key comes back WRONG, not empty. Such
   entries are matched on the identifier in their text (NCT number, patent number, EFSA question,
   EC/EU regulation number) instead.
5. Same author + same year = one file silently serving two references. The corroboration axes
   (journal, volume, first page) separate them, which is why corroboration is scored PER
   CANDIDATE during ranking and not stuck on the winner afterwards; a file claimed by more than
   one reference is reported as a collision in its own right.
6. A filename's year can be the ONLINE-FIRST year, not the issue year (a file named with 2009 for
   a paper whose print year is 2010). So the filename year axis allows +/-1 year (and scores lower
   for it) and the file's own text is consulted; the entry's parsed year is never widened.
7. For a record-type reference the identifier in a file's NAME is its identity; the identifier in
   a file's TEXT is a document CITING it. A one-page conference abstract that names a trial number
   once must not outrank the registry JSON whose title is the reference text verbatim. The fix is
   PRECEDENCE, not a weight: a filename identifier is a hard tier above a text mention, the PDF
   preference is dropped entirely for a record-type reference, and a file that only mentions the
   identifier is reported under "ALSO MENTIONS THIS IDENTIFIER", never as the source. A non-PDF
   source for such a reference is therefore correct and not a gap.
8. Title words are NOT corroboration. In a small store in a narrow field, title-only matches were
   mostly the wrong paper (a topical vocabulary is shared by neighbours). So `title` is a WEAK
   verdict, reported and counted as a finding; exit 0 needs a DOI, a record identifier, a journal,
   volume+first page, or a co-author surname SET. Three corollaries:
   - A co-author surname set is a DIFFERENT, strong axis (three or four surnames of one paper
     co-occurring is not coincidence).
   - A capitalised word is not a surname. An entry with no `, Journal, YEAR,` slot makes the
     author block fall back to the whole title; a name is taken only from a chunk carrying an
     initial, or next to an initials-only chunk.
   - A file winning TWO references on the title axis alone is not a tie to arbitrate: a shared
     topical vocabulary means NEITHER match is sound, so both sources are withdrawn.

Also: `entry_year` must not take the last 4-digit number in the entry. RSC style is
`..., Journal, YEAR, VOLUME, PAGES`, so `..., 2022, 10, 1974-1982.` would parse as the year 1974.
It anchors on the `, YEAR,` slot before the volume.
"""
import argparse
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ref_pdf_locate as rpl  # noqa: E402  (filename matching + DOI slug convention live there)

TEXTY = {".xml", ".html", ".htm", ".txt", ".json", ".ris", ".csl", ".md"}
DOCY = {".docx", ".doc"}
PDFY = {".pdf"}

# Identifiers that key a reference which has no author and no year (trap 4).
IDENT_RES = (
    re.compile(r"NCT\d{8}"),                                        # ClinicalTrials.gov
    re.compile(r"\b(?:WO|US|EP|CN|JP|KR|CA|AU)\s?\d{6,}\s?[A-Z]\d?\b"),   # patent publication no.
    re.compile(r"EFSA[-\s]?Q[-\s]?\d{4}[-\s]?\d{3,6}", re.I),       # EFSA question number
    re.compile(r"\((?:EC|EU)\)\s*No\.?\s*\d{1,4}/\d{4}"),           # EC/EU regulation
)
SI_RE = re.compile(r"_SI\b|supplement|supporting", re.I)

#: Typographic dashes a publisher's PDF uses where a bibliography uses ASCII "-", plus the
#: zero-width characters PDF extraction leaves behind. A PMC PDF may print a hyphenated surname
#: with U+2010 HYPHEN, so a word-boundary search for the ASCII-hyphenated name finds nothing in a
#: file that IS that paper.
#: A stored filename carried U+2010 too (trap 6).
DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−﹘﹣－"), "-")
ZERO_WIDTH = dict.fromkeys(map(ord, "­​‌‍⁠﻿"), None)

#: Corroboration axes, strongest first, with the score each contributes. The bonus is the MAX of
#: the axes that fire, never their sum, so a weak axis cannot add up to a strong verdict.
#: Note what is NOT an axis: an identifier found only in a file's TEXT. That file cites the record,
#: it is not the record (trap 7).
CORRO_SCORE = {"doi": 8, "identifier": 8, "volume+page": 7, "coauthors": 5, "journal": 3,
               "title": 3}
CORRO_ORDER = ("doi", "identifier", "volume+page", "coauthors", "journal", "title")
#: Axes that can carry an identification on their own. `title` cannot (trap 8): in practice most
#: title-only matches are the wrong paper, so a title-only match is WEAK -- reported, and a finding, never a
#: pass. A co-author surname SET is a different axis and does carry one.
STRONG_AXES = frozenset({"doi", "identifier", "volume+page", "coauthors", "journal"})
#: Penalty when the entry states a volume AND a first page, the file yields text, and NEITHER
#: appears in it. This is what separates two same-journal, same-author, same-year papers
#: (an entry vs `Doe_2024_topic-a.pdf`, where the journal axis fires on both).
CONTRADICTED_PENALTY = -3

STOP = set("""a an and the of for from with to in on by as at or via using use used study
studies review new novel its their this that into over under between high low more most
production producing produced enzymatic enzyme analysis effect effects""".split())


def unify(s: str) -> str:
    """Fold every dash variant to ASCII '-' and drop zero-width characters."""
    return s.translate(DASHES).translate(ZERO_WIDTH)


def deaccent(s: str) -> str:
    s = unify(s)
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", deaccent(s)).strip()


def word_in(needle: str, haystack: str, prepared: bool = False) -> bool:
    """Word-boundary, case-insensitive, accent- and dash-insensitive containment (trap 3).

    `prepared=True` means the haystack already went through `norm` (as every file text has), which
    skips a translate pass over up to 400 kB on every one of thousands of calls.
    """
    if not needle:
        return False
    hay = haystack if prepared else unify(haystack)
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(unify(needle)) + r"(?![A-Za-z0-9])",
                     hay, re.I) is not None


# ---------------------------------------------------------------- manuscript side
def accept_paragraphs(docx: Path) -> list[str]:
    """Paragraph texts with tracked deletions dropped and field codes stripped (accept view)."""
    with zipfile.ZipFile(docx) as z:
        x = z.read("word/document.xml").decode("utf-8")
    x = re.sub(r"<w:del\b[^>]*>.*?</w:del>", "", x, flags=re.S)
    x = re.sub(r"<w:fldData\b.*?</w:fldData>|<w:instrText\b.*?</w:instrText>", "", x, flags=re.S)
    out = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", p)).strip()
           for p in re.findall(r"<w:p\b.*?</w:p>", x, flags=re.S)]
    return [p for p in out if p]


HEADING_RE = re.compile(r"^\s*(?:\d+\.?\s*)?references?(?:\s+list)?\s*:?\s*$", re.I)


def reference_entries(paras: list[str]) -> dict[int, str]:
    """`{number: entry text}` from the formatted reference list.

    Every "References" heading is tried, each run stopping at the next such heading, and the one
    yielding the most numbered entries wins: the word also appears in a running head, a TOC line
    or an SI heading, and taking the first hit would parse those few lines as the whole list.
    """
    best: dict[int, str] = {}
    for i, p in enumerate(paras):
        if not HEADING_RE.match(p):
            continue
        entries: dict[int, str] = {}
        for q in paras[i + 1:]:
            if HEADING_RE.match(q):
                break
            m = re.match(r"^(\d+)\s*[.)]\s*(.+)$", q)
            if not m:
                continue
            n = int(m.group(1))
            if n in entries:
                continue
            entries[n] = m.group(2).strip()
        if len(entries) > len(best):
            best = entries
    return best


#: A parsed "reference list" must look like one. Pointed at a long document, the parser can latch onto
#: non-bibliographic numbered text (EndNote RecNums, equation or section numbers) and return
#: entries spanning an implausible range, then report references as sourceless -- output that reads as a finding
#: and is meaningless. A real list is dense and starts at 1 (for example 50 entries, 1..50,
#: density 1.0), so a sparse or non-1-based numbering is the
#: case where the tool cannot tell WHICH numbered thing it found: that is BLIND, never a finding.
MIN_LIST_DENSITY = 0.5


AY_ENTRY_RE = re.compile(r"^[A-ZÀ-ɏ][\w'‐-―-]+,\s*[A-Z]\.")


def unnumbered_list_hint(paras: list[str]) -> str | None:
    """Did we find a References heading followed by an UNNUMBERED (author-year) bibliography?

    A manuscript in Harvard style parses no list, because the gate needs numbered entries
    (`Doe, J.C.S., Roe, M.L.H., ... 2021. ...`). BLIND is the right verdict -- this gate
    keys every record on its number -- but "no numbered reference list" alone reads like a parse
    bug on a manuscript whose list is perfectly fine, so say which it is.
    """
    for i, p in enumerate(paras):
        if not HEADING_RE.match(p):
            continue
        after = paras[i + 1:i + 9]
        hits = sum(1 for q in after if AY_ENTRY_RE.match(q) and re.search(YEAR_RE, q))
        if hits >= 3:
            return (f"a 'References' heading was found with an UNNUMBERED, author-year "
                    f"(Harvard) bibliography after it, e.g. {after[0][:60]!r}. This gate keys "
                    f"each record on its list NUMBER and handles numbered lists only")
    return None


def list_implausible(entries: dict[int, str]) -> str | None:
    """Reason this numbering cannot be a reference list, or None if it can be.

    Only sparsity and a sub-1 start are screened. A "must start at 1" rule was tried and dropped:
    it is true of a whole bibliography but false of a legitimate partial audit (one chapter, one
    section, a single entry), and the failure is caught by sparsity anyway. A list of one
    or two entries therefore cannot be screened here at all -- for those the heading match in
    `reference_entries` is the only guard, so say BLIND is not claimed rather than that the list
    was verified.
    """
    if not entries:
        return "no numbered reference list parsed from the docx"
    lo, hi, n = min(entries), max(entries), len(entries)
    if lo < 1:
        return (f"the parsed numbering starts at {lo}, and a reference list starts at 1 -- "
                f"this is some other numbered text ({n} items, {lo}..{hi})")
    span = hi - lo + 1
    if n / span < MIN_LIST_DENSITY:
        return (f"the parsed numbering is too sparse to be a reference list: {n} items spread "
                f"over {span} numbers ({lo}..{hi}), density {n / span:.3f} < "
                f"{MIN_LIST_DENSITY} -- the parser matched non-bibliographic numbered text")
    return None


def fmt_numbers(nums: list[int], show: int = 6) -> str:
    """Bounded rendering of a number list: a flood of ~800 gaps made the report unreadable."""
    if len(nums) <= show + 2:
        return str(nums)
    head = ", ".join(str(n) for n in nums[:show])
    return f"[{head}, ... +{len(nums) - show} more, range {min(nums)}..{max(nums)}]"


INITIALS = re.compile(r"^(?:[A-Z]\.\s*[-‐-―]?\s*)+$")
PLACEHOLDER = re.compile(r"^(?:author|anonymous|n\.?a\.?)$", re.I)


def surname_candidates(entry: str) -> list[str]:
    """Every plausible family-name token of the FIRST author.

    A *list*, not one name, because three shapes break a single-name read:
      - a compound surname -- "Y. Vega Lopez" is filed as `Vega_2020_...`, so the last
        token alone ("Lopez") never matches;
      - a particle surname -- "van der Meer" is filed closed up as `vanderMeer_2020_...`;
      - an institutional author -- "R.-C. a. W. Acme4" is filed as `Acme4_2015_...`.
    Taking the first comma/`and`-delimited chunk and keeping every non-initial token covers all
    three. Earlier versions first truncated the entry at the journal name with a regex containing
    `J\\.`, which matched the leading initial of "J. Doe" and erased the whole author block --
    that bug reported references as sourceless when a file was sitting in the store.
    """
    first = re.split(r"\s+and\s+|,", entry.strip())[0].strip()
    out = []
    for t in first.split():
        if INITIALS.match(t):
            continue
        # digits stay: an institutional author can carry one ("Acme4" is filed as Acme4_2015_...)
        t2 = re.sub(r"[^A-Za-z0-9À-ɏ'\-]", "", t)
        if len(t2) > 1 and not PLACEHOLDER.match(t2):
            out.append(t2)
    if len(out) > 1:
        out.append("".join(out))          # the particle surname a filename writes closed up
    return sorted(dict.fromkeys(out), key=len, reverse=True)   # compound before its parts


def name_forms(name: str) -> list[str]:
    """Spellings a stored filename or a publisher's PDF may use for one name.

    `45_Sjberg_2005.pdf` holds Sjoeberg with the diaeresis character DELETED, not
    transliterated, so the usual NFKD fold to "Sjoberg" does not match it. Both forms are tried.
    """
    folded = deaccent(name)                                   # Sjoeberg -> Sjoberg
    squeezed = re.sub(r"[^\x00-\x7F]", "", name)              # Sjoeberg -> Sjberg
    bare = re.sub(r"[^A-Za-z]", "", folded)                   # drop hyphens/apostrophes
    return [f for f in dict.fromkeys([name, folded, squeezed, bare]) if len(f) > 1]


YEAR_RE = r"(?:19[5-9]\d|20[0-3]\d)"


def entry_year(entry: str) -> str | None:
    """The publication year, which is NOT simply the last 4-digit number in the entry.

    RSC style is `..., Journal, YEAR, VOLUME, PAGES.`, so a first page in the 1900s or 2000s reads
    as a year to a naive scan. `..., 2022, 10, 1974-1982.` would parse as the year
    1974, which then matched a 1974 paper that is not in this store and refuted a correct match.
    Anchor on the `, YEAR,` slot that precedes the volume, and only fall back to a bare scan when
    that slot is absent (books, reports, patents).
    """
    m = re.search(r",\s*(" + YEAR_RE + r")\s*,", entry)
    if m:
        return m.group(1)
    m = re.search(r"(?<![A-Za-z0-9])(" + YEAR_RE + r")(?![A-Za-z0-9])", entry)
    return m.group(1) if m else None


def entry_doi(entry: str) -> str | None:
    m = re.search(r"10\.\d{4,9}/[^\s,;)\]]+", entry)
    return m.group(0).rstrip(".") if m else None


def entry_identifiers(entry: str) -> list[str]:
    """Record identifiers (trap 4), in the order the patterns are declared."""
    out = []
    for cre in IDENT_RES:
        out.extend(m.group(0) for m in cre.finditer(entry))
    return list(dict.fromkeys(out))


def journal_bits(entry: str):
    """(journal-ish tokens, volume, first page) from an RSC-style `Journal, YEAR, VOL, PAGES`.

    The 60-character ceiling on the journal name is deliberate: at 40 it missed
    `Journal of the Science of Food and Agriculture` (46 characters), which left the reference with
    no corroboration axis at all and reported it as UNCORROBORATED although its file was correct.
    """
    m = re.search(r",\s*([A-Z][A-Za-z.\s&]{3,60}?),\s*(" + YEAR_RE + r"),\s*(\d+)\s*,\s*([\dA-Za-z]+)",
                  unify(entry))
    if not m:
        return [], None, None
    jrn = [t for t in re.split(r"[.\s]+", m.group(1)) if len(t) > 3]
    return jrn, m.group(3), m.group(4)


def author_block(entry: str) -> str:
    """The entry text before its `, Journal, YEAR,` slot (or before the first year)."""
    m = re.search(r",\s*[A-Z][A-Za-z.\s&]{3,60}?,\s*" + YEAR_RE + r",", unify(entry))
    if m:
        return entry[:m.start()]
    m = re.search(r"(?<![A-Za-z0-9])" + YEAR_RE, unify(entry))
    return entry[:m.start()] if m else entry


def coauthor_surnames(entry: str) -> list[str]:
    """Every author surname in the entry, first author included, in order.

    A co-author SET is far stronger evidence than a topical word: three or four surnames of one
    paper co-occurring in a file is not a coincidence, whereas `chemicals`/`biomass` are shared by
    most papers in a narrow field (trap 8). Both used to arrive through `title_words`, which is
    why one axis had a 2-of-5 hit rate while part of it was sound.

    A capitalised word is NOT a surname. A report entry
    (`R.-C. a. W. Acme, From Feedstock to Products. Final report for
    the Example Agency...`) has no `, Journal, YEAR,` slot, so the author block fell back to
    everything before the first year -- the whole title -- and this function returned
    `From, Feedstock, Products, Final, Example, Agency`, corroborating the reference on title-case
    TITLE WORDS through the very axis that exists to be stronger than title words. A name is
    therefore only taken from a comma/`and`-delimited chunk that carries an initial (`V.`), or that
    sits next to an initials-only chunk (Harvard's `Albuquerque, J.C.S.`).
    """
    chunks = re.split(r",|\s+and\s+|\s+&\s+", author_block(entry))
    only_init = [bool(re.fullmatch(r"\s*(?:[A-Z]\.\s*[-‐-―]?\s*)+", c)) for c in chunks]
    # `V.` (RSC/Harvard) or a bare trailing `Z` (Vancouver `Lin Z, Akin H`, no periods)
    has_init = [bool(re.search(r"(?<![A-Za-z])[A-Z]\.", c)
                     or re.search(r"(?<![A-Za-z])[A-Z]\s*$", c)) for c in chunks]
    out = []
    for i, chunk in enumerate(chunks):
        near = (has_init[i]
                or (i + 1 < len(chunks) and only_init[i + 1])
                or (i > 0 and only_init[i - 1]))
        if not near:
            continue
        for w in chunk.split():
            if INITIALS.match(w):
                continue
            w2 = re.sub(r"[^A-Za-z0-9À-ɏ'\-]", "", w)
            if len(w2) > 2 and w2[:1].isupper() and not PLACEHOLDER.match(w2):
                out.append(w2)
    return list(dict.fromkeys(out))


def title_words(entry: str) -> list[str]:
    """Distinctive long words from the entry between the first author and the `, YEAR,` slot.

    RSC style omits titles, so for a plain journal reference this yields the CO-AUTHOR surnames
    and the journal words rather than a title, and for a book, report, patent or web record it
    yields the real title words. Both are usable as a weak third axis, which is why the result is
    not filtered down to titles: on a long list several references corroborate on this axis alone
    and all are correct (for example on `alpha,beta,gamma,delta` or `acme,feedstock,products,final`).
    Three or more are required before it counts, because any one of them
    can occur in an unrelated paper.

    The absence of a capitalisation filter here is DELIBERATE. An
    earlier version filtered capitalised words to leave only title words, which is what the name
    suggests -- but it ran after `.lower()`, so it never removed anything, and the accidental
    behaviour is what makes this axis work. Restoring the "intended" filter turns those four
    corroborated references into four false UNCORROBORATED findings. Do not "fix" it.
    """
    body = re.sub(r"^(?:[A-Z][\w.'\-]*\.?\s*)+?,\s*", "", entry)
    body = re.split(r",\s*" + YEAR_RE + r",", body)[0]
    ws = [deaccent(w).lower().strip(".,;:()[]") for w in body.split()]
    return [w for w in ws if len(w) > 4 and w not in STOP][:14]


def ident_key(s: str) -> str:
    """Fold to letters+digits, upper case, so `WO 2020000001 A1` == `WO2020000001A1`."""
    return re.sub(r"[^A-Za-z0-9]", "", s).upper()


def filename_years(name: str) -> list[str]:
    """Years in a filename. `\\b` is useless here: `_` is a word character, so `_2015.` has no
    word boundary before the digits. Same custom boundary class as `word_in`."""
    return re.findall(r"(?<![A-Za-z0-9])(" + YEAR_RE + r")(?![A-Za-z0-9])", unify(name))


# ---------------------------------------------------------------- store side
def store_files(dirs: list[Path]) -> list[Path]:
    """Flat listing of every configured store directory (subfolders skipped)."""
    out: list[Path] = []
    for d in dirs:
        if not d.is_dir():
            continue
        out.extend(p for p in d.iterdir()
                   if p.is_file() and p.suffix.lower() in (PDFY | TEXTY | DOCY))
    return sorted(out, key=lambda p: (p.name.lower(), str(p)))


def file_text(p: Path, pages: int = 3) -> str:
    """First pages / first 400 kB as `norm`-ed plain text; unreadable returns "" (never fatal)."""
    suf = p.suffix.lower()
    try:
        if suf in PDFY:
            import fitz
            with fitz.open(p) as d:
                t = "".join(d[i].get_text() for i in range(min(pages, d.page_count)))
            return norm(re.sub(r"-\s+", "", t))
        if suf in TEXTY:
            raw = p.read_text(encoding="utf-8", errors="replace")[:400_000]
            return norm(re.sub(r"<[^>]+>", " ", raw))
        if suf in DOCY:
            with zipfile.ZipFile(p) as z:
                x = z.read("word/document.xml").decode("utf-8", "replace")
            return norm(re.sub(r"<[^>]+>", " ", x))[:400_000]
    except Exception:
        return ""
    return ""


def file_info(p: Path) -> dict:
    """Everything read off one store file once, so the hot loop never re-scans 400 kB."""
    text = file_text(p)
    return {"text": text, "lower": text.lower(), "identkey": ident_key(text),
            "namekey": ident_key(p.name), "years": filename_years(p.name)}


def ay_token_hit(filename: str, surname: str, year: str) -> bool:
    """`Author_Year` as a whole token in the filename, via `ref_pdf_locate.match_names`.

    That matcher is the stricter of the two filename tests (it demands the surname and the year
    ADJACENT and token-anchored, so `Lisauer_2004` does not answer "Sauer 2004"), and it is the
    one the store's naming convention is documented against -- so it is called, not re-written.
    It only considers `.pdf` names, so a non-PDF source is offered to it under a `.pdf` stem.
    """
    if not surname or not year:
        return False
    probe = Path(filename).stem + ".pdf"
    for form in name_forms(surname):
        try:
            if rpl.match_names([probe], {"kind": "ay", "author": form, "year": year}):
                return True
        except re.error:
            continue
    return False


def doi_slug_in_name(doi: str, filename: str) -> bool:
    """The `Author_Year_<DOI with each / replaced by _>.pdf` convention of a typical store."""
    return bool(doi) and rpl.doi_slug(doi) in filename.lower()


#: The record dict is a PUBLISHED INTERFACE: `evaluate()`, `corroborate()` and `audit()` are
#: imported by other tools, which build their own record dicts. Every record
#: field is therefore OPTIONAL and read through `normalize_record`; adding a field must not break a
#: caller that does not set it, and making one REQUIRED is a breaking change that has to update
#: those callers in the same commit.
#: (`score(rec, path, text)` -> `evaluate(rec, path, info)` + `file_info(p)`, then the `coauthors`
#: axis), and the second time it broke most of the test suite with a bare KeyError.
RECORD_DEFAULTS = {
    "surnames": (), "year": None, "doi": None, "identifiers": (), "journal": (),
    "volume": None, "first_page": None, "coauthors": (), "title_words": (),
    "record_type": False,
}


def normalize_record(rec: dict) -> dict:
    """A record with every optional field present. Absent field = that axis does not fire."""
    if all(k in rec for k in RECORD_DEFAULTS):
        return rec
    out = dict(RECORD_DEFAULTS)
    out.update(rec)
    return out


VOLUME_PAGE_WINDOW = 80   # characters between a volume and a first page that belong to one citation line


def volume_page_together(vol: str, page: str, text: str) -> bool:
    """Is this volume printed NEAR this first page, or is the page number long enough to be distinctive?

    Two short numbers are in any paper by coincidence. A reference such as
    `Doe 2022, J. Sample Sci. 73, 14` could be reported `CORROBORATED by volume+page` on another
    2022 paper's file, because a "73" and a "14" both occur somewhere in its first pages; the cited
    paper was not in the store at all. A journal prints the two on one line of the article header
    (`2022, 73:14-21`), so the axis now needs them within VOLUME_PAGE_WINDOW characters -- unless the
    first page has five or more digits (an article number such as 123456), which does not recur by chance.
    The caller waives this when the FILENAME carries the first author's surname: an Elsevier header
    prints `Volume 31, Number 1` far from the page number, and demanding adjacency there dropped a
    correctly named file (Weber_2014) to UNCORROBORATED.
    """
    if len(page) >= 5:
        return True
    vs = [m.start() for m in re.finditer(rf"(?<![0-9]){re.escape(vol)}(?![0-9])", text)]
    ps = [m.start() for m in re.finditer(rf"(?<![0-9]){re.escape(page)}(?![0-9])", text)]
    return any(abs(a - b) <= VOLUME_PAGE_WINDOW for a in vs for b in ps)


def filename_claims(rec: dict, path: Path, info: dict) -> bool:
    """Does the file's NAME claim this reference: the first author's surname, and no contradicting year.

    A filename year more than one off the entry's year contradicts it (online-first vs issue year is
    the only tolerated gap, trap 6); a name with no year at all does not contradict. With the surname alone, `Doe 2022` leaned on `Doe_2025_...pdf`, another Doe's paper, through the
    journal axis.
    """
    if not any(word_in(f, path.name) for c in rec["surnames"] for f in name_forms(c)):
        return False
    yr, fy = rec["year"], info.get("years") or []
    if yr and fy and str(yr).isdigit():
        return any(str(y).isdigit() and abs(int(y) - int(yr)) <= 1 for y in fy)
    return True


def corroborate(rec: dict, path: Path, info: dict, deep: bool = True):
    """Which independent axes say this file IS this reference.

    Returns (axes, why, contradicted). `axes` is every axis that fired; the caller takes the
    strongest. An author+year hit is deliberately NOT an axis -- it is the evidence being checked.
    """
    rec = normalize_record(rec)
    axes, why = [], []
    doi = rec["doi"]
    if doi and (doi.lower() in info["lower"] or doi_slug_in_name(doi, path.name)):
        axes.append("doi")
        why.append(f"DOI {doi}")
    # Trap 7: the identifier in the FILENAME is the file's identity; the identifier in the TEXT is
    # a mention, i.e. a document that CITES the record. Only the former corroborates.
    mentions = False
    for ident in rec["identifiers"]:
        k = ident_key(ident)
        if not k:
            continue
        if k in info["namekey"]:
            axes.append("identifier")
            why.append(f"identifier {ident} in filename")
            break
        if k in info["identkey"]:
            mentions = True
    contradicted = False
    if deep and info["text"]:
        vol, page = rec["volume"], rec["first_page"]
        # the file's own NAME claiming this author is a second signal; the two weakest text axes
        # (volume+page as loose numbers, the journal name) lean on it
        named = filename_claims(rec, path, info)
        if vol and page:
            hv = word_in(vol, info["text"], True)
            hp = word_in(page, info["text"], True)
            # without the name, the two numbers must stand together, or they are two numbers that
            # any paper contains
            if hv and hp and (named or volume_page_together(vol, page, info["text"])):
                axes.append("volume+page")
                why.append(f"vol {vol} p{page}")
            elif not hv and not hp:
                # the file states neither the volume nor the first page of this entry
                contradicted = True
        # A journal name is in every paper that CITES that journal. It says "this file is that
        # reference" only together with the filename's own author claim (once the
        # loose volume+page hit was closed, `Doe 2022, J. Sample Sci.` was still reported
        # corroborated "by journal" on another first author's 2022 paper).
        if rec["journal"] and named and any(word_in(deaccent(j).lower(), info["text"], True)
                                            for j in rec["journal"]):
            axes.append("journal")
            why.append("journal " + "/".join(rec["journal"][:2]))
        # two or more surnames OTHER than the first author's: the first author is already paid for
        # by the base score, so counting it here would be double-dipping
        co = [c for c in rec["coauthors"] if word_in(c, info["text"], True)]
        if len(co) >= 2:
            axes.append("coauthors")
            why.append("co-authors " + ",".join(co[:4]))
        tw = [w for w in rec["title_words"] if word_in(w, info["text"], True)]
        if len(tw) >= 3:
            axes.append("title")
            why.append("title words " + ",".join(tw[:4]))
    return axes, "; ".join(why), contradicted, mentions


def evaluate(rec: dict, path: Path, info: dict, deep_floor: int = 3):
    """(score, strongest axis, why, contradicted, tier, mentions_identifier) for one pair.

    `tier` is a HARD precedence, applied before the score: for a record-type reference, a file
    carrying the identifier in its own name outranks every file that merely mentions it, whatever
    the scores say (trap 7). A weight could be out-competed; a tier cannot.

    `rec` is the published record interface (see `RECORD_DEFAULTS`): every field is optional, so a
    caller outside this module keeps working when a new axis is added.
    """
    rec = normalize_record(rec)
    name, yr = path.name, rec["year"]
    cands = rec["surnames"]
    s = 0
    if any(word_in(f, name) for c in cands for f in name_forms(c)):
        s += 4
    if yr:
        fy = info["years"]
        if yr in fy:
            s += 3
        elif any(abs(int(y) - int(yr)) == 1 for y in fy):
            s += 2          # online-first vs issue year (trap 6); never widen the entry's year
        if any(ay_token_hit(name, c, yr) for c in cands):
            s += 2          # surname and year adjacent, not merely both present somewhere
    if any(word_in(f, info["text"], True) for c in cands for f in name_forms(c)):
        s += 2
    if yr and word_in(yr, info["text"], True):
        s += 1
    if SI_RE.search(name):
        s -= 3              # an SI / supplement file is a companion, never the source of record
    if path.suffix.lower() == ".pdf" and not rec["record_type"]:
        # A PDF wins a tie against the same paper's XML/HTML dump -- but NOT for a record-type
        # reference: a registry record, patent or regulatory opinion is authoritative in whatever
        # format it was captured, and preferring a PDF there picks the citing paper by
        # construction (trap 7).
        s += 1

    # The expensive axes run only for a plausible candidate; DOI and identifier are cheap and
    # always run, because they are the axes that rescue a file whose NAME says nothing.
    axes, why, contra, mentions = corroborate(rec, path, info, deep=s >= deep_floor)
    if axes:
        s += max(CORRO_SCORE[a] for a in axes)
    if contra:
        s += CONTRADICTED_PENALTY
    best = next((a for a in CORRO_ORDER if a in axes), None)
    tier = 0 if (rec["record_type"] and best == "identifier") else 1
    return s, best, why or "author+year only", contra, tier, mentions


# ---------------------------------------------------------------- store resolution
def resolve_store(paper: str | None, refs: list[Path], docx: Path):
    """(dirs, how) or (None, reason). `refs` wins; else the profile; else detect from the docx."""
    if refs:
        missing = [str(d) for d in refs if not d.is_dir()]
        if missing:
            return None, f"--refs path is not a directory: {', '.join(missing)}"
        return refs, "--refs"
    try:
        import paper_profile as pp
    except SystemExit as e:                      # PyYAML absent
        return None, str(e)
    pid = paper
    if pid is None:
        pid = pp.detect(docx)
        if pid is None:
            try:
                have = ", ".join(sorted(pp.load_all()))
            except SystemExit as e:
                return None, str(e)
            return None, (f"no paper profile owns {docx}; pass --paper <id> or --refs <dir> "
                          f"(profiles: {have})")
    try:
        prof = pp.load(pid)
    except KeyError as e:
        return None, str(e)
    dirs = pp.resolve_sub(prof, "refs_dirs") or []
    dirs = [d for d in dirs if d.is_dir()]
    if not dirs:
        return None, (f"reference store of profile {pid!r} not resolvable "
                      f"(refs_dirs={prof.get('refs_dirs')})")
    return dirs, f"--paper {pid}"


def audit(docx: Path, dirs: list[Path], min_score: int = 6):
    """The whole measurement as data. Returns None for BLIND; callers decide the exit code."""
    paras = accept_paragraphs(docx)
    entries = reference_entries(paras)
    bad = list_implausible(entries)
    if bad:
        return {"blind": unnumbered_list_hint(paras) or bad if not entries else bad}
    files = store_files(dirs)
    if not files:
        return {"blind": f"no readable source files in {', '.join(str(d) for d in dirs)}"}
    info = {p: file_info(p) for p in files}
    multi = len(dirs) > 1
    label = {p: (f"{p.parent.name}/{p.name}" if multi else p.name) for p in files}

    lo, hi = min(entries), max(entries)
    records = []
    for n in sorted(entries):
        e = entries[n]
        cands = surname_candidates(e)
        jrn, vol, page = journal_bits(e)
        allnames = coauthor_surnames(e)
        firstset = {deaccent(c).lower() for c in cands}
        others = [c for c in allnames if deaccent(c).lower() not in firstset]
        namewords = {deaccent(c).lower() for c in allnames}
        rec = {"n": n, "surnames": cands, "surname": cands[0] if cands else None,
               "year": entry_year(e), "doi": entry_doi(e),
               "identifiers": entry_identifiers(e), "journal": jrn, "volume": vol,
               "first_page": page, "coauthors": others,
               # topical words only: an author surname is the `coauthors` axis, not this one
               "title_words": [w for w in title_words(e) if w not in namewords], "entry": e,
               # a record-type reference IS the record (trial registration, patent, EFSA opinion)
               "record_type": bool(entry_identifiers(e))}
        scored = [(evaluate(rec, p, info[p]), p) for p in files]
        # tier first: a hard precedence the score cannot override (trap 7)
        ranked = sorted(scored, key=lambda t: (t[0][4], -t[0][0], label[t[1]]))
        best = [(v, p) for v, p in ranked if v[0] >= min_score]
        rec["candidates"] = [{"file": label[p], "score": v[0], "corroborated_by": v[1],
                              "why": v[2], "tier": v[4]} for v, p in best[:4]]
        if best:
            (sc, axis, why, _contra, tier, _m), p = best[0]
            rec.update(source=label[p], source_path=str(p),
                       source_kind=p.suffix.lower().lstrip("."), score=sc,
                       corroborated_by=axis, corroboration=why,
                       # a tie is only a tie inside the same tier
                       ambiguous=(len(best) > 1 and best[0][0][4] == best[1][0][4]
                                  and best[0][0][0] == best[1][0][0]))
        else:
            rec.update(source=None, source_path=None, source_kind=None, score=None,
                       corroborated_by=None, corroboration=None, ambiguous=False)
        # files that merely cite the record: kept as a labelled note, never offered as the source
        rec["also_mentions"] = [label[p] for v, p in scored
                                if v[5] and label[p] != rec["source"]]
        # keyed = the matcher had something to work with at all (trap 4: an identifier is enough)
        rec["keyed"] = bool((cands and rec["year"]) or rec["doi"] or rec["identifiers"])
        # advisory only, crude by construction and known to produce false positives: the entry's
        # year is nowhere in the file's opening pages. Reported ONLY for a match nothing
        # corroborated, where it is the one extra hint that the match is wrong.
        rec["year_absent_from_file"] = bool(
            rec["source"] and not rec["corroborated_by"] and rec["year"]
            and info[Path(rec["source_path"])]["text"]
            and not word_in(rec["year"], info[Path(rec["source_path"])]["text"], True))
        records.append(rec)

    claims: dict[str, list[int]] = {}
    for r in records:
        if r["source"]:
            claims.setdefault(r["source"], []).append(r["n"])

    # 🔴 A file that wins two references on the TITLE axis alone is not evidence that one of them
    # must yield -- it is evidence that NEITHER match is sound (trap 8: two references
    # both took the same file, which one of them does not cite at all).
    # Those sources are withdrawn rather than arbitrated.
    weak_collisions = {}
    byn = {r["n"]: r for r in records}
    for f, ns in claims.items():
        if len(ns) > 1 and all(byn[n]["corroborated_by"] == "title" for n in ns):
            weak_collisions[f] = ns
            for n in ns:
                byn[n].update(source=None, source_path=None, source_kind=None,
                              corroborated_by=None, ambiguous=False,
                              withdrawn=f"title-only match also claimed by references {ns}")
    if weak_collisions:
        claims = {}
        for r in records:
            if r["source"]:
                claims.setdefault(r["source"], []).append(r["n"])
    used = set(claims)
    return {
        "docx": str(docx), "refs": [str(d) for d in dirs],
        "n_pdf": sum(1 for p in files if p.suffix.lower() == ".pdf"),
        "n_other": sum(1 for p in files if p.suffix.lower() != ".pdf"),
        "first": lo, "last": hi,
        "unparsed_numbers": [n for n in range(lo, hi + 1) if n not in entries],
        "collisions": {f: ns for f, ns in claims.items() if len(ns) > 1},
        "weak_collisions": weak_collisions,
        "orphans": [{"file": label[p], "si_companion": bool(SI_RE.search(p.name))}
                    for p in files
                    if p.suffix.lower() == ".pdf" and label[p] not in used],
        # non-PDF files no reference claims. Listing them in full is noise (an XML superseded by
        # an acquired PDF is normal), but they must not be INVISIBLE: trap 5 was found because a
        # file belonging to nothing was visible beside a reference wrongly called sourced.
        "orphan_other": [label[p] for p in files
                         if p.suffix.lower() != ".pdf" and label[p] not in used],
        "records": records,
    }


def report(res: dict, out_json: Path | None = None) -> int:
    recs = res["records"]
    have = [r for r in recs if r["source"]]
    gone = [r for r in recs if not r["source"]]
    weak = [r for r in have if not r["corroborated_by"]]
    titleonly = [r for r in have if r["corroborated_by"] == "title"]
    firm = [r for r in have if r["corroborated_by"] in STRONG_AXES]
    nonpdf = [r for r in have if r["source_kind"] != "pdf"]
    amb = [r for r in have if r["ambiguous"]]
    unkeyed = [r for r in recs if not r["keyed"]]
    byaxis: dict[str, int] = {}
    for r in firm:
        byaxis[r["corroborated_by"]] = byaxis.get(r["corroborated_by"], 0) + 1
    orphan_real = [o["file"] for o in res["orphans"] if not o["si_companion"]]
    orphan_si = [o["file"] for o in res["orphans"] if o["si_companion"]]

    print(f"manuscript : {Path(res['docx']).name}")
    for i, d in enumerate(res["refs"]):
        print(f"store {i + 1:<4} : {d}")
    print(f"             {res['n_pdf']} pdf + {res['n_other']} other")
    gapn = res["unparsed_numbers"]
    print(f"references : {len(recs)} parsed, numbers {res['first']}..{res['last']}"
          + (f"  [UNPARSED {len(gapn)}: {fmt_numbers(gapn)}]" if gapn else ""))
    print(f"\nWITH A SOURCE FILE   {len(have)}/{len(recs)}"
          f"      NO SOURCE {len(gone)}      non-PDF source {len(nonpdf)}")
    print(f"  CORROBORATED       {len(firm):>3}   "
          + " / ".join(f"{k} {v}" for k, v in sorted(byaxis.items()) if k in STRONG_AXES))
    print(f"  WEAKLY CORROB.     {len(titleonly):>3}   title words only (weak) "
          f"-- a finding, not a pass")
    print(f"  UNCORROBORATED     {len(weak):>3}   author+year only -- a finding, not a pass")
    print(f"  ambiguous {len(amb)}   file claimed by >1 reference {len(res['collisions'])}"
          + (f"   withdrawn as a title-only collision {len(res.get('weak_collisions') or {})}"
             if res.get("weak_collisions") else ""))
    if not firm and have:
        print("  🔴 NOTHING is corroborated: every matched file rests on a weak axis. Treat the "
              "store as unverified, not as partly covered.")

    if gone:
        print("\n--- NO SOURCE FILE (blocks checking the claim against the source) ---")
        for r in gone:
            tag = "  (record-type reference)" if r["identifiers"] else ""
            print(f"  [{r['n']:>3}] {r['surname']} {r['year']}{tag}")
            if r.get("withdrawn"):
                print(f"        withdrawn: {r['withdrawn']}")
            print(f"        {r['entry'][:150]}")
    if res.get("weak_collisions"):
        print("\n--- WITHDRAWN: one file won several references on title words alone ---")
        print("    (not an arbitration: a shared topical vocabulary means NEITHER is established)")
        for f, ns in sorted(res["weak_collisions"].items()):
            print(f"  {f}  <- references {ns}")
    if titleonly:
        print("\n--- WEAKLY CORROBORATED: title words only, identity NOT established ---")
        for r in titleonly:
            print(f"  [{r['n']:>3}] {r['surname']} {r['year']} -> {r['source']}")
            print(f"        {r['corroboration']}")
    if weak:
        print("\n--- UNCORROBORATED: author+year only, the identity is NOT established ---")
        for r in weak:
            print(f"  [{r['n']:>3}] {r['surname']} {r['year']} -> {r['source']}  (score {r['score']})")
            print(f"        {r['entry'][:120]}")
            if r["year_absent_from_file"]:
                print("        review flag: the entry's year is absent from the file's first "
                      "pages (crude screen, false positives are normal)")
    if res["collisions"]:
        print("\n--- ONE FILE CLAIMED BY SEVERAL REFERENCES (at most one can be right) ---")
        for f, ns in sorted(res["collisions"].items()):
            print(f"  {f}  <- references {ns}")
    if amb:
        print("\n--- AMBIGUOUS (top candidates tie; pick one and rename) ---")
        for r in amb:
            print(f"  [{r['n']:>3}] {r['surname']} {r['year']} -> "
                  f"{[c['file'] for c in r['candidates']]}")
    if nonpdf:
        print("\n--- SOURCE PRESENT BUT NOT A PDF (verifiable; PDF preferred EXCEPT for a "
              "record-type reference, where the captured record IS the source) ---")
        for r in nonpdf:
            print(f"  [{r['n']:>3}] {r['surname']} {r['year']} -> {r['source']}"
                  + ("   (record-type: correct, not a gap)" if r["record_type"] else ""))
    mentioned = [r for r in recs if r.get("also_mentions")]
    if mentioned:
        print("\n--- ALSO MENTIONS THIS IDENTIFIER (documents that CITE the record, not it) ---")
        for r in mentioned:
            print(f"  [{r['n']:>3}] {', '.join(r['also_mentions'][:3])}")
    if unkeyed:
        print("\n--- ENTRY HAS NO author+year, DOI OR IDENTIFIER (matcher cannot key it) ---")
        for r in unkeyed:
            print(f"  [{r['n']:>3}] surname={r['surname']} year={r['year']} | {r['entry'][:110]}")
    if orphan_real or orphan_si:
        print(f"\n--- ORPHAN PDFs (in the store, matched to no reference): "
              f"{len(orphan_real)} + {len(orphan_si)} SI companion(s) ---")
        for nm in orphan_real:
            print("   ", nm)
        for nm in orphan_si:
            print("   ", nm, "(SI companion)")
    if res.get("orphan_other"):
        print(f"    + {len(res['orphan_other'])} non-PDF file(s) claimed by no reference "
              f"(e.g. {', '.join(res['orphan_other'][:3])}) -- see the json for the list")

    if out_json:
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print("\njson ->", out_json)

    # count REFERENCES with a finding, not findings: a placeholder entry is both unkeyed and
    # sourceless, and reporting it twice overstates the defect count
    flagged = ({r["n"] for r in gone} | {r["n"] for r in weak} | {r["n"] for r in titleonly}
               | {r["n"] for r in amb} | {r["n"] for r in unkeyed}
               | {n for ns in res["collisions"].values() for n in ns})
    gaps = len(res["unparsed_numbers"])
    if not flagged and not gaps:
        print("\nRESULT: PASS")
        return 0
    print(f"\nRESULT: FINDINGS ({len(flagged)} reference(s)"
          + (f", {gaps} numbering gap(s)" if gaps else "") + ")")
    return 1


# ---------------------------------------------------------------- self-test
def self_test() -> int:
    res = []

    def check(name, ok):
        res.append((name, bool(ok)))

    check("first author, not last (Alvarez-Brandt)",
          surname_candidates("O. Alvarez-Brandt and V. Bellamy, J. Sample Sci. 12 (2020)")[0]
          == "Alvarez-Brandt")
    check("institutional author keeps its digit (Acme4)",
          surname_candidates("R.-C. a. W. Acme4, From Feedstock to Products, 2015") == ["Acme4"])
    check("particle surname closed up (vanderMeer)",
          "vanderMeer" in surname_candidates("M. van der Meer, J. Sample Eng. (2021)"))
    check("accent-dropped filename form (Sjberg)",
          "Sjberg" in name_forms("Sjöberg"))
    check("U+2010 in a PDF's text still matches the ASCII name",
          word_in("Alvarez-Brandt", "by O. Alvarez‐Brandt and V. Bellamy"))
    check("surname Li does not match Liu/Lin",
          not word_in("Li", "Liu_2019_x.pdf") and not word_in("Li", "34_Lin_2020.pdf")
          and word_in("Li", "34_Li_2015.pdf"))
    check("a short volume and page scattered through another paper do not corroborate (Doe 2022, 73, 14)",
          not volume_page_together("73", "14", "example 2022 ... yield of 73 % was reached ... " + "x " * 60 + "table 14 lists")
          and volume_page_together("73", "14", "journal of sample science 2022, 73:14-21")
          and volume_page_together("28", "123456", "sample journal 28 2025 " + "x " * 80 + " 123456"))
    check("a filename with the surname but a year three off does not claim the reference",
          not filename_claims({"surnames": ["Doe"], "year": "2022"}, Path("Doe_2025_10.1016_x.pdf"), {"years": ["2025"]})
          and filename_claims({"surnames": ["Doe"], "year": "2022"}, Path("Doe_2021_online-first.pdf"), {"years": ["2021"]})
          and filename_claims({"surnames": ["Acme4"], "year": "2015"}, Path("Acme4_feedstock-platform.pdf"), {"years": []})
          and not filename_claims({"surnames": ["Doe"], "year": "2022"}, Path("Roe_2022_x.pdf"), {"years": ["2022"]}))
    check("year is the ', YEAR,' slot, not the first page",
          entry_year("J. Doe, Journal Y, 2022, 10, 1974-1982.") == "2022")
    check("year falls back to a bare scan for a patent/report",
          entry_year("Roe et al., WO1998000001A1, 1998.") == "1998")
    check("filename year found across '_' (no \\b there)",
          filename_years("34_Roe_2015.pdf") == ["2015"])
    check("online-first filename year is within the +/-1 window",
          filename_years("Journal   Sample - 2009 - Zhang - well‐mixed.pdf") == ["2009"])
    check("NCT identifier parsed",
          entry_identifiers("A Study of Compound X. Identifier: NCT01234567") == ["NCT01234567"])
    check("patent number parsed and folded",
          ident_key("WO 2020000001 A1") == "WO2020000001A1"
          and "WO2020000001A1" in [ident_key(i) for i in
                                   entry_identifiers("Roe et al., WO2020000001A1, 2020")])
    check("journal, volume and first page parsed",
          journal_bits("A. Author, A. B. Writer, J. Alpha, 2020, 78, 403-408.")
          == (["Alpha"], "78", "403"))
    check("a long journal name still parses (46 chars)",
          journal_bits("H. Alpha, X. Gamma and L. Delta, Journal of the Science of Food and "
                       "Agriculture, 2022, 103, 1974.")[1:] == ("103", "1974"))
    check("author_year token anchored, not substring",
          ay_token_hit("34_Roe_2015.pdf", "Roe", "2015")
          and not ay_token_hit("Lisauer_2004_x.pdf", "Sauer", "2004"))
    check("doi slug convention matched in filename",
          doi_slug_in_name("10.5555/jx.177.24.7141.1995",
                           "Alder_1995_10.5555_jx.177.24.7141.1995.pdf"))
    check("stale numeric prefix is not a reference number",
          ay_token_hit("34_Poe_2021.pdf", "Poe", "2021")
          and not ay_token_hit("34_Poe_2021.pdf", "Roe", "2015"))
    check("reference heading picks the longest list",
          reference_entries(["References", "1. A. One, 2001.",
                             "References", "1. B. Two, 2002.", "2. C. Three, 2003."]) ==
          {1: "B. Two, 2002.", 2: "C. Three, 2003."})
    for name, ok in res:
        print(f"{'PASS' if ok else 'FAIL'} {name}")
    return 0 if all(ok for _, ok in res) else 1


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("docx", nargs="?", type=Path)
    ap.add_argument("--paper", help="profile id (paper_profile.py list); default: detect from docx")
    ap.add_argument("--refs", type=Path, action="append", default=[],
                    help="explicit store directory, repeatable (overrides the profile)")
    ap.add_argument("--json", dest="out_json", type=Path)
    ap.add_argument("--min-score", type=int, default=6,
                    help="score a candidate must reach to be the source (default 6). Reaching it "
                         "is NOT a pass: a second axis must also corroborate the identity.")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.docx is None:
        ap.error("give the manuscript docx (or --self-test)")

    if not a.docx.is_file():
        print(f"BLIND: {a.docx} not readable")
        return 2
    dirs, how = resolve_store(a.paper, a.refs, a.docx)
    if dirs is None:
        print(f"BLIND: {how}")
        return 2
    try:
        res = audit(a.docx, dirs, a.min_score)
    except (zipfile.BadZipFile, KeyError, OSError) as e:
        print(f"BLIND: {a.docx.name} is not a readable docx ({e.__class__.__name__}: {e})")
        return 2
    if res.get("blind"):
        print(f"BLIND: {res['blind']}")
        return 2
    print(f"store from : {how}")
    return report(res, a.out_json)


if __name__ == "__main__":
    sys.exit(main())
