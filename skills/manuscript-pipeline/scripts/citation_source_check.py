#!/usr/bin/env python3
"""Citation-vs-source gate: does the cited reference PDF carry what the sentence says? (read-only)

For every cited body sentence of a manuscript docx and every reference it cites, compare the
sentence with the FULL TEXT of the reference PDF mechanically and emit a ranked worklist for a
human / verifier agent. It never decides truth; it finds where support is missing
(section_revision_protocol.md Step 1b, writing_voice_extended.md A20e).

Citation forms read: EndNote field codes (ADDIN EN.CITE, RecNum from the field), unformatted
`{Author, Year #RecNum}` markers, and formatted `(Author et al., 2019)` / `Author et al. (2019)`.
Records come from the live EndNote DB (read-only), PDFs from ref_pdf_locate's store order, PDF
text is cached in a local cache directory outside any synced folder.

Flags: PDF_MISSING PDF_NO_TEXT RECORD_NOT_IN_DB NUMBER_NOT_IN_SOURCE KEYWORD_ZERO_HITS
       SECONDARY_HINT HEDGE_IN_SOURCE SCOPE

Exit: 0 no flags | 1 flags | 2 BLIND (docx unreadable, 0 citations parsed, store unresolvable,
every record unresolvable).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

CACHE_DIR = Path.home() / ".cache" / "citation_source_check"

WEIGHTS = {
    "KEYWORD_ZERO_HITS(sibling)": 1,
    "NUMBER_NOT_IN_SOURCE": 5, "KEYWORD_ZERO_HITS": 3, "SCOPE": 3, "SECONDARY_HINT": 3,
    "HEDGE_IN_SOURCE": 3, "RECORD_NOT_IN_DB": 2, "PDF_NO_TEXT": 2, "PDF_MISSING": 1,
}

# ---------------------------------------------------------------- text normalisation
_TRANS = str.maketrans({
    "−": "-", "–": "-", "—": "-", "‐": "-", "‑": "-", "‒": "-",
    " ": " ", " ": " ", " ": " ", " ": " ", " ": " ", " ": " ",
    "‘": "'", "’": "'", "“": '"', "”": '"', "µ": "u", "μ": "u",
    "ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl",
})


def norm(text):
    t = text.translate(_TRANS)
    t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)  # line-break hyphenation
    t = re.sub(r"\s+", " ", t)
    return t


def norm_number(s):
    """'1,000' -> '1000', '0,5' -> '0.5', '+-' dropped; keeps sign off (ranges use '-')."""
    s = s.translate(_TRANS).strip().lstrip("-+")
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"\d+,\d{1,2}", s):
        s = s.replace(",", ".")
    return s


# ---------------------------------------------------------------- docx reading
def _paragraph_text_with_citations(para_xml):
    """Paragraph text; each ADDIN EN.CITE field is replaced by '{EN #n; #m}'."""
    import reference_validator as rv
    out = []
    stack = []  # dicts: instr, phase, en
    for kind, _pos, payload in rv._iter_field_tokens(para_xml):
        if kind == "begin":
            stack.append({"instr": "", "phase": "instr", "en": False})
        elif kind == "instr":
            if stack:
                stack[-1]["instr"] += payload
                stack[-1]["en"] = "ADDIN EN.CITE" in stack[-1]["instr"] and ".DATA" not in stack[-1]["instr"][:40]
        elif kind == "separate":
            if stack:
                stack[-1]["phase"] = "result"
        elif kind == "end":
            if stack:
                f = stack.pop()
                if f["en"]:
                    nums = re.findall(r"<RecNum>(\d+)</RecNum>", f["instr"])
                    if not nums:
                        nums = re.findall(r"<rec-number>(\d+)</rec-number>", f["instr"])
                    seen = []
                    for n in nums:
                        if n not in seen:
                            seen.append(n)
                    if seen and not any(s["en"] for s in stack):
                        out.append("{EN " + "; ".join("#" + n for n in seen) + "}")
        else:  # text
            if any(s["en"] for s in stack):
                continue
            if stack and stack[-1]["phase"] == "instr":
                continue
            out.append(payload)
    return "".join(out)


def read_docx_paragraphs(path):
    import docx_text as dt
    xml = dt.document_xml(path, accept_revisions=True)
    paras = []
    for p in dt._W_P.findall(xml):
        t = _paragraph_text_with_citations(p).strip()
        if t:
            paras.append(t)
    return paras


_REF_HEAD = re.compile(r"^(?:\d+\.?\s*)?(references?|bibliography|literature cited)\s*:?$", re.I)
_HEADING = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+)?[A-Z][^.!?]{2,100}$")


def strip_reference_list(paras):
    idx = [i for i, p in enumerate(paras) if _REF_HEAD.match(p.strip())]
    if idx:
        return paras[:idx[-1]], True
    return paras, False


def is_heading(p):
    return len(p) < 110 and bool(_HEADING.match(p)) and "{" not in p and len(p.split()) <= 14


# ---------------------------------------------------------------- citation parsing
_BRACE = re.compile(r"\{[^{}]*#\d+[^{}]*\}")
_PAREN = re.compile(r"\(([^()]*?\b(?:19|20)\d{2}[a-z]?[^()]*)\)")
_NARR = re.compile(r"\b([A-Z][A-Za-z'\-]+)(?: et al\.?|(?: and| &) [A-Z][A-Za-z'\-]+)? \(((?:19|20)\d{2})[a-z]?\)")
_PART = re.compile(r"^(?:e\.g\.,?\s*|see\s+|cf\.\s*)?([A-Z][A-Za-z'\-]+).*?((?:19|20)\d{2})[a-z]?")


def tokenise(text):
    """Replace every citation with \\x01k\\x01; return (text, [citation dicts])."""
    cites = []

    def put(c):
        cites.append(c)
        return f"\x01{len(cites) - 1}\x01"

    def brace(m):
        s = m.group(0)
        nums = [int(n) for n in re.findall(r"#(\d+)", s)]
        return put({"kind": "recnum", "recnums": nums, "raw": s})

    text = _BRACE.sub(brace, text)

    def paren(m):
        inner = m.group(1)
        refs = []
        for part in inner.split(";"):
            pm = _PART.match(part.strip())
            if pm:
                refs.append((pm.group(1), pm.group(2)))
        if not refs:
            return m.group(0)
        return put({"kind": "ay", "ay": refs, "raw": m.group(0)})

    text = _PAREN.sub(paren, text)

    def narr(m):
        return put({"kind": "ay", "ay": [(m.group(1), m.group(2))], "raw": m.group(0)})

    text = _NARR.sub(narr, text)
    return text, cites


_ABBR = ["et al.", "Fig.", "Figs.", "e.g.", "i.e.", "vs.", "approx.", "Eq.", "Eqs.", "No.", "Ref.",
         "cf.", "ca.", "Tab.", "sp.", "spp.", "St.", "Dr.", "Inc.", "Ltd.", "Co."]


def split_sentences(text):
    t = text
    for a in _ABBR:
        t = t.replace(a, a.replace(".", "\x02"))
    t = re.sub(r"(?<![A-Za-z])([A-Z])\.(?=\s?[A-Za-z])", "\\1\x02", t)  # E. coli, initials
    t = re.sub(r"(?<=\d)\.(?=\d)", "\x02", t)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\x01(\[\"'])", t)
    return [p.replace("\x02", ".").strip() for p in parts if p.strip()]


def cited_sentences(paras):
    """[{section, para, sentence(text with markers removed), cites[]}]"""
    out = []
    section = ""
    for pi, p in enumerate(paras):
        if is_heading(p):
            section = p
            continue
        text, cites = tokenise(p)
        if not cites:
            continue
        sents = split_sentences(text)
        # a marker that follows the full stop belongs to the sentence before it
        for k in range(1, len(sents)):
            m = re.match(r"^((?:\s*\d+)+)\s*(.*)$", sents[k], re.S)
            if m and m.group(2) and sents[k - 1].rstrip().endswith((".", "!", "?")):
                sents[k - 1] += " " + m.group(1)
                sents[k] = m.group(2)
        prev = None
        for s in sents:
            ids = [int(i) for i in re.findall(r"\x01(\d+)\x01", s)]
            plain = re.sub(r"\s*\x01\d+\x01\s*", " ", s).strip()
            plain = re.sub(r"\s+([.,;:])", r"\1", plain)
            if ids and len(re.sub(r"[\W_]", "", plain)) < 3 and prev is not None:
                prev["cites"].extend(cites[i] for i in ids)  # marker-only sentence belongs to previous
                continue
            rec = {"section": section, "para": pi + 1, "sentence": plain,
                   "cites": [cites[i] for i in ids]}
            if ids:
                out.append(rec)
            prev = rec
    return out


# ---------------------------------------------------------------- EndNote records
# Embedded EndNote field parsing (self-contained; no sibling module needed).
import base64
import difflib
import html as _html_mod
from collections import Counter
import types

DOI_FIND = re.compile(r"10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+")


# normalisation
def norm_doi(raw):
    if not raw:
        return None
    m = DOI_FIND.search(raw)
    if not m:
        return None
    return m.group(0).rstrip(".)];,").lower()


def norm_title(t):
    return re.sub(r"[^0-9a-z]+", "", (t or "").lower())


def titles_agree(a, b):
    """Same record, allowing for later edits of the library title (case, punctuation, a tail)."""
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    short, long_ = sorted((na, nb), key=len)
    if len(short) >= 20 and long_.startswith(short):
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.9


def _tag(block, name):
    m = re.search(rf"<{name}\b[^>]*>(?:<style[^>]*>)?(.*?)(?:</style>)?</{name}>", block, re.S)
    return _html_mod.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else None


# citation parsing
def parse_cites(fields):
    """One dict per distinct (db_id, recnum) in EndNote field text (record XML as plain text)."""
    out = {}
    for block in re.findall(r"<Cite\b.*?</Cite>", fields, re.S):
        rn = _tag(block, "RecNum") or _tag(block, "rec-number")
        db = re.search(r'db-id="([^"]+)"', block)
        key = (db.group(1) if db else None, int(rn) if rn and rn.isdigit() else None)
        title = _tag(block, "title")
        doi = norm_doi(_tag(block, "electronic-resource-num"))
        if key in out:
            # the same record cited twice: keep the richer copy
            old = out[key]
            old["title"] = old["title"] or title
            old["doi"] = old["doi"] or doi
            continue
        authors = re.search(r"<author\b[^>]*>(?:<style[^>]*>)?(.*?)(?:</style>)?</author>", block, re.S)
        a1 = _tag(authors.group(0), "author") if authors else _tag(block, "Author")
        out[key] = {"db_id": key[0], "recnum": key[1], "title": title, "doi": doi,
                    "year": _tag(block, "year") or _tag(block, "Year"), "author1": a1}
    return list(out.values())


def cites_from_document_xml(xml):
    """(cites, body_dois, en_field_count) from word/document.xml text."""
    import reference_validator as rv
    instr = "".join(p for kind, _pos, p in rv._iter_field_tokens(xml) if kind == "instr")
    data = ""
    for blob in re.findall(r"<w:fldData\b[^>]*>(.*?)</w:fldData>", xml, re.S):
        try:
            raw = base64.b64decode(re.sub(r"\s", "", blob))
        except ValueError:
            continue
        data += raw.decode("utf-8", "replace")
    cites = parse_cites(instr + "\n" + data)
    # DOIs printed in the visible text only (field instructions are excluded), paragraph by paragraph
    body = set()
    for para in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S):
        text = "".join(p for kind, _pos, p in rv._iter_field_tokens(para) if kind == "text")
        for m in DOI_FIND.finditer(text):
            d = norm_doi(m.group(0))
            if d:
                body.add(d)
    return cites, sorted(body), xml.count("ADDIN EN.CITE")


def read_docx_copy(path, workdir):
    """Copy the docx to a temp directory, then read word/document.xml from the copy."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"{path.name} missing")
    if path.stat().st_size >= MAX_DOCX_BYTES:
        raise ValueError(f"{path.name} is >= 10 MB; not opened")
    dst = Path(workdir) / path.name
    shutil.copy2(path, dst)
    with zipfile.ZipFile(dst) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    return cites_from_document_xml(xml)


# master library
class Master:
    """In-memory view of the master library (non-trashed records resolve; trashed ones are known)."""

    def __init__(self, rows, attachments=None):
        # rows: dicts recnum, trash, author, year, title, doi, label
        self.by_recnum = {r["recnum"]: r for r in rows}
        self.attachments = attachments or {}
        live = [r for r in rows if not r["trash"]]
        self.live = live
        self.by_doi, self.by_title, self.dup_doi = {}, {}, set()
        for r in sorted(live, key=lambda x: x["recnum"]):
            d = norm_doi(r["doi"])
            if d:
                if d in self.by_doi:
                    self.dup_doi.add(d)
                self.by_doi.setdefault(d, r)
            nt = norm_title(r["title"])
            if nt:
                self.by_title.setdefault(nt, r)

    def first_author(self, rec):
        return (rec["author"] or "").split("\r")[0].split(",")[0].strip()

    def detect_db_id(self, cites):
        """db-id whose RecNum+title pairs agree most with this library; fallback most frequent."""
        agree, freq = Counter(), Counter()
        for c in cites:
            if not c["db_id"]:
                continue
            freq[c["db_id"]] += 1
            r = self.by_recnum.get(c["recnum"])
            if r and not r["trash"] and titles_agree(r["title"], c["title"]):
                agree[c["db_id"]] += 1
        if agree:
            return agree.most_common(1)[0][0]
        return freq.most_common(1)[0][0] if freq else None

    def resolve(self, cite, master_db_id):
        """-> (master record or None, how or cause)."""
        mism = False
        if cite["db_id"] and cite["db_id"] == master_db_id and cite["recnum"] is not None:
            r = self.by_recnum.get(cite["recnum"])
            if r is not None and not r["trash"]:
                if not cite["title"] or titles_agree(r["title"], cite["title"]):
                    return r, "recnum"
                mism = True
        d = norm_doi(cite["doi"])
        if d and d in self.by_doi:
            return self.by_doi[d], "doi"
        nt = norm_title(cite["title"])
        if nt and nt in self.by_title:
            return self.by_title[nt], "title"
        # unresolved: name the cause
        if cite["db_id"] and cite["db_id"] == master_db_id and cite["recnum"] in self.by_recnum \
                and self.by_recnum[cite["recnum"]]["trash"]:
            return None, "master_record_in_trash"
        if mism:
            return None, "same_library_recnum_title_mismatch"
        if not cite["db_id"]:
            return None, "no_record_xml"
        if cite["db_id"] != master_db_id:
            return None, "foreign_library_no_doi_or_title_match"
        return None, "not_in_master"



epm = types.SimpleNamespace(cites_from_document_xml=cites_from_document_xml, Master=Master)

def _field_cites(docx_copy):
    """Record XML embedded in the EndNote field codes (db-id, RecNum, DOI, title)."""
    import zipfile
    with zipfile.ZipFile(docx_copy) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    return epm.cites_from_document_xml(xml)[0]


def master_db_id(conn):
    """The library's own db-id (misc code 14); observed on EndNote 2025."""
    try:
        row = conn.execute("select value from misc where code=14 and subcode=0").fetchone()
    except sqlite3.Error:
        return None
    if not row or row[0] is None:
        return None
    v = row[0]
    return (v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)).strip() or None


def foreign_remap(cites, records):
    """-> ({doc RecNum: master RecNum or None}, n foreign) for cites from another library."""
    if records.conn is None:
        return {}, 0
    mid = master_db_id(records.conn)
    if not mid:
        return {}, 0
    same = {c["recnum"] for c in cites if c["db_id"] == mid}
    foreign = [c for c in cites if c["db_id"] and c["db_id"] != mid and c["recnum"] is not None]
    if not foreign:
        return {}, 0
    rows = []
    for rid, trash, author, year, title, ern, label in records.conn.execute(
            "select id,trash_state,author,year,title,electronic_resource_number,label from refs"):
        rows.append({"recnum": rid, "trash": bool(trash), "author": author or "", "year": year or "",
                     "title": title or "", "doi": ern or "", "label": label or ""})
    master = epm.Master(rows)
    remap = {}
    for c in foreign:
        if c["recnum"] in same:
            continue  # the same number is also cited from the master; keep the master reading
        rec, _how = master.resolve(c, mid)
        remap[c["recnum"]] = rec["recnum"] if rec else None
    return remap, len(foreign)


class Records:
    def __init__(self, db_path=None):
        self.conn = None
        self.error = None
        try:
            if db_path is None:
                db_path = os.environ.get("ENDNOTE_DB")
                if not db_path:
                    self.error = "no EndNote DB: set ENDNOTE_DB to the library's .Data/sdb/sdb.eni"
                    return
            if not Path(db_path).exists():
                self.error = f"EndNote DB missing: {db_path}"
                return
            self.conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        except Exception as exc:
            self.error = f"EndNote DB unreadable ({exc.__class__.__name__})"

    @staticmethod
    def _rec(row):
        rid, author, year, title, doi = row
        first = (author or "").split("\r")[0].split(",")[0].strip()
        return {"recnum": rid, "first_author": first, "year": str(year or ""),
                "title": title or "", "doi": (doi or "").strip().lower()}

    def by_recnum(self, n):
        if not self.conn:
            return None
        r = self.conn.execute("select id,author,year,title,electronic_resource_number from refs "
                              "where id=?", (n,)).fetchone()
        return self._rec(r) if r else None

    def by_author_year(self, author, year):
        if not self.conn:
            return None
        r = self.conn.execute(
            "select id,author,year,title,electronic_resource_number from refs where trash_state=0 "
            "and author like ? and year=? order by id", (f"{author}%", year)).fetchone()
        return self._rec(r) if r else None


# ---------------------------------------------------------------- PDF text (cached)
def pdf_pages(path):
    """List of page texts; cached by sha1(path+size) in CACHE_DIR."""
    path = Path(path)
    key = hashlib.sha1(f"{path}|{path.stat().st_size}".encode("utf-8")).hexdigest()
    cf = CACHE_DIR / f"{key}.json"
    if cf.exists():
        try:
            return json.loads(cf.read_text(encoding="utf-8"))["pages"]
        except Exception:
            pass
    pages = []
    try:
        import fitz
        d = fitz.open(str(path))
        pages = [pg.get_text() for pg in d]
        d.close()
    except Exception:
        try:
            from pypdf import PdfReader
            pages = [(pg.extract_text() or "") for pg in PdfReader(str(path)).pages]
        except Exception:
            pages = []
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cf.write_text(json.dumps({"path": str(path), "pages": pages}, ensure_ascii=False), encoding="utf-8")
    return pages


class Source:
    """Normalised full text + sentence index of one PDF."""

    def __init__(self, pages):
        self.pages = [norm(p) for p in pages]
        self.full = " ".join(self.pages)
        self.low = self.full.lower()
        self.sents = []  # (page, text, lowtext)
        for pn, pt in enumerate(self.pages, 1):
            for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\[(])", pt):
                if len(s) > 20:
                    self.sents.append((pn, s, s.lower()))
        self.has_text = len(self.full) >= 500


# ---------------------------------------------------------------- claim features
_STOP = set("""a about above after again against all also although am among an and any are as at be because been before being
between both but by can could did do does doing down during each either else even ever few for from further had has have
having he her here hers him his how however i if in into is it its itself just may me might more most much must my no nor not
of off on once only or other our out over own per same she should since so some such than that the their theirs them then
there these they this those through thus to too under until up upon us very was we were what when where whether which while
who whom whose why will with within without would yet via versus whereas hence therefore thereby""".split())
_GENERIC = set("""study studies result results show shown shows showed found find finding report reported reports reporting using used use
uses based approach method methods process processes system systems high higher low lower large larger small recent recently
increase increased increasing decrease decreased potential various several many number different compared compare
however further need needed needs require required requires remain remains important significant significantly known
widely commonly often typically generally overall total example examples including include includes included
among range ranges approximately around about around production produce produced producing conversion efficient efficiency
current currently existing available provide provides provided lead leads leading make makes made allow allows
achieve achieved achieving reach reached value values level levels rate rates amount amounts time times
under reported commonly major main mainly less least most lowest highest costs cost price prices""".split())

_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)(?:\s?(%|[A-Za-z°µμ]{1,6}(?:[/·.-][A-Za-z0-9]{1,5})*))?")
_NUM_SKIP_BEFORE = re.compile(r"(?:Fig(?:ure)?s?\.?|Tables?|Eqs?\.?|Schemes?|Sections?|Step|Stage|Case|Scenario|Ref\.?|S|No\.?|p\.?|pp\.?)\s?$")
_UNITS_NOT = {"and", "or", "to", "in", "of", "the", "a", "for", "was", "is", "at", "by", "as", "on", "with", "from", "that", "which", "than", "are", "fold"}


def sentence_numbers(sentence):
    """[{value, raw, unit}] -- years, figure/table numbers and bare single digits are skipped."""
    s = sentence.translate(_TRANS)
    out = []
    for m in _NUM.finditer(s):
        val = norm_number(m.group(1))
        unit = (m.group(2) or "").strip()
        if unit.lower() in _UNITS_NOT:
            unit = ""
        before = s[max(0, m.start() - 10):m.start()]
        if _NUM_SKIP_BEFORE.search(before):
            continue
        if re.fullmatch(r"(?:19|20)\d{2}", val) and not unit:
            continue
        if re.fullmatch(r"\d", val) and not unit and "." not in val:
            continue
        if re.search(r"[A-Za-z]-$", s[max(0, m.start() - 2):m.start()]) and not unit:
            continue  # e.g. 'C-5', 'BsMDH-2' style labels
        if re.search(r"[A-Za-z]-$", s[max(0, m.start() - 2):m.start()]) and re.match(r"[A-Za-z]", s[m.start() + len(m.group(1)):m.start() + len(m.group(1)) + 1]):
            continue  # chemical labels 'G6P', 'F1P' (digit glued to letters on both sides)
        out.append({"value": val, "raw": m.group(0).strip(), "unit": unit})
    return out


def number_positions(src_low, value):
    pat = re.compile(r"(?<![\d.])" + re.escape(value) + r"(?![\d]|\.\d)")
    return [m.start() for m in pat.finditer(src_low)]


_HEDGE = re.compile(r"assum|might|example|suppos|hypothe|illustrat|presum|could be|typical|e\.g\.|for instance")
_SECOND = re.compile(r"\[\d+(?:\s*[,–-]\s*\d+)*\]|\([A-Z][A-Za-z\-]+(?: et al\.?)?,? (?:19|20)\d{2}[a-z]?\)")


def _stem(w):
    for suf in ("ations", "ation", "ings", "ing", "ies", "ied", "ed", "es", "s", "ly"):
        if w.endswith(suf) and len(w) - len(suf) >= 5:
            return w[:-len(suf)]
    return w


def keywords(sentence, extra_terms=()):
    """Content words the sentence relies on: lowercased stems, domain terms first."""
    kws = {}
    s = sentence.translate(_TRANS)
    for tok in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", s):
        low = tok.lower()
        if low in _STOP or low in _GENERIC:
            continue
        special = bool(re.search(r"[A-Z].*[A-Z]|\d|-", tok))  # EcMDH, D-Lac, NAD(P)H-like
        if len(low) < 6 and not special and low not in extra_terms:
            continue
        kws[_stem(low)] = tok
    for t in extra_terms:
        if t in s.lower():
            kws[_stem(t)] = t
    return kws  # stem -> surface


def _is_strong(tok, domain_terms=()):
    """Proper noun, gene/enzyme/compound-like token or profile domain term."""
    return bool(re.search(r"[A-Z].*[A-Z]|\d|-", tok) or tok[:1].isupper() or tok.lower() in domain_terms)


def count_hits(src_low, stem):
    return len(re.findall(r"\b" + re.escape(stem), src_low))


_GENERA = ("Escherichia Bacillus Saccharomyces Pichia Corynebacterium Lactobacillus Rhodobacter Rhodococcus "
           "Pseudomonas Streptomyces Aspergillus Trichoderma Thermotoga Geobacillus Clostridium Zymomonas Halomonas "
           "Gluconobacter Acetobacter Klebsiella Cupriavidus Methanosarcina Kluyveromyces Candida Yarrowia "
           "Komagataeibacter Arthrobacter Mycobacterium Saccharomonospora Thermus Geobacter").split()
_BINOM = re.compile(r"\b([A-Z])\. ?([a-z]{3,})\b")
_GEN = re.compile(r"\b(" + "|".join(_GENERA) + r")(?: ([a-z]{3,}))?\b")


def organisms(sentence):
    """[(label, [needles])] -- needles are lowercase strings, ANY present in source = in scope."""
    out = []
    s = sentence.translate(_TRANS)
    for m in _BINOM.finditer(s):
        if m.group(2) in ("g", "e") or m.group(2) in ("coli",) or len(m.group(2)) > 3:
            out.append((m.group(0), [m.group(2)]))
    for m in _GEN.finditer(s):
        needles = [m.group(2)] if m.group(2) else [m.group(1).lower()[:7]]
        out.append((m.group(0), needles))
    seen, res = set(), []
    for lab, nd in out:
        k = tuple(nd)
        if k not in seen:
            seen.add(k)
            res.append((lab, nd))
    return res


def best_passage(src, kws, numbers):
    """Top window (1-2 sentences) by weighted keyword overlap + number matches; (page, text, score)."""
    if not src.sents:
        return None
    stems = list(kws)
    nums = [n["value"] for n in numbers]
    best = (0.0, None)
    n = len(src.sents)
    for i in range(n):
        for w in (1, 2):
            if i + w > n:
                continue
            low = " ".join(src.sents[j][2] for j in range(i, i + w))
            score = sum(1.0 for st in stems if re.search(r"\b" + re.escape(st), low))
            for v in nums:
                if number_positions(low, v):
                    score += 3.0
            score = score / (1 + 0.15 * (w - 1))
            if score > best[0]:
                best = (score, (src.sents[i][0], " ".join(src.sents[j][1] for j in range(i, i + w))))
    if best[1] is None:
        return None
    pg, txt = best[1]
    return {"page": pg, "text": txt[:300], "full": txt, "score": round(best[0], 2)}


def own_vocabulary(body_paras, abbrevs=(), min_paras=4):
    """Stems the manuscript itself uses as working vocabulary: the profile's abbreviations
    and any keyword surface form that appears in >= min_paras body paragraphs.

    In a typical manuscript many pairs carry KEYWORD_ZERO_HITS, mostly Methods
    sentences whose zero-hit words were the paper's own construct names and coined
    abbreviations. A cited source cannot be expected to use the
    citing paper's names, so those words are reported as skipped, not as missing support."""
    own = {_stem(a.lower()) for a in abbrevs}
    seen = {}
    for para in body_paras:
        for stem in set(keywords(para)):
            seen[stem] = seen.get(stem, 0) + 1
    own.update(st for st, n in seen.items() if n >= min_paras)
    return own


def check_pair(sentence, src, domain_terms=(), own_vocab=frozenset()):
    """Compute features and flags for one (sentence, source) pair."""
    nums = sentence_numbers(sentence)
    num_res, flags, hedge_ctx = [], [], []
    for n in nums:
        pos = number_positions(src.low, n["value"])
        found = bool(pos)
        num_res.append({"value": n["value"], "unit": n["unit"], "found": found, "count": len(pos)})
        for p in pos[:6]:
            ctx = src.low[max(0, p - 120):p + 120]
            if _HEDGE.search(ctx):
                hedge_ctx.append({"value": n["value"], "context": src.full[max(0, p - 80):p + 80]})
                break
    missing = [n for n in num_res if not n["found"]]
    if missing:
        flags.append("NUMBER_NOT_IN_SOURCE")
    kws = keywords(sentence, tuple(domain_terms))
    kw_res = []
    for stem, surf in kws.items():
        kw_res.append({"keyword": surf, "hits": count_hits(src.low, stem)})
    skipped = [k["keyword"] for k in kw_res if k["hits"] == 0 and _stem(k["keyword"].lower()) in own_vocab]
    zero = [k for k in kw_res if k["hits"] == 0 and _stem(k["keyword"].lower()) not in own_vocab]
    first = (re.match(r"\W*([A-Za-z][\w\-]*)", sentence) or [None, ""])[1]
    strong_zero = [k for k in zero if _is_strong(k["keyword"], domain_terms)
                   and not (k["keyword"] == first and k["keyword"].islower() is False
                            and not re.search(r"[A-Z].*[A-Z]|\d|-", k["keyword"]))]
    if strong_zero or (len(zero) >= 3 and len(zero) >= 0.5 * len(kw_res)):
        flags.append("KEYWORD_ZERO_HITS")
    else:
        zero = []
    scope = []
    for lab, needles in organisms(sentence):
        if not any(nd in src.low for nd in needles):
            scope.append(lab)
    if scope:
        flags.append("SCOPE")
    passage = best_passage(src, kws, nums)
    if passage and _SECOND.search(passage["full"]):
        found_nums = [n for n in num_res if n["found"]]
        if found_nums or not nums:
            flags.append("SECONDARY_HINT")
    if hedge_ctx:
        flags.append("HEDGE_IN_SOURCE")
    if passage:
        passage = {k: v for k, v in passage.items() if k != "full"}
    return {"numbers": num_res, "keywords": kw_res, "zero_keywords": [k["keyword"] for k in zero],
            "own_vocab_skipped": skipped,
            "scope_missing": scope, "hedge": hedge_ctx[:2], "passage": passage, "flags": flags}


def risk(flags, res):
    r = 0.0
    for f in flags:
        r += WEIGHTS.get(f, 1)
    if res:
        r += 1.0 * len([n for n in res["numbers"] if not n["found"]])
        r += 0.5 * len(set(res["zero_keywords"]) - set(res.get("zero_keywords_covered_by_sibling", [])))
    return round(r, 1)


# ---------------------------------------------------------------- PDF store lookup
def build_store(prof):
    import paper_profile as pp
    dirs = pp.resolve_sub(prof, "refs_dirs") or []
    if not dirs or not dirs[0].is_dir():
        return None
    store = []
    import ref_pdf_locate as rl
    for d in dirs:
        if d.is_dir():
            store.append((d, rl.list_pdfs(d)))
    return store


def find_pdf(store, rec):
    import ref_pdf_locate as rl
    queries = []
    if rec.get("doi") and rl.DOI_RE.match(rec["doi"]):
        queries.append(rl.parse_query(rec["doi"]))
    if rec.get("first_author") and rec.get("year"):
        queries.append({"kind": "ay", "author": rec["first_author"], "year": rec["year"]})
    for q in queries:
        for d, names in store:
            hit = rl.match_names(names, q)
            if hit:
                return d / hit[0]
    return None


# ---------------------------------------------------------------- driver
def analyse(sents, records, store, domain_terms=(), progress=False, own_vocab=frozenset(),
            remap=None):
    """remap: {doc RecNum -> master RecNum or None} for citations whose field record carries
    another library's db-id; those numbers are meaningless in the master (a manuscript
    citing from its own library has RecNums that would be read as unrelated master records)."""
    remap = remap or {}
    srcs = {}
    pairs = []
    for si, s in enumerate(sents):
        refs, seen = [], set()
        for c in s["cites"]:
            if c["kind"] == "recnum":
                for n in c["recnums"]:
                    if ("n", n) not in seen:
                        seen.add(("n", n))
                        if n in remap:
                            rec = records.by_recnum(remap[n]) if remap[n] is not None else None
                            label = f"#{n}->#{remap[n]}" if remap[n] is not None else f"#{n}(foreign)"
                            refs.append(("n", n, rec, label))
                        else:
                            refs.append(("n", n, records.by_recnum(n), f"#{n}"))
            else:
                for a, y in c["ay"]:
                    if ("ay", a, y) not in seen:
                        seen.add(("ay", a, y))
                        refs.append(("ay", None, records.by_author_year(a, y), f"{a} {y}"))
        group = []
        for kind, n, rec, label in refs:
            pair = {"sentence_id": si, "section": s["section"], "para": s["para"],
                    "sentence": s["sentence"], "ref_label": label, "recnum": rec["recnum"] if rec else (n if kind == "n" else None),
                    "record": rec, "pdf": None, "flags": [], "result": None}
            if rec is None:
                pair["flags"].append("RECORD_NOT_IN_DB")
            else:
                pdf = find_pdf(store, rec)
                if pdf is None:
                    pair["flags"].append("PDF_MISSING")
                else:
                    pair["pdf"] = pdf.name
                    key = str(pdf)
                    if key not in srcs:
                        srcs[key] = Source(pdf_pages(pdf))
                    src = srcs[key]
                    if not src.has_text:
                        pair["flags"].append("PDF_NO_TEXT")
                    else:
                        res = check_pair(s["sentence"], src, domain_terms, own_vocab)
                        pair["result"] = res
                        pair["flags"].extend(res["flags"])
            group.append(pair)
        # note numbers that a sibling reference does carry
        for p in group:
            if p["result"]:
                for n in p["result"]["numbers"]:
                    if not n["found"]:
                        n["elsewhere"] = [q["ref_label"] for q in group if q is not p and q["result"]
                                          and any(m["value"] == n["value"] and m["found"] for m in q["result"]["numbers"])]
        for p in group:
            if p["result"] and p["result"]["zero_keywords"]:
                z = p["result"]["zero_keywords"]
                cov = [w for w in z if any(q is not p and q["result"] and any(
                    k["keyword"] == w and k["hits"] > 0 for k in q["result"]["keywords"]) for q in group)]
                p["result"]["zero_keywords_covered_by_sibling"] = cov
                if len(cov) == len(z):
                    p["flags"] = [f for f in p["flags"] if f != "KEYWORD_ZERO_HITS"] + ["KEYWORD_ZERO_HITS(sibling)"]
            p["risk"] = risk(p["flags"], p["result"])
        pairs.extend(group)
    return pairs


def summarize(pairs, n_sent):
    from collections import Counter
    c = Counter(f for p in pairs for f in p["flags"])
    pdfs_found = len({p["pdf"] for p in pairs if p["pdf"]})
    missing = len({p["ref_label"] for p in pairs if "PDF_MISSING" in p["flags"]})
    return {"cited_sentences": n_sent, "pairs": len(pairs), "pdfs_found": pdfs_found,
            "refs_pdf_missing": missing, "flagged_pairs": sum(1 for p in pairs if p["flags"]),
            "flag_counts": dict(c)}


def format_row(i, p):
    rec = p["record"] or {}
    ref = f"{rec.get('first_author', '?')} {rec.get('year', '')} (#{p['recnum']})"
    out = [f"{i:>3}. risk {p['risk']:<5} {ref} | {', '.join(p['flags'])}",
           f"     sec: {p['section'][:60]}  para {p['para']}",
           f"     S: {p['sentence'][:260]}"]
    r = p["result"]
    if r:
        miss = [f"{n['value']}{(' ' + n['unit']) if n['unit'] else ''}" + (f" (in {','.join(n['elsewhere'])})" if n.get("elsewhere") else "")
                for n in r["numbers"] if not n["found"]]
        if miss:
            out.append(f"     numbers not in PDF: {'; '.join(miss)}")
        if r["zero_keywords"]:
            out.append(f"     0 hits: {', '.join(r['zero_keywords'][:8])}")
        if r["scope_missing"]:
            out.append(f"     organism absent: {', '.join(r['scope_missing'])}")
        if r["hedge"]:
            out.append(f"     hedge near number: ...{r['hedge'][0]['context']}...")
        if r["passage"]:
            out.append(f"     best passage p.{r['passage']['page']}: {r['passage']['text']}")
    if p["pdf"]:
        out.append(f"     pdf: {p['pdf']}")
    return "\n".join(out)


def run(docx, paper=None, section=None, max_rows=40, json_out=None, records=None):
    t0 = time.time()
    docx = Path(docx)
    if not docx.is_file():
        print(f"BLIND: docx not found: {docx}")
        return 2
    import paper_profile as pp
    pid = paper or pp.detect(docx)
    if not pid:
        print("BLIND: no paper profile detected; pass --paper <id>")
        return 2
    try:
        prof = pp.load(pid)
    except KeyError as e:
        print(f"BLIND: {e}")
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="csc_"))
    try:
        copy = tmp / "doc.docx"
        shutil.copy2(docx, copy)
        try:
            paras = read_docx_paragraphs(copy)
        except Exception as exc:
            print(f"BLIND: docx unreadable ({exc.__class__.__name__}: {exc})")
            return 2
        field_cites = _field_cites(copy)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    body, had_refs = strip_reference_list(paras)
    sents = cited_sentences(body)
    if section:
        sents = [s for s in sents if section.lower() in s["section"].lower()]
    if not sents:
        print("BLIND: 0 cited sentences parsed (never a pass)")
        return 2
    store = build_store(prof)
    if store is None:
        print(f"BLIND: canonical reference store of profile {pid!r} not resolvable")
        return 2
    records = records or Records()
    if records.conn is None:
        print(f"BLIND: {records.error}")
        return 2
    own = own_vocabulary(body, prof.get("abbrevs") or ())
    remap, foreign = foreign_remap(field_cites, records)
    if foreign:
        print(f"[library] {foreign} citation(s) come from another EndNote library: "
              f"{sum(v is not None for v in remap.values())} matched to master by DOI/title, "
              f"{sum(v is None for v in remap.values())} unresolved")
    pairs = analyse(sents, records, store, prof.get("domain_terms") or (), own_vocab=own, remap=remap)
    if pairs and all(p["record"] is None for p in pairs):
        print("BLIND: no citation resolved to an EndNote record")
        return 2
    if pairs and not any(p.get("pdf") for p in pairs):
        print(f"BLIND: 0 of {len(pairs)} cited references matched a PDF in refs_dirs of {pid!r}; "
              "check the profile's refs_dirs and the PDF naming (Author_Year / DOI slug)")
        return 2
    pairs.sort(key=lambda p: -p["risk"])
    summ = summarize(pairs, len(sents))
    summ.update({"docx": docx.name, "paper": pid, "reference_list_stripped": had_refs,
                 "seconds": round(time.time() - t0, 1)})
    flagged = [p for p in pairs if p["flags"]]
    print(f"citation_source_check: {docx.name} (paper={pid})")
    print(f"cited sentences {summ['cited_sentences']} | pairs {summ['pairs']} | PDFs found {summ['pdfs_found']} | "
          f"refs without PDF {summ['refs_pdf_missing']} | flagged pairs {summ['flagged_pairs']} | {summ['seconds']} s")
    print("flags: " + ", ".join(f"{k}={v}" for k, v in sorted(summ["flag_counts"].items())))
    for i, p in enumerate(flagged[:max_rows], 1):
        print(format_row(i, p))
    if len(flagged) > max_rows:
        print(f"... {len(flagged) - max_rows} more in --json")
    if json_out:
        Path(json_out).write_text(json.dumps({"summary": summ, "pairs": pairs}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"json: {json_out}")
    return 1 if flagged else 0


# ---------------------------------------------------------------- self-test
def self_test():
    res = []

    def chk(name, ok):
        res.append(ok)
        print(f"{'PASS' if ok else 'FAIL'} {name}")

    # 1 tokenise: unformatted + formatted
    t, c = tokenise("Prices are $1-5/kg {Alpha, 2014 #12; Beta, 2022 #44} and (Gamma et al., 2015; Delta 2019) differ.")
    chk("brace + paren tokenised", len(c) == 2 and c[0]["recnums"] == [12, 44] and c[1]["ay"] == [("Gamma", "2015"), ("Delta", "2019")])
    t, c = tokenise("As Epsilon et al. (1996) showed.")
    chk("narrative citation", c and c[0]["ay"] == [("Epsilon", "1996")])
    # 2 sentence split keeps E. coli / et al.
    ss = split_sentences("E. coli grew well (Fig. 2). The titer was 5.2 g/L (Smith et al. 2019). Then it fell.")
    chk("split respects abbreviations", len(ss) == 3 and ss[0].startswith("E. coli"))
    # 3 cited_sentences + marker-only sentence attached to previous
    paras = ["1. Introduction", "Enzymes are abundant. {Alpha, 2017 #755} They contain no inhibitors {Beta, 2018 #875}.", "No cite here."]
    cs = cited_sentences(paras)
    chk("marker-only sentence joined", len(cs) == 2 and cs[0]["cites"] and cs[0]["section"] == "1. Introduction")
    # 4 numbers: unicode minus, thin space, thousands, years skipped
    n = sentence_numbers("Yield rose to 70.0 % in 2019, from 1,200 mg/L at −1.5 pH (Fig. 3).")
    vals = [x["value"] for x in n]
    chk("numbers normalised", "70.0" in vals and "1200" in vals and "1.5" in vals and "2019" not in vals and "3" not in vals)
    # 5 number matching in source
    src = Source(["The titer reached 70.0 % after 24 h. Glucose was converted at 1200 mg/L. " * 20])
    chk("number found / not found", number_positions(src.low, "70.0") and not number_positions(src.low, "99.9"))
    # 6 full pair flags
    page = ("We assume a rate constant of 500 h-1 for illustration. Glucose was consumed in 24 h [12]. "
            "Lactate was produced by E. coli at 30 C. " * 8)
    src = Source([page])
    r = check_pair("Reported coefficients range from 500 h-1 and ethanol was formed by Bacillus subtilis at 80 mM.", src, ("ethanol",))
    chk("NUMBER_NOT_IN_SOURCE", "NUMBER_NOT_IN_SOURCE" in r["flags"])
    chk("KEYWORD_ZERO_HITS ethanol", "KEYWORD_ZERO_HITS" in r["flags"] and "ethanol" in r["zero_keywords"])
    chk("SCOPE Bacillus", "SCOPE" in r["flags"] and any("Bacillus" in s for s in r["scope_missing"]))
    chk("HEDGE_IN_SOURCE", "HEDGE_IN_SOURCE" in r["flags"])
    # 7 secondary hint
    src2 = Source(["The price was 4 USD per kg according to earlier reports [23]. " * 12])
    r2 = check_pair("Bulk chemicals cost 4 USD per kg.", src2)
    chk("SECONDARY_HINT", "SECONDARY_HINT" in r2["flags"])
    # 8 clean pair: no flags
    src3 = Source(["Lactate accumulated to 12.5 g/L within 6 h in the reactor. " * 12])
    r3 = check_pair("Lactate accumulated to 12.5 g/L within the reactor.", src3)
    chk("clean pair no flags", r3["flags"] == [] and r3["passage"] and r3["passage"]["page"] == 1)
    # 9 field-code citation parsed to brace marker
    xml = ('<w:p><w:r><w:t>Bacteria grow fast </w:t></w:r><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
           '<w:r><w:instrText> ADDIN EN.CITE &lt;EndNote&gt;&lt;Cite&gt;&lt;RecNum&gt;951&lt;/RecNum&gt;&lt;/Cite&gt;'
           '&lt;Cite&gt;&lt;RecNum&gt;755&lt;/RecNum&gt;&lt;/Cite&gt;&lt;/EndNote&gt;</w:instrText></w:r>'
           '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>(Alpha, 2021)</w:t></w:r>'
           '<w:r><w:fldChar w:fldCharType="end"/></w:r><w:r><w:t>.</w:t></w:r></w:p>')
    pt = _paragraph_text_with_citations(xml)
    chk("EndNote field -> RecNums", "#951" in pt and "#755" in pt and "Alpha" not in pt)
    # 10 reference list stripping and BLIND on empty
    body, had = strip_reference_list(["Intro text.", "References", "Smith J. 2020. Title."])
    chk("reference list stripped", body == ["Intro text."] and had)
    chk("no citations -> none parsed", cited_sentences(["Plain text with no citation."]) == [])
    # own vocabulary: a coined construct name used across the manuscript is not missing support
    ov = own_vocabulary(["EcAdh2 was used."] * 4 + ["other text"], abbrevs=("BsMDH",))
    r_ov = check_pair("EcAdh2 and BsMDH were expressed in Escherichia coli as described.",
                      Source([" escherichia coli expression was described "]), own_vocab=ov)
    chk("own vocabulary skipped, not flagged",
        "KEYWORD_ZERO_HITS" not in r_ov["flags"] and set(r_ov["own_vocab_skipped"]) == {"EcAdh2", "BsMDH"})
    chk("chemical label digit not a number", sentence_numbers("Glc-6P was converted to Fru-1P.") == [])
    # foreign-library RecNum is remapped by DOI, never read by number
    class _R:
        def __init__(self):
            self.conn = sqlite3.connect(":memory:")
            self.conn.execute("create table misc(code integer, subcode integer, value blob)")
            self.conn.execute("insert into misc values (14, 0, ?)", (b"MASTERID",))
            self.conn.execute("create table refs(id integer, trash_state integer, author text, year text, "
                              "title text, electronic_resource_number text, label text)")
            self.conn.execute("insert into refs values (7, 0, 'Doe, J.', '2025', 'Glucose cascades', '10.1/abc', '')")
            self.conn.execute("insert into refs values (12, 0, 'Roe, A.', '2010', 'Unrelated', '', '')")
    fc = [{"db_id": "OTHERLIB", "recnum": 12, "title": "Glucose cascades", "doi": "10.1/ABC"},
          {"db_id": "OTHERLIB", "recnum": 99, "title": "Nothing here", "doi": ""}]
    rm, nf = foreign_remap(fc, _R())
    chk("foreign recnum remapped by DOI, not read as #12", rm.get(12) == 7 and nf == 2)
    chk("foreign recnum without match stays unresolved", 99 in rm and rm[99] is None)
    # 11 risk ranking
    chk("risk ranks number-miss above PDF_MISSING", risk(["NUMBER_NOT_IN_SOURCE"], r) > risk(["PDF_MISSING"], None))
    ok = all(res)
    print(f"{sum(res)}/{len(res)} assertions")
    return 0 if ok else 1


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("docx", nargs="?")
    ap.add_argument("--paper", help="profile id (default: detect from path)")
    ap.add_argument("--json", dest="json_out", help="write full result JSON here")
    ap.add_argument("--section", help="only sentences whose section heading contains this text")
    ap.add_argument("--max", type=int, default=40, help="rows printed (default 40)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.docx:
        ap.error("docx required")
    return run(a.docx, a.paper, a.section, a.max, a.json_out)


if __name__ == "__main__":
    sys.exit(main())
