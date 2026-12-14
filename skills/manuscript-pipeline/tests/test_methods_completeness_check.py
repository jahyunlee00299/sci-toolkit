"""methods_completeness_check.py: stats-section and assay-parameter advisories, enzymatic checklist."""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
import methods_completeness_check as mcc  # noqa: E402
from _msa_docx import make_docx  # noqa: E402

STATS_BODY = "Rates differed significantly (Tukey test, P < 0.05) between the two MDH variants."


def codes(paras, **kw):
    return [f["code"] for f in mcc.analyse(paras, **kw)["findings"]]


def test_stats_cue_without_stats_heading_is_flagged():
    paras = ["Methods", "Cells were grown in LB.", "Results", STATS_BODY]
    assert codes(paras) == ["STATS_SECTION_MISSING"]


def test_stats_heading_in_methods_silences_the_finding():
    paras = ["Methods", "Cells were grown in LB.", "Statistical analysis",
             "Groups were compared by Tukey test.", "Results", STATS_BODY]
    assert codes(paras) == []


def test_no_stats_cue_means_no_finding():
    assert codes(["Methods", "Cells were grown in LB.", "Results", "Activity rose with pH."]) == []


def test_pressure_symbol_is_not_a_p_value():
    paras = ["Methods", "Reactor was run.", "Results", "The reactor held P < 0.5 atm throughout."]
    assert codes(paras) == []


def test_assay_without_methods_parameters_is_flagged_with_missing_groups():
    paras = ["Methods", "Cells were grown.", "Results", "Starch hydrolysis was shown by iodine staining."]
    f = mcc.analyse(paras)["findings"]
    assert [x["code"] for x in f] == ["ASSAY_PARAM_MISSING"]
    assert f[0]["missing_parameter_groups"]


def test_assay_with_enough_methods_parameters_passes():
    paras = ["Methods", "Iodine solution (I2, KI) was mixed with 50 uL sample and incubated 10 min.",
             "Results", "Starch hydrolysis was shown by iodine staining."]
    assert codes(paras) == []


def test_enzymatic_checklist_reports_present_and_absent_groups_without_failing():
    paras = ["Methods", "E. coli BL21 harboring a pET plasmid was induced with IPTG; "
             "protein was purified by Ni-NTA in Tris buffer at pH 8.0 and 30 C, in triplicate.",
             "Results", "Done."]
    rep = mcc.analyse(paras, checklist="enzymatic")
    chk = [f for f in rep["findings"] if f["code"] == "ENZYMATIC_CHECKLIST"][0]
    assert chk["absent_groups"] == []
    assert rep["hard_count"] == 0
    sparse = mcc.analyse(["Methods", "Samples were measured.", "Results", "x"], checklist="enzymatic")
    chk = [f for f in sparse["findings"] if f["code"] == "ENZYMATIC_CHECKLIST"][0]
    assert {"strain", "plasmid", "purification"} <= set(chk["absent_groups"])


def _cli(*a):
    return subprocess.run([sys.executable, str(SCRIPTS / "methods_completeness_check.py"), *map(str, a)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_cli_on_docx_reports_finding_and_json(tmp_path):
    doc = make_docx(tmp_path / "m.docx", ["Methods", "Cells were grown in LB.", "Results", STATS_BODY])
    out = tmp_path / "r.json"
    r = _cli(doc, "--json", out)
    assert r.returncode == 0 and "STATS_SECTION_MISSING" in r.stdout
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["advisory_count"] == 1 and rep["hard_count"] == 0
    clean = make_docx(tmp_path / "c.docx", ["Methods", "Cells were grown.", "Results", "Activity rose."])
    assert "STATS_SECTION_MISSING" not in _cli(clean).stdout
    assert _cli(tmp_path / "nope.docx").returncode == 2
