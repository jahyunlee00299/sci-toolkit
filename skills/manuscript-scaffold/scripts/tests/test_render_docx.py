"""Submission-format Word output: page, typography, captions, structure, no fabrication."""
import os
import sys
import zipfile

import pytest

docx = pytest.importorskip("docx", reason="python-docx is not installed")
from docx.shared import Pt  # noqa: E402

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)

import render_docx as rd  # noqa: E402


def inventory(figs=(1, 2, 3)):
    return {"n_files": len(figs), "role_counts": {"figure": len(figs)},
            "by_role": {"figure": [{"path": f"/p/Fig{n}_mdh_assay.png",
                                    "name": f"Fig{n}_mdh_assay.png"} for n in figs]},
            "missing": []}


def build(tmp_path, ptype="research", title="Malate dehydrogenase assay", figs=(1, 2, 3)):
    out = str(tmp_path / "draft.docx")
    rc = rd.main(["--inventory", write_inv(tmp_path, figs), "--out", out,
                  "--type", ptype, "--title", title])
    assert rc == 0
    return out, docx.Document(out)


def write_inv(tmp_path, figs):
    import json
    p = tmp_path / "inv.json"
    p.write_text(json.dumps(inventory(figs)), encoding="utf-8")
    return str(p)


def texts(d):
    return [p.text for p in d.paragraphs]


def test_page_setup(tmp_path):
    _, d = build(tmp_path)
    s = d.sections[0]
    assert abs(s.page_width.cm - 21.0) < 0.02 and abs(s.page_height.cm - 29.7) < 0.02
    assert abs(s.top_margin.cm - 3.0) < 0.02 and abs(s.left_margin.cm - 2.54) < 0.02


def test_body_typography(tmp_path):
    _, d = build(tmp_path)
    n = d.styles["Normal"]
    assert n.font.name == "Arial" and n.font.size == Pt(12)
    assert abs(n.paragraph_format.line_spacing - 2.0) < 0.01
    assert d.styles["Heading 1"].font.size == Pt(14)
    assert d.styles["Heading 2"].font.size == Pt(12)


def test_east_asian_font_written(tmp_path):
    out, _ = build(tmp_path)
    with zipfile.ZipFile(out) as z:
        xml = z.read("word/document.xml").decode("utf-8")
        styles = z.read("word/styles.xml").decode("utf-8")
    assert 'w:eastAsia="Arial"' in xml and 'w:eastAsia="Arial"' in styles


def test_caption_label_bold_rest_plain(tmp_path):
    _, d = build(tmp_path)
    caps = [p for p in d.paragraphs if p.text.startswith("Fig. ")]
    assert caps
    for p in caps:
        assert p.runs[0].font.bold and not p.runs[1].font.bold


def test_caption_number_follows_the_figure_not_the_index(tmp_path):
    _, d = build(tmp_path, figs=(2, 5))
    labels_ = [p.text.split(" ", 2)[1] for p in d.paragraphs
               if p.text.startswith("Fig. ") and "X." not in p.text.split(" ", 2)[1]]
    assert labels_ == ["2.", "5."]


def test_author_block_is_placeholder(tmp_path):
    _, d = build(tmp_path)
    body = "\n".join(texts(d))
    assert "A. Author" in body and "Corresponding author" in body
    assert "Example University" in body
    sup = [r.text for p in d.paragraphs[:8] for r in p.runs if r._element.rPr is not None
           and r._element.rPr.find(
               "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}vertAlign")
           is not None]
    assert "†" in sup and "*" in sup


def test_structure_merged_results_and_analytical_last(tmp_path):
    _, d = build(tmp_path)
    heads = [p.text for p in d.paragraphs if p.style.name.startswith("Heading")]
    assert "3. Results and discussion" in heads
    assert not any(h.strip().lower() in ("discussion", "4. discussion") for h in heads)
    i = heads.index("2. Experimental section")
    subs = [h for h in heads[i + 1:] if h[:3] in {f"2.{k}" for k in range(1, 10)}]
    assert subs[-1].endswith("Analytical methods")
    assert heads.index("References") > heads.index("4. Conclusions")


def test_caption_templates_after_references(tmp_path):
    _, d = build(tmp_path)
    t = texts(d)
    assert t.index("Figure, table, and scheme captions") > t.index("References")
    for lead in ("Fig. X.", "Table X.", "Scheme X."):
        assert any(x.startswith(lead) for x in t)


def test_no_fabricated_prose(tmp_path):
    _, d = build(tmp_path)
    for t in texts(d):
        if t.strip() and not t.startswith(("[TO WRITE]", "[PLACEHOLDER]")):
            # every other line is a heading, a marker, guidance or a fixed label
            assert "we found" not in t.lower() and "significantly" not in t.lower()
    assert sum(t.startswith("[TO WRITE]") for t in texts(d)) >= 10


def test_container_integrity(tmp_path):
    out, _ = build(tmp_path)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        names = set(z.namelist())
    assert {"[Content_Types].xml", "word/document.xml", "word/styles.xml",
            "_rels/.rels"} <= names
    assert rd._preflight(out)[0] == "PASS"


def test_refuses_overwrite(tmp_path):
    out, _ = build(tmp_path)
    before = open(out, "rb").read()
    with pytest.raises(SystemExit) as e:
        rd.main(["--inventory", write_inv(tmp_path, (1,)), "--out", out])
    assert e.value.code == 2 and open(out, "rb").read() == before


def test_review_type(tmp_path):
    _, d = build(tmp_path, ptype="review")
    heads = [p.text for p in d.paragraphs if p.style.name.startswith("Heading")]
    assert not any("Experimental" in h for h in heads)
    assert any("Outlook" in h for h in heads)


def test_empty_material(tmp_path):
    _, d = build(tmp_path, figs=())
    assert any("No result units detected" in t for t in texts(d))
