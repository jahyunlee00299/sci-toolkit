import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sci_text import normalize  # noqa: E402


def test_negative_exponents():
    assert normalize("200 mA cm-2") == "200 mA cm⁻²"
    assert normalize("1.50 mmol h−1 for 100 h") == "1.50 mmol h⁻¹ for 100 h"
    assert normalize("kcat = 3.4 s-1") == "kcat = 3.4 s⁻¹"


def test_formulas():
    assert normalize("CO2 to formate") == "CO₂ to formate"
    assert normalize("Na2HPO4 is needed, Na3PO4 1.2") == "Na₂HPO₄ is needed, Na₃PO₄ 1.2"
    assert normalize("NAD+ and NADP+") == "NAD⁺ and NADP⁺"
    assert normalize("Mg2+") == "Mg²⁺"


def test_untouched_labels():
    for s in ("CSTR-1", "LABEL-1", "C2 products", "Fig. 2-1", "sugar-1", "Enz-A",
              "X129Y", "10-1", "Enz-B", "Cycle-3", "CO2x", "mmol/L/h", "H2O2x"):
        assert normalize(s) == s, s


def test_idempotent():
    s = "CO₂ at 2 mmol h⁻¹ cm⁻²"
    assert normalize(s) == s


def test_salts():
    assert normalize("750 mM MgCl2 step") == "750 mM MgCl₂ step"
    assert normalize("poly-2 and MgCl2x") == "poly-2 and MgCl2x"
