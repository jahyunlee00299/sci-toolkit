"""Spoken numbers reconciled with rawdata and protocols (dictate mode), through the CLIs."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent
FIX = TESTS / "fixtures" / "dictate_cascade"
RECONCILE = SCRIPTS / "dictate_reconcile.py"
JUDGE = SCRIPTS / "dictate_judge.py"
PACKET = SCRIPTS / "dictate_packet.py"
GOLDEN = json.loads((FIX / "golden" / "ledger.json").read_text(encoding="utf-8"))


def _run(script, *args):
    return subprocess.run([sys.executable, str(script), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _spoken_only(tmp_path):
    """The golden ledger as intake leaves it: every number said, none compared yet."""
    led = json.loads(json.dumps(GOLDEN))
    for it in led["items"]:
        for n in it.get("numbers", []):
            n["source"], n["status"] = None, "spoken"
    (tmp_path / "ledger.json").write_text(json.dumps(led, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def _j8(run):
    out = run / "judge.json"
    _run(JUDGE, run, "--expected", FIX / "EXPECTED.json", "--json", out)
    checks = json.loads(out.read_text(encoding="utf-8"))["checks"]
    return {c["id"]: c["status"] for c in checks}["J8"]


def test_self_test_passes():
    r = _run(RECONCILE, "--self-test")
    assert r.returncode == 0, r.stdout[-1500:]


def test_spoken_ledger_becomes_the_golden_ledger(tmp_path):
    run = _spoken_only(tmp_path)
    assert _j8(run) == "BLIND"  # before: nothing says the 60 disagrees with 51.2
    dry = _run(RECONCILE, run, "--root", FIX)
    assert dry.returncode == 1 and "conflict    N06b" in dry.stdout
    assert not (run / "reconcile.json").exists()
    r = _run(RECONCILE, run, "--root", FIX, "--apply")
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads((run / "ledger.json").read_text(encoding="utf-8")) == GOLDEN
    dec = (run / "DECISIONS.md").read_text(encoding="utf-8")
    line = [ln for ln in dec.splitlines() if "[spoken vs source]" in ln]
    assert len(line) == 1 and "60%" in line[0] and "51.2%" in line[0] and "D-N06b" in line[0]
    assert _j8(run) == "PASS"
    assert _run(RECONCILE, run, "--root", FIX).returncode == 0  # settled and on disk


def test_reconciled_ledger_feeds_the_section_packet(tmp_path):
    run = _spoken_only(tmp_path)
    before = _run(PACKET, run, "--section", "results_and_discussion").stdout
    assert "{{N:N05b}}" not in before  # a number only said is not printable
    assert _run(RECONCILE, run, "--root", FIX, "--apply").returncode == 0
    after = _run(PACKET, run, "--section", "results_and_discussion").stdout
    assert "{{N:N05b}}" in after and "[[HOLE:num:N06b|" in after and "{{N:N06b}}" not in after


def test_source_in_agreement_leaves_no_decision(tmp_path):
    root = tmp_path / "src"
    shutil.copytree(FIX / "raw", root / "raw")
    shutil.copytree(FIX / "protocol", root / "protocol")
    p = root / "raw" / "fig1_yield.csv"
    p.write_text(p.read_text(encoding="utf-8").replace("6,51.2", "6,58.9"), encoding="utf-8")
    (tmp_path / "run").mkdir()
    run = _spoken_only(tmp_path / "run")
    r = _run(RECONCILE, run, "--root", root, "--apply")
    assert r.returncode == 0 and "rounding    N06b" in r.stdout
    assert not (run / "DECISIONS.md").exists()


def test_missing_sources_are_blind_not_a_pass(tmp_path):
    run = _spoken_only(tmp_path)
    r = _run(RECONCILE, run, "--apply")  # no --root: the run dir holds no raw/ or protocol/
    assert r.returncode == 2 and "BLIND" in r.stdout
    assert not (run / "reconcile.json").exists()
    assert _run(RECONCILE, tmp_path / "nowhere").returncode == 2


def test_wrong_status_in_the_ledger_is_overruled_by_the_source(tmp_path):
    led = json.loads(json.dumps(GOLDEN))
    for it in led["items"]:
        for n in it.get("numbers", []):
            if n["nid"] == "N06b":
                n["status"] = "match"
    (tmp_path / "ledger.json").write_text(json.dumps(led, ensure_ascii=False), encoding="utf-8")
    assert _run(RECONCILE, tmp_path, "--root", FIX).returncode == 1
    assert _run(RECONCILE, tmp_path, "--root", FIX, "--apply").returncode == 0
    assert json.loads((tmp_path / "ledger.json").read_text(encoding="utf-8")) == GOLDEN
