"""notation_check.py: one notation pass (units, species, kinetics, cofactor, punctuation, captions)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
import notation_check as nc  # noqa: E402
import docx_text  # noqa: E402
from _msa_docx import make_docx  # noqa: E402


def findings(tmp_path, paras, **kw):
    p = make_docx(tmp_path / "d.docx", paras)
    return nc.scan(docx_text.paragraphs(p, drop_superscript=True), path=p, **kw)


def codes(fs):
    return {f["code"] for f in fs}


BAD = [
    "We grew E.coli BL21 at 30°C for 6 hr in 50mM buffer.",
    "The Kcat values were fitted with vmax constrained.",
    "Table 1. Kinetic constants of MDH.",
    "Activity was measured in triplicate,then averaged.",
]
GOOD = [
    "We grew the strain at 30 °C for 6 h in 50 mM buffer.",
    [("The ", ""), ("k", "i"), ("cat", "sub"), (" and ", ""), ("K", "i"), ("m", "sub"),
     (" values were fitted with Vmax constrained.", "")],
    "Table 1. Kinetic constants of MDH",
    "Fig. 1. Growth curve of the strain.",
]


def test_each_rule_family_fires_on_a_violating_document(tmp_path):
    got = codes(findings(tmp_path, BAD))
    for want in ("UNIT_SPACE", "UNIT_SPELLING", "SPECIES_SPACE", "KINETICS_CASE",
                 "PUNCT_SPACE", "CAPTION_PERIOD"):
        assert want in got, sorted(got)


def test_clean_document_is_silent(tmp_path):
    fs = [f for f in findings(tmp_path, GOOD) if f["code"] != "SPECIES_ITALIC_UNVERIFIED"]
    assert fs == []


def test_only_table_captions_may_not_end_in_a_period(tmp_path):
    fs = [f for f in findings(tmp_path, ["Fig. 1. Growth curve.", "Table 2. Rate constants."])
          if f["code"] == "CAPTION_PERIOD"]
    assert [f["paragraph"] for f in fs] == [2]


def test_superscripted_cofactor_charge_passes_plain_plus_fails(tmp_path):
    good = findings(tmp_path, [[("The NAD", ""), ("+", "sup"), (" pool was measured.", "")]])
    assert "COFACTOR_CHARGE" not in codes(good)
    bad = findings(tmp_path, [[("The NAD", ""), ("+", ""), (" pool was measured.", "")]])
    assert "COFACTOR_CHARGE" in codes(bad)


def test_kcat_over_km_depends_on_run_formatting(tmp_path):
    typeset = [[("the ", ""), ("k", "i"), ("cat", "sub"), ("/K", "i"), ("m", "sub"), (" of MDH", "")]]
    assert "KINETICS_CASE" not in codes(findings(tmp_path, typeset))
    flat = [[("the ", ""), ("K", ""), ("m", ""), (" of MDH", "")]]
    assert "KINETICS_CASE" in codes(findings(tmp_path, flat))


def test_citation_superscript_does_not_glue_to_number(tmp_path):
    fs = findings(tmp_path, [[("yields reached 70.0%", ""), ("4-6", "sup"), (". The route is long.", "")]])
    assert not codes(fs) & {"UNIT_SPACE", "UNIT_SPELLING"}


def test_real_missing_space_after_period_fires(tmp_path):
    fs = findings(tmp_path, ["The route ends at L-xylulose.The next step is separate."])
    assert [f["code"] for f in fs].count("PUNCT_SPACE") == 1


def test_only_filter_narrows(tmp_path):
    fs = findings(tmp_path, BAD, only={"KINETICS_CASE"})
    assert fs and codes(fs) == {"KINETICS_CASE"}


def test_cli_exit_codes_and_json(tmp_path):
    run = lambda *a: subprocess.run([sys.executable, str(SCRIPTS / "notation_check.py"), *map(str, a)],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace")
    bad = make_docx(tmp_path / "bad.docx", BAD)
    good = make_docx(tmp_path / "good.docx", GOOD)
    out = tmp_path / "o.json"
    r = run(bad, "--json", out)
    assert r.returncode == 1
    assert json.loads(out.read_text(encoding="utf-8"))["findings"]
    assert run(good).returncode in (0, 1)  # species locate may still advise; no rule finding
    assert "UNIT_SPACE" not in run(good).stdout
    assert run(tmp_path / "missing.docx").returncode == 2
