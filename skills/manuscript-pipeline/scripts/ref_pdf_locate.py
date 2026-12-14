#!/usr/bin/env python3
"""Locate the collected PDF of a reference before any web search (read-only).

Queries are DOIs ("10.5555/jx.177.24.7141.1995") or "Author Year" strings.
Per query one line: STORE | refs_pdf | DOWNLOADS | MISSING, plus the EndNote id
(RecNum = refs.id in sdb.eni) and the EndNote attachment count (file_res) when an EndNote
library is configured (--endnote-db or the ENDNOTE_DB environment variable).

Stores = the `refs_dirs` of the paper profile (references/papers/<id>.yaml, read via
paper_profile.py; --paper <id>). The first entry is the canonical store, the rest are
secondary; each is a single flat listing (subfolders skipped, no file reads).
Naming convention: Author_Year_<DOI with each / replaced by _>.pdf
A review store may instead use NN_Author_Year.pdf. That NN is the reference number AT COLLECTION
TIME and nothing keeps it current, so two files can both start with `34_`. Never read a reference
number off a prefix, never renumber by one: key on author + year + DOI, as `match_names` below
does. Whole-list coverage of such a store: `ref_source_coverage.py`.
Exit: 0 every query has a PDF | 1 any MISSING | 2 store unresolvable (BLIND).
"""
import argparse
import re
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")


def doi_slug(doi):
    return doi.strip().lower().replace("/", "_")


def parse_query(q):
    q = q.strip()
    if DOI_RE.match(q):
        return {"kind": "doi", "doi": q, "slug": doi_slug(q)}
    m = re.match(r"^(.+?)\s+((?:19|20)\d{2})$", q)
    if not m:
        raise ValueError(f"query is neither a DOI nor 'Author Year': {q!r}")
    return {"kind": "ay", "author": m.group(1).strip(), "year": m.group(2)}


def match_names(names, query):
    """Return the PDF filenames in `names` that match the parsed query."""
    out = []
    for n in names:
        if not n.lower().endswith(".pdf"):
            continue
        low = n.lower()
        if query["kind"] == "doi":
            if query["slug"] in low:
                out.append(n)
        else:
            # Author_Year as a whole token: at the start or after a number prefix / separator
            # (`Author_Year_DOI.pdf`, `01_Author_Year.pdf`, `Author_Year_Journal.pdf`).
            ay = re.escape(f"{query['author'].lower().replace(' ', '')}_{query['year']}")
            if re.search(r"(?:^|[_\-\s])" + ay + r"(?:[_\-\s.]|$)", low.replace(" ", "")):
                out.append(n)
    return out


def list_pdfs(folder):
    try:
        return sorted(p.name for p in folder.iterdir() if p.is_file())
    except OSError:
        return []


def endnote_info(query, db_override=None):
    """(RecNum or None, attachment count, db path) from the live DB, mode=ro."""
    try:
        path = db_override or os.environ.get("ENDNOTE_DB")
        if not path:
            return None, 0, "ENDNOTE_DB not set"
        if not Path(path).exists():
            return None, 0, str(path)
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        if query["kind"] == "doi":
            row = conn.execute(
                "select id from refs where trash_state=0 and "
                "electronic_resource_number like ?", (f"%{query['doi']}%",)).fetchone()
        else:
            row = conn.execute(
                "select id from refs where trash_state=0 and author like ? and year=?",
                (f"{query['author']}%", query["year"])).fetchone()
        rid = row[0] if row else None
        n = 0
        if rid is not None:
            n = conn.execute("select count(*) from file_res where refs_id=?", (rid,)).fetchone()[0]
        conn.close()
        return rid, n, str(path)
    except Exception as exc:  # DB unreadable is reported, never fatal
        return None, 0, f"unreadable ({exc.__class__.__name__})"


def scan_downloads(query, limit_pages=2):
    """Match first two pages of ~/Downloads/*.pdf by DOI or author+year keywords."""
    reader = None
    try:
        from pypdf import PdfReader as reader
        mode = "pypdf"
    except ImportError:
        try:
            import fitz
            mode = "fitz"
        except ImportError:
            return None
    hits = []
    for f in sorted((Path.home() / "Downloads").glob("*.pdf")):
        try:
            if mode == "pypdf":
                r = reader(str(f))
                text = " ".join((r.pages[i].extract_text() or "") for i in range(min(limit_pages, len(r.pages))))
            else:
                d = fitz.open(str(f))
                text = " ".join(d[i].get_text() for i in range(min(limit_pages, len(d))))
                d.close()
        except Exception:
            continue
        low = text.lower()
        if query["kind"] == "doi":
            ok = query["doi"].lower() in low
        else:
            ok = query["author"].lower() in low and query["year"] in low
        if ok:
            hits.append(f.name)
    return hits


def self_test():
    q1 = parse_query("10.5555/x.1995")
    q2 = parse_query("Sauer 2004")
    names = ["Doe_1995_10.5555_x.1995.pdf",
             "Sauer_2004_10.1016_j.x.2004.01.pdf", "notes.txt"]
    res = []
    res.append(("doi match", match_names(names, q1) == [names[0]]))
    res.append(("author-year match", match_names(names, q2) == [names[1]]))
    res.append(("no match + non-pdf skipped", match_names(names, parse_query("Zhou 2025")) == []))
    res.append(("number-prefixed author-year", match_names(["01_Roe_2022.pdf"], parse_query("Roe 2022")) == ["01_Roe_2022.pdf"]))
    res.append(("author-year not inside another name", match_names(["Lisauer_2004_x.pdf"], q2) == []))
    bad = False
    try:
        parse_query("hello")
    except ValueError:
        bad = True
    res.append(("bad query rejected", bad))
    for name, ok in res:
        print(f"{'PASS' if ok else 'FAIL'} {name}")
    return 0 if all(ok for _, ok in res) else 1


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("queries", nargs="*")
    ap.add_argument("--downloads", action="store_true", help="scan page 1-2 of ~/Downloads/*.pdf")
    ap.add_argument("--paper", help="profile id (paper_profile.py list)")
    ap.add_argument("--refs-dir", action="append", default=[], help="reference store folder (repeatable; replaces the profile)")
    ap.add_argument("--endnote-db", help="path to sdb.eni (default: $ENDNOTE_DB)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.queries:
        ap.error("give at least one DOI or 'Author Year'")
    if a.refs_dir:
        dirs = [Path(d).expanduser() for d in a.refs_dir]
        prof = {"refs_dirs": a.refs_dir}
    elif a.paper:
        import paper_profile as pp
        try:
            prof = pp.load(a.paper)
        except KeyError as e:
            print(f"BLIND: {e}")
            return 2
        dirs = pp.resolve_sub(prof, "refs_dirs") or []
    else:
        print("BLIND: pass --paper <id> or --refs-dir <folder>")
        return 2
    if not dirs or not dirs[0].is_dir():
        print(f"BLIND: canonical reference store not resolvable (refs_dirs={prof.get('refs_dirs')})")
        return 2
    store_names = list_pdfs(dirs[0])
    rp_names = [n for d in dirs[1:] if d.is_dir() for n in list_pdfs(d)]
    missing = 0
    for q in a.queries:
        try:
            pq = parse_query(q)
        except ValueError as e:
            print(f"ERROR | {e}")
            missing += 1
            continue
        rid, natt, dbp = endnote_info(pq, a.endnote_db)
        en = f"EndNote id={rid} attachments={natt}" if rid is not None else f"EndNote not in DB ({dbp})"
        hit = match_names(store_names, pq)
        if hit:
            print(f"STORE | {q} | {hit[0]} | {en}")
            continue
        hit = match_names(rp_names, pq)
        if hit:
            print(f"refs_pdf | {q} | {hit[0]} | {en}")
            continue
        if a.downloads:
            d = scan_downloads(pq)
            if d is None:
                print("note: neither pypdf nor fitz importable, Downloads scan skipped", file=sys.stderr)
            elif d:
                print(f"DOWNLOADS | {q} | {d[0]} | {en}")
                continue
        print(f"MISSING | {q} | - | {en}")
        missing += 1
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
