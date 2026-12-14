"""revision_landing_check.py: did every [Revision: ...] promise land in the manuscript?"""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import revision_landing_check as R  # noqa: E402

SCRIPT = SCRIPTS / "revision_landing_check.py"


def _docx(path, paragraphs, extra_xml=""):
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    body = "".join(f"<w:p><w:r><w:t xml:space='preserve'>{esc(p)}</w:t></w:r></w:p>"
                   for p in paragraphs) + extra_xml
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


def test_norm_folds_typography():
    assert R.norm("E–factor “was” 3.00") == 'E-factor "was" 3.00'
    assert R.norm("**bold** text") == "bold text"


def test_fold_abbrev_only_when_initials_spell_it():
    assert R.relaxed("by ordinary differential equation (ODE) integration") \
        == "by ODE integration"
    # words do not spell the abbreviation: left alone
    assert R.relaxed("by malate oxidation step (ODE) integration") \
        == "by malate oxidation step (ODE) integration"


def test_extract_blocks_label_and_body():
    blocks = R.extract_blocks(
        ["Reviewer 1", "**[Revision: Section 2.4]** We added a control at 30 mM."],
        R.DEFAULT_MARKER)
    assert len(blocks) == 1
    assert blocks[0]["label"] == "Section 2.4" and "control" in blocks[0]["body"]


def test_run_statuses_landed_missing_partial(tmp_path):
    resp = _docx(tmp_path / "resp.docx", [
        "**[Revision: A]** We added a control experiment with glucose at 30 mM.",
        "**[Revision: B]** This promised sentence was never applied to the manuscript.",
        "**[Revision: C]** First sentence landed in the text here. "
        "Second sentence was quietly dropped during editing.",
    ])
    main = _docx(tmp_path / "main.docx", [
        "We added a control experiment with glucose at 30 mM.",
        "First sentence landed in the text here.",
    ])
    by = {r["label"]: r for r in R.run(resp, [main], R.DEFAULT_MARKER, 25)}
    assert by["A"]["status"] == "FULL"
    assert by["B"]["status"] == "MISSING"
    assert by["C"]["status"] == "PARTIAL" and by["C"]["found"] == 1


def test_tracked_insertion_counts_but_tracked_deletion_does_not(tmp_path):
    resp = _docx(tmp_path / "resp.docx", [
        "**[Revision: A]** Malate was added to every assay mixture at ten millimolar.",
        "**[Revision: B]** Oxaloacetate was removed from every assay mixture entirely.",
    ])
    # A sits inside <w:ins> (kept), B only inside <w:del> (dropped by accept view)
    extra = ("<w:p><w:ins><w:r><w:t>Malate was added to every assay mixture at ten millimolar."
             "</w:t></w:r></w:ins></w:p>"
             "<w:p><w:del><w:r><w:delText>Oxaloacetate was removed from every assay mixture "
             "entirely.</w:delText></w:r></w:del></w:p>")
    main = _docx(tmp_path / "main.docx", ["Unrelated opening paragraph."], extra_xml=extra)
    by = {r["label"]: r for r in R.run(resp, [main], R.DEFAULT_MARKER, 25)}
    assert by["A"]["status"] == "FULL"
    assert by["B"]["status"] != "FULL"


def test_abbreviation_expansion_is_relaxed_not_failure(tmp_path):
    resp = _docx(tmp_path / "r.docx", [
        "**[Revision: S]** The optimum was found in an objective function evaluated by "
        "ordinary differential equation (ODE) integration."])
    ok = _docx(tmp_path / "ok.docx", [
        "The optimum was found in an objective function evaluated by ODE integration."])
    bad = _docx(tmp_path / "bad.docx", [
        "The optimum was found in an objective function evaluated by Monte Carlo sampling."])
    assert R.run(resp, [ok], R.DEFAULT_MARKER, 25)[0]["status"] == "FULL_RELAXED"
    assert R.run(resp, [bad], R.DEFAULT_MARKER, 25)[0]["status"] in ("PARTIAL", "MISSING")


def test_cli_exit_codes_and_json(tmp_path):
    resp = _docx(tmp_path / "resp.docx", [
        "**[Revision: A]** We added a control experiment with glucose at 30 mM."])
    good = _docx(tmp_path / "good.docx", ["We added a control experiment with glucose at 30 mM."])
    bad = _docx(tmp_path / "bad.docx", ["Nothing relevant here."])
    out = tmp_path / "o.json"
    rg = _run(resp, good, "--json", out)
    assert rg.returncode == 0 and "RESULT: PASS" in rg.stdout
    assert json.loads(out.read_text(encoding="utf-8"))["blocks"][0]["status"] == "FULL"
    rb = _run(resp, bad)
    assert rb.returncode == 1 and "RESULT: FAIL" in rb.stdout
    assert _run(resp, tmp_path / "gone.docx").returncode == 2


def test_builtin_self_test_passes():
    assert _run("--self-test").returncode == 0
