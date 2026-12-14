#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""caption_abbrev_lint.py — manuscript-pipeline Phase 3 self-review helper.

SSOT: references/academic_qc_rules.md (R1~R16 operational rules). This script is a
mechanical subset of those rules — roughly BODY_ABBREV ~ R2/R8 (abbreviation),
CAPTION_PERIOD ~ R12 (caption punctuation); TERM_FORMAT carries a few project-
specific terminology fixes not tied to a single R-number. Rule *definitions* live
in the academic-term-rules skill. If this file disagrees with academic_qc_rules.md,
that file wins. Findings are advisory/flag only.

Checks three categories of style/terminology issues in a manuscript .docx:

  1. BODY_ABBREV   : Standalone 'Glc' used in body text (outside captions/tables/
                     references) without being part of a compound name such as
                     'ADP-Glc'. Recommend spelling out 'glucose'. One allowed
                     first-definition "glucose (Glc)" is excluded.
  2. CAPTION_PERIOD: Figure caption lines must end with a period; Table caption
                     lines must NOT end with a period. Also flags a period
                     preceded by a space (e.g. "fed-batch .").
  3. TERM_FORMAT   : Specific terminology errors:
                     "OD 620 nm"          -> "A620" / "absorbance at 620 nm"
                     "maltose binding protein" -> "maltose-binding protein"
                     "sole carbon source" / "carbon source" (in a cell-free system)
                       -> consider naming the substrate

Reviewer only — never modifies the .docx.
Output: human summary + optional --json report.
Exit code: non-zero when any hard finding is present (workflow gate).

Usage:
  python caption_abbrev_lint.py MANUSCRIPT.docx [--json OUT.json]
  python caption_abbrev_lint.py --self-test
"""
from __future__ import annotations

import os
import argparse
import json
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
# docx paragraph extraction (no python-docx; read zip directly)
# Copied from numeric_consistency_check.py pattern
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
    """Paragraph plain-text in document order (generator, kwargs forwarded)."""
    return iter(docx_text.paragraphs(path, **kw))
# ---------------------------------------------------------------------------
# Caption detection
# ---------------------------------------------------------------------------

_FIGURE_CAPTION_RE = re.compile(r"^Figure\s+\d+", re.IGNORECASE)
_TABLE_CAPTION_RE  = re.compile(r"^Table\s+\d+",  re.IGNORECASE)

# Heuristic: references section starts when we see a paragraph that looks like
# a numbered reference list (e.g. "1. Author" or "[1] Author").
_REF_START_RE = re.compile(r"^\s*(\[\d+\]|\d+\.)\s+\w")


def classify_paragraph(para: str) -> str:
    """Return 'figure_caption', 'table_caption', 'reference', or 'body'."""
    stripped = para.strip()
    if _FIGURE_CAPTION_RE.match(stripped):
        return "figure_caption"
    if _TABLE_CAPTION_RE.match(stripped):
        return "table_caption"
    return "body"


def is_likely_reference_section(para: str) -> bool:
    return bool(_REF_START_RE.match(para.strip()))


# ---------------------------------------------------------------------------
# Check 1: BODY_ABBREV — standalone 'Glc' in body text
# ---------------------------------------------------------------------------

# Compound-name exclusion is handled directly by _GLC_STANDALONE_RE's
# lookbehind/lookahead (a 'Glc' adjacent to a letter/digit/'-' is never matched),
# so no separate compound whitelist regex is needed.

# First-definition pattern: "glucose (Glc)" — allowed once
_GLC_DEFINITION_RE = re.compile(r"glucose\s*\(\s*Glc\s*\)", re.IGNORECASE)

# Standalone Glc: word boundary on both sides, not preceded/followed by -
_GLC_STANDALONE_RE = re.compile(r"(?<![A-Za-z0-9\-])Glc(?![A-Za-z0-9\-])")


def check_body_abbrev(paragraphs: list[tuple[str, str]]) -> list[dict]:
    """
    paragraphs: list of (text, kind) where kind in {'body','figure_caption',
                'table_caption','reference'}.
    Returns list of finding dicts.
    """
    findings = []
    definition_seen = False
    in_references = False

    for idx, (para, kind) in enumerate(paragraphs):
        # Once we enter reference section, skip BODY_ABBREV checks
        if is_likely_reference_section(para):
            in_references = True
        if in_references:
            continue
        # Only flag in body text (not captions, not references)
        if kind != "body":
            continue

        # Check for first-definition; mark as allowed
        if _GLC_DEFINITION_RE.search(para):
            definition_seen = True
            continue

        # Find all standalone Glc occurrences.
        # NOTE: _GLC_STANDALONE_RE already excludes any 'Glc' that is part of a
        # compound (lookbehind/lookahead reject a neighboring letter/digit/'-',
        # so 'ADP-Glc', 'GlcNAc', 'Glc6P', 'G6P' never match). A surviving match
        # is therefore *by definition* a free-standing 'Glc'. The old code also
        # suppressed a match whenever any compound appeared within +/-10 chars,
        # which produced FALSE NEGATIVES (e.g. a real standalone 'Glc' sitting
        # next to 'ADP-Glc' in the same clause was silently dropped) without ever
        # preventing a true false positive. That window check is removed.
        for m in _GLC_STANDALONE_RE.finditer(para):
            start = m.start()
            findings.append({
                "check": "BODY_ABBREV",
                "severity": "hard",
                "para_index": idx,
                "snippet": para[max(0, start-30):start+30].strip(),
                "message": (
                    "Standalone 'Glc' in body text: consider spelling out "
                    "'glucose'. First-definition 'glucose (Glc)' allowed once."
                ),
            })

    return findings


# ---------------------------------------------------------------------------
# Check 2: CAPTION_PERIOD
# ---------------------------------------------------------------------------

def check_caption_period(paragraphs: list[tuple[str, str]]) -> list[dict]:
    """
    Figure captions must end with '.'; Table captions must NOT.
    Also flag period preceded by a space ("fed-batch .").
    """
    findings = []

    for idx, (para, kind) in enumerate(paragraphs):
        stripped = para.strip()
        if kind not in ("figure_caption", "table_caption"):
            continue

        # Flag space-before-period
        if re.search(r"\s\.", stripped):
            findings.append({
                "check": "CAPTION_PERIOD",
                "severity": "hard",
                "para_index": idx,
                "snippet": stripped[:120],
                "message": "Space before period found in caption (e.g. 'word .').",
            })

        ends_with_period = stripped.endswith(".")

        if kind == "figure_caption" and not ends_with_period:
            findings.append({
                "check": "CAPTION_PERIOD",
                "severity": "hard",
                "para_index": idx,
                "snippet": stripped[:120],
                "message": "Figure caption should end with a period.",
            })
        elif kind == "table_caption" and ends_with_period:
            findings.append({
                "check": "CAPTION_PERIOD",
                "severity": "hard",
                "para_index": idx,
                "snippet": stripped[:120],
                "message": "Table caption should NOT end with a period.",
            })

    return findings


# ---------------------------------------------------------------------------
# Check 3: TERM_FORMAT
# ---------------------------------------------------------------------------

_TERM_RULES: list[tuple[re.Pattern, str]] = [
    (
        re.compile(r"\bOD\s+\d{3}\s*nm\b", re.IGNORECASE),
        "Use 'A620' or 'absorbance at 620 nm' instead of 'OD 620 nm'.",
    ),
    (
        re.compile(r"\bmaltose\s+binding\s+protein\b", re.IGNORECASE),
        "Use 'maltose-binding protein' (hyphenated).",
    ),
    (
        re.compile(r"\b(?:sole\s+)?carbon\s+source\b", re.IGNORECASE),
        "In a cell-free system, consider naming the substrate (for example "
        "'glucosyl donor') instead of 'carbon source'.",
    ),
]


def check_term_format(paragraphs: list[tuple[str, str]]) -> list[dict]:
    """Apply terminology rules to all paragraphs (body + captions)."""
    findings = []
    in_references = False

    for idx, (para, kind) in enumerate(paragraphs):
        if is_likely_reference_section(para):
            in_references = True
        if in_references:
            continue

        for pattern, message in _TERM_RULES:
            for m in pattern.finditer(para):
                start = m.start()
                findings.append({
                    "check": "TERM_FORMAT",
                    "severity": "hard",
                    "para_index": idx,
                    "snippet": para[max(0, start-30):start+60].strip(),
                    "matched": m.group(0),
                    "message": message,
                })

    return findings


# ---------------------------------------------------------------------------
# Main analysis pipeline
# ---------------------------------------------------------------------------

def analyse_paragraphs(paras: list[str]) -> list[dict]:
    """
    Run all checks on a list of paragraph strings.
    Returns combined list of finding dicts.
    """
    classified: list[tuple[str, str]] = []
    for p in paras:
        classified.append((p, classify_paragraph(p)))

    findings: list[dict] = []
    findings.extend(check_body_abbrev(classified))
    findings.extend(check_caption_period(classified))
    findings.extend(check_term_format(classified))
    return findings


def analyse_docx(path: str) -> list[dict]:
    paras = list(docx_paragraphs(path))
    return analyse_paragraphs(paras)


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def print_summary(findings: list[dict]) -> None:
    if not findings:
        print("caption_abbrev_lint: No issues found.")
        return

    by_check: dict[str, list[dict]] = {}
    for f in findings:
        by_check.setdefault(f["check"], []).append(f)

    print(f"caption_abbrev_lint: {len(findings)} finding(s)\n")
    for check, items in by_check.items():
        print(f"  [{check}] {len(items)} occurrence(s)")
        for item in items:
            print(f"    para #{item['para_index']}: {item['snippet']!r}")
            print(f"      -> {item['message']}")
    print()


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

_SELF_TEST_CASES = [
    # ---- BODY_ABBREV ----
    # Should DETECT: standalone 'Glc' in body text
    {
        "id": "ST-01",
        "paras": ["consumed 5 mM Glc after 24 h"],
        "expect_checks": ["BODY_ABBREV"],
        "desc": "standalone Glc in body",
    },
    # Should NOT detect: compound ADP-Glc
    {
        "id": "ST-02",
        "paras": ["The enzyme converts UDP-Glc to product P."],
        "expect_checks": [],
        "desc": "UDP-Glc compound - no flag",
    },
    # Should NOT detect: first-definition
    {
        "id": "ST-03",
        "paras": ["glucose (Glc) was used as substrate"],
        "expect_checks": [],
        "desc": "first-definition glucose (Glc) - allowed",
    },
    # Should NOT detect: G6P / G1P
    {
        "id": "ST-04",
        "paras": ["G6P and G1P are intermediates in glycolysis."],
        "expect_checks": [],
        "desc": "G6P / G1P are not Glc patterns - no flag",
    },
    # Regression: standalone Glc adjacent to a compound must STILL be flagged
    # (old +/-10-char window check produced a false negative here).
    {
        "id": "ST-04b",
        "paras": ["free Glc and ADP-Glc were both detected"],
        "expect_checks": ["BODY_ABBREV"],
        "desc": "standalone Glc next to ADP-Glc - must still flag (FN regression)",
    },
    # Regression: compound-only paragraph must NOT flag (no false positive).
    {
        "id": "ST-04c",
        "paras": ["only ADP-Glc and UDP-Glc are present"],
        "expect_checks": [],
        "desc": "compounds only, no standalone Glc - no flag",
    },
    # ---- CAPTION_PERIOD ----
    # Should DETECT: Figure caption missing period
    {
        "id": "ST-05",
        "paras": ["Figure 1. Overall scheme of the cascade"],
        "expect_checks": ["CAPTION_PERIOD"],
        "desc": "Figure caption missing period",
    },
    # Should NOT detect: Figure caption with period
    {
        "id": "ST-06",
        "paras": ["Figure 2. Overall scheme of the cascade."],
        "expect_checks": [],
        "desc": "Figure caption with period - OK",
    },
    # Should DETECT: Table caption WITH period (forbidden)
    {
        "id": "ST-07",
        "paras": ["Table 1. Summary of kinetic parameters."],
        "expect_checks": ["CAPTION_PERIOD"],
        "desc": "Table caption ending with period - flagged",
    },
    # Should NOT detect: Table caption without period
    {
        "id": "ST-08",
        "paras": ["Table 2. Summary of kinetic parameters"],
        "expect_checks": [],
        "desc": "Table caption without period - OK",
    },
    # Should DETECT: space before period
    {
        "id": "ST-09",
        "paras": ["Figure 3. Reaction was run in fed-batch ."],
        "expect_checks": ["CAPTION_PERIOD"],
        "desc": "Space before period in Figure caption",
    },
    # ---- TERM_FORMAT ----
    # Should DETECT: maltose binding protein (missing hyphen)
    {
        "id": "ST-10",
        "paras": ["The maltose binding protein was expressed in E. coli."],
        "expect_checks": ["TERM_FORMAT"],
        "desc": "maltose binding protein - missing hyphen",
    },
    # Should NOT detect: maltose-binding protein (already hyphenated)
    {
        "id": "ST-11",
        "paras": ["The maltose-binding protein was expressed in E. coli."],
        "expect_checks": [],
        "desc": "maltose-binding protein - already correct",
    },
    # Should DETECT: OD 620 nm
    {
        "id": "ST-12",
        "paras": ["Cell growth was monitored by OD 620 nm."],
        "expect_checks": ["TERM_FORMAT"],
        "desc": "OD 620 nm terminology",
    },
    # Should DETECT: carbon source
    {
        "id": "ST-13",
        "paras": ["sucrose was used as the sole carbon source in the cell-free system."],
        "expect_checks": ["TERM_FORMAT"],
        "desc": "sole carbon source in body",
    },
    # Combination: body Glc AND term_format in same para
    {
        "id": "ST-14",
        "paras": [
            "The reaction consumed 10 mM Glc as sole carbon source.",
        ],
        "expect_checks": ["BODY_ABBREV", "TERM_FORMAT"],
        "desc": "combined Glc + carbon source",
    },
]


def run_self_test() -> bool:
    print("Running self-test ...\n")
    passed = 0
    failed = 0

    for case in _SELF_TEST_CASES:
        findings = analyse_paragraphs(case["paras"])
        found_checks = set(f["check"] for f in findings)
        expected = set(case["expect_checks"])

        # Evaluate: every expected check must fire; no unexpected checks
        missing  = expected - found_checks
        extra    = found_checks - expected

        ok = (not missing) and (not extra)

        status = "PASS" if ok else "FAIL"
        if ok:
            passed += 1
        else:
            failed += 1

        print(f"  [{status}] {case['id']}: {case['desc']}")
        if missing:
            print(f"         MISSING checks: {sorted(missing)}")
        if extra:
            print(f"         UNEXPECTED checks: {sorted(extra)}")
        if not ok:
            print(f"         Para: {case['paras']}")
            if findings:
                for f in findings:
                    print(f"         -> {f['check']}: {f['message']}")

    print(f"\nSelf-test result: {passed} PASS / {failed} FAIL")
    return failed == 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Lint manuscript .docx for abbreviation, caption-period, "
                    "and terminology issues."
    )
    p.add_argument("docx", nargs="?", help=".docx file to lint")
    p.add_argument("--json", metavar="OUT", help="Write JSON report to this path")
    p.add_argument(
        "--self-test", action="store_true",
        help="Run built-in self-tests (no .docx needed)"
    )
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.self_test:
        ok = run_self_test()
        return 0 if ok else 1

    if not args.docx:
        parser.error("Provide a .docx path, or use --self-test.")

    findings = analyse_docx(args.docx)
    print_summary(findings)

    if args.json:
        report = {
            "source": args.docx,
            "total": len(findings),
            "findings": findings,
        }
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print(f"JSON report written to {args.json}")

    has_hard = any(f.get("severity") == "hard" for f in findings)
    return 1 if has_hard else 0


if __name__ == "__main__":
    sys.exit(main())
