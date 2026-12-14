"""
cwyw_guard.py — gates around EndNote's "Update Citations and Bibliography" (CWYW).

Two measured failures pass every existing gate (word_validate, docx_preflight,
INVALID CITATION 0, endnote_biblio_check) because each field still holds a well-formed
citation — just the wrong one:

  * RESURRECTION: a citation field deleted with Track Changes on comes back after CWYW
    (merged into a neighbor, or as a live field next to its replacement).
  * SHIFT: every citation in the document renders one position off.

This tool compares what CWYW was asked to do with what it did:

    python cwyw_guard.py precheck  doc.docx [--db sdb.eni]     # refuse unsafe inputs
    python cwyw_guard.py snapshot  doc.docx -o before.json      # record expected citations
    python cwyw_guard.py verify    before.json doc.docx [--db]  # after CWYW: compare

precheck findings (exit 1 when any BLOCK is present):
  BLOCK  deleted-field   an EN.CITE field inside <w:del> — CWYW resurrects it. Remove it
                         untracked first (SKILL.md, references/cwyw-update-and-failure-modes.md, "A tracked-DELETED citation field...")
  BLOCK  foreign-db      a cite whose db-id is not this library's — CWYW resolves its
                         RecNum against the WRONG library (another paper with that number)
  BLOCK  orphan          RecNum not in the library (or in the trash)
  WARN   unparsed        a marker naming no record verify can track (it would drop out of the
                         snapshot and make its neighbors look shifted)
  WARN   husk-field      an EN.CITE field with no payload whose result is still marker text
  WARN   revisions       other tracked changes present — the SHIFT case was a document with
                         74 revisions; accept them on a copy before trusting CWYW

verify compares the live (non-deleted) citation groups before -> after IN ORDER. Adjacent
groups may merge into one field (CWYW does that legitimately); anything else — a different
record at a position, a deleted record coming back, a group lost — fails. With --db it also
checks that an author-year rendering names each record's first author and year, and that
every {... #N@@author-year} marker came out in the narrative "Author (Year)" form.

Exit: 0 clean | 1 findings | 2 bad input
"""

import argparse
import json
import os
import re
import sqlite3
import sys
import time
import zipfile
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cite_core  # noqa: E402
import en_fields  # noqa: E402

DEFAULT_DB = os.path.expanduser(r"~\Documents\Example Library.Data\sdb\sdb.eni")


# ----------------------------------------------------------------------------- library
class Library:
    def __init__(self, path):
        uri = "file:%s?mode=ro&immutable=1" % path.replace("\\", "/")
        con = sqlite3.connect(uri, uri=True)
        try:
            row = con.execute("SELECT value FROM misc WHERE code=14 AND subcode=0").fetchone()
            v = row[0] if row else b""
            self.db_id = (v.decode() if isinstance(v, bytes) else str(v)).strip()
            self.refs = {rid: (trash, author, year) for rid, trash, author, year in
                         con.execute("SELECT id, trash_state, author, year FROM refs")}
        finally:
            con.close()

    def surname(self, rid):
        a = self.refs.get(rid, (0, "", ""))[1]
        first = a.split("\r")[0]
        return first.split(",")[0].strip() if "," in first else (first.split() or [""])[-1]


# ----------------------------------------------------------------------------- precheck
def has_other_revisions(xml_bytes):
    return len(re.findall(rb"<w:(?:ins|del|moveFrom|moveTo)\b", xml_bytes))


def endnote_only(cs):
    """Zotero / Mendeley citations are csl_guard.py's job; CWYW never touches them."""
    return [c for c in cs if c.get("manager", "endnote") == "endnote"]


def precheck(docx, lib=None):
    xml = en_fields.read_document_xml(docx)
    cs = endnote_only(en_fields.citations(xml))
    findings = []
    for i, c in enumerate(cs):
        recs = [x["recnum"] for x in c["cites"]]
        if c["deleted"] and c["kind"] == "field":
            findings.append(("BLOCK", "deleted-field", i, "tracked-deleted field %s %r" % (recs, c["rendered"][:40])))
        if c["deleted"]:
            continue
        if c["kind"] == "marker" and not c["cites"]:
            findings.append(("WARN", "unparsed", i, "marker %r names no record verify can track; "
                             "it drops out of the snapshot and its neighbors look shifted"
                             % c["rendered"][:50]))
        if c.get("husk"):
            findings.append(("WARN", "husk-field", i, "EN.CITE field with no record payload, result %r "
                             "(fldData husk); CWYW alone turns it into INVALID CITATION — "
                             "cwyw_update.py unlinks it to its marker first"
                             % c["rendered"][:50]))
        for x in c["cites"]:
            if lib and x["db_id"] and x["db_id"] != lib.db_id:
                findings.append(("BLOCK", "foreign-db", i, "#%s %s %s from library %s" % (
                    x["recnum"], x["author"], x["year"], x["db_id"])))
            if lib and x["recnum"] is not None:
                ref = lib.refs.get(x["recnum"])
                if ref is None or ref[0] != 0:
                    findings.append(("BLOCK", "orphan", i, "#%s (%s %s) is %s" % (
                        x["recnum"], x["author"], x["year"], "missing" if ref is None else "in the trash")))
    n_rev = has_other_revisions(xml)
    if n_rev:
        findings.append(("WARN", "revisions", -1, "%d tracked-change element(s); accept them on a "
                         "copy before trusting CWYW (SHIFT case)" % n_rev))
    return cs, findings


# ----------------------------------------------------------------------------- snapshot / verify
def groups(cs):
    """Live citation groups in order: list of tuples of recnums."""
    return [tuple(x["recnum"] for x in c["cites"]) for c in cs if not c["deleted"] and c["cites"]]


align = cite_core.align  # moved to cite_core.py; kept for callers


def rendered_problems(cs, lib):
    out = []
    for c in cs:
        if c["deleted"] or c["kind"] != "field":
            continue
        txt = c["rendered"]
        if not re.search(r"[A-Za-z]{2}", txt):      # numbered style: nothing to compare
            continue
        # A narrative (@@author-year) field in a numbered style prints "Author et al. [12]": the
        # author is shown, the year is not (without this rule a correct document gets false "lacks its year" findings).
        numbered = bool(re.search(r"\[\d+(?:\s*[-–,]\s*\d+)*\]\s*$", txt.strip()))
        for x in c["cites"]:
            sur = lib.surname(x["recnum"])
            year = lib.refs.get(x["recnum"], (0, "", ""))[2]
            if sur and sur.lower() not in txt.lower():
                out.append("field %r cites #%s but does not name %r" % (txt[:50], x["recnum"], sur))
            elif year and year[:4] not in txt and not numbered:
                out.append("field %r cites #%s but lacks its year %s" % (txt[:50], x["recnum"], year))
    return out


def verify(snapshot, docx, lib=None):
    before = [tuple(g) for g in snapshot["groups"]]
    deleted = set(snapshot.get("deleted_recnums", []))
    cs = endnote_only(en_fields.docx_citations(docx))
    left = [c for c in cs if c["kind"] == "marker" and not c["deleted"]]
    after = groups([c for c in cs if c["kind"] == "field"])
    problems = align(before, after)
    still_cited = {r for g in before for r in g}
    back = sorted({r for g in after for r in g} & (deleted - still_cited))
    if back:
        problems.insert(0, "RESURRECTED: record(s) %s were only in deleted citations" % back)
    if left:
        problems.append("%d unformatted marker(s) were not converted: %s" % (
            len(left), [c["rendered"] for c in left[:5]]))
    problems += author_year_problems(snapshot.get("author_year", []), cs)
    if lib:
        problems += rendered_problems(cs, lib)
    return problems


def _narrative(txt):
    """'Kim et al. (2020)' yes, '(Kim et al., 2020)' / '[3]' no."""
    return bool(re.search(r"[A-Za-z]{2}", txt)) and not txt.lstrip().startswith(("(", "["))


def author_year_problems(expected, cs):
    """Each @@author-year marker must render as its own narrative field. Counted per record, so
    the check needs no position alignment and survives CWYW merging neighboring groups."""
    want = Counter(expected)
    got = Counter(c["cites"][0]["recnum"] for c in cs if c["kind"] == "field" and not c["deleted"]
                  and len(c["cites"]) == 1 and _narrative(c["rendered"]))
    return ["#%s: %d @@author-year marker(s), %d narrative field(s)" % (r, n, got[r])
            for r, n in sorted(want.items()) if got[r] < n]


def snapshot(docx):
    cs = endnote_only(en_fields.docx_citations(docx))
    return {"docx": os.path.basename(docx), "groups": [list(g) for g in groups(cs)],
            "deleted_recnums": sorted({x["recnum"] for c in cs if c["deleted"] for x in c["cites"]
                                       if x["recnum"] is not None}),
            "author_year": [x["recnum"] for c in cs if c["kind"] == "marker" and not c["deleted"]
                            for x in c["cites"] if "author-year" in x.get("flags", ())]}


# ----------------------------------------------------------------------------- bibliography wait
# On a long document the macro returned while EndNote was still writing
# the bibliography. A save 3 s later stored the formatted citations but NO EN.REFLIST field, and
# a reference-cutting invariant cannot see an absent list. The wait below is the single place
# that closes that gap (a separate finishing script used to carry it).

def field_census(doc):
    """-> (field count, has an EN.CITE field, has the EN.REFLIST field). Word busy -> raises."""
    n = doc.Fields.Count
    cite = reflist = False
    for f in doc.Fields:
        code = (f.Code.Text or "")
        if "EN.REFLIST" in code:
            reflist = True
        elif "ADDIN EN.CITE" in code:
            cite = True
    return n, cite, reflist


def wait_for_bibliography(doc, timeout=300, poll=3, stable_for=10, sleep=time.sleep, clock=time.time):
    """Block until the bibliography exists and the field count has stopped changing.

    Returns (ok, fields, waited): ok False on timeout; a document with no citation field has
    nothing to wait for and returns ok True at once. COM errors (Word busy) are retried."""
    start = clock()
    last, since = -1, clock()
    n = 0
    while clock() - start < timeout:
        try:
            n, cite, has = field_census(doc)
        except Exception:
            sleep(poll)
            continue
        if not cite and not has:
            return True, n, clock() - start
        if n != last:
            last, since = n, clock()
        if has and clock() - since >= stable_for:
            return True, n, clock() - start
        sleep(poll)
    return False, n, clock() - start


def saved_has_reflist(path):
    """True when the file ON DISK carries the bibliography field (re-read, not Word's word)."""
    with zipfile.ZipFile(path) as z:
        return "EN.REFLIST" in z.read("word/document.xml").decode("utf-8", "replace")


# ----------------------------------------------------------------------------- CLI
def _lib(args):
    path = getattr(args, "db", None)
    if path and os.path.exists(path):
        return Library(path)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("precheck"); p.add_argument("docx"); p.add_argument("--db", default=DEFAULT_DB)
    p = sub.add_parser("snapshot"); p.add_argument("docx"); p.add_argument("-o", "--out", required=True)
    p = sub.add_parser("verify"); p.add_argument("snapshot"); p.add_argument("docx")
    p.add_argument("--db", default=DEFAULT_DB)
    args = ap.parse_args(argv)

    if args.cmd in ("precheck", "snapshot") and not os.path.exists(args.docx):
        print("[ERR] not found: %s" % args.docx)
        return 2
    if args.cmd == "precheck":
        cs, findings = precheck(args.docx, _lib(args))
        print("citations: %d (%d fields, %d markers)" % (
            len(cs), sum(c["kind"] == "field" for c in cs), sum(c["kind"] == "marker" for c in cs)))
        for level, code, i, msg in findings:
            print("  %-5s %-13s %s" % (level, code, msg))
        blocks = [f for f in findings if f[0] == "BLOCK"]
        print("precheck: %s" % ("BLOCKED (%d)" % len(blocks) if blocks else "ok"))
        return 1 if blocks else 0
    if args.cmd == "snapshot":
        snap = snapshot(args.docx)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(snap, fh, indent=1)
        print("snapshot: %d group(s), %d deleted record(s) -> %s" % (
            len(snap["groups"]), len(snap["deleted_recnums"]), args.out))
        return 0
    with open(args.snapshot, encoding="utf-8") as fh:
        snap = json.load(fh)
    problems = verify(snap, args.docx, _lib(args))
    for p in problems[:40]:
        print("  FAIL " + p)
    print("verify: %s" % ("%d problem(s) — do not trust this CWYW output" % len(problems) if problems else "ok"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
