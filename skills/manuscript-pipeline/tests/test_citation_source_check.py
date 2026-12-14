"""citation_source_check.py: does the cited source text carry what the sentence says?"""
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
import citation_source_check as csc  # noqa: E402
from _msa_docx import make_docx  # noqa: E402

GOOD_PAGE = "Lactate accumulated to 12.5 g/L within 6 h in the reactor. " * 12


def test_tokenise_unformatted_formatted_and_narrative_citations():
    _, c = csc.tokenise("Prices vary {Alpha, 2014 #12; Beta, 2022 #44} and (Gamma et al., 2015; Delta 2019) differ.")
    assert c[0]["recnums"] == [12, 44]
    assert c[1]["ay"] == [("Gamma", "2015"), ("Delta", "2019")]
    _, c = csc.tokenise("As Epsilon et al. (1996) showed.")
    assert c[0]["ay"] == [("Epsilon", "1996")]
    assert csc.tokenise("No citation here.")[1] == []


def test_sentence_split_keeps_abbreviations_and_cited_sentence_extraction():
    ss = csc.split_sentences("E. coli grew well (Fig. 2). The titer was 5.2 g/L (Smith et al. 2019). Then it fell.")
    assert len(ss) == 3 and ss[0].startswith("E. coli")
    paras = ["1. Introduction", "Cells are abundant. {Alpha, 2017 #755} They need cofactors {Beta, 2018 #875}.",
             "No cite here."]
    cs = csc.cited_sentences(paras)
    assert len(cs) == 2 and cs[0]["section"] == "1. Introduction"
    assert csc.cited_sentences(["Plain text with no citation."]) == []


def test_reference_list_is_stripped():
    body, had = csc.strip_reference_list(["Intro text.", "References", "Smith J. 2020. Title."])
    assert body == ["Intro text."] and had
    assert csc.strip_reference_list(["Only text."]) == (["Only text."], False)


def test_sentence_numbers_skip_years_figure_numbers_and_chemical_labels():
    vals = [n["value"] for n in csc.sentence_numbers(
        "Yield rose to 70.0 % in 2019, from 1,200 mg/L at 1.5 pH (Fig. 3).")]
    assert "70.0" in vals and "1200" in vals and "2019" not in vals and "3" not in vals
    assert csc.sentence_numbers("Glc-6P was converted to Fru-1P.") == []
    assert csc.norm_number("0,5") == "0.5" and csc.norm_number("1,000") == "1000"


def test_check_pair_clean_sentence_has_no_flags_and_finds_passage():
    r = csc.check_pair("Lactate accumulated to 12.5 g/L within the reactor.", csc.Source([GOOD_PAGE]))
    assert r["flags"] == [] and r["passage"]["page"] == 1


def test_check_pair_flags_missing_number_keyword_scope_and_hedge():
    page = ("We assume a rate constant of 500 h-1 for illustration. Glucose was consumed in 24 h. "
            "Lactate was produced by E. coli at 30 C. " * 8)
    r = csc.check_pair("Reported coefficients range from 500 h-1 and ethanol was formed by "
                       "Bacillus subtilis at 80 mM.", csc.Source([page]), ("ethanol",))
    assert {"NUMBER_NOT_IN_SOURCE", "KEYWORD_ZERO_HITS", "SCOPE", "HEDGE_IN_SOURCE"} <= set(r["flags"])
    assert "ethanol" in r["zero_keywords"]


def test_check_pair_secondary_citation_hint():
    src = csc.Source(["The price was 4 USD per kg according to earlier reports [23]. " * 12])
    assert "SECONDARY_HINT" in csc.check_pair("Bulk chemicals cost 4 USD per kg.", src)["flags"]


def test_own_vocabulary_is_skipped_not_flagged():
    ov = csc.own_vocabulary(["EcAdh2 was used."] * 4 + ["other text"], abbrevs=("BsMDH",))
    r = csc.check_pair("EcAdh2 and BsMDH were expressed in Escherichia coli as described.",
                       csc.Source([" escherichia coli expression was described "]), own_vocab=ov)
    assert "KEYWORD_ZERO_HITS" not in r["flags"]
    assert set(r["own_vocab_skipped"]) == {"EcAdh2", "BsMDH"}


def test_risk_ranks_number_miss_above_missing_pdf():
    assert csc.risk(["NUMBER_NOT_IN_SOURCE"], None) > csc.risk(["PDF_MISSING"], None)


def test_normalisers_and_title_agreement():
    assert csc.norm_doi("https://doi.org/10.1000/ABC.1).") == "10.1000/abc.1"
    assert csc.norm_doi("no doi") is None
    assert csc.titles_agree("Glucose cascades in vitro", "glucose cascades in vitro.")
    assert not csc.titles_agree("Glucose cascades", "Completely different title here")
    assert csc.norm("a−b  c") == "a-b c"


def _library(tmp_path):
    db = tmp_path / "sdb.eni"
    if db.exists():
        return csc.Records(str(db))
    con = sqlite3.connect(db)
    con.execute("create table refs(id integer, trash_state integer, author text, year text, "
                "title text, electronic_resource_number text)")
    con.execute("insert into refs values (7, 0, 'Doe, J.', '2020', 'Glucose cascades', '10.1/ABC')")
    con.commit()
    con.close()
    return csc.Records(str(db))


def test_records_lookup_by_recnum_and_author_year(tmp_path):
    rec = _library(tmp_path)
    assert rec.by_recnum(7)["first_author"] == "Doe" and rec.by_recnum(7)["doi"] == "10.1/abc"
    assert rec.by_author_year("Doe", "2020")["recnum"] == 7
    assert rec.by_recnum(99) is None and rec.by_author_year("Doe", "1999") is None
    assert csc.Records(str(tmp_path / "missing.eni")).conn is None


def _analyse(monkeypatch, tmp_path, sentence, page):
    monkeypatch.setattr(csc, "find_pdf", lambda store, rec: Path("doe2020.pdf"))
    monkeypatch.setattr(csc, "pdf_pages", lambda p: [page])
    sents = [{"section": "Results", "para": 1, "sentence": sentence,
              "cites": [{"kind": "recnum", "recnums": [7], "raw": "{Doe, 2020 #7}"}]}]
    return csc.analyse(sents, _library(tmp_path), store=[])


def test_analyse_pairs_flag_unsupported_number_and_pass_supported_one(monkeypatch, tmp_path):
    bad = _analyse(monkeypatch, tmp_path, "Lactate accumulated to 99.9 g/L within the reactor.", GOOD_PAGE)
    assert "NUMBER_NOT_IN_SOURCE" in bad[0]["flags"] and bad[0]["risk"] > 0
    good = _analyse(monkeypatch, tmp_path, "Lactate accumulated to 12.5 g/L within the reactor.", GOOD_PAGE)
    assert good[0]["flags"] == [] and good[0]["pdf"] == "doe2020.pdf"


def test_analyse_flags_unknown_record_and_missing_pdf(monkeypatch, tmp_path):
    cites = [{"kind": "recnum", "recnums": [99], "raw": "{X #99}"}]
    sents = [{"section": "", "para": 1, "sentence": "Lactate rose.", "cites": cites}]
    assert csc.analyse(sents, _library(tmp_path), store=[])[0]["flags"] == ["RECORD_NOT_IN_DB"]
    monkeypatch.setattr(csc, "find_pdf", lambda s, r: None)
    cites[0]["recnums"] = [7]
    assert csc.analyse(sents, _library(tmp_path), store=[])[0]["flags"] == ["PDF_MISSING"]


def test_endnote_field_in_docx_becomes_recnum_marker(tmp_path):
    xml = ('<w:p><w:r><w:t>Bacteria grow fast </w:t></w:r><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
           '<w:r><w:instrText> ADDIN EN.CITE &lt;EndNote&gt;&lt;Cite&gt;&lt;RecNum&gt;951&lt;/RecNum&gt;'
           '&lt;/Cite&gt;&lt;/EndNote&gt;</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
           '<w:r><w:t>(Shown, 2021)</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>'
           '<w:r><w:t>.</w:t></w:r></w:p>')
    pytest.importorskip("reference_validator")
    text = csc._paragraph_text_with_citations(xml)
    assert "#951" in text and "Shown" not in text


def test_run_is_blind_never_a_pass(tmp_path, capsys):
    assert csc.run(tmp_path / "missing.docx") == 2
    doc = make_docx(tmp_path / "m.docx", ["Plain text."])
    assert csc.run(doc, paper="no-such-paper-id") == 2
    r = subprocess.run([sys.executable, str(SCRIPTS / "citation_source_check.py"), str(tmp_path / "x.docx")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 2 and "BLIND" in r.stdout
