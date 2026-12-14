#!/usr/bin/env python
"""field_repair.py — unwrap EndNote citation fields whose stored record data is broken (S3 pre-step).

An EN.CITE field keeps its record data either in the instruction text or, for long
records, base64 in <w:fldData> (the ADDIN EN.CITE.DATA pattern). When an earlier edit
truncated that data (for example fldData = "PA==", i.e. the single byte "<"),
CWYW cannot read the field and prints "!!! INVALID CITATION !!!" in its place.

The visible result of such a field is still the unformatted marker {Author, Year #N}.
This script removes the field's own runs (those holding w:fldChar / w:instrText) and
keeps everything else inside it — the marker run, comment ranges, bookmarks — so the
next CWYW run rebuilds the citation from the library. Healthy fields are left alone.

Usage:
  python field_repair.py IN.docx OUT.docx [--dry-run]
Exit: 0 written or nothing to do | 1 refused | 2 bad input
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jr_common as jc  # noqa: E402

_FC = re.compile(r'<w:fldChar w:fldCharType="(begin|separate|end)"(?:[^>]*?/>|[^>]*?>(.*?)</w:fldChar>)', re.S)
_RUN = re.compile(r"<w:r(?:\s[^>]*)?>.*?</w:r>", re.S)


def outer_fields(doc: str):
    """(begin_offset, end_offset_exclusive, begin_payload) of every outermost field."""
    out, depth, start, payload = [], 0, None, None
    for m in _FC.finditer(doc):
        kind = m.group(1)
        if kind == "begin":
            if depth == 0:
                start, payload = m.start(), m.group(2) or ""
            depth += 1
        elif kind == "end":
            depth -= 1
            if depth == 0:
                out.append((start, m.end(), payload))
            if depth < 0:
                raise ValueError(f"unbalanced field end at {m.start()}")
    return out


def run_bounds(doc: str, pos: int) -> tuple[int, int]:
    s = doc.rfind("<w:r>", 0, pos)
    s2 = doc.rfind("<w:r ", 0, pos)
    s = max(s, s2)
    e = doc.find("</w:r>", pos) + len("</w:r>")
    return s, e


def is_broken_endnote(doc: str, b: int, e: int, payload: str = "") -> tuple[bool, str]:
    """Is the outermost field doc[b:e] an EndNote citation whose record data cannot be read?

    The reading is en_fields' (the one EN.CITE parser; review item 7): a husk (no payload
    decodes to a <Cite>) or a <Cite> without a record number. A field inside a tracked
    deletion is not broken text, it is gone text: never flagged. `payload` is unused and
    kept for callers that unpack outer_fields() triples."""
    rb, re_ = run_bounds(doc, b)[0], run_bounds(doc, e - 1)[1]
    seg = doc[rb:re_]
    if "<w:delInstrText" in seg:
        return False, ""
    for cit in jc.en_fields_module().citations(jc.as_document(f"<w:p>{seg}</w:p>")):
        if cit["manager"] != "endnote" or cit["kind"] != "field":
            continue
        if cit["husk"]:
            return True, "no <EndNote> record in the field payload"
        if any(c["recnum"] is None for c in cit["cites"]):
            return True, "a <Cite> has no record number"
    return False, ""


def main():
    jc.setup_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    doc = jc.read_member(a.input)
    edits = []
    for b, e, payload in outer_fields(doc):
        broken, why = is_broken_endnote(doc, b, e, payload)
        if not broken:
            continue
        rb, re_ = run_bounds(doc, b)[0], run_bounds(doc, e - 1)[1]
        seg = doc[rb:re_]
        kept = _RUN.sub(lambda m: "" if re.search(r"<w:fldChar|<w:instrText", m.group(0)) else m.group(0), seg)
        marker = jc.xml_text(kept).strip()
        if not re.fullmatch(r"\{[^{}]*#\d+[^{}]*\}", marker):
            print(f"REFUSED at {b}: broken field ({why}) but its visible text is not a marker: {marker[:60]!r}")
            sys.exit(1)
        edits.append((rb, re_, kept))
        print(f" * unwrap at {b}: {why}; keeps {marker}")
    if not edits:
        print("no broken EndNote fields")
        sys.exit(0)
    if a.dry_run:
        print(f"dry run: {len(edits)} field(s) would be unwrapped")
        sys.exit(0)
    new = jc.splice(doc, edits)
    jc.body_spans(new)
    if [x for _, x in jc.body_texts(new)] != [x for _, x in jc.body_texts(doc)]:
        print("REFUSED: unwrapping changed visible text")
        sys.exit(1)
    try:
        jc.write_member(a.input, a.output, "word/document.xml", new.encode("utf-8"))
    except (OSError, KeyError, ValueError) as exc:
        print(f"REFUSED: could not write the output: {exc}")
        sys.exit(1)
    sys.exit(0 if a.output.exists() else 1)


if __name__ == "__main__":
    main()
