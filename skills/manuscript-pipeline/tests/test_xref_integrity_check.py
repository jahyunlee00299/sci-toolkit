"""xref_integrity_check.py: figure/section/table/SI cross-reference suspects."""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import xref_integrity_check as X  # noqa: E402

SCRIPT = SCRIPTS / "xref_integrity_check.py"


def _docx(path, paragraphs):
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    body = "".join(f"<w:p><w:r><w:t xml:space='preserve'>{esc(p)}</w:t></w:r></w:p>"
                   for p in paragraphs)
    doc = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           f"<w:body>{body}</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", doc)
    return str(path)


def _run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


FIG_BAD = [
    "Figure 9b. Glucose consumption in batch and fed-batch culture over 48 h.",
    "Figure 10. Enzyme stability over time at several temperatures.",
    "Glucose consumption in batch and fed-batch modes was efficient (Fig. 10), "
    "confirming the substrate utilization kinetics.",
]
FIG_GOOD = [
    "Figure 10. Glucose consumption in batch and fed-batch fermentation.",
    "The batch and fed-batch consumption profiles are shown in Fig. 10.",
]
TABLE_BAD = [
    "Table 2. Enzyme kinetic parameters including kcat and Km values.",
    "The PCR primer sequences and annealing temperatures used for oligonucleotide "
    "amplification are listed in Table 2.",
]
TABLE_GOOD = [
    "Table 3. PCR primer sequences and oligonucleotide design for gene cloning.",
    "The oligonucleotide sequences used for amplification are shown in Table 3.",
]
SEC_BAD = [
    "3.5 Substrate preparation and buffer conditions",
    "3.6 Enzyme immobilization and reusability assay",
    "Enzyme immobilization onto magnetic beads was optimized as described in Section 3.5, "
    "allowing repeated reusability without significant loss.",
]


def test_fig_panel_suspect_flagged_and_clean_passes():
    f, p, _ = X.extract_captions(FIG_BAD)
    assert any(x["type"] == "FIG_PANEL_SUSPECT" and "Fig. 10" in x["cited"]
               for x in X.detect_fig_panel_suspects(FIG_BAD, f, p))
    f, p, _ = X.extract_captions(FIG_GOOD)
    assert X.detect_fig_panel_suspects(FIG_GOOD, f, p) == []


def test_table_object_mismatch_flagged_and_clean_passes():
    _, _, t = X.extract_captions(TABLE_BAD)
    got = X.detect_table_object_mismatch(TABLE_BAD, t)
    assert got and got[0]["type"] == "TABLE_OBJECT_MISMATCH" and got[0]["cited"] == "Table 2"
    _, _, t = X.extract_captions(TABLE_GOOD)
    assert X.detect_table_object_mismatch(TABLE_GOOD, t) == []


def test_descriptive_topic_does_not_trigger_table_mismatch():
    paras = ["Table 5. Specific activity and kinetic parameters of the purified enzymes.",
             "The product yield and conversion reached 95% as listed in Table 5."]
    _, _, t = X.extract_captions(paras)
    assert X.detect_table_object_mismatch(paras, t) == []


def test_section_ref_suspect_flagged():
    secs = X.extract_sections(SEC_BAD)
    got = X.detect_section_ref_suspects(SEC_BAD, secs)
    assert any(x["type"] == "SECTION_REF_SUSPECT" and "3.5" in x["cited"] for x in got)


def test_si_orphans_and_dangling_both_directions():
    body = ["As detailed in Fig. S1 the kinetics were measured; see also Fig. S3."]
    si = ["Figure S1. Kinetic traces of malate dehydrogenase.",
          "Figure S2. Calibration curve for NADH.",
          "Table S1. Strains used in this study."]
    got = X.detect_si_xref_issues(body, si)
    assert {f["cited"] for f in got if f["type"] == "SI_ORPHAN_REF"} == {"Fig. S3"}
    assert {f["item"] for f in got if f["type"] == "SI_DANGLING_ITEM"} == {"Figure S2", "Table S1"}
    # fully matched SI: nothing reported
    assert X.detect_si_xref_issues(["See Fig. S1."], ["Figure S1. Kinetic traces."]) == []


def test_cli_exit_codes_json_and_si(tmp_path):
    bad = _docx(tmp_path / "bad.docx", TABLE_BAD)
    good = _docx(tmp_path / "good.docx", TABLE_GOOD)
    out = tmp_path / "r.json"
    rb = _run(bad, "--json", out)
    assert rb.returncode == 1
    assert json.loads(out.read_text(encoding="utf-8"))["total"] >= 1
    assert _run(good).returncode == 0
    assert _run(tmp_path / "gone.docx").returncode == 2
    si = _docx(tmp_path / "si.docx", ["Figure S1. Kinetic traces."])
    main = _docx(tmp_path / "main.docx", ["See Fig. S2 for the traces."])
    assert _run(main, "--si", si).returncode == 1
    assert _run(main, "--si", tmp_path / "gone_si.docx").returncode == 2


def test_builtin_self_test_passes():
    r = _run("--self-test")
    assert r.returncode == 0 and "SELFTEST=PASS" in r.stdout
