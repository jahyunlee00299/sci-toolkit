"""jr_common, structure_edit, field_repair, invariant_diff, compliance_check on synthetic docx."""
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
pytest.importorskip("yaml")
pytest.importorskip("lxml", reason="en_fields (endnote-citation-injection) needs lxml")
import compliance_check as cc  # noqa: E402
import field_repair as fr  # noqa: E402
import jr_common as jc  # noqa: E402
import structure_edit as se  # noqa: E402
from jr_fixtures import broken_field, doc_xml, en_field, manuscript, para, run, write_docx  # noqa: E402

BITE_ORDER = ["CRediT authorship contribution statement", "Declaration of competing interest",
              "Acknowledgements", "Data availability"]
CEJ_ORDER = ["CRediT authorship contribution statement", "Declaration of competing interest",
             "Data availability", "Acknowledgements"]
BITE_LINE = "To be submitted to Bioresource Technology"
CEJ_LINE = "Submitted to Chemical Engineering Journal"


def test_body_spans_keep_nested_paragraph_inside_table():
    tbl = "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    d = doc_xml(para("a"), tbl, para("b"))
    assert [s.kind for s in jc.body_spans(d)][:3] == ["w:p", "w:tbl", "w:p"]


def test_body_spans_rejects_unbalanced():
    with pytest.raises(ValueError):
        jc.body_spans("<w:document><w:body><w:p><w:r></w:r></w:body></w:document>")


@pytest.mark.parametrize("a,b", [
    ("Km was 3 mM (A. Author et al., 2020).", "Km was 3 mM [4]."),
    ("Km was 3 mM {Author, 2020 #12}.", "Km was 3 mM [4]."),
    ("As shown by Author et al. (2011), Km was 3 mM.", "As shown by Author et al. [7], Km was 3 mM."),
])
def test_mask_makes_citation_styles_equal(a, b):
    assert jc.mask_citations(a) == jc.mask_citations(b)


def test_mask_keeps_numbers_outside_citations():
    assert "3.5" in jc.mask_citations("Km 3.5 mM (Author et al., 2020).")


def test_canon_heading_maps_american_spelling():
    assert jc.canon_heading("acknowledgments") == "acknowledgements"


def test_census_reads_fields_and_markers_not_rendered_result():
    p = "<w:p>" + en_field([10, 11], result="[1, 2]") + run(" and {Author, 2021 #12}") + "</w:p>"
    assert jc.citation_census(p) == [10, 11, 12]


def test_census_falls_back_to_marker_of_broken_field():
    assert jc.citation_census("<w:p>" + broken_field("{Author, 2020 #456}") + "</w:p>") == [456]


def test_cite_field_result_is_one_token():
    p = "<w:p>" + run("Seen by ") + en_field([3], result="Author et al. [3]") + run(".") + "</w:p>"
    assert "Author et al." not in jc.xml_text_cite_fields(p)
    assert jc.CIT_TOKEN in jc.xml_text_cite_fields(p)


def test_field_repair_detects_truncated_field_but_not_healthy_one():
    d = doc_xml("<w:p>" + broken_field() + "</w:p>")
    assert fr.is_broken_endnote(d, *fr.outer_fields(d)[0])[0]
    ok = doc_xml("<w:p>" + en_field([5]) + "</w:p>")
    assert not fr.is_broken_endnote(ok, *fr.outer_fields(ok)[0])[0]


def test_write_member_keeps_other_members_and_refuses_bad_calls(tmp_path):
    src = write_docx(tmp_path / "in.docx", doc_xml(para("x")), settings="<s/>")
    out = tmp_path / "out.docx"
    jc.write_member(src, out, "word/document.xml", doc_xml(para("y")).encode())
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(out) as b:
        assert a.read("word/settings.xml") == b.read("word/settings.xml")
        assert b.read("word/document.xml") != a.read("word/document.xml")
    with pytest.raises(ValueError):
        jc.write_member(src, src, "word/document.xml", b"z")
    with pytest.raises(ValueError):                       # zero-diff output is a failure
        jc.write_member(src, tmp_path / "same.docx", "word/document.xml", zipfile.ZipFile(src).read("word/document.xml"))
    with pytest.raises(KeyError):
        jc.write_member(src, tmp_path / "x.docx", "word/nope.xml", b"z")
    assert not list(tmp_path.glob("*.tmp")) and not (tmp_path / "same.docx").exists()


def test_reorder_back_matter_moves_blocks():
    d = manuscript(BITE_LINE, BITE_ORDER)
    new, msg = se.reorder_back_matter(d, BITE_ORDER, CEJ_ORDER)
    heads = [t.strip() for _, t in jc.body_texts(new) if t.strip() in CEJ_ORDER]
    assert heads == CEJ_ORDER and "=>" in msg
    assert len(new) == len(d)


def test_reorder_matches_american_spelling():
    order = [h.replace("Acknowledgements", "Acknowledgments") for h in BITE_ORDER]
    src = manuscript(BITE_LINE, BITE_ORDER).replace("Acknowledgements", "Acknowledgments")
    new, _ = se.reorder_back_matter(src, BITE_ORDER, CEJ_ORDER)
    heads = [t.strip() for _, t in jc.body_texts(new) if t.strip() in order]
    assert heads.index("Acknowledgments") > heads.index("Data availability")


def test_reorder_refuses_unknown_block():
    d = manuscript(BITE_LINE, BITE_ORDER)
    with pytest.raises(RuntimeError):
        se.reorder_back_matter(d, BITE_ORDER, CEJ_ORDER[:3])


def test_journal_line_needs_exactly_one_match():
    d = manuscript(BITE_LINE, BITE_ORDER)
    new, _ = se.replace_journal_line(d, BITE_LINE, CEJ_LINE)
    assert CEJ_LINE in jc.xml_text(new)
    with pytest.raises(RuntimeError):
        se.replace_journal_line(d, "No such line", CEJ_LINE)


def run_script(name, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / name), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8",
                          env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})


def test_structure_edit_cli_writes_new_file(tmp_path):
    src = write_docx(tmp_path / "s.docx", manuscript(BITE_LINE, BITE_ORDER))
    out = tmp_path / "o.docx"
    r = run_script("structure_edit.py", src, out, "--from", "bite", "--to", "cej", "--journal-line",
                   "--reorder-back-matter")
    assert r.returncode == 0, r.stdout + r.stderr
    assert out.exists() and out.read_bytes() != src.read_bytes()


def test_invariant_passes_style_only_change(tmp_path):
    a = write_docx(tmp_path / "a.docx", manuscript(BITE_LINE, BITE_ORDER))
    b = write_docx(tmp_path / "b.docx", manuscript(CEJ_LINE, CEJ_ORDER, cite="[1]"))
    r = run_script("invariant_diff.py", a, b, "--from", "bite", "--to", "cej", "--allow-back-matter-moves")
    assert r.returncode == 0, r.stdout
    assert "PASS numbers" in r.stdout


def test_invariant_flags_edited_number(tmp_path):
    a = write_docx(tmp_path / "a.docx", manuscript(BITE_LINE, BITE_ORDER))
    b = write_docx(tmp_path / "b.docx", manuscript(CEJ_LINE, CEJ_ORDER, number="3.6", cite="[1]"))
    r = run_script("invariant_diff.py", a, b, "--from", "bite", "--to", "cej", "--allow-back-matter-moves")
    assert r.returncode == 1 and "FAIL" in r.stdout


def test_invariant_blind_on_empty_body(tmp_path):
    a = write_docx(tmp_path / "a.docx", doc_xml())
    r = run_script("invariant_diff.py", a, a, "--from", "bite", "--to", "cej")
    assert r.returncode == 2


def _report(doc, settings=""):
    rep = cc.Report()
    cc.check_main(doc, settings, jc.load_profile("cej"), rep)
    return {r["id"]: r for r in rep.rows}


def test_compliance_c12_flags_wrong_order_and_passes_target_order():
    assert _report(manuscript(CEJ_LINE, BITE_ORDER))["C12"]["status"] == "FAIL"
    assert _report(manuscript(CEJ_LINE, CEJ_ORDER))["C12"]["status"] == "PASS"


def test_compliance_c14_flags_author_year_in_numbered_target():
    rows = _report(manuscript(CEJ_LINE, CEJ_ORDER))
    assert rows["C14"]["status"] == "FAIL"
    assert _report(manuscript(CEJ_LINE, CEJ_ORDER, cite="[1]"))["C14"]["status"] == "PASS"


def test_compliance_c14_flags_typed_narrative_form():
    d = manuscript(CEJ_LINE, CEJ_ORDER, cite="[1]").replace("Activity was stable", "Author et al. (2025) found activity stable")
    assert _report(d)["C14"]["status"] == "FAIL"


def test_compliance_c14b_flags_raised_citation_result():
    raised = ('<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>[1]</w:t></w:r>')
    d = manuscript(CEJ_LINE, CEJ_ORDER, cite="[1]").replace('<w:r><w:t xml:space="preserve">The enzyme', raised + '<w:r><w:t xml:space="preserve">The enzyme', 1)
    assert _report(d)["C14b"]["status"] == "FAIL"
    assert _report(manuscript(CEJ_LINE, CEJ_ORDER, cite="[1]"))["C14b"]["status"] == "PASS"


def test_compliance_c00_flags_tracked_changes():
    d = manuscript(CEJ_LINE, CEJ_ORDER).replace("<w:sectPr/>", '<w:ins w:id="1"><w:r><w:t>x</w:t></w:r></w:ins><w:sectPr/>')
    assert _report(d)["C00"]["status"] == "FAIL"


def test_compliance_cli_blind_on_non_docx(tmp_path):
    bad = tmp_path / "bad.docx"
    bad.write_text("not a zip", encoding="utf-8")
    assert run_script("compliance_check.py", bad, "--profile", "cej").returncode == 2
