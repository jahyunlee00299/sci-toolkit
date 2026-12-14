#!/usr/bin/env python
"""si_citations.py — plan how the typed author-year citations of an SI map to EndNote records (S3b phase 1).

READ-ONLY. Writes no docx and inserts nothing into the library. The library is opened with
sqlite3 mode=ro; point --library at a COPY of sdb.eni, never at the live file.

Steps of `plan`:
  1. every in-text citation occurrence: (Author et al., 2002), (A and B, 2020), Author et al. (2011),
     ';' multi-cites, year suffixes, corporate authors; text with a year it cannot classify is
     listed under "unclassified", never dropped
  2. every entry of the typed reference list (paragraphs after the LAST "S6. Supplementary
     References" heading; an earlier hit is a table-of-contents line)
  3. in-text key -> list entry (first-author surname + year; exact first, then a flagged fuzzy
     link for short forms such as an agency name or an acronym); cited-not-listed and
     listed-not-cited are both reported
  4. list entry -> library record: DOI exact, else first-author surname + year + title
     similarity (difflib ratio >= 0.85); several candidates = AMBIGUOUS; trashed rows ignored
  5. PLAN.json: per occurrence the marker it would become, e.g. {Author, 2001 #12}

Usage:
  python si_citations.py plan SI.docx --library COPY.eni --out PLAN.json [--heading TEXT] [--extra EXTRA.json]
                         [--insert-spec NEW.json]   (NEEDS_INSERT entries as en_insert.py input)
  python si_citations.py apply SI.docx PLAN.json OUT.docx [--keep-list] [--allow-unresolved]   (see si_apply.py)

Exit: 0 every occurrence resolves to a matched record | 1 anything AMBIGUOUS / NEEDS_INSERT /
unmatched / unclassified-with-year is left | 2 BLIND (no reference list, no citations, unreadable)
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jr_common as jc  # noqa: E402

REF_HEADING = "S6. Supplementary References"
TITLE_MIN = 0.85
YEAR = r"(?:19|20)\d\d[a-z]?"
PARTICLES = {"van", "de", "von", "der", "den", "del", "la", "t"}
CONNECT = {"and", "&", "et", "al."} | {"van", "de", "von", "der", "den", "del", "la", "’t", "'t"}
SENT_START = {"In", "See", "As", "The", "Following", "Per", "From", "Using", "By", "For", "With",
              "And", "But", "Also", "Both", "After", "Then", "Here", "Our", "Of", "On", "At", "To",
              "Table", "Eq.", "Section", "Via", "Based", "Cf."}
STOP_WORDS = {"of", "and", "the", "for", "in", "on"}


# ------------------------------------------------------------------ text helpers
def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[’'`]", "", s)
    toks = [t for t in re.sub(r"[^a-z0-9]+", " ", s).split() if t not in PARTICLES]
    return " ".join(toks)


def norm_title(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s)).strip()


def norm_doi(s: str | None) -> str | None:
    if not s:
        return None
    m = re.search(r"10\.\d{4,9}/\S+", s)
    if not m:
        return None
    d = m.group(0).rstrip(".,;")
    while d.endswith(")") and d.count(")") > d.count("("):
        d = d[:-1]
    return d.lower()


def similarity(a: str, b: str) -> float:
    a, b = norm_title(a), norm_title(b)
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def acronyms(author: str) -> set[str]:
    words = [w for w in re.findall(r"[A-Za-z0-9.’'-]+", author) if not w.isdigit()]
    full = "".join(w[0].lower() for w in words)
    slim = "".join(w[0].lower() for w in words if w.lower() not in STOP_WORDS)
    return {full, slim}


# ------------------------------------------------------------------ in-text citations
def phrase_candidates(text: str, end: int) -> list[tuple[int, str]]:
    """Author phrases ending at `end`: walk back over capitalised words and connectors.

    Returns (start, phrase) from the longest to the shortest suffix, so a caller can drop a
    leading sentence word ("Following Author et al.") when the longer phrase links to nothing.
    """
    toks = [(m.start(), m.group(0)) for m in re.finditer(r"\S+", text[:end])]
    kept: list[tuple[int, str]] = []
    for pos, tok in reversed(toks):
        if tok in CONNECT or re.fullmatch(r"[A-Z][\w’'\-.À-ÿ]*", tok):
            kept.append((pos, tok))
        else:
            break
    kept.reverse()
    while kept and (kept[0][1] in CONNECT and kept[0][1] not in {"van", "de", "von", "der", "den", "del", "la", "’t", "'t"}
                    or kept[0][1] in SENT_START):
        kept.pop(0)
    while kept and kept[-1][1] in {"and", "&", "et"}:
        kept.pop()
    out = []
    for i in range(len(kept)):
        if kept[i][1] in {"and", "&", "et", "al."}:
            continue
        out.append((kept[i][0], text[kept[i][0]:end].strip()))
    return out


def split_phrase(phrase: str) -> dict:
    et_al = bool(re.search(r"\bet al\.?$", phrase))
    body = re.sub(r"\s+et al\.?$", "", phrase)
    names = [n.strip() for n in re.split(r"\s+(?:and|&)\s+", body) if n.strip()]
    return dict(first=names[0] if names else "", names=names, et_al=et_al)


def make_keys(phrase: str, years: list[str]) -> list[dict]:
    p = split_phrase(phrase)
    return [dict(surname=p["first"], names=p["names"], et_al=p["et_al"], year=y) for y in years]


def parse_occurrences(text: str, resolves) -> tuple[list[dict], list[dict]]:
    """Occurrences and unclassified year-bearing text in one paragraph.

    `resolves(surname, year)` says whether a key links to a list entry; it only chooses between
    candidate author phrases (longest first), it never decides a match.
    """
    occs: list[dict] = []
    unclassified: list[dict] = []

    def pick(before: str, years: list[str], offset: int = 0):
        cands = [(st + offset, ph) for st, ph in phrase_candidates(before, len(before))]
        if not cands:
            return None
        for start, ph in cands:
            ks = make_keys(ph, years)
            if all(resolves(k["surname"], k["year"]) for k in ks):
                return start, ph, ks
        start, ph = cands[0]
        return start, ph, make_keys(ph, years)

    for g in re.finditer(r"\(([^()]*)\)", text):
        inner = g.group(1)
        if not re.search(rf"\b{YEAR}\b", inner):
            continue
        if re.fullmatch(YEAR, inner.strip()):           # "(2011)": narrative, handled below
            before = text[:g.start()].rstrip()
            got = pick(before, [inner.strip()])
            if got:
                start, ph, ks = got
                occs.append(dict(form="narrative", start=start, end=g.end(), text=text[start:g.end()], keys=ks))
            else:
                unclassified.append(dict(text=g.group(0), start=g.start(), reason="year-only parenthesis without author"))
            continue
        base = g.start(1)
        segs, pos = [], 0
        for part in inner.split(";"):
            segs.append((base + pos, part))
            pos += len(part) + 1
        found, clean = [], True
        for s0, part in segs:
            stripped = part.strip()
            if not stripped:
                continue
            lead = s0 + (len(part) - len(part.lstrip()))
            m = re.search(rf",\s*({YEAR}(?:\s*,\s*{YEAR})*)\s*$", stripped)
            if not m:
                clean = False
                if re.search(rf"\b{YEAR}\b", stripped):
                    unclassified.append(dict(text=stripped, start=lead, reason="year without 'Author, Year' form"))
                continue
            years = re.findall(YEAR, m.group(1))
            before_abs_end = lead + m.start()
            got = pick(text[lead:before_abs_end], years, lead)
            if not got:
                clean = False
                unclassified.append(dict(text=stripped, start=lead, reason="no author phrase before year"))
                continue
            start, ph, ks = got
            if start != lead:
                clean = False
            found.append((start, lead + len(stripped), ks))
        if clean and found and len(found) == sum(1 for _, p in segs if p.strip()):
            keys = [k for _, _, ks in found for k in ks]
            occs.append(dict(form="parenthetical", start=g.start(), end=g.end(), text=g.group(0), keys=keys))
        else:
            for start, end, ks in found:
                occs.append(dict(form="parenthetical-part", start=start, end=end, text=text[start:end], keys=ks))
    # bare author-year outside any parenthesis: "Author et al., 2018" (table cells), "Author et al. 2018 report".
    # Only the "et al." form is accepted: it cannot be mistaken for a plain capitalised word + number.
    def inside_paren(pos: int) -> bool:
        return text.count("(", 0, pos) > text.count(")", 0, pos)

    for g in re.finditer(rf"\bet al\.(,?)\s*({YEAR})(?![\w])", text):
        if inside_paren(g.start()) or any(o["start"] <= g.start() < o["end"] for o in occs):
            continue
        got = pick(text[:g.start() + len("et al.")], [g.group(2)])
        if not got:
            unclassified.append(dict(text=text[g.start():g.end()], start=g.start(),
                                     reason="'et al.' + year without a capitalised author phrase"))
            continue
        start, ph, ks = got
        rep0 = g.start(1) if g.group(1) else g.start(2)
        occs.append(dict(form="bare", start=start, end=g.end(), text=text[start:g.end()], keys=ks,
                         rep=[rep0, g.end()], rep_lead=bool(g.group(1))))
    for o in occs:                      # span the marker replaces (narrative form keeps the author words)
        if "rep" not in o:
            if o["form"] == "narrative":
                o["rep"] = [o["text"].rfind("(") + o["start"], o["end"]]
            else:
                o["rep"] = [o["start"], o["end"]]
            o["rep_lead"] = False
    occs.sort(key=lambda o: o["start"])
    return occs, unclassified


# ------------------------------------------------------------------ reference list
def split_title(rest: str) -> tuple[str, str]:
    for m in re.finditer(r"[.?!]\s+(?=[A-Z0-9])", rest):
        prev = rest[:m.start()].split()[-1:] or [""]
        if re.fullmatch(r"[A-Z]", prev[0]) or prev[0] in {"al", "vs", "St", "Dr", "No", "Vol"}:
            continue
        return rest[:m.start() + 1].rstrip("."), rest[m.end():]
    return rest.rstrip("."), ""


def parse_reference(text: str) -> dict:
    raw = " ".join(text.split())
    doi = norm_doi(raw)
    url = (re.search(r"https?://\S+", raw) or [None])[0] if "http" in raw else None
    m = re.match(rf"^(?P<auth>.+?),\s*(?P<yr>{YEAR})\.\s+(?P<rest>.*)$", raw)
    year_source = "list"
    if m:
        auth, year, rest = m.group("auth"), m.group("yr"), m.group("rest")
    else:                                              # no "Author, Year." form: fall back, flagged
        year_source = "fallback"
        ym = re.search(YEAR, raw)
        year = ym.group(0) if ym else ""
        auth, rest = raw.split(",", 1)[0], raw
    personal = bool(re.match(r"^[^,]+,\s*[A-Z][A-Za-z.\-]*\.(?:,|\s|$)", auth)) and "," in auth
    if personal:
        parts = re.split(r",\s*(?=[^,]+,)", auth)
        surnames, full = [], []
        toks = [t.strip() for t in auth.split(",")]
        i = 0
        while i < len(toks):
            if i + 1 < len(toks) and re.fullmatch(r"[A-Z][A-Za-z.\-]*\.?(?:\s*\(Eds?\.\))?|[A-Z](?:\.[A-Z])*\.?", toks[i + 1].replace(" (Eds.)", "")):
                surnames.append(toks[i])
                sur = re.sub(r"^(?:&|and)\s+", "", toks[i])
                full.append(sur + ", " + toks[i + 1].replace(" (Eds.)", "").strip())
                i += 2
            else:
                i += 1
        first = surnames[0] if surnames else toks[0]
        del parts
    else:
        first = auth.strip()
        surnames, full = [first], [first]
    title, after = split_title(rest) if m else (rest, "")
    return dict(raw=raw, first_author=first, surnames=surnames, authors_full=full, personal=personal, year=year,
                year_source=year_source, title=title, after_title=after, doi=doi, url=url,
                first_norm=norm_name(first), acr=sorted(acronyms(first)))


JOURNAL_TAIL = r"^(?P<journal>[^0-9]+?)\s+(?P<vol>(?=\w*\d)\w+)(?:\((?P<num>\w+)\))?,\s*(?P<pages>[\w–-]+)\."


def guess_insert(e: dict) -> dict:
    raw, after = e["raw"], e["after_title"]
    if "Patent" in raw:
        rtype = "Patent"
    elif re.search(r"Technical Paper|Recommended Practice|Publication \d|Report|Issue \d", raw):
        rtype = "Report"
    elif re.match(JOURNAL_TAIL, after) and (e["doi"] or not e["url"]):
        rtype = "Journal Article"
    elif e["url"] and not e["doi"]:
        rtype = "Web Page"
    elif re.search(r"[A-Z][a-z]+,\s*[A-Z]{2,}\.?$|Press|McGraw|Sinauer|Wiley|Springer|Elsevier", after):
        rtype = "Book"
    else:
        rtype = "Generic"
    jm = re.match(JOURNAL_TAIL, after)
    return dict(reference_type_guess=rtype, authors=e["surnames"], year=e["year"], title=e["title"],
                secondary_title=jm.group("journal") if jm and rtype == "Journal Article" else None,
                volume=jm.group("vol") if jm and rtype == "Journal Article" else None,
                number=jm.group("num") if jm and rtype == "Journal Article" else None,
                pages=jm.group("pages") if jm and rtype == "Journal Article" else None,
                doi=e["doi"], url=e["url"], source_text=raw)


def insert_spec(e: dict, f: dict) -> tuple[dict, list[str]]:
    """One en_insert.py --spec record built from a NEEDS_INSERT entry, plus review notes.

    A Generic guess gets no "type": en_insert refuses a record without one, so a person picks
    the type instead of a Generic record slipping into the library. Same for a first author that is not "Surname, Initials"."""
    notes = []
    spec = {"authors": list(e.get("authors_full") or e["surnames"]), "year": e["year"], "title": e["title"]}
    if f["reference_type_guess"] == "Generic":
        notes.append("type unknown (Generic guess): set 'type' by hand")
    else:
        spec["type"] = f["reference_type_guess"]
    if not e["personal"]:
        spec["corporate"] = True
    for src, dst in (("secondary_title", "journal"), ("volume", "volume"), ("number", "issue"),
                     ("pages", "pages"), ("doi", "doi"), ("url", "url")):
        if f.get(src):
            spec[dst] = f[src]
    if e["year_source"] == "fallback":
        notes.append("list line has no 'Author, Year.' form: check authors and year")
    return {k: v for k, v in spec.items() if v not in (None, "")}, notes


def link_key(surname: str, year: str, entries: list[dict]) -> tuple[list[int], str]:
    kn = norm_name(surname)

    def year_ok(e):
        return e["year"] == year or (len(year) == 4 and e["year"][:4] == year)

    exact = [i for i, e in enumerate(entries) if e["first_norm"] == kn and year_ok(e)]
    if exact:
        return exact, "exact"
    base = year[:4]
    ktoks = set(kn.split())
    kacr = {t.lower() for t in re.findall(r"\b[A-Z]{3,}\b", surname)}
    fuzzy = []
    for i, e in enumerate(entries):
        if e["year"][:4] != base:
            continue
        etoks = set(e["first_norm"].split())
        if (ktoks and ktoks <= etoks) or any(a in x for a in kacr for x in e["acr"]):
            fuzzy.append(i)
    return fuzzy, ("fuzzy" if fuzzy else "none")


# ------------------------------------------------------------------ library
def load_library(path: Path) -> list[dict]:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        rows = con.execute("select id, reference_type, author, year, title, secondary_title, "
                           "electronic_resource_number from refs where trash_state = 0").fetchall()
    finally:
        con.close()
    out = []
    for rid, rtype, author, year, title, journal, doi in rows:
        first = (author or "").split("\r")[0].strip()
        sur = first.split(",")[0].strip() if "," in first else first
        out.append(dict(id=rid, type=rtype, first_author=first, surname=sur, surname_norm=norm_name(sur),
                        year=(year or "").strip(), title=title or "", journal=journal or "",
                        doi=norm_doi(doi)))
    return out


def brief(r: dict, score: float | None = None) -> dict:
    d = dict(rec=r["id"], author=r["first_author"], year=r["year"], title=r["title"][:110], doi=r["doi"])
    if score is not None:
        d["title_ratio"] = round(score, 3)
    return d


def match_entry(e: dict, lib: list[dict], by_doi: dict) -> dict:
    res = dict(status="NEEDS_INSERT", method=None, confidence=0.0, rec=None, candidates=[], notes=[])
    if e["doi"] and e["doi"] in by_doi:
        c = by_doi[e["doi"]]
        res.update(candidates=[brief(r) for r in c], method="DOI")
        if len(c) == 1:
            r = c[0]
            res.update(status="MATCHED_DOI", confidence=1.0, rec=r["id"])
            if r["year"][:4] != e["year"][:4]:
                res["notes"].append(f"year differs: list {e['year']} library {r['year']}")
        else:
            res.update(status="AMBIGUOUS", confidence=0.0)
            res["notes"].append("several live records share this DOI")
        return res
    scored = []
    for r in lib:
        if r["year"][:4] != e["year"][:4] or not e["year"]:
            continue
        if r["surname_norm"] != e.get("lib_surname_norm", e["first_norm"]):
            continue
        s = max(similarity(e["title"], r["title"]),
                similarity(e["after_title"] and (e["title"] + " " + e["after_title"])[:len(r["title"]) + 6], r["title"]))
        if r["title"] and norm_title(r["title"]) in norm_title(e["raw"]):
            s = max(s, 0.95)        # whole record title appears in the list line (lines without 'Author, Year.' form)
        scored.append((s, r))
    good = sorted([x for x in scored if x[0] >= TITLE_MIN], key=lambda x: -x[0])
    if e["doi"]:
        res["notes"].append("list DOI not in library")
    if len(good) == 1:
        s, r = good[0]
        res.update(status="MATCHED_TITLE", method="TITLE", confidence=round(s, 3), rec=r["id"],
                   candidates=[brief(r, s)])
        if e["doi"] and r["doi"] and r["doi"] != e["doi"]:
            res["status"] = "AMBIGUOUS"
            res["notes"].append(f"DOI conflict: list {e['doi']} vs library {r['doi']}")
    elif good:
        res.update(status="AMBIGUOUS", method="TITLE", candidates=[brief(r, s) for s, r in good])
        res["notes"].append("several records pass the title threshold")
    else:
        near = sorted(scored, key=lambda x: -x[0])[:3]
        res["candidates"] = [brief(r, s) for s, r in near]
        if near:
            res["notes"].append("nearest same surname+year records are below the title threshold")
    if res["status"] == "NEEDS_INSERT":
        res["insert_fields"] = guess_insert(e)
        res["insert_spec"], res["insert_review"] = insert_spec(e, res["insert_fields"])
    return res


# ------------------------------------------------------------------ plan
def paragraph_units(doc: str):
    """(body_index, sub_index, text) — table cells are split into their own paragraphs."""
    for i, span in enumerate(jc.body_spans(doc)):
        frag = span.xml(doc)
        if span.kind == "w:p":
            yield i, None, jc.xml_text(frag), span.kind
        else:
            for j, m in enumerate(re.finditer(r"<w:p\b[^>]*>.*?</w:p>", frag, re.S)):
                yield i, j, jc.xml_text(m.group(0)), span.kind


def extra_entry(x: dict) -> dict:
    """A bibliography entry that has no typed list line (e.g. a source found on the web for a bare in-text name)."""
    alias, authors = x["alias"], x.get("authors") or [x["alias"]]
    first_sur = authors[0].split(",")[0]
    return dict(raw=x.get("raw") or f"{alias}, {x['year']}. {x['title']}", first_author=alias, surnames=[alias],
                personal=False, year=x["year"], year_source="extra", title=x["title"], after_title="",
                doi=norm_doi(x.get("doi")), url=x.get("url"), first_norm=norm_name(alias),
                lib_surname_norm=norm_name(first_sur), acr=sorted(acronyms(alias)), body_index=None,
                extra=True, extra_fields=x)


def build_plan(si: Path, lib: list[dict], heading: str = REF_HEADING, extra: dict | None = None) -> dict:
    doc = jc.read_member(si)
    units = list(paragraph_units(doc))
    heads = [k for k, (_, sub, t, kind) in enumerate(units) if kind == "w:p" and t.strip().startswith(heading)]
    if not heads:
        raise ValueError(f"reference heading not found: {heading!r}")
    h = heads[-1]
    ref_units = [u for u in units[h + 1:] if u[2].strip() and u[3] == "w:p"]
    entries = []
    for bi, _, t, _ in ref_units:
        e = parse_reference(t)
        e["body_index"] = bi
        entries.append(e)
    if not entries or any(not e["year"] or not e["first_author"] for e in entries):
        bad = [e["raw"][:80] for e in entries if not e["year"] or not e["first_author"]]
        raise ValueError(f"reference list unparsable ({len(entries)} entries); unparsed: {bad}")

    extra = extra or {}
    for x in extra.get("entries", []):
        entries.append(extra_entry(x))
    aliases = extra.get("aliases", [])

    def resolves(sur, yr):
        return bool(link_key(sur, yr, entries)[0])

    occs, unclassified = [], []
    for bi, sub, t, kind in units[:h]:
        if not t.strip():
            continue
        o, u = parse_occurrences(t, resolves)
        for al in aliases:             # year-less short form of a listed source, e.g. "Report 12"
            for m in re.finditer(re.escape(al["text"]), t):
                if any(x["start"] < m.end() and m.start() < x["end"] for x in o):
                    continue
                rep, lead = [m.end(), m.end()], True           # default: insert the marker after the literal
                if al.get("replace"):                           # replace a typed year part, e.g. "(2022)"
                    k = m.group(0).rfind(al["replace"])
                    if k < 0:
                        continue
                    rep, lead = [m.start() + k, m.start() + k + len(al["replace"])], False
                x = dict(form="alias", start=m.start(), end=m.end(), text=m.group(0),
                         keys=[dict(surname=al["entry"], names=[al["entry"]], et_al=False, year=al["year"])],
                         rep=rep, rep_lead=lead)
                if al.get("note"):
                    x["note"] = al["note"]
                o.append(x)
        o.sort(key=lambda x: x["start"])
        u = [y for y in u if not any(x["form"] == "alias" and x["start"] <= y["start"] < x["end"] for x in o)]
        for x in o:
            x.update(body_index=bi, sub_index=sub, kind=kind)
        for x in u:
            x.update(body_index=bi, sub_index=sub)
        occs += o
        unclassified += u
    if not occs:
        pre = premarked_census(units[:h])
        if not pre:
            raise ValueError("no in-text citations found")
        return premarked_plan(si, units[h][0], entries, lib, pre, unclassified)

    by_doi: dict[str, list] = {}
    for r in lib:
        if r["doi"]:
            by_doi.setdefault(r["doi"], []).append(r)
    by_id = {r["id"]: r for r in lib}
    for e in entries:
        e["plan"] = match_entry(e, lib, by_doi)
        if e.get("extra") and e["plan"]["status"] == "NEEDS_INSERT":
            e["plan"]["insert_fields"] = dict(e["extra_fields"], source_text=e["raw"])

    cited: set[int] = set()
    cited_not_listed: dict[tuple, int] = {}
    distinct = set()
    for n, o in enumerate(occs):
        o["id"] = n
        ok = True
        markers = []
        for k in o["keys"]:
            idx, how = link_key(k["surname"], k["year"], entries)
            distinct.add((norm_name(k["surname"]), k["year"]))
            k["link"] = how
            k["entries"] = idx
            if len(idx) != 1:
                k["state"] = "AMBIGUOUS_LINK" if idx else "CITED_NOT_LISTED"
                if not idx:
                    cited_not_listed[(k["surname"], k["year"])] = cited_not_listed.get((k["surname"], k["year"]), 0) + 1
                ok = False
                continue
            e = entries[idx[0]]
            cited.add(idx[0])
            k["entry_status"] = e["plan"]["status"]
            k["rec"] = e["plan"]["rec"]
            if len(k["names"]) == 2 and not k["et_al"] and len(e["surnames"]) >= 2 \
                    and norm_name(k["names"][1]) != norm_name(e["surnames"][1]):
                k["warn"] = f"second author differs: text {k['names'][1]!r} list {e['surnames'][1]!r}"
            if e["plan"]["rec"] is None:
                k["state"] = e["plan"]["status"]
                ok = False
                continue
            r = by_id[e["plan"]["rec"]]
            k["state"] = "RESOLVED"
            markers.append(f"{r['surname']}, {r['year']} #{r['id']}")
        o["resolved"] = ok
        o["marker"] = "{" + "; ".join(markers) + "}" if ok else None
        for k in o["keys"]:
            k.pop("names", None)

    counts = {}
    for e in entries:
        counts[e["plan"]["status"]] = counts.get(e["plan"]["status"], 0) + 1
    listed_not_cited = [dict(index=i, first_author=e["first_author"], year=e["year"], raw=e["raw"][:120])
                        for i, e in enumerate(entries) if i not in cited]
    summary = dict(
        occurrences=len(occs), occurrences_resolved=sum(o["resolved"] for o in occs),
        distinct_keys=len(distinct), list_entries=len(entries),
        MATCHED_DOI=counts.get("MATCHED_DOI", 0), MATCHED_TITLE=counts.get("MATCHED_TITLE", 0),
        AMBIGUOUS=counts.get("AMBIGUOUS", 0), NEEDS_INSERT=counts.get("NEEDS_INSERT", 0),
        cited_not_listed=len(cited_not_listed), listed_not_cited=len(listed_not_cited),
        fuzzy_links=sum(1 for o in occs for k in o["keys"] if k.get("link") == "fuzzy"),
        unclassified=len(unclassified))
    for e in entries:
        e.pop("first_norm"), e.pop("acr"), e.pop("lib_surname_norm", None)
    return dict(source=str(si), reference_heading_index=units[h][0], summary=summary, occurrences=occs,
                entries=entries,
                cited_not_listed=[dict(surname=s, year=y, occurrences=n) for (s, y), n in cited_not_listed.items()],
                listed_not_cited=listed_not_cited, unclassified=unclassified)


MARKER = re.compile(r"\{([^{}]*#\d+[^{}]*)\}")
MARKER_KEY = re.compile(r"#(\d+)(@@author-year)?")


def premarked_census(units) -> list[dict]:
    """{Author, Year #N} markers already in the body (an SI the author converted to EndNote markers).

    One row per marker: body index, the record numbers in order, and whether the marker asks for
    the author-year (narrative) form, which CWYW prints with the author name in a numbered style."""
    out = []
    for bi, sub, t, kind in units:
        for m in MARKER.finditer(t):
            keys = MARKER_KEY.findall(m.group(1))
            out.append(dict(body_index=bi, sub_index=sub, text=m.group(0),
                            recs=[int(n) for n, _ in keys],
                            author_year=any(flag for _, flag in keys)))
    return out


def premarked_plan(si: Path, heading_index: int, entries: list, lib: list, pre: list,
                   unclassified: list) -> dict:
    """Plan for an SI whose citations are already EndNote markers (a source SI
    that carries markers and no typed citation, plus the typed list).

    Nothing in the body is rewritten (occurrences = []); `apply` only drops the typed list. Every
    marker's record must exist in the library, else the pipeline stops as for NEEDS_INSERT."""
    by_doi: dict[str, list] = {}
    for r in lib:
        if r["doi"]:
            by_doi.setdefault(r["doi"], []).append(r)
    by_id = {r["id"]: r for r in lib}
    for e in entries:
        e["plan"] = match_entry(e, lib, by_doi)
    recs = [n for x in pre for n in x["recs"]]
    distinct = sorted(set(recs))
    missing = [n for n in distinct if n not in by_id]
    listed = {e["plan"]["rec"] for e in entries if e["plan"]["rec"] is not None}
    listed_not_cited = [dict(index=i, first_author=e["first_author"], year=e["year"], raw=e["raw"][:120])
                        for i, e in enumerate(entries) if e["plan"]["rec"] not in set(distinct)]
    cited_not_listed = [dict(surname=by_id[n]["surname"] if n in by_id else "?", year=by_id[n]["year"]
                             if n in by_id else "?", occurrences=recs.count(n), rec=n)
                        for n in distinct if n not in listed]
    counts = {}
    for e in entries:
        counts[e["plan"]["status"]] = counts.get(e["plan"]["status"], 0) + 1
    summary = dict(
        occurrences=0, occurrences_resolved=0, premarked_markers=len(pre),
        premarked_citations=len(recs), distinct_keys=len(distinct), records_missing=len(missing),
        author_year_markers=sum(x["author_year"] for x in pre), list_entries=len(entries),
        MATCHED_DOI=counts.get("MATCHED_DOI", 0), MATCHED_TITLE=counts.get("MATCHED_TITLE", 0),
        AMBIGUOUS=0, NEEDS_INSERT=len(missing),
        # informational here: the typed list is removed and CWYW rebuilds it from the markers
        cited_not_listed=0, cited_not_in_typed_list=len(cited_not_listed),
        listed_not_cited=len(listed_not_cited), fuzzy_links=0, unclassified=len(unclassified))
    for e in entries:
        for k in ("first_norm", "acr", "lib_surname_norm"):
            e.pop(k, None)
    return dict(source=str(si), mode="premarked", reference_heading_index=heading_index,
                summary=summary, occurrences=[], premarked=pre, premarked_records=distinct,
                records_missing=missing, entries=entries, cited_not_listed=[],
                cited_not_in_typed_list=cited_not_listed, listed_not_cited=listed_not_cited,
                unclassified=unclassified)


def write_insert_spec(plan: dict, path: Path) -> int:
    """Collect the en_insert spec of every NEEDS_INSERT entry; review notes go to stdout.
    Nothing is inserted: the spec is the input to en_insert.py (dry run first, approval-gated)."""
    spec = []
    for i, e in enumerate(plan["entries"]):
        p = e["plan"]
        if p["status"] != "NEEDS_INSERT" or "insert_spec" not in p:
            continue
        spec.append(p["insert_spec"])
        for n in p.get("insert_review", []):
            print(f"  [REVIEW] entry {i}: {n}")
    path.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"insert spec written: {path} ({len(spec)} record(s)); next: en_insert.py --spec {path}")
    return len(spec)


def print_summary(plan: dict) -> None:
    s = plan["summary"]
    print("SI citation plan (read-only)")
    for k, v in s.items():
        print(f"  {k:<22} {v}")
    for i, e in enumerate(plan["entries"]):
        st = e["plan"]["status"]
        if st not in ("MATCHED_DOI", "MATCHED_TITLE") or e["plan"]["notes"]:
            print(f"  [{st}] entry {i}: {e['raw'][:90]}  {'; '.join(e['plan']['notes'])}")
    for c in plan["cited_not_listed"]:
        print(f"  [CITED_NOT_LISTED] {c['surname']} {c['year']} x{c['occurrences']}")
    if plan.get("mode") == "premarked":
        print("  mode: premarked (body already holds EndNote markers; only the typed list is dropped)")
        for n in plan["records_missing"]:
            print(f"  [RECORD_MISSING] marker #{n} has no record in the library")
        for c in plan["cited_not_in_typed_list"]:
            print(f"  [INFO] cited #{c['rec']} {c['surname']} {c['year']} is not in the typed list")
    for c in plan["listed_not_cited"]:
        print(f"  [LISTED_NOT_CITED] {c['raw'][:90]}")
    for u in plan["unclassified"]:
        print(f"  [UNCLASSIFIED] {u['text'][:70]!r} ({u['reason']})")
    for o in plan["occurrences"]:
        if o.get("note"):
            print(f"  [NOTE] occurrence {o['id']} {o['text'][:50]!r}: {o['note']}")
        for k in o["keys"]:
            if k.get("link") == "fuzzy" or k.get("warn"):
                print(f"  [WARN] occurrence {o['id']} {o['text'][:50]!r}: {k.get('warn') or 'fuzzy link'}")


def exit_code(plan: dict) -> int:
    s = plan["summary"]
    bad = (s["occurrences_resolved"] != s["occurrences"] or s["AMBIGUOUS"] or s["NEEDS_INSERT"]
           or s["cited_not_listed"])
    return 1 if bad else 0


def main() -> int:
    jc.setup_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="map typed citations to library records (read-only)")
    p.add_argument("si", type=Path)
    p.add_argument("--library", type=Path, required=True, help="COPY of sdb.eni (opened mode=ro)")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--heading", default=REF_HEADING)
    p.add_argument("--extra", type=Path, help="JSON: {entries:[{alias,year,authors,title,...}], aliases:[{text,entry,year}]}")
    p.add_argument("--insert-spec", type=Path,
                   help="also write the NEEDS_INSERT entries as an en_insert.py --spec JSON")
    q = sub.add_parser("apply", help="rewrite typed citations as EndNote markers and drop the typed list")
    q.add_argument("si", type=Path)
    q.add_argument("plan", type=Path)
    q.add_argument("out", type=Path)
    q.add_argument("--keep-list", action="store_true", help="leave the typed reference list in place")
    q.add_argument("--allow-unresolved", action="store_true", help="leave occurrences without a record typed")
    a = ap.parse_args()
    if a.cmd == "apply":
        import si_apply
        if a.out.resolve() == a.si.resolve():
            print("ERROR: output must differ from input")
            return 2
        plan = json.loads(a.plan.read_text(encoding="utf-8"))
        try:
            return si_apply.apply_plan(a.si, plan, a.out, a.keep_list, a.allow_unresolved)
        except (ValueError, KeyError, IndexError, OSError) as exc:
            print(f"BLIND: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
    try:
        lib = load_library(a.library)
        extra = json.loads(a.extra.read_text(encoding="utf-8")) if a.extra else None
        plan = build_plan(a.si, lib, a.heading, extra)
    except (ValueError, sqlite3.Error, OSError, KeyError) as exc:
        print(f"BLIND: {exc}", file=sys.stderr)
        return 2
    a.out.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    print_summary(plan)
    print(f"plan written: {a.out}")
    if a.insert_spec:
        write_insert_spec(plan, a.insert_spec)
    return exit_code(plan)


if __name__ == "__main__":
    sys.exit(main())
