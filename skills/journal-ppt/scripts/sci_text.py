"""sci_text.py -- deterministic sub/superscript normalisation for slide text.

Lanes write `CO2`, `h-1`, `cm-2`, `Na2HPO4` as plain ASCII; academic-term-rules and
style_spec §6 want `CO₂`, `h⁻¹`, `cm⁻²`, `Na₂HPO₄`. `normalize()` rewrites only
patterns that cannot be anything else (a unit token followed by -1/-2/-3, or a formula
from a closed list), so a label such as `CSTR-1`, `LABEL-1` or `C2 products` is untouched.
qc_numbers already reads the Unicode superscripts back as `^n`, so the numeric check
is unaffected.
"""
from __future__ import annotations

import re

_SUB = str.maketrans("0123456789+-", "₀₁₂₃₄₅₆₇₈₉₊₋")
_SUP = {"1": "¹", "2": "²", "3": "³"}

# unit tokens that take a negative exponent (kept closed on purpose)
_UNITS = r"(?:cm|mm|m|L|mL|uL|µL|g|mg|µg|kg|mol|mmol|µmol|M|mM|h|min|s|d|V|A|mA|W)"
_NEG_EXP = re.compile(rf"(?<![A-Za-z0-9])({_UNITS})\s?[-−–]([1-3])(?![0-9A-Za-z])")

# closed formula list; digits after an element symbol become subscripts
_FORMULAS = (
    "CO2", "H2O2", "H2O", "O2", "H2", "CH4", "C2H4", "NaHCO3", "KHCO3",
    "Na3PO4", "Na2HPO4", "NaH2PO4", "K2HPO4", "KH2PO4",
    "NaOH", "KOH", "MgCl2", "CaCl2", "MnCl2", "ZnCl2", "CoCl2", "NH4Cl", "MgSO4", "Na2SO4",
)
_FORMULA = re.compile(
    r"(?<![A-Za-z0-9])(" + "|".join(sorted(map(re.escape, _FORMULAS), key=len, reverse=True))
    + r")(?![A-Za-z0-9])"
)
_COFACTOR = re.compile(r"(?<![A-Za-z0-9])(NADP|NAD)\+")
_ION = re.compile(r"(?<![A-Za-z0-9])(Mg|Ca|Zn|Mn|Cu|Fe)2\+")


def _sub_digits(formula: str) -> str:
    return re.sub(r"\d+", lambda m: m.group(0).translate(_SUB), formula)


def normalize(text: str) -> str:
    """Return `text` with unit exponents superscripted and listed formulas subscripted."""
    if not text:
        return text
    t = _NEG_EXP.sub(lambda m: f"{m.group(1)}⁻{_SUP[m.group(2)]}", text)
    t = _FORMULA.sub(lambda m: _sub_digits(m.group(1)), t)
    t = _COFACTOR.sub(lambda m: m.group(1) + "⁺", t)
    t = _ION.sub(lambda m: m.group(1) + "²⁺", t)
    return t
