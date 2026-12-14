"""claim_evidence_trace.py: claim keywords need measurement evidence in Methods/Results."""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
import claim_evidence_trace as cet  # noqa: E402
from _msa_docx import make_docx  # noqa: E402


def verdicts(paras):
    return [(f["label"], f["verdict"]) for f in cet.analyze_claims(paras)]


UNSUPPORTED = ["Introduction", "The enzyme may be stable under process conditions.",
               "Methods", "Enzyme activity was assayed at 30 C.",
               "Results", "Activity rose with substrate."]


def test_claim_without_evidence_is_unsupported():
    assert verdicts(UNSUPPORTED) == [("stability", "UNSUPPORTED_CLAIM")]


def test_claim_with_evidence_in_methods_is_supported():
    paras = ["Introduction", "The enzyme may be stable under process conditions.",
             "Methods", "Half-life at 40 C was measured over 24 h.",
             "Results", "Activity declined slowly."]
    assert verdicts(paras) == [("stability", "SUPPORTED")]


def test_evidence_outside_methods_results_does_not_count():
    paras = ["Introduction", "The enzyme may be stable under process conditions. Half-life is often reported.",
             "Methods", "Assay at 30 C.", "Results", "Activity rose."]
    assert verdicts(paras) == [("stability", "UNSUPPORTED_CLAIM")]


def test_fallback_mode_claim_cannot_be_its_own_evidence():
    # no Methods/Results headings: the claim sentence itself must not count as evidence
    assert verdicts(["The enzyme is stable and its half-life is long."]) == [("stability", "UNSUPPORTED_CLAIM")]


def test_primer_tm_does_not_support_a_stability_claim():
    paras = ["Introduction", "The enzyme is thermostable.",
             "Methods", "Primers with a Tm of 60 C were used.", "Results", "One band."]
    assert verdicts(paras) == [("stability", "UNSUPPORTED_CLAIM")]
    paras[4] = "Methods"
    paras[5] = "The half-life at 50 C was determined from residual activity."
    assert verdicts(paras) == [("stability", "SUPPORTED")]


def test_retention_time_only_authentic_claim_is_overclaim_advisory():
    paras = ["Introduction", "The product is authentic lactate.",
             "Methods", "Identity was checked by HPLC retention time.", "Results", "One co-eluting peak."]
    assert verdicts(paras) == [("authentic_genuine", "STRUCTURE_OVERCLAIM")]


def test_enzyme_action_and_caption_sentences_are_not_structure_claims():
    paras = ["Introduction", "The enzyme catalyzes the reaction in which the product structure was confirmed.",
             "Figure 2. Schematic of the confirmed structure of the product.", "Methods", "Assay.", "Results", "x"]
    assert verdicts(paras) == []


def test_authentic_claim_needs_structural_analysis():
    paras = ["Introduction", "We made authentic lactate.", "Methods", "Assay.", "Results", "x"]
    assert verdicts(paras) == [("authentic_genuine", "UNSUPPORTED_CLAIM")]
    paras[3] = "Methods"
    paras[4] = "NMR spectra were recorded."
    assert verdicts(paras) == [("authentic_genuine", "SUPPORTED")]


def test_reusability_needs_reuse_cycles_not_storage():
    paras = ["Introduction", "The catalyst is reusable.", "Methods", "The catalyst was stored at 4 C.",
             "Results", "No loss was observed."]
    assert verdicts(paras) == [("reusability", "UNSUPPORTED_CLAIM")]
    paras[3] = "Methods"
    paras[4] = "Reuse was measured over five cycles."
    assert verdicts(paras) == [("reusability", "SUPPORTED")]


def test_claim_drift_flags_reworded_conclusion_only():
    old = ["Conclusion", "The enzyme converts malate to oxaloacetate with high yield."]
    same = ["Conclusion", "The enzyme converts malate to oxaloacetate with high yield."]
    new = ["Conclusion", "The cascade outperforms every previously reported chemical process worldwide."]
    assert cet.compare_claim_drift(same, old) == []
    drift = cet.compare_claim_drift(new, old)
    assert [f["verdict"] for f in drift] == ["CLAIM_DRIFT"] and drift[0]["section"] == "conclusion"


def _cli(*a):
    return subprocess.run([sys.executable, str(SCRIPTS / "claim_evidence_trace.py"), *map(str, a)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_cli_exit_codes_json_and_compare(tmp_path):
    bad = make_docx(tmp_path / "bad.docx", UNSUPPORTED)
    good = make_docx(tmp_path / "good.docx", ["Introduction", "Plain text.", "Methods", "Assay.", "Results", "x"])
    out = tmp_path / "r.json"
    r = _cli(bad, "--json", out)
    assert r.returncode == 1 and "RESULT: FAIL" in r.stdout
    assert json.loads(out.read_text(encoding="utf-8"))["unsupported_count"] == 1
    assert _cli(good).returncode == 0
    r = _cli(good, "--compare", bad)
    assert r.returncode == 0 and "CLAIM_DRIFT" in r.stdout
    assert _cli(tmp_path / "missing.docx").returncode == 2
