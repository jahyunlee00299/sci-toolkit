"""sentence_opening_check.py: opening-shape thresholds (A42/A43), exit-code contract."""
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import sentence_opening_check as S  # noqa: E402

SCRIPT = SCRIPTS / "sentence_opening_check.py"

# Every sentence opens with "The": must trip A42-1 (same first word) and A42-2 (`The` share).
REPETITIVE = " ".join(
    f"The enzyme variant number {i} oxidised malate in the buffer." for i in range(12))

# Varied openings, no mid-sentence therefore/thus, no These..those.
VARIED = (
    "Malate dehydrogenase oxidises malate to oxaloacetate. "
    "However, the equilibrium favours the reverse direction. "
    "Cells of E. coli were grown in LB medium overnight. "
    "To measure activity, NADH absorbance was followed at 340 nm. "
    "Glucose served as the sole carbon source in every flask. "
    "Reactions were stopped after ten minutes on ice. "
    "In contrast, the control lacked the enzyme entirely. "
    "A second batch was prepared with fresh substrate. "
    "Absorbance readings were averaged over three replicates. "
    "Samples stayed at four degrees until analysis.")


def _run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_opening_classifier_forms():
    assert S.opening("However, the rate was low.")[0] == "CONN"
    assert S.opening("These results agree with the model.")[0] == "DEM"
    assert S.opening("To measure activity, NADH was followed.")[0] == "PHRASE"
    assert S.opening("The enzyme was purified.") == ("DEF", "The")
    assert S.opening("Malate was oxidised quickly.")[0] == "OTHER"


def test_measure_flags_repetitive_text():
    r = S.measure("rep", REPETITIVE)
    assert not r["blind"]
    assert r["the_opening_pct"] == 100.0
    assert r["same_first_word_pct"] == 100.0
    ids = " ".join(S.findings(r))
    assert "A42-1" in ids and "A42-2" in ids


def test_measure_passes_varied_text():
    r = S.measure("var", VARIED)
    assert S.findings(r) == []


def test_mid_sentence_causal_and_these_those_flagged():
    text = ("Malate was oxidised and thus NADH accumulated in the cuvette. "
            "Glucose was consumed and therefore pH dropped steadily over time. "
            "These variants differ from those used in the earlier screen. "
            "Cells were harvested after twelve hours of growth.")
    ids = " ".join(S.findings(S.measure("x", text)))
    assert "A42-5" in ids
    assert "A43" in ids


def test_too_few_sentences_is_blind():
    assert S.measure("tiny", "Only one sentence is here.")["blind"] is True


def test_cli_exit_codes(tmp_path):
    bad = tmp_path / "rep.txt"
    bad.write_text(REPETITIVE, encoding="utf-8")
    good = tmp_path / "var.txt"
    good.write_text(VARIED, encoding="utf-8")
    rb = _run(bad)
    assert rb.returncode == 1 and "FINDING A42-2" in rb.stdout
    rg = _run(good)
    assert rg.returncode == 0 and "RESULT: PASS" in rg.stdout
    # a missing file only: nothing read -> BLIND (2)
    assert _run(tmp_path / "nope.txt").returncode == 2


def test_cli_json_and_docx(tmp_path):
    docx = pytest_docx(tmp_path / "m.docx", [REPETITIVE])
    r = _run(docx, "--json")
    assert r.returncode == 1
    payload = json.loads(r.stdout[: r.stdout.index("\n## ")])
    assert payload["files"][0]["the_opening_pct"] == 100.0


def test_docx_body_drops_tracked_deletions(tmp_path):
    long_ok = " ".join(["Malate dehydrogenase converts malate to oxaloacetate in the cell."] * 5)
    docx = pytest_docx(tmp_path / "d.docx", [long_ok],
                       raw_extra="<w:del><w:r><w:t>DELETEDMARKER</w:t></w:r></w:del>")
    text, paras = S.docx_body(docx)
    assert "DELETEDMARKER" not in text and len(paras) == 1


def pytest_docx(path, paras, raw_extra=""):
    import zipfile
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paras)
    doc = ("<?xml version='1.0' encoding='UTF-8'?><w:document xmlns:w="
           "'http://schemas.openxmlformats.org/wordprocessingml/2006/main'><w:body>"
           f"{body}<w:p>{raw_extra}</w:p></w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", doc)
    return path
