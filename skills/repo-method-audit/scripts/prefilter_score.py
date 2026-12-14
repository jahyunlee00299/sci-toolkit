#!/usr/bin/env python3
"""Keyword pre-filter for candidate papers: score by overlap with a study profile.

Inputs: a study profile (plain text: route, method, what the study asks) and candidates.json from
openalex_sweep.py. Output: scored.json = the candidates plus ``score`` (0-4), ``overlap`` (share of profile
terms found) and ``scorer``, sorted highest first.

    python prefilter_score.py --profile profile.txt --candidates candidates.json --out scored.json

This is a pre-filter only: it separates "same field" from noise. The final picks are made by reading
abstracts. Title hits count double.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

STOP = set('about above after again against among based because before being below between both could during each '
           'from have having into more most other over same such than that their them then there these they this '
           'those through under until very what when where which while with would your study paper using used '
           'shows show results method methods approach analysis model models process'.split())


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r'[a-z][a-z0-9-]{4,}', (text or '').lower()) if w not in STOP}


def keyword_score(profile_tokens: set[str], cand: dict) -> tuple[int, float]:
    """0-4 score from the share of profile terms found in title + abstract (title hits count double)."""
    if not profile_tokens:
        return 0, 0.0
    title, body = tokens(cand.get('title') or ''), tokens(cand.get('abstract') or '')
    hit = len(profile_tokens & body) + 2 * len(profile_tokens & title)
    frac = hit / len(profile_tokens)
    return min(4, int(frac / 0.06)), round(frac, 3)


def score_all(profile: str, cands: list[dict], limit: int | None = None) -> list[dict]:
    ptoks = tokens(profile)
    out = []
    for c in cands[:limit] if limit else cands:
        c = dict(c)
        s, frac = keyword_score(ptoks, c)
        c.update(score=s, overlap=frac, scorer='keyword')
        out.append(c)
    out.sort(key=lambda c: (-c['score'], -c['overlap']))
    return out


def _self_test() -> int:
    cands = [{'key': 'a', 'title': 'Target techno-economic window for biocatalyst', 'abstract': 'titer rate yield'},
             {'key': 'b', 'title': 'Bird song', 'abstract': 'birds sing in spring'},
             {'key': 'c', 'title': None, 'abstract': None}]
    prof = 'target techno-economic analysis of a biocatalyst: required titer, rate and yield window'
    out = score_all(prof, cands)
    assert out[0]['key'] == 'a' and out[0]['score'] > 0, out
    assert {c['key']: c['score'] for c in out}['b'] == 0
    assert keyword_score(set(), cands[0]) == (0, 0.0)
    assert keyword_score(tokens(prof), cands[2])[0] == 0
    print('self-test OK')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--profile', help='study profile text file')
    ap.add_argument('--candidates', help='candidates.json from openalex_sweep.py')
    ap.add_argument('--out', help='scored.json to write')
    ap.add_argument('--limit', type=int, help='score only the first N candidates')
    ap.add_argument('--top', type=int, default=15, help='print the top N')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args(argv)
    if a.self_test:
        return _self_test()
    if not (a.profile and a.candidates and a.out):
        ap.error('--profile, --candidates and --out are required')
    profile = Path(a.profile).read_text(encoding='utf-8').strip()
    if not profile:
        print('empty profile', file=sys.stderr)
        return 1
    cands = json.loads(Path(a.candidates).read_text(encoding='utf-8'))
    out = score_all(profile, cands, a.limit)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'scored={len(out)} scorer=keyword -> {a.out}')
    for c in out[:a.top]:
        print(f"{c['score']:>2} {c['overlap']:.3f} {c.get('year')} | {(c.get('title') or '')[:90]}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
