#!/usr/bin/env python
"""invariant_diff.py — prove a converted manuscript says exactly what its source said (S5).

A journal conversion may change formatting, citation style, the journal line and the
order of back-matter blocks. It must not change one word or number of the content.
This compares the two body texts with every citation masked to one token and the
reference list cut off, then requires:

  1. the same multiset of paragraphs (any edited sentence or number fails here)
  2. the same order, except paragraphs moved inside the back matter (when allowed)
  3. the same multiset of numeric tokens (reported separately, for a readable failure)

The only permitted text substitution is the source journal line -> target journal line.

Supplementary Information (S3b): the typed reference list sits under the LAST "S<n>. Supplementary
References" heading (an earlier hit is a table-of-contents line) and is cut like "References".
With --plan PLAN.json (si_citations.py plan) the SOURCE side is first given the markers the plan
assigns to its typed citations, and its citation census is taken from the plan, so the check proves
that the rendered SI differs from the source only by citation form.

Usage:
  python invariant_diff.py SOURCE.docx CONVERTED.docx --from bite --to cej [--allow-back-matter-moves]
                           [--plan PLAN.json]
Exit: 0 invariant holds | 1 content differs | 2 BLIND (could not parse)
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jr_common as jc  # noqa: E402

SI_REF_HEADING = re.compile(r"^S\d+\.\s*Supplementary\s+References?$", re.I)


def ref_cut(items) -> int | None:
    """Index of the reference-list heading in [(span, text)]: the LAST "S<n>. Supplementary References"
    paragraph when the document has one (SI), else the first "References" paragraph."""
    si = [i for i, (sp, t) in enumerate(items) if sp.kind == "w:p" and SI_REF_HEADING.match(t.strip())]
    if si:
        return si[-1]
    for i, (sp, t) in enumerate(items):
        if sp.kind == "w:p" and t.strip().lower() in ("references", "reference"):
            return i
    return None


def items_with_plan(doc: str, plan: dict | None):
    """[(span, text)] like jc.body_texts; with a plan the typed citations carry their markers."""
    if not plan or plan.get("mode") == "premarked":
        return jc.body_texts_cite_fields(doc), {}
    import si_apply as sa
    from si_citations import paragraph_units
    by_unit: dict[tuple, list[dict]] = {}
    for o in plan["occurrences"]:
        if o.get("marker"):
            by_unit.setdefault((o["body_index"], o.get("sub_index")), []).append(o)
    units: dict[int, list] = {}
    for bi, sub, t, kind in paragraph_units(doc):
        units.setdefault(bi, []).append((sub, t))
    out, recs = [], {}
    for bi, span in enumerate(jc.body_spans(doc)):
        parts, nums = [], []
        for sub, t in units.get(bi, []):
            occs = sorted(by_unit.get((bi, sub), []), key=lambda x: x["start"])
            parts.append(sa.visible_after(t, occs) if occs else t)
            for o in occs:
                nums += [k["rec"] for k in o["keys"]]
        out.append((span, "".join(parts)))
        recs[bi] = nums
    return out, recs


NUM = re.compile(r"(?<![\w.])[-−]?\d+(?:[.,]\d+)*(?:\s?%)?")
BACK_HINTS = ("credit authorship", "declaration of competing", "acknowledg",
              "data availability", "declaration of generative ai", "funding")


def census(docx: Path, plan: dict | None = None) -> dict[str, list[list[int]]]:
    """masked paragraph text -> list of cited record-number sequences (one per occurrence).

    With a plan (typed source SI) the record numbers come from the plan, not from fields."""
    doc = jc.read_member(docx)
    items, recs = items_with_plan(doc, plan)
    cut = ref_cut(items)
    out: dict[str, list[list[int]]] = {}
    for i, (span, t) in enumerate(items):
        if cut is not None and i >= cut:
            break
        nums = recs.get(i, []) if plan else jc.citation_census(span.xml(doc))
        if nums:
            out.setdefault(jc.mask_citations(t.strip()), []).append(nums)
    return out


def content(docx: Path, swap: dict[str, str], plan: dict | None = None) -> tuple[list[str], int]:
    """Normalized non-empty paragraphs up to the reference list, and the back-matter start."""
    out, back = [], None
    items, _ = items_with_plan(jc.read_member(docx), plan)
    cut = ref_cut(items)
    for i, (span, t) in enumerate(items):
        if cut is not None and i >= cut:
            break
        s = t.strip()
        if not s:
            continue
        low = s.lower()
        s = swap.get(s, s)
        if back is None and any(low.startswith(h) for h in BACK_HINTS) and len(s) < 80:
            back = len(out)
        out.append(jc.mask_citations(s))
    return out, (back if back is not None else len(out))


def main():
    jc.setup_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=Path)
    ap.add_argument("converted", type=Path)
    ap.add_argument("--from", dest="src_prof", required=True)
    ap.add_argument("--to", dest="dst_prof", required=True)
    ap.add_argument("--allow-back-matter-moves", action="store_true")
    ap.add_argument("--show", type=int, default=12, help="max differing paragraphs to print")
    ap.add_argument("--plan", type=Path, help="si_citations.py PLAN.json for a typed-citation source SI")
    a = ap.parse_args()
    plan = json.loads(a.plan.read_text(encoding="utf-8")) if a.plan else None
    try:
        sp, dp = jc.load_profile(a.src_prof), jc.load_profile(a.dst_prof)
        swap = {}
        if sp.get("journal_line") and dp.get("journal_line"):
            swap[sp["journal_line"]] = dp["journal_line"]
        src, sback = content(a.source, swap, plan)
        dst, dback = content(a.converted, {})
    except Exception as exc:
        print(f"BLIND: {type(exc).__name__}: {exc}")
        sys.exit(2)
    if not src or not dst:
        print(f"BLIND: empty body (source {len(src)}, converted {len(dst)} paragraphs)")
        sys.exit(2)

    fail = False
    cs, cd = Counter(src), Counter(dst)
    only_src, only_dst = cs - cd, cd - cs
    print(f"paragraphs compared: source {len(src)}, converted {len(dst)}")
    if only_src or only_dst:
        fail = True
        print(f"FAIL content: {sum(only_src.values())} source-only, {sum(only_dst.values())} converted-only paragraphs")
        lost = list(only_src.elements())[: a.show]
        new = list(only_dst.elements())[: a.show]
        for s in lost:
            best = difflib.get_close_matches(s, new, n=1, cutoff=0.6)
            print(f"  - {s[:160]}")
            if best:
                diff = [d for d in difflib.ndiff(s.split(), best[0].split()) if d[0] in "+-"]
                print(f"    ~ closest converted paragraph differs by: {' '.join(diff)[:200]}")
        for s in new:
            print(f"  + {s[:160]}")
    else:
        print("PASS content: identical paragraph multiset (citations masked)")

    sm = difflib.SequenceMatcher(a=src, b=dst, autojunk=False)
    moved = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        for i in range(i1, i2):
            moved.append(("src", i))
        for j in range(j1, j2):
            moved.append(("dst", j))
    illegal = [m for m in moved if not a.allow_back_matter_moves
               or (m[0] == "src" and m[1] < sback) or (m[0] == "dst" and m[1] < dback)]
    if only_src or only_dst:
        pass  # order is meaningless once content differs
    elif not moved:
        print("PASS order: identical")
    elif illegal:
        fail = True
        print(f"FAIL order: {len(illegal)} paragraphs out of place outside the allowed region")
        for side, i in illegal[: a.show]:
            print(f"  {side}[{i}] {(src if side == 'src' else dst)[i][:120]}")
    else:
        print(f"PASS order: {len([m for m in moved if m[0] == 'src'])} back-matter paragraphs moved (allowed)")

    # citations: same records, same order, in the same paragraph (catches a CWYW shift,
    # which keeps every field well-formed and only moves which record each one points to)
    # a premarked SI (si_citations premarked mode) carries its records in the markers themselves
    premarked = bool(plan and plan.get("mode") == "premarked")
    cs_, cd_ = census(a.source, None if premarked else plan), census(a.converted)
    shifted = [(k, v, cd_.get(k)) for k, v in cs_.items() if cd_.get(k) != v]
    extra = [k for k in cd_ if k not in cs_]
    nsrc = sum(len(x) for v in cs_.values() for x in v)
    if shifted or extra:
        fail = True
        print(f"FAIL citations: {len(shifted)} paragraphs cite different records or order, {len(extra)} gained citations")
        for k, v, w in shifted[: a.show]:
            print(f"  {k[:70]!r}\n    source {v}\n    convert {w}")
    else:
        print(f"PASS citations: {nsrc} record citations, same records in the same order per paragraph")

    if plan:
        # the regenerated list is cut off above, so prove here that it exists: one numbered entry per
        # distinct cited record (a CWYW save that beat the bibliography leaves none)
        cv_items = jc.body_texts(jc.read_member(a.converted))
        cut = ref_cut(cv_items)
        entries = [t for sp, t in cv_items[(cut or 0) + 1:] if re.match(r"\s*\[\d+\]", t)]
        want = (len(plan["premarked_records"]) if premarked else
                len({k["rec"] for o in plan["occurrences"] if o.get("marker") for k in o["keys"]}))
        if cut is None or len(entries) != want:
            fail = True
            print(f"FAIL bibliography: {len(entries)} numbered entries after the reference heading, "
                  f"{want} distinct cited records expected")
        else:
            print(f"PASS bibliography: {len(entries)} numbered entries = {want} distinct cited records")

    invalid = sum(t.count("INVALID CITATION") for _, t in jc.body_texts(jc.read_member(a.converted)))
    if invalid:
        fail = True
        print(f"FAIL citations: {invalid} '!!! INVALID CITATION !!!' in the converted text (cwyw_update.py unlinks broken fields itself; a leftover means the guarded run was skipped)")

    ns = Counter(n for p in src for n in NUM.findall(p))
    nd = Counter(n for p in dst for n in NUM.findall(p))
    if ns != nd:
        fail = True
        print(f"FAIL numbers: lost {dict((ns - nd).most_common(10))} gained {dict((nd - ns).most_common(10))}")
    else:
        print(f"PASS numbers: {sum(ns.values())} numeric tokens identical")
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    main()
