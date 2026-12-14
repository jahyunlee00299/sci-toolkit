"""restructure_ledger.py: source-coverage ledger (split / check / check-facts), exit 0/1/2."""
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import restructure_ledger as L  # noqa: E402

SCRIPT = SCRIPTS / "restructure_ledger.py"
SRC = ("Grow the culture for 12 hours. Add glucose at 20 mM. Skip the coffee story.\n")


def _run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _setup(tmp_path, ledger, out):
    (tmp_path / "src.txt").write_text(SRC, encoding="utf-8")
    (tmp_path / "ledger.json").write_text(json.dumps(ledger), encoding="utf-8")
    (tmp_path / "out.md").write_text(out, encoding="utf-8")
    return [tmp_path / "src.txt", tmp_path / "ledger.json", tmp_path / "out.md"]


GOOD_LEDGER = {"items": [{"id": "A", "src": ["S001", "S002"]}],
               "dropped": [{"src": "S003", "why": "off topic"}]}
GOOD_OUT = "The culture was grown for 12 hours; glucose was added at 20 mM."


def test_split_numbers_units_and_prefix():
    units = L.split_units(SRC)
    assert [u["id"] for u in units] == ["S001", "S002", "S003"]
    pre = L.split_units(SRC, "T01")
    assert pre[0]["id"] == "T01.S001" and pre[0]["turn"] == "T01"


def test_check_passes_when_everything_is_covered(tmp_path):
    r = _run("check", *_setup(tmp_path, GOOD_LEDGER, GOOD_OUT))
    assert r.returncode == 0, r.stdout
    assert "problems=0" in r.stdout


def test_check_flags_uncovered_unit_and_missing_number(tmp_path):
    ledger = {"items": [{"id": "A", "src": ["S001", "S002"]}], "dropped": []}
    r = _run("check", *_setup(tmp_path, ledger, "The culture was grown; glucose was added."))
    assert r.returncode == 1
    assert "FAIL uncovered S003" in r.stdout
    assert "number 12 from S001 missing in output" in r.stdout
    assert "number 20 from S002 missing in output" in r.stdout


def test_check_flags_unknown_id_and_reasonless_drop():
    units = L.split_units(SRC)
    ledger = {"items": [{"id": "A", "src": ["S001", "S002", "S999"]}],
              "dropped": [{"src": "S003"}]}
    problems = L.check(units, ledger, GOOD_OUT)
    assert any("unknown source id S999" in p for p in problems)
    assert any("dropped S003 has no reason" in p for p in problems)


def test_check_blind_on_missing_or_empty_input(tmp_path):
    paths = _setup(tmp_path, GOOD_LEDGER, GOOD_OUT)
    paths[0].write_text("", encoding="utf-8")
    assert _run("check", *paths).returncode == 2
    assert _run("check", tmp_path / "gone.txt", paths[1], paths[2]).returncode == 2


def test_check_facts_flags_number_not_placed_and_accepts_spoken_korean():
    units = [{"id": "T.S1", "text": "반응은 삼십 분 동안 했다"},
             {"id": "T.S2", "text": "Incubate at 37 C"}]
    ok = {"items": [{"id": "A", "src": ["T.S1"], "numbers": [{"value": 30}]},
                    {"id": "B", "src": ["T.S2"], "numbers": [{"value": 37}]}]}
    assert L.check_facts(units, ok) == []
    bad = {"items": [{"id": "A", "src": ["T.S1"], "numbers": []},
                     {"id": "B", "src": ["T.S2"], "numbers": [{"value": 37}]}]}
    problems = L.check_facts(units, bad)
    assert len(problems) == 1 and "T.S1" in problems[0]


def test_check_facts_cli_exit_codes(tmp_path):
    units = [{"id": "S001", "text": "Add 5 mL of buffer"}]
    (tmp_path / "u.json").write_text(json.dumps(units), encoding="utf-8")
    (tmp_path / "bad.json").write_text(json.dumps({"items": [{"id": "A", "src": ["S001"]}]}),
                                       encoding="utf-8")
    (tmp_path / "good.json").write_text(
        json.dumps({"items": [{"id": "A", "src": ["S001"], "numbers": [{"value": 5}]}]}),
        encoding="utf-8")
    assert _run("check-facts", tmp_path / "u.json", tmp_path / "bad.json").returncode == 1
    assert _run("check-facts", tmp_path / "u.json", tmp_path / "good.json").returncode == 0
    assert _run("check-facts", tmp_path / "nope.json", tmp_path / "good.json").returncode == 2
