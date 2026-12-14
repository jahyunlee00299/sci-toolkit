"""dictate_packet.py: per-item treatment rules and the --check findings (synthetic ledger).

Complements scripts/tests/test_dictate_packet.py."""
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

SCRIPT = SCRIPTS / "dictate_packet.py"
SEC = "results_and_discussion"
LEDGER = {"items": [
    {"id": "I01", "kind": "observation", "src": ["T01.S001"], "slot": "results.yield",
     "display": "Fig. 1", "en": "Conversion reached 90% after 24 h.",
     "numbers": [{"nid": "N01a", "value": 90, "unit": "%", "status": "match"}]},
    {"id": "I02", "kind": "interpretation", "author_stated": False, "src": ["T01.S002"],
     "slot": "results.why", "en": "The plateau may reflect NADH depletion.", "numbers": []},
    {"id": "I03", "kind": "claim", "src": ["T01.S003"], "slot": "discussion.novelty",
     "en": "This is the first coupled system.", "numbers": []},
    {"id": "I04", "kind": "cite_wish", "src": ["T01.S004"], "slot": "results.context",
     "en": "Similar systems exist.", "numbers": []}]}
H_INTERP = "[[HOLE:interp:I02|plateau cause is not stated by the author]]"
H_CLAIM = "[[HOLE:claim:I03|novelty scope is the author's decision]]"
H_CITE = "[[HOLE:cite:I04|similar systems]]"
GOOD = ("<!-- src: I01,I02,I03,I04 -->\n"
        f"Conversion reached {{{{N:N01a}}}} (Fig. 1). The plateau {H_INTERP} {H_CLAIM} {H_CITE}.\n")


def _cli(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _run_dir(tmp_path, slices=None, ledger=LEDGER):
    run = tmp_path / "run"
    run.mkdir(parents=True)
    (run / "ledger.json").write_text(json.dumps(ledger), encoding="utf-8")
    for name, text in (slices or {}).items():
        p = run / "sections" / SEC / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return run


def _packet(run):
    out = run / "packet.json"
    r = _cli(run, "--section", SEC, "--json", out)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(out.read_text(encoding="utf-8"))


def test_item_treatment_follows_the_rules_not_judgement(tmp_path):
    p = _packet(_run_dir(tmp_path))
    treat = {i["id"]: i["treat"] for i in p["items"]}
    assert treat == {"I01": "write", "I02": "hole-interp", "I03": "hole-claim", "I04": "hole-cite"}
    assert {h["kind"] for h in p["holes"]} == {"interp", "claim", "cite"}
    # a number reaches the lane only as a token, never as a bare value to retype
    assert p["numbers"][0]["write"] == "{{N:N01a}}"


def test_prompt_names_gate_commands_and_the_section(tmp_path):
    run = _run_dir(tmp_path)
    r = _cli(run, "--section", SEC)
    assert r.returncode == 0
    assert f"`{SEC}`" in r.stdout and "draft_ground.py" in r.stdout


def test_check_passes_a_slice_that_uses_every_item_and_hole(tmp_path):
    run = _run_dir(tmp_path, {"p01.md": GOOD})
    assert _cli(run, "--section", SEC, "--check").returncode == 0


def test_check_flags_unused_item_missing_hole_and_outside_id(tmp_path):
    only_i01 = "<!-- src: I01 -->\nConversion reached {{N:N01a}} (Fig. 1).\n"
    r = _cli(_run_dir(tmp_path / "a", {"p01.md": only_i01}), "--section", SEC, "--check")
    assert r.returncode == 1
    assert "HOLE-MISSING" in r.stdout
    outside = GOOD.replace("I01,I02", "I01,I02,I99")
    r = _cli(_run_dir(tmp_path / "b", {"p01.md": outside}), "--section", SEC, "--check")
    assert r.returncode == 1 and "ID-OUTSIDE" in r.stdout


def test_check_flags_strengthened_wording_and_multi_paragraph_and_no_header(tmp_path):
    boosted = GOOD.replace("Conversion reached", "Conversion clearly confirms that it reached")
    assert "STRENGTHENED" in _cli(_run_dir(tmp_path / "a", {"p01.md": boosted}),
                                  "--section", SEC, "--check").stdout
    multi = GOOD + "\nA second paragraph that must live in its own slice file.\n"
    assert "MULTI-PARAGRAPH" in _cli(_run_dir(tmp_path / "b", {"p01.md": multi}),
                                     "--section", SEC, "--check").stdout
    nohdr = GOOD.split("\n", 1)[1]
    assert "NO-HEADER" in _cli(_run_dir(tmp_path / "c", {"p01.md": nohdr}),
                               "--section", SEC, "--check").stdout


def test_check_flags_a_dropped_display_reference(tmp_path):
    no_fig = GOOD.replace(" (Fig. 1)", "")
    r = _cli(_run_dir(tmp_path, {"p01.md": no_fig}), "--section", SEC, "--check")
    assert r.returncode == 1 and "NO-DISPLAY" in r.stdout


def test_blind_on_missing_run_unknown_section_or_no_ledger(tmp_path):
    assert _cli(tmp_path / "nope", "--section", SEC).returncode == 2
    run = _run_dir(tmp_path)
    assert _cli(run, "--section", "no_such_section").returncode == 2
    empty = tmp_path / "e"
    empty.mkdir()
    assert _cli(empty, "--section", SEC).returncode == 2
