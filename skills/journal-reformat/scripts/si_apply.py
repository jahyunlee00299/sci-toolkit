"""si_apply.py — S3b phase 2: rewrite the typed citations of an SI as EndNote markers (byte-span edits).

Input is the PLAN.json of `si_citations.py plan` (every occurrence carries the visible-text span
`rep` the marker replaces and the marker itself). Each replacement is a splice of raw
document.xml bytes inside the runs that hold the citation text; nothing is re-serialized and the
file is written through jr_common.write_member (see structure_edit.py).

What is replaced (visible-text spans from the plan):
  parenthetical   "(Author et al., 2001)"     -> {Author, 2001 #12}
  narrative       "Author et al. (2018)"      -> "Author et al. {Author, 2018 #N}"   (author words stay)
  bare            "Author et al., 2018"      -> "Author et al. {Author, 2018 #N}" (comma and year replaced)
  alias           "Report 12"                 -> "Report 12 {Agency, 2020 #N}" (marker inserted)
The typed reference-list paragraphs after the last reference heading are removed (the heading
stays); CWYW writes the rendered bibliography at the end of the document.

A citation whose text spans runs is edited only when everything between those runs is plain
run markup (run/rPr/t tags, proofErr, bookmarks); a span that crosses a field, a hyperlink, a
tracked-change boundary, a tab or a line break is REFUSED and reported, never guessed.

Exit (via si_citations.py apply): 0 written | 1 refused (nothing written) | 2 bad input
"""
from __future__ import annotations

import html
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jr_common as jc  # noqa: E402
import field_repair as fr  # noqa: E402

_P = re.compile(r"<w:p\b[^>]*>.*?</w:p>", re.S)
_TOKENS = re.compile(r"(<w:t(?:\s[^>]*)?>)([^<]*)(</w:t>)|<w:tab/>|<w:br/>", re.S)
_ENT = re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|\w+);|.", re.S)
_GAP_OK = re.compile(
    r"</w:t>|</w:r>|<w:r(?:\s[^>]*)?>|<w:rPr>.*?</w:rPr>|<w:rPr/>|<w:t(?:\s[^>]*)?>|"
    r"<w:proofErr\b[^>]*/>|<w:bookmarkStart\b[^>]*/>|<w:bookmarkEnd\b[^>]*/>|<w:lastRenderedPageBreak/>", re.S)


@dataclass
class Char:
    ch: str
    b0: int          # absolute byte offsets of the character in document.xml
    b1: int
    el: int          # index of the owning <w:t>, -1 for tab / br


class Para:
    """Visible-text view of one paragraph fragment with a byte offset for every character."""

    def __init__(self, doc: str, start: int, end: int):
        self.doc, self.start, self.end = doc, start, end
        self.chars: list[Char] = []
        self.els: list[dict] = []        # open_tag(start,end), content(start,end)
        frag = doc[start:end]
        for m in _TOKENS.finditer(frag):
            if m.group(0) in ("<w:tab/>", "<w:br/>"):
                self.chars.append(Char("\t" if m.group(0) == "<w:tab/>" else "\n", start + m.start(), start + m.end(), -1))
                continue
            k = len(self.els)
            c0 = start + m.start(2)
            self.els.append(dict(open=(start + m.start(1), start + m.end(1)), c0=c0, c1=start + m.end(2),
                                 tag=m.group(1)))
            for t in _ENT.finditer(m.group(2)):
                self.chars.append(Char(html.unescape(t.group(0)), c0 + t.start(), c0 + t.end(), k))
        self.text = "".join(c.ch for c in self.chars)


def _gap_ok(doc: str, a: int, b: int) -> bool:
    return _GAP_OK.sub("", doc[a:b]).strip() == ""


def locate(doc: str, spans, bi: int, sub: int | None) -> tuple[int, int]:
    sp = spans[bi]
    if sub is None:
        return sp.start, sp.end
    ms = list(_P.finditer(doc, sp.start, sp.end))
    m = ms[sub]
    return m.start(), m.end()


def plan_edits(doc: str, plan: dict, only_resolved: bool = True):
    """(edits, refusals, applied) for the in-text citations of the plan."""
    spans = jc.body_spans(doc)
    fields = [(b, e) for b, e, _ in fr.outer_fields(doc)]
    edits: dict[int, tuple[int, int, str]] = {}      # keyed by start so a shared open-tag edit is added once
    refusals, applied = [], 0
    paras: dict[tuple, Para] = {}
    for o in plan["occurrences"]:
        if not o.get("marker"):
            continue
        key = (o["body_index"], o.get("sub_index"))
        if key not in paras:
            paras[key] = Para(doc, *locate(doc, spans, *key))
        p = paras[key]
        a, b = o["rep"]
        if p.text[o["start"]:o["end"]] != o["text"]:
            refusals.append((o["id"], "plan is stale: paragraph text differs from the plan"))
            continue
        rep = (" " if o.get("rep_lead") else "") + jc.html_escape(o["marker"])
        if a == b:                                   # insertion after the character a-1
            if a == 0 or p.chars[a - 1].el < 0:
                refusals.append((o["id"], "insertion point is not inside text"))
                continue
            c = p.chars[a - 1]
            pos = c.b1
            if any(f0 < pos < f1 for f0, f1 in fields):
                refusals.append((o["id"], "inside a field"))
                continue
            edits[pos] = (pos, pos, rep)
            _ensure_preserve(edits, p.els[c.el])
            applied += 1
            continue
        cs = p.chars[a:b]
        if any(c.el < 0 for c in cs):
            refusals.append((o["id"], "citation text contains a tab or line break"))
            continue
        if any(f0 < cs[0].b0 < f1 for f0, f1 in fields):
            refusals.append((o["id"], "citation text sits inside a field result"))
            continue
        els = sorted({c.el for c in cs})
        bad = [(x, y) for x, y in zip(els, els[1:])
               if y != x + 1 or not _gap_ok(doc, p.els[x]["c1"], p.els[y]["c0"])]
        if bad:
            refusals.append((o["id"], "citation spans runs separated by non-run markup: "
                                      + doc[p.els[bad[0][0]]["c1"]:p.els[bad[0][1]]["c0"]][:80]))
            continue
        if len(els) == 1:
            edits[cs[0].b0] = (cs[0].b0, cs[-1].b1, rep)
            _ensure_preserve(edits, p.els[els[0]])
        else:
            first, last = els[0], els[-1]
            edits[cs[0].b0] = (cs[0].b0, p.els[first]["c1"], rep)
            _ensure_preserve(edits, p.els[first])
            for k in els[1:-1]:
                e = p.els[k]
                edits[e["c0"]] = (e["c0"], e["c1"], "")
            edits[p.els[last]["c0"]] = (p.els[last]["c0"], cs[-1].b1, "")
            _ensure_preserve(edits, p.els[last])
        applied += 1
    return list(edits.values()), refusals, applied, paras


def _ensure_preserve(edits: dict, el: dict) -> None:
    if "xml:space" not in el["tag"]:
        s, e = el["open"]
        edits.setdefault(s, (s, e, el["tag"][:-1] + ' xml:space="preserve">'))


def host_paragraph(frag: str) -> str:
    """An empty paragraph with the entry's own pPr, minus the two settings that bind it to a new page."""
    open_tag = re.match(r"<w:p\b[^>]*>", frag).group(0)
    m = re.search(r"<w:pPr>.*?</w:pPr>", frag, flags=re.S)
    ppr = re.sub(r"<w:(?:pageBreakBefore|keepNext)(?:\s[^>]*)?/>", "", m.group(0)) if m else ""
    return f"{open_tag}{ppr}</w:p>"


def list_removals(doc: str, plan: dict, units_start_after: int) -> tuple[list[tuple[int, int, str]], list[str]]:
    """Edits that drop the typed reference-list paragraphs (entries parsed by the planner).

    The first entry becomes an empty host paragraph instead of being dropped: with nothing after
    it, the heading (pageBreakBefore + keepNext) was the last paragraph and CWYW wrote the bibliography
    into paragraphs that inherited it, leaving an empty heading-styled paragraph that pushed the list to
    the next page and a blank last page."""
    spans = jc.body_spans(doc)
    edits, problems = [], []
    for e in sorted((e for e in plan["entries"] if e.get("body_index") is not None), key=lambda e: e["body_index"]):
        bi = e["body_index"]
        if bi <= units_start_after:
            problems.append(f"entry body index {bi} is not after the heading")
            continue
        sp = spans[bi]
        frag = sp.xml(doc)
        if sp.kind != "w:p":
            problems.append(f"entry at body {bi} is not a paragraph")
        elif re.search(r"<w:sectPr|<w:commentRange|<w:commentReference", frag):
            problems.append(f"entry at body {bi} carries a section break or comment anchor: " + jc.xml_text(frag)[:50])
        else:
            edits.append((sp.start, sp.end, "" if edits else host_paragraph(frag)))
    return edits, problems


def visible_after(old_text: str, occs: list[dict]) -> str:
    """The text a paragraph should show after the occurrences' replacements (markers inline)."""
    out, pos = [], 0
    for o in sorted(occs, key=lambda x: x["rep"][0]):
        a, b = o["rep"]
        out.append(old_text[pos:a])
        out.append((" " if o.get("rep_lead") else "") + o["marker"])
        pos = b
    out.append(old_text[pos:])
    return "".join(out)


def apply_plan(si: Path, plan: dict, out: Path, keep_list: bool = False, allow_unresolved: bool = False) -> int:
    doc = jc.read_member(si)
    unresolved = [o for o in plan["occurrences"] if not o.get("marker")]
    if unresolved and not allow_unresolved:
        for o in unresolved[:10]:
            print(f"REFUSED: occurrence {o['id']} {o['text'][:50]!r} has no resolved record (insert it first or pass --allow-unresolved)")
        return 1
    edits, refusals, n, paras = plan_edits(doc, plan)
    if refusals:
        for i, why in refusals:
            print(f"REFUSED: occurrence {i}: {why}")
        return 1
    heading = plan["reference_heading_index"]
    removed = 0
    if not keep_list:
        rem, problems = list_removals(doc, plan, heading)
        if problems:
            for p in problems:
                print("REFUSED:", p)
            return 1
        edits += rem
        removed = len(rem)
    new = jc.splice(doc, edits)
    jc.body_spans(new)                                   # still balanced
    # content proof at XML level: every unit before the heading reads exactly as predicted
    from si_citations import paragraph_units
    old_units = list(paragraph_units(doc))
    new_units = list(paragraph_units(new))
    by_key: dict[tuple, list[dict]] = {}
    for o in plan["occurrences"]:
        if o.get("marker"):
            by_key.setdefault((o["body_index"], o.get("sub_index")), []).append(o)
    heads_old = [k for k, u in enumerate(old_units) if u[0] == heading and u[1] is None]
    h = heads_old[0]
    want = []
    for bi, sub, t, kind in old_units[:h + 1]:
        want.append(visible_after(t, by_key[(bi, sub)]) if (bi, sub) in by_key else t)
    got = [t for _, _, t, _ in new_units[:h + 1]]
    if want != got:
        i = next(k for k, (x, y) in enumerate(zip(want, got)) if x != y) if len(want) == len(got) else -1
        print(f"REFUSED: predicted and produced text differ (first at unit {i}): "
              f"{(want[i] if i >= 0 else '')[:90]!r} vs {(got[i] if i >= 0 else '')[:90]!r}")
        return 1
    tail = [t for _, _, t, k in new_units[h + 1:] if t.strip()]
    if not keep_list and tail:
        print(f"REFUSED: {len(tail)} non-empty paragraph(s) remain after the heading: {tail[0][:60]!r}")
        return 1
    try:
        jc.write_member(si, out, "word/document.xml", new.encode("utf-8"))
    except (OSError, KeyError, ValueError) as exc:
        print(f"REFUSED: could not write the output: {exc}")
        return 1
    if not out.exists():
        print("REFUSED: the output was not written")
        return 1
    print(f"markers written: {n} citations in {len(by_key)} paragraphs; typed list entries removed: {removed}; "
          f"left typed (no record): {len(unresolved)}")
    return 0
