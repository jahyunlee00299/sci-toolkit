"""Offline tests for repo-method-audit scripts (fresh fixtures, no network)."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import openalex_sweep as sw  # noqa: E402
import prefilter_score as pf  # noqa: E402


def _fake(url):
    if 'boom' in url:
        raise RuntimeError('http 500')
    mk = lambda i, doi: {'id': f'W{i}', 'doi': doi, 'title': f'malate dehydrogenase study {i}',
                         'publication_year': 2020, 'cited_by_count': i,
                         'primary_location': {'source': {'display_name': 'J Example'}},
                         'abstract_inverted_index': {'world': [1], 'hello': [0]}}
    return {'results': [mk(1, 'https://doi.org/10.1/A'), mk(2, None), 'junk']}


def test_parse_queries():
    qs = sw.parse_queries('# c\n\nmethod | q one\nq two\nfeed | boom q\n |  \n')
    assert qs == [('method', 'q one'), ('-', 'q two'), ('feed', 'boom q')]


def test_sweep_dedup_and_failure():
    qs = sw.parse_queries('method | q one\nq two\nfeed | boom q')
    cands, st = sw.sweep(qs, fetch=_fake, pause=0)
    assert st['failed'] == 1 and st['unique'] == 2 and st['hits'] == 4
    a = next(c for c in cands if c['doi'])
    assert a['abstract'] == 'hello world' and a['axes'] == ['method', '-']


def test_exclude_and_blind():
    qs = [('-', 'q')]
    _, st = sw.sweep(qs, fetch=_fake, pause=0, exclude={'https://doi.org/10.1/a'})
    assert st['unique'] == 1 and st['excluded'] == 1
    _, st = sw.sweep([('-', 'boom')], fetch=_fake, pause=0)
    assert st['failed'] == 1 and st['unique'] == 0


def test_keyword_score_ranks_relevant_first():
    prof = 'lactate dehydrogenase kinetic model fitting of NADH consumption'
    cands = [{'key': 'x', 'title': 'Birds', 'abstract': 'sing'},
             {'key': 'y', 'title': 'Lactate dehydrogenase kinetic model', 'abstract': 'NADH consumption fitting'}]
    out = pf.score_all(prof, cands)
    assert out[0]['key'] == 'y' and out[0]['score'] > out[1]['score']


def test_self_tests_run():
    for name in ('openalex_sweep.py', 'prefilter_score.py'):
        r = subprocess.run([sys.executable, str(HERE / name), '--self-test'], capture_output=True, text=True)
        assert r.returncode == 0 and 'self-test OK' in r.stdout, r.stderr
