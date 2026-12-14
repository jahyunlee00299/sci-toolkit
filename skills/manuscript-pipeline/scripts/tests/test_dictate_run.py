"""Run lifecycle of dictate mode, through the CLI, with no model.

The golden ledger stands in for the intake and a canned lane (DICTATE_LANE_CMD) stands in for
the drafting lanes; everything else is the real chain: start, turn x3, intake-check, drive
(reconcile, plan, citations, seven section lanes, gate, render), decisions, finish, and the
run judge on the fixture's EXPECTED.json.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent
FIX = TESTS / "fixtures" / "dictate_cascade"
RUN = SCRIPTS / "dictate_run.py"
JUDGE = SCRIPTS / "dictate_judge.py"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(TESTS))
import dictate_packet  # noqa: E402
from test_dictate_packet import SECTION_GOOD  # noqa: E402

LANE = r'''
import json, os, re, sys
from pathlib import Path
text = Path(sys.argv[-1]).read_text(encoding="utf-8")
sdir = Path(re.search(r"slice files `([^`]+)/p01\.md`", text).group(1))
canned = json.loads(Path(os.environ["DICTATE_CANNED"]).read_text(encoding="utf-8"))[sdir.name]
m = re.search(r"Write ONLY `(p\d+\.md)`", text)
sdir.mkdir(parents=True, exist_ok=True)
for name in ([m.group(1)] if m else sorted(canned)):
    (sdir / name).write_text(canned[name], encoding="utf-8")
print("wrote", sdir.name)
'''


def _canned() -> dict:
    led = json.loads((FIX / "golden" / "ledger.json").read_text(encoding="utf-8"))
    sec = "results_and_discussion"
    pk = dictate_packet.build(led, sec, dictate_packet.SECTION_SLOTS[sec])
    hole = {h["kind"]: h["token"] for h in pk["holes"]}
    results = {
        "p01.md": "<!-- src: I05,I06,I08,I09 -->\nThe yield reached {{N:N05b}} after {{N:N05a}} "
                  f"(Fig. 1). At {{{{N:N06a}}}} the yield was {hole['num']}. The reaction was fast "
                  "at first and slowed later, which may reflect a limited cofactor supply.\n",
        "p02.md": "<!-- src: I04 -->\nThe titer was {{N:N04a}} (Fig. 2).\n",
        "p03.md": f"<!-- src: I12,I19 -->\nBoth steps ran together in one pot {hole['claim']}.\n"}
    return {sec: results, **SECTION_GOOD}


def _env(tmp: Path) -> dict:
    lane = tmp / "lane.py"
    lane.write_text(LANE, encoding="utf-8")
    canned = tmp / "canned.json"
    canned.write_text(json.dumps(_canned(), ensure_ascii=False), encoding="utf-8")
    return {**os.environ, "PYTHONUTF8": "1", "DICTATE_CANNED": str(canned),
            "DICTATE_LANE_CMD": f'"{sys.executable}" "{lane}"',
            "DICTATE_POINTER": str(tmp / "state" / "open_run.json"),
            "DICTATE_RENDERER": str(TESTS / "stub_render_docx.py"),
            "DICTATE_ROOT": str(tmp / "drafts")}


def _run(env, *args, stdin: bytes | None = None):
    return subprocess.run([sys.executable, str(RUN), *map(str, args)], capture_output=True,
                          env=env, input=stdin)


def _out(r) -> str:
    return r.stdout.decode("utf-8", "replace")


def _talked(tmp: Path):
    env = _env(tmp)
    r = _run(env, "start", "cascade", "--data-root", FIX)
    assert r.returncode == 0, _out(r)
    run = tmp / "drafts" / "cascade"
    for n in ("T01", "T02", "T03"):
        r = _run(env, "turn", "--text-file", FIX / "transcript" / f"{n}.txt")
        assert r.returncode == 0 and f"TURN {n}" in _out(r), _out(r)
        assert _run(env, "close-turn").returncode == 0
    return env, run


def test_self_test_passes():
    r = subprocess.run([sys.executable, str(RUN), "--self-test"], capture_output=True,
                       text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONUTF8": "1"})
    assert r.returncode == 0 and "ALL PASSED" in r.stdout, r.stdout[-1500:]


def test_whole_run_with_a_stand_in_lane_ends_in_all_pass(tmp_path):
    env, run = _talked(tmp_path)
    for n in ("T01", "T02", "T03"):
        assert (run / "transcript" / f"{n}.txt").read_bytes() == \
            (FIX / "transcript" / f"{n}.txt").read_bytes()
    r = _run(env, "drive")
    assert r.returncode == 1 and "STOPPED at intake" in _out(r) and not (run / "lanes").exists()
    shutil.copy(FIX / "golden" / "ledger.json", run / "ledger.json")  # stands in for intake
    r = _run(env, "intake-check")
    assert r.returncode == 0, _out(r)
    r = _run(env, "drive")
    out = _out(r)
    assert r.returncode == 0 and "DRIVE done" in out, out[-3000:]
    for step in ("reconcile  ok", "plan       ok", "citations  ok", "sections   ok", "render     ok"):
        assert step in out, (step, out[-3000:])
    assert len(list((run / "lanes").glob("lane_*.md"))) == 7
    assert (run / "ARGUMENT_PLAN.yaml").is_file() and (run / "citations" / "pool.json").is_file()
    assert sorted(p.name for p in run.glob("draft_v*.docx")) == ["draft_v001.docx"]
    r = _run(env, "drive")
    assert r.returncode == 0 and "not rendered again" in _out(r)
    assert len(list((run / "lanes").glob("lane_*.md"))) == 7  # nothing to redraft
    assert sorted(p.name for p in run.glob("draft_v*.docx")) == ["draft_v001.docx"]
    r = _run(env, "status")
    assert "draft_v001.docx" in _out(r) and "done     introduction" in _out(r), _out(r)
    r = _run(env, "stop-check")
    assert r.returncode == 0 and "CLEAR" in _out(r), _out(r)

    r = _run(env, "decisions")
    out = _out(r)
    assert r.returncode == 0 and "journal" in out.lower() and "51.2" in out, out
    assert _run(env, "decisions").returncode == 1  # one decision turn per run
    assert _run(env, "finish").returncode == 0
    j = subprocess.run([sys.executable, str(JUDGE), run, "--expected", FIX / "EXPECTED.json"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONUTF8": "1"})
    assert j.returncode == 0 and "RESULT: ALL PASS" in j.stdout, j.stdout
    assert json.loads(Path(env["DICTATE_POINTER"]).read_text(encoding="utf-8"))["run"] is None


def test_a_conflict_is_not_a_stop_and_a_changed_slice_is_redrafted(tmp_path):
    env, run = _talked(tmp_path)
    shutil.copy(FIX / "golden" / "ledger.json", run / "ledger.json")
    assert _run(env, "drive").returncode == 0  # the 60 vs 51.2 conflict did not stop it
    p = run / "sections" / "results_and_discussion" / "p02.md"
    p.write_text("<!-- src: I04 -->\nThe titer was 12.5 mM (Fig. 2).\n", encoding="utf-8")
    r = _run(env, "stop-check")
    assert r.returncode == 1 and "STALE-SLICE" in _out(r), _out(r)
    r = _run(env, "drive")
    out = _out(r)
    assert r.returncode == 0 and "redraft-slice sections/results_and_discussion/p02.md" in out, out
    assert "{{N:N04a}}" in p.read_text(encoding="utf-8")
    # the lane restored the gated bytes, so the gate record is the one draft_v001 was made from
    assert "not rendered again" in out
    assert sorted(x.name for x in run.glob("draft_v*.docx")) == ["draft_v001.docx"]


def test_drive_refuses_a_ledger_that_lost_a_spoken_number(tmp_path):
    env, run = _talked(tmp_path)
    led = json.loads((FIX / "golden" / "ledger.json").read_text(encoding="utf-8"))
    for it in led["items"]:
        if it["id"] == "I04":
            it["numbers"] = []
    (run / "ledger.json").write_text(json.dumps(led, ensure_ascii=False), encoding="utf-8")
    r = _run(env, "drive")
    assert r.returncode == 1 and "STOPPED at intake" in _out(r) and "12.5" in _out(r), _out(r)
    assert not (run / "lanes").exists() and not (run / "reconcile.json").exists()


def test_turn_without_an_open_run_records_nothing(tmp_path):
    env = _env(tmp_path)
    r = _run(env, "turn", "--text-file", FIX / "transcript" / "T01.txt")
    assert r.returncode == 1 and not (tmp_path / "drafts").exists()
    r = _run(env, "stop-check")
    assert r.returncode == 0
