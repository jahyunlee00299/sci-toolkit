"""caption_abbrev_lint.py: standalone Glc, caption periods, terminology fixes."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
import caption_abbrev_lint as cal  # noqa: E402
from _msa_docx import make_docx  # noqa: E402


def checks(paras):
    return [f["check"] for f in cal.analyse_paragraphs(paras)]


def test_standalone_glc_is_flagged_compounds_and_definition_are_not():
    assert checks(["The Glc was consumed within 2 h."]) == ["BODY_ABBREV"]
    assert checks(["ADP-Glc, GlcNAc and Glc6P were measured."]) == []
    assert checks(["We used glucose (Glc) as substrate."]) == []


def test_glc_next_to_a_compound_is_still_caught():
    # regression noted in the script: a real standalone Glc beside ADP-Glc must not be hidden
    assert checks(["Both ADP-Glc and Glc were detected."]) == ["BODY_ABBREV"]


def test_glc_in_captions_and_references_is_ignored():
    paras = ["Figure 1. Glc uptake of the strain.", "References", "1. Glc paper, J. Biol. 2000."]
    assert "BODY_ABBREV" not in checks(paras)


def test_figure_caption_needs_period_table_caption_must_not_have_one():
    assert checks(["Figure 1. Growth curve of E. coli"]) == ["CAPTION_PERIOD"]
    assert checks(["Table 1. Kinetic constants of MDH."]) == ["CAPTION_PERIOD"]
    assert checks(["Figure 1. Growth curve of E. coli.", "Table 1. Kinetic constants of MDH"]) == []


def test_space_before_period_in_caption():
    assert "CAPTION_PERIOD" in checks(["Figure 2. Fed-batch ."])


@pytest.mark.parametrize("text", [
    "Growth was followed at OD 620 nm.",
    "A maltose binding protein fusion was used.",
    "Glucose was the sole carbon source.",
])
def test_term_format_rules(text):
    assert checks([text]) == ["TERM_FORMAT"]


def test_term_format_clean_forms_pass():
    assert checks(["Growth was followed at A620.", "A maltose-binding protein fusion was used."]) == []


def test_classify_paragraph():
    assert cal.classify_paragraph("Figure 3. Result.") == "figure_caption"
    assert cal.classify_paragraph("Table 2. Rates") == "table_caption"
    assert cal.classify_paragraph("Plain sentence.") == "body"


def test_cli_exit_code_and_json(tmp_path):
    run = lambda *a: subprocess.run([sys.executable, str(SCRIPTS / "caption_abbrev_lint.py"), *map(str, a)],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace")
    bad = make_docx(tmp_path / "bad.docx", ["The Glc was consumed.", "Table 1. Rates."])
    good = make_docx(tmp_path / "good.docx", ["Glucose was consumed.", "Table 1. Rates"])
    out = tmp_path / "r.json"
    r = run(bad, "--json", out)
    assert r.returncode == 1
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["total"] == 2
    r = run(good)
    assert r.returncode == 0 and "No issues" in r.stdout
    assert run("--self-test").returncode == 0
