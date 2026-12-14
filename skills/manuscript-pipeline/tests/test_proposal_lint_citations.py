"""proposal_lint.py: citation-source gate (check 3) with a stubbed ref_pdf_locate, plus
marker extraction and the BLIND contract. Complements scripts/tests/test_proposal_lint.py."""
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import proposal_lint as PL  # noqa: E402


def _fake_locator(tmp_path, monkeypatch, exit_code, line="MISSING | x | - | EndNote"):
    fake = tmp_path / "fake_locate.py"
    fake.write_text(f"import sys\nprint({line!r})\nsys.exit({exit_code})\n", encoding="utf-8")
    monkeypatch.setattr(PL, "LOCATE", fake)
    return fake


def test_markers_extracted_deduplicated_and_non_markers_ignored():
    text = ("Doe et al. {Doe, 2026 #11} and again {Doe, 2026 #11}; also "
            "{Müller-Aster, 2020 #7}. A set {x, 2026} and 54. are not markers.")
    assert PL.citation_markers(text) == [("Doe", "2026"), ("Müller-Aster", "2020")]
    assert PL.citation_markers("No citation here, year 2026.") == []


def test_unsourced_marker_is_a_finding(tmp_path, monkeypatch):
    _fake_locator(tmp_path, monkeypatch, 1)
    hits = PL.citation_source_hits("Glucose rose {Smith, 2004 #5}.", "any-paper")
    assert len(hits) == 1 and hits[0]["rule"] == "source/missing"
    assert "Smith 2004" in hits[0]["message"]


def test_sourced_marker_is_clean(tmp_path, monkeypatch):
    _fake_locator(tmp_path, monkeypatch, 0, "STORE | Smith 2004 | f.pdf | EndNote")
    assert PL.citation_source_hits("Glucose rose {Smith, 2004 #5}.", "any-paper") == []


def test_unresolvable_store_is_blind_not_clean(tmp_path, monkeypatch):
    _fake_locator(tmp_path, monkeypatch, 2, "BLIND: store")
    assert PL.citation_source_hits("Glucose rose {Smith, 2004 #5}.", "any-paper") is None


def test_no_marker_costs_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(PL, "LOCATE", tmp_path / "does_not_exist.py")
    assert PL.citation_source_hits("Plain sentence about malate.", "p") == []


def _cli(monkeypatch, tmp_path, text, *args):
    f = tmp_path / "cand.txt"
    f.write_text(text, encoding="utf-8")
    return PL.main([str(f), "--no-mslint", *args])


def test_cli_marker_without_paper_is_blind(tmp_path, monkeypatch, capsys):
    assert _cli(monkeypatch, tmp_path, "Glucose rose {Smith, 2004 #5}.") == 2
    assert "BLIND" in capsys.readouterr().out


def test_cli_unsourced_citation_exits_1_and_sourced_exits_0(tmp_path, monkeypatch, capsys):
    pytest.importorskip("paper_profile")
    text = "Glucose rose {Smith, 2004 #5}."
    # --paper must resolve a profile only when rejected_terms are loaded; bypass it
    monkeypatch.setitem(sys.modules, "paper_profile",
                        type("PP", (), {"load": staticmethod(lambda p: {})}))
    _fake_locator(tmp_path, monkeypatch, 1)
    assert _cli(monkeypatch, tmp_path, text, "--paper", "p") == 1
    assert "NO-SOURCE" in capsys.readouterr().out
    _fake_locator(tmp_path, monkeypatch, 0, "STORE | Smith 2004 | f.pdf | EndNote")
    assert _cli(monkeypatch, tmp_path, text, "--paper", "p") == 0


def test_cli_no_cite_check_skips_the_gate_and_json_status(tmp_path, monkeypatch, capsys):
    rc = _cli(monkeypatch, tmp_path, "Glucose rose {Smith, 2004 #5}.", "--no-cite-check", "--json")
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["status"] == "clean"


def test_empty_candidate_is_blind(tmp_path, monkeypatch):
    assert _cli(monkeypatch, tmp_path, "   \n") == 2
