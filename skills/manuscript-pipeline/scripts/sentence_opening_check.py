"""Sentence-opening form and structural-repetition check (A42, A43) - read-only.

Companion to the connective catalogue of writing_voice_extended.md A41, which says WHICH marker to
use. This script measures the SHAPE of sentence openings and the structural repetitions the
A-rules now cover:

  A42-1  two adjacent sentences starting with the same word      (corpus median ~4%)
  A42-2  share of sentences opening with `The`                    (corpus 8-17%)
  A42-3  distribution and longest run of the five opening forms
  A42-5  mid-sentence therefore/thus/hence                        (corpus 0.0-2.4%)
  A43    `These ... those ...` inside one sentence                (corpus 0 in 6 papers)

Thresholds come from a small published corpus (see `writing_voice_extended.md` A42 for the table
and the limits of the classifier).

usage:
    python sentence_opening_check.py <file> [<file> ...] [--json] [--paragraphs]

    <file>  .docx (accepted view: tracked deletions dropped, body paragraphs only),
            .txt, or .pdf (needs PyMuPDF)
    --paragraphs  also report per-paragraph offenders (docx only), worst first

exit 0 = no finding, 1 = at least one threshold exceeded, 2 = nothing could be read (BLIND).
A docx carrying unresolved tracked changes is read in its ACCEPTED view; resolve them first
if the author's own edits are still pending.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import zipfile
from pathlib import Path

try:  # standalone script on Windows: keep non-ASCII output readable
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

CONN = (r'However|In contrast|By contrast|Therefore|Thus|Hence|Consequently|Accordingly'
        r'|As a result|Similarly|Likewise|In addition|Moreover|Furthermore|Additionally'
        r'|Notably|Interestingly|Importantly|Overall|Nevertheless|Meanwhile|Conversely'
        r'|Instead|Taken together|In particular|Specifically|Indeed|Also|Then|Next|Finally'
        r'|Subsequently|Here|Of note|In summary|In conclusion|To (?:this|that) end|Under these')
DEM_OPEN = r'(?:These|This|Those|That|Such)\b'
PHRASE_LEAD = (r'To|Given|With|Without|After|Before|Among|Amongst|For|In|On|At|Under|During'
               r'|When|While|Whereas|Because|Since|Although|Though|Following|Upon|By|Across'
               r'|Based on|Owing to|Due to|Despite|As|If|Once|Having|Using|Starting')
MID_CAUSAL = re.compile(r'(?<!^)\b(?:therefore|thus|hence)\b', re.I)
DEM_ANY = re.compile(r'\b(?:this|that|these|those|such)\b', re.I)

# corpus-derived thresholds (writing_voice_extended.md A42 table)
LIMIT_SAME_FIRST_WORD = 8.0    # %, corpus 1.6-11.5, median ~4
LIMIT_THE_OPENINGS = 20.0      # %, corpus 8.0-17.0
LIMIT_MID_CAUSAL = 2.5         # %, corpus 0.0-2.4
FORMS = ('CONN', 'DEM', 'PHRASE', 'DEF', 'OTHER')


def sentences(text: str) -> list[str]:
    t = re.sub(r'\bet al\.', 'et al', text)
    t = re.sub(r'\b(Fig|Figs|Eq|No|vs|ca|approx|i\.e|e\.g|Table|Tables|Scheme|Suppl)\.', r'\1', t)
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+(?=[A-Z(])', t) if len(s.split()) >= 4]


def opening(s: str) -> tuple[str, str]:
    """(form, first word) of one sentence."""
    m = re.match(r'(?:' + CONN + r')\b', s)
    if m:
        return 'CONN', m.group(0)
    first = s.split()[0].strip('(,;')
    if re.match(DEM_OPEN, s):
        return 'DEM', first
    if re.match(r'(?:' + PHRASE_LEAD + r')\b[^,.]{0,90},', s):
        return 'PHRASE', first
    if re.match(r'The\b', s):
        return 'DEF', 'The'
    if re.match(r'(?:A|An)\b', s):
        return 'INDEF', first
    return 'OTHER', first


def docx_body(path: Path) -> tuple[str, list[str]]:
    """Accepted-view body paragraphs of a docx (captions, headings and short lines dropped)."""
    xml = zipfile.ZipFile(path).read('word/document.xml').decode('utf-8')
    xml = re.sub(r'<w:del\b.*?</w:del>', '', xml, flags=re.S)
    paras = []
    for p in re.findall(r'<w:p\b.*?</w:p>', xml, flags=re.S):
        t = ''.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', p))
        t = t.replace('&gt;', '>').replace('&lt;', '<').replace('&amp;', '&').strip()
        if len(t.split()) >= 40 and not re.match(r'(?:Fig|Table|Scheme)\b', t):
            paras.append(t)
    return ' '.join(paras), paras


def read_any(path: Path) -> tuple[str, list[str]]:
    if path.suffix.lower() == '.docx':
        return docx_body(path)
    if path.suffix.lower() == '.pdf':
        import fitz  # PyMuPDF, optional
        doc = fitz.open(path)
        t = '\n'.join(pg.get_text() for pg in doc)
        t = re.sub(r'-\n(?=[a-z])', '', t)
        t = re.sub(r'\s*\n\s*', ' ', t)
        cut = max((m.start() for m in re.finditer(r'(?:^|\s)(?:References|REFERENCES)\s', t)),
                  default=len(t))
        return t[:cut], []
    return path.read_text(encoding='utf-8', errors='replace'), []


def measure(name: str, text: str) -> dict:
    S = sentences(text)
    n = len(S)
    if n < 2:
        return {'name': name, 'sentences': n, 'blind': True}
    ops = [opening(s) for s in S]
    forms = [f for f, _ in ops]
    firsts = [w for _, w in ops]
    pairs = n - 1
    collisions = [(i, firsts[i]) for i in range(pairs) if firsts[i] == firsts[i + 1]]
    runs, cur, longest = [], 1, 1
    for i in range(1, n):
        cur = cur + 1 if forms[i] == forms[i - 1] else 1
        longest = max(longest, cur)
    mid = [bool(MID_CAUSAL.search(s)) for s in S]
    both = [i for i, s in enumerate(S)
            if re.search(r'\bThese\b', s) and re.search(r'\bthose\b', s)]
    multi_dem = [i for i, s in enumerate(S) if len(DEM_ANY.findall(s)) >= 2]
    return {
        'name': name, 'sentences': n,
        'same_first_word_pct': round(100 * len(collisions) / pairs, 1),
        'same_first_word_examples': [w for _, w in collisions[:8]],
        'the_opening_pct': round(100 * forms.count('DEF') / n, 1),
        'form_pct': {k: round(100 * v / n, 1) for k, v in collections.Counter(forms).most_common()},
        'longest_same_form_run': longest,
        'mid_causal_pct': round(100 * sum(mid) / n, 1),
        'these_and_those_sentences': [S[i][:120] for i in both],
        'two_demonstratives_sentences': len(multi_dem),
        'blind': False,
    }


def findings(r: dict) -> list[str]:
    out = []
    if r['same_first_word_pct'] > LIMIT_SAME_FIRST_WORD:
        ex = ', '.join(sorted(set(r['same_first_word_examples']))[:5])
        out.append('A42-1 adjacent sentences share a first word in %.1f%% of pairs '
                   '(corpus median ~4%%, max 11.5%%); repeated openings include: %s'
                   % (r['same_first_word_pct'], ex or 'n/a'))
    if r['the_opening_pct'] > LIMIT_THE_OPENINGS:
        out.append('A42-2 %.1f%% of sentences open with `The` (published range 8-17%%)'
                   % r['the_opening_pct'])
    if r['mid_causal_pct'] > LIMIT_MID_CAUSAL:
        out.append('A42-5 mid-sentence therefore/thus/hence in %.1f%% of sentences '
                   '(corpus 0.0-2.4%%)' % r['mid_causal_pct'])
    for s in r['these_and_those_sentences']:
        out.append('A43 `These ... those` in one sentence (0 in 6 published papers): "%s..."' % s)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('files', nargs='+', type=Path)
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--paragraphs', action='store_true',
                    help='also list the worst paragraphs (docx only)')
    a = ap.parse_args(argv)

    rows, worst = [], []
    for f in a.files:
        if not f.exists():
            print('MISSING: %s' % f, file=sys.stderr)
            continue
        text, paras = read_any(f)
        r = measure(f.name, text)
        rows.append(r)
        if a.paragraphs and paras:
            for i, p in enumerate(paras):
                pr = measure('%s para %d' % (f.name, i), p)
                if not pr['blind'] and findings(pr):
                    worst.append((pr['same_first_word_pct'], i, findings(pr)))
    if not rows:
        print('RESULT: BLIND (nothing read)')
        return 2
    if a.json:
        print(json.dumps({'files': rows, 'paragraphs': worst}, ensure_ascii=False, indent=1))

    total = 0
    for r in rows:
        print('\n## %s' % r['name'])
        if r['blind']:
            print('  BLIND: fewer than 2 sentences read')
            continue
        print('  sentences %d | same first word %.1f%% | `The` openings %.1f%% | '
              'longest same-form run %d | mid therefore/thus %.1f%%'
              % (r['sentences'], r['same_first_word_pct'], r['the_opening_pct'],
                 r['longest_same_form_run'], r['mid_causal_pct']))
        print('  forms: %s' % r['form_pct'])
        fs = findings(r)
        total += len(fs)
        for s in fs:
            print('  FINDING %s' % s)
        if not fs:
            print('  no finding')
    if worst:
        print('\n## worst paragraphs')
        for pct, i, fs in sorted(worst, reverse=True)[:10]:
            print('  para %d (same first word %.1f%%): %s' % (i, pct, fs[0]))
    print('\nRESULT: %s (%d findings)' % ('FINDINGS' if total else 'PASS', total))
    return 1 if total else 0


if __name__ == '__main__':
    raise SystemExit(main())
