#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""claim_evidence_trace.py — manuscript-pipeline Phase 3 self-review helper.

Detects unsupported claims in a manuscript .docx:
  1. Scans body text for assertion-level claim keywords (stable/stability, reusable,
     scalable, mechanism, structure confirmed, authentic/genuine/genuinely).
  2. For each claim sentence, checks whether corresponding measurement evidence keywords
     exist anywhere in Methods or Results sections (e.g. a stability claim needs a
     half-life or residual-activity measurement; a reusability claim needs reuse cycles).
  3. Reports UNSUPPORTED_CLAIM (hard) and STRUCTURE_OVERCLAIM (advisory) with the
     offending sentence fragment, required evidence keywords, and verdict.
  The keyword table (CLAIM_RULES) is generic: extend it with claim types specific to
  your field.

Reviewer-only: never modifies the .docx.

Usage:
  python claim_evidence_trace.py MANUSCRIPT.docx [--json OUT.json]
  python claim_evidence_trace.py --self-test

Exit codes:
  0  — no hard findings (UNSUPPORTED_CLAIM)
  1  — one or more UNSUPPORTED_CLAIM findings
  2  — argument / file error
"""
from __future__ import annotations

import argparse
import difflib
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
# docx paragraph extractor (no python-docx; reads zip directly)
# Pattern copied verbatim from numeric_consistency_check.py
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
# Section detection helpers
# ---------------------------------------------------------------------------

# Heading keywords that signal Methods or Results sections.
# Allow an optional leading section number ("2", "2.", "II.", "Chapter 2")
# because thesis/manuscript headings are usually numbered
# (e.g. "2 Materials and Methods", "3. Results and Discussion").
_SECNUM = r"(?:(?:chapter\s+)?[0-9]+|[IVX]+)[.)]?\s+"
_METHODS_RE = re.compile(
    r"^\s*(?:" + _SECNUM + r")?(materials?\s+and\s+methods?"
    r"|experimental\s+(?:section|procedures?)"
    r"|methods?\s+and\s+materials?|methods?)\s*$",
    re.IGNORECASE,
)
_RESULTS_RE = re.compile(
    r"^\s*(?:" + _SECNUM + r")?(results?(?:\s+and\s+discussion)?"
    r"|discussion\s+and\s+results?)\s*$",
    re.IGNORECASE,
)
_NEXT_SECTION_RE = re.compile(
    r"^\s*(?:" + _SECNUM + r")?(introduction|conclusions?|abstract|"
    r"acknowledgements?|references?|supplementary|appendix|funding|conflict)\s*$",
    re.IGNORECASE,
)


def _split_sections(paragraphs: list[str]) -> dict[str, list[str]]:
    """Partition paragraphs into coarse section buckets.

    Returns a dict with keys 'all', 'methods', 'results', 'body'.
    Methods and Results are identified by heading text; paragraphs that follow
    the heading until the next section heading belong to that section.
    'all' = every paragraph; 'body' = all non-heading text.
    """
    sections: dict[str, list[str]] = {"all": paragraphs, "methods": [], "results": [], "body": []}
    current: str | None = None

    for para in paragraphs:
        stripped = para.strip()
        if _METHODS_RE.match(stripped):
            current = "methods"
            continue
        if _RESULTS_RE.match(stripped):
            current = "results"
            continue
        if _NEXT_SECTION_RE.match(stripped) and current is not None:
            current = None
            continue
        if stripped:
            sections["body"].append(para)
            if current in ("methods", "results"):
                sections[current].append(para)

    return sections


# ---------------------------------------------------------------------------
# Claim definitions and evidence maps
# ---------------------------------------------------------------------------

# Each entry: (claim_label, claim_pattern, required_evidence_patterns, kind)
# kind = "hard"  → UNSUPPORTED_CLAIM (gates exit code 1)
# kind = "soft"  → STRUCTURE_OVERCLAIM (advisory, exit code 0)
#
# claim_pattern: regex matching the asserting keyword in a sentence.
# required_evidence_patterns: list of regex; *any one* matching in
#   Methods+Results is sufficient to count the claim as supported.

def _rx(*words: str, flags: int = re.IGNORECASE) -> re.Pattern:
    return re.compile(r"\b(?:" + "|".join(words) + r")\b", flags)


CLAIM_RULES: list[dict] = [
    {
        "label": "stability",
        "claim_pattern": _rx(r"stable", r"stability", r"thermostable", r"thermostability",
                             r"robust(?:ness)?"),
        "evidence_patterns": [
            re.compile(r"\bhalf[-\s]?life\b", re.IGNORECASE),
            re.compile(r"\bresidual\s+activity\b", re.IGNORECASE),
            re.compile(r"\bactivity\s+retention\b", re.IGNORECASE),
            re.compile(r"\bretained\s+\d+\s*%", re.IGNORECASE),
            re.compile(r"\bT50\b"),
            # Bare 'Tm' is NOT evidence: it is also a primer melting temperature.
            re.compile(r"\bmelting\s+temperature\b", re.IGNORECASE),
            re.compile(r"\bthermal\s+inactivation\b", re.IGNORECASE),
            re.compile(r"\bdenaturation\s+(?:curve|midpoint)\b", re.IGNORECASE),
        ],
        "evidence_desc": "half-life / residual activity / T50 / melting temperature",
        "kind": "hard",
    },
    {
        "label": "reusability",
        "claim_pattern": _rx(r"reusab\w*", r"recyclab\w*"),
        "evidence_patterns": [
            re.compile(r"\b(?:reuse|reused)\b", re.IGNORECASE),
            re.compile(r"\brepeated[\s-]batch\b", re.IGNORECASE),
            re.compile(r"\b(?:\d+|two|three|four|five|six|several|multiple)\s+"
                       r"(?:consecutive\s+)?(?:cycles|rounds|runs)\b", re.IGNORECASE),
            re.compile(r"\bcycle\s+number\b", re.IGNORECASE),
            re.compile(r"\brecycling\s+(?:experiment|assay|run)s?\b", re.IGNORECASE),
        ],
        "evidence_desc": "reuse cycles / repeated-batch runs with retained activity",
        "kind": "hard",
    },
    {
        "label": "scalability",
        "claim_pattern": _rx(r"scalab\w*", r"scale[-\s]?up", r"industrially\s+relevant"),
        "evidence_patterns": [
            re.compile(r"\b(?:bio)?reactor\b", re.IGNORECASE),
            re.compile(r"\bfermenter\b", re.IGNORECASE),
            re.compile(r"\bpilot\b", re.IGNORECASE),
            re.compile(r"\bgram[-\s]scale\b", re.IGNORECASE),
            re.compile(r"\b\d+(?:\.\d+)?\s*L\b(?!\s*[-/])"),
        ],
        "evidence_desc": "larger-volume run (bioreactor / pilot / gram-scale)",
        "kind": "hard",
    },
    {
        "label": "mechanism",
        "claim_pattern": _rx(r"mechanism", r"mechanistic\w*", r"mechanistically"),
        "evidence_patterns": [
            re.compile(r"\bkinetics?\b", re.IGNORECASE),
            re.compile(r"\binhibition\b", re.IGNORECASE),
            re.compile(r"\bisotope\b", re.IGNORECASE),
            re.compile(r"\bdocking\b", re.IGNORECASE),
            re.compile(r"\bcrystal\s+structure\b", re.IGNORECASE),
            re.compile(r"\bmutagenesis\b", re.IGNORECASE),
            re.compile(r"\bstopped[-\s]flow\b", re.IGNORECASE),
            re.compile(r"\bmolecular\s+dynamics\b", re.IGNORECASE),
        ],
        "evidence_desc": "kinetics / inhibition / isotope / mutagenesis / structure",
        "kind": "hard",
    },
    # structural identity (assertion about what the product IS): hard
    {
        "label": "structural_identity",
        "claim_pattern": re.compile(
            r"\b(?:(?:structure|identity)\s+(?:of\s+the\s+\w+\s+)?(?:was|were|is|has\s+been)\s+"
            r"(?:confirmed|verified|established|determined)"
            r"|structurally\s+(?:confirmed|verified|characteri[sz]ed)"
            r"|(?:confirmed|verified)\s+(?:the\s+)?(?:product\s+)?structure"
            r"|structural\s+identity)\b",
            re.IGNORECASE,
        ),
        "evidence_patterns": [
            re.compile(r"\bNMR\b"),
            re.compile(r"\bX[-\s]?ray\b", re.IGNORECASE),
            re.compile(r"\bmass\s+spectrometry\b", re.IGNORECASE),
            re.compile(r"\b(?:HRMS|LC[-\s]?MS|GC[-\s]?MS|MS/MS)\b"),
            re.compile(r"\bcrystallograph\w*\b", re.IGNORECASE),
        ],
        "evidence_desc": "NMR / mass spectrometry / X-ray (beyond retention time)",
        "kind": "hard",
    },
    # authentic/genuine/genuinely: overclaim when only indirect evidence is present
    {
        "label": "authentic_genuine",
        "claim_pattern": _rx(r"authentic", r"genuine", r"genuinely"),
        "evidence_patterns": [
            re.compile(r"\bNMR\b"),
            re.compile(r"\bX[-\s]?ray\b", re.IGNORECASE),
            re.compile(r"\bmass\s+spectrometry\b", re.IGNORECASE),
            re.compile(r"\b(?:HRMS|LC[-\s]?MS|GC[-\s]?MS|MS/MS)\b"),
        ],
        "evidence_desc": "NMR / mass spectrometry / X-ray (beyond retention time)",
        "kind": "hard",
    },
]

# Secondary rule for STRUCTURE_OVERCLAIM:
# If a structural-identity or authentic/genuine claim is found, direct structural
# analysis (NMR / mass spectrometry / X-ray) is ABSENT, but INDIRECT evidence
# (retention-time matching, TLC, colorimetric or UV readout) IS present,
# downgrade to the advisory STRUCTURE_OVERCLAIM.
_INDIRECT_RE = re.compile(
    r"\b(?:retention\s+time|co[-\s]?elut\w*|TLC|thin[-\s]layer|colou?rimetric|"
    r"UV[-\s]?vis\w*|absorbance)\b",
    re.IGNORECASE,
)
_STRUCT_ANALYSIS_RE = re.compile(
    r"\b(?:NMR|HRMS|LC[-\s]?MS|GC[-\s]?MS|MS/MS|mass\s+spectrometry|X[-\s]?ray|crystallograph\w*)\b",
    re.IGNORECASE,
)

# Sentences that use structural wording but are NOT structural overclaims:
#   (a) describing an enzyme's catalytic action
#       ("the enzyme catalyzes the reaction in which ...");
#   (b) figure / scheme captions ("Figure 2. Schematic of the confirmed structure");
#   (c) an authentic STANDARD (a reference compound), which is a method detail.
_STRUCT_NONCLAIM_RE = re.compile(
    r"(?:"
    r"\b(?:catalyz|catalys)\w*\b"                   # catalyzes / catalyzed
    r"|\bschematic\s+of\b"                          # "Schematic of the ..."
    r"|\bauthentic\s+(?:standards?|samples?|references?)\b"
    r")",
    re.IGNORECASE,
)
_STRUCT_LABELS = ("structural_identity", "authentic_genuine")


# ---------------------------------------------------------------------------
# Core detection logic
# ---------------------------------------------------------------------------

def _sentence_fragments(para: str) -> list[str]:
    """Split a paragraph into sentence-like fragments on . ! ? ; delimiters."""
    parts = re.split(r"(?<=[.!?;])\s+", para.strip())
    return [p.strip() for p in parts if p.strip()]


def _text_contains_any(text_list: list[str], patterns: list[re.Pattern]) -> bool:
    combined = " ".join(text_list)
    return any(p.search(combined) for p in patterns)


def analyze_claims(paragraphs: list[str]) -> list[dict]:
    """Return list of finding dicts for all claim/evidence mismatches.

    Each finding:
      {label, sentence, required_evidence, evidence_found, verdict, kind}

    verdict: "UNSUPPORTED_CLAIM" | "STRUCTURE_OVERCLAIM" | "SUPPORTED"
    """
    sections = _split_sections(paragraphs)
    evidence_pool = sections["methods"] + sections["results"]
    # Fallback: if section detection found neither Methods nor Results headings,
    # use all paragraphs as the evidence pool — BUT this is dangerous, because a
    # claim sentence ("…potential stability under process conditions…") then sits inside its own
    # evidence pool and a stray, unrelated mention of an evidence keyword
    # elsewhere (e.g. "fermentation" used in a different context) can falsely mark
    # the claim SUPPORTED. To stay fail-closed, in fallback mode we (a) flag it,
    # and (b) exclude the claim sentence itself when checking evidence (done in
    # the per-sentence loop below via `_evidence_excluding`).
    fallback_pool = not evidence_pool
    if fallback_pool:
        evidence_pool = paragraphs

    def _evidence_excluding(claim_sentence: str, patterns: list[re.Pattern]) -> bool:
        """True if any evidence pattern matches the pool, ignoring the claim
        sentence itself (so a claim cannot be its own evidence in fallback mode)."""
        pool = evidence_pool
        if fallback_pool:
            cs = claim_sentence.strip()
            pool = [p for p in evidence_pool if cs not in p]
        return _text_contains_any(pool, patterns)

    findings: list[dict] = []
    seen_sentences: set[str] = set()  # deduplicate same sentence for same label

    for rule in CLAIM_RULES:
        label = rule["label"]
        claim_pat: re.Pattern = rule["claim_pattern"]
        ev_patterns: list[re.Pattern] = rule["evidence_patterns"]
        ev_desc: str = rule["evidence_desc"]
        kind: str = rule["kind"]

        for para in paragraphs:
            if not claim_pat.search(para):
                continue
            for sentence in _sentence_fragments(para):
                if not claim_pat.search(sentence):
                    continue
                # Skip enzyme-action descriptions, figure captions and authentic
                # standards that merely use structural wording without asserting
                # a characterized product structure (false-positive guard).
                if label in _STRUCT_LABELS and _STRUCT_NONCLAIM_RE.search(sentence):
                    continue
                dedup_key = (label, sentence[:120])
                if dedup_key in seen_sentences:
                    continue
                seen_sentences.add(dedup_key)

                ev_found = _evidence_excluding(sentence, ev_patterns)
                snippet = sentence[:120] + ("…" if len(sentence) > 120 else "")

                if not ev_found:
                    if label in _STRUCT_LABELS:
                        # Indirect evidence only (retention time, TLC, colorimetric
                        # readout) with no direct structural analysis: advisory.
                        has_indirect = _evidence_excluding(sentence, [_INDIRECT_RE])
                        has_struct = _evidence_excluding(sentence, [_STRUCT_ANALYSIS_RE])
                        if has_indirect and not has_struct:
                            verdict = "STRUCTURE_OVERCLAIM"
                            advisory_note = (
                                "Only indirect identification (retention time / TLC / "
                                "colorimetric readout) found; no NMR, mass spectrometry "
                                "or X-ray. Consider softening 'authentic'/'genuine' to "
                                "'putative' or adding a structural analysis."
                            )
                        else:
                            verdict = "UNSUPPORTED_CLAIM"
                            advisory_note = ""
                    else:
                        verdict = "UNSUPPORTED_CLAIM"
                        advisory_note = ""

                    findings.append({
                        "label": label,
                        "sentence": snippet,
                        "required_evidence": ev_desc,
                        "evidence_found": ev_found,
                        "verdict": verdict,
                        "kind": kind,
                        "note": advisory_note,
                    })
                else:
                    findings.append({
                        "label": label,
                        "sentence": snippet,
                        "required_evidence": ev_desc,
                        "evidence_found": ev_found,
                        "verdict": "SUPPORTED",
                        "kind": kind,
                        "note": "",
                    })

    return findings


# ---------------------------------------------------------------------------
# Optional: version-to-version claim drift (--compare OLD.docx)
# ---------------------------------------------------------------------------

# Headings that open the Abstract or Conclusion claim-bearing sections.
_ABSTRACT_HDR_RE = re.compile(
    r"^\s*(?:" + _SECNUM + r")?(abstract|summary)\s*$",
    re.IGNORECASE,
)
_CONCLUSION_HDR_RE = re.compile(
    r"^\s*(?:" + _SECNUM + r")?(conclusions?|concluding\s+remarks?)\s*$",
    re.IGNORECASE,
)
# Any other recognized heading closes an Abstract/Conclusion block.
_DRIFT_OTHER_HDR_RE = re.compile(
    r"^\s*(?:" + _SECNUM + r")?(introduction|materials?\s+and\s+methods?|methods?|"
    r"results?(?:\s+and\s+discussion)?|discussion|experimental|"
    r"acknowledgements?|references?|supplementary|appendix|funding|conflict)\s*$",
    re.IGNORECASE,
)


def extract_claim_sentences(paragraphs: list[str]) -> dict[str, list[str]]:
    """Collect sentence fragments under Abstract and Conclusion headings.

    Returns {"abstract": [...sentences...], "conclusion": [...sentences...]}.
    A heading toggles the active block; any other recognized heading closes it.
    If no Abstract/Conclusion heading is present the corresponding list is empty.
    """
    buckets: dict[str, list[str]] = {"abstract": [], "conclusion": []}
    current: str | None = None

    for para in paragraphs:
        stripped = para.strip()
        if _ABSTRACT_HDR_RE.match(stripped):
            current = "abstract"
            continue
        if _CONCLUSION_HDR_RE.match(stripped):
            current = "conclusion"
            continue
        if _DRIFT_OTHER_HDR_RE.match(stripped):
            current = None
            continue
        if current and stripped:
            buckets[current].extend(_sentence_fragments(para))

    return buckets


def _best_similarity(sentence: str, candidates: list[str]) -> tuple[float, str]:
    """Return (max_ratio, best_candidate) of SequenceMatcher ratio over candidates."""
    best_ratio = 0.0
    best_cand = ""
    for cand in candidates:
        ratio = difflib.SequenceMatcher(None, sentence, cand).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_cand = cand
    return best_ratio, best_cand


def compare_claim_drift(
    new_paragraphs: list[str],
    old_paragraphs: list[str],
    threshold: float = 0.5,
) -> list[dict]:
    """Flag Abstract/Conclusion claim drift between two manuscript versions.

    For each sentence in the NEW version's Abstract/Conclusion, find its best
    SequenceMatcher match in the OLD version's same section. When the best
    similarity is below `threshold` (default 0.5) the sentence is reported as
    CLAIM_DRIFT (advisory) — either a substantially reworded or newly added claim.

    Returns a list of finding dicts (verdict == "CLAIM_DRIFT", kind "soft").
    """
    new_buckets = extract_claim_sentences(new_paragraphs)
    old_buckets = extract_claim_sentences(old_paragraphs)

    findings: list[dict] = []
    for section in ("abstract", "conclusion"):
        old_sentences = old_buckets[section]
        for sentence in new_buckets[section]:
            # Ignore trivial fragments (headers, single words).
            if len(sentence.split()) < 4:
                continue
            ratio, best = _best_similarity(sentence, old_sentences)
            if ratio < threshold:
                snippet = sentence[:120] + ("…" if len(sentence) > 120 else "")
                best_snip = best[:120] + ("…" if len(best) > 120 else "")
                findings.append({
                    "label": f"claim_drift_{section}",
                    "section": section,
                    "sentence": snippet,
                    "best_old_match": best_snip if best else "(no comparable sentence in OLD)",
                    "similarity": round(ratio, 3),
                    "verdict": "CLAIM_DRIFT",
                    "kind": "soft",
                    "note": (
                        "Abstract/Conclusion claim similarity below "
                        f"{threshold} vs previous version — confirm the claim is "
                        "still supported and intended."
                    ),
                })
    return findings


# ---------------------------------------------------------------------------
# Self-test (no .docx needed; operates on string lists directly)
# ---------------------------------------------------------------------------

def _run_self_tests() -> bool:
    """Run built-in test cases. Return True if all pass."""
    PASS = True

    def check(name: str, paragraphs: list[str], expect_verdicts: set[str],
              expect_labels: set[str] | None = None) -> bool:
        findings = analyze_claims(paragraphs)
        actual_verdicts = {f["verdict"] for f in findings}
        ok = expect_verdicts.issubset(actual_verdicts)
        label_ok = True
        if expect_labels is not None:
            actual_labels = {f["label"] for f in findings if f["verdict"] in expect_verdicts}
            label_ok = expect_labels.issubset(actual_labels)
        status = "PASS" if (ok and label_ok) else "FAIL"
        print(f"  [{status}] {name}")
        if not (ok and label_ok):
            print(f"         expected verdicts : {expect_verdicts}")
            print(f"         actual verdicts   : {actual_verdicts}")
            if expect_labels:
                print(f"         expected labels   : {expect_labels}")
                actual_labels_all = {f["label"] for f in findings}
                print(f"         actual labels     : {actual_labels_all}")
        return ok and label_ok

    print("Running self-tests for claim_evidence_trace.py …")

    # -----------------------------------------------------------------------
    # T01: stability claim WITHOUT any half-life / residual-activity evidence
    #      -> must detect UNSUPPORTED_CLAIM
    # -----------------------------------------------------------------------
    paras_t01 = [
        "Methods. The enzyme was characterized by SDS-PAGE and an activity assay at 30 C.",
        "Results. The preparation showed high purity and yield.",
        "The enzyme may be stable under process conditions.",
    ]
    PASS = check("T01 stability no-evidence -> UNSUPPORTED_CLAIM",
                 paras_t01, {"UNSUPPORTED_CLAIM"}, {"stability"}) and PASS

    # -----------------------------------------------------------------------
    # T02: stability claim WITH half-life evidence in Methods
    #      -> must be SUPPORTED (no UNSUPPORTED_CLAIM)
    # -----------------------------------------------------------------------
    paras_t02 = [
        "Methods. Residual activity and half-life were measured at 40 C.",
        "Results. The half-life at 40 C was 12 h.",
        "The enzyme is stable under mild conditions.",
    ]
    findings_t02 = analyze_claims(paras_t02)
    unsupported_t02 = [f for f in findings_t02
                       if f["verdict"] == "UNSUPPORTED_CLAIM" and f["label"] == "stability"]
    status_t02 = "PASS" if len(unsupported_t02) == 0 else "FAIL"
    PASS = (len(unsupported_t02) == 0) and PASS
    print(f"  [{status_t02}] T02 stability with half-life -> SUPPORTED (no UNSUPPORTED_CLAIM)")

    # -----------------------------------------------------------------------
    # T03: 'authentic' product identified by retention time only, no NMR/MS
    #      -> must detect STRUCTURE_OVERCLAIM
    # -----------------------------------------------------------------------
    paras_t03 = [
        "Methods. The product was identified by HPLC retention time against a standard.",
        "Results. A single peak co-eluted with the reference compound.",
        "The product is authentic lactate with superior properties.",
    ]
    PASS = check("T03 authentic, retention-time only -> STRUCTURE_OVERCLAIM",
                 paras_t03, {"STRUCTURE_OVERCLAIM"}) and PASS

    # -----------------------------------------------------------------------
    # T04: structural-identity claim WITH NMR evidence
    #      -> must be SUPPORTED for the structural_identity label
    # -----------------------------------------------------------------------
    paras_t04 = [
        "Methods. NMR spectroscopy was recorded for the purified product.",
        "Results. The spectra matched the expected signals.",
        "The product structure was confirmed.",
    ]
    findings_t04 = analyze_claims(paras_t04)
    unsupported_t04 = [f for f in findings_t04
                       if f["verdict"] == "UNSUPPORTED_CLAIM"
                       and f["label"] == "structural_identity"]
    status_t04 = "PASS" if len(unsupported_t04) == 0 else "FAIL"
    PASS = (len(unsupported_t04) == 0) and PASS
    print(f"  [{status_t04}] T04 structural_identity with NMR -> SUPPORTED")

    # -----------------------------------------------------------------------
    # T05: reusability claim without any reuse experiment
    #      -> must detect UNSUPPORTED_CLAIM
    # -----------------------------------------------------------------------
    paras_t05 = [
        "Methods. Particle size was measured by dynamic light scattering.",
        "Results. The preparation had a uniform size distribution.",
        "This biocatalyst is reusable without loss of performance.",
    ]
    PASS = check("T05 reusable no-evidence -> UNSUPPORTED_CLAIM",
                 paras_t05, {"UNSUPPORTED_CLAIM"}, {"reusability"}) and PASS

    # -----------------------------------------------------------------------
    # T06: scalability claim without any larger-volume run
    #      -> must detect UNSUPPORTED_CLAIM
    # -----------------------------------------------------------------------
    paras_t06 = [
        "Methods. The product was synthesized and purified.",
        "Results. Yield was 80%.",
        "The process is scalable to industrial volumes.",
    ]
    PASS = check("T06 scalable no-evidence -> UNSUPPORTED_CLAIM",
                 paras_t06, {"UNSUPPORTED_CLAIM"}, {"scalability"}) and PASS

    # -----------------------------------------------------------------------
    # T07: scalability WITH a reactor run
    #      -> no UNSUPPORTED_CLAIM for scalability
    # -----------------------------------------------------------------------
    paras_t07 = [
        "Methods. The reaction was repeated in a 5 L bioreactor to test the process "
        "at a larger volume.",
        "Results. The titer in the bioreactor matched the shake-flask run.",
        "The process is scalable.",
    ]
    findings_t07 = analyze_claims(paras_t07)
    unsupported_t07 = [f for f in findings_t07
                       if f["verdict"] == "UNSUPPORTED_CLAIM"
                       and f["label"] == "scalability"]
    status_t07 = "PASS" if len(unsupported_t07) == 0 else "FAIL"
    PASS = (len(unsupported_t07) == 0) and PASS
    print(f"  [{status_t07}] T07 scalability with reactor run -> SUPPORTED")

    # -----------------------------------------------------------------------
    # T08: 'genuine' claim without structural analysis and without any
    #      indirect evidence either -> UNSUPPORTED_CLAIM
    # -----------------------------------------------------------------------
    paras_t08 = [
        "Methods. Gel permeation chromatography was used.",
        "Results. Molecular weight distribution was broad.",
        "This is genuinely a novel compound with unique properties.",
    ]
    PASS = check("T08 genuinely no structural evidence -> UNSUPPORTED_CLAIM",
                 paras_t08, {"UNSUPPORTED_CLAIM"}, {"authentic_genuine"}) and PASS

    # -----------------------------------------------------------------------
    # T09: no claims at all -> no findings (verdicts set empty or only SUPPORTED)
    # -----------------------------------------------------------------------
    paras_t09 = [
        "Methods. HPLC was used to quantify the product.",
        "Results. The conversion yield was 85%.",
        "The product was obtained at high purity.",
    ]
    findings_t09 = analyze_claims(paras_t09)
    hard_t09 = [f for f in findings_t09 if f["verdict"] in ("UNSUPPORTED_CLAIM",
                                                              "STRUCTURE_OVERCLAIM")]
    status_t09 = "PASS" if len(hard_t09) == 0 else "FAIL"
    PASS = (len(hard_t09) == 0) and PASS
    print(f"  [{status_t09}] T09 no claim keywords -> no hard findings")

    # -----------------------------------------------------------------------
    # FALSE-POSITIVE regression tests (the traps the original suite never hit)
    # -----------------------------------------------------------------------

    def check_no(name: str, paragraphs: list[str], forbid_verdicts: set[str],
                 label: str | None = None) -> bool:
        """Assert that NONE of forbid_verdicts appear (optionally for `label`)."""
        findings = analyze_claims(paragraphs)
        bad = [f for f in findings
               if f["verdict"] in forbid_verdicts
               and (label is None or f["label"] == label)]
        ok = len(bad) == 0
        status = "PASS" if ok else "FAIL"
        print(f"  [{status}] {name}")
        if not ok:
            for f in bad:
                print(f"         leaked: {f['verdict']} / {f['label']} | {f['sentence'][:60]}")
        return ok

    # FP01: a primer 'Tm' and a storage temperature must NOT support a stability
    #       claim. Expect UNSUPPORTED_CLAIM (not falsely SUPPORTED).
    paras_fp01 = [
        "Methods. Primers with a Tm of 60 C were used. Samples were stored at 4 C.",
        "Results. Both samples gave a single band.",
        "The enzyme is thermostable.",
    ]
    PASS = check("FP01 primer Tm / storage temperature -> still UNSUPPORTED (no false SUPPORT)",
                 paras_fp01, {"UNSUPPORTED_CLAIM"}, {"stability"}) and PASS

    # FP02: real inactivation evidence (half-life, residual activity) MUST
    #       still support the claim.
    paras_fp02 = [
        "Methods. The half-life at 50 C was determined from residual activity.",
        "Results. Residual activity was 80% after 24 h.",
        "The enzyme is stable.",
    ]
    PASS = check_no("FP02 genuine half-life -> SUPPORTED (no UNSUPPORTED leak)",
                    paras_fp02, {"UNSUPPORTED_CLAIM"}, "stability") and PASS

    # FP03: generic storage must NOT support a reusability claim.
    paras_fp03 = [
        "Methods. The catalyst was stored at 4 C.",
        "Results. No loss was observed.",
        "The catalyst is reusable.",
    ]
    PASS = check("FP03 generic storage -> still UNSUPPORTED (no false SUPPORT)",
                 paras_fp03, {"UNSUPPORTED_CLAIM"}, {"reusability"}) and PASS

    # FP04: a genuine multi-cycle reuse experiment MUST still support reusability.
    paras_fp04 = [
        "Methods. Reuse of the catalyst was measured over five cycles.",
        "Results. Activity was retained over five cycles.",
        "The catalyst is reusable.",
    ]
    PASS = check_no("FP04 reuse over five cycles -> SUPPORTED (no UNSUPPORTED leak)",
                    paras_fp04, {"UNSUPPORTED_CLAIM"}, "reusability") and PASS

    # FP05: a sentence describing an enzyme's catalytic action must NOT raise a
    #       structural overclaim.
    paras_fp05 = [
        "Methods. Activity was measured spectrophotometrically.",
        "Results. The enzyme was active.",
        "The enzyme catalyzes the reaction in which the product structure was confirmed earlier.",
    ]
    PASS = check_no("FP05 enzyme-action sentence -> no structural overclaim",
                    paras_fp05, {"UNSUPPORTED_CLAIM", "STRUCTURE_OVERCLAIM"},
                    "structural_identity") and PASS

    # FP06: figure-caption schematic must NOT raise overclaim.
    paras_fp06 = [
        "Methods. HPLC quantification was performed.",
        "Results. Yield was 85%.",
        "Figure 2. Schematic of the confirmed structure of the product.",
    ]
    PASS = check_no("FP06 figure-caption schematic -> no structural overclaim",
                    paras_fp06, {"UNSUPPORTED_CLAIM", "STRUCTURE_OVERCLAIM"},
                    "structural_identity") and PASS

    # FP07: authentic STANDARD (a reference compound) and cofactor nomenclature
    #       must trigger NO claim at all.
    paras_fp07 = [
        "Methods. NAD+ and NADH were used as cofactors; an authentic standard was purchased.",
        "Results. Lactate was formed and quantified by HPLC.",
        "The lactate moiety was transferred to the acceptor.",
    ]
    PASS = check_no("FP07 authentic standard / NAD+ nomenclature -> no findings",
                    paras_fp07, {"UNSUPPORTED_CLAIM", "STRUCTURE_OVERCLAIM"}) and PASS

    # -----------------------------------------------------------------------
    # CLAIM DRIFT tests (--compare). These exercise compare_claim_drift only;
    # the default analyze_claims path is untouched.
    # -----------------------------------------------------------------------

    # D01: an Abstract claim is substantially reworded (>50% changed) → drift.
    old_d01 = [
        "Abstract",
        "We achieved a final titer of 12 g/L of the target product.",
    ]
    new_d01 = [
        "Abstract",
        "Here we report a record conversion exceeding ninety-five percent under mild conditions.",
    ]
    drift_d01 = compare_claim_drift(new_d01, old_d01)
    got_d01 = any(f["verdict"] == "CLAIM_DRIFT" and f["section"] == "abstract"
                  for f in drift_d01)
    status_d01 = "PASS" if got_d01 else "FAIL"
    PASS = got_d01 and PASS
    print(f"  [{status_d01}] D01 reworded abstract claim → CLAIM_DRIFT detected")

    # D02: an unchanged Abstract claim → NO drift (similarity == 1.0).
    same_sentence = "We achieved a final titer of 12 g/L of the target product."
    old_d02 = ["Abstract", same_sentence]
    new_d02 = ["Abstract", same_sentence]
    drift_d02 = compare_claim_drift(new_d02, old_d02)
    no_d02 = not any(f["verdict"] == "CLAIM_DRIFT" for f in drift_d02)
    status_d02 = "PASS" if no_d02 else "FAIL"
    PASS = no_d02 and PASS
    print(f"  [{status_d02}] D02 identical abstract claim → no CLAIM_DRIFT")

    # D03: a brand-new Conclusion claim absent from OLD → drift (no comparable match).
    old_d03 = [
        "Conclusion",
        "The cascade was assembled and characterized in vitro.",
    ]
    new_d03 = [
        "Conclusion",
        "The cascade was assembled and characterized in vitro.",
        "This is the first demonstration of a fully integrated three-enzyme platform.",
    ]
    drift_d03 = compare_claim_drift(new_d03, old_d03)
    got_d03 = any(f["verdict"] == "CLAIM_DRIFT" and f["section"] == "conclusion"
                  and "first demonstration" in f["sentence"]
                  for f in drift_d03)
    status_d03 = "PASS" if got_d03 else "FAIL"
    PASS = got_d03 and PASS
    print(f"  [{status_d03}] D03 new conclusion claim → CLAIM_DRIFT detected")

    overall = "PASS" if PASS else "FAIL"
    print(f"\nSelf-test overall: {overall}")
    return PASS


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Detect unsupported claims in a manuscript .docx."
    )
    ap.add_argument("docx", nargs="?", help="manuscript .docx path")
    ap.add_argument("--json", metavar="OUT", help="write JSON report to this path")
    ap.add_argument(
        "--compare", metavar="OLD.docx", default=None,
        help=(
            "previous manuscript version .docx. When given, Abstract/Conclusion "
            "claim sentences are compared (SequenceMatcher) against the old "
            "version and CLAIM_DRIFT advisories are reported for similarity < 0.5. "
            "Without this option behavior is unchanged."
        ),
    )
    ap.add_argument("--self-test", action="store_true",
                    help="run built-in self-tests and exit (no .docx needed)")
    args = ap.parse_args(argv)

    if args.self_test:
        passed = _run_self_tests()
        return 0 if passed else 1

    if not args.docx:
        ap.print_help()
        return 2
    if not os.path.isfile(args.docx):
        print(f"ERROR: file not found: {args.docx}", file=sys.stderr)
        return 2

    paragraphs = docx_paragraphs(args.docx)
    findings = analyze_claims(paragraphs)

    # Optional version-to-version claim drift (advisory; never gates exit code).
    drift_findings: list[dict] = []
    if args.compare:
        if not os.path.isfile(args.compare):
            print(f"ERROR: --compare file not found: {args.compare}", file=sys.stderr)
            return 2
        old_paragraphs = docx_paragraphs(args.compare)
        drift_findings = compare_claim_drift(paragraphs, old_paragraphs)

    hard = [f for f in findings if f["verdict"] == "UNSUPPORTED_CLAIM"]
    advisory = [f for f in findings if f["verdict"] == "STRUCTURE_OVERCLAIM"]
    supported = [f for f in findings if f["verdict"] == "SUPPORTED"]

    report = {
        "manuscript": os.path.abspath(args.docx),
        "paragraphs_scanned": len(paragraphs),
        "total_claim_sentences": len(findings),
        "unsupported_count": len(hard),
        "overclaim_count": len(advisory),
        "supported_count": len(supported),
        "findings": findings,
    }
    if args.compare:
        report["compare_against"] = os.path.abspath(args.compare)
        report["claim_drift_count"] = len(drift_findings)
        report["claim_drift_findings"] = drift_findings

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print(f"JSON report written: {args.json}")

    # Human-readable summary
    print(f"Manuscript: {report['manuscript']}")
    print(f"  paragraphs scanned    : {report['paragraphs_scanned']}")
    print(f"  claim sentences found : {report['total_claim_sentences']}")
    print(f"  UNSUPPORTED_CLAIM     : {report['unsupported_count']}")
    print(f"  STRUCTURE_OVERCLAIM   : {report['overclaim_count']}")
    print(f"  SUPPORTED             : {report['supported_count']}")

    if hard:
        print("\n[UNSUPPORTED_CLAIM findings]")
        for f in hard:
            print(f"  label    : {f['label']}")
            print(f"  sentence : …{f['sentence']}…")
            print(f"  need     : {f['required_evidence']}")
            print()

    if advisory:
        print("[STRUCTURE_OVERCLAIM advisories]")
        for f in advisory:
            print(f"  label    : {f['label']}")
            print(f"  sentence : …{f['sentence']}…")
            print(f"  note     : {f['note']}")
            print()

    if args.compare:
        print(f"\n[CLAIM_DRIFT vs {report['compare_against']}]")
        print(f"  drift advisories : {len(drift_findings)}")
        for f in drift_findings:
            print(f"  section    : {f['section']} (similarity={f['similarity']})")
            print(f"  new claim  : …{f['sentence']}…")
            print(f"  old match  : …{f['best_old_match']}…")
            print()

    verdict_str = "PASS" if len(hard) == 0 else f"FAIL ({len(hard)} UNSUPPORTED_CLAIM)"
    print(f"RESULT: {verdict_str}")
    return 0 if len(hard) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
