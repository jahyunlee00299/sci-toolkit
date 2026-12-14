"""measure_format: read the real Word formatting of a docx (page setup, fonts, headings, captions)."""
import os
import sys

import pytest

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)

docx = pytest.importorskip("docx")
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.shared import Cm, Pt  # noqa: E402

import measure_format as mf  # noqa: E402


def build(path):
    d = docx.Document()
    sec = d.sections[0]
    sec.top_margin, sec.bottom_margin = Cm(2.5), Cm(2.5)
    sec.left_margin, sec.right_margin = Cm(3), Cm(3)
    normal = d.styles["Normal"]
    normal.font.name, normal.font.size = "Arial", Pt(11)
    normal.paragraph_format.line_spacing = 2.0
    h = d.add_heading("Malate dehydrogenase activity in E. coli", level=1)
    h.runs[0].font.name, h.runs[0].font.size, h.runs[0].font.bold = "Arial", Pt(14), True
    p = d.add_paragraph()
    r = p.add_run("Glucose was the sole carbon source.")
    r.font.name, r.font.size = "Arial", Pt(11)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    cap = d.add_paragraph()
    c = cap.add_run("Figure 1. Specific activity of malate dehydrogenase (A. Author).")
    c.font.bold, c.font.name, c.font.size = True, "Arial", Pt(10)
    d.add_paragraph("")                                      # blank paragraphs are not counted
    d.add_table(rows=1, cols=2)
    d.save(str(path))
    return str(path)


def test_measure_reports_page_fonts_headings_and_captions(tmp_path):
    out = mf.measure(build(tmp_path / "m.docx"))
    assert out["file"] == "m.docx"
    assert out["page"]["top"] == 2.5 and out["page"]["left"] == 3.0 and out["page"]["right"] == 3.0
    assert out["normal_font"] == "Arial" and out["normal_size"] == 11.0 and out["normal_line_spacing"] == 2.0
    assert out["fonts"][0] == ("Arial", 3) and (14.0, 1) in out["sizes"]
    assert out["headings"]["Heading 1"]["size"] == 14.0 and out["headings"]["Heading 1"]["bold"] is True
    assert out["headings"]["Heading 1"]["text"].startswith("Malate dehydrogenase")
    cap = out["captions"][0]
    assert cap["text"].startswith("Figure 1.") and cap["first_run_bold"] is True and cap["size"] == 10.0
    assert out["n_tables"] == 1
    assert dict(out["styles"]).get("Heading 1") == 1 and sum(n for _, n in out["styles"]) == 3
    assert out["line_spacing"] == [] and "JUSTIFY" in out["align"][0][0]


def test_a_document_without_headings_or_captions_reports_none(tmp_path):
    d = docx.Document()
    d.add_paragraph("E. coli grew on glucose.")
    p = tmp_path / "plain.docx"
    d.save(str(p))
    out = mf.measure(str(p))
    assert out["headings"] == {} and out["captions"] == [] and out["n_tables"] == 0


def test_main_prints_a_report_and_flags_an_unreadable_file(tmp_path, monkeypatch, capsys):
    bad = tmp_path / "broken.docx"
    bad.write_bytes(b"not a zip")
    monkeypatch.setattr(sys, "argv", ["measure_format.py", build(tmp_path / "ok.docx"), str(bad)])
    mf.main()
    out = capsys.readouterr().out
    assert "page 21.59x27.94 cm  margins T2.5 B2.5 L3.0 R3.0" in out or "margins T2.5 B2.5 L3.0 R3.0" in out
    assert "Normal: Arial 11.0pt  line_spacing=2.0" in out and "tables      : 1" in out
    assert "Heading 1" in out and "Figure 1." in out
    assert "!! broken.docx:" in out
