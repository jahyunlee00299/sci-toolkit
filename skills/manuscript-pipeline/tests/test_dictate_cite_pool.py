"""dictate_cite.py: citation pool, hole states, resolve --apply, ingest (synthetic run).

A cite hole closes only when a pool record has a RecNum, a stored source and a verbatim
quote that is really in that stored text. Complements scripts/tests/test_dictate_cite.py."""
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import dictate_cite as C  # noqa: E402

SCRIPT = SCRIPTS / "dictate_cite.py"
QUOTE = "malate dehydrogenase converts malate to oxaloacetate while reducing NAD to NADH"
SOURCE_TEXT = f"Intro words. {QUOTE.capitalize()}. Closing words about E. coli."
LEDGER = {"items": [
    {"id": "I10", "kind": "cite_wish", "src": ["T01.S001"], "slot": "introduction.context",
     "en": "Malate dehydrogenase is a well-known NAD-dependent enzyme.", "numbers": []}]}


def _record(stored="sources/R1.txt", quote=QUOTE, recnum=9001):
    rec = {"key": "R1", "first_author": "Aster", "year": 2019, "authors": ["Aster, A."],
           "title": "Synthetic overview", "journal": "J Synth Ex", "doi": "10.0000/s.1",
           "supports": [{"hole": "I10", "quote": quote, "loc": "p. 2"}]}
    if recnum is not None:
        rec["recnum"] = recnum
    if stored:
        rec["stored"] = stored
    return rec


def _run_dir(tmp_path, records=None, source=SOURCE_TEXT):
    run = tmp_path / "run"
    (run / "citations" / "sources").mkdir(parents=True)
    (run / "ledger.json").write_text(json.dumps(LEDGER), encoding="utf-8")
    if records is not None:
        (run / "citations" / "pool.json").write_text(
            json.dumps({"schema": 1, "store_roots": [], "records": records}), encoding="utf-8")
    if source is not None:
        (run / "citations" / "sources" / "R1.txt").write_text(source, encoding="utf-8")
    return run


def _cli(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _states(run):
    out = run / "holes.json"
    _cli("holes", run, "--json", out)
    return {r["hole"]: r["state"] for r in json.loads(out.read_text(encoding="utf-8"))["holes"]}


def test_stored_quoted_record_closes_the_hole(tmp_path):
    run = _run_dir(tmp_path, [_record()])
    assert _states(run) == {"I10": "CLOSE-PENDING"}
    assert _cli("holes", run).returncode == 1            # pending is not a pass yet
    assert _cli("resolve", run).returncode == 1           # dry run: ledger disagrees with pool
    ap = _cli("resolve", run, "--apply")
    assert ap.returncode == 0 and "I10" in ap.stdout
    led = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
    assert led["items"][0]["cites"] == ["R1"]
    assert _states(run) == {"I10": "CLOSED"}
    assert _cli("holes", run).returncode == 0 and _cli("resolve", run).returncode == 0


def test_quote_not_in_the_stored_text_leaves_the_hole_open(tmp_path):
    run = _run_dir(tmp_path, [_record(quote="a sentence that the stored text never contains at all")])
    assert _states(run) == {"I10": "OPEN"}
    _cli("resolve", run, "--apply")
    assert "cites" not in json.loads((run / "ledger.json").read_text(encoding="utf-8"))["items"][0]


def test_candidate_without_stored_file_or_recnum_never_closes(tmp_path):
    assert _states(_run_dir(tmp_path / "a", [_record(stored=None)])) == {"I10": "OPEN"}
    assert _states(_run_dir(tmp_path / "b", [_record(stored="sources/gone.txt")])) == {"I10": "OPEN"}
    assert _states(_run_dir(tmp_path / "c", [_record(recnum=None)])) == {"I10": "OPEN"}


def test_removing_the_stored_source_reopens_a_closed_hole(tmp_path):
    run = _run_dir(tmp_path, [_record()])
    _cli("resolve", run, "--apply")
    assert _states(run) == {"I10": "CLOSED"}
    (run / "citations" / "sources" / "R1.txt").unlink()
    assert _states(run) == {"I10": "REOPENED"}


def test_no_pool_means_open_holes_and_needs_lists_them(tmp_path):
    run = _run_dir(tmp_path, records=None, source=None)
    assert _states(run) == {"I10": "OPEN"}
    out = tmp_path / "needs.json"
    r = _cli("needs", run, "--out", out)
    assert r.returncode == 1 and "I10" in out.read_text(encoding="utf-8")
    assert _cli("resolve", run).returncode == 2           # no pool: BLIND, not a pass


def test_init_ingest_merges_by_doi_and_refuses_conflicts(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "ledger.json").write_text(json.dumps(LEDGER), encoding="utf-8")
    assert _cli("init", run).returncode == 0
    cand = tmp_path / "cand.json"
    cand.write_text(json.dumps({"schema": 1, "from": "stub", "records": [
        {"first_author": "Aster", "year": 2019, "doi": "10.0000/S.1", "title": "Synthetic overview"}]}),
        encoding="utf-8")
    assert _cli("ingest", run, cand).returncode == 0
    assert _cli("ingest", run, cand).returncode == 0      # same DOI: merged, not duplicated
    pool = json.loads((run / "citations" / "pool.json").read_text(encoding="utf-8"))
    assert len(pool["records"]) == 1 and pool["records"][0]["key"] == "C1"
    clash = tmp_path / "clash.json"
    clash.write_text(json.dumps({"records": [
        {"doi": "10.0000/s.1", "title": "A different title for the same DOI"}]}), encoding="utf-8")
    r = _cli("ingest", run, clash)
    assert r.returncode == 1                              # field differs: refused, pool keeps value
    assert json.loads((run / "citations" / "pool.json").read_text(
        encoding="utf-8"))["records"][0]["title"] == "Synthetic overview"


def test_blind_on_missing_run_or_ledger(tmp_path):
    assert _cli("holes", tmp_path / "nope").returncode == 2
    empty = tmp_path / "e"
    empty.mkdir()
    assert _cli("holes", empty).returncode == 2


def test_marker_for_formats_endnote_temporary_citations():
    recs = [{"first_author": "Aster", "year": 2019, "recnum": 9001},
            {"first_author": "Bram", "year": 2021, "recnum": 9002}]
    assert C.marker_for(recs) == "{Aster, 2019 #9001; Bram, 2021 #9002}"
