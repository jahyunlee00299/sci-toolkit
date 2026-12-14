#!/usr/bin/env python3
"""Key-less OpenAlex sweep for analog studies: queries file in, de-duplicated candidates.json out.

Queries file: one query per line, optional axis prefix ``axis | query``; ``#`` comments and blank lines skipped.
Each candidate keeps every query and axis that hit it, and the abstract rebuilt from OpenAlex's inverted index.
``--exclude`` takes earlier candidates/scored files so a second, method-named round only adds new papers.

    python openalex_sweep.py --queries round2.txt --round 2 --exclude round1/candidates.json --out round2/candidates.json

Exit codes: 0 = at least one query answered, 2 = BLIND (every query failed), 1 = bad input.
Network: OpenAlex only, no key (optional polite-pool address via ``--mailto`` or env OPENALEX_MAILTO).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
from pathlib import Path

import urllib.request

API = 'https://api.openalex.org/works'


def fetch_json(url: str, retries: int = 3, timeout: int = 30):
    """GET ``url`` and parse JSON, retrying with backoff on transient errors."""
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'repo-method-audit/1.0'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as exc:  # network, HTTP or parse error: retry, then raise the last one
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise last


SELECT = 'id,doi,title,publication_year,abstract_inverted_index,cited_by_count,primary_location'


def parse_queries(text: str) -> list[tuple[str, str]]:
    """Return [(axis, query)]; a line without ``|`` gets axis ``-``."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        axis, sep, query = line.partition('|')
        axis, query = (axis.strip(), query.strip()) if sep else ('-', axis.strip())
        if query:
            out.append((axis or '-', query))
    return out


def rebuild_abstract(inv: dict | None) -> str:
    if not inv:
        return ''
    pos = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return ' '.join(pos[i] for i in sorted(pos))


def work_key(w: dict) -> str:
    return (w.get('doi') or w.get('id') or w.get('title') or '').lower()


def build_url(query: str, per_page: int, from_year: int, mailto: str | None) -> str:
    params = {'search': query, 'per-page': per_page, 'select': SELECT,
              'filter': f'from_publication_date:{from_year}-01-01,has_abstract:true'}
    if mailto:
        params['mailto'] = mailto
    return API + '?' + urllib.parse.urlencode(params)


def load_exclude(paths: list[str]) -> set[str]:
    keys = set()
    for p in paths:
        for c in json.loads(Path(p).read_text(encoding='utf-8')):
            if c.get('key'):
                keys.add(c['key'])
    return keys


def sweep(queries, *, per_page=25, from_year=2008, mailto=None, exclude=frozenset(), round_label='1',
          abstract_chars=2500, fetch=fetch_json, pause=0.3):
    """Return (candidates, stats)."""
    seen: dict[str, dict] = {}
    stats = {'queries': len(queries), 'failed': 0, 'hits': 0, 'excluded': 0, 'failures': []}
    for axis, q in queries:
        try:
            results = (fetch(build_url(q, per_page, from_year, mailto)) or {}).get('results') or []
        except Exception as exc:  # one failed query must not stop the sweep
            stats['failed'] += 1
            stats['failures'].append(f'{q!r}: {exc}')
            continue
        for w in results:
            if not isinstance(w, dict):
                continue
            k = work_key(w)
            if not k:
                continue
            stats['hits'] += 1
            if k in exclude:
                stats['excluded'] += 1
                continue
            if k in seen:
                c = seen[k]
                if q not in c['queries']:
                    c['queries'].append(q)
                if axis not in c['axes']:
                    c['axes'].append(axis)
                continue
            src = ((w.get('primary_location') or {}).get('source') or {}).get('display_name')
            seen[k] = {'key': k, 'doi': w.get('doi'), 'openalex_id': w.get('id'), 'title': w.get('title'),
                       'year': w.get('publication_year'), 'cites': w.get('cited_by_count'), 'venue': src,
                       'abstract': rebuild_abstract(w.get('abstract_inverted_index'))[:abstract_chars],
                       'queries': [q], 'axes': [axis], 'round': round_label}
        if pause:
            time.sleep(pause)
    stats['unique'] = len(seen)
    return list(seen.values()), stats


def _self_test() -> int:
    def fake(url):
        if 'boom' in url:
            raise RuntimeError('http 500')
        mk = lambda i, doi: {'id': f'W{i}', 'doi': doi, 'title': f't{i}', 'publication_year': 2020,
                             'cited_by_count': i, 'primary_location': {'source': {'display_name': 'J'}},
                             'abstract_inverted_index': {'world': [1], 'hello': [0]}}
        return {'results': [mk(1, 'https://doi.org/10.1/A'), mk(2, None), 'junk']}
    qs = parse_queries('# c\n\nmethod | q one\nq two\nfeed | boom q\n |  \n')
    assert qs == [('method', 'q one'), ('-', 'q two'), ('feed', 'boom q')], qs
    cands, st = sweep(qs, fetch=fake, pause=0)
    assert st['failed'] == 1 and st['unique'] == 2 and st['hits'] == 4, st
    a = next(c for c in cands if c['doi'])
    assert a['abstract'] == 'hello world' and a['axes'] == ['method', '-'] and len(a['queries']) == 2, a
    assert a['key'] == 'https://doi.org/10.1/a'
    cands2, st2 = sweep(qs, fetch=fake, pause=0, exclude={'https://doi.org/10.1/a'})
    assert st2['unique'] == 1 and st2['excluded'] == 2, st2
    assert rebuild_abstract(None) == '' and rebuild_abstract({}) == ''
    _, st3 = sweep([('-', 'boom')], fetch=fake, pause=0)
    assert st3['failed'] == 1 and st3['unique'] == 0
    print('self-test OK')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--queries', help='queries file (axis | query per line)')
    ap.add_argument('--out', help='candidates.json to write')
    ap.add_argument('--round', default='1', help='round label stored on each candidate')
    ap.add_argument('--exclude', nargs='*', default=[], help='earlier candidates/scored json files to skip')
    ap.add_argument('-n', '--per-query', type=int, default=25)
    ap.add_argument('--from-year', type=int, default=2008)
    ap.add_argument('--abstract-chars', type=int, default=2500)
    ap.add_argument('--mailto', default=os.environ.get('OPENALEX_MAILTO'),
                    help='OpenAlex polite-pool address (default env OPENALEX_MAILTO; optional)')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args(argv)
    if a.self_test:
        return _self_test()
    if not a.queries or not a.out:
        ap.error('--queries and --out are required')
    queries = parse_queries(Path(a.queries).read_text(encoding='utf-8'))
    if not queries:
        print('no queries in', a.queries, file=sys.stderr)
        return 1
    cands, st = sweep(queries, per_page=max(1, min(a.per_query, 200)), from_year=a.from_year, mailto=a.mailto,
                      exclude=load_exclude(a.exclude), round_label=a.round, abstract_chars=a.abstract_chars)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cands, ensure_ascii=False, indent=1), encoding='utf-8')
    for f in st['failures']:
        print('query failed', f, file=sys.stderr)
    print(f"queries={st['queries']} failed={st['failed']} hits={st['hits']} excluded={st['excluded']} "
          f"unique={st['unique']} -> {out}")
    if st['failed'] == st['queries']:
        print('BLIND: every query failed', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
