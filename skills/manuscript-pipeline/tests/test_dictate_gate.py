"""dictate_gate.py: gate record of a dictate run (record / verify, freshness findings, exit 0/1/2)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import dictate_gate as G  # noqa: E402

SCRIPT = SCRIPTS / "dictate_gate.py"


def _num(nid, value, unit, status):
    return {"nid": nid, "value": value, "unit": unit, "status": status}


LEDGER = {"items": [
    {"id": "I01", "kind": "observation", "src": ["T01.S001"], "slot": "results.yield",
     "display": "Fig. 1", "en": "Malate conversion reached 78% after 24 h.",
     "numbers": [_num("N01a", 78, "%", "rounding"), _num("N01b", 24, "h", "match")]},
    {"id": "I02", "kind": "observation", "src": ["T01.S002"], "slot": "results.early",
     "en": "The early conversion was about 60%.",
     "numbers": [_num("N02a", 60, "%", "conflict")]}]}
GOOD1 = "<!-- src: I01 -->\nMalate conversion reached {{N:N01a}} after {{N:N01b}} (Fig. 1).\n"
GOOD2 = ("<!-- src: I02 -->\nThe early conversion was "
         "[[HOLE:num:N02a|early conversion; author said 60, rawdata differs]].\n")


def _make(root, slices, ledger=LEDGER):
    run = root / "run"
    run.mkdir()
    if ledger is not None:
        (run / "ledger.json").write_text(json.dumps(ledger), encoding="utf-8")
    for rel, text in slices.items():
        p = run / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return run


def _codes(run):
    return sorted(f["code"] for f in G.verify(run)[0])


def _cli(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _recorded(tmp_path):
    run = _make(tmp_path, {"sections/results/p01.md": GOOD1, "sections/results/p02.md": GOOD2})
    G.write_record(run, G.build_record(run))
    return run


def test_fresh_passing_record_verifies_clean(tmp_path):
    run = _recorded(tmp_path)
    assert _codes(run) == []
    rec = json.loads((run / "gate.json").read_text(encoding="utf-8"))
    assert [s["result"] for s in rec["slices"].values()] == ["PASS", "PASS"]


def test_verify_without_a_record_is_blind(tmp_path):
    run = _make(tmp_path, {"sections/results/p01.md": GOOD1})
    with pytest.raises(G.Blind):
        G.verify(run)


def test_edited_slice_is_stale_and_restoring_it_heals(tmp_path):
    run = _recorded(tmp_path)
    p = run / "sections/results/p01.md"
    p.write_text(GOOD1 + " ", encoding="utf-8")
    assert _codes(run) == ["STALE-SLICE"]
    p.write_text(GOOD1, encoding="utf-8")
    assert _codes(run) == []


def test_new_and_deleted_slices_are_unrecorded_and_missing(tmp_path):
    run = _recorded(tmp_path)
    extra = run / "sections/results/p03.md"
    extra.write_text(GOOD1, encoding="utf-8")
    assert _codes(run) == ["UNRECORDED"]
    extra.unlink()
    (run / "sections/results/p02.md").unlink()
    assert _codes(run) == ["MISSING"]


def test_ledger_change_after_gate_is_stale_and_regate_fails_superseded_number(tmp_path):
    run = _recorded(tmp_path)
    led2 = json.loads(json.dumps(LEDGER))
    led2["items"].append({"id": "I03", "kind": "correction", "src": ["T02.S001"],
                          "supersedes": "I01", "numbers": []})
    (run / "ledger.json").write_text(json.dumps(led2), encoding="utf-8")
    assert _codes(run) == ["STALE-LEDGER"]
    rec = G.build_record(run)
    G.write_record(run, rec)
    s1 = rec["slices"]["sections/results/p01.md"]
    assert s1["result"] == "FAIL" and "TOKEN-SUPERSEDED" in s1["findings"]
    assert rec["slices"]["sections/results/p02.md"]["result"] == "PASS"
    assert _codes(run) == ["GATE-FAIL"]


def test_bare_number_and_empty_slice_fail_the_gate(tmp_path):
    run = _make(tmp_path, {"sections/results/p01.md": "<!-- src: I01 -->\nConversion was 78%.\n",
                           "sections/results/p02.md": "<!-- src: I01 -->\n",
                           "sections/results/notes.md": "Conversion was 78%.\n"})
    rec = G.build_record(run)
    assert "UNGROUNDED" in rec["slices"]["sections/results/p01.md"]["findings"]
    assert "EMPTY" in rec["slices"]["sections/results/p02.md"]["findings"]
    assert sorted(rec["slices"]) == ["sections/results/p01.md", "sections/results/p02.md"]


def test_cli_record_then_verify_then_tamper(tmp_path):
    run = _make(tmp_path, {"sections/results/p01.md": GOOD1, "sections/results/p02.md": GOOD2})
    assert _cli(run).returncode == 2                       # no record yet: BLIND
    assert _cli(run, "--record").returncode == 0
    assert _cli(run).returncode == 0
    (run / "sections/results/p01.md").write_text(GOOD1 + "x", encoding="utf-8")
    r = _cli(run)
    assert r.returncode == 1 and "STALE-SLICE" in r.stdout


def test_cli_record_of_failing_slice_exits_1_and_missing_run_is_blind(tmp_path):
    run = _make(tmp_path, {"sections/results/p01.md": "<!-- src: I01 -->\nConversion was 78%.\n"})
    assert _cli(run, "--record").returncode == 1
    assert _cli(tmp_path / "no_run", "--record").returncode == 2
    empty = _make(tmp_path / "e", {}) if (tmp_path / "e").mkdir() is None else None
    assert _cli(empty, "--record").returncode == 2          # ledger but no slice
