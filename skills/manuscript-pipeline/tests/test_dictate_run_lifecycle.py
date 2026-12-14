"""dictate_run.py: run lifecycle through the CLI (start / turn / ask / answer / status /
intake-check / finish), with no model and no network. Complements scripts/tests/test_dictate_run.py,
which drives the whole chain with a stand-in lane."""
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
SCRIPT = SCRIPTS / "dictate_run.py"


def _env(tmp):
    return {**os.environ, "PYTHONUTF8": "1",
            "DICTATE_POINTER": str(tmp / "state" / "open_run.json"),
            "DICTATE_ROOT": str(tmp / "drafts"), "CLAUDE_CODE_SESSION_ID": "sess-test"}


def _run(env, *args, stdin=None):
    r = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True,
                       env=env, input=stdin)
    return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")


def _state(run):
    return json.loads((run / "STATE.json").read_text(encoding="utf-8"))


def _started(tmp_path, name="mdh"):
    env = _env(tmp_path)
    rc, out = _run(env, "start", name)
    assert rc == 0, out
    return env, tmp_path / "drafts" / name


def test_start_creates_run_sets_pointer_and_refuses_a_duplicate(tmp_path):
    env, run = _started(tmp_path)
    assert run.is_dir() and _state(run)["phase"] == "talk"
    ptr = json.loads(Path(env["DICTATE_POINTER"]).read_text(encoding="utf-8"))
    assert ptr["paper_id"] == "mdh" and ptr["session"] == "sess-test"
    rc, out = _run(env, "which")
    assert rc == 0 and "mdh" in out
    rc2, _ = _run(env, "start", "mdh")
    assert rc2 == 1                                           # existing id refused


def test_which_without_an_open_run_exits_1(tmp_path):
    assert _run(_env(tmp_path), "which")[0] == 1


def test_turn_is_kept_byte_for_byte_and_deduplicated(tmp_path):
    env, run = _started(tmp_path)
    text = "Malate dehydrogenase was assayed at 25 degrees. NADH was followed at 340 nm.\n"
    f = tmp_path / "t1.txt"
    f.write_bytes(text.encode("utf-8"))
    rc, out = _run(env, "turn", "--text-file", f)
    assert rc == 0 and "TURN T01" in out
    assert (run / "transcript" / "T01.txt").read_bytes() == text.encode("utf-8")
    units = json.loads((run / "units.json").read_text(encoding="utf-8"))
    assert [u["id"] for u in units] == ["T01.S001", "T01.S002"]
    rc, out = _run(env, "turn", "--text-file", f)             # same text again
    assert rc == 0 and "ALREADY" in out
    assert not (run / "transcript" / "T02.txt").exists()


def test_turn_without_an_open_run_records_nothing(tmp_path):
    env = _env(tmp_path)
    f = tmp_path / "t.txt"
    f.write_text("Some words about glucose here.\n", encoding="utf-8")
    rc, _ = _run(env, "turn", "--text-file", f)
    assert rc == 1 and not (tmp_path / "drafts").exists()


def _one_turn(env, tmp_path):
    f = tmp_path / "t1.txt"
    f.write_text("Cells were grown in LB medium overnight.\n", encoding="utf-8")
    assert _run(env, "turn", "--text-file", f)[0] == 0


def test_question_budget_per_turn_is_enforced(tmp_path):
    env, run = _started(tmp_path)
    _one_turn(env, tmp_path)
    for i in range(4):
        assert _run(env, "ask", "--text", f"question number {i} about the buffer?")[0] == 0
    rc, _ = _run(env, "ask", "--text", "a fifth question over the per-turn budget?")
    assert rc == 1
    assert len(_state(run)["question_log"]) == 4


def test_a_question_answered_unknown_is_never_asked_again(tmp_path):
    env, run = _started(tmp_path)
    _one_turn(env, tmp_path)
    assert _run(env, "ask", "--text", "What was the buffer pH?", "--slot", "methods.ph")[0] == 0
    qid = _state(run)["question_log"][0]["id"]
    assert _run(env, "answer", qid, "--unknown")[0] == 0
    rc, _ = _run(env, "ask", "--text", "What was the buffer pH?", "--slot", "methods.ph")
    assert rc == 1 and len(_state(run)["question_log"]) == 1


def test_intake_check_blind_without_a_ledger_and_status_reads_disk(tmp_path):
    env, run = _started(tmp_path)
    _one_turn(env, tmp_path)
    assert _run(env, "intake-check")[0] != 0                   # no ledger yet: never a pass
    rc, out = _run(env, "status")
    assert rc == 0 and out.strip()


def test_finish_needs_a_decision_turn_then_closes_the_pointer(tmp_path):
    env, run = _started(tmp_path)
    rc, out = _run(env, "finish")
    assert rc == 1 and "decision" in out and _state(run)["phase"] == "talk"
    st = _state(run)                       # the decision turn is recorded by `decisions`
    st["question_log"].append({"id": "D0", "turn": "T01", "kind": "decision"})
    (run / "STATE.json").write_text(json.dumps(st), encoding="utf-8")
    assert _run(env, "finish")[0] == 0
    assert _state(run)["phase"] == "done"
    ptr = json.loads(Path(env["DICTATE_POINTER"]).read_text(encoding="utf-8"))
    assert ptr["run"] is None
    assert _run(env, "which")[0] == 1


def test_resume_rebinds_an_existing_run(tmp_path):
    env, run = _started(tmp_path)
    Path(env["DICTATE_POINTER"]).write_text(json.dumps({"schema": 2, "run": None}),
                                            encoding="utf-8")
    assert _run(env, "which")[0] == 1
    rc, _ = _run(env, "resume", "mdh")
    assert rc == 0 and _run(env, "which")[0] == 0
    assert _run(env, "resume", "no-such-run")[0] != 0
