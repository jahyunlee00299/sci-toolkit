"""draft_ground.py: reverse grounding gate for drafted slices (dictate mode)."""
import json
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent
GATE = SCRIPTS / "draft_ground.py"
GOLDEN = TESTS / "fixtures" / "dictate_cascade" / "golden" / "ledger.json"
sys.path.insert(0, str(SCRIPTS))
import draft_ground  # noqa: E402


def _ledger(tmp_path, mutate=None):
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    if mutate:
        mutate(data)
    p = tmp_path / "ledger.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def _gate(*args, stdin=None):
    return subprocess.run([sys.executable, str(GATE), *map(str, args)], input=stdin,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _slice(tmp_path, body, header="<!-- src: I04,I05,I21 -->\n"):
    p = tmp_path / "p01.md"
    p.write_text(header + body + "\n", encoding="utf-8")
    return p


def _n_findings(p):
    return int(p.stdout.split("draft_ground: ")[1].split(" finding")[0])


def test_golden_style_slice_passes(tmp_path):
    s = _slice(tmp_path, "The yield reached {{N:N05b}} after {{N:N05a}} (Fig. 1). The titer was "
               "{{N:N04a}} (Fig. 2). Reactions were run at {{N:N21a}} for {{N:N03a}}, repeated "
               "{{N:N07a}} times, with buffer pH [[HOLE:method:H1|buffer pH]].")
    p = _gate(s, "--ledger", _ledger(tmp_path))
    assert p.returncode == 0 and "RESULT: PASS" in p.stdout, p.stdout


def test_bare_percentage(tmp_path):
    p = _gate(_slice(tmp_path, "The yield was 80%."), "--ledger", _ledger(tmp_path))
    assert p.returncode == 1 and _n_findings(p) == 1 and "UNGROUNDED" in p.stdout
    assert "p01.md:2" in p.stdout and "80" in p.stdout


def test_spelled_number(tmp_path):
    p = _gate(_slice(tmp_path, "The yield was seventy-eight percent."), "--ledger", _ledger(tmp_path))
    assert p.returncode == 1 and _n_findings(p) == 1 and "SPELLED-NUMBER" in p.stdout


def test_word_token_matches_ledger_value(tmp_path):
    def two(d):
        d["items"][0]["numbers"][0].update(value=2, status="match")

    def three(d):
        d["items"][0]["numbers"][0].update(value=3, status="match")
    s = _slice(tmp_path, "The cascade uses {{N:N01a|two}} enzymes.", "<!-- src: I01 -->\n")
    assert _gate(s, "--ledger", _ledger(tmp_path, two)).returncode == 0
    p = _gate(s, "--ledger", _ledger(tmp_path, three))
    assert p.returncode == 1 and _n_findings(p) == 1 and "TOKEN-WORD-MISMATCH" in p.stdout


def test_spoken_count_is_not_printable(tmp_path):
    s = _slice(tmp_path, "The cascade uses {{N:N01a|two}} enzymes.", "<!-- src: I01 -->\n")
    p = _gate(s, "--ledger", _ledger(tmp_path))
    assert p.returncode == 1 and "TOKEN-NOT-PRINTABLE" in p.stdout


def test_token_to_superseded_number(tmp_path):
    p = _gate(_slice(tmp_path, "Reactions were run at {{N:N02a}}."), "--ledger", _ledger(tmp_path))
    assert p.returncode == 1 and _n_findings(p) == 1 and "TOKEN-SUPERSEDED" in p.stdout


def test_supersedes_as_a_list(tmp_path):
    def listify(d):
        for it in d["items"]:
            if it["id"] == "I21":
                it["supersedes"] = ["I02", "I98"]
    p = _gate(_slice(tmp_path, "Run at {{N:N02a}}."), "--ledger", _ledger(tmp_path, listify))
    assert "TOKEN-SUPERSEDED" in p.stdout


def test_token_to_conflict_number(tmp_path):
    p = _gate(_slice(tmp_path, "The yield was {{N:N06b}} at 6 h."), "--ledger", _ledger(tmp_path))
    assert p.returncode == 1 and "TOKEN-NOT-PRINTABLE" in p.stdout and "conflict" in p.stdout


def test_unknown_token_and_expression(tmp_path):
    lg = _ledger(tmp_path)
    p = _gate(_slice(tmp_path, "Yield {{N:N99}}."), "--ledger", lg)
    assert "TOKEN-UNKNOWN" in p.stdout
    ok = _slice(tmp_path, "Gap {{N:= N05b - N04a | difference of yield and titer}}.")
    assert _gate(ok, "--ledger", lg).returncode == 0
    for bad in ("{{N:= N05b / N99 | x}}", "{{N:= N05b ** 2 | x}}", "{{N:= N05b + N04a}}"):
        p = _gate(_slice(tmp_path, "Value " + bad + "."), "--ledger", lg)
        assert "TOKEN-EXPR" in p.stdout, bad


def test_prior_work_needs_marker_or_hole(tmp_path):
    lg = _ledger(tmp_path)
    p = _gate(_slice(tmp_path, "Similar cascades were previously reported."), "--ledger", lg)
    assert p.returncode == 1 and _n_findings(p) == 1 and "PRIOR-WORK" in p.stdout
    ok = _slice(tmp_path, "Similar cascades were previously reported "
                "[[HOLE:cite:H1|earlier cofactor-regeneration cascade]].")
    assert _gate(ok, "--ledger", lg).returncode == 0
    assert _gate(_slice(tmp_path, "Similar cascades were previously reported {Roe, 2020 #55}."),
                 "--ledger", lg).returncode == 0


def test_interpretation_item_covers_mechanism_wording(tmp_path):
    lg = _ledger(tmp_path)
    s = _slice(tmp_path, "The slowing is due to a limited cofactor supply.", "<!-- src: I09 -->\n")
    assert _gate(s, "--ledger", lg).returncode == 0


def test_unsourced_sentence(tmp_path):
    p = _gate(_slice(tmp_path, "The reaction was fast.", ""), "--ledger", _ledger(tmp_path))
    assert p.returncode == 1 and "UNSOURCED" in p.stdout


def test_allowlist_cases_are_clean(tmp_path):
    s = _slice(tmp_path, "The product 1,3-propanediol (Fig. 2a-c, Table S2, Section 2.3) was made "
               "by EC 1.1.1.47 with NAD(P)H in pET-28a hosts [12] {Roe, 2020 #55}.")
    assert _gate(s, "--ledger", _ledger(tmp_path)).returncode == 0


def test_number_word_exclusions(tmp_path):
    s = _slice(tmp_path, "One of the one-pot runs followed first-order kinetics with a half-life "
               "in a second-generation system.")
    assert _gate(s, "--ledger", _ledger(tmp_path)).returncode == 0


def test_allow_file(tmp_path):
    s = _slice(tmp_path, "Strain DH5 and the year 1999 were used.")
    allow = tmp_path / "allow.json"
    allow.write_text(json.dumps({"allow": [r"\b1999\b"]}), encoding="utf-8")
    p = _gate(s, "--ledger", _ledger(tmp_path), "--allow", allow)
    assert p.returncode == 0, p.stdout


def test_hole_bad(tmp_path):
    p = _gate(_slice(tmp_path, "The pH was [[HOLE:method|x]]."), "--ledger", _ledger(tmp_path))
    assert p.returncode == 1 and "HOLE-BAD" in p.stdout


def test_sections_dir_and_json(tmp_path):
    d = tmp_path / "sections" / "r"
    d.mkdir(parents=True)
    (d / "p01.md").write_text("<!-- src: I05 -->\nYield {{N:N05b}}.\n", encoding="utf-8")
    (d / "p02.md").write_text("<!-- src: I05 -->\nYield 80%.\n", encoding="utf-8")
    out = tmp_path / "o.json"
    p = _gate(tmp_path / "sections", "--ledger", _ledger(tmp_path), "--json", out)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert p.returncode == 1 and data["files"] == 2 and data["counts"] == {"UNGROUNDED": 1}
    assert data["findings"][0]["file"].endswith("p02.md")


def test_stdin_input(tmp_path):
    lg = _ledger(tmp_path)
    assert _gate("-", "--ledger", lg, stdin="<!-- src: I05 -->\nYield {{N:N05b}}.\n").returncode == 0
    p = _gate("-", "--ledger", lg, stdin="<!-- src: I05 -->\nYield 80%.\n")
    assert p.returncode == 1 and "<stdin>:2" in p.stdout


def test_blind_cases(tmp_path):
    s = _slice(tmp_path, "Yield {{N:N05b}}.")
    assert _gate(s, "--ledger", tmp_path / "missing.json").returncode == 2
    assert _gate(s).returncode == 2
    assert _gate(tmp_path / "nope.md", "--ledger", _ledger(tmp_path)).returncode == 2
    assert _gate("-", "--ledger", _ledger(tmp_path), stdin="  \n").returncode == 2
    bad = tmp_path / "bad.json"
    bad.write_text("{oops", encoding="utf-8")
    p = _gate(s, "--ledger", bad)
    assert p.returncode == 2 and "RESULT: BLIND" in p.stdout


def test_self_test_runs_clean():
    p = _gate("--self-test")
    assert p.returncode == 0 and p.stdout.count("PASS ") >= 20, p.stdout[-600:]


def test_judge_shares_the_implementation():
    import dictate_judge
    assert dictate_judge.Ledger is draft_ground.Ledger
    assert dictate_judge.bare_numbers is draft_ground.bare_numbers
