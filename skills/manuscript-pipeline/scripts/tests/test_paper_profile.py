"""Unit tests for paper_profile.py: schema of the shipped profiles and version ordering.

Folder resolution is not exercised here (the live check is `paper_profile.py list`)."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import paper_profile as pp  # noqa: E402


def test_shipped_profiles_validate():
    assert pp.validate() == []


def test_every_role_regex_has_ver_group_or_is_fixed_name():
    for pid, prof in pp.load_all().items():
        for role, rx in (prof.get("roles") or {}).items():
            cre = re.compile(rx)
            assert "ver" in cre.groupindex or "\\." in rx, f"{pid}.{role}"


def test_version_key_orders_numerically_not_lexically():
    names = ["v1.2.9", "v1.2.30", "v1.2.13"]
    assert max(names, key=lambda n: pp._ver_key(n)) == "v1.2.30"


def test_example_main_regex_matches_and_skips_si():
    rx = re.compile(pp.load("example-paper")["roles"]["main"])
    assert rx.search("240101_LDH_Main_v1.2.30.docx").group("ver") == "1.2.30"
    assert rx.search("240101_LDH_SI_v1.2.11.docx") is None


def test_si_regex_does_not_match_main():
    si = re.compile(pp.load("example-paper")["roles"]["si"])
    assert si.search("240101_LDH_SI_v1.2.11.docx").group("ver") == "1.2.11"
    assert si.search("240101_LDH_Main_v1.2.30.docx") is None


def test_no_profile_dir_entry_is_a_keyerror():
    import pytest
    with pytest.raises(KeyError):
        pp.load("no-such-paper")


def test_unknown_key_is_reported(tmp_path, monkeypatch):
    (tmp_path / "x.yaml").write_text(
        "id: x\nfolder_glob: 'nowhere'\nkind: research\nlang: en\nbogus: 1\n", encoding="utf-8")
    monkeypatch.setattr(pp, "PROFILE_DIR", tmp_path)
    probs = pp.validate()
    assert any("unknown keys" in p for p in probs)


def test_domain_terms_extend_substrate_patterns():
    import importlib
    import pytest
    import numeric_consistency_check as ncc
    ncc = importlib.reload(ncc)
    if not hasattr(ncc, "extend_domain_terms"):
        pytest.skip("numeric_consistency_check has no extend_domain_terms")
    assert ncc._INITIAL_SUBST_RE.search("10 mM pyruvate") is None
    added = ncc.extend_domain_terms(["pyruvate"])
    assert "pyruvate" in added
    assert ncc._INITIAL_SUBST_RE.search("10 mM pyruvate").group("value") == "10"
    importlib.reload(ncc)


def test_a_rev_group_outranks_the_date_group(tmp_path, monkeypatch):
    # three branches of one day used to be ordered by their topic words (r2 chosen over r3 and r4)
    for n in ("work_240301_zeta_r2.docx", "work_240301_alpha_r3.docx",
              "work_240301_delta_r4.docx", "work_240229_gamma_r1_bak_240301.docx"):
        (tmp_path / n).write_bytes(b"")
    prof = {"roles": {"branch": pp.load("example-paper")["roles"]["branch"]}}
    monkeypatch.setattr(pp, "resolve_sub", lambda profile, key: tmp_path)
    assert pp.current(prof) == {"branch": "work_240301_delta_r4.docx"}
