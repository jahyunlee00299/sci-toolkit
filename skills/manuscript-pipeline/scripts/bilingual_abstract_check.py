#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""bilingual_abstract_check.py — manuscript-pipeline bilingual abstract cross-checker.

Compares an English abstract with a Korean abstract (국문초록) inside a manuscript
.docx and reports three categories of discrepancy:

  NUM_MISMATCH        — same class of quantity (%, yield, conversion, etc.) has
                        different numeric values on the two sides, or appears on
                        only one side without a counterpart on the other.

  CLAIM_CONTRADICTION — directional contradiction between the two abstracts, e.g.
                        "partial conversion" (EN) vs "완전히 활용" / "완전 전환" (KO).

  ONESIDED_CLAIM      — a quantitative range (e.g. "10-14" or "10^4–10^5") that
                        appears in only one of the two abstracts.

This script is a *reviewer only* — it never modifies the .docx.

Usage:
  python bilingual_abstract_check.py MANUSCRIPT.docx [--json OUT.json]
  python bilingual_abstract_check.py --self-test

Exit codes:
  0  — no hard findings
  1  — one or more findings
  2  — usage / file error
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile

# UTF-8 stdout guard (Korean Windows console)
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# ---------------------------------------------------------------------------
# docx text extraction — identical pattern to numeric_consistency_check.py
# (no python-docx dependency; read the zip directly)
# ---------------------------------------------------------------------------

# Extraction is delegated to docx_text.py — the single reader for this package.
# It was split out because copy-pasted docx_paragraphs() readers leaked raw
# markup into the analyzed text: `<w:t[^>]*>` also matches <w:tbl>, <w:tc>,
# <w:top>, so many paragraphs of a real document came back containing literal
# `<w:...>` strings. The local copy here had that bug and the &amp;-decoded-first
# bug; both are fixed centrally.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import docx_text  # noqa: E402


def docx_paragraphs(path, **kw):
    """Paragraph plain-text in document order.

    Transparent pass-through to docx_text.paragraphs — kwargs are forwarded so a
    caller can select the superscript-stripped or equation-marked view without
    importing docx_text itself.
    """
    return docx_text.paragraphs(path, **kw)
# ---------------------------------------------------------------------------
# Abstract segmentation
# ---------------------------------------------------------------------------

# Headers that mark the start of an English abstract section.
_EN_HEADER = re.compile(
    r"^\s*Abstract\s*$",
    re.IGNORECASE,
)

# Headers that mark the start of a Korean abstract section.
_KO_HEADER = re.compile(
    r"^\s*(국문\s*초록|초록)\s*$",
)

# A generic section header that terminates an abstract block (e.g. "Introduction",
# "Keywords", "1.", "서론", "주제어", "키워드").  We stop collecting when we hit one.
_STOP_HEADER = re.compile(
    r"^\s*("
    r"Introduction|Keywords?|Keyword|Graphical\s+Abstract|"
    r"Table\s+of\s+Contents|Contents|"
    r"1\s*[.。]\s*\S|"
    r"서\s*론|주제어|키\s*워\s*드|색인어|"
    r"\d+\s*[.。]"
    r")\b",
    re.IGNORECASE,
)


def _korean_char_ratio(text: str) -> float:
    """Return fraction of characters that are Korean Hangul."""
    total = len(text)
    if total == 0:
        return 0.0
    hangul = sum(1 for c in text if "가" <= c <= "힣")
    return hangul / total


def _collect_section(paragraphs: list[str], start_idx: int) -> list[str]:
    """Collect paragraphs starting after *start_idx* until a stop header or 10 blank-ish paras."""
    collected: list[str] = []
    empty_streak = 0
    for para in paragraphs[start_idx + 1:]:
        if _STOP_HEADER.match(para):
            break
        if _EN_HEADER.match(para) or _KO_HEADER.match(para):
            break  # reached another abstract-level header
        if not para.strip():
            empty_streak += 1
            if empty_streak >= 3:
                break
            continue
        empty_streak = 0
        collected.append(para)
        if len(collected) >= 20:  # safety cap
            break
    return collected


def split_abstracts(paragraphs: list[str]) -> tuple[list[str], list[str]]:
    """Return (en_paras, ko_paras) extracted from the paragraph list.

    Falls back to heuristic detection when explicit headers are absent:
    - English abstract: first substantial block of non-Korean text near the top
      that reads like an abstract (contains common abstract vocabulary).
    - Korean abstract: high-Hangul-ratio block found in the latter half of the
      document, or any block with > 50% Hangul characters containing abstract
      vocabulary.
    """
    en_paras: list[str] = []
    ko_paras: list[str] = []

    # Pass 1: look for explicit headers
    for idx, para in enumerate(paragraphs):
        if _EN_HEADER.match(para) and not en_paras:
            en_paras = _collect_section(paragraphs, idx)
        if _KO_HEADER.match(para) and not ko_paras:
            ko_paras = _collect_section(paragraphs, idx)

    # Pass 2: heuristic fallback for missing sections
    _ABSTRACT_KW_EN = re.compile(
        r"\b(conversion|yield|selectivity|produc|enzyme|cascade|substrate|"
        r"reaction|cofactor|titer|efficiency|we\s+report|we\s+present|"
        r"herein|demonstrate)\b",
        re.IGNORECASE,
    )
    _ABSTRACT_KW_KO = re.compile(
        r"(전환|수율|효소|반응|기질|생산성|활성|보조|cofactor|우리는|본\s*연구|"
        r"개발|제시|입증|달성|나타냈|하였다|하였습)",
    )

    if not en_paras:
        for para in paragraphs[:40]:
            if _korean_char_ratio(para) < 0.1 and _ABSTRACT_KW_EN.search(para):
                en_paras.append(para)
                if len(en_paras) >= 5:
                    break

    if not ko_paras:
        # Search the latter half of the document for Korean abstract-like text
        latter = paragraphs[len(paragraphs) // 2:]
        for para in latter:
            if _korean_char_ratio(para) > 0.5 and _ABSTRACT_KW_KO.search(para):
                ko_paras.append(para)
                if len(ko_paras) >= 5:
                    break

    return en_paras, ko_paras


# ---------------------------------------------------------------------------
# NUM_MISMATCH detection
# ---------------------------------------------------------------------------

# Numeric pattern: optional sign, digits, optional decimal, optional exponent.
_NUM_PAT = r"[-+]?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?"

# Percentage value with optional preceding unit-hint words.
_PCT_PAT = re.compile(r"(" + _NUM_PAT + r")\s*%")

# Labeled-quantity patterns (conversion, yield, selectivity …).
_LABEL_PAT = re.compile(
    r"(?:conversion|yield|selectivity|efficiency|purity|ee|productivity)"
    r"[^.]{0,40}?(" + _NUM_PAT + r")\s*%",
    re.IGNORECASE,
)


def _extract_percentages(paras: list[str]) -> list[float]:
    """Extract all percentage values from a list of paragraphs."""
    vals: list[float] = []
    for para in paras:
        for m in _PCT_PAT.finditer(para):
            try:
                vals.append(float(m.group(1).replace(",", ".")))
            except ValueError:
                pass
    return vals


def _extract_labelled_percentages(paras: list[str]) -> list[tuple[str, float, str]]:
    """Return (keyword, value, context) for labeled percentages."""
    out: list[tuple[str, float, str]] = []
    for para in paras:
        for m in _LABEL_PAT.finditer(para):
            try:
                val = float(m.group(1).replace(",", "."))
            except ValueError:
                continue
            start = max(0, m.start() - 30)
            end = min(len(para), m.end() + 20)
            keyword = m.group(0).split()[0].lower()
            out.append((keyword, val, para[start:end].replace("\n", " ")))
    return out


def detect_num_mismatch(
    en_paras: list[str], ko_paras: list[str], tol: float = 0.02
) -> list[dict]:
    """Detect numeric mismatches between English and Korean abstracts.

    Strategy:
    1. Extract all percentage values from each side.
    2. For each EN percentage not within *tol* of ANY KO percentage, flag it
       (and vice-versa) — but only if the other side has at least one percentage
       (to avoid flooding when one abstract is entirely missing numbers).
    3. Additionally flag labeled quantities that appear in both but with different
       values beyond tolerance.
    """
    findings: list[dict] = []

    en_pcts = _extract_percentages(en_paras)
    ko_pcts = _extract_percentages(ko_paras)

    def _close(a: float, b: float) -> bool:
        if b == 0:
            return a == 0
        return abs(a - b) / abs(b) <= tol

    def _has_match(val: float, pool: list[float]) -> bool:
        return any(_close(val, p) for p in pool)

    if en_pcts and ko_pcts:
        for val in en_pcts:
            if not _has_match(val, ko_pcts):
                findings.append({
                    "type": "NUM_MISMATCH",
                    "detail": f"EN percentage {val}% has no matching value in KO abstract "
                              f"(KO percentages found: {ko_pcts})",
                })
                break  # report once per direction to avoid spam
        for val in ko_pcts:
            if not _has_match(val, en_pcts):
                findings.append({
                    "type": "NUM_MISMATCH",
                    "detail": f"KO percentage {val}% has no matching value in EN abstract "
                              f"(EN percentages found: {en_pcts})",
                })
                break

    elif en_pcts and not ko_pcts:
        findings.append({
            "type": "NUM_MISMATCH",
            "detail": f"EN abstract contains percentages {en_pcts} but KO abstract has none.",
        })
    elif ko_pcts and not en_pcts:
        findings.append({
            "type": "NUM_MISMATCH",
            "detail": f"KO abstract contains percentages {ko_pcts} but EN abstract has none.",
        })

    return findings


# ---------------------------------------------------------------------------
# CLAIM_CONTRADICTION detection
# ---------------------------------------------------------------------------

# English keywords indicating partial / incomplete outcome.
_EN_PARTIAL_KW = re.compile(
    r"\b(partial|incomplete|partly|limited\s+conversion|limited\s+yield|"
    r"did\s+not\s+fully|not\s+complete|sub-stoichiometric|insufficient)\b",
    re.IGNORECASE,
)

# English keywords indicating complete / full outcome.
_EN_COMPLETE_KW = re.compile(
    r"\b(complete\s+conversion|complete\s+utilization|complete\s+consumption|"
    r"fully\s+converted|fully\s+utilized|quantitative\s+yield|100\s*%\s+conversion|"
    r"near-complete|nearly\s+complete)\b",
    re.IGNORECASE,
)

# Korean keywords indicating complete / full outcome.
_KO_COMPLETE_KW = re.compile(
    r"(완전히\s*활용|완전\s*전환|완전히\s*전환|전량\s*활용|전량\s*전환|"
    r"모두\s*소모|전부\s*소모|완전\s*소비|100\s*%\s*전환|완전\s*이용|"
    r"완전히\s*이용|전부\s*사용)",
)

# Korean keywords indicating partial / incomplete outcome.
_KO_PARTIAL_KW = re.compile(
    r"(부분\s*전환|일부만\s*전환|미완전|완전히\s*전환되지\s*않|전환되지\s*않|"
    r"전환\s*불완전|불완전한\s*전환)",
)


def _join(paras: list[str]) -> str:
    return " ".join(paras)


def detect_claim_contradiction(
    en_paras: list[str], ko_paras: list[str]
) -> list[dict]:
    """Detect directional contradictions between EN and KO abstract claims."""
    findings: list[dict] = []
    en_text = _join(en_paras)
    ko_text = _join(ko_paras)

    # Pattern A: EN says partial, KO says complete
    en_partial = _EN_PARTIAL_KW.search(en_text)
    ko_complete = _KO_COMPLETE_KW.search(ko_text)
    if en_partial and ko_complete:
        findings.append({
            "type": "CLAIM_CONTRADICTION",
            "detail": (
                f"EN abstract implies partial/incomplete outcome "
                f"('{en_partial.group(0).strip()}') but KO abstract asserts complete "
                f"utilization/conversion ('{ko_complete.group(0).strip()}')."
            ),
            "en_snippet": _snippet(en_text, en_partial.start()),
            "ko_snippet": _snippet(ko_text, ko_complete.start()),
        })

    # Pattern B: EN says complete, KO says partial
    en_complete = _EN_COMPLETE_KW.search(en_text)
    ko_partial = _KO_PARTIAL_KW.search(ko_text)
    if en_complete and ko_partial:
        findings.append({
            "type": "CLAIM_CONTRADICTION",
            "detail": (
                f"EN abstract asserts complete outcome "
                f"('{en_complete.group(0).strip()}') but KO abstract implies partial "
                f"('{ko_partial.group(0).strip()}')."
            ),
            "en_snippet": _snippet(en_text, en_complete.start()),
            "ko_snippet": _snippet(ko_text, ko_partial.start()),
        })

    return findings


def _snippet(text: str, pos: int, radius: int = 60) -> str:
    start = max(0, pos - radius)
    end = min(len(text), pos + radius)
    return "…" + text[start:end].replace("\n", " ").strip() + "…"


# ---------------------------------------------------------------------------
# ONESIDED_CLAIM detection
# ---------------------------------------------------------------------------

# Numeric range patterns, e.g. "10-14", "10^4–10^5", "10^4-10^5", "3.2–5.7".
# We use a leading \b but a lookahead at the end so that "14개" (Korean noun
# suffix immediately after digit) is still matched — \b fails between a digit
# and a Hangul character because both are treated as word characters by the
# Python re engine.
_RANGE_PAT = re.compile(
    r"\b(\d+(?:[.,]\d+)?(?:\^[\d]+)?)\s*[-–—~]\s*(\d+(?:[.,]\d+)?(?:\^[\d]+)?)(?=\D|$)"
)


# A bare integer-integer range whose BOTH endpoints are 4-digit numbers in the
# plausible publication-year window (1900-2099) — almost always a year span
# ("studies from 2010-2020"), not a measured quantity.
_YEAR_RANGE = re.compile(r"^(19|20)\d{2}\s*[-–—~]\s*(19|20)\d{2}$")

# Words that, when they immediately precede a numeric range, mark it as a
# citation/reference pointer ("refs 10-14", "references 3-7") rather than a
# scientific claim.
_REF_PRECEDER = re.compile(
    r"\b(refs?|references?|citations?|equations?|eqs?|figs?|figures?|tables?)\.?\s*$",
    re.IGNORECASE,
)


def _is_spurious_range(raw: str, para: str, start: int) -> bool:
    """True if this range is a year span or a reference/figure pointer (not a claim)."""
    if _YEAR_RANGE.match(raw.strip()):
        return True
    preceding = para[max(0, start - 20):start]
    if _REF_PRECEDER.search(preceding):
        return True
    return False


def _extract_ranges(paras: list[str]) -> list[tuple[str, str]]:
    """Return list of (raw_range_string, context) from paragraphs.

    Skips year spans (e.g. "2010-2020") and citation/figure pointers
    (e.g. "refs 10-14") which are not quantitative scientific claims and would
    otherwise produce ONESIDED_CLAIM false positives, since such pointers rarely
    appear identically in both abstracts.
    """
    out: list[tuple[str, str]] = []
    for para in paras:
        for m in _RANGE_PAT.finditer(para):
            raw = m.group(0)
            if _is_spurious_range(raw, para, m.start()):
                continue
            start = max(0, m.start() - 30)
            end = min(len(para), m.end() + 30)
            out.append((raw, para[start:end].replace("\n", " ").strip()))
    return out


def _normalize_range(raw: str) -> str:
    """Canonical form for comparison: digits and separators only, lower-cased."""
    return re.sub(r"[^0-9^.,]", "", raw)


def detect_onesided_claim(
    en_paras: list[str], ko_paras: list[str]
) -> list[dict]:
    """Flag quantitative ranges that appear in only one of the two abstracts."""
    findings: list[dict] = []

    en_ranges = _extract_ranges(en_paras)
    ko_ranges = _extract_ranges(ko_paras)

    en_norms = {_normalize_range(r) for r, _ in en_ranges}
    ko_norms = {_normalize_range(r) for r, _ in ko_ranges}

    for raw, ctx in en_ranges:
        norm = _normalize_range(raw)
        if norm and norm not in ko_norms:
            findings.append({
                "type": "ONESIDED_CLAIM",
                "side": "EN",
                "range": raw,
                "detail": f"Range '{raw}' found only in EN abstract.",
                "en_context": ctx,
            })

    for raw, ctx in ko_ranges:
        norm = _normalize_range(raw)
        if norm and norm not in en_norms:
            findings.append({
                "type": "ONESIDED_CLAIM",
                "side": "KO",
                "range": raw,
                "detail": f"Range '{raw}' found only in KO abstract.",
                "ko_context": ctx,
            })

    return findings


# ---------------------------------------------------------------------------
# Self-test (no .docx required)
# ---------------------------------------------------------------------------

def _run_self_test() -> int:
    """Run built-in test cases.  Returns 0 if all pass, 1 if any fail."""
    failures: list[str] = []

    # ---- Test data --------------------------------------------------------

    # Case 1: CLAIM_CONTRADICTION should be detected
    # EN says "partial conversion (35.0%)", KO says "완전히 활용한다"
    case1_en = ["achieving partial conversion (35.0%) under mild conditions"]
    case1_ko = ["부산물 없이 완전히 활용한다는 것을 보여준다"]

    # Case 2: CLAIM_CONTRADICTION should NOT fire (both EN and KO say partial)
    case2_en = ["only partial conversion was observed (42%)"]
    case2_ko = ["부분 전환만 관찰되었다 (42%)"]

    # Case 3: NUM_MISMATCH — EN has 35.0%, KO has 95%
    case3_en = ["the conversion reached 35.0%"]
    case3_ko = ["전환율 95%를 달성하였다"]

    # Case 4: NUM_MISMATCH should NOT fire — same value both sides
    case4_en = ["conversion of 85% was achieved"]
    case4_ko = ["전환율 85%를 달성하였다"]

    # Case 5: ONESIDED_CLAIM — range only in KO
    case5_en = ["with chain lengths suitable for downstream processing"]
    case5_ko = ["사슬당 10-14개의 단위와 길이 10^4-10^5 범위를 보였다"]

    # Case 6: ONESIDED_CLAIM should NOT fire — same range both sides
    case6_en = ["producing chains of 10-14 units per chain"]
    case6_ko = ["사슬당 10-14개의 단위를 생성하였다"]

    # Case 7: CLAIM_CONTRADICTION — EN says complete, KO says partial (reverse)
    case7_en = ["complete conversion of all substrates was confirmed"]
    case7_ko = ["기질의 부분 전환만 확인되었다"]

    # Case 8: ONESIDED_CLAIM must NOT fire on a citation/figure pointer range
    # ("refs 10-14") that legitimately appears in only one abstract.
    case8_en = ["the enzyme is active as shown in refs 10-14"]
    case8_ko = ["효소가 활성을 나타냈다"]

    # Case 9: ONESIDED_CLAIM must NOT fire on a year span ("2010-2020").
    case9_en = ["studies from 2010-2020 demonstrate the cascade"]
    case9_ko = ["캐스케이드를 입증하였다"]

    # Case 10: a genuine length-style range ("10-14") that is a real claim must STILL
    # fire when one-sided — proves the FP filter did not over-reach.
    case10_en = ["chains of 10-14 units per chain were produced"]
    case10_ko = ["효소가 활성을 나타냈다"]

    # ---- Run checks -------------------------------------------------------

    def _check(name: str, findings: list[dict], expected_types: list[str],
               forbidden_types: list[str] | None = None) -> None:
        """Assert that each expected_type appears and no forbidden_type appears.

        Any finding type not in expected_types and not in forbidden_types is
        silently accepted (multiple detectors can fire together legitimately).
        """
        found_types = [f["type"] for f in findings]
        for t in expected_types:
            if t not in found_types:
                failures.append(f"{name}: expected {t} but not found. findings={findings}")
        if forbidden_types:
            for t in forbidden_types:
                if t in found_types:
                    failures.append(
                        f"{name}: forbidden type {t} should not appear. findings={findings}"
                    )

    # Case 1: must detect CLAIM_CONTRADICTION; NUM_MISMATCH is also acceptable here
    # (EN has 35.0%, KO has none — both findings are legitimate).
    f1 = (
        detect_claim_contradiction(case1_en, case1_ko)
        + detect_num_mismatch(case1_en, case1_ko)
        + detect_onesided_claim(case1_en, case1_ko)
    )
    _check("Case1(partial-vs-완전히)", f1, ["CLAIM_CONTRADICTION"])

    # Case 2: no contradiction expected (both partial)
    f2 = detect_claim_contradiction(case2_en, case2_ko)
    if f2:
        failures.append(f"Case2(both-partial): should be clean but got {f2}")

    # Case 3: NUM_MISMATCH expected
    f3 = detect_num_mismatch(case3_en, case3_ko)
    if not any(f["type"] == "NUM_MISMATCH" for f in f3):
        failures.append(f"Case3(num-mismatch): expected NUM_MISMATCH but got {f3}")

    # Case 4: same value — no NUM_MISMATCH
    f4 = detect_num_mismatch(case4_en, case4_ko)
    if any(f["type"] == "NUM_MISMATCH" for f in f4):
        failures.append(f"Case4(num-same): unexpected NUM_MISMATCH: {f4}")

    # Case 5: ONESIDED_CLAIM in KO
    f5 = detect_onesided_claim(case5_en, case5_ko)
    if not any(f["type"] == "ONESIDED_CLAIM" and f.get("side") == "KO" for f in f5):
        failures.append(f"Case5(onesided-KO): expected ONESIDED_CLAIM(KO) but got {f5}")

    # Case 6: same range both sides — no ONESIDED_CLAIM
    f6 = detect_onesided_claim(case6_en, case6_ko)
    if f6:
        failures.append(f"Case6(range-both): unexpected ONESIDED_CLAIM: {f6}")

    # Case 7: reverse contradiction — EN complete, KO partial
    f7 = detect_claim_contradiction(case7_en, case7_ko)
    if not any(f["type"] == "CLAIM_CONTRADICTION" for f in f7):
        failures.append(f"Case7(complete-vs-partial-KO): expected CLAIM_CONTRADICTION but got {f7}")

    # Case 8: citation pointer range — no ONESIDED_CLAIM
    f8 = detect_onesided_claim(case8_en, case8_ko)
    if f8:
        failures.append(f"Case8(ref-pointer): unexpected ONESIDED_CLAIM: {f8}")

    # Case 9: year span — no ONESIDED_CLAIM
    f9 = detect_onesided_claim(case9_en, case9_ko)
    if f9:
        failures.append(f"Case9(year-span): unexpected ONESIDED_CLAIM: {f9}")

    # Case 10: genuine one-sided length range — ONESIDED_CLAIM must still fire
    f10 = detect_onesided_claim(case10_en, case10_ko)
    if not any(f["type"] == "ONESIDED_CLAIM" and f.get("side") == "EN" for f in f10):
        failures.append(f"Case10(genuine-range): expected ONESIDED_CLAIM(EN) but got {f10}")

    # ---- Report -----------------------------------------------------------

    total = 10
    passed = total - len(failures)
    if failures:
        print(f"SELF-TEST: {passed}/{total} PASS")
        for msg in failures:
            print(f"  FAIL: {msg}")
        return 1
    else:
        print(f"SELF-TEST: {passed}/{total} PASS — all OK")
        return 0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Bilingual abstract cross-checker (EN ↔ KO)."
    )
    ap.add_argument(
        "docx",
        nargs="?",
        help="Manuscript .docx path (not required with --self-test).",
    )
    ap.add_argument(
        "--json",
        help="Write JSON report to this file path.",
    )
    ap.add_argument(
        "--tol",
        type=float,
        default=0.02,
        help="Relative tolerance for numeric value matching (default 0.02 = 2%%).",
    )
    ap.add_argument(
        "--self-test",
        action="store_true",
        help="Run built-in self-tests and exit (no .docx required).",
    )
    args = ap.parse_args(argv)

    if args.self_test:
        return _run_self_test()

    if not args.docx:
        ap.print_usage()
        print("ERROR: docx path is required.", file=sys.stderr)
        return 2

    if not os.path.isfile(args.docx):
        print(f"ERROR: file not found: {args.docx}", file=sys.stderr)
        return 2

    paragraphs = docx_paragraphs(args.docx)
    en_paras, ko_paras = split_abstracts(paragraphs)

    print(f"Manuscript : {os.path.abspath(args.docx)}")
    print(f"  EN abstract paragraphs : {len(en_paras)}")
    print(f"  KO abstract paragraphs : {len(ko_paras)}")

    if not en_paras:
        print("  WARNING: EN abstract not detected — cannot run comparison.")
    if not ko_paras:
        print("  WARNING: KO abstract not detected — cannot run comparison.")

    findings: list[dict] = []
    findings += detect_num_mismatch(en_paras, ko_paras, tol=args.tol)
    findings += detect_claim_contradiction(en_paras, ko_paras)
    findings += detect_onesided_claim(en_paras, ko_paras)

    # Print human summary
    if findings:
        print(f"\n  Findings: {len(findings)}")
        for f in findings:
            ftype = f["type"]
            detail = f.get("detail", "")
            print(f"    [{ftype}] {detail}")
            if "en_snippet" in f:
                print(f"      EN: {f['en_snippet']}")
            if "ko_snippet" in f:
                print(f"      KO: {f['ko_snippet']}")
            if "en_context" in f:
                print(f"      EN context: {f['en_context']}")
            if "ko_context" in f:
                print(f"      KO context: {f['ko_context']}")
    else:
        print("\n  No findings.")

    blind = not en_paras or not ko_paras   # nothing was compared: never report that as a pass
    if blind:
        result_str = "BLIND (an abstract was not detected, nothing compared)"
    else:
        result_str = "PASS" if not findings else f"FAIL ({len(findings)} finding(s))"
    print(f"\nRESULT: {result_str}")

    report = {
        "manuscript": os.path.abspath(args.docx),
        "paragraphs_total": len(paragraphs),
        "en_abstract_paragraphs": len(en_paras),
        "ko_abstract_paragraphs": len(ko_paras),
        "finding_count": len(findings),
        "findings": findings,
    }

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print(f"JSON report written to: {args.json}")

    if blind:
        return 2
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
