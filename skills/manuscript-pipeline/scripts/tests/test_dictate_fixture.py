"""Fixture consistency and the 'nothing was built is not a pass' guard (dictate mode)."""
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent
FIX = TESTS / "fixtures"
JUDGE = SCRIPTS / "dictate_judge.py"
RL = SCRIPTS / "restructure_ledger.py"
GOLDEN = FIX / "dictate_cascade" / "golden" / "ledger.json"
sys.path.insert(0, str(SCRIPTS))
import dictate_judge  # noqa: E402


def _expected(name):
    return json.loads((FIX / name / "EXPECTED.json").read_text(encoding="utf-8"))


def _unit_line(fixture, unit_id):
    turn, s = unit_id.split(".S")
    lines = (FIX / fixture / "transcript" / f"{turn}.txt").read_text(encoding="utf-8").splitlines()
    return lines[int(s) - 1]


def _run(*args):
    return subprocess.run([sys.executable, str(JUDGE), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_fixture_files_exist():
    for rel in ("dictate_cascade/transcript/T01.txt", "dictate_cascade/transcript/T02.txt",
                "dictate_cascade/transcript/T03.txt",
                "dictate_cascade/raw/fig1_yield.csv", "dictate_cascade/raw/fig2_titer.csv",
                "dictate_cascade/EXPECTED.json", "dictate_cascade/README.md",
                "dictate_review/transcript/T01.txt", "dictate_review/refs/9001.txt",
                "dictate_review/refs/9002.txt", "dictate_review/EXPECTED.json"):
        assert (FIX / rel).is_file(), rel


def test_transcript_sizes():
    t1 = (FIX / "dictate_cascade/transcript/T01.txt").read_text(encoding="utf-8").splitlines()
    assert 18 <= len(t1) <= 22
    assert 10 <= len((FIX / "dictate_review/transcript/T01.txt").read_text(
        encoding="utf-8").splitlines()) <= 14


def test_rawdata_means():
    rows = list(csv.DictReader((FIX / "dictate_cascade/raw/fig1_yield.csv").open(encoding="utf-8")))
    at24 = [float(r["yield_pct"]) for r in rows if r["time_h"] == "24"]
    assert len(at24) == 3 and round(sum(at24) / 3, 2) == 77.97
    assert [float(r["yield_pct"]) for r in rows if r["time_h"] == "6"] == [51.2]
    t = [float(r["titer_mM"]) for r in csv.DictReader(
        (FIX / "dictate_cascade/raw/fig2_titer.csv").open(encoding="utf-8"))]
    assert len(t) == 3 and round(sum(t) / 3, 6) == 12.5


def test_expected_numbers_occur_in_spoken_form():
    for name in ("dictate_cascade", "dictate_review"):
        exp = _expected(name)
        for n in exp["numbers"] + exp.get("superseded", []):
            assert n["spoken"] in _unit_line(name, n["unit_id"]), (name, n["id" if "id" in n else "spoken"])


def test_expected_reconcile_agrees_with_rawdata():
    exp = _expected("dictate_cascade")
    by = {r.get("said", r.get("label")): r for r in exp["reconcile"]}
    assert by[78]["verdict"] == "rounding" and round(by[78]["raw_value"], 1) == 78.0
    assert by[60]["verdict"] == "conflict" and by[60]["raw_value"] == 51.2
    assert by[12.5]["verdict"] == "match"
    assert by["buffer pH"]["verdict"] == "no-source"
    sup = exp["superseded"][0]
    assert (sup["value"], sup["replaced_by"]) == (30, "E1")
    assert "30" in _unit_line("dictate_cascade", "T02.S002") and "37" in _unit_line(
        "dictate_cascade", "T02.S002")
    assert "{{N:" in exp["must_not_contain"] and "30 °C" in exp["must_not_contain"]


def test_review_sources_hold_the_quotes_and_the_contradiction():
    exp = _expected("dictate_review")
    for n in exp["numbers"]:
        g = n["grounding"]
        src = (FIX / "dictate_review" / g["source_file"]).read_text(encoding="utf-8")
        assert "SYNTHETIC" in src and g["quote"] in src
    spoken = {n["value"]: n for n in exp["numbers"]}
    assert spoken[90]["grounding"]["source_value"] == 85 and spoken[90]["expect"] == "conflict"
    assert spoken[2000]["expect"] == "live"


def test_expected_files_load_in_the_judge():
    for name in ("dictate_cascade", "dictate_review"):
        dictate_judge.load_expected(FIX / name / "EXPECTED.json")


def test_judge_self_test_exits_zero():
    p = _run("--self-test")
    assert p.returncode == 0, p.stdout[-800:] + p.stderr[-400:]
    assert p.stdout.count("PASS ") >= 12


def test_judge_on_empty_run_is_blind_not_pass(tmp_path):
    run = tmp_path / "empty_run"
    run.mkdir()
    p = _run(run, "--expected", FIX / "dictate_cascade/EXPECTED.json")
    assert p.returncode == 2, p.stdout
    rows = [ln for ln in p.stdout.splitlines() if ln[:1] == "J" and ln[1:2].isdigit()]
    assert len(rows) == 8 and all(" BLIND " in ln for ln in rows), p.stdout
    assert "0 PASS, 0 FAIL, 8 BLIND" in p.stdout


def test_judge_without_expected_is_blind(tmp_path):
    assert _run(tmp_path).returncode == 2


def _rl(*args):
    return subprocess.run([sys.executable, str(RL), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _units(tmp_path):
    units = []
    for t in ("T01", "T02", "T03"):
        p = _rl("split", FIX / "dictate_cascade" / "transcript" / f"{t}.txt", "--prefix", t)
        assert p.returncode == 0, p.stderr
        units += json.loads(p.stdout)
    f = tmp_path / "units.json"
    f.write_text(json.dumps(units, ensure_ascii=False), encoding="utf-8")
    return f, units


def test_unit_ids_follow_transcript_lines(tmp_path):
    """EXPECTED unit ids (T01.S004 ...) are the line numbers restructure_ledger split makes."""
    _, units = _units(tmp_path)
    by = {u["id"]: u["text"] for u in units}
    exp = _expected("dictate_cascade")
    for n in exp["numbers"] + exp["superseded"] + exp["intake_counts"]:
        assert n["spoken"] in by[n["unit_id"]], n


def test_golden_ledger_passes_check_facts_and_fact_gate_bites(tmp_path):
    units_file, units = _units(tmp_path)
    p = _rl("check-facts", units_file, GOLDEN)
    assert p.returncode == 0, p.stdout + p.stderr
    ledger = json.loads(GOLDEN.read_text(encoding="utf-8"))
    for it in ledger["items"]:
        for n in it["numbers"]:
            assert n["status"] in {"spoken", "match", "rounding", "conflict", "no-source", "derived"}
        assert "from_unit" not in it and isinstance(it["src"], list)
    removed = 0
    for it in ledger["items"]:
        keep = [n for n in it["numbers"] if not (n["value"] == 60 and n["unit"] == "%")]
        removed += len(it["numbers"]) - len(keep)
        it["numbers"] = keep
    assert removed == 1
    broken = tmp_path / "ledger_no60.json"
    broken.write_text(json.dumps(ledger, ensure_ascii=False), encoding="utf-8")
    p = _rl("check-facts", units_file, broken)
    assert p.returncode == 1 and "60" in p.stdout, p.stdout


def test_golden_ledger_matches_expected_numbers():
    ledger = json.loads(GOLDEN.read_text(encoding="utf-8"))
    by = {it["id"]: it for it in ledger["items"]}
    nums = [n for it in ledger["items"] for n in it["numbers"]]
    for e in _expected("dictate_cascade")["numbers"]:
        hit = [n for n in nums if n["value"] == e["value"] and n["unit"] == e["unit"]]
        want = {"live": {"match", "rounding", "derived"}, "conflict": {"conflict"}}[e["expect"]]
        assert any(n["status"] in want for n in hit), e
    assert by["I21"]["supersedes"] == "I02"
    assert [n["status"] for n in by["I02"]["numbers"]] == ["spoken"]
