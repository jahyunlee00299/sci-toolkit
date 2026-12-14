"""Korean spelling and spacing: a rule table built from the NIKL orthography (한글 맞춤법),
the standard loanword spellings (외래어 표기법) and the NIKL frequent-error material, plus
jongseong-aware rules that need the previous syllable (률/율, particles, ㄹ + 수/것/때/께).

Why rules and not a dictionary: on the seeded corpus the Korean hunspell dictionary (spylls)
flagged most clean scientific lines (compounds, loanwords, enzyme names) and kiwipiepy's typo
model caught almost none of the seeded errors (references/tool_evaluation.md). Rules only
fire on forms that are wrong by an explicit orthography article, so precision stays high;
recall is limited to what the table names -- context errors (로서/로써, 결재/결제, 낫다/낳다,
되/돼 inside a valid-looking eojeol) are out of reach without a full grammar checker.

Each rule has ``certain``: True only when the wrong form is not a standard word and has
exactly one correction, so `fix --apply` may write it.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .masking import Doc, line_col
from .model import INFO, WARNING, Finding

REF = Path(__file__).resolve().parents[2] / "references"
H = "가-힣"
SBASE = 0xAC00


def jong(ch: str) -> int:
    """Final-consonant index of a Hangul syllable (0 = open syllable, 4 = ㄴ, 8 = ㄹ)."""
    o = ord(ch) - SBASE
    return o % 28 if 0 <= o < 11172 else -1


def jung(ch: str) -> int:
    o = ord(ch) - SBASE
    return (o % 588) // 28 if 0 <= o < 11172 else -1


# medial vowels that end an -아/-어 connective (ㅏ ㅐ ㅑ ㅓ ㅔ ㅕ ㅘ ㅙ ㅝ ㅞ)
CONNECTIVE_JUNG = {0, 1, 2, 4, 5, 6, 9, 10, 14, 15}


@dataclass(frozen=True)
class Rule:
    rid: str
    category: str
    pattern: re.Pattern
    repl: str | None
    certain: bool
    message: str


@lru_cache(maxsize=None)
def table_rules() -> tuple[Rule, ...]:
    rules = []
    with open(REF / "ko_rules.tsv", encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE) if r and not r[0].startswith("#")]
    for rid, cat, certain, pat, repl, msg, *_ in rows:
        rules.append(Rule(rid, cat, re.compile(pat), repl or None, certain == "Y", msg))
    return tuple(rules)


def _f(doc, path, a, b, token, cat, rid, msg, fix, certain):
    ln, col = line_col(doc.prose, a)
    prot = doc.is_protected(a, b)
    return Finding(f"ko-{cat}", INFO if prot else WARNING, ln, col, token, msg, rule=rid,
                   fix=fix, certain=certain and not prot, path=path, protected=prot)


def _table(doc: Doc, path: str) -> list[Finding]:
    out = []
    for r in table_rules():
        for m in r.pattern.finditer(doc.prose):
            tok = m.group(0)
            fix = m.expand(r.repl) if r.repl else None
            out.append(_f(doc, path, m.start(), m.end(), tok, r.category, r.rid, r.message,
                          fix, r.certain and fix is not None))
    return out


# -- jongseong-aware rules -----------------------------------------------------------------

RYUL_RE = re.compile(rf"([{H}])(율|률)")
EOJEOL_RE = re.compile(rf"[{H}]+")
LO_NOUNS = ("경로", "통로", "진로", "항로", "선로", "공로", "활로", "퇴로", "혈로", "육로", "언로",
            "행로", "침로", "원로", "장로", "근로", "폭로", "난로", "용광로", "탄로", "등로", "항공로")
# nouns: may end a compound (시골마을, 염화수은) -> suffix match
EUL_NOUNS = ("마을", "가을", "고을")
EUN_NOUNS = ("수은", "보은")
# verb forms (ㅅ-irregular / 으-stems) and given names -> exact eojeol match only
EUL_EXACT = {"이을", "지을", "나을", "부을", "그을", "저을", "모을", "주을"}
EUN_EXACT = {"이은", "지은", "나은", "부은", "그은", "저은", "모은", "하은", "다은", "서은", "예은",
             "가은", "소은", "채은", "시은", "세은", "혜은", "유은", "주은"}
SU_RE = re.compile(rf"([{H}])수(\s?)(있|없)")
SPACE_SU_RE = re.compile(rf"(?<=[{H}] )수(있|없)")
GEOT_RE = re.compile(rf"([{H}])것(?=이|을|은|도|만|으로|이다|입니다)")
GEOT_OK = ("날것", "별것", "들것", "탈것")
TTAE_RE = re.compile(rf"([{H}])때(?=는|에|마다|도|까지|만|[^{H}]|$)")
TTAE_OK = ("밀물때", "썰물때")
YA_RE = re.compile(rf"([{H}])야(한다|할|하는|합니다|했다|했던|하며|하고|하지|하므로|하겠|해서|해요|함)")
KKE_RE = re.compile(rf"([{H}])께(요)?(?![{H}])")
IYEYO_RE = re.compile(rf"([{H}])이예요")


def _jong_rules(doc: Doc, path: str) -> list[Finding]:
    t = doc.prose
    out = []
    for m in RYUL_RE.finditer(t):
        x, s = m.group(1), m.group(2)
        j = jong(x)
        want = "율" if j in (0, 4) else "률"
        if s != want:
            a = m.start(1)
            out.append(_f(doc, path, a, m.end(), x + s, "ryul", "KO-RYUL",
                          "한글 맞춤법 제11항 붙임1: 모음이나 ㄴ 받침 뒤는 '율', 그 밖의 받침 뒤는 '률'",
                          x + want, True))
    for m in EOJEOL_RE.finditer(t):
        w = m.group(0)
        if len(w) < 2:
            continue
        a, b = m.span()
        x, p = w[-2], w[-1]
        if p == "를" and jong(x) > 0:
            out.append(_f(doc, path, a, b, w, "particle", "KO-PART-REUL",
                          "받침 있는 말 뒤 목적격 조사는 '을'", w[:-1] + "을", True))
        elif p == "와" and jong(x) > 0:
            out.append(_f(doc, path, a, b, w, "particle", "KO-PART-WA",
                          "받침 있는 말 뒤 접속·부사격 조사는 '과'", w[:-1] + "과", True))
        elif w.endswith("으로") and len(w) >= 3 and jong(w[-3]) in (0, 8):
            certain = jong(w[-3]) == 0
            out.append(_f(doc, path, a, b, w, "particle", "KO-PART-EURO",
                          "받침 없는 말이나 ㄹ 받침 뒤는 '로'", w[:-2] + "로", certain))
        elif p == "로" and jong(x) not in (-1, 0, 8) and not w.endswith(LO_NOUNS):
            out.append(_f(doc, path, a, b, w, "particle", "KO-PART-RO",
                          "ㄹ 이외의 받침 뒤 조사는 '으로' (명사 '-로'이면 무시)",
                          w[:-1] + "으로", False))
        elif p == "을" and jong(x) == 0 and not (w.endswith(EUL_NOUNS) or w in EUL_EXACT):
            out.append(_f(doc, path, a, b, w, "particle", "KO-PART-EUL",
                          "받침 없는 말 뒤 목적격 조사는 '를' (동사 활용형이면 무시)",
                          w[:-1] + "를", False))
        elif p == "은" and jong(x) == 0 and not (w.endswith(EUN_NOUNS) or w in EUN_EXACT):
            out.append(_f(doc, path, a, b, w, "particle", "KO-PART-EUN",
                          "받침 없는 말 뒤 보조사는 '는' (동사 활용형·이름이면 무시)",
                          w[:-1] + "는", False))
    for m in SU_RE.finditer(t):
        x = m.group(1)
        if jong(x) == 8:
            out.append(_f(doc, path, m.start(1), m.end(), m.group(0), "spacing", "KO-SP-SU",
                          "의존 명사 '수'는 띄어 쓴다 (한글 맞춤법 제42항)",
                          f"{x} 수 {m.group(3)}", True))
    for m in SPACE_SU_RE.finditer(t):
        out.append(_f(doc, path, m.start(), m.end(), m.group(0), "spacing", "KO-SP-SU2",
                      "'수'와 '있다/없다'는 띄어 쓴다", f"수 {m.group(1)}", True))
    for m in GEOT_RE.finditer(t):
        x = m.group(1)
        if jong(x) == 8 and not any(t[m.start(1):m.end() + 1].startswith(ok) for ok in GEOT_OK):
            out.append(_f(doc, path, m.start(1), m.end(), x + "것", "spacing", "KO-SP-GEOT",
                          "의존 명사 '것'은 띄어 쓴다 (제42항)", f"{x} 것", False))
    for m in TTAE_RE.finditer(t):
        x = m.group(1)
        word_start = t.rfind(" ", 0, m.start(1)) + 1
        word = t[word_start:m.end()]
        if jong(x) == 8 and not word.endswith(TTAE_OK):
            out.append(_f(doc, path, m.start(1), m.end(), x + "때", "spacing", "KO-SP-TTAE",
                          "관형형 뒤 '때'는 띄어 쓴다", f"{x} 때", False))
    for m in YA_RE.finditer(t):
        x = m.group(1)
        if jong(x) == 0 and jung(x) in CONNECTIVE_JUNG:
            out.append(_f(doc, path, m.start(1), m.end(), m.group(0), "spacing", "KO-SP-YA",
                          "'-어야 하다'의 보조 용언 '하다'는 띄어 쓴다",
                          f"{x}야 {m.group(2)}", True))
    for m in KKE_RE.finditer(t):
        x = m.group(1)
        if jong(x) == 8 and x != "들":
            out.append(_f(doc, path, m.start(1), m.end(), m.group(0), "spelling", "KO-KKE",
                          "'-ㄹ게'는 예사소리로 적는다 (제53항)", x + "게" + (m.group(2) or ""), True))
    for m in IYEYO_RE.finditer(t):
        x = m.group(1)
        if t[max(0, m.start(1) - 1):m.start(1) + 1] == "아니":
            continue
        fix = x + ("이에요" if jong(x) > 0 else "예요")
        out.append(_f(doc, path, m.start(1), m.end(), m.group(0), "spelling", "KO-IYEYO",
                      "'이에요'(받침 뒤) / '예요'(받침 없는 말 뒤)", fix, True))
    return out


def check_korean(doc: Doc, path: str = "", spacing_engine: bool = False) -> list[Finding]:
    out = _table(doc, path) + _jong_rules(doc, path)
    if spacing_engine:
        out += kiwi_spacing(doc, path)
    return _dedupe(out)


def _dedupe(found: list[Finding]) -> list[Finding]:
    """Keep the first finding for overlapping spans on one line (table rules win)."""
    kept: list[Finding] = []
    for f in sorted(found, key=lambda f: (f.line, f.col, -len(f.token))):
        if kept and kept[-1].line == f.line and f.col < kept[-1].end:
            continue
        kept.append(f)
    return kept


@lru_cache(maxsize=None)
def _kiwi():
    try:
        from kiwipiepy import Kiwi  # type: ignore
    except ImportError:
        return None
    return Kiwi()


def kiwi_spacing(doc: Doc, path: str) -> list[Finding]:
    """Optional: spaces kiwipiepy would insert. Review-only (no certain fix)."""
    kiwi = _kiwi()
    if kiwi is None:
        return []
    out = []
    base = 0
    for line in doc.prose.split("\n"):
        if re.search(rf"[{H}]", line):
            spaced = kiwi.space(line, reset_whitespace=False)
            i = j = 0
            while i < len(line) and j < len(spaced):
                if line[i] == spaced[j]:
                    i += 1
                    j += 1
                    continue
                if spaced[j] == " ":
                    a = line.rfind(" ", 0, i) + 1
                    b = line.find(" ", i)
                    b = len(line) if b < 0 else b
                    out.append(_f(doc, path, base + a, base + b, line[a:b], "spacing",
                                  "KO-SP-KIWI", "kiwipiepy would insert a space here", None,
                                  False))
                    j += 1
                    continue
                i += 1
        base += len(line) + 1
    return out
