"""docx_text.py: the single .docx reader (no markup leaks, formatting views, tracked changes)."""
import sys
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import docx_text as dt  # noqa: E402

NS = ("xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main' "
      "xmlns:m='http://schemas.openxmlformats.org/officeDocument/2006/math'")
SUP = '<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>'
SUB = '<w:rPr><w:vertAlign w:val="subscript"/></w:rPr>'


def _docx(tmp_path, body, name="t.docx"):
    p = tmp_path / name
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml",
                   f"<?xml version='1.0'?><w:document {NS}><w:body>{body}</w:body></w:document>")
    return str(p)


def _p(text, rpr="", style=""):
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{ppr}<w:r>{rpr}<w:t xml:space='preserve'>{text}</w:t></w:r></w:p>"


def test_table_markup_does_not_leak_into_text(tmp_path):
    body = ("<w:tbl><w:tblPr><w:tblW w:w='5000' w:type='pct'/></w:tblPr><w:tr><w:tc>"
            "<w:tcPr><w:top w:val='single' w:sz='4'/></w:tcPr>"
            "<w:p><w:r><w:t>Cell text</w:t></w:r></w:p></w:tc></w:tr></w:tbl>" + _p("Body text"))
    out = dt.paragraphs(_docx(tmp_path, body))
    assert out == ["Cell text", "Body text"]
    assert not any("<" in t or "w:" in t for t in out)


def test_tab_and_other_w_t_prefixed_tags_do_not_leak_markup(tmp_path):
    # <w:tab/> starts with "<w:t": a loose "<w:t[^>]*>" matcher swallows it and the text after it
    body = ("<w:p><w:r><w:t>left</w:t></w:r><w:r><w:tab/><w:t>right</w:t></w:r>"
            "<w:r><w:tab/><w:t>end</w:t></w:r></w:p>")
    out = dt.paragraphs(_docx(tmp_path, body))
    assert out == ["leftrightend"]
    assert [t for t, _ in dt.runs(_docx(tmp_path, body, "r.docx"))[0][1]] == ["left", "right", "end"]


def test_superscript_citation_is_kept_literally_and_droppable(tmp_path):
    body = ("<w:p><w:r><w:t>Yield was 70.0%</w:t></w:r>"
            f"<w:r>{SUP}<w:t> 4-6</w:t></w:r><w:r><w:t>.</w:t></w:r></w:p>")
    path = _docx(tmp_path, body)
    assert dt.paragraphs(path) == ["Yield was 70.0% 4-6."]
    assert dt.paragraphs(path, drop_superscript=True) == ["Yield was 70.0%."]


def test_runs_expose_sub_and_superscript_formatting(tmp_path):
    body = ("<w:p><w:r><w:t>NAD</w:t></w:r>"
            f"<w:r>{SUP}<w:t>+</w:t></w:r><w:r><w:t> and H</w:t></w:r>"
            f"<w:r>{SUB}<w:t>2</w:t></w:r><w:r><w:rPr><w:i/></w:rPr><w:t>E. coli</w:t></w:r></w:p>")
    (idx, rs), = dt.runs(_docx(tmp_path, body))
    assert idx == 1
    assert [t for t, _ in rs] == ["NAD", "+", " and H", "2", "E. coli"]
    flags = [(dt.is_superscript(x), dt.is_subscript(x), dt.is_italic(x)) for _, x in rs]
    assert flags == [(False,) * 3, (True, False, False), (False,) * 3,
                     (False, True, False), (False, False, True)]


def test_tracked_changes_resolve_to_post_accept_view(tmp_path):
    body = ("<w:p><w:r><w:t>kept </w:t></w:r>"
            "<w:del w:id='1'><w:r><w:delText>gone</w:delText><w:t>REMOVED</w:t></w:r></w:del>"
            "<w:ins w:id='2'><w:r><w:t>added</w:t></w:r></w:ins></w:p>")
    path = _docx(tmp_path, body)
    assert dt.paragraphs(path) == ["kept added"]
    assert "REMOVED" in dt.paragraphs(path, accept_revisions=False)[0]


def test_entities_are_unescaped_ampersand_last(tmp_path):
    out = dt.paragraphs(_docx(tmp_path, _p("Km &amp;lt; 5 &amp; kcat &lt; 2")))
    assert out == ["Km &lt; 5 & kcat < 2"]


def test_inline_equation_gets_token_and_empty_paragraphs_drop(tmp_path):
    eq = "<m:oMath><m:r><m:t>kcat</m:t></m:r></m:oMath>"
    body = ("<w:p><w:r><w:t>To calculate the </w:t></w:r>" + eq +
            "<w:r><w:t>, we fit.</w:t></w:r></w:p>" + _p("   "))
    path = _docx(tmp_path, body)
    assert dt.paragraphs(path) == ["To calculate the " + dt.EQ_TOKEN + ", we fit."]
    assert dt.paragraphs(path, mark_equations=False) == ["To calculate the , we fit."]
    assert len(dt.paragraphs(path, keep_empty=True)) == 2


def test_body_items_report_table_membership_and_heading_depth(tmp_path):
    body = (_p("Results", style="Heading2") + _p("Prose here.") +
            "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>" +
            _p("After table."))
    items = dt.body_items(_docx(tmp_path, body))
    assert [(i["text"], i["in_table"], i["heading_depth"]) for i in items] == [
        ("Results", False, 2), ("Prose here.", False, 0), ("cell", True, 0), ("After table.", False, 0)]


def test_self_test_passes_as_a_script():
    import subprocess
    r = subprocess.run([sys.executable, str(SCRIPTS / "docx_text.py"), "--self-test"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr
