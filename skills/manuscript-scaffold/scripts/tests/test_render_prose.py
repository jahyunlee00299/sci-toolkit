"""`--prose` path: placing gated paragraphs, with the gate itself out of scope.

The gate (dictate_gate) belongs to manuscript-pipeline. These tests cover what this skill
owns: placing drafted paragraphs, keeping holes as red literal tokens, numbering drafted
subsection headings, the DRAFT banner, the scaffold style, the read-back, and the refusal of
a run that was never gated. They are skipped when the sibling skill or python-docx is absent.
"""
import json
import os
import sys

import pytest

docx = pytest.importorskip("docx", reason="python-docx is not installed")

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
PIPELINE = os.path.normpath(os.path.join(SCRIPTS, "..", "..", "manuscript-pipeline", "scripts"))
if not os.path.isfile(os.path.join(PIPELINE, "dictate_gate.py")):
    pytest.skip("manuscript-pipeline/scripts/dictate_gate.py not found beside this skill",
                allow_module_level=True)

import prose_source as ps  # noqa: E402
import render_docx as rd  # noqa: E402

HOLE = "[[HOLE:num:N01|residual activity at 2 h; stated value not found in the data file]]"


def prose():
    sections = {
        "introduction": ps.Paras(["Malate dehydrogenase (MDH) interconverts malate and "
                                  "oxaloacetate."]),
        "materials_and_methods": ps.Paras(
            ["Assays were run in E. coli lysate at 30 C.",
             "Glucose was used as the carbon source."],
            headings=["Assay conditions", "Growth"]),
        "results_and_discussion": ps.Paras(
            [f"Residual activity was 61% after 48 h (Fig. 1). At 2 h it was {HOLE}."]),
    }
    return ps.Prose(sections, ps.canonical_holes(
        p for s in sections.values() for p in s), 4)


def build(tmp_path):
    inv = {"n_files": 0, "by_role": {}, "role_counts": {}, "missing": []}
    pr = prose()
    doc, _, _ = rd.build_docx(inv, "research", "MDH assay", None, pr)
    out = str(tmp_path / "draft.docx")
    doc.save(out)
    return out, pr


def test_prose_is_placed_and_holes_read_back(tmp_path):
    out, pr = build(tmp_path)
    problems, lines = rd.read_back(out, pr)
    assert problems == []
    body = "\n".join(lines)
    assert "Malate dehydrogenase (MDH) interconverts" in body
    assert HOLE in body


def test_hole_is_one_red_bold_run(tmp_path):
    out, _ = build(tmp_path)
    d = docx.Document(out)
    para = next(p for p in d.paragraphs if p.text.startswith("Residual activity was"))
    holes = [r for r in para.runs if r.text.startswith("[[HOLE:")]
    assert len(holes) == 1 and holes[0].font.bold and holes[0].font.color.rgb == rd.TODO_COLOR
    plain = [r for r in para.runs if not r.text.startswith("[[HOLE:")]
    assert all(r.font.color.rgb is None for r in plain)


def test_experimental_subsection_headings_are_numbered(tmp_path):
    out, _ = build(tmp_path)
    d = docx.Document(out)
    heads = {p.text: p.style.name for p in d.paragraphs}
    assert heads["2.1 Assay conditions"] == "Heading 2"
    assert heads["2.2 Growth"] == "Heading 2"


def test_banner_and_scaffold_style(tmp_path):
    out, _ = build(tmp_path)
    d = docx.Document(out)
    first = d.paragraphs[0]
    assert first.text.startswith("DRAFT. Not for submission. 1 open hole(s)")
    assert "[[HOLE" not in first.text
    scaffold = ps.scaffold_style()
    drafted = next(p for p in d.paragraphs if p.text.startswith("Malate dehydrogenase"))
    assert first.style.name == scaffold and drafted.style.name != scaffold


def test_undrafted_section_keeps_its_slots(tmp_path):
    out, _ = build(tmp_path)
    t = [p.text for p in docx.Document(out).paragraphs]
    i = t.index("4. Conclusions")
    assert t[i + 1].startswith("[TO WRITE]")


def test_unknown_section_slug_is_refused():
    pr = ps.Prose({"introduction": ps.Paras(["x."]), "weird_slug": ps.Paras(["y."])}, {}, 2)
    with pytest.raises(ps.Refused) as e:
        rd.build_docx({"by_role": {}}, "research", "t", None, pr)
    assert e.value.rc == 2 and "weird_slug" in e.value.lines[0]


def test_run_without_gate_record_is_refused_and_nothing_written(tmp_path, capsys):
    run = tmp_path / "run"
    (run / "sections" / "introduction").mkdir(parents=True)
    (run / "sections" / "introduction" / "p01.md").write_text("Text.\n", encoding="utf-8")
    (run / "ledger.json").write_text(json.dumps({"items": []}), encoding="utf-8")
    rc = rd.main(["--prose", str(run)])
    assert rc in (1, 2)
    assert "REFUSED" in capsys.readouterr().out
    assert not [f for f in os.listdir(run) if f.endswith((".docx", ".md"))]


def test_side_path_is_never_named_draft():
    p = rd.side_path(os.path.join("run", "draft_v003.docx"), "highlights")
    assert os.path.basename(p) == "highlights_v003.md"
