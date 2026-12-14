"""pipeline_si: the SI conversion driver. Steps 00-02 run for real on synthetic files; the Word/EndNote step is skipped."""
import json
import sqlite3
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
ENCI = HERE.parents[2] / "endnote-citation-injection"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ENCI))
pytest.importorskip("yaml")
pytest.importorskip("lxml", reason="si_citations/en_fields need lxml")
import ens_style as es  # noqa: E402
import jr_common as jc  # noqa: E402
import pipeline_si as ps  # noqa: E402
from jr_fixtures import STYLES, doc_xml, para, run as wrun, settings_xml, write_docx  # noqa: E402

HEAD = "S6. Supplementary References"
REFS = [
    "Author, A., Author, B., 2020. Malate dehydrogenase kinetics in E. coli. Biochem. J. 12, 1-9. https://doi.org/10.1000/mdh.1",
    "Writer, C., 2018. Glucose oxidase assays. Anal. Biochem. 40, 5-8. https://doi.org/10.1000/glc.2",
]


def library(tmp_path, with_second=True) -> Path:
    p = tmp_path / "sdb.eni"
    con = sqlite3.connect(p)
    con.execute("create table refs (id integer, reference_type integer, author text, year text, title text,"
                " secondary_title text, electronic_resource_number text, trash_state integer, pages text)")
    rows = [(11, 0, "Author, A.\rAuthor, B.", "2020", "Malate dehydrogenase kinetics in E. coli", "Biochem. J.", "10.1000/mdh.1"),
            (12, 0, "Writer, C.", "2018", "Glucose oxidase assays", "Anal. Biochem.", "10.1000/glc.2")]
    con.executemany("insert into refs values (?,?,?,?,?,?,?,0,'')", rows if with_second else rows[:1])
    con.commit()
    con.close()
    return p


def si_docx(tmp_path) -> Path:
    body = (para(HEAD) + para("Km was 3.5 mM (Author and Author, 2020).") + para("Glucose was assayed (Writer, 2018).")
            + para(HEAD) + "".join(para(r) for r in REFS))
    return write_docx(tmp_path / "si.docx", doc_xml(body), settings=settings_xml("Some Style"), styles=STYLES)


def ref_docx(tmp_path) -> Path:
    return write_docx(tmp_path / "ref.docx", doc_xml(para("main")), settings=settings_xml("Chemical Engineering Journal"), styles=STYLES)


def style_dir(tmp_path, name="Chemical Engineering Journal") -> Path:
    d = tmp_path / "styles"
    d.mkdir()
    about = es.Node(0x1001, es.CONTAINER, children=[es.Node(0x1010, es.STRING, name)])
    es.save(es.Node(-1, es.CONTAINER, value=es.MAGIC,
                    children=[es.Node(0x1000, es.CONTAINER, children=[about])]), d / "CEJ.ens")
    return d


def drive(monkeypatch, tmp_path, *extra, si=None, library_path=None):
    wd = tmp_path / "work"
    argv = ["pipeline_si.py", str(si or si_docx(tmp_path)), "--from", "bite", "--to", "cej", "--workdir", str(wd),
            "--ref-docx", str(ref_docx(tmp_path)), "--library", str(library_path or library(tmp_path)), *extra]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as e:
        ps.main()
    return e.value.code, wd


def test_run_reports_exit_code_and_flags_failure(tmp_path, capsys):
    ok = tmp_path / "ok.py"
    ok.write_text("print('fine')\n", encoding="utf-8")
    bad = tmp_path / "bad.py"
    bad.write_text("import sys\nprint('nope')\nsys.exit(3)\n", encoding="utf-8")
    assert ps.run("good step", [str(ok)]) == 0
    assert "fine" in capsys.readouterr().out
    assert ps.run("bad step", [str(bad)]) == 3
    assert "!!! bad step exited 3" in capsys.readouterr().out
    assert ps.run("tolerated", [str(bad)], ok=(0, 3)) == 3
    assert "!!!" not in capsys.readouterr().out


def test_missing_input_is_exit_2(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sys, "argv", ["pipeline_si.py", str(tmp_path / "nope.docx"), "--from", "bite", "--to", "cej",
                                       "--workdir", str(tmp_path / "w"), "--ref-docx", str(tmp_path / "nope2.docx")])
    with pytest.raises(SystemExit) as e:
        ps.main()
    assert e.value.code == 2 and "not found" in capsys.readouterr().out


def test_stops_when_a_cited_record_is_not_in_the_library(monkeypatch, tmp_path, capsys):
    code, wd = drive(monkeypatch, tmp_path, "--no-cwyw", library_path=library(tmp_path, with_second=False))
    out = capsys.readouterr().out
    assert code == 1 and "STOP: some citation has no resolved record" in out
    plan = json.loads((wd / "00_si_plan.json").read_text(encoding="utf-8"))
    assert plan["summary"]["NEEDS_INSERT"] == 1
    assert not (wd / "01_si_marked.docx").exists()                 # nothing was applied


def test_converts_through_style_step_and_invariant_flags_missing_bibliography(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("ENDNOTE_STYLES", str(style_dir(tmp_path)))
    si = si_docx(tmp_path)
    code, wd = drive(monkeypatch, tmp_path, "--no-cwyw", si=si)
    out = capsys.readouterr().out
    assert "### 00 plan" in out and "### 01 apply markers" in out and "### 02 EndNote style" in out
    marked = "\n".join(t for _, t in jc.body_texts(jc.read_member(wd / "01_si_marked.docx")))
    assert "{Author, 2020 #11}" in marked and "{Writer, 2018 #12}" in marked
    assert "https://doi.org/10.1000/glc.2" not in marked           # typed list removed
    assert (wd / "02_si_style.docx").exists() and not (wd / "03_si_cwyw.docx").exists()
    assert "<Style>CEJ</Style>" in jc.read_member(wd / "02_si_style.docx", "word/settings.xml").replace("&lt;", "<").replace("&gt;", ">")
    # without the CWYW step no numbered list exists yet, so the invariant must say so rather than pass
    assert "PASS content" in out and "PASS citations: 2 record citations" in out
    assert "FAIL bibliography: 0 numbered entries" in out
    assert code == 1 and "invariant=FAIL" in out


def test_style_step_refusal_stops_the_pipeline(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("ENDNOTE_STYLES", str(style_dir(tmp_path, name="Some Other Journal")))
    code, wd = drive(monkeypatch, tmp_path, "--no-cwyw")
    out = capsys.readouterr().out
    assert code == 1 and "does not name" in out
    assert (wd / "01_si_marked.docx").exists() and not (wd / "02_si_style.docx").exists()
    assert "final:" not in out


def test_cwyw_step_needs_word_so_it_is_not_run_here():
    pytest.skip("03 CWYW update drives Word + EndNote 2025 on Windows; only the steps around it are tested")
