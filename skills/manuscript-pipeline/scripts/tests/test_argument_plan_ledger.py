"""A plan born from a dictate ledger, with no manuscript (dictate mode), through the CLI."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
sys.path.insert(0, str(SCRIPTS))
import argument_plan as ap  # noqa: E402

FIX = HERE / "fixtures" / "argument_plan"
PLAN_FIX = HERE / "fixtures" / "argument_plan"
AP = SCRIPTS / "argument_plan.py"


def _run(script, *args):
    return subprocess.run([sys.executable, str(script), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _born(tmp_path, decisions=True):
    shutil.copy(FIX / "ledger.json", tmp_path / "ledger.json")
    args = ["init", "--from-ledger", tmp_path / "ledger.json", "--out", tmp_path / "PLAN.yaml"]
    if decisions:
        args += ["--decisions", tmp_path / "DECISIONS.md"]
    r = _run(AP, *args)
    assert r.returncode == 0, r.stdout + r.stderr
    return tmp_path, r


def _check(run, *extra):
    return _run(AP, "check", "--plan", run / "PLAN.yaml", "--ledger", run / "ledger.json", *extra)


def test_plan_is_born_provisional_with_ledger_ids(tmp_path):
    run, r = _born(tmp_path)
    plan = ap.load_plan(run / "PLAN.yaml")
    assert plan["status"] == "provisional" and "decisions pending: 2" in r.stdout
    by = {c["id"]: c for c in plan["claims"]}
    assert by["C1"]["ledger"] == ["I05", "I06"] and by["C1"]["display"] == ["Fig. 1"]
    assert by["C2"]["ledger"] == ["I04"] and [d["id"] for d in plan["display"]] == ["Fig. 1", "Fig. 2"]
    assert {tuple(c["ledger"]) for c in plan["claims"] if c["_no_display"]} == {("I12",), ("I19",)}
    assert plan["central_claim"] == "Both steps run together in one pot."
    text = (run / "PLAN.yaml").read_text(encoding="utf-8")
    assert "60" not in text and "N06b" in text  # the conflicting value never enters the plan
    assert "30 degC" not in text                # nor a superseded one


def test_provisional_plan_exits_0_with_decisions_pending(tmp_path):
    run, _ = _born(tmp_path)
    r = _check(run, "--decisions", run / "DECISIONS.md")
    assert r.returncode == 0, r.stdout
    assert "decisions pending: 2" in r.stdout and "RESULT: PASS" in r.stdout
    assert "PLAN-UNCONFIRMED" not in r.stdout
    dec = (run / "DECISIONS.md").read_text(encoding="utf-8")
    assert "[plan:journal]" in dec and "[plan:claim scope]" in dec and "novelty" in dec


def test_the_same_plan_without_provisional_status_is_a_finding(tmp_path):
    run, _ = _born(tmp_path)
    p = run / "PLAN.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("status: provisional", "status: draft"),
                 encoding="utf-8")
    r = _check(run)
    assert r.returncode == 1 and "PLAN-UNCONFIRMED" in r.stdout


def test_a_plan_left_behind_by_the_ledger_is_caught(tmp_path):
    run, _ = _born(tmp_path)
    led = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
    led["items"] += [
        {"id": "I30", "kind": "correction", "src": ["T03.S001"], "supersedes": "I04",
         "slot": "results.titer", "display": "Fig. 2", "en": "The titer was lower.", "numbers": []},
        {"id": "I31", "kind": "observation", "src": ["T03.S002"], "slot": "results.scale",
         "display": "Fig. 3", "en": "The scale-up held.", "numbers": []},
        {"id": "I32", "kind": "claim", "src": ["T03.S003"], "slot": "discussion.cost",
         "en": "The route is cheaper.", "numbers": []}]
    (run / "ledger.json").write_text(json.dumps(led, ensure_ascii=False), encoding="utf-8")
    r = _check(run)
    assert r.returncode == 1
    assert "CLAIM-LEDGER" in r.stdout and "superseded: I04" in r.stdout
    assert "LEDGER-UNPLANNED" in r.stdout and "I31" in r.stdout and "I32" in r.stdout
    assert "DISPLAY-UNPLANNED" in r.stdout and "Fig. 3" in r.stdout


def test_pending_item_missing_from_the_decision_list(tmp_path):
    run, _ = _born(tmp_path)
    d = run / "DECISIONS.md"
    d.write_text("\n".join(ln for ln in d.read_text(encoding="utf-8").splitlines()
                           if "[plan:journal]" not in ln) + "\n", encoding="utf-8")
    r = _check(run, "--decisions", d)
    assert r.returncode == 1 and "DECISION-MISSING" in r.stdout and "D-I22" in r.stdout


def test_decision_lines_of_other_steps_are_kept(tmp_path):
    shutil.copy(FIX / "ledger.json", tmp_path / "ledger.json")
    d = tmp_path / "DECISIONS.md"
    d.write_text("# Decisions\n- D-N06b [spoken vs source] spoken 60%, source 51.2%\n"
                 "- D-I99 [plan:journal] stale line\n", encoding="utf-8")
    r = _run(AP, "init", "--from-ledger", tmp_path / "ledger.json", "--out", tmp_path / "PLAN.yaml",
             "--decisions", d)
    assert r.returncode == 0
    dec = d.read_text(encoding="utf-8")
    assert "D-N06b" in dec and "D-I99" not in dec and dec.count("[plan:") == 2


def test_plan_only_brief(tmp_path):
    run, _ = _born(tmp_path)
    r = _run(AP, "brief", "--plan", run / "PLAN.yaml", "--plan-only", "results_and_discussion")
    assert r.returncode == 0, r.stdout
    assert "claims owned here: 4" in r.stdout and "ledger I05, I06 | display Fig. 1" in r.stdout
    assert "pending D-I12" in r.stdout and "no text yet" in r.stdout
    assert _run(AP, "brief", "--plan", run / "PLAN.yaml", "--plan-only").returncode == 0
    assert _run(AP, "brief", "--plan", run / "PLAN.yaml", "--plan-only", "outlook").returncode == 2


def test_blind_inputs_and_overwrite(tmp_path):
    run, _ = _born(tmp_path, decisions=False)
    again = _run(AP, "init", "--from-ledger", run / "ledger.json", "--out", run / "PLAN.yaml")
    assert again.returncode == 1 and "refused" in again.stdout
    assert _run(AP, "init", "--from-ledger", run / "nope.json", "--out", run / "x.yaml").returncode == 2
    (run / "empty.json").write_text('{"items": [{"id": "I1", "kind": "method", "src": ["S1"]}]}',
                                    encoding="utf-8")
    r = _run(AP, "init", "--from-ledger", run / "empty.json", "--out", run / "x.yaml")
    assert r.returncode == 2 and not (run / "x.yaml").exists()
    assert _check(run, "--decisions", run / "none.md").returncode == 1  # pending items not listed
    assert _run(AP, "check", "--plan", run / "nope.yaml", "--ledger", run / "ledger.json").returncode == 2
    assert _run(AP, "init").returncode == 2


SKELETON = """Abstract

[TO WRITE] One paragraph.

Keywords: [TO WRITE] 4-6 keywords

1. Introduction

[TO WRITE] Context, prior work, gap.

2. Results and discussion

[TO WRITE] One paragraph per figure.

3. Conclusions

[TO WRITE] No new data.
"""


def test_init_refuses_a_placeholder_skeleton_and_still_reads_a_manuscript(tmp_path):
    import pytest
    pytest.importorskip("hole_check")
    (tmp_path / "skeleton.md").write_text(SKELETON, encoding="utf-8")
    r = _run(AP, "init", tmp_path / "skeleton.md", "--out", tmp_path / "s.yaml")
    assert r.returncode == 2 and "placeholder" in r.stdout and not (tmp_path / "s.yaml").exists()
    shutil.copy(PLAN_FIX / "manuscript.md", tmp_path / "m.md")
    r = _run(AP, "init", tmp_path / "m.md", "--out", tmp_path / "m.yaml")
    assert r.returncode == 0 and (tmp_path / "m.yaml").exists()


def test_provisional_plan_against_a_manuscript_holds_only_the_confirmation(tmp_path):
    shutil.copy(PLAN_FIX / "manuscript.md", tmp_path / "m.md")
    plan = (PLAN_FIX / "plan.yaml").read_text(encoding="utf-8")
    assert 'confirmed: "' in plan
    lines = [ln for ln in plan.splitlines() if not ln.startswith("confirmed:")]
    (tmp_path / "draft.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (tmp_path / "prov.yaml").write_text("status: provisional\n" + "\n".join(lines) + "\n",
                                        encoding="utf-8")
    r = _run(AP, "check", tmp_path / "m.md", "--plan", tmp_path / "draft.yaml")
    assert r.returncode == 1 and "PLAN-UNCONFIRMED" in r.stdout
    r = _run(AP, "check", tmp_path / "m.md", "--plan", tmp_path / "prov.yaml")
    assert r.returncode == 0, r.stdout
    assert "decisions pending" in r.stdout and "PLAN-UNCONFIRMED" not in r.stdout
