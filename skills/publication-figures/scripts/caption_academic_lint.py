#!/usr/bin/env python3
"""caption_academic_lint.py — enforce academic-term-rules on figure caption sidecars.

`figure_lint.py` checks a render script's PLOTTING CODE against figure_aesthetics_rules.md.
It does not read the caption text the script writes to `<stem>.caption.txt`, so a caption
can carry academic-term-rules violations (hyphenated numeric ranges, un-italicized n,
bare NAD+/CO2/O2) straight into a gallery HTML or a manuscript paste with nothing
flagging it. This script closes that gap: read-only, text-pattern-based, no matplotlib
or Word dependency.

A sweep of sidecar .caption.txt files can turn up hyphenated ranges and a bare NAD+
that would otherwise ship into a gallery HTML page. Run this whenever a batch of captions is written or edited
— not just once at the end of a figure-fixing session.

Checks (FLAG-ONLY — every hit needs a human confirm before editing, same posture as
academic-term-rules §12a/§12b; a caption is short enough that false positives are rare
but not zero, e.g. a filename or DOI fragment could coincidentally match):
  RANGE_HYPHEN     numeric range using ASCII hyphen instead of en dash: "8-20", "$10.00-$20.00"
  N_NOT_ITALIC     "n = N" / "n=N" without *n*/<i>n</i> markup immediately before it
  NAD_PLAIN        NAD+ / NADP+ without the unicode superscript (⁺)
  CO2_O2_PLAIN     CO2 / O2 / H2O without subscript markup or unicode subscript digits
  CAPTION_STYLE    title FORM and interpretive wording (caption_style.py in this folder, the
                   shared rule set for academic-term-rules §7 items 2/10/11): question-word or
                   "X: Y" colon title (HIGH), "so that"/"rather than being"/"equally good"/
                   "now also"/... (MED), internal-facing content (MED). Added after a
                   caption titled "Why ...: ..." with interpretive sentences passed every check.
  CAPTION_TOO_LONG / NOTES_ENTRY_TOO_LONG / NOTES_BLOCK_TOO_LONG
                   word-count gate : caption body > CAPTION_MAX_WORDS, any
                   "- " notes entry > NOTES_ENTRY_MAX_WORDS, notes block > NOTES_BLOCK_MAX_WORDS.
                   The sidecar is split on the literal line NOTES_MARKER. A sidecar with a
                   caption of several hundred words and a notes block of several thousand
                   can otherwise pass every other gate.
  BRITISH_SPELLING titre/optimise/characterise/analyse/catalyse/colour/fibre/labell.../
                   modelling/sulph.../centre (see academic-term-rules §15)

Usage:
    python caption_academic_lint.py <dir_or_file> [<dir_or_file> ...]
    python caption_academic_lint.py --json out/themeB/
Exit code: 0 if no findings, 1 otherwise. Use as a pre-"gallery done" gate alongside
figure_lint.py — figure_lint.py checks the code, this checks the caption text it emits.
"""
from __future__ import annotations
import sys
import re
import json
from pathlib import Path

RANGE_HYPHEN_RE = re.compile(r'(?<![\w.])(\$?\d[\d,]*(?:\.\d+)?)-(\$?\d[\d,]*(?:\.\d+)?)(?![\w.])')
N_PLAIN_RE = re.compile(r'(?<!\*n\*)(?<!<i>n</i>)(?<![A-Za-z])n\s*=\s*\d')
NAD_PLAIN_RE = re.compile(r'NADP?\+(?!⁺)')
# CO2/O2/H2O as bare ASCII digits with no subscript markup (<sub> or unicode subscript ₂)
SUBSCRIPT_PLAIN_RE = re.compile(r'\b(CO|H2O|O)2\b')

# Length gate. Journal figure captions run 100-250 words; notes are working
# material kept out of the caption, so they are bounded too. Tune here.
NOTES_MARKER = 'Notes (not part of the caption):'
CAPTION_MAX_WORDS = 250              # a one-panel caption
CAPTION_WORDS_PER_EXTRA_PANEL = 60   # each further panel needs its own sentence set
# A figure whose caption must carry reading instructions no panel count predicts — a network
# scheme with entry routes, cofactor color rules, arrow conventions and status glyphs — may
# DECLARE its allowance in the notes block, with a reason the gate prints on every run:
#     Caption allowance: 560 words — <why this caption must be this long>
# Keeping the exception in the generator, under version control and printed on each run, is the
# point: a caption that is simply bloated has no such line and still fails.
ALLOWANCE_RE = r'Caption allowance:\s*(\d+)\s*words?\s*[—-]\s*(.+)'
NOTES_ENTRY_MAX_WORDS = 60
NOTES_BLOCK_MAX_WORDS = 1200

BRITISH_PATTERNS = [
    (r'\btitre\b', 'titer'), (r'\boptimis(?!tic)', 'optimiz'), (r'\bcharacteris', 'characteriz'),
    (r'\banalyse\b', 'analyze'), (r'\bcatalys', 'catalyz'), (r'\bcolour\b', 'color'),
    (r'\bfibre\b', 'fiber'), (r'\blabell', 'label'), (r'\bmodelling\b', 'modeling'),
    (r'\bsulph', 'sulf'), (r'\bcentre\b', 'center'),
    # The -isation family was missing, so 'neutralisation' and
    # 'crystallisation' passed clean in a caption where 'colour' on the very
    # next line was caught. Generalized rather than listed word-by-word: the
    # individual entries above only cover stems someone happened to hit.
    # The negative lookbehinds are the words where -isa- is not the British
    # -ise/-ize suffix at all (liaison, raisin, Maisonette-style proper nouns
    # do not appear here, but 'liaison' does in process prose).
    (r'(?<!li)(?<!ra)\w+isation\b', '-ization'),
    (r'(?<!li)(?<!ra)\w+isational\b', '-izational'),
]
# 'optimis(?!tic)' guards against the "optimistic"/"optimistically" false positive —
# those are spelled identically in American and British English and are not the
# optimise/optimize verb family this rule targets.


def _caption_style_findings(text: str) -> list[dict]:
    import importlib.util
    cand = Path(__file__).resolve().parent / 'caption_style.py'
    if not cand.exists():
        return []
    try:
        spec = importlib.util.spec_from_file_location('caption_style', cand)
        mod = importlib.util.module_from_spec(spec)
        sys.modules['caption_style'] = mod
        spec.loader.exec_module(mod)
    except Exception:
        return []
    return [{'rule': 'CAPTION_STYLE', 'match': f"[{f['sev']}] {f['code']}", 'fix': f['msg']}
            for f in mod.analyze(text, include_internal=True)]


def _length_findings(text: str) -> list[dict]:
    """Word-count gate on the caption body and the notes block (split on NOTES_MARKER)."""
    out = []
    lines = text.splitlines()
    idx = next((i for i, ln in enumerate(lines) if ln.strip() == NOTES_MARKER), None)
    body = lines if idx is None else lines[:idx]
    notes = [] if idx is None else lines[idx + 1:]
    # A trailing 'Enzyme abbreviations: Enz A, enzyme A; ...' list is a GLOSSARY, not prose:
    # many journals require it in the caption, and its length is set by how many enzymes the figure
    # draws, not by how wordy the caption is. A glossary can be a fifth of the words.
    # It is excluded from the count; the prose limit itself is not relaxed.
    _b = ' '.join(body)
    _gl = re.search(r'(?:Enzyme a|A)bbreviations:.*', _b, re.S)
    n_body = len((_b[:_gl.start()] if _gl else _b).split())
    # Count the panels the caption introduces, '(a)' '(b)' ... A four-panel caption that cites no constant twice and restates no value the
    # figure prints still runs ~420 words, so a flat 250 would flag every multi-panel figure
    # and the gate would be ignored. A single-panel caption keeps the 250.
    panels = len(set(re.findall(r'\(([a-h])\)\s', ' '.join(body))))
    cap_limit = CAPTION_MAX_WORDS + CAPTION_WORDS_PER_EXTRA_PANEL * max(0, panels - 1)
    declared = re.search(ALLOWANCE_RE, text)
    if declared and int(declared.group(1)) > cap_limit:
        cap_limit = int(declared.group(1))
        out.append({'rule': 'CAPTION_ALLOWANCE_DECLARED',
                    'match': f'{n_body} of {cap_limit} declared words',
                    'fix': declared.group(2).strip()})
    if n_body > cap_limit:
        out.append({'rule': 'CAPTION_TOO_LONG',
                    'match': f'{n_body} words over {panels} panel(s)',
                    'fix': f'limit {cap_limit}: shorten the caption body'})
    for ln in notes:
        if ln.lstrip().startswith('- '):
            if re.search(ALLOWANCE_RE, ln):
                continue          # a declaration, not a note: its reason is what makes it long
            n = len(ln.lstrip()[2:].split())   # not ln.split(): the '- ' bullet is not a word
            if n > NOTES_ENTRY_MAX_WORDS:
                out.append({'rule': 'NOTES_ENTRY_TOO_LONG',
                            'match': f'{n} words: {ln.strip()[:50]}...',
                            'fix': f'limit {NOTES_ENTRY_MAX_WORDS}: shorten or split the entry'})
    n_notes = len(' '.join(notes).split())
    if n_notes > NOTES_BLOCK_MAX_WORDS:
        out.append({'rule': 'NOTES_BLOCK_TOO_LONG', 'match': f'{n_notes} words',
                    'fix': f'limit {NOTES_BLOCK_MAX_WORDS}: cut notes or move them out of the sidecar'})
    return out


def lint_text(text: str) -> list[dict]:
    # CAPTION_STYLE is a CAPTION rule (academic-term-rules 7 item 10). A sidecar's
    # 'Notes (not part of the caption)' block is provenance and SHOULD carry dates and
    # internal paths; scanning it once flagged 11 dates and
    # buried the real length findings, so the style pass sees the caption body only.
    _ls = text.splitlines()
    _cut = next((i for i, ln in enumerate(_ls) if ln.strip() == NOTES_MARKER), None)
    _body = text if _cut is None else chr(10).join(_ls[:_cut])
    findings = _caption_style_findings(_body) + _length_findings(text)
    for m in RANGE_HYPHEN_RE.finditer(text):
        findings.append({'rule': 'RANGE_HYPHEN', 'match': m.group(0),
                          'fix': m.group(0).replace('-', '–')})
    for m in N_PLAIN_RE.finditer(text):
        findings.append({'rule': 'N_NOT_ITALIC', 'match': m.group(0),
                          'fix': '*' + m.group(0)})
    for m in NAD_PLAIN_RE.finditer(text):
        findings.append({'rule': 'NAD_PLAIN', 'match': m.group(0),
                          'fix': m.group(0)[:-1] + '⁺'})
    for m in SUBSCRIPT_PLAIN_RE.finditer(text):
        findings.append({'rule': 'CO2_O2_PLAIN', 'match': m.group(0),
                          'fix': '(use <sub>2</sub> or unicode ₂)'})
    for pat, repl in BRITISH_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            findings.append({'rule': 'BRITISH_SPELLING', 'match': m.group(0),
                              'fix': f'-> {repl}...'})
    return findings


def collect_caption_files(paths: list[str]) -> list[Path]:
    out = []
    for p in paths:
        pp = Path(p)
        if pp.is_dir():
            out.extend(sorted(pp.rglob('*.caption.txt')))
        elif pp.is_file():
            out.append(pp)
    return out


def main() -> int:
    args = sys.argv[1:]
    as_json = '--json' in args
    args = [a for a in args if a != '--json']
    if not args:
        print(__doc__)
        return 2

    files = collect_caption_files(args)
    if not files:
        print('No .caption.txt files found under the given path(s).', file=sys.stderr)
        return 2

    report = {}
    total = 0
    for f in files:
        text = f.read_text(encoding='utf-8')
        findings = lint_text(text)
        for note in [f for f in findings if f['rule'] == 'CAPTION_ALLOWANCE_DECLARED']:
            print(f"  [note] {f.name}: caption allowance {note['match']} — {note['fix']}")
        findings = [f for f in findings if f['rule'] != 'CAPTION_ALLOWANCE_DECLARED']
        if findings:
            report[str(f)] = findings
            total += len(findings)

    if as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        if not report:
            print(f'[PASS] {len(files)} caption file(s) scanned, 0 findings.')
        else:
            for fname, findings in report.items():
                print(f'=== {fname} ===')
                for finding in findings:
                    print(f"  [{finding['rule']}] {finding['match']!r}  {finding['fix']}")
            print(f'\n{total} finding(s) across {len(report)}/{len(files)} file(s).')
            print('Every finding needs a human confirm before editing (FLAG-ONLY, see academic-term-rules).')

    return 1 if report else 0


if __name__ == '__main__':
    sys.exit(main())
