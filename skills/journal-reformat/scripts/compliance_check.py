#!/usr/bin/env python
"""compliance_check.py — measure a manuscript against a target journal profile (S1).

Read-only. Every check reports PASS / FAIL / AUTHOR / INFO with the measured value:
  FAIL   a mechanical gap a later stage fixes (S2 structure, S3 citations)
  AUTHOR a gap only the author can close (wording, length, a missing file)
  INFO   measured, no rule attached

Usage:
  python compliance_check.py MAIN.docx --profile cej [--si SI.docx]
         [--highlights HIGHLIGHTS.docx|.txt] [--ga GA.png] [--json OUT.json]

Exit: 0 no FAIL/AUTHOR | 1 at least one FAIL or AUTHOR | 2 BLIND (could not parse)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jr_common as jc  # noqa: E402

BACK_MATTER_HINTS = ("credit authorship", "declaration of competing", "acknowledg",
                     "data availability", "declaration of generative ai", "funding")


class Report:
    def __init__(self):
        self.rows: list[dict] = []

    def add(self, cid, status, what, value, rule="", fix=""):
        self.rows.append(dict(id=cid, status=status, check=what, value=value, rule=rule, fix=fix))

    def worst(self) -> int:
        return 1 if any(r["status"] in ("FAIL", "AUTHOR") for r in self.rows) else 0

    def print(self):
        for r in self.rows:
            line = f"{r['status']:<6} {r['id']:<4} {r['check']}: {r['value']}"
            if r["rule"]:
                line += f"  (rule: {r['rule']})"
            if r["fix"] and r["status"] in ("FAIL", "AUTHOR"):
                line += f"  -> {r['fix']}"
            print(line)


def words(s: str) -> int:
    return len(s.split())


def locate(texts):
    """Index the landmarks of an Elsevier-shaped main text."""
    idx = {}
    for i, (span, t) in enumerate(texts):
        s = t.strip()
        low = s.lower()
        if "abstract" not in idx and re.search(r"abstract\s*$", low) or low == "abstract":
            idx.setdefault("abstract_head", i)
        if low.startswith("keywords"):
            idx.setdefault("keywords", i)
        if re.match(r"^1\.?\s+introduction\b", low):
            idx.setdefault("intro", i)
        if any(low.startswith(h) for h in BACK_MATTER_HINTS) and len(s) < 80:
            idx.setdefault("back", i)
        if low in ("references", "reference") and span.kind == "w:p":
            idx["refs"] = i
    return idx


LIBRARY = jc.endnote_library_default()


def page_range_defects(doc: str, refs: list[str], library: Path = LIBRARY):
    """-> (entry numbers whose record holds a page range but whose entry shows a single page,
    number of journal-article entries whose record holds a range), or None without a library.

    The bibliography is numbered by first citation, so entry [n] is the n-th distinct cited
    record. Only journal articles are judged: the pattern is `(Year) first–last` with the
    en dash EndNote prints (a DOI carries ASCII hyphens, so it cannot match)."""
    import sqlite3
    if not Path(library).exists():
        return None
    sys.path.insert(0, str(jc.endnote_script("en_fields.py").parent))
    import en_fields
    order: list[int] = []
    for c in en_fields.citations(doc.encode("utf-8")):
        if c["deleted"]:
            continue
        for x in c["cites"]:
            if x["recnum"] not in order:
                order.append(x["recnum"])
    con = sqlite3.connect(f"file:{Path(library).as_posix()}?mode=ro&immutable=1", uri=True)
    try:
        rec = {i: (t, p or "") for i, t, p in con.execute("SELECT id, reference_type, pages FROM refs")}
    finally:
        con.close()
    lost, withrange = [], 0
    for r in refs:
        m = re.match(r"^\[(\d+)\]", r.strip())
        if not m or not 0 < int(m.group(1)) <= len(order):
            continue
        n = int(m.group(1))
        typ, pages = rec.get(order[n - 1], (None, ""))
        if typ != 0 or not re.search(r"\d\s*[-–—]\s*\d", pages):
            continue
        withrange += 1
        if not re.search(r"\(\d{4}\)\s+[A-Za-z]?\d+–[A-Za-z]?\d+", r):
            lost.append(n)
    return lost, withrange


def check_main(doc: str, settings: str, prof: dict, rep: Report):
    texts = jc.body_texts(doc)
    idx = locate(texts)
    lim = prof.get("limits", {})

    ins, dels = jc.tracked_change_counts(doc)
    rep.add("C00", "PASS" if ins + dels == 0 else "FAIL", "tracked changes", f"ins={ins} del={dels}",
            "resolve before conversion", "accept/reject in Word first")

    first = next((t.strip() for _, t in texts if t.strip()), "")
    want = prof.get("journal_line")
    if want:
        rep.add("C01", "PASS" if first == want else "FAIL", "journal line", repr(first[:70]),
                repr(want), "S2 structure_edit")

    # abstract: paragraph after the 'Abstract' heading (or the run that ends with it)
    a = idx.get("abstract_head")
    if a is not None and a + 1 < len(texts):
        n = words(texts[a + 1][1])
        rep.add("C02", "PASS" if n <= lim.get("abstract_words", 10**9) else "AUTHOR", "abstract words",
                n, f"<= {lim.get('abstract_words')}", "shorten the abstract")
    else:
        rep.add("C02", "FAIL", "abstract", "not found", "", "check title page layout")

    k = idx.get("keywords")
    if k is not None:
        kws = [x.strip() for x in texts[k][1].split(":", 1)[-1].split(";") if x.strip()]
        ok = lim.get("keywords_min", 0) <= len(kws) <= lim.get("keywords_max", 99)
        rep.add("C03", "PASS" if ok else "AUTHOR", "keywords", f"{len(kws)} {kws}",
                f"{lim.get('keywords_min')}-{lim.get('keywords_max')}")

    if "intro" in idx:
        end = idx.get("back", idx.get("refs", len(texts)))
        body = texts[idx["intro"]:end]
        cap = [t for s, t in body if re.match(r"^(Fig\.|Figure|Scheme|Table)\s*\d", t.strip())]
        bw = sum(words(jc.mask_citations(t)) for _, t in body)
        cw = sum(words(t) for t in cap)
        limit = lim.get("body_words", 10**9)
        rep.add("C04", "PASS" if bw <= limit else "AUTHOR", "body words (Intro..Conclusions, captions incl.)",
                f"{bw} (captions {cw}, tables incl.)", f"<= {limit}")
        figs = [t for t in cap if re.match(r"^(Fig\.|Figure|Scheme)\s*\d", t.strip())]
        rep.add("C05", "PASS" if len(figs) <= lim.get("figures_max", 99) else "AUTHOR", "figures + schemes",
                len(figs), f"<= {lim.get('figures_max')}")
    else:
        rep.add("C04", "FAIL", "body", "'1. Introduction' not found", "", "")

    lay = prof.get("layout", {})
    if lay.get("line_numbers"):
        ok = "<w:lnNumType" in doc
        rep.add("C06", "PASS" if ok else "FAIL", "line numbering", ok, "continuous", "Layout > Line Numbers")
    if lay.get("single_column"):
        cols = re.findall(r'<w:cols\b[^>]*w:num="(\d+)"', doc)
        ok = all(c == "1" for c in cols)
        rep.add("C08", "PASS" if ok else "FAIL", "single column", cols or ["1"], "1")
    if lay.get("no_strike_underline"):
        n = len(re.findall(r"<w:strike(?:/>| w:val=\"(?:1|true)\")", doc)) + \
            len(re.findall(r'<w:u w:val="(?!none)', doc))
        rep.add("C09", "PASS" if n == 0 else "AUTHOR", "strike/underline runs", n, "0")

    tb = prof.get("tables", {})
    bad = []
    for s, _ in texts:
        if s.kind != "w:tbl":
            continue
        x = s.xml(doc)
        v = re.search(r'<w:(insideV|left|right|start|end) w:val="(?!nil|none)', x)
        sh = re.search(r'<w:shd [^>]*w:fill="(?!auto|FFFFFF|ffffff)', x)
        if (tb.get("no_vertical_rules") and v) or (tb.get("no_shading") and sh):
            bad.append(jc.xml_text(x)[:30])
    rep.add("C10", "PASS" if not bad else "AUTHOR", "tables without vertical rules/shading",
            f"{len(bad)} offending", "none", "remove borders in Word")

    # back matter order; acknowledgements directly before references
    want_order = [h.lower() for h in prof.get("back_matter_order", [])]
    seen = []
    for i, (s, t) in enumerate(texts):
        low = jc.canon_heading(t.strip().lower())
        for h in want_order:
            if low.startswith(h) and len(low) < len(h) + 5:
                seen.append(h)
    if want_order:
        ok = seen == [h for h in want_order if h in seen] and (not seen or seen[-1] == want_order[-1])
        rep.add("C12", "PASS" if ok else "FAIL", "back-matter order", " > ".join(seen),
                " > ".join(want_order), "S2 structure_edit --reorder-back-matter")

    # citations
    m = re.search(r'EN\.Layout" w:val="[^"]*?&lt;Style&gt;(.*?)&lt;/Style&gt;', settings)
    style = m.group(1) if m else None
    want_style = prof.get("endnote_style")
    if want_style:
        rep.add("C13", "PASS" if style == want_style else "FAIL", "EndNote document style", style,
                want_style, "S3 endnote_style.py set + cwyw_update.py")
    body_txt = "\n".join(t for _, t in texts[: idx.get("refs", len(texts))])
    lit = re.findall(r"\{[^{}]*#\d+[^{}]*\}", body_txt)
    ay = re.findall(r"\((?:[A-Z][^()]*?,\s*(?:19|20)\d{2}[a-z]?(?:;\s*)?)+\)", body_txt)
    # typed narrative form 'Author et al. (2025)' / 'Author and Author (2019a)'
    ay += re.findall(r"\b[A-Z][\w'’\-]+(?: et al\.| and [A-Z][\w'’\-]+)\s\((?:19|20)\d{2}[a-z]?\)", body_txt)
    num = re.findall(r"\[\d+(?:\s*[–\-,]\s*\d+)*\]", body_txt)
    if prof.get("citation", {}).get("kind") == "numbered":
        ok = not lit and not ay and num
        rep.add("C14", "PASS" if ok else "FAIL", "in-text citations numbered",
                f"literal={len(lit)} author-year={len(ay)} numbered={len(num)}", "[n] only",
                "S3 CWYW update with the target style")
    if prof.get("citation", {}).get("position") == "in_line":
        # raised [n]: the text reads right, so C14 passes it; the result runs carry vertAlign
        raised = len(re.findall(r'<w:vertAlign w:val="superscript"/>(?:(?!</w:r>).)*?<w:t[^>]*>\[\d', doc, flags=re.S))
        rep.add("C14b", "PASS" if not raised else "FAIL", "numbered citations in line, not raised",
                f"raised [n] runs={raised}", "0", "CEJ.ens citation templates: profiles/cej_ens_edits.json bit_clears")
    nfld = doc.count("ADDIN EN.CITE")
    rep.add("C15", "INFO", "EndNote citation fields", nfld)
    inv = body_txt.count("INVALID CITATION")
    rep.add("C18", "PASS" if not inv else "FAIL", "INVALID CITATION in text", inv, "0",
            "cwyw_update.py (guarded) unlinks broken fields itself; run the pipeline's CWYW step")
    import field_repair as fr
    broken = [b for b, e, p in fr.outer_fields(doc) if fr.is_broken_endnote(doc, b, e, p)[0]]
    rep.add("C19", "PASS" if not broken else "FAIL", "EndNote fields with broken record data", len(broken), "0",
            "cwyw_update.py unlinks these before the macro (without it CWYW prints INVALID CITATION)")
    if "refs" in idx:
        refs = [t for _, t in texts[idx["refs"] + 1:] if t.strip()]
        rep.add("C16", "INFO", "reference entries", len(refs), "",
                "")
        if prof.get("citation", {}).get("kind") == "numbered" and refs:
            ok = all(re.match(r"^\[\d+\]", r.strip()) for r in refs)
            rep.add("C17", "PASS" if ok else "FAIL", "reference list numbered", refs[0][:60], "[n] ...",
                    "S3 CWYW update")
            if ok:
                rf = prof.get("reference_format", {})
                doi = sum("doi" in r.lower() for r in refs)
                if rf.get("doi"):
                    rep.add("C20", "PASS" if doi >= 0.8 * len(refs) else "AUTHOR", "references with DOI",
                            f"{doi}/{len(refs)}", ">= 80%", "EndNote: Edit CEJ.ens > Bibliography Templates, add DOI")
                if rf.get("page_range"):
                    defects = page_range_defects(doc, refs)
                    if defects is not None:
                        lost, withrange = defects
                        rep.add("C21", "PASS" if not lost else "AUTHOR",
                                "journal articles whose record has a page range but the entry shows one page",
                                f"{len(lost)}/{withrange}" + (f" (#{', #'.join(map(str, lost[:8]))})" if lost else ""),
                                "0 (records holding one page or an article number print it as is)",
                                "ens_build.py (page-number format) or the record's Pages field")
                    else:
                        single = sum(bool(re.search(r"\(\d{4}\)\s+[A-Za-z]?\d+\.?\s*$", r)) for r in refs)
                        rep.add("C21", "PASS" if single == 0 else "AUTHOR", "references showing first page only",
                                f"{single}/{len(refs)} (library not readable: cannot tell article numbers from cut ranges)",
                                "full page range",
                                "EndNote: Edit CEJ.ens > Page Numbers > show the full range")
    return texts, idx


def check_si(si: Path, prof: dict, rep: Report):
    doc = jc.read_member(si)
    texts = jc.body_texts(doc)
    full = "\n".join(t for _, t in texts)
    ay = re.findall(r"\((?:[A-Z][^()]*?,\s*(?:19|20)\d{2}[a-z]?(?:;\s*)?)+\)|[A-Z][a-z]+ et al\. \((?:19|20)\d{2}\)", full)
    num = re.findall(r"\[\d+(?:\s*[–\-,]\s*\d+)*\]", full)
    nfld = doc.count("ADDIN EN.CITE")
    if prof.get("citation", {}).get("kind") == "numbered":
        rep.add("S01", "PASS" if not ay else "FAIL", "SI citations numbered",
                f"author-year={len(ay)} numbered={len(num)} fields={nfld}", "[n]",
                "S3b si_citations (independent SI list)" if prof.get("si_references") == "independent" else "S3b")
    omml = doc.count("<m:oMath")
    rep.add("S02", "INFO", "SI equations as OMML (editable)", omml)
    ins, dels = jc.tracked_change_counts(doc)
    rep.add("S00", "PASS" if ins + dels == 0 else "FAIL", "SI tracked changes", f"ins={ins} del={dels}")


def check_highlights(path: Path, prof: dict, rep: Report):
    lim = prof.get("limits", {})
    if path.suffix.lower() == ".docx":
        lines = [t for _, t in jc.body_texts(jc.read_member(path))]
    else:
        lines = path.read_text(encoding="utf-8").splitlines()
    items = [re.sub(r"^[•\-\*\s]+", "", x).strip() for x in lines]
    items = [x for x in items if x and x.lower() != "highlights"]
    long = [(len(x), x[:40]) for x in items if len(x) > lim.get("highlight_chars", 85)]
    ok = lim.get("highlights_min", 0) <= len(items) <= lim.get("highlights_max", 99) and not long
    rep.add("H01", "PASS" if ok else "AUTHOR", "highlights", f"n={len(items)} over-length={long}",
            f"{lim.get('highlights_min')}-{lim.get('highlights_max')} bullets, <= {lim.get('highlight_chars')} chars")
    rep.add("H02", "PASS" if "highlights" in path.name.lower() else "AUTHOR", "highlights file name",
            path.name, "contains 'highlights'")


def check_ga(path: Path, prof: dict, rep: Report):
    from PIL import Image
    g = prof.get("graphical_abstract", {})
    w, h = Image.open(path).size
    ok = w >= g.get("min_width_px", 0) and (w > h or not g.get("landscape"))
    rep.add("G01", "PASS" if ok else "AUTHOR", "graphical abstract size", f"{w}x{h}px",
            f">= {g.get('min_width_px')} px wide, landscape")


def main():
    jc.setup_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("main", type=Path)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--si", type=Path)
    ap.add_argument("--highlights", type=Path)
    ap.add_argument("--ga", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    prof = jc.load_profile(a.profile)
    rep = Report()
    try:
        doc = jc.read_member(a.main)
        settings = jc.read_member(a.main, "word/settings.xml")
        check_main(doc, settings, prof, rep)
        if prof.get("layout", {}).get("page_numbers"):
            import zipfile
            with zipfile.ZipFile(a.main) as z:
                feet = [z.read(n).decode("utf-8") for n in z.namelist()
                        if re.match(r"word/(footer|header)\d*\.xml$", n)]
            ok = any(re.search(r"\bPAGE\b", f) for f in feet)
            rep.add("C07", "PASS" if ok else "FAIL", "page number field", ok, "in header/footer",
                    "Insert > Page Number")
        if a.si:
            check_si(a.si, prof, rep)
        if a.highlights:
            check_highlights(a.highlights, prof, rep)
        else:
            rep.add("H01", "AUTHOR", "highlights", "no file given", "separate file required", "S4 package")
        if a.ga:
            check_ga(a.ga, prof, rep)
    except Exception as exc:  # a parse failure must never look like a pass
        print(f"BLIND: {type(exc).__name__}: {exc}")
        sys.exit(2)
    print(f"# {a.main.name} vs {prof['journal']} (profile {Path(prof['_path']).name}, guide {prof.get('retrieved')})")
    rep.print()
    if a.json:
        a.json.write_text(json.dumps(rep.rows, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(rep.worst())


if __name__ == "__main__":
    main()
