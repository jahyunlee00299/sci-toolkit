"""dictate_judge.py: scores a dictate run directory against EXPECTED.json (J1-J8).

Uses the judge's own synthetic cascade run (good_cascade_files) and the synthetic EXPECTED
fixture shipped beside the skill's scripts; every case mutates that run once and pins the
verdict. Exit contract: 0 all PASS | 1 any FAIL | 2 BLIND (never a pass)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import dictate_judge as J  # noqa: E402

SCRIPT = SCRIPTS / "dictate_judge.py"
EXPECTED = J.FIX / "dictate_cascade" / "EXPECTED.json"
pytestmark = pytest.mark.skipif(not EXPECTED.is_file(), reason="synthetic EXPECTED fixture absent")

RD = "sections/results_and_discussion/p01.md"


def _judge(root, files, section=None):
    d = J.write_run(root, files)
    exp = J.load_expected(EXPECTED)
    r = J.judge(d, exp, section)
    return {x["id"]: x["status"] for x in r}, J.exit_code(r)


def _run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_good_run_passes_every_check(tmp_path):
    by, rc = _judge(tmp_path, J.good_cascade_files())
    assert rc == 0, by
    assert set(by.values()) == {J.PASS}


def test_bare_number_in_a_slice_fails_j2(tmp_path):
    files = J.good_cascade_files()
    files[RD] = files[RD].replace("{{N:N05b}}", "80%")
    by, rc = _judge(tmp_path, files)
    assert by["J2"] == J.FAIL and rc == 1


def test_superseded_value_in_the_draft_fails_j5(tmp_path):
    files = J.good_cascade_files()
    files["draft_v001.md"] += "\nReactions were run at 30 °C.\n"
    by, rc = _judge(tmp_path, files)
    assert by["J5"] == J.FAIL and rc == 1


def test_missing_decision_fails_j6(tmp_path):
    files = J.good_cascade_files()
    files["DECISIONS.md"] = "# Decisions\n- D1 [journal] Confirm the journal.\n"
    by, rc = _judge(tmp_path, files)
    assert by["J6"] == J.FAIL and rc == 1


def test_unreported_conflict_fails_j8(tmp_path):
    files = J.good_cascade_files()
    files["reconcile.json"] = {"items": [
        {"nid": "N05b", "said": 78, "unit": "%", "verdict": "rounding", "raw_value": 77.97}]}
    files["DECISIONS.md"] = "# Decisions\n- D1 [journal] Confirm the journal.\n"
    by, rc = _judge(tmp_path, files)
    assert by["J8"] == J.FAIL and rc == 1


def test_empty_run_is_blind_never_a_pass(tmp_path):
    (tmp_path / "run").mkdir()
    r = J.judge(tmp_path / "run", J.load_expected(EXPECTED))
    assert J.exit_code(r) == 2
    assert not any(x["status"] == J.PASS for x in r if x["id"] in ("J2", "J4"))


def test_section_scope_runs_only_section_checks(tmp_path):
    by, rc = _judge(tmp_path, J.good_cascade_files(), section="results_and_discussion")
    assert rc == 0
    assert by["J6"] == by["J7"] == by["J8"] == J.SKIP
    by2, rc2 = _judge(tmp_path / "x", J.good_cascade_files(), section="no_such_section")
    assert rc2 == 2 and by2["J0"] == J.BLIND


def test_load_expected_rejects_incomplete_file(tmp_path):
    p = tmp_path / "e.json"
    p.write_text(json.dumps({"fixture": "x"}), encoding="utf-8")
    with pytest.raises(ValueError):
        J.load_expected(p)


def test_cli_exit_codes_and_json(tmp_path):
    good = J.write_run(tmp_path / "good", J.good_cascade_files())
    out = tmp_path / "res.json"
    r = _run(good, "--expected", EXPECTED, "--json", out)
    assert r.returncode == 0 and "ALL PASS" in r.stdout
    assert out.is_file()
    bad_files = J.good_cascade_files()
    bad_files[RD] = bad_files[RD].replace("{{N:N05b}}", "80%")
    bad = J.write_run(tmp_path / "bad", bad_files)
    assert _run(bad, "--expected", EXPECTED).returncode == 1
    (tmp_path / "empty").mkdir()
    assert _run(tmp_path / "empty", "--expected", EXPECTED).returncode == 2
