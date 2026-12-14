"""SI citation plan/apply on a synthetic SI and a throwaway sqlite library (no EndNote needed)."""
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
pytest.importorskip("yaml")
pytest.importorskip("lxml", reason="en_fields (endnote-citation-injection) needs lxml")
import jr_common as jc  # noqa: E402
import si_apply as sa  # noqa: E402
import si_citations as sc  # noqa: E402
from jr_fixtures import doc_xml, en_field, para, run, write_docx  # noqa: E402

HEAD = "S6. Supplementary References"
REFS = [
    "Author, A., Author, B., 2020. Malate dehydrogenase kinetics in E. coli. Biochem. J. 12, 1-9. https://doi.org/10.1000/mdh.1",
    "Writer, C., 2018. Lactate dehydrogenase assays. Anal. Biochem. 40, 5-8. https://doi.org/10.1000/ldh.2",
]


def yes(*_):
    return True


def lib_db(tmp_path) -> Path:
    p = tmp_path / "lib.eni"
    con = sqlite3.connect(p)
    con.execute("create table refs (id integer, reference_type integer, author text, year text, title text,"
                " secondary_title text, electronic_resource_number text, trash_state integer, pages text)")
    con.executemany("insert into refs values (?,?,?,?,?,?,?,0,'')", [
        (11, 0, "Author, A.\rAuthor, B.", "2020", "Malate dehydrogenase kinetics in E. coli", "Biochem. J.", "10.1000/mdh.1"),
        (12, 0, "Writer, C.", "2018", "Lactate dehydrogenase assays", "Anal. Biochem.", "10.1000/ldh.2")])
    con.commit()
    con.close()
    return p


def si_doc(tmp_path) -> Path:
    body = (para("Supplementary Information") + para(HEAD)
            + para("Km was 3.5 mM (Author and Author, 2020).")
            + para("Writer et al. (2018) used a plate reader; also Writer et al., 2018 in the table.")
            + para(HEAD) + "".join(para(r) for r in REFS))
    return write_docx(tmp_path / "si.docx", doc_xml(body))


def test_parse_occurrences_forms():
    occs, unclassified = sc.parse_occurrences(
        "Seen (Author et al., 2002; Writer and Reader, 2019a), Author et al. (2011) and Author et al., 2018.", yes)
    forms = [o["form"] for o in occs]
    assert forms == ["parenthetical", "narrative", "bare"]
    assert [k["year"] for k in occs[0]["keys"]] == ["2002", "2019a"]
    assert not unclassified


def test_year_without_author_is_unclassified_not_dropped():
    occs, unclassified = sc.parse_occurrences("Measured in (2011) at 30 C.", yes)
    assert not occs and unclassified


def test_parse_reference_personal_and_corporate():
    e = sc.parse_reference(REFS[0])
    assert e["year"] == "2020" and e["doi"] == "10.1000/mdh.1" and e["personal"]
    c = sc.parse_reference("International Agency, 2022. Annual report. https://example.org/r")
    assert not c["personal"] and c["url"]


def test_link_key_exact_and_missing():
    entries = [sc.parse_reference(r) for r in REFS]
    assert sc.link_key("Writer", "2018", entries)[1] == "exact"
    assert sc.link_key("Nobody", "2018", entries)[0] == []


def test_visible_after_inserts_marker():
    occ = dict(rep=[4, 10], marker="{Writer, 2018 #12}", rep_lead=False)
    assert sc.paragraph_units and sa.visible_after("See (2018) now", [occ]) == "See {Writer, 2018 #12} now"


def test_host_paragraph_drops_page_break_settings():
    frag = '<w:p><w:pPr><w:pStyle w:val="H"/><w:pageBreakBefore/><w:keepNext/></w:pPr><w:r><w:t>x</w:t></w:r></w:p>'
    out = sa.host_paragraph(frag)
    assert "pageBreakBefore" not in out and "keepNext" not in out and "pStyle" in out and "<w:t>" not in out


def test_plan_resolves_and_apply_writes_markers(tmp_path):
    si = si_doc(tmp_path)
    plan = sc.build_plan(si, sc.load_library(lib_db(tmp_path)))
    s = plan["summary"]
    assert s["list_entries"] == 2 and s["MATCHED_DOI"] == 2 and s["NEEDS_INSERT"] == 0
    out = tmp_path / "marked.docx"
    assert sa.apply_plan(si, plan, out) == 0
    text = "\n".join(t for _, t in jc.body_texts(jc.read_member(out)))
    assert "{Author, 2020 #11}" in text and "Writer et al. {Writer, 2018 #12}" in text
    assert "https://doi.org/10.1000/ldh.2" not in text            # typed list removed
    assert jc.read_member(si) != jc.read_member(out)


def test_missing_record_is_needs_insert_and_blocks_apply(tmp_path):
    db = lib_db(tmp_path)
    con = sqlite3.connect(db)
    con.execute("delete from refs where id = 12")
    con.commit()
    con.close()
    si = si_doc(tmp_path)
    plan = sc.build_plan(si, sc.load_library(db))
    assert plan["summary"]["NEEDS_INSERT"] == 1 and sc.exit_code(plan) == 1
    assert sa.apply_plan(si, plan, tmp_path / "o.docx") == 1
    assert not (tmp_path / "o.docx").exists()


def test_premarked_si_is_planned_without_body_edits(tmp_path):
    body = (para(HEAD) + f"<w:p>{run('Km 3.5 mM ')}{run('{Author, 2020 #11}')}</w:p>" + para(HEAD)
            + "".join(para(r) for r in REFS))
    si = write_docx(tmp_path / "pre.docx", doc_xml(body))
    plan = sc.build_plan(si, sc.load_library(lib_db(tmp_path)))
    assert plan["mode"] == "premarked" and plan["occurrences"] == [] and plan["premarked_records"] == [11]


def test_invariant_with_plan_accepts_rendered_si(tmp_path):
    si = si_doc(tmp_path)
    plan = sc.build_plan(si, sc.load_library(lib_db(tmp_path)))
    pj = tmp_path / "plan.json"
    pj.write_text(json.dumps(plan), encoding="utf-8")

    def cited(rec, shown):
        return en_field([rec], result=shown)

    body = (para("Supplementary Information") + para(HEAD)
            + f"<w:p>{run('Km was 3.5 mM ')}{cited(11, '[1]')}{run('.')}</w:p>"
            + f"<w:p>{run('Writer et al. ')}{cited(12, '[2]')}{run(' used a plate reader; also Writer et al. ')}"
              f"{cited(12, '[2]')}{run(' in the table.')}</w:p>"
            + para(HEAD) + para("[1] A. Author, B. Author, rendered entry") + para("[2] C. Writer, rendered entry"))
    cv = write_docx(tmp_path / "cv.docx", doc_xml(body))
    r = subprocess.run([sys.executable, str(SCRIPTS / "invariant_diff.py"), str(si), str(cv), "--from", "bite",
                        "--to", "cej", "--plan", str(pj)], capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert "PASS bibliography" in r.stdout and "PASS citations" in r.stdout, r.stdout
