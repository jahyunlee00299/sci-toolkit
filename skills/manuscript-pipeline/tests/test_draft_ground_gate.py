"""draft_ground.py: a drafted slice may only state what the ledger carries (own synthetic ledger)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import draft_ground as dg  # noqa: E402


def _n(nid, value, unit, status):
    return {"nid": nid, "value": value, "unit": unit, "status": status}


LEDGER = {"items": [
    {"id": "L1", "kind": "observation", "src": ["T1.S1"], "numbers": [
        _n("N1", 78, "%", "match"), _n("N2", 12.5, "mM", "match"), _n("N3", 24, "h", "rounding")]},
    {"id": "L2", "kind": "method", "src": ["T1.S2"], "numbers": [_n("N4", 30, "degC", "spoken")]},
    {"id": "L3", "kind": "method", "src": ["T1.S3"], "numbers": [_n("N5", 2, "enzyme", "match")]},
    {"id": "L4", "kind": "observation", "src": ["T1.S4"], "numbers": [_n("N6", 60, "%", "conflict")]},
    {"id": "L5", "kind": "correction", "src": ["T2.S1"], "supersedes": ["L9"], "numbers": [_n("N7", 37, "degC", "match")]},
    {"id": "L9", "kind": "method", "src": ["T1.S9"], "numbers": [_n("N8", 25, "degC", "match")]},
    {"id": "L6", "kind": "interpretation", "author_stated": True, "src": ["T1.S6"], "numbers": []},
    {"id": "L7", "kind": "interpretation", "author_stated": False, "src": ["T1.S7"], "numbers": []},
]}


@pytest.fixture
def ledger(tmp_path):
    p = tmp_path / "ledger.json"
    p.write_text(json.dumps(LEDGER), encoding="utf-8")
    return str(p)


def gate(tmp_path, ledger, body, header="<!-- src: L1,L3 -->\n"):
    f = tmp_path / "p01.md"
    f.write_text(header + body + "\n", encoding="utf-8")
    return dg.run_gate(str(f), ledger)


def codes(res):
    return sorted({f["code"] for f in res["findings"]})


def test_grounded_slice_passes(tmp_path, ledger):
    res = gate(tmp_path, ledger, "The yield reached {{N:N1}} within {{N:N3}} (Fig. 1a). "
               "The pool held {{N:N5|two}} enzymes at pH [[HOLE:method:H1|buffer pH]].")
    assert res["result"] == "PASS", res["findings"]


def test_bare_number_and_spelled_number_are_flagged(tmp_path, ledger):
    assert codes(gate(tmp_path, ledger, "The yield was 80%.")) == ["UNGROUNDED"]
    assert codes(gate(tmp_path, ledger, "The yield was seventy-eight percent.")) == ["SPELLED-NUMBER"]


def test_token_status_rules(tmp_path, ledger):
    assert codes(gate(tmp_path, ledger, "Run at {{N:N4}}.", "<!-- src: L2 -->\n")) == ["TOKEN-NOT-PRINTABLE"]   # spoken
    assert codes(gate(tmp_path, ledger, "Value {{N:N6}}.", "<!-- src: L4 -->\n")) == ["TOKEN-NOT-PRINTABLE"]    # conflict
    assert codes(gate(tmp_path, ledger, "Run at {{N:N8}}.", "<!-- src: L9 -->\n")) == ["TOKEN-SUPERSEDED"]
    assert codes(gate(tmp_path, ledger, "Run at {{N:N7}}.", "<!-- src: L5 -->\n")) == []
    assert codes(gate(tmp_path, ledger, "Yield {{N:N99}}.")) == ["TOKEN-UNKNOWN"]
    assert codes(gate(tmp_path, ledger, "Yield {{N:N1|seventy}}.")) == ["TOKEN-WORD-MISMATCH"]
    assert codes(gate(tmp_path, ledger, "Yield {{N:}}.")) == ["TOKEN-MALFORMED"]


def test_superseded_value_written_bare_is_still_caught_as_ungrounded(tmp_path, ledger):
    assert "UNGROUNDED" in codes(gate(tmp_path, ledger, "Run at 25 C."))


def test_derived_expression_tokens(tmp_path, ledger):
    ok = gate(tmp_path, ledger, "Gap {{N:= N1 - N2 | difference of yield and titer}}.")
    assert ok["result"] == "PASS"
    for bad in ("{{N:= N1 / N99 | x}}", "{{N:= N1 ** 2 | x}}", "{{N:= N1 + N2}}"):
        assert "TOKEN-EXPR" in codes(gate(tmp_path, ledger, "Value " + bad + ".")), bad


def test_safe_expression_evaluator():
    lg = dg.Ledger(LEDGER)
    assert dg.eval_expr("N1 - N2", lg) == pytest.approx(65.5)
    assert dg.eval_expr("round(2.5)", lg) == 3          # half up, not banker's rounding
    assert dg.eval_expr("mean(N1, N2)", lg) == pytest.approx(45.25)
    for bad in ("__import__('os')", "N1 ** 2", "open('x')"):
        with pytest.raises(Exception):
            dg.eval_expr(bad, lg)


def test_prior_work_wording_needs_marker_hole_or_stated_interpretation(tmp_path, ledger):
    assert codes(gate(tmp_path, ledger, "Similar cascades were previously reported.")) == ["PRIOR-WORK"]
    assert codes(gate(tmp_path, ledger, "Similar cascades were previously reported {Roe, 2020 #55}.")) == []
    assert codes(gate(tmp_path, ledger, "Similar cascades were previously reported [[HOLE:cite:H1|earlier work]].")) == []
    assert codes(gate(tmp_path, ledger, "The slowing is due to limited cofactor supply.", "<!-- src: L6 -->\n")) == []
    assert codes(gate(tmp_path, ledger, "The slowing is due to limited cofactor supply.", "<!-- src: L7 -->\n")) == ["PRIOR-WORK"]


def test_sentence_without_ledger_source_is_unsourced(tmp_path, ledger):
    assert codes(gate(tmp_path, ledger, "The reaction was fast.", "")) == ["UNSOURCED"]
    assert codes(gate(tmp_path, ledger, "The reaction was fast.", "<!-- src: L1 -->\n")) == []


def test_allowlisted_identifiers_and_number_word_exclusions_are_clean(tmp_path, ledger):
    text = ("The product 1,3-propanediol (Fig. 2a-c, Table S2, Section 2.3) was made by EC 1.1.1.47 "
            "with NAD(P)H in pET-28a hosts {Roe, 2020 #55}. One of the one-pot runs followed "
            "first-order kinetics with a half-life in a second-generation system.")
    assert gate(tmp_path, ledger, text)["result"] == "PASS"
    assert "UNGROUNDED" in codes(gate(tmp_path, ledger, "The run took 24-h."))     # unit compound is not a locant


def test_bad_hole_token_is_a_finding(tmp_path, ledger):
    assert codes(gate(tmp_path, ledger, "The pH was [[HOLE:method|x]].")) == ["HOLE-BAD"]


def test_words_to_number():
    assert dg.words_to_number("seventy-eight") == 78
    assert dg.words_to_number("two hundred") == 200
    assert dg.words_to_number("banana") is None


def test_blind_cases_raise(tmp_path, ledger):
    f = tmp_path / "s.md"
    f.write_text("<!-- src: L1 -->\nYield {{N:N1}}.\n", encoding="utf-8")
    with pytest.raises(dg.Blind):
        dg.run_gate(str(f), None)
    with pytest.raises(dg.Blind):
        dg.run_gate(str(f), str(tmp_path / "missing.json"))
    with pytest.raises(dg.Blind):
        dg.run_gate(str(tmp_path / "nope.md"), ledger)
    blank = tmp_path / "blank.md"
    blank.write_text("  \n", encoding="utf-8")
    with pytest.raises(dg.Blind):
        dg.run_gate(str(blank), ledger)


def _cli(*a, stdin=None):
    return subprocess.run([sys.executable, str(SCRIPTS / "draft_ground.py"), *map(str, a)], input=stdin,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_cli_exit_codes_stdin_and_json(tmp_path, ledger):
    out = tmp_path / "o.json"
    r = _cli("-", "--ledger", ledger, "--json", out, stdin="<!-- src: L1 -->\nYield 80%.\n")
    assert r.returncode == 1 and "UNGROUNDED" in r.stdout and "<stdin>:2" in r.stdout
    assert json.loads(out.read_text(encoding="utf-8"))["counts"] == {"UNGROUNDED": 1}
    assert _cli("-", "--ledger", ledger, stdin="<!-- src: L1 -->\nYield {{N:N1}}.\n").returncode == 0
    assert _cli("-", "--ledger", tmp_path / "missing.json", stdin="x").returncode == 2
