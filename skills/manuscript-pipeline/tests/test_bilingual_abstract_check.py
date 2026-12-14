"""bilingual_abstract_check.py: EN vs KO abstract numbers, claims and one-sided ranges."""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
import bilingual_abstract_check as bac  # noqa: E402
from _msa_docx import make_docx  # noqa: E402


def types(fs):
    return [f["type"] for f in fs]


def test_number_mismatch_flagged_and_equal_values_pass():
    bad = bac.detect_num_mismatch(["the conversion reached 35.0%"], ["전환율 95%를 달성하였다"])
    assert "NUM_MISMATCH" in types(bad)
    good = bac.detect_num_mismatch(["conversion of 85% was achieved"], ["전환율 85%를 달성하였다"])
    assert "NUM_MISMATCH" not in types(good)


def test_claim_contradiction_both_directions_and_agreement():
    assert "CLAIM_CONTRADICTION" in types(bac.detect_claim_contradiction(
        ["achieving partial conversion (35.0%)"], ["부산물 없이 완전히 활용한다"]))
    assert "CLAIM_CONTRADICTION" in types(bac.detect_claim_contradiction(
        ["complete conversion of all substrates"], ["기질의 부분 전환만 확인되었다"]))
    assert bac.detect_claim_contradiction(
        ["only partial conversion was observed (42%)"], ["부분 전환만 관찰되었다 (42%)"]) == []


def test_one_sided_range_flagged_shared_range_and_pointers_pass():
    ko_only = bac.detect_onesided_claim(["chains suitable for downstream use"],
                                        ["사슬당 10-14개의 단위를 보였다"])
    assert any(f["type"] == "ONESIDED_CLAIM" and f["side"] == "KO" for f in ko_only)
    en_only = bac.detect_onesided_claim(["chains of 10-14 units were produced"],
                                        ["효소가 활성을 나타냈다"])
    assert any(f["side"] == "EN" for f in en_only)
    assert bac.detect_onesided_claim(["10-14 units per chain"], ["사슬당 10-14개의 단위"]) == []
    assert bac.detect_onesided_claim(["active as shown in refs 10-14"], ["효소가 활성을 나타냈다"]) == []
    assert bac.detect_onesided_claim(["studies from 2010-2020 demonstrate it"], ["입증하였다"]) == []


def test_split_abstracts_uses_headers_and_stops_at_next_section():
    paras = ["Abstract", "We report an enzyme cascade with 85% conversion.", "Keywords: MDH",
             "Introduction", "Body text.", "국문초록", "본 연구에서 효소 반응으로 전환율 85%를 달성하였다.", "서론"]
    en, ko = bac.split_abstracts(paras)
    assert en == ["We report an enzyme cascade with 85% conversion."]
    assert ko == ["본 연구에서 효소 반응으로 전환율 85%를 달성하였다."]


def _cli(*a):
    return subprocess.run([sys.executable, str(SCRIPTS / "bilingual_abstract_check.py"), *map(str, a)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _doc(tmp_path, name, en_pct, ko_pct):
    return make_docx(tmp_path / name, [
        "Abstract", f"We report an enzyme cascade with a conversion of {en_pct}% of the substrate.",
        "Keywords: MDH", "Introduction", "Body text of the paper.",
        "국문초록", f"본 연구에서 효소 반응으로 전환율 {ko_pct}%를 달성하였다.", "서론"])


def test_cli_fails_on_mismatch_passes_on_agreement_and_writes_json(tmp_path):
    out = tmp_path / "r.json"
    r = _cli(_doc(tmp_path, "bad.docx", 38, 95), "--json", out)
    assert r.returncode == 1 and "RESULT: FAIL" in r.stdout
    assert json.loads(out.read_text(encoding="utf-8"))["finding_count"] >= 1
    r = _cli(_doc(tmp_path, "ok.docx", 85, 85))
    assert r.returncode == 0 and "RESULT: PASS" in r.stdout
    assert _cli(tmp_path / "missing.docx").returncode == 2
    assert _cli("--self-test").returncode == 0


def test_missing_abstract_is_blind_not_pass(tmp_path, capsys):
    """A manuscript where no abstract is detected compares nothing: exit 2, never PASS."""
    import docx as _docx
    import bilingual_abstract_check as _bac
    d = _docx.Document()
    d.add_paragraph("Introduction")
    d.add_paragraph("Malate dehydrogenase from E. coli oxidizes malate.")
    path = tmp_path / "no_abstract.docx"
    d.save(str(path))
    rc = _bac.main([str(path)])
    out = capsys.readouterr().out
    assert rc == 2
    assert "RESULT: BLIND" in out and "RESULT: PASS" not in out
