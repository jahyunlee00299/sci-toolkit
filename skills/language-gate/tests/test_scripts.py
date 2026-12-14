# lang-gate: skip-file  (test data carries seeded errors on purpose)
"""Foreign-script, CJK-punctuation, accent and Latin-foreign-prose detectors.

Foreign-script samples are built from code points so this repository never holds a literal
Japanese/Chinese/Cyrillic sentence (a foreign-script push check would block it).
"""
import json
from pathlib import Path

import pytest

from langgate import CRITICAL, INFO, WARNING, Options, check_text

FIX = Path(__file__).resolve().parent / "fixtures"
S = Options(checks=("script",))
L = Options(checks=("latin",))


def u(*cps):
    return "".join(map(chr, cps))


FOREIGN = {
    "HAN": u(0x5B9F, 0x9A13, 0x7D50, 0x679C),
    "KANA": u(0x3053, 0x308C, 0x306F, 0x30C6, 0x30B9, 0x30C8),
    "CYRILLIC": u(0x41F, 0x440, 0x438, 0x432, 0x435, 0x442),
    "ARABIC": u(0x645, 0x631, 0x62D, 0x628, 0x627),
    "HEBREW": u(0x5E9, 0x5DC, 0x5D5, 0x5DD),
    "THAI": u(0xE2A, 0xE27, 0xE31, 0xE2A, 0xE14, 0xE35),
    "DEVANAGARI": u(0x928, 0x92E, 0x938, 0x94D, 0x924, 0x947),
}


@pytest.mark.parametrize("script,word", sorted(FOREIGN.items()))
def test_foreign_script_is_critical(script, word):
    fs = check_text(f"The result {word} was clear. 결과는 {word} 였다.", "md", "", S)
    crit = [f for f in fs if f.category == "foreign-script"]
    assert len(crit) == 2 and all(f.severity == CRITICAL for f in crit)
    assert crit[0].token == word and script in crit[0].message


def test_foreign_script_inside_code_fence_still_caught():
    text = "Intro line.\n```python\nx = 1  # " + FOREIGN["KANA"] + "\n```\n"
    fs = check_text(text, "md", "", S)
    assert [f.line for f in fs if f.category == "foreign-script"] == [3]


@pytest.mark.parametrize("text", [
    "kcat/Km = 12 µM⁻¹ s⁻¹ at 37 °C; ΔG‡ = 54 kJ/mol; α-D-glucose and β-sheet.",
    "Bond length 1.5 Å, 3 Ω resistor, 300 K, ℃ legacy sign, 𝑥 math italic, ᴅ-glucose.",
    "한국어 문장과 English words mixed, with Greek λ and middle dot ·.",
    "Korean title 〈발표〉 uses angle brackets.",
])
def test_allowed_scripts_and_symbols_pass(text):
    assert not [f for f in check_text(text, "md", "", S) if f.severity != INFO]


def test_cjk_punctuation_is_warning():
    fs = check_text("Result" + u(0x3002) + " Next" + u(0xFF08) + "x" + u(0xFF09), "md", "", S)
    assert [f.category for f in fs] == ["cjk-punct"] * 3
    assert all(f.severity == WARNING for f in fs)


def test_accent_warning_and_allowlist():
    fs = check_text("The naïve model and the café result.", "md", "", S)
    assert sorted(f.token for f in fs) == ["café", "naïve"]
    assert all(f.severity == WARNING for f in fs)
    # allowlisted author names pass; unknown name followed by 'et al.' is INFO
    assert not check_text("As Müller and Schrödinger showed.", "md", "", S)
    fs = check_text("As Zúñiga et al. showed.", "md", "", S)
    assert [(f.token, f.severity) for f in fs] == [("Zúñiga", INFO)]


def test_subscript_and_small_capital_letters_are_not_accents():
    assert not check_text("yₜ = φ₁yₜ₋₁ + εₜ and ᴅ-glucose", "md", "", S)


def _latin_rows():
    rows = []
    for line in (FIX / "latin_foreign.tsv").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            rows.append(line.split("\t", 1))
    return rows


def test_latin_foreign_recall_floor():
    rows = _latin_rows()
    hit = sum(1 for _, s in rows if any(f.category == "latin-foreign"
                                        for f in check_text(s, "txt", "", L)))
    assert len(rows) == 16 and hit >= 12          # measured 12/16


def test_latin_foreign_known_misses():
    # Two Portuguese lines are missed by the stopword detector; the one with diacritics is
    # still caught by the accent check, the other is a true miss.
    both = Options(checks=("script", "latin"))
    rows = [s for lang, s in _latin_rows() if lang == "pt"]
    missed = [s for s in rows if not check_text(s, "txt", "", L)]
    assert len(missed) == 2
    assert check_text(missed[1], "txt", "", both)          # the second miss carries an accent
    assert not check_text(missed[0], "txt", "", both)      # no accent, too few cues


def test_latin_foreign_no_false_positive_on_english_and_korean_controls():
    d = json.loads((FIX / "corpus_seeded.json").read_text(encoding="utf-8"))
    controls = [i["text"] for i in d["items"] if not i["span"]]
    assert len(controls) >= 100
    fp = [t for t in controls if check_text(t, "md", "", L)]
    assert fp == []
