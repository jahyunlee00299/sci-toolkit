"""Profiles load, carry the keys the scripts read, and the style-edit specs are well-formed JSON."""
import json
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
pytest.importorskip("yaml")
import jr_common as jc  # noqa: E402


@pytest.mark.parametrize("name", ["bite", "cej"])
def test_profile_has_required_keys(name):
    p = jc.load_profile(name)
    for key in ("journal", "journal_line", "endnote_style", "back_matter_order", "citation"):
        assert key in p, key


def test_target_profile_limits_and_order():
    p = jc.load_profile("cej")
    assert p["limits"]["abstract_words"] == 250 and p["citation"]["kind"] == "numbered"
    assert sorted(p["back_matter_order"]) == sorted(jc.load_profile("bite")["back_matter_order"])


@pytest.mark.parametrize("name", ["bite_ens_edits.json", "cej_ens_edits.json"])
def test_ens_edit_specs_parse(name):
    spec = json.loads((SKILL / "profiles" / name).read_text(encoding="utf-8"))
    assert spec["templates"]
    for elems in spec["templates"].values():
        assert all("field" in e for e in elems)
