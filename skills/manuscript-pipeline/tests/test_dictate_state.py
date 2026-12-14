"""dictate_state.py: slice state of a dictate run, next action, gate, contract and the driver.

Everything is computed from a tiny synthetic run directory. The drafting lane (a headless
LLM process in production) is replaced by a stub through DICTATE_LANE_CMD."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import dictate_state as DS  # noqa: E402

SCRIPT = SCRIPTS / "dictate_state.py"
SEC = "results_and_discussion"


def _num(nid, value, unit, status):
    return {"nid": nid, "value": value, "unit": unit, "status": status}


LEDGER = {"items": [
    {"id": "I01", "kind": "observation", "src": ["T01.S001"], "slot": "results.yield",
     "display": "Fig. 1", "en": "Malate conversion reached 78% after 24 h.",
     "numbers": [_num("N01a", 78, "%", "rounding"), _num("N01b", 24, "h", "match")]},
    {"id": "I02", "kind": "observation", "src": ["T01.S002"], "slot": "results.early",
     "en": "The early conversion was about 60%.",
     "numbers": [_num("N02a", 60, "%", "conflict")]}]}
P01 = "<!-- src: I01 -->\nMalate conversion reached {{N:N01a}} after {{N:N01b}} (Fig. 1).\n"
P02 = ("<!-- src: I02 -->\nThe early conversion was "
       "[[HOLE:num:N02a|early conversion; author said 60, rawdata differs]].\n")
P01_BARE = "<!-- src: I01 -->\nMalate conversion reached 78% after 24 h (Fig. 1).\n"


def _run_dir(tmp_path, slices=None, ledger=LEDGER):
    run = tmp_path / "run"
    run.mkdir()
    if ledger is not None:
        (run / "ledger.json").write_text(json.dumps(ledger), encoding="utf-8")
    for name, text in (slices or {}).items():
        p = run / "sections" / SEC / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return run


def _cli(*args, env=None):
    e = dict(os.environ, **(env or {}))
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=e)


def test_no_slice_yet_next_is_draft_section(tmp_path):
    run = _run_dir(tmp_path)
    act = DS.next_action(DS.board(run))
    assert act["action"] == "draft-section" and act["target"] == SEC
    r = _cli("next", run)
    assert r.returncode == 1 and f"NEXT draft-section {SEC}" in r.stdout


def _status(run, slug=SEC):
    return next(x["status"] for x in DS.board(run)["sections"] if x["slug"] == slug)


def test_passing_slices_need_a_gate_record_then_section_is_done(tmp_path):
    run = _run_dir(tmp_path, {"p01.md": P01, "p02.md": P02})
    assert _status(run) == "done" and DS.board(run)["record_fresh"] is False
    g = _cli("gate", run)                       # conclusions (derived) is still undrafted
    assert g.returncode == 1, g.stdout
    state = json.loads((run / "STATE.json").read_text(encoding="utf-8"))
    assert state["drafted"] is False
    assert all(v == "pass" for v in state["slices"].values())
    assert (run / "gate.json").is_file() and DS.board(run)["record_fresh"] is True
    n = _cli("next", run)
    assert n.returncode == 1 and "NEXT draft-section conclusions" in n.stdout


def test_failing_slice_is_named_for_redraft(tmp_path):
    run = _run_dir(tmp_path, {"p01.md": P01_BARE, "p02.md": P02})
    b = DS.board(run)
    act = DS.next_action(b)
    assert act["action"] == "redraft-slice" and act["target"].endswith("/p01.md")
    assert "UNGROUNDED" in act["why"]
    assert not b["drafted"]
    assert _cli("next", run).returncode == 1


def test_gap_in_slice_numbering_is_a_missing_slice(tmp_path):
    run = _run_dir(tmp_path, {"p01.md": P01, "p03.md": P02})
    rows = {r["rel"]: r["status"] for s in DS.board(run)["sections"] for r in s["slices"]}
    assert rows[f"sections/{SEC}/p02.md"] == "missing"
    act = DS.next_action(DS.board(run))
    assert act["action"] == "redraft-slice" and act["target"].endswith("/p02.md")


def test_edit_after_gate_makes_the_record_stale(tmp_path):
    run = _run_dir(tmp_path, {"p01.md": P01, "p02.md": P02})
    _cli("gate", run)
    assert DS.board(run)["record_fresh"] is True
    (run / "sections" / SEC / "p01.md").write_text(P01 + " ", encoding="utf-8")
    assert DS.board(run)["record_fresh"] is False


def test_blind_when_run_ledger_or_state_missing(tmp_path):
    assert _cli("status", tmp_path / "nope").returncode == 2
    no_ledger = tmp_path / "r"
    no_ledger.mkdir()
    r = _cli("next", no_ledger)
    assert r.returncode == 2 and "BLIND" in r.stdout
    run = _run_dir(tmp_path / "x") if (tmp_path / "x").mkdir() is None else None
    (run / "STATE.json").write_text("{not json", encoding="utf-8")
    assert _cli("gate", run).returncode == 2


def test_ledger_without_a_draftable_section_is_blind(tmp_path):
    run = _run_dir(tmp_path, ledger={"items": []})
    assert _cli("status", run).returncode == 2


def test_contract_whole_section_and_single_slice(tmp_path):
    run = _run_dir(tmp_path, {"p01.md": P01_BARE, "p02.md": P02})
    whole = DS.contract(run, SEC)
    assert "## State of the section now" in whole and "Repair the section" in whole
    one = DS.contract(run, SEC, "p01.md")
    assert "Write ONLY `p01.md`" in one
    with pytest.raises(DS.Blind):
        DS.contract(run, "no_such_section")
    with pytest.raises(DS.Blind):
        DS.contract(run, SEC, "../evil.md")
    out = tmp_path / "c.md"
    r = _cli("contract", run, "--section", SEC, "--out", out)
    assert r.returncode == 0 and out.is_file()


STUB_OK = (
    "import re, sys\nfrom pathlib import Path\n"
    "d = Path('sections/%s'); d.mkdir(parents=True, exist_ok=True)\n"
    "(d / 'p01.md').write_text(%r, encoding='utf-8')\n"
    "(d / 'p02.md').write_text(%r, encoding='utf-8')\n" % (SEC, P01, P02))
STUB_NOOP = "print('did nothing')\n"


def _stub(tmp_path, body):
    s = tmp_path / "stub_lane.py"
    s.write_text(body, encoding="utf-8")
    return f'"{sys.executable}" "{s}"'


def test_drive_runs_a_lane_then_gates_what_is_on_disk(tmp_path):
    run = _run_dir(tmp_path)
    r = _cli("drive", run, "--max-lanes", "2",
             env={"DICTATE_LANE_CMD": _stub(tmp_path, STUB_OK)})
    # the stub drafts Results only; the derived Conclusions section stays open and the
    # driver must stop there instead of looping
    assert r.returncode == 1 and "STOPPED" in r.stdout
    assert _status(run) == "done"
    state = json.loads((run / "STATE.json").read_text(encoding="utf-8"))
    assert state["slices"] == {f"sections/{SEC}/p01.md": "pass", f"sections/{SEC}/p02.md": "pass"}
    assert (run / "lanes" / "lane_01.md").is_file() and (run / "lanes" / "lane_01.out").is_file()


def test_drive_stops_when_a_lane_changes_nothing(tmp_path):
    run = _run_dir(tmp_path)
    r = _cli("drive", run, "--max-lanes", "3",
             env={"DICTATE_LANE_CMD": _stub(tmp_path, STUB_NOOP)})
    assert r.returncode == 1 and "STOPPED" in r.stdout
    assert not (run / "sections").exists() or not list((run / "sections").rglob("p*.md"))


def test_drive_dry_run_spawns_nothing(tmp_path):
    run = _run_dir(tmp_path)
    r = _cli("drive", run, "--dry-run")
    assert r.returncode == 1 and "dry run" in r.stdout
    assert not (run / "lanes").exists()
