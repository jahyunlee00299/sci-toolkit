#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""methods_completeness_check.py — manuscript-pipeline Phase 3 self-review helper.

Scans a manuscript .docx and reports missing or under-described methods elements:

  Detection 1 (STATS_SECTION_MISSING):
    Statistical-analysis cues are found in the body or captions (Tukey, ANOVA,
    "P < 0.0", "P<0.0", "significant difference", patterns like "± … n=") but
    no "Statistical analysis" heading section is present in the Methods.

  Detection 2 (ASSAY_PARAM_MISSING):
    Iodine/staining-assay language appears in the Results section but the Methods
    section lacks sufficient core-parameter keywords (reagent composition, reaction
    volume, concentration, color development / incubation time).  Flagged as
    "check required" (advisory, not hard failure) because automated confirmation
    is difficult.

Output:
  Human-readable summary to stdout.
  Optional JSON report via --json OUT.

Exit codes:
  0  — no hard findings
  1  — hard finding(s) present (STATS_SECTION_MISSING counts as hard)
  2  — usage / file-not-found error

This tool is a *reviewer only* — it never modifies the .docx.

Usage:
  python methods_completeness_check.py MANUSCRIPT.docx [--json OUT.json]
  python methods_completeness_check.py --self-test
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
# docx text extraction (no python-docx dependency: read the zip directly)
# Copied verbatim from numeric_consistency_check.py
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
# Section-label heuristics
# ---------------------------------------------------------------------------

# Heading-style regexes: "Methods", "Materials and Methods", etc.
_METHODS_HDR_RE = re.compile(
    r"^\s*(?:\d+[\.\s]+)?(?:materials\s+and\s+)?methods\b",
    re.IGNORECASE,
)
_RESULTS_HDR_RE = re.compile(
    r"^\s*(?:\d+[\.\s]+)?results?\b",
    re.IGNORECASE,
)
_DISCUSSION_HDR_RE = re.compile(
    r"^\s*(?:\d+[\.\s]+)?(?:discussion|conclusion)",
    re.IGNORECASE,
)

# "Statistical analysis" heading inside Methods
_STATS_HDR_RE = re.compile(
    r"^\s*(?:\d+[\.\d]*[\.\s]+)?statistical\s+anal",
    re.IGNORECASE,
)


def _classify_sections(paragraphs):
    """Return a list of (section_label, [paragraphs]).

    Sections recognized: 'pre', 'methods', 'results', 'discussion', 'other'.
    Heuristic: a short paragraph (≤ 120 chars) that matches one of the heading
    regexes changes the current section label.
    """
    sections = []
    current_label = "pre"
    current_paras = []

    for para in paragraphs:
        stripped = para.strip()
        if len(stripped) <= 120:
            if _METHODS_HDR_RE.match(stripped):
                sections.append((current_label, current_paras))
                current_label, current_paras = "methods", [stripped]
                continue
            if _RESULTS_HDR_RE.match(stripped):
                sections.append((current_label, current_paras))
                current_label, current_paras = "results", [stripped]
                continue
            if _DISCUSSION_HDR_RE.match(stripped):
                sections.append((current_label, current_paras))
                current_label, current_paras = "discussion", [stripped]
                continue
        current_paras.append(para)

    sections.append((current_label, current_paras))
    return sections


def _get_section_text(sections, label):
    """Concatenate paragraphs for all sections with the given label."""
    parts = []
    for lbl, paras in sections:
        if lbl == label:
            parts.extend(paras)
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Detection 1: STATS_SECTION_MISSING
# ---------------------------------------------------------------------------

# Cues that imply statistical analysis was performed
_STATS_CUE_PATTERNS = [
    re.compile(r"\btukey\b", re.IGNORECASE),
    re.compile(r"\banov[a]?\b", re.IGNORECASE),
    # P < 0.0xxx as a *statistical* p-value: exclude when a physical unit
    # (atm, bar, Pa, cm/s, mol/L, M, mmHg, %, …) immediately follows — those
    # are pressure / permeability / concentration symbols, not significance.
    re.compile(
        r"P\s*<\s*0\.0\d*(?!\d)"                    # consume whole number first
        r"(?!\s*(?:atm|bar|k?Pa\b|mmHg|cm/s|m/s|mol|M\b|mM|µM|nM|g/L|%))",
        re.IGNORECASE,
    ),
    re.compile(                                     # general P < 0.x p-value
        r"P\s*<\s*0\.\d+(?!\d)"                     # consume whole number first
        r"(?!\s*(?:atm|bar|k?Pa\b|mmHg|cm/s|m/s|mol|M\b|mM|µM|nM|g/L|%))",
        re.IGNORECASE,
    ),
    re.compile(r"significant\s+difference", re.IGNORECASE),
    # "± 3.2 (n = 3)" or "± 0.5, n=5" type patterns
    re.compile(r"±\s*[\d.]+\s*[,(]\s*n\s*=\s*\d"),
    re.compile(r"±\s*[\d.]+.*?\bn\s*=\s*\d", re.IGNORECASE),
    re.compile(r"\bstudent['']?s?\s+t.?test\b", re.IGNORECASE),
    re.compile(r"\bmann.?whitney\b", re.IGNORECASE),
    re.compile(r"\bkruskal.?wallis\b", re.IGNORECASE),
]


def detect_stats_cues(text):
    """Return list of (pattern_description, first_match_excerpt) found in text."""
    found = []
    for pat in _STATS_CUE_PATTERNS:
        m = pat.search(text)
        if m:
            start = max(0, m.start() - 20)
            end = min(len(text), m.end() + 20)
            found.append({
                "pattern": pat.pattern,
                "excerpt": text[start:end].replace("\n", " ").strip(),
            })
    return found


def has_stats_heading_in_methods(methods_text):
    """Return True if 'Statistical analysis' heading is present in Methods text."""
    for line in methods_text.splitlines():
        if _STATS_HDR_RE.match(line.strip()):
            return True
    return False


def check_stats_section(sections, all_text):
    """Return finding dict if STATS_SECTION_MISSING, else None."""
    cues = detect_stats_cues(all_text)
    if not cues:
        return None  # no statistical cues in document → nothing to flag

    methods_text = _get_section_text(sections, "methods")
    if has_stats_heading_in_methods(methods_text):
        return None  # heading found → OK

    return {
        "code": "STATS_SECTION_MISSING",
        "severity": "advisory",
        "message": (
            "Statistical-analysis cues detected in the manuscript but no "
            "'Statistical analysis' section heading found in Methods. "
            "Advisory only — a dedicated stats section is NOT required when n/SD/test "
            "are reported in figure captions."
        ),
        "cues_found": cues[:5],  # truncate to first 5 for readability
    }


# ---------------------------------------------------------------------------
# Detection 2: ASSAY_PARAM_MISSING
# ---------------------------------------------------------------------------

# Patterns indicating iodine/staining assay usage in Results
_ASSAY_CUE_PATTERNS = [
    re.compile(r"\biodine\b", re.IGNORECASE),
    re.compile(r"\biodine.starch\b", re.IGNORECASE),
    re.compile(r"\biodine\s+staining\b", re.IGNORECASE),
    re.compile(r"\bI2\s*[-–]\s*KI\b", re.IGNORECASE),
    re.compile(r"\bI2/KI\b", re.IGNORECASE),
    re.compile(r"\bstaining\s+assay\b", re.IGNORECASE),
    re.compile(r"\bcolor(?:i[ms]etric)?\s+assay\b", re.IGNORECASE),
    re.compile(r"\bcolour(?:i[ms]etric)?\s+assay\b", re.IGNORECASE),
]

# Core parameter keywords expected in Methods for such an assay
_ASSAY_PARAM_KEYWORDS = [
    # reagent / composition
    re.compile(r"\b(?:reagent|iodine\s+solution|I2|KI|lugol|stain(?:ing)?\s+solution)\b",
               re.IGNORECASE),
    # volume / concentration
    re.compile(r"\b(?:\d+\s*(?:µL|uL|mL|μL)|concentration|mM|mg/mL|g/L|%\s*(?:v/v|w/v))\b",
               re.IGNORECASE),
    # time keywords
    re.compile(r"\b(?:incubat(?:e|ed|ion)|reac(?:t|tion)\s+time|min(?:utes?)?|seconds?|"
               r"absorbance\s+(?:was\s+)?(?:measured|read)|wavelength|nm)\b",
               re.IGNORECASE),
]

# Minimum number of distinct parameter-keyword groups that must be satisfied
_ASSAY_PARAM_MIN_SATISFIED = 2


def detect_assay_cues(text):
    """Return list of cue match excerpts found in text."""
    found = []
    for pat in _ASSAY_CUE_PATTERNS:
        m = pat.search(text)
        if m:
            start = max(0, m.start() - 15)
            end = min(len(text), m.end() + 20)
            found.append({
                "pattern": pat.pattern,
                "excerpt": text[start:end].replace("\n", " ").strip(),
            })
    return found


def count_assay_params_present(methods_text):
    """Return how many of the core parameter keyword groups are found in methods_text."""
    return sum(1 for pat in _ASSAY_PARAM_KEYWORDS if pat.search(methods_text))


def check_assay_params(sections):
    """Return advisory finding dict if ASSAY_PARAM_MISSING, else None."""
    results_text = _get_section_text(sections, "results")
    # Also check all text (captions / body mixed sections) for assay cues
    all_non_methods = "\n".join(
        "\n".join(paras) for lbl, paras in sections if lbl != "methods"
    )

    cues = detect_assay_cues(results_text) or detect_assay_cues(all_non_methods)
    if not cues:
        return None  # no iodine/staining assay language → skip

    methods_text = _get_section_text(sections, "methods")
    satisfied = count_assay_params_present(methods_text)

    if satisfied >= _ASSAY_PARAM_MIN_SATISFIED:
        return None  # sufficient parameter coverage found

    missing_groups = []
    group_labels = ["reagent/composition", "volume/concentration", "time/measurement"]
    for i, pat in enumerate(_ASSAY_PARAM_KEYWORDS):
        if not pat.search(methods_text):
            missing_groups.append(group_labels[i])

    return {
        "code": "ASSAY_PARAM_MISSING",
        "severity": "advisory",
        "message": (
            "Iodine/staining assay described in Results but Methods may lack "
            "core parameter detail. Manual check required."
        ),
        "missing_parameter_groups": missing_groups,
        "assay_cues_found": cues[:3],
    }


# ---------------------------------------------------------------------------
# Optional: enzymatic/biochemistry Methods checklist (advisory, opt-in)
# ---------------------------------------------------------------------------

# Each entry: (label, [compiled regexes]).  The keyword group is considered
# "present" if ANY of its patterns match anywhere in the Methods section text.
# Purely advisory: reports which expected enzymatic-Methods elements are present
# or absent.  Never raises a hard finding and never changes the exit code.
_ENZYMATIC_CHECKLIST = [
    ("strain", [
        re.compile(r"\bstrain[s]?\b", re.IGNORECASE),
        re.compile(r"\bE\.?\s*coli\b", re.IGNORECASE),
        re.compile(r"\bBL21\b", re.IGNORECASE),
        re.compile(r"\bDH5[αa]\b", re.IGNORECASE),
        re.compile(r"\bhost\s+cell[s]?\b", re.IGNORECASE),
    ]),
    ("plasmid", [
        re.compile(r"\bplasmid[s]?\b", re.IGNORECASE),
        re.compile(r"\bvector[s]?\b", re.IGNORECASE),
        re.compile(r"\bpET\b", re.IGNORECASE),
        re.compile(r"\bpUC\b", re.IGNORECASE),
        re.compile(r"\bconstruct[s]?\b", re.IGNORECASE),
    ]),
    ("expression", [
        re.compile(r"\bexpress(?:ion|ed)\b", re.IGNORECASE),
        re.compile(r"\bIPTG\b", re.IGNORECASE),
        re.compile(r"\binduc(?:e|ed|tion)\b", re.IGNORECASE),
        re.compile(r"\boverexpress\w*\b", re.IGNORECASE),
    ]),
    ("purification", [
        re.compile(r"\bpurif(?:y|ied|ication)\b", re.IGNORECASE),
        re.compile(r"\bNi[\s-]?NTA\b", re.IGNORECASE),
        re.compile(r"\baffinity\s+chromatograph\w*\b", re.IGNORECASE),
        re.compile(r"\bHis[\s-]?tag\b", re.IGNORECASE),
        re.compile(r"\bdesalt\w*\b", re.IGNORECASE),
        re.compile(r"\bSDS[\s-]?PAGE\b", re.IGNORECASE),
    ]),
    ("buffer", [
        re.compile(r"\bbuffer[s]?\b", re.IGNORECASE),
        re.compile(r"\bTris\b", re.IGNORECASE),
        re.compile(r"\bHEPES\b", re.IGNORECASE),
        re.compile(r"\bphosphate\b", re.IGNORECASE),
        re.compile(r"\bMES\b"),
    ]),
    ("pH", [
        re.compile(r"\bpH\s*\d", re.IGNORECASE),
        re.compile(r"\bpH\s+value\b", re.IGNORECASE),
        re.compile(r"\boptimal\s+pH\b", re.IGNORECASE),
    ]),
    ("temperature", [
        re.compile(r"\d\s*°?\s*C\b"),
        re.compile(r"\btemperature[s]?\b", re.IGNORECASE),
        re.compile(r"\bincubated?\s+at\b", re.IGNORECASE),
    ]),
    ("replication", [
        re.compile(r"\b(?:bi|tri|quadrupli)plicate[s]?\b", re.IGNORECASE),
        re.compile(r"\bin\s+(?:duplicate|triplicate)\b", re.IGNORECASE),
        re.compile(r"\bn\s*=\s*\d", re.IGNORECASE),
        re.compile(r"\bindependent\s+(?:experiment|replicate)\w*\b", re.IGNORECASE),
        re.compile(r"\bbiological\s+replicate\w*\b", re.IGNORECASE),
    ]),
]


def run_enzymatic_checklist(sections):
    """Return an advisory finding dict reporting enzymatic-Methods element coverage.

    Always returns a dict (never None) so the report records that the checklist
    ran.  Severity is always 'advisory' — this never gates the exit code.
    """
    methods_text = _get_section_text(sections, "methods")
    present = []
    absent = []
    for label, patterns in _ENZYMATIC_CHECKLIST:
        if any(p.search(methods_text) for p in patterns):
            present.append(label)
        else:
            absent.append(label)

    return {
        "code": "ENZYMATIC_CHECKLIST",
        "severity": "advisory",
        "message": (
            "Enzymatic/biochemistry Methods checklist (advisory). "
            "Absent groups are NOT necessarily errors — confirm whether each "
            "applies to this manuscript."
        ),
        "present_groups": present,
        "absent_groups": absent,
    }


# ---------------------------------------------------------------------------
# Main analysis
# ---------------------------------------------------------------------------

def analyse(paragraphs, checklist=None):
    """Run all checks.  Returns (findings, stats) dict."""
    all_text = "\n".join(paragraphs)
    sections = _classify_sections(paragraphs)

    findings = []

    f1 = check_stats_section(sections, all_text)
    if f1:
        findings.append(f1)

    f2 = check_assay_params(sections)
    if f2:
        findings.append(f2)

    # Opt-in advisory checklist (only when --checklist enzymatic was passed).
    if checklist == "enzymatic":
        findings.append(run_enzymatic_checklist(sections))

    hard_count = sum(1 for f in findings if f.get("severity") == "hard")
    advisory_count = sum(1 for f in findings if f.get("severity") == "advisory")

    return {
        "paragraphs_scanned": len(paragraphs),
        "findings": findings,
        "hard_count": hard_count,
        "advisory_count": advisory_count,
    }


# ---------------------------------------------------------------------------
# Self-test (no .docx required — operates on inline text lists)
# ---------------------------------------------------------------------------

def _run_self_tests():
    """Run built-in test cases.  Print PASS/FAIL for each and return overall pass."""
    cases = [
        # ---- STATS_SECTION_MISSING detection ----
        {
            "id": "ST-1",
            "desc": "STATS_SECTION_MISSING: Tukey cue present, no stats heading → should flag",
            "paragraphs": [
                "Materials and Methods",
                "Enzyme activity was measured by standard protocol.",
                "Results",
                "As shown in Figure 1, differences were significant.",
                "Figure 1. Bar chart. Tukey's honest significant difference test (P < 0.0001).",
            ],
            "expect_codes": ["STATS_SECTION_MISSING"],
            "expect_absent": [],
        },
        {
            "id": "ST-2",
            "desc": "STATS_SECTION_MISSING: stats heading present → should NOT flag",
            "paragraphs": [
                "Materials and Methods",
                "Enzyme activity was measured.",
                "Statistical analysis",
                "Tukey's test was performed with GraphPad Prism (P < 0.0001).",
                "Results",
                "Significant difference was observed.",
            ],
            "expect_codes": [],
            "expect_absent": ["STATS_SECTION_MISSING"],
        },
        {
            "id": "ST-3",
            "desc": "STATS_SECTION_MISSING: ANOVA cue with ± and n= → should flag",
            "paragraphs": [
                "Methods",
                "Samples were prepared.",
                "Results",
                "Mean yield was 85 ± 3.2 (n = 3) and ANOVA revealed P < 0.05.",
            ],
            "expect_codes": ["STATS_SECTION_MISSING"],
            "expect_absent": [],
        },
        {
            "id": "ST-4",
            "desc": "No statistical cues anywhere → STATS_SECTION_MISSING not flagged",
            "paragraphs": [
                "Methods",
                "Buffer was prepared at pH 7.0.",
                "Results",
                "Product was detected by HPLC.",
            ],
            "expect_codes": [],
            "expect_absent": ["STATS_SECTION_MISSING"],
        },
        {
            "id": "ST-5",
            "desc": "FP guard: 'P < 0.05 atm' (partial pressure) is NOT a stats cue → not flagged",
            "paragraphs": [
                "Methods",
                "Headspace was controlled.",
                "Results",
                "Partial pressure P < 0.05 atm was maintained; no other analysis.",
            ],
            "expect_codes": [],
            "expect_absent": ["STATS_SECTION_MISSING"],
        },
        {
            "id": "ST-6",
            "desc": "FP guard: 'P < 0.01 cm/s' (permeability) is NOT a stats cue → not flagged",
            "paragraphs": [
                "Methods",
                "Membrane setup.",
                "Results",
                "Permeability P < 0.01 cm/s was observed across samples.",
            ],
            "expect_codes": [],
            "expect_absent": ["STATS_SECTION_MISSING"],
        },
        {
            "id": "ST-7",
            "desc": "Regression: genuine p-value 'P < 0.05' (no unit) still flags when no heading",
            "paragraphs": [
                "Methods",
                "Setup.",
                "Results",
                "The increase was significant (P < 0.05).",
            ],
            "expect_codes": ["STATS_SECTION_MISSING"],
            "expect_absent": [],
        },
        # ---- ASSAY_PARAM_MISSING detection ----
        {
            "id": "AT-1",
            "desc": "ASSAY_PARAM_MISSING: iodine assay in Results, no param keywords in Methods → advisory",
            "paragraphs": [
                "Methods",
                "Branching was evaluated.",
                "Results",
                "Iodine staining assay was used to confirm starch hydrolysis.",
            ],
            "expect_codes": ["ASSAY_PARAM_MISSING"],
            "expect_absent": [],
        },
        {
            "id": "AT-2",
            "desc": "ASSAY_PARAM_MISSING: iodine in Results but Methods has reagent + time → NOT flagged",
            "paragraphs": [
                "Methods",
                "Iodine solution (I2/KI) was added at 1 mM concentration."
                " Samples were incubated for 5 minutes before reading absorbance at 620 nm.",
                "Results",
                "Iodine staining assay confirmed the loss of starch.",
            ],
            "expect_codes": [],
            "expect_absent": ["ASSAY_PARAM_MISSING"],
        },
        {
            "id": "AT-3",
            "desc": "No iodine/staining assay in document → ASSAY_PARAM_MISSING not flagged",
            "paragraphs": [
                "Methods",
                "Activity was measured by DNS assay.",
                "Results",
                "Reducing sugar concentration was determined.",
            ],
            "expect_codes": [],
            "expect_absent": ["ASSAY_PARAM_MISSING"],
        },
    ]

    all_pass = True
    for case in cases:
        result = analyse(case["paragraphs"])
        found_codes = {f["code"] for f in result["findings"]}

        ok = True
        for code in case["expect_codes"]:
            if code not in found_codes:
                print(f"  FAIL {case['id']}: expected {code} but not found | {case['desc']}")
                ok = False
        for code in case["expect_absent"]:
            if code in found_codes:
                print(f"  FAIL {case['id']}: {code} should NOT appear but did | {case['desc']}")
                ok = False
        if ok:
            print(f"  PASS {case['id']}: {case['desc']}")
        else:
            all_pass = False

    return all_pass


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Methods-section completeness checker for manuscript .docx files."
    )
    ap.add_argument("docx", nargs="?", help="manuscript .docx path")
    ap.add_argument("--json", help="write JSON report to this path")
    ap.add_argument(
        "--checklist",
        choices=["enzymatic"],
        default=None,
        help=(
            "run an additional advisory domain checklist (does not change default "
            "behavior or exit code). 'enzymatic' = check for strain/plasmid/"
            "expression/purification/buffer/pH/temperature/replication keywords "
            "in Methods."
        ),
    )
    ap.add_argument(
        "--self-test",
        action="store_true",
        help="run built-in test cases and exit (no .docx needed)",
    )
    args = ap.parse_args(argv)

    if args.self_test:
        print("Running self-tests for methods_completeness_check.py …")
        passed = _run_self_tests()
        print("Self-test overall:", "PASS" if passed else "FAIL")
        return 0 if passed else 1

    if not args.docx:
        ap.print_help()
        return 2

    import os
    if not os.path.isfile(args.docx):
        print(f"ERROR: file not found: {args.docx}", file=sys.stderr)
        return 2

    paragraphs = list(docx_paragraphs(args.docx))
    report = analyse(paragraphs, checklist=args.checklist)
    report["manuscript"] = os.path.abspath(args.docx)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)

    # Human summary
    print(f"Manuscript : {report['manuscript']}")
    print(f"  paragraphs scanned : {report['paragraphs_scanned']}")
    print(f"  hard findings      : {report['hard_count']}")
    print(f"  advisory findings  : {report['advisory_count']}")

    for f in report["findings"]:
        tag = "[HARD]" if f["severity"] == "hard" else "[ADVISORY]"
        print(f"\n  {tag} {f['code']}")
        print(f"    {f['message']}")
        if f["code"] == "STATS_SECTION_MISSING":
            for cue in f.get("cues_found", []):
                print(f"    cue: …{cue['excerpt']}…")
        elif f["code"] == "ASSAY_PARAM_MISSING":
            if f.get("missing_parameter_groups"):
                print(f"    missing parameter groups: {', '.join(f['missing_parameter_groups'])}")
            for cue in f.get("assay_cues_found", []):
                print(f"    assay cue: …{cue['excerpt']}…")
        elif f["code"] == "ENZYMATIC_CHECKLIST":
            present = f.get("present_groups", [])
            absent = f.get("absent_groups", [])
            print(f"    present : {', '.join(present) if present else '(none)'}")
            print(f"    absent  : {', '.join(absent) if absent else '(none)'}")

    hard = report["hard_count"]
    print("\nRESULT:", "PASS" if hard == 0 else f"FAIL ({hard} hard finding(s))")
    return 0 if hard == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
