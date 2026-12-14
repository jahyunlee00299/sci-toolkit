#!/usr/bin/env python3
"""pdf_identity_check.py - verify that a downloaded PDF IS the paper its DOI names.

A correct DOI does not mean the file you downloaded is that paper. Download success and content
identity are independent: a publisher landing page can hand back a different PDF, a proxy or
error page can answer 200 with a PDF header, and an expired session can return a search-result
or "recommended article" PDF. The file name, the DOI and the download manifest can all be right
while the text is another paper.

Identity is scored from combined evidence, never one signal:
  DOI string in the text (+3), title-token overlap (+3 / +2 / +1), first-author surname (+2),
  journal name (+1), year (+1).   >= 5 MATCH, 3-4 SUSPECT, otherwise MISMATCH.
Year or journal alone can never pass: a coincidence on a weak signal is how a wrong file slips
through. Requiring everything over-blocks scanned PDFs.

Usage:
    python pdf_identity_check.py --pdf FILE --doi 10.xxxx/yyy          # one file against Crossref
    python pdf_identity_check.py --manifest summary.json --dir PDF_DIR # every manifest entry that has a DOI
    python pdf_identity_check.py --sweep PDF_DIR                       # everything, incl. files with no DOI recorded
    python pdf_identity_check.py --self-test

The manifest is a JSON list (or {"success": [...]}) of {"file": ..., "doi": ...}.
Exit: 0 = all MATCH, 1 = SUSPECT / unreadable / no text present, 2 = MISMATCH (or a non-article /
name mismatch in --sweep) present.

Needs `pypdf` (or PyPDF2) to read text; Crossref lookups need network access, nothing else does.
Files with no DOI on record (--sweep) are identified from the text itself: the DOI printed in the
first pages, then file-name vs text token overlap, then document kind. Judge the kind from the
first ~600 characters only (a search of the whole text for "editorial" hits publisher boilerplate
and false-flags real papers), and use page count plus structural headings rather than text length.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):   # reconfigure in place: re-wrapping .buffer closes the real stream on gc
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

UA = {"User-Agent": "sci-toolkit-pdf-identity-check/1.0"}
STOP = {"the", "and", "for", "from", "with", "via", "using", "a", "an", "of", "in", "on", "to", "by",
        "its", "into", "at", "as", "is", "are", "be", "new", "novel", "study", "approach",
        "analysis", "effect", "effects", "role"}


def _reader(pdf: Path):
    try:
        from pypdf import PdfReader
    except ImportError:  # pragma: no cover
        from PyPDF2 import PdfReader  # type: ignore
    return PdfReader(str(pdf))


def head_text(pdf: Path, pages: int = 2) -> str:
    """Text of the first N pages. A scan returns an empty string, which is itself a signal."""
    try:
        r = _reader(pdf)
        n = min(pages, len(r.pages))
        return " ".join(" ".join((r.pages[i].extract_text() or "").split()) for i in range(n))
    except Exception as exc:  # a corrupt PDF is also a verdict
        return f"__READ_ERROR__ {type(exc).__name__}"


def crossref(doi: str) -> dict | None:
    url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=25) as resp:
            msg = json.load(resp)["message"]
    except Exception:
        return None
    au = msg.get("author") or []
    return {"title": (msg.get("title") or [""])[0],
            "journal": (msg.get("container-title") or [""])[0],
            "year": ((msg.get("issued", {}).get("date-parts") or [[None]])[0] or [None])[0],
            "first_author": (au[0].get("family") if au else "") or ""}


def _tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", (s or "").lower()) if w not in STOP}


def score(pdf_text: str, meta: dict, doi: str) -> tuple[int, list[str], list[str]]:
    """Combined-evidence score: (points, hits, misses)."""
    t = pdf_text.lower()
    hits: list[str] = []
    misses: list[str] = []
    pts = 0
    if doi.lower() in t:
        hits.append("DOI+3")
        pts += 3
    else:
        misses.append("DOI")
    tt = _tokens(meta.get("title", ""))
    if tt:
        ov = len(tt & _tokens(pdf_text)) / len(tt)
        for lim, p in ((0.6, 3), (0.35, 2), (0.2, 1)):
            if ov >= lim:
                hits.append(f"title{ov:.0%}+{p}")
                pts += p
                break
        else:
            misses.append(f"title{ov:.0%}")
    fa = (meta.get("first_author") or "").lower()
    if len(fa) >= 3:
        if fa in t:
            hits.append(f"author:{fa}")
            pts += 2
        else:
            misses.append(f"author:{fa}")
    jt = _tokens(meta.get("journal", ""))
    if jt and len(jt & _tokens(pdf_text)) / len(jt) >= 0.5:
        hits.append("journal+1")
        pts += 1
    elif jt:
        misses.append("journal")
    yr = meta.get("year")
    if yr and str(yr) in t:
        hits.append(f"year:{yr}+1")
        pts += 1
    elif yr:
        misses.append(f"year:{yr}")
    return pts, hits, misses


def verdict(pts: int, pdf_text: str) -> str:
    if pdf_text.startswith("__READ_ERROR__"):
        return "UNREADABLE"
    if len(pdf_text.strip()) < 200:
        return "NO_TEXT"  # a scan: a person has to look
    if pts >= 5:
        return "MATCH"
    if pts >= 3:
        return "SUSPECT"
    return "MISMATCH"


def check_one(pdf: Path, doi: str, meta: dict | None = None) -> dict:
    txt = head_text(pdf)
    meta = meta if meta is not None else (crossref(doi) or {})
    pts, hits, misses = score(txt, meta, doi)
    return {"file": pdf.name, "doi": doi, "verdict": verdict(pts, txt), "score": pts,
            "hits": hits, "misses": misses,
            "expected_title": (meta.get("title") or "")[:90], "pdf_head": txt[:110]}


HEAD_ONLY = ("book review", "features books", "book reviews", "editorial", "table of contents", "front matter")
ANYWHERE = ("erratum", "corrigendum", "retraction notice", "jstor.org/stable")
STRUCT = ("abstract", "introduction", "materials and methods", "results", "discussion", "references")


def reverse_identify(pdf: Path) -> dict:
    """Identify a PDF that has no DOI on record (a manifest blind spot)."""
    txt = head_text(pdf)
    if txt.startswith("__READ_ERROR__"):
        return {"file": pdf.name, "verdict": "UNREADABLE", "found_doi": "", "pdf_head": txt[:110]}
    if len(txt.strip()) < 200:
        return {"file": pdf.name, "verdict": "NO_TEXT", "found_doi": "", "pdf_head": txt[:110],
                "note": "probably a scan: check by eye"}
    try:
        n_pages = len(_reader(pdf).pages)
    except Exception:
        n_pages = 0
    m = re.search(r"10\.\d{4,9}/[A-Za-z0-9._;()/:+-]+", txt)
    found = m.group(0).rstrip(".,;)") if m else ""
    stem = re.sub(r"^\d+_", "", pdf.stem)
    ft = _tokens(stem.replace("_", " "))
    ov = (len(ft & _tokens(txt)) / len(ft)) if ft else 0.0
    low = txt.lower()
    kind = next((g for g in HEAD_ONLY if g in low[:600]), "") or next((g for g in ANYWHERE if g in low), "")
    has_struct = any(s in low for s in STRUCT)
    if kind:
        v = "NOT_ARTICLE"
    elif 0 < n_pages <= 2 and not has_struct:
        v = "NOT_ARTICLE"
    elif ov >= 0.4:
        v = "NAME_OK"
    elif ov >= 0.2:
        v = "NAME_WEAK"
    else:
        v = "NAME_MISMATCH"  # the file name and the text point at different papers
    return {"file": pdf.name, "verdict": v, "found_doi": found, "name_overlap": round(ov, 2),
            "doc_kind": kind, "pdf_head": txt[:110]}


_META = dict(title="Kinetic characterization of malate dehydrogenase from Escherichia coli",
             journal="Journal of Biological Chemistry", year=2015, first_author="Alvarez")
SELF_TEST = [
    ("matching paper", "Kinetic characterization of malate dehydrogenase from Escherichia coli Alvarez "
     "Journal of Biological Chemistry 2015 10.1000/example.123 " + "x " * 120, _META, "10.1000/example.123", "MATCH"),
    ("unrelated paper under the right DOI", "Notes on place names in medieval Italian poetry Revista de Letras "
     "Universidade 2005 " + "y " * 120, _META, "10.1000/example.123", "MISMATCH"),
    ("only the year coincides: must not pass", "Some unrelated paper about polymers 2015 " + "z " * 120,
     dict(_META, title="Kinetic characterization of malate dehydrogenase"), "10.1000/example.123", "MISMATCH"),
    ("scan with no text", "  ", dict(title="Anything", journal="J", year=2000, first_author="Kim"), "10.1/x", "NO_TEXT"),
]


def self_test() -> int:
    print("pdf_identity_check self-test\n" + "=" * 58)
    bad = 0
    for desc, txt, meta, doi, exp in SELF_TEST:
        pts, _, _ = score(txt, meta, doi)
        got = verdict(pts, txt)
        bad += got != exp
        print(f"[{'OK  ' if got == exp else 'FAIL'}] {desc:40} expect={exp:9} got={got:9} (score={pts})")
    print("=" * 58)
    print("ALL PASS" if not bad else f"FAILED {bad}/{len(SELF_TEST)}")
    return 1 if bad else 0


def _entries(man):
    return man.get("success", man) if isinstance(man, dict) else man


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdf")
    ap.add_argument("--doi")
    ap.add_argument("--manifest", help="JSON list of {file, doi}")
    ap.add_argument("--dir", help="folder holding the PDFs named in the manifest")
    ap.add_argument("--sweep", metavar="DIR", help="identify every PDF, including those with no DOI on record")
    ap.add_argument("--json", help="write the result rows to this JSON file")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    if a.sweep:
        base = Path(a.sweep)
        known: dict[str, str] = {}
        man = base / "_download_summary.json"
        if man.exists():
            for e in _entries(json.loads(man.read_text(encoding="utf-8"))):
                if e.get("file") and e.get("doi"):
                    known[e["file"]] = e["doi"]
        out = [check_one(p, known[p.name]) if p.name in known else reverse_identify(p)
               for p in sorted(base.glob("*.pdf"))]
        bad = [r for r in out if r["verdict"] in ("MISMATCH", "NAME_MISMATCH", "NOT_ARTICLE", "UNREADABLE", "NO_TEXT")]
        weak = [r for r in out if r["verdict"] in ("SUSPECT", "NAME_WEAK")]
        for r in bad + weak:
            print(f"[{r['verdict']:13}] {r['file'][:58]}")
            print(f"      pdf says : {r.get('pdf_head', '')[:92]}")
            if r.get("found_doi"):
                print(f"      DOI in text: {r['found_doi']}")
            if r.get("expected_title"):
                print(f"      expected : {r['expected_title']}")
        print("=" * 58)
        print(f"total={len(out)}  clean={len(out) - len(bad) - len(weak)}  weak={len(weak)}  bad={len(bad)}")
        if a.json:
            Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        return 2 if bad else (1 if weak else 0)

    rows: list[dict] = []
    if a.pdf and a.doi:
        rows.append(check_one(Path(a.pdf), a.doi))
    elif a.manifest and a.dir:
        base = Path(a.dir)
        for e in _entries(json.loads(Path(a.manifest).read_text(encoding="utf-8"))):
            doi, fn = e.get("doi"), e.get("file")
            if not doi or not fn:
                continue
            p = base / fn
            if not p.exists():
                rows.append({"file": fn, "doi": doi, "verdict": "FILE_MISSING", "score": 0,
                             "hits": [], "misses": [], "pdf_head": ""})
                continue
            rows.append(check_one(p, doi))
    else:
        ap.print_help()
        return 0

    order = {"MISMATCH": 0, "SUSPECT": 1, "UNREADABLE": 2, "NO_TEXT": 3, "FILE_MISSING": 4, "MATCH": 5}
    rows.sort(key=lambda r: order.get(r["verdict"], 9))
    for r in rows:
        print(f"[{r['verdict']:12}] score={r['score']:2}  {r['file'][:56]}")
        if r["verdict"] != "MATCH":
            print(f"      DOI      : {r['doi']}")
            print(f"      expected : {r.get('expected_title', '')}")
            print(f"      pdf says : {r.get('pdf_head', '')[:95]}")
            if r.get("misses"):
                print(f"      misses   : {', '.join(r['misses'][:5])}")
    n_bad = sum(r["verdict"] == "MISMATCH" for r in rows)
    n_sus = sum(r["verdict"] in ("SUSPECT", "UNREADABLE", "NO_TEXT", "FILE_MISSING") for r in rows)
    print("=" * 58)
    print(f"total={len(rows)}  MATCH={sum(r['verdict'] == 'MATCH' for r in rows)}  SUSPECT={n_sus}  MISMATCH={n_bad}")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 2 if n_bad else (1 if n_sus else 0)


if __name__ == "__main__":
    sys.exit(main())
