"""argument_plan_ledger.py: a plan born from a dictate ledger (init / check / brief --plan-only)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
pytest.importorskip("yaml")
import argument_plan_ledger as apl  # noqa: E402

AP = SCRIPTS / "argument_plan.py"


def _n(nid, value, unit, status):
    return {"nid": nid, "value": value, "unit": unit, "status": status}


LEDGER = {"items": [
    {"id": "A1", "kind": "method", "slot": "methods.system", "en": "MDH and GDH were used.", "numbers": []},
    {"id": "A2", "kind": "observation", "slot": "results.yield", "display": "Figure 1",
     "en": "Oxaloacetate reached 78% at 24 h.", "numbers": [_n("n1", 78, "%", "match")]},
    {"id": "A3", "kind": "observation", "slot": "results.rate", "display": "Table 1",
     "en": "The rate was 5 U/mg.", "numbers": [_n("n2", 5, "U/mg", "conflict")]},
    {"id": "A4", "kind": "claim", "slot": "discussion.summary", "en": "Both steps run in one pot.", "numbers": []},
    {"id": "A5", "kind": "claim", "slot": "discussion.novelty", "en": "This is the first one-pot MDH cascade.", "numbers": []},
    {"id": "A6", "kind": "decision", "slot": "front.journal", "en": "Target journal undecided.", "numbers": []},
    {"id": "A7", "kind": "interpretation", "author_stated": False, "slot": "discussion.why",
     "en": "Cofactor supply limits the rate.", "numbers": []},
]}


def _run(*args):
    return subprocess.run([sys.executable, str(AP), *map(str, args)], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


@pytest.fixture
def born(tmp_path):
    (tmp_path / "ledger.json").write_text(json.dumps(LEDGER), encoding="utf-8")
    r = _run("init", "--from-ledger", tmp_path / "ledger.json", "--out", tmp_path / "PLAN.yaml",
             "--decisions", tmp_path / "DECISIONS.md")
    assert r.returncode == 0, r.stdout
    return tmp_path


def test_pure_helpers_live_items_display_and_section():
    live = {i["id"] for i in apl.live_items({"items": LEDGER["items"] + [
        {"id": "A8", "kind": "correction", "supersedes": ["A2"], "numbers": []}]})}
    assert "A2" not in live and "A8" in live
    assert apl.display_of({"display": "Figure 1"}) == "Fig. 1"
    assert apl.display_of({"display": "table s2"}) == "Table S2"
    assert apl.display_of({"display": "see text"}) is None
    assert apl.section_of({"slot": "results.yield"}) == "3" and apl.section_of({"slot": "front.journal"}) is None


def test_pending_items_are_decisions_priority_wording_and_unstated_interpretations():
    pend = {p["id"]: p["category"] for p in apl.pending_of(LEDGER)}
    assert pend == {"D-A5": "claim scope", "D-A6": "journal", "D-A7": "interpretation"}


def test_conflicting_number_never_enters_the_plan_text(born):
    plan = (born / "PLAN.yaml").read_text(encoding="utf-8")
    assert "status: provisional" in plan
    assert "5 U/mg" not in plan and "A3: number pending, n2" in plan
    assert "78%" in plan


def test_init_refuses_overwrite_and_is_blind_without_claim_sources(born, tmp_path):
    r = _run("init", "--from-ledger", born / "ledger.json", "--out", born / "PLAN.yaml")
    assert r.returncode == 1 and "refused" in r.stdout
    (tmp_path / "thin.json").write_text(json.dumps({"items": [LEDGER["items"][0]]}), encoding="utf-8")
    r = _run("init", "--from-ledger", tmp_path / "thin.json", "--out", tmp_path / "x.yaml")
    assert r.returncode == 2 and not (tmp_path / "x.yaml").exists()
    assert _run("init", "--from-ledger", tmp_path / "missing.json", "--out", tmp_path / "y.yaml").returncode == 2


def test_check_passes_for_a_fresh_provisional_plan(born):
    r = _run("check", "--plan", born / "PLAN.yaml", "--ledger", born / "ledger.json",
             "--decisions", born / "DECISIONS.md")
    assert r.returncode == 0 and "RESULT: PASS" in r.stdout and "decisions pending: 3" in r.stdout


def test_check_flags_a_plan_left_behind_by_the_ledger(born):
    led = json.loads((born / "ledger.json").read_text(encoding="utf-8"))
    led["items"] += [
        {"id": "B1", "kind": "correction", "supersedes": "A2", "slot": "results.yield",
         "display": "Figure 1", "en": "Lower yield.", "numbers": []},
        {"id": "B2", "kind": "observation", "slot": "results.scale", "display": "Figure 3",
         "en": "Scale-up held.", "numbers": []},
        {"id": "B3", "kind": "claim", "slot": "discussion.cost", "en": "Cheaper route.", "numbers": []}]
    (born / "ledger.json").write_text(json.dumps(led), encoding="utf-8")
    r = _run("check", "--plan", born / "PLAN.yaml", "--ledger", born / "ledger.json")
    assert r.returncode == 1
    assert "CLAIM-LEDGER" in r.stdout and "superseded: A2" in r.stdout
    assert "LEDGER-UNPLANNED" in r.stdout and "B2" in r.stdout and "B3" in r.stdout
    assert "DISPLAY-UNPLANNED" in r.stdout and "Fig. 3" in r.stdout


def test_check_flags_unconfirmed_nonprovisional_plan_and_missing_decision(born):
    p = born / "PLAN.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("status: provisional", "status: draft"), encoding="utf-8")
    r = _run("check", "--plan", p, "--ledger", born / "ledger.json")
    assert r.returncode == 1 and "PLAN-UNCONFIRMED" in r.stdout
    d = born / "DECISIONS.md"
    d.write_text("# Decisions\n", encoding="utf-8")
    r = _run("check", "--plan", p, "--ledger", born / "ledger.json", "--decisions", d)
    assert "DECISION-MISSING" in r.stdout


def test_decision_file_keeps_foreign_lines_and_replaces_plan_lines():
    merged = apl.merged_decisions("# Decisions\n- D-x [other] keep me\n- D-old [plan:journal] stale\n",
                                  [{"id": "D-A6", "category": "journal", "text": "Settle it."}])
    assert "keep me" in merged and "stale" not in merged and merged.count("[plan:") == 1


def test_plan_only_brief_and_blind_cases(born):
    r = _run("brief", "--plan", born / "PLAN.yaml", "--plan-only", "results_and_discussion")
    assert r.returncode == 0 and "claims owned here" in r.stdout and "no text yet" in r.stdout
    assert _run("brief", "--plan", born / "PLAN.yaml", "--plan-only").returncode == 0
    assert _run("brief", "--plan", born / "PLAN.yaml", "--plan-only", "outlook").returncode == 2
    assert _run("check", "--plan", born / "nope.yaml", "--ledger", born / "ledger.json").returncode == 2
