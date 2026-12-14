"""Foreign-script, accent and Latin-script foreign-prose detectors.

Policy: text is Korean or English only.
  * a letter from any script other than Latin, Hangul or Greek -> CRITICAL foreign-script
    (Han, Kana, Cyrillic, Arabic, Hebrew, Thai, Devanagari, ...). Scientific letter-like
    symbols (micro sign, angstrom sign, mathematical alphanumerics, modifier letters) pass.
  * CJK punctuation / fullwidth forms / katakana middle dot -> WARNING cjk-punct: they mark
    text pasted from a CJK source even when no foreign letter survived.
  * a Latin letter with a diacritic -> WARNING accent, unless the whole token is on the
    proper-name allowlist (author names in citations are data, e.g. Mueller with an umlaut).
  * a Latin-script line whose function words are German/French/Spanish/Portuguese/Italian/
    Dutch rather than English -> WARNING latin-foreign (stopword-ratio detector).
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from .masking import Doc, line_col
from .model import CRITICAL, INFO, WARNING, Finding

REF = Path(__file__).resolve().parents[2] / "references"

ALLOWED_SCRIPTS = {"LATIN", "HANGUL", "GREEK"}
# letter-category code points whose Unicode name does not start with a script word
ALLOWED_NAME_PREFIXES = (
    "MICRO SIGN", "ANGSTROM SIGN", "KELVIN SIGN", "OHM SIGN", "MATHEMATICAL", "MODIFIER LETTER",
    "SUPERSCRIPT", "SUBSCRIPT", "FEMININE ORDINAL", "MASCULINE ORDINAL", "DOUBLE-STRUCK",
    "SCRIPT CAPITAL", "SCRIPT SMALL", "BLACK-LETTER", "PLANCK CONSTANT", "INFORMATION SOURCE",
    "TURNED", "NUMERO SIGN", "ESTIMATED SYMBOL", "COMBINING", "PARENTHESIZED", "CIRCLED",
)
SCRIPT_ALIASES = {"CJK": "HAN", "IDEOGRAPHIC": "HAN", "HIRAGANA": "KANA", "KATAKANA": "KANA",
                  "HALFWIDTH": "KANA", "BOPOMOFO": "BOPOMOFO", "YI": "YI"}
CJK_PUNCT_RANGES = ((0x3000, 0x303F), (0xFF00, 0xFFEF), (0x30FB, 0x30FB), (0xFE30, 0xFE4F))
# brackets that Korean typography uses too (titles, section heads): not evidence of CJK text
CJK_PUNCT_OK = {0x3008, 0x3009, 0x300A, 0x300B, 0x300C, 0x300D, 0x300E, 0x300F, 0x3010, 0x3011}


def char_script(ch: str) -> str | None:
    """Script word for a LETTER, 'OK' for an allowed letter-like symbol, None for non-letters."""
    if not unicodedata.category(ch).startswith("L"):
        return None
    name = unicodedata.name(ch, "")
    if not name:
        return "UNKNOWN"
    if name.startswith(ALLOWED_NAME_PREFIXES):
        return "OK"
    first = name.split()[0]
    if first in ("FULLWIDTH",):
        return "LATIN" if "LATIN" in name else "FULLWIDTH"
    return SCRIPT_ALIASES.get(first, first)


def _is_cjk_punct(ch: str) -> bool:
    o = ord(ch)
    if o in CJK_PUNCT_OK:
        return False
    return any(a <= o <= b for a, b in CJK_PUNCT_RANGES) and not unicodedata.category(ch).startswith("L")


@lru_cache(maxsize=None)
def accent_allowlist() -> frozenset:
    p = REF / "allow_accented_names.txt"
    if not p.exists():
        return frozenset()
    return frozenset(w.strip() for w in p.read_text(encoding="utf-8").splitlines()
                     if w.strip() and not w.startswith("#"))


WORD_RE = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*")
NAME_CONTEXT_RE = re.compile(r"^\s*(?:et al\.|and\b|,\s*[A-Z]\.|\(\d{4})")


SPECIAL_LATIN = set("\u00f8\u00d8\u0142\u0141\u0111\u0110\u00df\u00e6\u00c6\u0153\u0152\u0131\u014b\u014a\u00fe\u00de\u00f0\u00d0")


def is_accented_latin(ch: str) -> bool:
    """A Latin letter carrying a diacritic (NFD has a combining mark) or a non-English Latin
    letter (o-stroke, l-stroke, sharp s, ae, ...). Subscript/superscript/small-capital letters (subscript t, small-capital D in D-glucose)
    are notation, not accents."""
    if ord(ch) < 128 or not unicodedata.category(ch).startswith("L"):
        return False
    name = unicodedata.name(ch, "")
    if not name.startswith("LATIN") or any(k in name for k in ("SUBSCRIPT", "SUPERSCRIPT",
                                                                 "SMALL CAPITAL", "MODIFIER")):
        return False
    if ch in SPECIAL_LATIN:
        return True
    return any(unicodedata.combining(c) for c in unicodedata.normalize("NFD", ch))


def check_scripts(doc: Doc, path: str = "") -> list[Finding]:
    """Foreign letters (CRITICAL), CJK punctuation (WARNING) and accented Latin tokens."""
    text = doc.visible
    out: list[Finding] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ord(ch) < 128:
            i += 1
            continue
        sc = char_script(ch)
        if sc not in (None, "OK") and sc not in ALLOWED_SCRIPTS:
            j = i
            while j < n and (char_script(text[j]) == sc
                             or unicodedata.category(text[j]).startswith("M")
                             or text[j] in " \u3000" and j + 1 < n
                             and char_script(text[j + 1]) == sc):
                j += 1
            run = text[i:j].rstrip()
            ln, col = line_col(text, i)
            out.append(Finding("foreign-script", CRITICAL, ln, col, run,
                               f"{sc} script is not Korean or English", rule=f"script:{sc}",
                               path=path))
            i = j
            continue
        if sc is None and _is_cjk_punct(ch):
            ln, col = line_col(text, i)
            out.append(Finding("cjk-punct", WARNING, ln, col, ch,
                               f"CJK/fullwidth punctuation U+{ord(ch):04X} "
                               f"({unicodedata.name(ch, '?')})", rule="script:cjk-punct",
                               path=path))
        i += 1
    allow = accent_allowlist()
    for m in WORD_RE.finditer(text):
        tok = m.group(0)
        if not any(is_accented_latin(c) for c in tok):
            continue
        if tok in allow or tok.split("-")[0] in allow:
            continue
        ln, col = line_col(text, m.start())
        after = text[m.end():m.end() + 12]
        name_like = tok[0].isupper() and bool(NAME_CONTEXT_RE.match(after))
        sev = INFO if name_like else WARNING
        msg = ("accented Latin token; looks like an author name -- add it to "
               "references/allow_accented_names.txt if it is one" if name_like else
               "accented Latin letter: not English spelling (proper names go on the allowlist)")
        out.append(Finding("accent", sev, ln, col, tok, msg, rule="script:accent", path=path,
                           protected=doc.is_protected(m.start(), m.end())))
    return out


# -- Latin-script foreign prose ------------------------------------------------------------

@lru_cache(maxsize=None)
def stopwords() -> dict[str, frozenset]:
    """language -> distinctive function words (English homographs already removed)."""
    out = {}
    p = REF / "latin_stopwords.tsv"
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        lang, words = line.split("\t", 1)
        out[lang] = frozenset(words.split())
    return out


LATIN_WORD_RE = re.compile(r"[A-Za-z\u00c0-\u024f]+(?:'[A-Za-z]+)?")
MIN_WORDS = 6
MIN_HITS = 3
MIN_RATIO = 0.25


def latin_language_scores(sentence: str) -> tuple[str | None, float, int, int]:
    """Best non-English language for a line: (lang, ratio, hits, n_words)."""
    # function words are lowercase in running prose; single letters (a/e/o/y) and Capitalized
    # tokens (initials, formula atoms, name particles like De/La/Van) are not evidence
    raw = [w for w in LATIN_WORD_RE.findall(sentence) if len(w) >= 2]
    words = [w.lower() for w in raw]
    lower = [w for w in raw if w.islower()]
    if len(words) < MIN_WORDS:
        return None, 0.0, 0, len(words)
    en = stopwords()["en"]
    best = (None, 0.0, 0)
    for lang, sw in stopwords().items():
        if lang == "en":
            continue
        hits = sum(1 for w in lower if w in sw and w not in en)
        ratio = hits / len(words)
        if hits > best[2]:
            best = (lang, ratio, hits)
    en_hits = sum(1 for w in words if w in en)
    lang, ratio, hits = best
    if lang is None or hits < MIN_HITS or ratio < MIN_RATIO or hits <= en_hits:
        return None, ratio, hits, len(words)
    return lang, ratio, hits, len(words)


SENT_SPLIT_RE = re.compile(r"(?<=[.!?;:])\s+|\n")


def check_latin_foreign(doc: Doc, path: str = "") -> list[Finding]:
    out = []
    text = doc.prose
    pos = 0
    for seg in SENT_SPLIT_RE.split(text):
        start = text.find(seg, pos) if seg else pos
        pos = start + len(seg)
        if not seg.strip():
            continue
        lang, ratio, hits, nw = latin_language_scores(seg)
        if lang:
            lead = len(seg) - len(seg.lstrip())
            ln, col = line_col(text, start + lead)
            out.append(Finding("latin-foreign", WARNING, ln, col, seg.strip()[:80],
                               f"reads as {lang} prose ({hits}/{nw} {lang} function words), "
                               f"not English", rule=f"latin:{lang}", path=path,
                               protected=doc.is_protected(start, start + len(seg))))
    return out
