"""
csl_guard.py — guard a Zotero / Mendeley citation refresh the way cwyw_guard.py guards CWYW.

    python csl_guard.py precheck doc.docx            # exit 1 on BLOCK (--force overrides)
    python csl_guard.py snapshot doc.docx -o s.json  # before Refresh in Word
    python csl_guard.py verify s.json doc.docx       # after; exit 1 = do not trust the refresh

precheck findings (BLOCK stops the run, WARN is reported):
  BLOCK deleted-field   a CSL citation inside a tracked deletion. Measured for EndNote (CWYW
                        resurrects it, references/cwyw-update-and-failure-modes.md); assumed for Zotero/Mendeley until a real
                        document shows otherwise. Accept or reject the revision first.
  BLOCK malformed       payload json does not parse or has no citationItems: the add-in cannot
                        refresh it and will drop or error on it.
  WARN  overridden      manual override / dontUpdate: a refresh keeps the typed text, so a wrong
                        record behind it stays invisible.
  WARN  hand-edited     rendered text differs from what the manager last wrote (plainCitation,
                        plainTextFormattedCitation): Zotero asks to keep or discard such edits.
  WARN  unlinked        an item with no URI: rendered from embedded itemData, not from a library.
  WARN  duplicate-id    two citations share a citationID (copy-paste): a refresh can merge them.
  WARN  mixed-managers  EndNote and CSL citations in one document; each add-in sees only its own.
  WARN  revisions       other tracked changes (EndNote's SHIFT case was in such a document).

verify = cite_core.verify_order (SHIFT / RESURRECTED / missing / extra) plus, for author-year
renderings, that each rendered citation names its first author's surname and year.

Status: the payload formats come from the managers' docs; fixtures are hand-built
(tests/test_csl_guard.py). Neither add-in was available for testing, so no round trip through a real
Refresh has been observed yet.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cite_core  # noqa: E402
import en_fields  # noqa: E402
from cwyw_guard import has_other_revisions  # noqa: E402

CSL_MANAGERS = {"zotero", "mendeley"}


def _norm(t):
    return re.sub(r"\s+", " ", t or "").strip()


def precheck_citations(cs, xml=b""):
    findings = []
    csl = [(i, c) for i, c in enumerate(cs) if c.get("manager") in CSL_MANAGERS]
    for i, c in csl:
        if c["deleted"]:
            findings.append(("BLOCK", "deleted-field", i, "tracked-deleted %s citation %r" % (
                c["manager"], c["rendered"][:40])))
            continue
        if not c["cites"]:
            findings.append(("BLOCK", "malformed", i, "%s payload unreadable (%s), rendered %r" % (
                c["manager"], c.get("error", "no citationItems"), c["rendered"][:40])))
            continue
        if c.get("overridden"):
            findings.append(("WARN", "overridden", i, "manual override, rendered %r" % c["rendered"][:40]))
        elif c.get("expected") and _norm(c["expected"]) != _norm(c["rendered"]):
            findings.append(("WARN", "hand-edited", i, "rendered %r, manager wrote %r" % (
                c["rendered"][:40], c["expected"][:40])))
        for x in c["cites"]:
            if not x["uri"]:
                findings.append(("WARN", "unlinked", i, "%s %s (%s) has no item URI" % (
                    x["author"], x["year"], x["key"])))
    ids = Counter(c.get("citation_id") for _, c in csl if c.get("citation_id") and not c["deleted"])
    for cid, n in ids.items():
        if n > 1:
            findings.append(("WARN", "duplicate-id", -1, "citationID %s used by %d citations" % (cid, n)))
    managers = {c.get("manager") for c in cs if c["cites"]}
    if csl and "endnote" in managers:
        findings.append(("WARN", "mixed-managers", -1, "managers in this document: %s" % sorted(managers)))
    n_rev = has_other_revisions(xml) if xml else 0
    if n_rev:
        findings.append(("WARN", "revisions", -1, "%d tracked-change element(s); accept them on a "
                         "copy before trusting a refresh" % n_rev))
    return findings


def precheck(docx):
    xml = en_fields.read_document_xml(docx)
    cs = en_fields.citations(xml)
    return cs, precheck_citations(cs, xml)


def _csl_only(cs):
    return [c for c in cs if c.get("manager") in CSL_MANAGERS]


def rendered_problems(cs):
    out = []
    for c in _csl_only(cs):
        txt = c["rendered"]
        if c["deleted"] or not re.search(r"[A-Za-z]{2}", txt):   # numbered style: nothing to compare
            continue
        for x in c["cites"]:
            if x["author"] and x["author"].lower() not in txt.lower():
                out.append("citation %r cites %s but does not name %r" % (txt[:50], x["key"], x["author"]))
            elif x["year"] and x["year"] not in txt:
                out.append("citation %r cites %s but lacks its year %s" % (txt[:50], x["key"], x["year"]))
    return out


def snapshot(docx):
    snap = cite_core.snapshot(_csl_only(en_fields.docx_citations(docx)))
    snap["docx"] = os.path.basename(docx)
    return snap


def verify(snap, docx):
    cs = _csl_only(en_fields.docx_citations(docx))
    return cite_core.verify_order(snap, cs) + rendered_problems(cs)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("precheck"); p.add_argument("docx"); p.add_argument("--force", action="store_true")
    p = sub.add_parser("snapshot"); p.add_argument("docx"); p.add_argument("-o", "--out", required=True)
    p = sub.add_parser("verify"); p.add_argument("snapshot"); p.add_argument("docx")
    args = ap.parse_args(argv)

    if args.cmd in ("precheck", "snapshot") and not os.path.exists(args.docx):
        print("[ERR] not found: %s" % args.docx)
        return 2
    if args.cmd == "precheck":
        cs, findings = precheck(args.docx)
        by = Counter(c.get("manager") for c in cs)
        print("citations: %d (%s)" % (len(cs), ", ".join("%s %d" % kv for kv in sorted(by.items()))))
        for level, code, _i, msg in findings:
            print("  %-5s %-14s %s" % (level, code, msg))
        blocks = [f for f in findings if f[0] == "BLOCK"]
        if not _csl_only(cs):
            print("precheck: no Zotero/Mendeley citations found (EndNote documents: cwyw_guard.py)")
            return 0
        print("precheck: %s" % ("BLOCKED (%d)" % len(blocks) if blocks and not args.force
                                else "ok" + (" (forced)" if blocks else "")))
        return 1 if blocks and not args.force else 0
    if args.cmd == "snapshot":
        snap = snapshot(args.docx)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(snap, fh, indent=1)
        print("snapshot: %d group(s), %d deleted record(s) -> %s" % (
            len(snap["groups"]), len(snap["deleted_keys"]), args.out))
        return 0
    with open(args.snapshot, encoding="utf-8") as fh:
        snap = json.load(fh)
    problems = verify(snap, args.docx)
    for p in problems[:40]:
        print("  FAIL " + p)
    print("verify: %s" % ("%d problem(s) — do not trust this refresh" % len(problems) if problems else "ok"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
