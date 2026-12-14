"""Unit tests for ref_source_coverage.py.

Every trap the gate encodes gets a test with its own fixture store, so the suite runs with no
network access. The one test that needs a mounted reference store skips cleanly when
that store is not available.

Fixture docx files hold only `word/document.xml`, which is all `accept_paragraphs` reads; they are
deliberately not valid OOXML packages (Word would refuse them) because this gate never opens them
in Word.
"""
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))
import ref_source_coverage as rsc  # noqa: E402

SCRIPT = SCRIPTS / "ref_source_coverage.py"


# ---------------------------------------------------------------- helpers
def make_docx(path: Path, paragraphs) -> Path:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body>{body}</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    return path


def make_store(path: Path, names, text=""):
    path.mkdir(parents=True, exist_ok=True)
    for n in names:
        (path / n).write_text(text, encoding="utf-8")
    return path


def sources(docx: Path, store: Path):
    res = rsc.audit(docx, [store])
    assert not res.get("blind"), f"audit returned BLIND: {res.get('blind')}"
    return {r["n"]: r["source"] for r in res["records"]}, res


# ---------------------------------------------------------------- author-block parsing
def test_first_author_not_last_rsc_style():
    """RSC lists "O. Alvarez-Brandt and V. Bellamy"; the naive last-token read yields Bellamy."""
    cands = rsc.surname_candidates(
        "O. Alvarez-Brandt and V. Bellamy, J. Sample Sci., 2020, 12, 240.")
    assert cands[0] == "Alvarez-Brandt"
    assert "Bellamy" not in cands


def test_institutional_author_keeps_its_digit():
    """"R.-C. a. W. Acme" is filed as `Acme_2015_...`: the initials go, the digit stays."""
    assert rsc.surname_candidates("R.-C. a. W. Acme, From Feedstock to Products, 2015.") == ["Acme"]


def test_particle_surname_is_also_offered_closed_up():
    """`van der Meer` is filed as `vanderMeer_...`, where a word test on "Meer" fails."""
    cands = rsc.surname_candidates("M. van der Meer, J. Sample Eng., 2021, 25, 1234.")
    assert "vanderMeer" in cands
    assert cands[0] == "vanderMeer"          # the joined form is tried before its parts


def test_particle_surname_matches_its_closed_up_filename(tmp_path):
    store = make_store(tmp_path / "refs", ["vanderMeer_2021_lca.pdf"])
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "1. M. van der Meer, J. Sample Eng., 2021, 25, 1234."])
    got, _ = sources(docx, store)
    assert got[1] == "vanderMeer_2021_lca.pdf"


def test_accent_dropped_filename_form_is_tried():
    """`45_Sjberg_2005.pdf` DELETED the diaeresis rather than folding it to "o"."""
    forms = rsc.name_forms("Sjöberg")
    assert "Sjberg" in forms and "Sjoberg" in forms


def test_accent_dropped_filename_matches(tmp_path):
    store = make_store(tmp_path / "refs", ["45_Sjberg_2005.pdf"])
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "1. T. Sjöberg, J. Sample Sci., 2005, 66, 1."])
    got, _ = sources(docx, store)
    assert got[1] == "45_Sjberg_2005.pdf"


# ---------------------------------------------------------------- the traps
def test_stale_numeric_prefix_is_not_a_reference_number(tmp_path):
    """`34_Smith_2015.pdf` and `34_Jones_2021.pdf` both claim 34 (old numbering)."""
    store = make_store(tmp_path / "refs", ["34_Smith_2015.pdf", "34_Jones_2021.pdf"])
    # entry numbers 1 and 2 deliberately match NEITHER file's "34" prefix
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "1. J. Smith, Y. Zhang, Journal X, 2015, 189, 1.",
        "2. P. Jones, Journal Y, 2021, 23, 100.",
    ])
    got, _ = sources(docx, store)
    assert got[1] == "34_Smith_2015.pdf"       # keyed on author+year, not on the prefix
    assert got[2] == "34_Jones_2021.pdf"   # right file for the right reason, not via "34"


def test_non_pdf_source_counts_as_a_source(tmp_path):
    store = tmp_path / "refs"
    make_store(store, ["Hartmann_2012_EuropePMC-fulltext.xml"], text="<p>Hartmann 2012 lactate</p>")
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "1. M. Hartmann, J. Sample Sci., 2012, 14, 427."])
    got, res = sources(docx, store)
    assert got[1] == "Hartmann_2012_EuropePMC-fulltext.xml"
    assert res["records"][0]["source_kind"] == "xml"


def test_surname_li_does_not_match_unrelated_files(tmp_path):
    """Substring matching on "Li" hits many unrelated files in a large store."""
    noise = [f"{i:02d}_Li{suffix}_{2000 + i}.pdf"
             for i, suffix in enumerate(["u", "n", "ang", "ebig", "ndqvist", "ma", "ster", "ght",
                                         "ving", "kely", "near", "quid", "mit", "nk", "st",
                                         "ttle", "ne", "p", "tre", "zard", "ght2", "sa", "ter",
                                         "ne2", "on"])]
    store = make_store(tmp_path / "refs", noise)
    assert len(noise) == 25
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "1. B. Li, Carbohydr. Polym., 2015, 120, 1."])
    got, _ = sources(docx, store)
    assert got[1] is None, "a surname must never match as a substring of another surname"


def test_surname_li_does_match_its_own_file(tmp_path):
    store = make_store(tmp_path / "refs", ["34_Liu_2019.pdf", "34_Li_2015.pdf"])
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "1. B. Li, Carbohydr. Polym., 2015, 120, 1."])
    got, _ = sources(docx, store)
    assert got[1] == "34_Li_2015.pdf"


def test_record_type_reference_is_keyed_by_its_identifier(tmp_path):
    """A ClinicalTrials.gov entry with no author and no year."""
    store = make_store(tmp_path / "refs",
                       ["NCT01234567_clinicaltrials-record.json", "Ng_2024_topic.pdf"])
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "23. A Study to Evaluate the Efficacy of Compound X, ClinicalTrials.gov, "
        "Identifier: NCT01234567, accessed November 2026.",
    ])
    got, res = sources(docx, store)
    rec = res["records"][0]
    assert got[23] == "NCT01234567_clinicaltrials-record.json"
    assert rec["keyed"] is True and rec["record_type"] is True
    assert rec["corroborated_by"] == "identifier"
    assert rec["identifiers"] == ["NCT01234567"]


def test_record_type_reference_without_a_year_is_not_a_false_alarm(tmp_path):
    """The shape of a registry reference: no author, no year at all. Keyed on the NCT number,
    it must neither be reported as unkeyed nor be guessed onto an unrelated PDF."""
    store = make_store(tmp_path / "refs",
                       ["NCT01234567_clinicaltrials-record.json", "Ng_2024_topic.pdf"])
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "23. A Study to Evaluate the Efficacy of Compound X, ClinicalTrials.gov, "
        "Identifier: NCT01234567.",
    ])
    got, res = sources(docx, store)
    rec = res["records"][0]
    assert rec["year"] is None
    assert rec["keyed"] is True, "an identifier is enough to key a record-type reference"
    assert got[23] == "NCT01234567_clinicaltrials-record.json"


def test_the_record_itself_beats_a_paper_that_merely_cites_it(tmp_path):
    """A one-page abstract (`10_Roe_2024`)
    mentions NCT01234567 once; the reference IS the registry record. The identifier in a file's
    NAME is its identity, the identifier in a file's TEXT is a citation of it -- and the PDF
    preference must not cross that boundary, or the abstract wins and a wrong identification is
    presented as CORROBORATED."""
    store = tmp_path / "refs"
    store.mkdir()
    (store / "NCT01234567_clinicaltrials-record.json").write_text(
        '{"briefTitle": "Study to Evaluate the Efficacy and Safety of XYZ-100 in '
        'Patients With Condition Y", "nctId": "NCT01234567"}', encoding="utf-8")
    (store / "10_Roe_2024.txt").write_text(
        "Abstracts Journal Z 43 (2024) 104. XYZ-100 XYZ-100 XYZ-100 "
        "efficacy safety condition Y trial NCT01234567 XYZ-100", encoding="utf-8")
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "23. Study to Evaluate the Efficacy and Safety of XYZ-100 in Patients With "
        "Condition Y, ClinicalTrials.gov, Identifier: NCT01234567.",
    ])
    got, res = sources(docx, store)
    rec = res["records"][0]
    assert got[23] == "NCT01234567_clinicaltrials-record.json"
    assert rec["corroborated_by"] == "identifier"
    assert rec["source_kind"] == "json", "the captured record is the source whatever its format"
    assert "10_Roe_2024.txt" in rec["also_mentions"]
    assert "10_Roe_2024.txt" in [o["file"] for o in res["orphans"]] or \
        "10_Roe_2024.txt" in res["orphan_other"], "the citing document returns to the orphans"


def test_pdf_preference_does_not_apply_to_a_record_type_reference(tmp_path):
    """The same two files with the PDF suffix in play: the tier must still decide."""
    store = tmp_path / "refs"
    store.mkdir()
    (store / "NCT01234567_clinicaltrials-record.json").write_text(
        '{"nctId": "NCT01234567", "briefTitle": "Study to Evaluate XYZ-100"}', encoding="utf-8")
    (store / "10_Roe_2024.pdf").write_bytes(b"")     # unreadable, still must not win
    docx = make_docx(tmp_path / "m.docx", [
        "References", "23. Study to Evaluate XYZ-100, ClinicalTrials.gov, Identifier: NCT01234567."])
    got, _res = sources(docx, store)
    assert got[23] == "NCT01234567_clinicaltrials-record.json"


def test_patent_reference_is_keyed_by_its_number(tmp_path):
    store = make_store(tmp_path / "refs", ["Roe_2020_WO2020000001A1.pdf"])
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "1. Enzymatic process, WO 2020000001 A1, 2020."])
    got, _ = sources(docx, store)
    assert got[1] == "Roe_2020_WO2020000001A1.pdf"


def test_si_companion_loses_to_the_paper_itself(tmp_path):
    store = make_store(tmp_path / "refs", ["Xu_2024_SI.pdf", "Xu_2024_cascade.pdf"])
    docx = make_docx(tmp_path / "m.docx", ["References", "1. H. Xu, Journal Z, 2024, 14, 1."])
    got, res = sources(docx, store)
    assert got[1] == "Xu_2024_cascade.pdf"
    assert [o["file"] for o in res["orphans"] if o["si_companion"]] == ["Xu_2024_SI.pdf"]


def test_missing_source_is_reported_not_guessed(tmp_path):
    store = make_store(tmp_path / "refs", ["Hartmann_2012_x.pdf"])
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "1. M. Hartmann, J. Sample Sci., 2012, 14, 427.",
        "2. Q. Nobody, J. Nowhere, 1998, 1, 1.",
    ])
    got, _ = sources(docx, store)
    assert got[1] == "Hartmann_2012_x.pdf" and got[2] is None


# ---------------------------------------------------------------- the year parse
def test_first_page_in_the_1900s_is_not_read_as_the_year():
    """`..., 2022, 10, 1974-1982.` parsed as the year 1974, which then matched a nonexistent 1974
    paper and refuted a correct match."""
    assert rsc.entry_year("J. Doe, Journal Y, 2022, 10, 1974-1982.") == "2022"
    assert rsc.entry_year("H. Alpha, Z. Beta, X. Gamma and L. Delta, Journal of the Science of Food and "
                          "Agriculture, 2022, 103, 1974.") == "2022"


def test_year_falls_back_to_a_bare_scan_without_a_volume_slot():
    assert rsc.entry_year("Roe et al., WO1998000001A1, 1998.") == "1998"
    assert rsc.entry_year("Acme, From Feedstock to Products, 2015.") == "2015"


def test_long_journal_name_still_yields_volume_and_page():
    """At a 40-character ceiling `Journal of the Science of Food and Agriculture` (46) was missed,
    leaving the reference with no corroboration axis and a false UNCORROBORATED."""
    jrn, vol, page = rsc.journal_bits(
        "H. Alpha, X. Gamma and L. Delta, Journal of the Science of Food and Agriculture, 2022, 103, 1974.")
    assert (vol, page) == ("103", "1974") and "Journal" in jrn


# ---------------------------------------------------------------- corroboration
def test_author_year_only_match_is_uncorroborated_and_is_a_finding(tmp_path):
    """A PDF that yields no text cannot be corroborated, so it must not report as a pass."""
    store = make_store(tmp_path / "refs", ["34_Smith_2015.pdf"])
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "1. J. Smith, Journal X, 2015, 189, 1."])
    got, res = sources(docx, store)
    rec = res["records"][0]
    assert got[1] == "34_Smith_2015.pdf"
    assert rec["corroborated_by"] is None
    rc, out = run_cli(docx, "--refs", store)
    assert rc == 1 and "UNCORROBORATED" in out


def test_volume_and_page_in_the_file_corroborate(tmp_path):
    store = tmp_path / "refs"
    make_store(store, ["Hartmann_2012_fulltext.txt"],
               text="J. Sample Sci. 2012;14: 427-436. Hartmann, lactate production")
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "1. M. Hartmann, J. Sample Sci., 2012, 14, 427."])
    got, res = sources(docx, store)
    assert got[1] == "Hartmann_2012_fulltext.txt"
    assert res["records"][0]["corroborated_by"] == "volume+page"


def test_doi_in_the_filename_corroborates_without_any_text(tmp_path):
    store = make_store(tmp_path / "refs",
                       ["Alvarez-Brandt_2020_10.1000_xyz-020-0001-1.pdf"])
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "1. O. Alvarez-Brandt and V. Bellamy, J. Sample Sci., 2020, 12, 240, "
        "DOI: 10.1000/xyz-020-0001-1.",
    ])
    got, res = sources(docx, store)
    assert got[1].startswith("Alvarez-Brandt_2020_")
    assert res["records"][0]["corroborated_by"] == "doi"


def test_same_author_same_year_different_journal_is_separated(tmp_path):
    """A reference (Roe, J. Alpha 78, 403) must not be matched to another reference's file (Roe, J. Beta 13,
    507) and counted as present, while its own file is reported as an orphan."""
    store = tmp_path / "refs"
    store.mkdir()
    (store / "24_Roe_2020.txt").write_text(
        "J. Alpha 2020 vol 78 pages 403-408 Roe Doe Poe buffer calibration curve",
        encoding="utf-8")
    (store / "Roe_2020_topic-b.txt").write_text(
        "J. Beta 2020, 13, 507 Roe Smith Lane Fox Hale topic b",
        encoding="utf-8")
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "1. A. Roe, H. M. Doe and A. E. Poe, J. Alpha, 2020, 78, 403-408.",
        "2. B. Roe, M. Roe, J. Smith, Y. Lane, B. Fox and H. Hale, J. Beta, 2020, 13, 507.",
    ])
    got, res = sources(docx, store)
    assert got[1] == "24_Roe_2020.txt"
    assert got[2] == "Roe_2020_topic-b.txt"
    assert res["collisions"] == {}


def test_one_file_claimed_by_two_references_is_a_collision(tmp_path):
    store = tmp_path / "refs"
    store.mkdir()
    (store / "Roe_2020_only.txt").write_text("Roe 2020 something", encoding="utf-8")
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "1. A. Roe, A. E. Poe, J. Alpha, 2020, 78, 403-408.",
        "2. B. Roe, B. Fox, J. Beta, 2020, 13, 507.",
    ])
    _got, res = sources(docx, store)
    assert res["collisions"] == {"Roe_2020_only.txt": [1, 2]}
    rc, out = run_cli(docx, "--refs", store)
    assert rc == 1 and "CLAIMED BY SEVERAL REFERENCES" in out


def test_online_first_filename_year_still_matches(tmp_path):
    """A filename with three consecutive spaces, a U+2010 hyphen, and the 2009 online-first
    year on a paper the entry dates 2010."""
    store = tmp_path / "refs"
    store.mkdir()
    name = ("Journal   Sample - 2009 - Zhang - Production of compounds by "
            "well‐mixed reactors.txt")
    (store / name).write_text(
        "J. Sample Sci. 2010;105: 663-677 Zhang DOI 10.1000/sample.22630", encoding="utf-8")
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "74. Y. H. Zhang, J. Sample Sci., 2010, 105, 663-677."])
    got, res = sources(docx, store)
    assert got[74] == name
    assert res["records"][0]["corroborated_by"] == "volume+page"


def test_filename_year_window_is_one_year_not_two(tmp_path):
    assert rsc.filename_years("Journal   Sample - 2009 - Zhang - well‐mixed.pdf") \
        == ["2009"]
    store = tmp_path / "refs"
    store.mkdir()
    (store / "Zhang_2007_unrelated.txt").write_text("nothing useful here", encoding="utf-8")
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "1. Y. H. Zhang, J. Sample Sci., 2010, 105, 663."])
    got, _ = sources(docx, store)
    assert got[1] is None, "a three-year filename gap must not reach the threshold"


def test_contradicted_volume_and_page_loses_to_the_real_file(tmp_path):
    """Both candidates are papers by a Doe in the same journal, one year apart, so
    the journal axis fires on both and only volume+page separates them."""
    store = tmp_path / "refs"
    store.mkdir()
    (store / "Doe_2024_topic-a.txt").write_text(
        "J. Sample Sci. 2024, 35, 123412. J. H. Doe, topic A", encoding="utf-8")
    (store / "1-s2.0-S0000000000000000-main.txt").write_text(
        "J. Sample Sci. 2025, 28, 123456. J. H. Doe, B. Roe, C. Poe", encoding="utf-8")
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "21. J. H. Doe, B. Roe, C. Poe, D. Moe, E. Foe and F. Goe, "
        "J. Sample Sci., 2025, 28, 123456.",
    ])
    got, res = sources(docx, store)
    assert got[21] == "1-s2.0-S0000000000000000-main.txt"
    assert res["records"][0]["corroborated_by"] == "volume+page"


def test_dash_variation_does_not_change_a_candidates_score(tmp_path):
    """A PMC PDF prints `Alvarez‐Brandt`, the entry writes ASCII `-`.
    Two files identical but for the dash must score identically — otherwise the correct file loses
    to a same-article copy that happens to use ASCII, and with no such copy it reads as MISSING."""
    store = tmp_path / "refs"
    store.mkdir()
    body = "{} and V. Bellamy, J. Sample Sci., 2020, 12, 240. enzyme recycling"
    (store / "ascii.txt").write_text(body.format("O. Alvarez-Brandt"), encoding="utf-8")
    (store / "u2010.txt").write_text(body.format("O. Alvarez‐Brandt"), encoding="utf-8")
    entry = "O. Alvarez-Brandt and V. Bellamy, J. Sample Sci., 2020, 12, 240."
    rec = {"surnames": rsc.surname_candidates(entry), "year": rsc.entry_year(entry),
           "doi": None, "identifiers": [], "title_words": rsc.title_words(entry),
           "coauthors": rsc.coauthor_surnames(entry), "record_type": False}
    rec["journal"], rec["volume"], rec["first_page"] = rsc.journal_bits(entry)
    scores = {}
    for name in ("ascii.txt", "u2010.txt"):
        p = store / name
        scores[name] = rsc.evaluate(rec, p, rsc.file_info(p))
    assert scores["u2010.txt"][0] == scores["ascii.txt"][0]
    assert scores["u2010.txt"][1] == "volume+page"
    docx = make_docx(tmp_path / "m.docx", ["References", "4. " + entry])
    _got, res = sources(docx, store)
    # both files are the same article, so the tie is reported rather than silently broken
    assert res["records"][0]["ambiguous"] is True


def test_u2010_in_a_pdfs_text_matches_the_ascii_surname():
    """The PMC PDF prints "Alvarez‐Brandt"; an ASCII-hyphen word search found nothing in a
    file that is that paper, and the EuropePMC XML won the ranking instead."""
    assert rsc.word_in("Alvarez-Brandt", "by O. Alvarez‐Brandt and V. Bellamy")
    assert rsc.word_in("well-mixed", "well‑mixed reactors")


# ---------------------------------------------------------------- the title axis is weak
def test_title_words_only_is_weakly_corroborated_and_a_finding(tmp_path):
    """Most title-only matches are wrong, so title words cannot carry an identification.
    In a small narrow-field store title-only matches are often the wrong paper."""
    store = tmp_path / "refs"
    store.mkdir()
    (store / "Moore_2025_unrelated.txt").write_text(
        "coastal sediment microbial community nitrogen cycling seasonal sampling",
        encoding="utf-8")
    # Vancouver style, as a narrow-field store uses: no `, Journal, YEAR, VOL, PAGE` commas, so the
    # volume/page axis cannot fire either way and the title words are all the matcher has
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "1. Zhou Z, Wu Q. Seasonal nitrogen cycling in a coastal sediment microbial community. "
        "J Alpha 2025;16:9999.",
    ])
    got, res = sources(docx, store)
    rec = res["records"][0]
    assert got[1] == "Moore_2025_unrelated.txt"
    assert rec["corroborated_by"] == "title"
    rc, out = run_cli(docx, "--refs", store)
    assert rc == 1, "a title-only match must not pass"
    assert "WEAKLY CORROBORATED" in out
    assert "CORROBORATED         0" in out


def test_a_coauthor_surname_set_still_corroborates(tmp_path):
    """Three or four surnames of one paper co-occurring in a file is not a coincidence. Surnames such as `Beta, Gamma, Delta, Epsilon` are a typical case."""
    store = tmp_path / "refs"
    store.mkdir()
    (store / "Alpha_2022.txt").write_text(
        "V. Alpha, R. Beta, R. Gamma, D. Delta, E. Epsilon - sample valorisation",
        encoding="utf-8")
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "1. V. Alpha, R. Beta, R. Gamma, D. Delta, E. Epsilon, J. Sample "
        "Sci., 2022, 6, 29.",
    ])
    _got, res = sources(docx, store)
    assert res["records"][0]["corroborated_by"] == "coauthors"
    rc, out = run_cli(docx, "--refs", store)
    assert rc == 0 and "coauthors 1" in out


def test_title_case_title_words_are_not_read_as_surnames():
    """`R.-C. a. W. Acme, From Feedstock to Products. Final report...` has no
    `, Journal, YEAR,` slot, so the author block fell back to the whole title and the co-author
    axis corroborated the reference on `From, Feedstock, Products, Final` -- title words arriving
    through the axis that exists to be stronger than title words."""
    names = rsc.coauthor_surnames(
        "R.-C. a. W. Acme, From Feedstock to Products. Final report "
        "for the Example Agency, 2015.")
    assert names == ["Acme"]
    for junk in ("From", "Feedstock", "Products", "Final", "Example", "Agency"):
        assert junk not in names
    # a real author block, and the Harvard surname-first shape, must still work
    assert rsc.coauthor_surnames(
        "M. J. Alder, C. Birch and C. Cedar, Chemicals from Feedstocks: A Market Assessment, "
        "2016.") == ["Alder", "Birch", "Cedar"]
    assert rsc.coauthor_surnames(
        "Adams, J.C.S., Alvarez, M.L.H., Rivera, M.V.P. 2021. A study. J. Sample Sci. "
        "330, 1234.") == ["Adams", "Alvarez", "Rivera"]


def test_one_file_winning_two_references_on_title_words_withdraws_both(tmp_path):
    """Two references both took `Moore_2025`, a paper the manuscript does not cite.
    A shared topical vocabulary means NEITHER match is sound -- this is not an arbitration."""
    store = tmp_path / "refs"
    store.mkdir()
    (store / "Moore_2025_unrelated.txt").write_text(
        "coastal sediment microbial community nitrogen cycling seasonal sampling",
        encoding="utf-8")
    docx = make_docx(tmp_path / "m.docx", [
        "References",
        "1. Zhou Z, Wu Q. Microbial community nitrogen cycling in coastal sediment. "
        "J Alpha 2025;16:9999.",
        "2. Doe H, Poe S. Seasonal sampling of a coastal sediment community and nitrogen cycling. "
        "J Beta 2025;8:8888.",
    ])
    got, res = sources(docx, store)
    assert got[1] is None and got[2] is None, "both sources must be withdrawn, not arbitrated"
    assert res["weak_collisions"] == {"Moore_2025_unrelated.txt": [1, 2]}
    rc, out = run_cli(docx, "--refs", store)
    assert rc == 1 and "WITHDRAWN" in out and "NEITHER is established" in out


# ---------------------------------------------------------------- the record dict is an interface
def test_evaluate_accepts_a_record_missing_any_optional_field(tmp_path):
    """The record dict is a PUBLISHED interface: another tool imports `evaluate()` and
    builds its own records. Adding `coauthors` as a REQUIRED key would take that
    skill's tests down with a bare `KeyError`, and `record_type` had the same hazard, avoiding
    it only because a non-PDF suffix short-circuited the expression that read it. Every field must
    stay optional, with an absent field meaning 'that axis does not fire'."""
    store = tmp_path / "refs"
    store.mkdir()
    p = store / "Smith_2015_x.txt"
    p.write_text("Journal X 2015, 189, 1-9. J. Smith", encoding="utf-8")
    info = rsc.file_info(p)

    # the degenerate record: nothing set at all
    assert rsc.evaluate({}, p, info)[0] is not None

    rec = {"surnames": ["Smith"], "year": "2015", "doi": None}
    score, _axis, _why, _contra, _tier, _men = rsc.evaluate(rec, p, info)
    assert score > 0

    # and each individual field is genuinely optional, one at a time
    full = rsc.normalize_record(rec)
    for k in rsc.RECORD_DEFAULTS:
        partial = {kk: vv for kk, vv in full.items() if kk != k}
        rsc.evaluate(partial, p, info)          # must not raise
        rsc.corroborate(partial, p, info)       # must not raise


def test_normalize_record_does_not_copy_a_complete_record():
    """The hot loop calls this many times on a large manuscript; a complete record passes through."""
    full = rsc.normalize_record({})
    assert rsc.normalize_record(full) is full
    assert set(rsc.RECORD_DEFAULTS) <= set(full)


# ---------------------------------------------------------------- reference-list parsing
def test_reference_heading_picks_the_real_list_not_a_running_head():
    paras = ["References", "1. A. Decoy, 2001.",
             "Some body text", "References", "1. B. Real, 2002.", "2. C. Real, 2003."]
    assert rsc.reference_entries(paras) == {1: "B. Real, 2002.", 2: "C. Real, 2003."}


def test_a_non_bibliographic_numbered_list_is_BLIND_not_a_finding(tmp_path):
    """On a long document the parser can latch onto non-bibliographic
    numbered text and return entries spanning an implausible range, then call references sourceless.
    The tool cannot tell which numbered thing it found, so the answer is 2, never 1."""
    store = make_store(tmp_path / "refs", ["x_2001.pdf"])
    docx = make_docx(tmp_path / "m.docx",
                     ["References"] + [f"{n}. 그림 설명 {n}" for n in (0, 3, 17, 240, 1055)])
    rc, out = run_cli(docx, "--refs", store)
    assert rc == 2 and "BLIND" in out
    assert "sparse" in out or "starts at 0" in out


def test_a_list_missing_a_few_entries_is_still_a_real_list(tmp_path):
    """The plausibility test must not turn an ordinary gap into BLIND."""
    entries = {n: f"A. Author {n}, J. Test, 20{n:02d}, 1, 1." for n in range(1, 40) if n != 7}
    assert rsc.list_implausible(entries) is None
    assert rsc.list_implausible({1: "x", 3: "y", 900: "z"}) is not None      # sparse
    assert rsc.list_implausible({0: "x", 1: "y"}) is not None                # starts below 1
    assert rsc.list_implausible({}) is not None                              # nothing parsed
    # a partial audit (one chapter, a single entry) must NOT be screened out: it is dense
    assert rsc.list_implausible({23: "x"}) is None
    assert rsc.list_implausible({19: "x", 20: "y", 21: "z"}) is None


def test_an_unnumbered_harvard_bibliography_is_BLIND_and_says_why(tmp_path):
    """A Harvard-styled manuscript, so nothing numbered parses. BLIND is right -- this
    gate keys on the list number -- but the message must name the style, not imply a parse bug."""
    paras = ["References",
             "Adams, J.C.S., Alvarez, M.L.H., Rivera, M.V.P. 2021. A first study. "
             "J. Sample Sci. 330, 1234.",
             "Baker, S., Ali, N., Hughes, G.W. 2025. A second study. "
             "J. Sample Sci. 27, 100.",
             "Bennett, S.L., Rossi, A., Diaz, L. 2021. A third study. "
             "J. Sample Sci. 105, 1.",
             "Becker, B., Dunn, M., Mills, J. 2023. A fourth study. "
             "J. Sample Sci. 120, 15."]
    assert rsc.unnumbered_list_hint(paras) is not None
    assert rsc.unnumbered_list_hint(["References", "1. J. Smith, 2015."]) is None
    store = make_store(tmp_path / "refs", ["x_2001.pdf"])
    docx = make_docx(tmp_path / "m.docx", paras)
    rc, out = run_cli(docx, "--refs", store)
    assert rc == 2 and "UNNUMBERED" in out and "numbered lists only" in out


def test_the_unparsed_number_display_stays_bounded():
    assert rsc.fmt_numbers([1, 2, 3]) == "[1, 2, 3]"
    out = rsc.fmt_numbers(list(range(2, 900)))
    assert len(out) < 80 and "+" in out and "range 2..899" in out


def test_gap_in_the_numbering_is_a_finding(tmp_path):
    store = make_store(tmp_path / "refs", ["A_2001.pdf", "C_2003.pdf"])
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "1. A. A, 2001.", "3. C. C, 2003."])
    res = rsc.audit(docx, [store])
    assert res["unparsed_numbers"] == [2]


# ---------------------------------------------------------------- the 0/1/2 contract
def run_cli(*args):
    p = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def test_exit_0_only_when_every_reference_is_also_corroborated(tmp_path):
    """Exit 0 needs a second axis on every reference, not merely a file per reference."""
    store = tmp_path / "refs"
    store.mkdir()
    (store / "34_Smith_2015.txt").write_text(
        "Journal X 2015, 189, 1-9. J. Smith", encoding="utf-8")
    docx = make_docx(tmp_path / "m.docx",
                     ["References", "1. J. Smith, Journal X, 2015, 189, 1."])
    rc, out = run_cli(docx, "--refs", store)
    assert rc == 0 and "RESULT: PASS" in out and "CORROBORATED         1" in out


def test_exit_1_when_a_reference_has_no_source(tmp_path):
    store = make_store(tmp_path / "refs", ["34_Smith_2015.pdf"])
    docx = make_docx(tmp_path / "m.docx", [
        "References", "1. J. Smith, Journal X, 2015.", "2. Q. Nobody, 1998."])
    rc, out = run_cli(docx, "--refs", store)
    assert rc == 1 and "NO SOURCE FILE" in out


def test_exit_2_when_the_docx_is_unreadable(tmp_path):
    bad = tmp_path / "broken.docx"
    bad.write_text("not a zip", encoding="utf-8")
    store = make_store(tmp_path / "refs", ["x_2001.pdf"])
    rc, out = run_cli(bad, "--refs", store)
    assert rc == 2 and "BLIND" in out


def test_exit_2_when_the_docx_is_absent(tmp_path):
    store = make_store(tmp_path / "refs", ["x_2001.pdf"])
    rc, out = run_cli(tmp_path / "nope.docx", "--refs", store)
    assert rc == 2 and "BLIND" in out


def test_exit_2_when_no_reference_list_is_parsed(tmp_path):
    store = make_store(tmp_path / "refs", ["x_2001.pdf"])
    docx = make_docx(tmp_path / "m.docx", ["Introduction", "Some prose with no reference list."])
    rc, out = run_cli(docx, "--refs", store)
    assert rc == 2 and "BLIND" in out


def test_exit_2_when_the_store_is_unresolvable(tmp_path):
    docx = make_docx(tmp_path / "m.docx", ["References", "1. J. Smith, 2015."])
    rc, out = run_cli(docx, "--refs", tmp_path / "nonexistent")
    assert rc == 2 and "BLIND" in out


def test_exit_2_when_the_store_is_empty(tmp_path):
    store = make_store(tmp_path / "refs", [])
    docx = make_docx(tmp_path / "m.docx", ["References", "1. J. Smith, 2015."])
    rc, out = run_cli(docx, "--refs", store)
    assert rc == 2 and "BLIND" in out


def test_exit_2_when_no_profile_owns_the_docx(tmp_path):
    docx = make_docx(tmp_path / "m.docx", ["References", "1. J. Smith, 2015."])
    rc, out = run_cli(docx)
    assert rc == 2 and "BLIND" in out and "--paper" in out


def test_self_test_passes():
    rc, out = run_cli("--self-test")
    assert rc == 0 and "FAIL" not in out and out.count("PASS") >= 10


# ---------------------------------------------------------------- multiple store directories
def test_every_configured_store_directory_is_swept(tmp_path):
    a = make_store(tmp_path / "refs_a", ["34_Smith_2015.pdf"])
    b = make_store(tmp_path / "refs_b", ["Jones_2021_green.pdf"])
    docx = make_docx(tmp_path / "m.docx", [
        "References", "1. J. Smith, 2015.", "2. P. Jones, Journal Y, 2021."])
    res = rsc.audit(docx, [a, b])
    got = {r["n"]: r["source"] for r in res["records"]}
    assert got[1] == "refs_a/34_Smith_2015.pdf"      # labelled by directory when >1 store
    assert got[2] == "refs_b/Jones_2021_green.pdf"


# ---------------------------------------------------------------- mounted store (skips if absent)
def test_review_store_resolves_from_the_profile():
    pp = pytest.importorskip("paper_profile")
    try:
        prof = pp.load("example-review")
    except KeyError:
        pytest.skip("example-review profile not installed")
    dirs = pp.resolve_sub(prof, "refs_dirs") or []
    if not dirs or not dirs[0].is_dir():
        pytest.skip("example-review reference store not mounted")
    files = rsc.store_files(dirs)
    assert files, "the store listed no readable source files"
    assert any(p.suffix.lower() != ".pdf" for p in files), \
        "the store is expected to hold non-PDF sources (EuropePMC XML, trial record)"
