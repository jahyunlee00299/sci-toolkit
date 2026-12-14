"""English spelling: British->American variants, known misspellings, optional dictionary.

Three layers, in order of precision (measured on the seeded corpus, see
references/tool_evaluation.md):

1. British -> American (references/en_british_american.tsv, American spelling policy expanded).
   Explicit word forms only -- never a stem regex, so ``catalyst``/``analyses``/``optimistic``
   cannot match. Lowercase hits carry a certain fix; Capitalized hits may be proper nouns
   (``Centre for ...``) and are reported without a certain fix.
2. Known misspellings (references/en_typos.tsv, curated) plus codespell's dictionary when the
   ``codespell`` package is importable. A single suggestion = certain fix; several = review.
3. Unknown-word check against pyspellchecker's list, filtered (known base form, known after
   a common prefix, a frequent word within 2 edits must exist). INFO only, never a fix: on
   the corpus it adds a few true typos for ~15 false positives per 200 lines of our docs,
   too noisy to block on (references/tool_evaluation.md). On by default when installed.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .masking import Doc, line_col
from .model import INFO, WARNING, Finding

REF = Path(__file__).resolve().parents[2] / "references"
EN_WORD_RE = re.compile(r"(?<![\w'])[A-Za-z]+(?:'[a-z]+)?(?![\w])")


def _read_pairs(name: str) -> dict[str, str]:
    out = {}
    p = REF / name
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        wrong, right = line.split("\t")[:2]
        out[wrong.strip().lower()] = right.strip()
    return out


SUFFIX_FAMILIES = {
    # family -> list of (british_suffix, american_suffix) appended to the stem
    "ise": [("ise", "ize"), ("ises", "izes"), ("ised", "ized"), ("ising", "izing"),
            ("isation", "ization"), ("isations", "izations"), ("iser", "izer"),
            ("isers", "izers")],
    "yse": [("yse", "yze"), ("ysed", "yzed"), ("ysing", "yzing"), ("yser", "yzer"),
            ("ysers", "yzers")],
    "our": [("our", "or"), ("ours", "ors"), ("oured", "ored"), ("ouring", "oring"),
            ("ourful", "orful"), ("ourless", "orless"), ("ourable", "orable"),
            ("ourite", "orite"), ("ourites", "orites"), ("ourant", "orant"),
            ("ourants", "orants"), ("ourings", "orings"), ("ourly", "orly"),
            ("oural", "oral"), ("ourer", "orer")],
    "re": [("re", "er"), ("res", "ers"), ("red", "ered"), ("ring", "ering")],
    "ll": [("led", "ed"), ("ling", "ing"), ("ler", "er"), ("lers", "ers")],
}


@lru_cache(maxsize=None)
def british_table() -> dict[str, str]:
    """lowercase British form -> American form."""
    table: dict[str, str] = {}
    p = REF / "en_british_american.tsv"
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if parts[0].startswith("@"):            # @family<TAB>stem[<TAB>american stem]
            fam, stem = parts[0][1:], parts[1]
            am_stem = parts[2] if len(parts) > 2 else stem
            for bs, as_ in SUFFIX_FAMILIES[fam]:
                table[(stem + bs).lower()] = am_stem + as_
        else:
            table[parts[0].lower()] = parts[1]
    for keep in ("analyses", "catalyses", "paralyses"):      # valid plural nouns
        table.pop(keep, None)
    return table


@lru_cache(maxsize=None)
def typo_table(use_codespell: bool = True) -> dict[str, list[str]]:
    """lowercase misspelling -> candidate corrections (curated list wins)."""
    table: dict[str, list[str]] = {}
    if use_codespell:
        try:
            import codespell_lib  # type: ignore
            data = Path(codespell_lib.__file__).parent / "data" / "dictionary.txt"
            for line in data.read_text(encoding="utf-8").splitlines():
                if "->" not in line:
                    continue
                wrong, rights = line.split("->", 1)
                cands = [r.strip() for r in rights.split(",") if r.strip()]
                if cands:
                    table[wrong.strip().lower()] = cands
        except Exception:
            pass
    for w, r in _read_pairs("en_typos.tsv").items():
        table[w] = [x.strip() for x in r.split(",") if x.strip()]
    for w in _read_list("en_domain_words.txt"):     # domain words are never typos
        table.pop(w.lower(), None)
    return table


def _read_list(name: str) -> list[str]:
    p = REF / name
    if not p.exists():
        return []
    return [w.strip() for w in p.read_text(encoding="utf-8").splitlines()
            if w.strip() and not w.startswith("#")]


@lru_cache(maxsize=None)
def domain_words() -> frozenset:
    return frozenset(w.lower() for w in _read_list("en_domain_words.txt"))


def match_case(src: str, repl: str) -> str:
    if src.isupper() and len(src) > 1:
        return repl.upper()
    if src[:1].isupper():
        return repl[:1].upper() + repl[1:]
    return repl


SENT_START_RE = re.compile(r"(?:^|[.!?:]\s+|^\s*[-*#>|]+\s*|\n\s*)$")


def _sentence_initial(text: str, start: int) -> bool:
    head = text[max(0, start - 6):start]
    line_head = text[text.rfind("\n", 0, start) + 1:start]
    return bool(SENT_START_RE.search(head)) or not line_head.strip(" \t-*#>|0123456789.()[]")


def check_english(doc: Doc, path: str = "", use_codespell: bool = True,
                  dictionary: bool = False) -> list[Finding]:
    text = doc.prose
    brit = british_table()
    typos = typo_table(use_codespell)
    dom = domain_words()
    spell = _dictionary() if dictionary else None
    out: list[Finding] = []
    for m in EN_WORD_RE.finditer(text):
        tok = m.group(0)
        low = tok.lower()
        if low in dom:
            continue
        a, b = m.span()
        prot = doc.is_protected(a, b)
        ln, col = line_col(text, a)
        if low in brit:
            am = match_case(tok, brit[low])
            proper = tok[:1].isupper() and not _sentence_initial(text, a)
            out.append(Finding(
                "en-british", INFO if (prot or proper) else WARNING, ln, col, tok,
                f"British spelling; American is '{am}' (American spelling)"
                + (" -- capitalized mid-sentence, may be a proper noun" if proper else ""),
                rule="en:british", fix=am, certain=not (prot or proper or tok.isupper()),
                path=path, protected=prot))
            continue
        if low in typos and not tok.isupper() and _typo_plausible(tok, low, text, a, b):
            cands = typos[low]
            fix = match_case(tok, cands[0])
            out.append(Finding(
                "en-typo", INFO if prot else WARNING, ln, col, tok,
                f"misspelling; did you mean {' / '.join(cands[:3])}?", rule="en:typo",
                fix=fix if len(cands) == 1 else None,
                certain=len(cands) == 1 and not prot, path=path, protected=prot))
            continue
        if spell is not None and _dictionary_candidate(tok) and _unknown(tok, spell):
            out.append(Finding("en-unknown", INFO, ln, col, tok,
                               f"not in the English word list; closest: {spell.correction(tok)} "
                               f"(domain term? add it to references/en_domain_words.txt)",
                               rule="en:dictionary", path=path, protected=prot))
    return out


@lru_cache(maxsize=None)
def curated_typos() -> frozenset:
    return frozenset(_read_pairs("en_typos.tsv"))


def _typo_plausible(tok: str, low: str, text: str, a: int, b: int) -> bool:
    """codespell hits need a whole lowercase-or-sentence-initial word of 4+ letters: short
    fragments (mis-, -ure), abbreviations (Nat. Commun.) and Capitalized names are skipped.
    Curated rows always apply."""
    if low in curated_typos():
        return True
    if len(tok) < 4:
        return False
    if (a > 0 and text[a - 1] == "-") or text[b:b + 1] == "-":
        return len(tok) > 5
    if tok[:1].isupper() and (not _sentence_initial(text, a) or text[b:b + 1] == "."):
        return False
    return True


def _dictionary_candidate(tok: str) -> bool:
    """Only plain lowercase words of 4+ letters go to the dictionary layer."""
    return tok.islower() and len(tok) >= 4 and "'" not in tok


SUFFIXES = (("ies", "y"), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e"), ("ing", ""),
            ("ing", "e"), ("er", ""), ("ers", ""), ("ly", ""), ("ness", ""), ("able", ""),
            ("ation", "ate"))
PREFIXES = ("re", "un", "pre", "non", "multi", "sub", "over", "under", "co", "de", "bio", "photo",
            "auto", "meta", "micro", "nano", "super", "inter", "anti")


def _unknown(tok: str, spell) -> bool:
    """Unknown = not in the list, no known base form, and a frequent word 1 edit away."""
    known = spell.known_words
    if tok in known:
        return False
    for suf, rep in SUFFIXES:
        if tok.endswith(suf) and tok[:-len(suf)] + rep in known:
            return False
    for pre in PREFIXES:
        rest = tok[len(pre):]
        if tok.startswith(pre) and len(rest) >= 4 and rest in known:
            return False
    return spell.correction(tok) is not None


LETTERS = "abcdefghijklmnopqrstuvwxyz"


def edits1(w: str) -> set:
    splits = [(w[:i], w[i:]) for i in range(len(w) + 1)]
    out = {a + b[1:] for a, b in splits if b}
    out |= {a + b[1] + b[0] + b[2:] for a, b in splits if len(b) > 1}
    out |= {a + c + b[1:] for a, b in splits if b for c in LETTERS}
    out |= {a + c + b for a, b in splits for c in LETTERS}
    return out


class _Spell:
    """Frequency word list with a fast 1-edit corrector (pyspellchecker's own distance-2
    search took ~1 s per word on Windows -- measured 85 s for one 65 kB markdown file)."""
    MIN_COUNT = 50

    def __init__(self, freq: dict):
        self.freq = freq
        self.known_words = frozenset(freq) | domain_words()
        self._cache: dict = {}

    def correction(self, w: str):
        if w not in self._cache:
            cands = [c for c in edits1(w) if self.freq.get(c, 0) >= self.MIN_COUNT]
            self._cache[w] = max(cands, key=self.freq.get) if cands else None
        return self._cache[w]


@lru_cache(maxsize=None)
def _dictionary():
    """pyspellchecker word list (MIT), or None when the package is missing."""
    try:
        from spellchecker import SpellChecker  # type: ignore
    except ImportError:
        return None
    return _Spell(dict(SpellChecker(language="en").word_frequency.dictionary))
