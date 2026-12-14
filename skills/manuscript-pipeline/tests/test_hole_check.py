"""hole_check.py: counts the holes a draft still carries (canonical grammar + legacy dialects)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import hole_check as hc  # noqa: E402

CLEAN = "The MDH reaction reached 78% after 24 h [12].\n- [ ] task box\n"
DRAFT = (
    "Yield was [[HOLE:num:L012.1|yield at 6 h]].\n"
    "NADH was used [[HOLE:cite:H2|earlier cascade paper]].\n"
)


def _w(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def _cli(*args):
    return subprocess.run([sys.executable, str(SCRIPTS / "hole_check.py"), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_clean_text_passes_final_and_task_box_is_not_a_hole(tmp_path):
    rc, res = hc.report([_w(tmp_path, "c.md", CLEAN)], "final")
    assert rc == 0 and res["holes_total"] == 0


def test_canonical_holes_fail_final_but_not_draft(tmp_path):
    p = _w(tmp_path, "d.md", DRAFT)
    rc_final, res = hc.report([p], "final")
    rc_draft, _ = hc.report([p], "draft")
    assert rc_final == 1 and rc_draft == 0
    assert res["by_kind"] == {"cite": 1, "num": 1}
    assert res["distinct_canonical_ids"] == 2


@pytest.mark.parametrize("snippet,kind", [
    ("[TO WRITE] a sentence", "legacy-towrite"),
    ("needs a source [REF NEEDED]", "legacy-ref"),
    ("value [TBD]", "legacy-tbd"),
    ("gap [?]", "legacy-question"),
    ("as shown {Smith, 2020 #?}", "legacy-cite-unresolved"),
    ("the titer was [ ] mM", "legacy-blank"),
])
def test_each_legacy_dialect_is_counted(tmp_path, snippet, kind):
    rc, res = hc.report([_w(tmp_path, "l.md", snippet + "\n")], "final")
    assert rc == 1
    assert res["by_kind"] == {kind: 1}


def test_malformed_and_unknown_kind_fail_even_in_draft(tmp_path):
    rc, res = hc.report([_w(tmp_path, "b.md", "[[HOLE:num|no id]] [[HOLE:mood:X1|odd]]\n")], "draft")
    assert rc == 1
    assert sorted(p["code"] for p in res["problems"]) == ["MALFORMED", "UNKNOWN-KIND"]


def test_one_id_with_two_needs_is_a_conflict(tmp_path):
    rc, res = hc.report([_w(tmp_path, "x.md", "[[HOLE:num:A1|yield]] [[HOLE:num:A1|titer]]\n")], "draft")
    assert rc == 1 and res["problems"][0]["code"] == "ID-CONFLICT"
    rc, _ = hc.report([_w(tmp_path, "y.md", "[[HOLE:num:A1|yield]] [[HOLE:num:A1|yield]]\n")], "draft")
    assert rc == 0


def test_blind_inputs_are_not_passes(tmp_path):
    (tmp_path / "bad.docx").write_bytes(b"PK\x03\x04 not a zip")
    for target in ("missing.md", "bad.docx", "x.pdf"):
        with pytest.raises(hc.Blind):
            hc.report([str(tmp_path / target)])
    with pytest.raises(hc.Blind):
        hc.report([_w(tmp_path, "empty.md", "\n\n")])


def test_directory_input_finds_nested_slices(tmp_path):
    sub = tmp_path / "sections" / "results"
    sub.mkdir(parents=True)
    (sub / "p01.md").write_text("[[HOLE:figure:F1|panel b missing]]\n", encoding="utf-8")
    rc, res = hc.report([str(tmp_path / "sections")], "final")
    assert rc == 1 and res["by_kind"] == {"figure": 1}


def test_cli_exit_codes_and_json(tmp_path):
    out = tmp_path / "r.json"
    assert _cli(_w(tmp_path, "c.md", CLEAN)).returncode == 0
    r = _cli(_w(tmp_path, "d.md", DRAFT), "--json", out)
    assert r.returncode == 1 and "RESULT: FAIL" in r.stdout
    assert json.loads(out.read_text(encoding="utf-8"))["holes_total"] == 2
    assert _cli(_w(tmp_path, "d2.md", DRAFT), "--mode", "draft").returncode == 0
    assert _cli(str(tmp_path / "nope.md")).returncode == 2
    assert _cli().returncode == 2
