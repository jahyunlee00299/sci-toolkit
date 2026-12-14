#!/usr/bin/env python3
"""Read the drafted paragraphs of a dictate run for the Word renderer (`--prose`).

The scaffold never writes a sentence of its own. With `--prose` it places paragraphs
that manuscript-pipeline's dictate mode drafted and gated, and only those:

    refused   when the run has no gate record, when a slice or the ledger changed after
              the gate ran, or when a slice is recorded as failed
              (manuscript-pipeline `scripts/dictate_gate.py` owns that verdict)
    resolved  `{{N:nid}}` becomes value plus unit, `{{N:nid|word}}` becomes the word,
              `{{N:= expr}}` the computed value; a token that cannot be resolved refuses
              the render instead of reaching the page
    kept      a hole stays the literal `[[HOLE:kind:id|need]]` token, so the counter
              (`hole_check.py`) reads in the docx exactly what it reads in the state
    heading   a slice whose first line is `## <title>` (the Experimental section, dictate
              U10) carries a subsection heading; the renderer numbers it
    separate  highlights and the cover letter are not part of the manuscript: they are
              gated like every section and rendered to their own files beside the docx

Usage (module):  load(run_dir) -> Prose;  split_holes(text);  canonical_holes(lines)
"""
import os
import sys
from collections import Counter
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))


class Refused(Exception):
    """The run may not be rendered. `rc` is 1 (a gate finding) or 2 (BLIND)."""

    def __init__(self, rc, lines):
        super().__init__(lines[0] if lines else "refused")
        self.rc = rc
        self.lines = list(lines)


def _pipeline_scripts():
    """manuscript-pipeline/scripts: the sibling skill beside this one."""
    for base in (HERE, os.path.realpath(HERE)):
        cand = os.path.normpath(os.path.join(base, "..", "..", "manuscript-pipeline", "scripts"))
        if os.path.isfile(os.path.join(cand, "dictate_gate.py")):
            return cand
    raise Refused(2, ["manuscript-pipeline/scripts/dictate_gate.py not found beside this "
                      "skill: the gate cannot be checked"])


def _pipeline():
    path = _pipeline_scripts()
    if path not in sys.path:
        sys.path.insert(0, path)
    import dictate_gate  # noqa: PLC0415
    import dictate_judge  # noqa: PLC0415
    import draft_ground  # noqa: PLC0415
    import hole_check  # noqa: PLC0415
    return dictate_gate, dictate_judge, draft_ground, hole_check


# Drafted sections that are not part of the manuscript docx: slug -> title of their file.
SEPARATE = {"highlights": "Highlights", "cover_letter": "Cover letter"}


class Paras(list):
    """Paragraph texts of one section, with `headings[i]` (str or None) before paragraph i."""

    def __init__(self, texts=(), headings=None):
        super().__init__(texts)
        self.headings = list(headings) if headings is not None else [None] * len(self)


class Prose:
    """sections: slug -> Paras (tokens resolved, holes literal), in slice order; the
    manuscript sections only. separate: the same for the slugs of SEPARATE."""

    def __init__(self, sections, holes, n_slices, separate=None):
        self.sections = sections
        self.holes = holes            # Counter of (kind, id) over the manuscript paragraphs
        self.n_slices = n_slices
        self.separate = separate or {}
        self.separate_holes = {s: canonical_holes(ps) for s, ps in self.separate.items()}
        self.placed = set()

    def take(self, *slugs):
        """Paragraphs of the first of `slugs` that was drafted, and mark it as placed."""
        for s in slugs:
            if s in self.sections and s not in self.placed:
                self.placed.add(s)
                return self.sections[s]
        return None

    def unplaced(self):
        return sorted(set(self.sections) - self.placed)


def canonical_holes(lines):
    """Counter of (kind, id) for the canonical holes in `lines`."""
    _, _, _, hole_check = _pipeline()
    return Counter((h["kind"], h["id"]) for h in hole_check.scan_text(list(lines), "s")[0]
                   if h.get("dialect") == "canonical")


def legacy_hole_count(lines):
    _, _, _, hole_check = _pipeline()
    return sum(1 for h in hole_check.scan_text(list(lines), "s")[0]
               if h.get("dialect") == "legacy")


def docx_lines(path):
    """Paragraph texts of a docx, read the way hole_check reads them."""
    _, _, _, hole_check = _pipeline()
    try:
        return hole_check._read_lines(Path(path))
    except hole_check.Blind as exc:
        raise Refused(2, [f"rendered file cannot be read back: {exc}"]) from exc


def scaffold_style():
    """Paragraph style of every paragraph the renderer adds around the drafted prose; one
    definition, in manuscript-pipeline `dictate_judge.SCAFFOLD_STYLE` (J2 skips it)."""
    _, judge, _, _ = _pipeline()
    return judge.SCAFFOLD_STYLE


def docx_prose_lines(path):
    """Paragraph texts of a rendered docx that do NOT carry the scaffold style."""
    _, judge, _, hole_check = _pipeline()
    try:
        return [t for _, t in judge.docx_draft_lines(Path(path))]
    except hole_check.Blind as exc:
        raise Refused(2, [f"rendered file cannot be read back: {exc}"]) from exc


def split_holes(text):
    """[(chunk, is_hole)] so a hole can be written as its own red run."""
    _, _, _, hole_check = _pipeline()
    out, pos = [], 0
    for m in hole_check.CANON_RE.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], False))
        out.append((m.group(0), True))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], False))
    return out


def load(run_dir):
    """Gate-checked, token-resolved paragraphs of the run; raises Refused."""
    gate, judge, dg, _ = _pipeline()
    run = Path(run_dir)
    try:
        findings, files = gate.verify(run)
    except gate.Blind as exc:
        raise Refused(2, [f"BLIND: {exc}"]) from exc
    if findings:
        raise Refused(1, [f"{f['code']:<13} {f['loc']}  {f['text']}" for f in findings]
                      + ["re-draft or re-gate the slices above "
                         "(dictate_gate.py <run> --record), then render again"])
    try:
        ledger = dg.load_ledger(str(run / "ledger.json"))
    except dg.Blind as exc:
        raise Refused(2, [f"BLIND: {exc}"]) from exc
    sections, problems = {}, []
    for rel, path in files.items():
        slug = rel.split("/")[1]
        raw = path.read_text(encoding="utf-8").splitlines()
        lines = [ln.strip() for ln in judge.render_lines(raw, ledger)]
        heading = None
        if lines and lines[0].startswith("#"):
            heading = lines[0].lstrip("#").strip()
            lines = lines[1:]
        text = " ".join(lines).strip()
        if dg.TOKEN_OPEN_RE.search(text + (heading or "")):
            problems.append(f"UNRESOLVED    {rel}  a number token could not be resolved")
        if "#" in text.split(" ", 1)[0]:
            problems.append(f"HEADING       {rel}  a heading line that is not the first line")
        sec = sections.setdefault(slug, Paras())
        sec.append(text)
        sec.headings.append(heading)
    if problems:
        raise Refused(1, problems)
    body = {s: ps for s, ps in sections.items() if s not in SEPARATE}
    side = {s: ps for s, ps in sections.items() if s in SEPARATE}
    return Prose(body, canonical_holes(p for ps in body.values() for p in ps), len(files), side)
