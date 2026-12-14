> Implemented by `skills/manuscript-pipeline/scripts/body_typo_lint.py`.

## 12. TYPO_PATTERNS (Auto-detection regex)

```python
TYPO_PATTERNS = [
    (r'\bul\b', 'µL'), (r'\buL\b', 'µL'), (r'\buM\b', 'µM'),
    (r'\bml\b', 'mL'), (r'\bhr\b', 'h'), (r'\bhrs\b', 'h'), (r'\bRPM\b', 'rpm'),
    (r'℃', '°C'), (r'(\d)°C', r'\1 °C'), (r'(\d)mM', r'\1 mM'),
    (r'n=(\d)', r'n = \1'), (r'mean ± standard deviation', 'mean ± SD'),
    (r'pH (\d)-(\d)', r'pH \1–\2'), (r'(\d+)-(\d+) °C', r'\1–\2 °C'),
    # NADP first — substituting 'NAD+' first would corrupt the front of 'NADP+'.
    # Don't add a trailing \b: '+' is a non-word character, so in most real
    # sentences where it's followed by whitespace or punctuation (e.g.
    # 'NAD+ regeneration'), the boundary never fires and the rule is
    # effectively dead (confirmed by measurement). 'NAD+-dependent'
    # is also a correction target — the superscript form is still correct
    # even in a hyphenated modifier (§3).
    (r'\bNADP\+', 'NADP⁺'), (r'\bNAD\+(?!P)', 'NAD⁺'),
    (r'supertanant', 'supernatant'), (r'seperati', 'separati'),
]

MANUAL_REVIEW = [
    "Gene name italics (Genus species)",
    "Gene name italics·lowercase (lacZ, adhE, etc.)",
    "Protein/enzyme abbreviation full name at first mention",
    "Figure number present",
    "Caption experimental condition completeness",
    "Relative amount normalization basis explicit",
    "Error bar definition (SD/SEM/CI)",
    "n = 3 independent experiments notation",
    "Km determination [S] range appropriateness",
]
```

### 12a. PUNCT_SPACE_FLAGS — missing space after sentence punctuation [Auto-detectable, FLAG-ONLY]

FLAG-ONLY PUNCT_SPACE_FLAGS: missing space after sentence punctuation; every match must be checked against PUNCT_SPACE_WHITELIST before acting. Details: references/punct-cofactor-space-flags.md

### 12b. COFACTOR_SPACE_FLAGS — missing space after cofactor/superscript symbol [Auto-detectable, FLAG-ONLY]

FLAG-ONLY COFACTOR_SPACE_FLAGS: missing space after cofactor/superscript symbol; every match must be checked against COFACTOR_SPACE_WHITELIST before acting. Details: references/punct-cofactor-space-flags.md
