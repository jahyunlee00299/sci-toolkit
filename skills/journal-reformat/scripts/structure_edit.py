#!/usr/bin/env python
"""structure_edit.py — apply the mechanical structure changes of a journal conversion (S2).

Operations (each optional, in this order):
  --journal-line          replace the source journal line with the target one
  --reorder-back-matter   reorder the back-matter blocks to the target profile order

The new document.xml is a splice of byte spans of the original (no XML re-serialization)
and is written through jr_common.write_member, which copies every other member
byte-for-byte.

Usage:
  python structure_edit.py IN.docx OUT.docx --from bite --to cej --journal-line --reorder-back-matter
Exit: 0 written | 1 refused (nothing written) | 2 bad input
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jr_common as jc  # noqa: E402

_WT = re.compile(r"(<w:t(?:\s[^>]*)?>)([^<]*)(</w:t>)")


def replace_journal_line(doc: str, old: str, new: str) -> tuple[str, str]:
    hits = [s for s, t in jc.body_texts(doc) if t.strip() == old]
    if len(hits) != 1:
        raise RuntimeError(f"journal line {old!r} found {len(hits)} times (need exactly 1)")
    span = hits[0]
    frag = span.xml(doc)
    first = True

    def sub(m):
        nonlocal first
        if first:
            first = False
            return f'{m.group(1)}{jc.html_escape(new)}{m.group(3)}'
        return f"{m.group(1)}{m.group(3)}"

    new_frag = _WT.sub(sub, frag)
    if jc.xml_text(new_frag).strip() != new:
        raise RuntimeError("journal line rewrite did not produce the target text")
    return jc.splice(doc, [(span.start, span.end, new_frag)]), f"journal line -> {new!r}"


def reorder_back_matter(doc: str, names_src: list[str], names_dst: list[str]) -> tuple[str, str]:
    heads = {h.lower() for h in names_src + names_dst}
    items = jc.body_texts(doc)
    starts, refs = [], None
    for i, (s, t) in enumerate(items):
        low = jc.canon_heading(t.strip().lower())
        if s.kind != "w:p":
            continue
        if low in ("references", "reference"):
            refs = i
            break
        for h in heads:
            if low.startswith(h) and len(low) < len(h) + 5:
                starts.append((i, h))
    if refs is None or not starts:
        raise RuntimeError("back matter or References heading not found")
    blocks = []
    for k, (i, h) in enumerate(starts):
        j = starts[k + 1][0] if k + 1 < len(starts) else refs
        blocks.append((h, items[i][0].start, items[j - 1][0].end))
    order = [h.lower() for h in names_dst]
    unknown = [b[0] for b in blocks if b[0] not in order]
    if unknown:
        raise RuntimeError(f"back-matter blocks missing from the target order: {unknown}")
    found = [b[0] for b in blocks]
    if len(set(found)) != len(found):
        raise RuntimeError(f"duplicate back-matter headings: {found}")
    new_seq = sorted(blocks, key=lambda b: order.index(b[0]))
    if [b[0] for b in new_seq] == found:
        return doc, "back matter already in target order"
    region_start, region_end = blocks[0][1], blocks[-1][2]
    # whitespace between blocks travels with the preceding block; the region is contiguous spans
    pieces = {b[0]: doc[b[1]:(blocks[k + 1][1] if k + 1 < len(blocks) else b[2])]
              for k, b in enumerate(blocks)}
    tail = doc[blocks[-1][2]:region_end]
    new_region = "".join(pieces[b[0]] for b in new_seq) + tail
    if len(new_region) != region_end - region_start:
        raise RuntimeError("reorder changed the region length; refusing")
    return (doc[:region_start] + new_region + doc[region_end:],
            "back matter: " + " > ".join(found) + "  =>  " + " > ".join(b[0] for b in new_seq))


def main():
    jc.setup_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--from", dest="src_prof", required=True)
    ap.add_argument("--to", dest="dst_prof", required=True)
    ap.add_argument("--journal-line", action="store_true")
    ap.add_argument("--reorder-back-matter", action="store_true")
    a = ap.parse_args()
    if a.input.resolve() == a.output.resolve():
        print("ERROR: output must differ from input")
        sys.exit(2)
    sp, dp = jc.load_profile(a.src_prof), jc.load_profile(a.dst_prof)
    doc = orig = jc.read_member(a.input)
    log = []
    try:
        if a.journal_line:
            doc, msg = replace_journal_line(doc, sp["journal_line"], dp["journal_line"])
            log.append(msg)
        if a.reorder_back_matter:
            doc, msg = reorder_back_matter(doc, sp.get("back_matter_order", []), dp["back_matter_order"])
            log.append(msg)
    except RuntimeError as exc:
        print(f"REFUSED: {exc}")
        sys.exit(1)
    for m in log:
        print(" *", m)
    if doc == orig:
        print("no change")
        sys.exit(0)
    jc.body_spans(doc)  # re-parse: the result must still be balanced
    try:
        jc.write_member(a.input, a.output, "word/document.xml", doc.encode("utf-8"))
    except (OSError, KeyError, ValueError) as exc:
        print(f"REFUSED: could not write the output: {exc}")
        sys.exit(1)
    if not a.output.exists():
        print("REFUSED: the output was not written")
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
