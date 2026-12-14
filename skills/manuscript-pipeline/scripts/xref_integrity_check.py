#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""xref_integrity_check.py — manuscript-pipeline cross-reference integrity checker.

Scans a manuscript .docx and reports three categories of suspect cross-references:

  1. FIG_PANEL_SUSPECT   — "(Fig. N)" cited in body text whose context keywords
                           overlap more with a *different* figure/panel caption
                           than with Fig. N's own caption.
  2. SECTION_REF_SUSPECT — "Section X.Y" citation whose context keywords match
                           an adjacent section title better than X.Y itself.
  3. TABLE_OBJECT_MISMATCH — "Table N" citation mentions a topic (e.g. 'primer')
                              that conflicts with Table N's own caption topic
                              (e.g. 'enzyme'), and vice-versa.

All findings are SUSPECT-level (confirm required); the script never edits the docx.

Usage:
  python xref_integrity_check.py MANUSCRIPT.docx [--json OUT.json]
  python xref_integrity_check.py --self-test

Exit codes:
  0  — no suspects found
  1  — one or more SUSPECT findings
  2  — usage / IO error
"""
from __future__ import annotations

import os
import argparse
import json
import re
import sys
import zipfile
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

# UTF-8 stdout guard (Korean Windows console)
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# ---------------------------------------------------------------------------
# docx paragraph extraction — identical pattern to numeric_consistency_check.py
# (no python-docx dependency; read word/document.xml directly from the zip)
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
# Caption / section extraction
# ---------------------------------------------------------------------------

# Matches "Figure 9. ...", "Figure 9a. ...", "Fig. 9b ...", "Table 3. ..."
_CAPTION_RE = re.compile(
    r"^(?P<kind>Figure|Fig\.?|Table)\s+(?P<num>\d+)(?P<panel>[a-zA-Z])?"
    r"[\.\,\s]\s*(?P<text>.+)$",
    re.IGNORECASE,
)

# Matches section headers like "3.5 Enzymatic production of ..." or "2 Results"
_SECTION_RE = re.compile(
    r"^(?P<num>\d+(?:\.\d+)*)\s+(?P<title>[A-Z][^\n]{3,})$"
)


def extract_captions(paragraphs: List[str]) -> Tuple[
    Dict[str, str],   # fig_captions:   "9" -> "Glc consumption batch vs fed-batch ..."
    Dict[str, str],   # panel_captions: "9b" -> "..."
    Dict[str, str],   # table_captions: "3"  -> "Enzyme kinetic parameters ..."
]:
    """Parse figure, panel, and table captions from paragraph list."""
    fig_captions: Dict[str, str] = {}
    panel_captions: Dict[str, str] = {}
    table_captions: Dict[str, str] = {}

    for para in paragraphs:
        line = para.strip()
        m = _CAPTION_RE.match(line)
        if not m:
            continue
        kind = m.group("kind").lower().rstrip(".")
        num = m.group("num")
        panel = (m.group("panel") or "").lower()
        text = m.group("text").strip()

        if kind in ("figure", "fig"):
            # Always store the base figure caption
            if num not in fig_captions:
                fig_captions[num] = text
            # If a panel letter is present, store as panel entry too
            if panel:
                panel_captions[f"{num}{panel}"] = text
        elif kind == "table":
            if num not in table_captions:
                table_captions[num] = text

    return fig_captions, panel_captions, table_captions


def extract_sections(paragraphs: List[str]) -> Dict[str, str]:
    """Parse section headers: section_num -> title text."""
    sections: Dict[str, str] = {}
    for para in paragraphs:
        line = para.strip()
        m = _SECTION_RE.match(line)
        if m:
            sec_num = m.group("num")
            title = m.group("title").strip()
            if sec_num not in sections:
                sections[sec_num] = title
    return sections

# ---------------------------------------------------------------------------
# Token overlap similarity (heuristic)
# ---------------------------------------------------------------------------

# Stop words to ignore in overlap comparison
_STOP = frozenset({
    "a", "an", "the", "of", "in", "to", "and", "or", "is", "are", "was",
    "were", "for", "on", "at", "by", "with", "that", "this", "from", "as",
    "it", "its", "be", "been", "being", "have", "has", "had", "not", "we",
    "our", "shown", "fig", "figure", "table", "section",
})


def _tokenize(text: str) -> frozenset:
    """Lower-case alpha tokens, minus stop words."""
    tokens = re.findall(r"[a-zA-Z]+", text.lower())
    return frozenset(t for t in tokens if t not in _STOP and len(t) > 2)


def _overlap(a: str, b: str) -> float:
    """Jaccard-like overlap between two text strings (0..1)."""
    ta, tb = _tokenize(a), _tokenize(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0

# ---------------------------------------------------------------------------
# In-text citation patterns
# ---------------------------------------------------------------------------

# Matches "(Fig. 10)", "(Figure 10a)", "Fig. 9b", "Figure 9" — captures num+panel
_FIG_CITE_RE = re.compile(
    r"(?:Fig(?:ure)?\.?\s*)(?P<num>\d+)(?P<panel>[a-zA-Z])?",
    re.IGNORECASE,
)

# Matches "Table 3", "Table 3a"
_TABLE_CITE_RE = re.compile(
    r"\bTable\s+(?P<num>\d+)(?P<panel>[a-zA-Z])?",
    re.IGNORECASE,
)

# Matches "Section 3.5", "in section 2", "see Section 1.2.3"
_SECTION_CITE_RE = re.compile(
    r"\bSection\s+(?P<num>\d+(?:\.\d+)*)",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Adjacent section helper
# ---------------------------------------------------------------------------

def _adjacent_sections(sec_num: str, sections: Dict[str, str]) -> List[str]:
    """Return up to 2 section numbers adjacent (previous/next) at same depth."""
    parts = sec_num.split(".")
    # Try numeric successor/predecessor of the last component
    candidates = []
    try:
        last = int(parts[-1])
        for delta in (-1, 1):
            nxt = parts[:-1] + [str(last + delta)]
            candidates.append(".".join(nxt))
    except ValueError:
        pass
    return [c for c in candidates if c in sections]

# ---------------------------------------------------------------------------
# TABLE_OBJECT_MISMATCH topic vocabulary
# ---------------------------------------------------------------------------

# Topic groups. Only *object-identity* topics (primer / enzyme / strain) describe
# what kind of artifact a table fundamentally tabulates, and these are mutually
# exclusive: a single table is a primer list OR an enzyme-parameter table OR a
# strain table — not two at once. A genuine TABLE_OBJECT_MISMATCH means the body
# cites a table as one object kind while its caption is a different object kind.
#
# "chemical" (yield/conversion/...) and "condition" (temperature/pH/time/...) are
# NOT object identities — they are descriptive sub-topics that accompany almost
# any results table. A sentence that cites an enzyme-activity table while talking
# about yield/conversion is perfectly normal, so these two groups MUST NOT be used
# as a mismatch signal (doing so produced rampant false positives, e.g. an enzyme
# caption + "product yield ... in Table 5" body sentence).
_OBJECT_GROUPS: List[Tuple[str, frozenset]] = [
    ("primer",   frozenset({"primer", "primers", "oligonucleotide", "oligo", "oligos", "anneal", "annealing"})),
    ("enzyme",   frozenset({"enzyme", "enzymes", "enzymatic", "kinetic", "kinetics", "km", "kcat", "vmax", "catalyst"})),
    ("strain",   frozenset({"strain", "strains", "colony", "clone", "plasmid", "transformation"})),
]

# Descriptive / accompanying topics — retained for reporting context only, never
# used to raise a mismatch.
_DESCRIPTIVE_GROUPS: List[Tuple[str, frozenset]] = [
    ("chemical", frozenset({"yield", "conversion", "selectivity", "titer", "concentration", "product"})),
    ("condition",frozenset({"temperature", "incubation", "rpm", "aeration"})),
]

# Minimum object-token hits required before we trust a "dominant object" call.
# Requiring >=2 distinct hits avoids a single incidental word (e.g. "sequence"
# appearing in an enzyme discussion) from forcing a spurious object label.
_OBJECT_MIN_HITS = 2


def _dominant_object(text: str) -> Optional[str]:
    """Return the object-identity group with the most token hits (>= _OBJECT_MIN_HITS),
    or None if no object group is clearly dominant.

    Only object-identity groups (primer/enzyme/strain) are considered; descriptive
    groups (chemical/condition) never produce a mismatch and are ignored here.
    A clear winner must also strictly out-hit every other object group; a tie
    yields None (ambiguous → no flag).
    """
    tokens = frozenset(re.findall(r"[a-z]+", text.lower()))
    scores = {name: len(tokens & words) for name, words in _OBJECT_GROUPS}
    best_name = max(scores, key=lambda k: scores[k])
    best_hits = scores[best_name]
    if best_hits < _OBJECT_MIN_HITS:
        return None
    # Require a strict, unambiguous winner.
    if any(name != best_name and hits >= best_hits for name, hits in scores.items()):
        return None
    return best_name


# Backwards-compatible alias (older callers / tests may import _dominant_topic).
# It now reflects the corrected, false-positive-safe object detection.
_dominant_topic = _dominant_object

# ---------------------------------------------------------------------------
# Main detection functions
# ---------------------------------------------------------------------------

FindingDict = dict  # typed alias for clarity


def detect_fig_panel_suspects(
    paragraphs: List[str],
    fig_captions: Dict[str, str],
    panel_captions: Dict[str, str],
) -> List[FindingDict]:
    """Detect FIG_PANEL_SUSPECT: citation context matches another panel better."""
    findings: List[FindingDict] = []

    for para in paragraphs:
        for m in _FIG_CITE_RE.finditer(para):
            num = m.group("num")
            panel_letter = (m.group("panel") or "").lower()
            cited_key = f"{num}{panel_letter}" if panel_letter else num

            # Resolve target caption (panel takes priority over base)
            target_caption = panel_captions.get(cited_key) or fig_captions.get(num)
            if not target_caption:
                continue  # uncaptioned — handled by numeric_consistency_check

            # Context = sentence containing the citation (approx: 200 chars around)
            start = max(0, m.start() - 150)
            end = min(len(para), m.end() + 150)
            context = para[start:end]

            ctx_sim = _overlap(context, target_caption)

            # Search all other figure captions + panels for a better match
            best_other_key: Optional[str] = None
            best_other_sim = 0.0
            best_other_caption = ""

            all_caps: Dict[str, str] = {}
            all_caps.update({f"Fig {k}": v for k, v in fig_captions.items() if k != num})
            all_caps.update({
                f"Fig {k}": v for k, v in panel_captions.items()
                if not k.startswith(num)  # different base figure
            })

            for other_key, other_cap in all_caps.items():
                sim = _overlap(context, other_cap)
                if sim > best_other_sim:
                    best_other_sim = sim
                    best_other_key = other_key
                    best_other_caption = other_cap

            # Flag if another figure/panel matches context substantially better
            # Threshold: other_sim > ctx_sim + 0.05  AND  other_sim >= 0.10
            if (best_other_key is not None
                    and best_other_sim > ctx_sim + 0.05
                    and best_other_sim >= 0.10):
                findings.append({
                    "type": "FIG_PANEL_SUSPECT",
                    "cited": f"Fig. {cited_key}",
                    "cited_caption_snippet": target_caption[:120],
                    "cited_sim": round(ctx_sim, 3),
                    "better_match": best_other_key,
                    "better_caption_snippet": best_other_caption[:120],
                    "better_sim": round(best_other_sim, 3),
                    "context_snippet": context.strip()[:200],
                })

    return findings


def detect_section_ref_suspects(
    paragraphs: List[str],
    sections: Dict[str, str],
) -> List[FindingDict]:
    """Detect SECTION_REF_SUSPECT: citation context matches an adjacent section better."""
    findings: List[FindingDict] = []

    for para in paragraphs:
        for m in _SECTION_CITE_RE.finditer(para):
            sec_num = m.group("num")
            target_title = sections.get(sec_num)
            if not target_title:
                continue

            start = max(0, m.start() - 150)
            end = min(len(para), m.end() + 150)
            context = para[start:end]

            ctx_sim = _overlap(context, target_title)

            # Compare with adjacent sections
            for adj_num in _adjacent_sections(sec_num, sections):
                adj_title = sections[adj_num]
                adj_sim = _overlap(context, adj_title)
                if adj_sim > ctx_sim + 0.05 and adj_sim >= 0.10:
                    findings.append({
                        "type": "SECTION_REF_SUSPECT",
                        "cited": f"Section {sec_num}",
                        "cited_title": target_title,
                        "cited_sim": round(ctx_sim, 3),
                        "better_match": f"Section {adj_num}",
                        "better_title": adj_title,
                        "better_sim": round(adj_sim, 3),
                        "context_snippet": context.strip()[:200],
                    })
                    break  # one finding per citation is enough

    return findings


# ---------------------------------------------------------------------------
# Optional: SI cross-reference check (--si SI.docx)
# ---------------------------------------------------------------------------

# In-text mention of an SI item: "Fig. S3", "Figure S3a", "Table S2"
_SI_FIG_CITE_RE = re.compile(
    r"\b(?:Fig(?:ure)?\.?\s*)S(?P<num>\d+)(?P<panel>[a-zA-Z])?",
    re.IGNORECASE,
)
_SI_TABLE_CITE_RE = re.compile(
    r"\bTable\s*S(?P<num>\d+)(?P<panel>[a-zA-Z])?",
    re.IGNORECASE,
)

# SI caption header: "Figure S3. ...", "Fig. S3a ...", "Table S2. ..."
_SI_CAPTION_RE = re.compile(
    r"^(?P<kind>Figure|Fig\.?|Table)\s*S(?P<num>\d+)(?P<panel>[a-zA-Z])?"
    r"[\.\,\s]\s*",
    re.IGNORECASE,
)


def extract_si_caption_numbers(si_paragraphs: List[str]) -> Tuple[set, set]:
    """Parse SI captions, returning (fig_numbers, table_numbers) as string sets.

    Only the base numeric id is recorded (panel letters are ignored for the
    presence check) — e.g. a caption "Figure S3b." registers SI figure "3".
    """
    fig_nums: set = set()
    table_nums: set = set()
    for para in si_paragraphs:
        m = _SI_CAPTION_RE.match(para.strip())
        if not m:
            continue
        kind = m.group("kind").lower().rstrip(".")
        num = m.group("num")
        if kind in ("figure", "fig"):
            fig_nums.add(num)
        elif kind == "table":
            table_nums.add(num)
    return fig_nums, table_nums


def collect_si_citations(paragraphs: List[str]) -> Tuple[set, set]:
    """Collect SI item numbers referenced in the MAIN body text.

    Returns (cited_fig_numbers, cited_table_numbers) as string sets.
    """
    cited_figs: set = set()
    cited_tables: set = set()
    for para in paragraphs:
        for m in _SI_FIG_CITE_RE.finditer(para):
            cited_figs.add(m.group("num"))
        for m in _SI_TABLE_CITE_RE.finditer(para):
            cited_tables.add(m.group("num"))
    return cited_figs, cited_tables


def detect_si_xref_issues(
    paragraphs: List[str],
    si_paragraphs: List[str],
) -> List[FindingDict]:
    """Cross-check main-body SI references against the SI document's captions.

    Reports:
      SI_ORPHAN_REF   — main body cites "Fig. SN" / "Table SN" but the SI
                        document has no matching caption (broken reference).
      SI_DANGLING_ITEM — SI document defines a captioned "Figure SN" / "Table SN"
                        that is never referenced in the main body.
    """
    findings: List[FindingDict] = []

    si_fig_nums, si_table_nums = extract_si_caption_numbers(si_paragraphs)
    cited_figs, cited_tables = collect_si_citations(paragraphs)

    # Orphan references: cited in body but absent from SI captions.
    for num in sorted(cited_figs - si_fig_nums, key=lambda s: int(s)):
        findings.append({
            "type": "SI_ORPHAN_REF",
            "cited": f"Fig. S{num}",
            "detail": "referenced in main body but no matching SI figure caption found",
        })
    for num in sorted(cited_tables - si_table_nums, key=lambda s: int(s)):
        findings.append({
            "type": "SI_ORPHAN_REF",
            "cited": f"Table S{num}",
            "detail": "referenced in main body but no matching SI table caption found",
        })

    # Dangling items: defined in SI but never referenced in the body.
    for num in sorted(si_fig_nums - cited_figs, key=lambda s: int(s)):
        findings.append({
            "type": "SI_DANGLING_ITEM",
            "item": f"Figure S{num}",
            "detail": "captioned in SI document but never referenced in main body",
        })
    for num in sorted(si_table_nums - cited_tables, key=lambda s: int(s)):
        findings.append({
            "type": "SI_DANGLING_ITEM",
            "item": f"Table S{num}",
            "detail": "captioned in SI document but never referenced in main body",
        })

    return findings


def detect_table_object_mismatch(
    paragraphs: List[str],
    table_captions: Dict[str, str],
) -> List[FindingDict]:
    """Detect TABLE_OBJECT_MISMATCH: citation context topic conflicts with table caption topic."""
    findings: List[FindingDict] = []

    for para in paragraphs:
        for m in _TABLE_CITE_RE.finditer(para):
            num = m.group("num")
            target_caption = table_captions.get(num)
            if not target_caption:
                continue

            start = max(0, m.start() - 150)
            end = min(len(para), m.end() + 150)
            context = para[start:end]

            ctx_topic = _dominant_object(context)
            cap_topic = _dominant_object(target_caption)

            # Flag ONLY when both context and caption resolve to a *different*
            # object-identity (primer/enzyme/strain). Descriptive sub-topics
            # (yield/temperature/...) never resolve here, so normal sentences that
            # cite an enzyme table while discussing yield/conditions are not flagged.
            if (ctx_topic and cap_topic
                    and ctx_topic != cap_topic):
                findings.append({
                    "type": "TABLE_OBJECT_MISMATCH",
                    "cited": f"Table {num}",
                    "table_caption_snippet": target_caption[:120],
                    "caption_topic": cap_topic,
                    "context_topic": ctx_topic,
                    "context_snippet": context.strip()[:200],
                })

    return findings

# ---------------------------------------------------------------------------
# Main analysis entry point
# ---------------------------------------------------------------------------

def analyse(
    paragraphs: List[str],
    si_paragraphs: Optional[List[str]] = None,
) -> List[FindingDict]:
    """Run all detections; return combined list of findings.

    The three original detections always run. When `si_paragraphs` is provided
    (via --si SI.docx) an additional SI cross-reference check is appended; when
    it is None the behavior is identical to before.
    """
    fig_caps, panel_caps, table_caps = extract_captions(paragraphs)
    sections = extract_sections(paragraphs)

    findings: List[FindingDict] = []
    findings.extend(detect_fig_panel_suspects(paragraphs, fig_caps, panel_caps))
    findings.extend(detect_section_ref_suspects(paragraphs, sections))
    findings.extend(detect_table_object_mismatch(paragraphs, table_caps))
    if si_paragraphs is not None:
        findings.extend(detect_si_xref_issues(paragraphs, si_paragraphs))
    return findings

# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

def run_self_test() -> bool:
    """Built-in unit tests. Returns True if all pass."""
    all_pass = True

    # ------------------------------------------------------------------
    # Test 1 (FIG_PANEL_SUSPECT should be DETECTED)
    # Scenario: body cites "(Fig. 10)" but the context mentions
    # "batch" and "fed-batch" and "consumption", which match Fig 9b's
    # caption, not Fig 10's caption about "enzyme stability".
    # ------------------------------------------------------------------
    paragraphs_t1 = [
        # Captions
        "Figure 9b. Glc consumption batch vs fed-batch profile over 48 h.",
        "Figure 10. Enzyme stability over time at several temperatures.",
        # Body sentence that cites Fig. 10 but talks about batch/fed-batch/Glc consumption
        (
            "The linear cascade showed efficient Glc consumption in batch and "
            "fed-batch modes (Fig. 10), confirming substrate utilization kinetics."
        ),
    ]
    figs_t1, panels_t1, _ = extract_captions(paragraphs_t1)
    sects_t1 = extract_sections(paragraphs_t1)
    findings_t1 = detect_fig_panel_suspects(paragraphs_t1, figs_t1, panels_t1)
    got_suspect = any(f["type"] == "FIG_PANEL_SUSPECT" and "Fig. 10" in f["cited"]
                      for f in findings_t1)
    if not got_suspect:
        print("FAIL Test 1 — FIG_PANEL_SUSPECT not detected for Fig. 10 / Fig. 9b scenario")
        all_pass = False
    else:
        print("PASS Test 1 — FIG_PANEL_SUSPECT detected (Fig. 10 context matches Fig 9b caption)")

    # ------------------------------------------------------------------
    # Test 2 (FIG_PANEL_SUSPECT should NOT be flagged when context
    # clearly matches the cited figure)
    # ------------------------------------------------------------------
    paragraphs_t2 = [
        "Figure 10. Glucose consumption in batch and fed-batch fermentation.",
        "The batch and fed-batch consumption profiles are shown in Fig. 10.",
    ]
    figs_t2, panels_t2, _ = extract_captions(paragraphs_t2)
    findings_t2 = detect_fig_panel_suspects(paragraphs_t2, figs_t2, panels_t2)
    if findings_t2:
        print(f"FAIL Test 2 — false positive FIG_PANEL_SUSPECT raised: {findings_t2}")
        all_pass = False
    else:
        print("PASS Test 2 — no FIG_PANEL_SUSPECT for well-matched Fig. 10 citation")

    # ------------------------------------------------------------------
    # Test 3 (SECTION_REF_SUSPECT should be DETECTED)
    # Scenario: body says "see Section 3.5" but context mentions
    # "enzyme immobilisation" which matches Section 3.6 better.
    # ------------------------------------------------------------------
    paragraphs_t3 = [
        # Section headers (must match _SECTION_RE — capital start)
        "3.5 Substrate preparation and buffer conditions",
        "3.6 Enzyme immobilization and reusability assay",
        # Body: cites 3.5 but context is about enzyme immobilization
        (
            "Enzyme immobilization onto magnetic beads was optimized as described "
            "in Section 3.5, allowing repeated reusability without significant loss."
        ),
    ]
    sects_t3 = extract_sections(paragraphs_t3)
    findings_t3 = detect_section_ref_suspects(paragraphs_t3, sects_t3)
    got_sec = any(f["type"] == "SECTION_REF_SUSPECT" and "3.5" in f["cited"]
                  for f in findings_t3)
    if not got_sec:
        print("FAIL Test 3 — SECTION_REF_SUSPECT not detected for Section 3.5 / 3.6 scenario")
        all_pass = False
    else:
        print("PASS Test 3 — SECTION_REF_SUSPECT detected (Section 3.5 context matches 3.6 better)")

    # ------------------------------------------------------------------
    # Test 4 (TABLE_OBJECT_MISMATCH should be DETECTED)
    # Scenario: body cites Table 2 while talking about primers,
    # but Table 2's caption is about enzymes.
    # ------------------------------------------------------------------
    paragraphs_t4 = [
        "Table 2. Enzyme kinetic parameters including kcat and Km values.",
        (
            "The PCR primer sequences and annealing temperatures used for "
            "oligonucleotide amplification are listed in Table 2."
        ),
    ]
    _, _, tables_t4 = extract_captions(paragraphs_t4)
    findings_t4 = detect_table_object_mismatch(paragraphs_t4, tables_t4)
    got_tab = any(f["type"] == "TABLE_OBJECT_MISMATCH" and "Table 2" in f["cited"]
                  for f in findings_t4)
    if not got_tab:
        print("FAIL Test 4 — TABLE_OBJECT_MISMATCH not detected for primer vs enzyme mismatch")
        all_pass = False
    else:
        print("PASS Test 4 — TABLE_OBJECT_MISMATCH detected (primer context vs enzyme caption)")

    # ------------------------------------------------------------------
    # Test 5 (TABLE_OBJECT_MISMATCH should NOT fire when topics align)
    # ------------------------------------------------------------------
    paragraphs_t5 = [
        "Table 3. PCR primer sequences and oligonucleotide design for gene cloning.",
        "The oligonucleotide sequences used for amplification are shown in Table 3.",
    ]
    _, _, tables_t5 = extract_captions(paragraphs_t5)
    findings_t5 = detect_table_object_mismatch(paragraphs_t5, tables_t5)
    if findings_t5:
        print(f"FAIL Test 5 — false positive TABLE_OBJECT_MISMATCH: {findings_t5}")
        all_pass = False
    else:
        print("PASS Test 5 — no TABLE_OBJECT_MISMATCH for matching primer/primer scenario")

    # ------------------------------------------------------------------
    # Test 6 (FALSE-POSITIVE GUARD): an enzyme-parameter table cited while
    # the body sentence discusses product yield/conversion (a descriptive
    # sub-topic, not an object identity). This is a perfectly normal
    # cross-reference and MUST NOT be flagged.
    # ------------------------------------------------------------------
    paragraphs_t6 = [
        "Table 5. Specific activity and kinetic parameters of the purified enzymes.",
        ("The product yield and conversion reached 95% under the optimized "
         "reaction, as listed in Table 5."),
    ]
    _, _, tables_t6 = extract_captions(paragraphs_t6)
    findings_t6 = detect_table_object_mismatch(paragraphs_t6, tables_t6)
    if findings_t6:
        print(f"FAIL Test 6 — false positive: enzyme table + yield context flagged: {findings_t6}")
        all_pass = False
    else:
        print("PASS Test 6 — no false positive for enzyme table cited in a yield/conversion sentence")

    # ------------------------------------------------------------------
    # Test 7 (FALSE-POSITIVE GUARD): a single incidental object word must not
    # force an object label. Caption is a chemical/condition table; body
    # mentions one stray "sequence"-like word — below the >=2 hit threshold.
    # ------------------------------------------------------------------
    paragraphs_t7 = [
        "Table 7. Product concentration and conversion at each reaction time.",
        ("A representative substrate sequence context is summarized together "
         "with the reaction time course in Table 7."),
    ]
    _, _, tables_t7 = extract_captions(paragraphs_t7)
    findings_t7 = detect_table_object_mismatch(paragraphs_t7, tables_t7)
    if findings_t7:
        print(f"FAIL Test 7 — false positive from a single incidental object word: {findings_t7}")
        all_pass = False
    else:
        print("PASS Test 7 — single incidental object word does not trigger a mismatch")

    # ------------------------------------------------------------------
    # Test 8 (SI cross-reference): body cites Fig. S1 and Fig. S3; SI doc
    # defines Figure S1 and Figure S2 (+ Table S1, never cited).
    #   → Fig. S3 = orphan ref (cited, not in SI)
    #   → Figure S2 = dangling item (in SI, not cited)
    #   → Table S1 = dangling item (in SI, not cited)
    #   → Fig. S1 must NOT be flagged (cited and present).
    # ------------------------------------------------------------------
    body_t8 = [
        "As detailed in Fig. S1, the kinetics were measured; see also Fig. S3.",
    ]
    si_t8 = [
        "Figure S1. Kinetic traces of the purified enzyme.",
        "Figure S2. Calibration curve for the substrate.",
        "Table S1. Primer sequences used in this study.",
    ]
    findings_t8 = detect_si_xref_issues(body_t8, si_t8)
    orphans_t8 = {f["cited"] for f in findings_t8 if f["type"] == "SI_ORPHAN_REF"}
    dangling_t8 = {f["item"] for f in findings_t8 if f["type"] == "SI_DANGLING_ITEM"}
    ok_t8 = (
        orphans_t8 == {"Fig. S3"}
        and dangling_t8 == {"Figure S2", "Table S1"}
    )
    if not ok_t8:
        print(f"FAIL Test 8 — SI xref mismatch. orphans={orphans_t8} dangling={dangling_t8}")
        all_pass = False
    else:
        print("PASS Test 8 — SI xref: orphan Fig. S3 + dangling Figure S2/Table S1 detected, Fig. S1 clean")

    return all_pass

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _print_findings(findings: List[FindingDict]) -> None:
    if not findings:
        print("\n[xref_integrity_check] No suspect cross-references found.")
        return

    print(f"\n[xref_integrity_check] {len(findings)} SUSPECT finding(s):\n")
    for i, f in enumerate(findings, 1):
        kind = f["type"]
        print(f"  [{i}] {kind}")
        if kind == "FIG_PANEL_SUSPECT":
            print(f"       Cited      : {f['cited']} (sim={f['cited_sim']})")
            print(f"       Caption    : \"{f['cited_caption_snippet']}\"")
            print(f"       Better fit : {f['better_match']} (sim={f['better_sim']})")
            print(f"       Caption    : \"{f['better_caption_snippet']}\"")
        elif kind == "SECTION_REF_SUSPECT":
            print(f"       Cited      : {f['cited']} — \"{f['cited_title']}\" (sim={f['cited_sim']})")
            print(f"       Better fit : {f['better_match']} — \"{f['better_title']}\" (sim={f['better_sim']})")
        elif kind == "TABLE_OBJECT_MISMATCH":
            print(f"       Cited      : {f['cited']}")
            print(f"       Caption topic : {f['caption_topic']}")
            print(f"       Context topic : {f['context_topic']}")
            print(f"       Caption    : \"{f['table_caption_snippet']}\"")
        elif kind == "SI_ORPHAN_REF":
            print(f"       Cited      : {f['cited']}")
            print(f"       Detail     : {f['detail']}")
        elif kind == "SI_DANGLING_ITEM":
            print(f"       SI item    : {f['item']}")
            print(f"       Detail     : {f['detail']}")
        if "context_snippet" in f:
            print(f"       Context    : \"{f['context_snippet']}\"")
        print()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Cross-reference integrity checker for manuscript .docx files."
    )
    parser.add_argument(
        "docx", nargs="?",
        help="Path to .docx manuscript.",
    )
    parser.add_argument(
        "--json", metavar="OUT",
        help="Write JSON report to this path.",
    )
    parser.add_argument(
        "--si", metavar="SI.docx", default=None,
        help=(
            "Supplementary Information .docx. When given, main-body 'Fig. SN' / "
            "'Table SN' references are cross-checked against SI captions, "
            "reporting orphan (cited-but-missing) and dangling (defined-but-uncited) "
            "SI items. Without this option behavior is unchanged."
        ),
    )
    parser.add_argument(
        "--self-test", action="store_true",
        help="Run built-in self-tests without a docx file.",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        ok = run_self_test()
        if ok:
            print("\nSELFTEST=PASS")
            return 0
        else:
            print("\nSELFTEST=FAIL")
            return 1

    if not args.docx:
        parser.error("Provide a .docx path, or use --self-test.")

    try:
        paragraphs = docx_paragraphs(args.docx)
    except (FileNotFoundError, zipfile.BadZipFile) as exc:
        print(f"ERROR: cannot read {args.docx!r}: {exc}", file=sys.stderr)
        return 2

    si_paragraphs: Optional[List[str]] = None
    if args.si:
        try:
            si_paragraphs = docx_paragraphs(args.si)
        except (FileNotFoundError, zipfile.BadZipFile) as exc:
            print(f"ERROR: cannot read SI {args.si!r}: {exc}", file=sys.stderr)
            return 2

    findings = analyse(paragraphs, si_paragraphs=si_paragraphs)
    _print_findings(findings)

    if args.json:
        report = {
            "source": args.docx,
            "si_source": args.si,
            "findings": findings,
            "total": len(findings),
        }
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print(f"[xref_integrity_check] JSON report written to {args.json}")

    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
