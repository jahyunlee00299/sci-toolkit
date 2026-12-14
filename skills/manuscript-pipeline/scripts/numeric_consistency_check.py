#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""numeric_consistency_check.py — manuscript-pipeline Phase 3 self-review helper.

Scans a manuscript .docx (and optional Table/figure CSV sidecars) and reports:
  1. Numeric conflicts: same labeled quantity (e.g. sEF, titer, yield) carrying
     different values across body text / tables / figure CSVs.  This is the
     "single source of truth" check (a metric reported three ways in the body, a table
     and a figure CSV is the canonical case).
  2. Untraceable figures/tables: a "Figure N" / "Table N" cited in body text but with
     no corresponding caption, or a captioned float never cited in the body.
  3. Mass-balance violations (MASS_BALANCE): "initial X mM ... consumption/consumed Y mM"
     patterns where Y > X (more substrate consumed than was initially present).
  4. Percent-vs-absolute mismatches (PCT_ABS_MISMATCH): "P% of A mM" computes P/100*A
     and cross-checks against any other absolute value for the same quantity in the text.
  5. Abstract-vs-body conflicts: same labeled quantity appearing in the abstract section
     and in the body/conclusion with differing values; the source (abstract/body/conclusion)
     is annotated in the existing conflict report.

It is a *reviewer*, not an editor — it never modifies the manuscript.  Output is a
JSON report (machine-checkable) plus a human summary; exit code is non-zero when any
hard finding (conflict or untraceable float) is present, so it can gate a workflow.

Usage:
  python numeric_consistency_check.py MANUSCRIPT.docx [--csv DIR_OR_GLOB ...]
                                       [--json OUT.json] [--tol 0.02]
                                       [--self-test]

--tol is the relative tolerance below which two numbers for the same label are
treated as "the same" (default 2%, accommodating rounding such as 1.816 -> 1.8).
"""
from __future__ import annotations

import argparse
import csv
import glob
import io
import json
import os
import re
import sys
from pathlib import Path
import zipfile

# UTF-8 stdout guard (Korean Windows console)
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


# --- docx text extraction (no python-docx dependency: read the zip directly) ---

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


# OMML (<m:oMath>) equation reader: shared with nomenclature_lint.py in this folder.
try:
    import types as _types
    import nomenclature_lint as _nl  # noqa: E402
    omml = _types.SimpleNamespace(iter_equations=_nl.iter_equations)
except Exception:  # defusedxml missing or module absent: equation scanning becomes a no-op
    omml = None


# Extraction is delegated to docx_text.py at the top of this file; keep a single
# docx_paragraphs() definition (a second one would silently shadow the first).


def _read_document_xml(path):
    """Read word/document.xml raw text out of the docx zip (same zipfile
    approach as docx_paragraphs above -- no unpack.py, no python-docx)."""
    with zipfile.ZipFile(path) as z:
        return z.read("word/document.xml").decode("utf-8", "replace")


def equation_quantities(path):
    """Return list of quantity dicts found INSIDE <m:oMath> equations, via the
    SAME _find_quantities() pipeline used for plain body text. Each equation's
    flattened omml.iter_equations() text is scanned as its own text block, with
    a distinct source label "equation@char{start}-{end}" so equation-derived
    quantities are traceable in conflict reports back to the exact document.xml
    offset that produced them.

    Degrades to an empty list (never raises) if the equation reader could not be imported,
    or if word/document.xml is absent/unreadable -- equation scanning is
    additive, it must never break the existing plain-text scan path.
    """
    if omml is None:
        return []
    try:
        document_xml = _read_document_xml(path)
    except (KeyError, zipfile.BadZipFile, OSError):
        return []

    out = []
    for eq in omml.iter_equations(document_xml):
        source = f"equation@char{eq['start']}-{eq['end']}"
        out.extend(_find_quantities(eq["text"], source))
    return out

# --- numeric extraction ---

# A labeled quantity: a token (sEF, cEF, titer, yield, conversion, ee) optionally
# with "= : of" then a number with optional unit. We capture (label, value, unit, context).
NUM = r"[-+]?\d+(?:\.\d+)?"
# Known quantity keywords worth cross-checking (case-insensitive, word-ish boundaries).
QUANTITY_KEYS = [
    "sEF", "cEF", "E-factor", "Efactor",
    "titre", "titer",
    "yield", "conversion", "selectivity",
    # NOTE: "ee" (enantiomeric excess) and "de" (diastereomeric excess) were
    # removed from the default set. As bare two-letter tokens they match inside
    # ordinary words ("decreased", "absorbance", "degree") and inside XML rsid
    # attributes, producing a flood of garbage CONFLICTs on manuscripts that do
    # not even report ee/de (e.g. enzyme-cascade papers). They are opt-in via
    # --stereo for asymmetric-synthesis manuscripts that genuinely use them.
    "MPSP",
    "productivity", "STY",
    "TON", "TOF",
    "TTN",
]
# Opt-in stereochemistry labels (asymmetric synthesis only).
STEREO_KEYS = ["ee", "de"]


# The {0,3}-intermediate-words window in the pattern below is deliberately loose
# (it must span "sEF reached", "titer = ", "yield of"), but that lets a number
# which is NOT the quantity slip in. Three such matches would be reported
# as CONFLICTs:
#   "sEF (Equation 4a) excludes water"   -> sEF   = 4.0   (an equation label)
#   "titers at 20 °C (25.0 mM)"          -> titer = 20.0  (a temperature)
#   "titer 2.0-fold (from 30.0 mM)"      -> titer = 2.0   (a ratio)
# So a match is dropped when the text between label and number names a different
# referent, or when a unit-less number is immediately followed by a unit this
# quantity never carries.
_CROSS_REF = re.compile(
    r"\b(?:equation|eq|figure|fig|table|scheme|section|entry|ref|reference|"
    r"step|panel)\b", re.IGNORECASE)
# Any OTHER quantity keyword sitting between a label and the number it will
# claim outranks that label's claim: "150 mM titer and 90.0% yield" let the
# {0,3}-intermediate-words window skip past "and" and read titer = 90.0,
# which is really the sentence's yield value. Built once from QUANTITY_KEYS
# (each key already escaped, longest first so "E-factor" is not shadowed by
# a hypothetical shorter alias) rather than hand-listing them a second time.
_OTHER_KEY_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(k) for k in
                         sorted(QUANTITY_KEYS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)
_OTHER_UNIT = re.compile(r"\s*(?:°C|℃|\bK\b|\brpm\b|\bnm\b)")
_RATIO_SUFFIX = re.compile(r"\s*(?:-\s*fold|\s+fold|\s*times|\s*:\s*\d)")
# A number immediately followed by a dash/en-dash and another number is the
# LOW end of a range ("yield 40.0-90.0%", "titer 30.0-200.0 mM"), not a
# single measured value -- unlike _RATIO_SUFFIX/_OTHER_UNIT this must be
# checked regardless of whether the first number carries its own unit,
# because a range's unit typically sits only after the second number.
# Example: "the calibration range covered titer 2.0-9.0 mg/L" would produce a
# phantom [CONFLICT] between the range's own two endpoints treated as
# competing single claims for the SAME quantity.
_RANGE_SUFFIX = re.compile(r"\s*[-–—]\s*" + NUM)

# A bare number glued directly to a letter with no space ("3D", "7D") is part
# of a compound token (a decision-space dimensionality, a plate well ID, ...),
# never a standalone value -- even though it carries no unit of its own that
# would trip _OTHER_UNIT/_RATIO_SUFFIX. Example:
# "...a yield across the 4D design grid" lets the loose intermediate-
# word window skip past "across the" and read "yield = 4" from "4D".
_GLUED_LETTER_SUFFIX = re.compile(r"^[A-Za-z]")

# Quantities that are concentrations/rates/costs and therefore NEVER carry a
# bare "%" of their own (percent belongs to yield/conversion/selectivity).
# Used to reject a match whose real unit -- found past an error term the
# label-adjacency window cannot see -- disagrees with what the label can mean.
# Normalized inline (lowercase, "-"/"_" stripped) rather than via
# _norm_label(), which is defined later in the file and would be a forward
# reference at module load time.
_NEVER_PERCENT_KEYS = {
    k.lower().replace("-", "").replace("_", "") for k in
    ["sEF", "cEF", "E-factor", "Efactor", "titre", "titer",
     "MPSP", "productivity", "STY", "TON", "TOF", "TTN"]
}
# An error term ("+/- 0.3", "± 0.3") sitting between a value and its real
# unit. "14.0 ± 1.0%" -- the label-adjacency window in _find_quantities
# only looks a few characters past the bare value, so it never sees the "%"
# past the error term and the match falls through with unit="". Example:
# "the serum titer was 14.0 ± 1.0% of the reference pool and 610 ± 20 U/mL"
# binds the label "titer" (the nearest preceding keyword) to "14.0", whose
# unit, once you look past the error term, is % -- titer/titre/MPSP/...
# never carry a bare %, so it is not a titer value at all.
_ERROR_TERM_RE = re.compile(r"\s*(?:\+/-|±)\s*" + NUM)


def _percent_past_error_term(text, value_end):
    """True if a bare '%' sits right after an optional '+/-'/'±' error term
    following the number at ``value_end`` -- i.e. the number's REAL unit is
    percent, invisible to the label-adjacency window that stops a few chars
    short of it."""
    pos = value_end
    m = _ERROR_TERM_RE.match(text[pos:pos + 20])
    if m:
        pos += m.end()
    return text[pos:pos + 2].lstrip().startswith("%")

# A "qualifier" disambiguates WHICH thing a labeled number belongs to, when a
# manuscript reports the same quantity (e.g. "titer", "yield", "selectivity")
# for more than one product/strain/species in the same document. Grouping by
# (label, unit) alone conflates them: "D-Ser yield 62.0%" and
# "L-Ser yield 18.0%" would land in one [CONFLICT] group even though no
# sentence claims one number for one thing.
# This is deliberately generic (not "D-Ser/L-Ser" hardcoded) so it also covers
# different strains (EcMdh/BsMdh), different species (E. coli/B. subtilis/
# S. cerevisiae), and explicit enantiomer/isomer prefixes.
#   - D-/L- stereo-descriptor prefix directly on a word ("D-Ser", "L-serine")
#   - genus-abbreviated species binomial ("E. coli", "B. subtilis")
#   - a short mixed-case strain/enzyme code with an internal case change or
#     digit ("EcMdh", "BsMdh", "CT-A1", "EcAdh2") -- long enough to not catch
#     ordinary capitalized words, short enough to stay a code, not a sentence.
#   - a "<word>-optimal" scenario name ("titer-optimal", "yield-optimal"): a
#     manuscript that compares several named operating points reports one
#     value per scenario, which is the same context-blind-grouping failure
#     as a product/strain name, just spelled with a common English
#     adjective instead of a domain-specific code.
_QUALIFIER_RE = re.compile(
    r"\b(?:[DL]-[A-Za-z]{3,}"
    r"|[A-Z]\.\s?[a-z]{3,}"
    r"|[A-Z][a-z]+[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)?"
    r"|[A-Z]{1,3}-[A-Za-z]\d+"
    r"|[A-Za-z]+-optimal)\b"
)


_CLAUSE_BREAK_RE = re.compile(
    r"(?<!\d)(?<![A-Z])[.;](?!\d)"  # a period/semicolon that is neither a
                                    # decimal point ("88.0") nor a genus
                                    # abbreviation's period ("S. cerevisiae",
                                    # which _QUALIFIER_RE itself matches).
                                    # NOTE: deliberately case-SENSITIVE --
                                    # re.IGNORECASE makes [A-Z] match lower-
                                    # case too, which blocked every ordinary
                                    # sentence-ending period after a lower-
                                    # case word ("measured; at the ...").
    r"|,\s+and\b"                   # ", and" -- a fresh clause even without one
    r"|;",                          # any remaining semicolon (belt-and-
                                    # braces: a semicolon is never a decimal
                                    # point or a genus abbreviation, so it
                                    # never needed the lookbehind guards above)
)


# A figure/table PANEL marker ("(a)", "(b)", ...) at the head of a sentence
# group. Deliberately narrow -- a lowercase single letter in parentheses,
# immediately followed by a capitalized word -- so it matches the specific,
# common multi-panel-caption convention ("(a) D-Ser extraction by...", "(b)
# L-Ser extraction by...") and not an ordinary parenthetical aside like
# "(mean +/- SD, n = 3)" or "(a lower yield)".
_PANEL_MARKER_RE = re.compile(r"\([a-z]\)\s+(?=[A-Z])")


def _nearby_qualifier(text, start, end, radius=60):
    """Return the qualifying token that governs the number at [start, end),
    or None if none is found within ``radius`` characters on either side.

    English states the subject before the measurement ("D-Ser extraction
    reached 62.0% yield"), so a qualifier BEFORE the number,
    within the same clause, is preferred outright over one merely closer by
    raw distance. Nearest-by-distance alone can pick the wrong side:
    "...D-Ser yield of 62.0% and a titer of 9.5 g/L (first extract),
    and an L-Ser yield of 18.0% and a titer of 2.5 g/L..." puts "L-Ser"
    (next clause) textually closer to "9.5" than "D-Ser" (this clause), so
    9.5 g/L would be tagged L-Ser -- the wrong product, and it then no
    longer conflicts with the genuinely-L-Ser 2.5 g/L.

    The search-before window stops at a clause break (. ; or ", and") so a
    qualifier from an unrelated earlier clause is not pulled across it;
    search-after has no such stop since a trailing qualifier is only used
    when nothing precedes the number in its own clause.

    A multi-panel figure/table caption is a SEPARATE case from ordinary
    prose: "(a) Reaction over CT-A1 ... After 6 h the conversion was
    55.0%" puts the panel's subject 120+ characters before the
    value, well past ``radius`` -- but a panel marker is what actually
    bounds the scope, not a character count, so when one is found within a
    WIDER search it is trusted regardless of distance, and it also caps the
    search so an EARLIER panel's subject ("(a) D-Ser...") cannot leak into a
    LATER panel's number once "(b) L-Ser..." has started a new one. This is
    deliberately gated on the specific _PANEL_MARKER_RE shape (not a blanket
    radius increase for all text), which manuscripts use for exactly
    this multi-panel-caption purpose and ordinary prose does not.
    """
    # 1) same-clause, before the number: walk left from `start` to the
    # nearest clause break (or window edge), then take the LAST qualifier
    # in that span (closest to the number, but never crossing the break).
    lo = max(0, start - radius)
    before = text[lo:start]
    breaks = list(_CLAUSE_BREAK_RE.finditer(before))
    clause_start = breaks[-1].end() if breaks else 0
    before_clause = before[clause_start:]
    before_matches = list(_QUALIFIER_RE.finditer(before_clause))
    if before_matches:
        return before_matches[-1].group(0)

    # 1b) panel-caption fallback: search further back (a fixed, generous cap,
    # not "however far it takes") for the nearest PANEL MARKER, then take the
    # first qualifier after it. Only engaged when nothing was found in 1) --
    # a same-clause qualifier always wins -- and only when a panel marker
    # actually exists in that span, so ordinary prose never gets a wider
    # search.
    panel_radius = 220
    plo = max(0, start - panel_radius)
    panel_span = text[plo:start]
    panel_matches = list(_PANEL_MARKER_RE.finditer(panel_span))
    if panel_matches:
        panel_start = panel_matches[-1].end()
        panel_clause = panel_span[panel_start:]
        panel_qualifiers = list(_QUALIFIER_RE.finditer(panel_clause))
        if panel_qualifiers:
            return panel_qualifiers[0].group(0)

    # 2) fall back to the nearest qualifier after the number, not crossing a
    # clause break either (a genuinely unqualified number should not borrow
    # a qualifier from the NEXT claim just because it is nearby).
    hi = min(len(text), end + radius)
    after = text[end:hi]
    after_break = _CLAUSE_BREAK_RE.search(after)
    after_clause = after[:after_break.start()] if after_break else after
    after_matches = list(_QUALIFIER_RE.finditer(after_clause))
    if after_matches:
        return after_matches[0].group(0)
    return None


def _find_quantities(text, source):
    """Return list of dicts {label, value, unit, source, context} found in text.

    De-duplicated per (label, value, unit) within a single text block so that a
    quantity is not double-counted when several keys (e.g. "E-factor" and "sEF")
    sit next to the same number.
    """
    out, seen = [], set()
    for key in QUANTITY_KEYS:
        # label, then up to a short run of separators/words/punctuation
        # (handles "sEF) of 1.8", "titer = 10.3 g/L", "yield of 42.6%",
        #  "sEF reached 2.0"), then a number and optional unit.
        pat = re.compile(
            r"(?P<label>" + re.escape(key) + r")"
            r"[\s():=]*"
            r"(?:\w+[\s():=]+){0,3}"  # allow up to 3 intermediate words (e.g. "value was")
            r"(?:was|is|of|at|reached|reaching|equal\s+to)?[\s():=]*"
            r"(?P<value>" + NUM + r")"
            # An error term ("± 4.3", "+/- 0.3") may sit between the value and
            # its OWN unit ("80.0 ± 3.0 mM") -- skip it before looking for
            # the unit, or the unit capture group never reaches "mM" and the
            # match falls through as unit-less. Example:
            # "the titer reached 80.0 ± 3.0 mM" would give titer=80.0,
            # unit="" instead of unit="mM", which then collides with an
            # unrelated unit-less titer mention elsewhere in the document.
            r"(?:\s*(?:\+/-|±)\s*" + NUM + r")?"
            r"\s*(?P<unit>%|g/L|g/g|U/mL|mM|M|\$/kg|kg|mol/mol)?",
            re.IGNORECASE,
        )
        # The {0,3}-intermediate-words window is deliberately loose (it has to
        # span "sEF reached", "titer = ", "yield of"), but that lets a number
        # that is NOT the quantity slip in. Examples:
        #   "sEF (Equation 4a) excludes water"  -> sEF = 4.0
        #   "titers at 20 °C (25.0 mM)"         -> titer = 20.0   (a temperature)
        # Both then showed up as CONFLICTs against the genuine values. Drop a
        # match whose intervening text names a DIFFERENT referent.
        for m in pat.finditer(text):
            # text between the label and the number decides whether this number
            # really belongs to the label (see _CROSS_REF / _OTHER_UNIT above)
            between = text[m.start("label") + len(key):m.start("value")]
            if _CROSS_REF.search(between):
                continue
            if _OTHER_KEY_RE.search(between):
                continue  # a different quantity keyword owns this number instead
            # A number with NO recognized unit of its own, immediately followed
            # by a unit this quantity never uses, belongs to something else:
            #   "titers at 20 °C (25.0 mM)"  -> 20 is a temperature
            #   "titer 2.0-fold (from 30.0)" -> 2.0 is a ratio
            # Allow for the space Word puts before the unit.
            trailing = text[m.end("value"):m.end("value") + 8]
            if not (m.group("unit") or "").strip() and (
                    _OTHER_UNIT.search(trailing) or _RATIO_SUFFIX.match(trailing)
                    or _GLUED_LETTER_SUFFIX.match(trailing)):
                continue
            # Range check applies regardless of whether THIS number carries a
            # unit (a range's unit typically trails the SECOND number: "titer
            # 30.0-200.0 mM"), so it is checked separately from the
            # unit-gated guards above.
            if _RANGE_SUFFIX.match(trailing):
                continue
            # A number whose REAL unit is "%" cannot belong to a label that
            # never carries percent (titer, MPSP, TOF, ...) -- percent
            # belongs to yield/conversion/selectivity. Two ways this "%" can
            # show up: captured directly as m.group("unit") (now that the
            # pattern's unit lookahead skips an error term, "14.0 ± 1.0%"
            # captures unit="%" outright), or -- if the error-term skip above
            # did not reach it for some other punctuation shape -- found by
            # _percent_past_error_term as a fallback. See that function's
            # docstring for the measured case ("titer" claiming a paired
            # "14.0 ± 1.0%" that is really a percentage of a reference pool).
            if _norm_label(key) in _NEVER_PERCENT_KEYS and (
                    (m.group("unit") or "").strip() == "%"
                    or (not (m.group("unit") or "").strip()
                        and _percent_past_error_term(text, m.end("value")))):
                continue
            # The number can also be claimed from the OTHER side: "150 mM
            # titer and 90.0% yield" puts "titer" right before a number that
            # is immediately followed (after its own unit) by "yield" -- that
            # trailing keyword owns the number, not the label this iteration
            # is testing. Look just past the matched unit (or the bare value
            # when there is none) for a DIFFERENT quantity keyword with
            # nothing but a short connector in between; the keyword this
            # match is itself testing for is excluded, or "90.0% yield"
            # would reject its own, correct, "yield" match.
            unit_end = m.end("unit") if m.group("unit") else m.end("value")
            after_unit = text[unit_end:unit_end + 20].lstrip(" ,;:()-")
            after_m = _OTHER_KEY_RE.match(after_unit)
            if after_m and _norm_label(after_m.group(0)) != _norm_label(key):
                continue
            value = float(m.group("value"))
            unit = (m.group("unit") or "").strip()
            dedup = (_norm_label(key), value, unit)
            if dedup in seen:
                continue
            seen.add(dedup)
            start = max(0, m.start() - 35)
            end = min(len(text), m.end() + 15)
            out.append({
                "label": key,
                "value": value,
                "unit": unit,
                "source": source,
                "context": text[start:end].replace("\n", " ").strip(),
                # Search from the VALUE's own end, not the whole match's end
                # (m.end()) -- the match can now extend past an error term
                # and unit ("80.0 ± 3.0 mM"), and searching from that far end
                # shifts the "after" window past the intended text and can
                # pick up an unrelated, truncated token further along.
                "qualifier": _nearby_qualifier(text, m.start("value"), m.end("value")),
            })
    return out


def _norm_label(label):
    return label.lower().replace("-", "").replace("_", "")


def _split_by_qualifier(items):
    """Partition a (label, unit) group into product-aware sub-groups.

    An item WITH a qualifier (D-Ser, E. coli, EcMdh, ...) only conflicts
    with items that share that exact qualifier. An item with NO qualifier is
    ambiguous, but joining it into every qualified bucket over-corrects: a
    background statement ("conversion yields below
    50%", no product named) would be compared against several unrelated,
    individually-qualified per-species yields and produce one spurious
    conflict per bucket instead of one merged false positive. An unqualified item is
    only genuinely ambiguous between exactly the buckets that exist; when
    there are 2+ distinct qualified buckets, treat it as its own
    (unqualified-only) group instead -- consistent with how an unqualified
    mention reads in running prose: about "the thing in general", not a
    specific tagged result.

    Concretely: {D-Ser: 62.0, L-Ser: 18.0} -> two singleton groups, no
    conflict (the two-product false positive). {None: 9.1, None: 10.3}
    -> one group, conflict preserved (the case the tool
    exists to catch). {D-Ser: 10.0, None: 15.0} (exactly one qualified
    bucket) -> the None joins it (10.0 vs 15.0 -> still a conflict), since
    with only one named referent an unqualified mention is plausibly the same
    one. {D-Ser: 10.0, EcMdh: 10.1, None: 50.0} (2+ qualified buckets) -> the
    None stays in its own group and is compared only against other
    unqualified mentions.
    """
    qualified = {}
    unqualified = []
    for it in items:
        q = it.get("qualifier")
        if q:
            qualified.setdefault(_norm_label(q), []).append(it)
        else:
            unqualified.append(it)

    if not qualified:
        return [items]
    if not unqualified:
        return list(qualified.values())
    if len(qualified) == 1:
        # Single named referent: an unqualified mention is plausibly the
        # same one, so fold it in (can only ADD a conflict, never hide one).
        (only_bucket,) = qualified.values()
        return [only_bucket + unqualified]
    # 2+ distinct qualified referents: an unqualified mention is ambiguous
    # among several named things, which in practice means it is not
    # specifically about any one of them. Keep it separate.
    groups = list(qualified.values())
    groups.append(unqualified)
    return groups


def detect_conflicts(quantities, rel_tol):
    """Group by (normalized label, unit); flag sub-groups whose values disagree
    by more than rel_tol. Sub-grouping is product/context-aware: see
    _split_by_qualifier."""
    groups = {}
    for q in quantities:
        gkey = (_norm_label(q["label"]), q["unit"])
        groups.setdefault(gkey, []).append(q)

    conflicts = []
    seen_groups = set()
    for (label, unit), items in groups.items():
        for sub in _split_by_qualifier(items):
            vals = [it["value"] for it in sub]
            vmin, vmax = min(vals), max(vals)
            if vmin == 0:
                differ = vmax != 0
            else:
                differ = (vmax - vmin) / abs(vmin) > rel_tol
            distinct = sorted({round(v, 6) for v in vals})
            if differ and len(distinct) > 1:
                dkey = (label, unit, tuple(distinct))
                if dkey in seen_groups:
                    continue  # same distinct-value set reached via >1 qualifier bucket
                seen_groups.add(dkey)
                conflicts.append({
                    "label": label,
                    "unit": unit,
                    "distinct_values": distinct,
                    "occurrences": [
                        {"value": it["value"], "source": it["source"], "context": it["context"]}
                        for it in sub
                    ],
                })
    return conflicts


# --- figure / table traceability ---

# NOTE : an SI figure/table is conventionally numbered with an "S"
# prefix ("Fig. S1", "Table S2"), which these bare-digit patterns do not
# match at all, so every caption and internal cross-reference in S-numbering
# is invisible to this check in both directions. Recognizing the "S" prefix
# was tried and reverted: doing so correctly also makes a genuinely
# S-prefixed cross-document reference ("Table S5" in the main manuscript,
# whose caption lives in the separate SI file) newly visible as "cited
# without caption" -- real citations to the OTHER document, not defects in
# the one being scanned. This tool only ever reads one docx at a time, so it
# has no way to tell "S-prefixed float in a companion document" apart from
# "S-prefixed float this document forgot to caption" without a
# companion-document mechanism. Left as a known limitation rather than
# shipped half-fixed. Do not "fix" this again without also giving
# detect_float_issues a way to know which S-prefixed numbers belong to a
# document it was not handed.
CITE_RE = re.compile(r"\b(Figure|Fig\.?|Table|Scheme)\s*(\d+)", re.IGNORECASE)
CAPTION_RE = re.compile(r"^\s*(Figure|Fig\.?|Table|Scheme)\s*(\d+)\s*[.:—-]", re.IGNORECASE)

# An author-year citation ("Smith et al. (2011)", "Smith and Jones (2020)")
# immediately before "Table NN"/"Figure NN" marks that number as belonging to
# the CITED WORK, not to this document -- a bare "Table 27" with no local
# caption is not an untraceable defect in THIS manuscript, it is someone
# else's table number. Example: "Smith et al.
# (2011), Table 27" / "..., Table 31 method" / "...; Smith et al. (2011),
# Table 33" would all be flagged as [NO CAPTION] without this guard.
# Independent of the S-prefix question above: an SI's own floats carry an
# S prefix, so a bare two-digit number after an author-year citation is
# a genuinely external reference.
_EXTERNAL_CITE_BEFORE_RE = re.compile(
    r"[A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|and\s+[A-Z][A-Za-z\-]+))?"
    r"\s*\(\d{4}[a-z]?\)\s*,\s*$"
)


def _float_kind(word):
    w = word.lower().rstrip(".")
    if w in ("fig", "figure"):
        return "Figure"
    if w == "table":
        return "Table"
    if w == "scheme":
        return "Scheme"
    return word.capitalize()


def _is_caption_like(para):
    """True if ``para`` starts a Figure/Table/Scheme caption.

    Used to exclude caption/legend paragraphs from checks that assume a
    paragraph narrates a single reaction or claim (mass-balance). A caption
    routinely stitches together several sub-panels ("(a) ... (b) ...") each
    describing a different measurement, so numbers within it are not safe to
    combine with each other or with the following paragraph the way ordinary
    prose is.
    """
    return bool(CAPTION_RE.match(para))


def detect_float_issues(paragraphs):
    cited, captioned = set(), set()
    for para in paragraphs:
        cap = CAPTION_RE.match(para)
        if cap:
            captioned.add((_float_kind(cap.group(1)), int(cap.group(2))))
            continue  # a caption line is not also a citation of itself
        for m in CITE_RE.finditer(para):
            # A number immediately preceded by "Author et al. (YEAR), " /
            # "Author (YEAR), " is a citation to a table/figure in the CITED
            # WORK, not an untraceable reference in this document -- see
            # _EXTERNAL_CITE_BEFORE_RE.
            if _EXTERNAL_CITE_BEFORE_RE.search(para[:m.start()]):
                continue
            cited.add((_float_kind(m.group(1)), int(m.group(2))))

    cited_not_captioned = sorted(cited - captioned)
    captioned_not_cited = sorted(captioned - cited)
    return {
        "cited_without_caption": [{"kind": k, "number": n} for k, n in cited_not_captioned],
        "captioned_but_never_cited": [{"kind": k, "number": n} for k, n in captioned_not_cited],
    }


# --- CSV sidecar numbers (figure data) ---

def _col_tokens(col):
    """Split a CSV column header into lowercase word-ish tokens.

    Underscore/hyphen/space are token separators, NOT characters to strip.
    _norm_label() strips them so it can match "E-factor" against "Efactor",
    but doing the same to a whole column name collapses word boundaries:
    "o2_to_fdho_mM" normalizes to "o2tofdhomm", which CONTAINS the substring
    "tof" -- so a sweep column about O2 delivered to formate dehydrogenase
    was silently read as a TOF (turnover frequency) value. Likewise
    "o2_to_nox_and_other_mM" contains "ton". Token-matching a key against
    whole tokens (not a raw substring of the mashed-together name) avoids
    this class of collision entirely.
    """
    return [t for t in re.split(r"[^A-Za-z0-9]+", col.lower()) if t]


def _col_matches_key(col, key):
    """True if CSV column ``col`` is naming quantity ``key``.

    A key matches only when it equals a whole token of the column name, or
    (for multi-char keys) is itself a normalized token match -- never a bare
    substring of the mashed-together name (see _col_tokens).
    """
    key_norm = _norm_label(key)
    for tok in _col_tokens(col):
        if _norm_label(tok) == key_norm:
            return True
    return False


def csv_quantities(csv_paths):
    """Read quantity-like columns out of figure/sweep CSVs.

    These are a TRACEABILITY source, not manuscript claims: a sweep file such
    as param_sweep.csv legitimately holds hundreds of titer/yield values, one
    per grid point, because it *is* the parameter sweep -- not a restatement
    of one number the manuscript reports. Treating each row as a competing
    "claim" and running it through the same conflict grouping as body text
    produced a single [CONFLICT] listing 200+ distinct sweep values as if
    they contradicted each other.
    So this function tags every value with source="csv:<file>" and callers
    must NOT feed it into detect_conflicts()/_find_quantities-style grouping
    the way body/table text is. It exists so a *traceability* check (does a
    manuscript number appear somewhere in the underlying data) has something
    to search -- see csv_errors handling in main() for where these are used.
    """
    out = []
    for path in csv_paths:
        try:
            with open(path, newline="", encoding="utf-8-sig") as fh:
                reader = csv.reader(fh)
                rows = list(reader)
        except Exception as e:
            out.append({"_error": f"{path}: {e}"})
            continue
        if not rows:
            continue
        header = [h.strip() for h in rows[0]]
        base = os.path.basename(path)
        for ci, col in enumerate(header):
            key = next((k for k in QUANTITY_KEYS if _col_matches_key(col, k)), None)
            if not key:
                continue
            for r in rows[1:]:
                if ci < len(r):
                    try:
                        val = float(r[ci])
                    except (ValueError, IndexError):
                        continue
                    out.append({
                        "label": key, "value": val, "unit": "",
                        "source": f"csv:{base}", "context": f"{col}={val}",
                    })
    return out


def detect_untraceable_manuscript_numbers(body_quantities, csv_q, rel_tol):
    """Traceability check, in the RIGHT direction (see csv_quantities docstring).

    For each manuscript number carrying a quantity key that also appears as a
    CSV column, ask "does the underlying data anywhere support this number"
    -- not "do all CSV rows agree with each other". A manuscript value with no
    close match in ANY same-label CSV file is reported as informational
    (severity 'info'); it is not proof of an error (the CSV may be a sweep
    covering a different axis than the one reported, or the number may come
    from a table/xlsx this tool was not pointed at), so it never counts
    towards the hard FAIL exit code the way a CONFLICT does.

    CSV values are compared without unit (csv_quantities does not know units;
    a sweep column name like "titer_mM" already fixes it structurally), so
    the tolerance is applied to the value only.
    """
    if not csv_q:
        return []
    by_label = {}
    for q in csv_q:
        by_label.setdefault(_norm_label(q["label"]), []).append(q["value"])

    notes = []
    seen = set()
    for q in body_quantities:
        label = _norm_label(q["label"])
        pool = by_label.get(label)
        if not pool:
            continue
        val = q["value"]
        dedup = (label, round(val, 6))
        if dedup in seen:
            continue
        seen.add(dedup)
        denom = max(abs(val), 1e-12)
        if any(abs(val - p) / denom <= rel_tol for p in pool):
            continue
        notes.append({
            "type": "UNTRACEABLE_TO_CSV",
            "severity": "info",
            "label": q["label"],
            "unit": q["unit"],
            "value": val,
            "context": q["context"],
        })
    return notes


def _expand_csv_args(args):
    paths = []
    for a in args or []:
        if os.path.isdir(a):
            paths.extend(glob.glob(os.path.join(a, "**", "*.csv"), recursive=True))
        else:
            paths.extend(glob.glob(a))
    return sorted(set(paths))


# ---------------------------------------------------------------------------
# Section / abstract detection
# ---------------------------------------------------------------------------

# Headers that signal transition to body (away from abstract)
_ABSTRACT_HEADER_RE = re.compile(
    r"^\s*(abstract|summary)\s*$", re.IGNORECASE
)
_BODY_HEADER_RE = re.compile(
    r"^\s*(introduction|background|results?|methods?|materials?|discussion|"
    r"conclusions?|acknowledgements?|references?)\s*$",
    re.IGNORECASE,
)
_CONCLUSION_HEADER_RE = re.compile(
    r"^\s*(conclusions?|concluding\s+remarks?)\s*$", re.IGNORECASE
)


def classify_paragraphs(paragraphs):
    """Return list of (section_label, para_text).

    section_label is one of: 'abstract', 'body', 'conclusion'.
    Heuristic: first 3 paragraphs are treated as abstract unless an explicit
    'Abstract' header is present.  Body starts when a non-abstract header is
    found or after para index 3.
    """
    result = []
    in_abstract = False
    in_conclusion = False
    found_abstract_header = False
    found_body_header = False

    # First pass: detect explicit abstract header
    for para in paragraphs[:6]:
        if _ABSTRACT_HEADER_RE.match(para.strip()):
            found_abstract_header = True
            break

    for idx, para in enumerate(paragraphs):
        stripped = para.strip()

        if _ABSTRACT_HEADER_RE.match(stripped):
            in_abstract = True
            in_conclusion = False
            found_abstract_header = True
            result.append(("abstract", para))
            continue

        if _BODY_HEADER_RE.match(stripped):
            if _CONCLUSION_HEADER_RE.match(stripped):
                in_abstract = False
                in_conclusion = True
                result.append(("conclusion", para))
            else:
                in_abstract = False
                in_conclusion = False
                found_body_header = True
                result.append(("body", para))
            continue

        if in_abstract:
            result.append(("abstract", para))
        elif in_conclusion:
            result.append(("conclusion", para))
        elif not found_abstract_header and not found_body_header and idx < 3:
            # heuristic: treat early paragraphs as abstract
            result.append(("abstract", para))
        else:
            result.append(("body", para))

    return result


# ---------------------------------------------------------------------------
# (3) Abstract-vs-body conflict detection
# ---------------------------------------------------------------------------

def detect_abstract_body_conflicts(paragraphs, rel_tol):
    """Detect numeric conflicts between abstract and body/conclusion sections.

    Returns list of conflict dicts with source annotated as 'abstract'/'body'/'conclusion'.
    """
    classified = classify_paragraphs(paragraphs)

    quantities_by_section = {}  # section -> list of quantity dicts
    for section, para in classified:
        qs = _find_quantities(para, source=section)
        quantities_by_section.setdefault(section, []).extend(qs)

    # Merge all quantities, tagging source field with section label
    all_q = []
    for section, qs in quantities_by_section.items():
        for q in qs:
            q_copy = dict(q)
            q_copy["source"] = section
            all_q.append(q_copy)

    if not all_q:
        return []

    # Group by (normalized label, unit)
    groups = {}
    for q in all_q:
        gkey = (_norm_label(q["label"]), q["unit"])
        groups.setdefault(gkey, []).append(q)

    conflicts = []
    seen_groups = set()
    for (label, unit), items in groups.items():
        for sub in _split_by_qualifier(items):
            # Only flag if both abstract and (body or conclusion) are present
            # WITHIN this qualifier-consistent sub-group (see detect_conflicts'
            # _split_by_qualifier for why: "D-Ser 62.0% (abstract)" must not
            # conflict with "L-Ser 18.0% (body)" just because both are
            # selectivity percentages).
            sources = {it["source"] for it in sub}
            if "abstract" not in sources:
                continue
            if not (sources & {"body", "conclusion"}):
                continue

            vals = [it["value"] for it in sub]
            vmin, vmax = min(vals), max(vals)
            if vmin == 0:
                differ = vmax != 0
            else:
                differ = (vmax - vmin) / abs(vmin) > rel_tol

            distinct = sorted({round(v, 6) for v in vals})
            if differ and len(distinct) > 1:
                dkey = (label, unit, tuple(distinct))
                if dkey in seen_groups:
                    continue
                seen_groups.add(dkey)
                conflicts.append({
                    "label": label,
                    "unit": unit,
                    "type": "ABSTRACT_BODY_CONFLICT",
                    "distinct_values": distinct,
                    "occurrences": [
                        {
                            "value": it["value"],
                            "source": it["source"],
                            "context": it["context"],
                        }
                        for it in sub
                    ],
                })
    return conflicts


# ---------------------------------------------------------------------------
# (1) Mass-balance check
# ---------------------------------------------------------------------------

_NUM_PAT = r"[-+]?\d+(?:\.\d+)?"

# Substrate names that flag an "N mM <substrate>" amount as a candidate concentration.
_SUBSTRATE_ALT = (
    r"glucose|Glc|fructose|sucrose|lactose|maltose|substrate|"
    r"gluconate|mannose|galactose|sorbitol|mannitol"
)
_SUBSTRATE_RE = re.compile(r"\b(?:" + _SUBSTRATE_ALT + r")\b", re.IGNORECASE)

# Reagents / cofactors whose concentrations must never be mass-balanced against
# substrate consumption (they are supplied/regenerated, not a substrate charge).
_REAGENT_ALT = (
    r"ATP|ADP|AMP|PEP|NAD\+?|NADH|NADP\+?|NADPH|"
    r"phosphate|Pi|Mg2?\+?|MgCl2|buffer|enzyme"
)
_REAGENT_RE = re.compile(r"\b(?:" + _REAGENT_ALT + r")\b", re.IGNORECASE)


def _canon_species(token):
    """Normalize a substrate token to a canonical key (e.g. 'Glc'/'glucose' -> 'glucose')."""
    if not token:
        return None
    t = token.lower()
    if t in ("glc", "glucose"):
        return "glucose"
    return t


def _adjacent_token(text, end, width=12):
    """Return the first word-like token immediately after position ``end``
    (skipping spaces/punctuation), or '' if none within ``width`` chars."""
    seg = text[end:end + width]
    am = re.match(r"[\s,;:()/-]*([A-Za-z][A-Za-z0-9+]*)", seg)
    return am.group(1) if am else ""


def _nearby_species(text, start, end, radius=40):
    """Return the canonical substrate species attached to the number at
    [start,end).

    The token *immediately* following the number-unit wins (e.g. "0.5 mM ATP"
    -> ATP -> reagent -> None; "10 mM Glc" -> glucose).  If that adjacent token
    is a known reagent/cofactor, the number is NOT a substrate and we return
    None so it is excluded from the substrate mass balance.  Only if no token is
    immediately adjacent do we fall back to the nearest substrate name within
    ``radius``."""
    adj = _adjacent_token(text, end)
    if adj:
        if _REAGENT_RE.fullmatch(adj):
            return None  # reagent/cofactor amount, not a substrate charge
        if _SUBSTRATE_RE.fullmatch(adj):
            return _canon_species(adj)
    # No decisive adjacent token — search the surrounding window, but bail out if
    # a reagent name sits closer to the number than any substrate name.
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    window = text[lo:hi]
    num_center = (start + end) / 2 - lo
    best_sub, best_sub_d = None, None
    for sm in _SUBSTRATE_RE.finditer(window):
        d = abs(((sm.start() + sm.end()) / 2) - num_center)
        if best_sub_d is None or d < best_sub_d:
            best_sub_d, best_sub = d, sm.group(0)
    best_reag_d = None
    for rm in _REAGENT_RE.finditer(window):
        d = abs(((rm.start() + rm.end()) / 2) - num_center)
        if best_reag_d is None or d < best_reag_d:
            best_reag_d = d
    if best_sub is None:
        return None
    if best_reag_d is not None and best_reag_d < best_sub_d:
        return None  # a reagent name is closer than the substrate name
    return _canon_species(best_sub)

# Comparison / threshold phrasing that means a number is a *range bound*, not an
# initial charge.  "7.5 mM or above", "≥ 7.5 mM", "up to 10 mM", "range of 2.5-10 mM".
# If any of these immediately precede the number (look-behind window) we must NOT
# treat it as an initial concentration.
_THRESHOLD_BEFORE_RE = re.compile(
    r"(?:>=|=>|≥|≤|<=|over|above|below|up\s+to|range\s+of|"
    r"between|approximately|approx\.?|about|~)\s*$",
    re.IGNORECASE,
)
# Comparison / threshold phrasing that *follows* the number-unit:
# "7.5 mM or above", "10 mM or higher".
_THRESHOLD_AFTER_RE = re.compile(
    r"^\s*(?:or\s+(?:above|higher|greater|more)|and\s+above|or\s+below)",
    re.IGNORECASE,
)
# Consumption verbs following an "N mM <substrate>" mean it is a *consumed* amount,
# not an initial charge ("7.5 mM Glc was consumed", "9.7 mM Glc consumption").
_CONSUME_AFTER_RE = re.compile(
    r"^\s*(?:was\s+|were\s+|is\s+|of\s+)?"
    r"(?:consum\w*|utiliz\w*|deplet\w*|convert\w*|remain\w*|left)",
    re.IGNORECASE,
)

# Pattern for initial concentration: explicit "initial/starting ... N mM" or
# "supplied/charged/added/containing ... N mM" or "with N mM <substrate>".
_INITIAL_RE = re.compile(
    r"(?:initial(?:ly)?|start(?:ing)?|supplied?|charged?|"
    r"loaded?|containing|provided?|with)"
    r"[\w\s,()-]{0,40}?"
    r"(?P<value>" + _NUM_PAT + r")\s*(?P<unit>mM|M|g/L|mg/L)\b",
    re.IGNORECASE,
)

# Alternative: "N mM <substrate>".  We capture the position so the extractor can
# look at the surrounding text and reject threshold / consumption contexts.
_INITIAL_SUBST_RE = re.compile(
    r"\b(?P<value>" + _NUM_PAT + r")\s*(?P<unit>mM|M|g/L|mg/L)\s+"
    r"(?:of\s+)?(?:" + _SUBSTRATE_ALT + r")\b",
    re.IGNORECASE,
)

# Pattern for consumption: "consumed/consumption N mM" or "N mM consumed" or
# "reached N mM".  Also handles a chained tail "... N mM and M mM" where the
# consumption keyword introduces a list of values (e.g.
# "Glc consumption was 9.0 mM and 11.2 mM").
_CONSUMED_RE = re.compile(
    r"(?:consumed?|consumption(?:\s+of)?|utilized?|depleted?|reached?|reaching)"
    r"[\w\s,]*?"
    r"(?P<value>" + _NUM_PAT + r")\s*(?P<unit>mM|M|g/L|mg/L)\b"
    r"|"
    r"\b(?P<value2>" + _NUM_PAT + r")\s*(?P<unit2>mM|M|g/L|mg/L)\s+"
    r"(?:was\s+)?(?:consumed?|utilized?|depleted?)\b",
    re.IGNORECASE,
)

# Tail of a chained consumption list: ", and 11.2 mM", "and 11.2 mM" following a
# first consumption value within the same unit.
_CONSUMED_CHAIN_RE = re.compile(
    r"(?:,?\s*and\s+|,\s*)(?P<value>" + _NUM_PAT + r")\s*(?P<unit>mM|M|g/L|mg/L)\b",
    re.IGNORECASE,
)


def detect_mass_balance_violations(paragraphs):
    """Check mass-balance: consumption should not exceed initial amount.

    Operates within each paragraph and also over a sliding window of 3
    consecutive paragraphs (nearby context).  Figure/Scheme/Table CAPTION
    paragraphs are excluded from every window (see _is_caption_like below):
    a caption legend narrates several sub-panels ("(a) ... reaching a maximum
    of 60 mM ... (b) ...") that are not one reaction, so a number harvested
    from one panel gets mass-balanced against an unrelated number in the next
    paragraph's actual reaction description. Example: a figure caption
    ("reaching a maximum of 60 mM") combined
    with the following paragraph's "Step 1 consumed 50 mM glucose" produces a
    false MASS_BALANCE (initial=50, consumed=60) between a product titer in
    one panel and an unrelated substrate charge in prose two sentences later.
    Returns list of violation dicts.
    """
    violations = []
    caption_like = [_is_caption_like(p) for p in paragraphs]

    def _extract_initial(text):
        """Return list of (value, unit, species) from initial-concentration patterns.

        ``species`` is the canonical substrate name found next to the number
        (None for reagents/cofactors such as ATP/NADH).  The bare
        "N mM <substrate>" form is rejected when the surrounding text marks the
        number as a *range bound* ("7.5 mM or above", "up to 10 mM") or as a
        *consumed* amount ("7.5 mM Glc was consumed") rather than an initial charge.
        """
        hits = []
        for m in _INITIAL_RE.finditer(text):
            try:
                sp = _nearby_species(text, m.start("value"), m.end("unit"))
                hits.append((float(m.group("value")), m.group("unit").lower(), sp))
            except (ValueError, TypeError):
                pass
        for m in _INITIAL_SUBST_RE.finditer(text):
            try:
                before = text[max(0, m.start() - 16):m.start()]
                after = text[m.end():m.end() + 24]
                if _THRESHOLD_BEFORE_RE.search(before):
                    continue
                if _THRESHOLD_AFTER_RE.match(after):
                    continue
                if _CONSUME_AFTER_RE.match(after):
                    continue
                sp = _nearby_species(text, m.start("value"), m.end())
                hits.append((float(m.group("value")), m.group("unit").lower(), sp))
            except (ValueError, TypeError):
                pass
        return hits

    def _extract_consumed(text):
        """Return list of (value, unit, species) from consumption patterns,
        including chained values introduced by a single consumption keyword
        (e.g. "consumption was 9.0 mM and 11.2 mM")."""
        hits = []
        for m in _CONSUMED_RE.finditer(text):
            try:
                if m.group("value"):
                    base_val = float(m.group("value"))
                    base_unit = m.group("unit").lower()
                    sp = _nearby_species(text, m.start("value"), m.end("unit"))
                    hits.append((base_val, base_unit, sp))
                    # look for a chained "... and M mM" right after the first value
                    tail = text[m.end():m.end() + 30]
                    cm = _CONSUMED_CHAIN_RE.match(tail)
                    if cm and cm.group("unit").lower() == base_unit:
                        # chained value inherits the species of the keyword phrase
                        hits.append((float(cm.group("value")),
                                     cm.group("unit").lower(), sp))
                elif m.group("value2"):
                    sp = _nearby_species(text, m.start("value2"), m.end("unit2"))
                    hits.append((float(m.group("value2")),
                                 m.group("unit2").lower(), sp))
            except (ValueError, TypeError):
                pass
        return hits

    def _species_compatible(init_sp, cons_sp):
        """A violation is only meaningful when the consumed substrate matches the
        initial charge.  Require both sides to name the *same* substrate species.
        A None on either side (un-named number) is treated as incompatible to
        avoid balancing reagent concentrations (ATP/NADH) against substrate
        consumption."""
        if init_sp is None or cons_sp is None:
            return False
        # "substrate" is a generic stand-in matching any specific substrate.
        if init_sp == "substrate" or cons_sp == "substrate":
            return True
        return init_sp == cons_sp

    def _check_window(text, para_range_str):
        initials = _extract_initial(text)
        consumed = _extract_consumed(text)
        if not initials or not consumed:
            return
        for init_val, init_unit, init_sp in initials:
            for cons_val, cons_unit, cons_sp in consumed:
                if init_unit != cons_unit:
                    continue
                if not _species_compatible(init_sp, cons_sp):
                    continue
                if cons_val > init_val * (1 + 1e-9):  # tiny float tolerance
                    violations.append({
                        "type": "MASS_BALANCE",
                        "species": init_sp,
                        "initial_value": init_val,
                        "consumed_value": cons_val,
                        "unit": init_unit,
                        "location": para_range_str,
                        "context": text[:200].replace("\n", " "),
                    })

    # Per-paragraph check (captions excluded: see _is_caption_like docstring)
    for i, para in enumerate(paragraphs):
        if caption_like[i]:
            continue
        _check_window(para, f"para_{i}")

    # Sliding window of 2 consecutive paragraphs
    for i in range(len(paragraphs) - 1):
        if any(caption_like[i:i+2]):
            continue
        window_text = " ".join(paragraphs[i:i+2])
        _check_window(window_text, f"para_{i}-{i+1}")

    # Sliding window of 3 consecutive paragraphs
    for i in range(len(paragraphs) - 2):
        if any(caption_like[i:i+3]):
            continue
        window_text = " ".join(paragraphs[i:i+3])
        _check_window(window_text, f"para_{i}-{i+2}")

    # De-duplicate by (initial_value, consumed_value, unit)
    seen = set()
    unique = []
    for v in violations:
        key = (v["initial_value"], v["consumed_value"], v["unit"])
        if key not in seen:
            seen.add(key)
            unique.append(v)
    return unique


# ---------------------------------------------------------------------------
# (2) Percent-vs-absolute mismatch check
# ---------------------------------------------------------------------------

# Pattern: "P% of N unit" or "P % of N unit"
_PCT_OF_ABS_RE = re.compile(
    r"(?P<pct>" + _NUM_PAT + r")\s*%\s+of\s+"
    r"(?P<base>" + _NUM_PAT + r")\s*(?P<unit>mM|M|g/L|mg/L|%|g/g|mol/mol)?",
    re.IGNORECASE,
)

# Pattern: standalone absolute value "N unit" (for cross-checking)
_ABS_VALUE_RE = re.compile(
    r"\b(?P<value>" + _NUM_PAT + r")\s*(?P<unit>mM|M|g/L|mg/L)\b",
    re.IGNORECASE,
)

# A bare numeric data-cell paragraph (figure/table data rows extracted from a
# .docx come through as standalone short strings like "1.7 ± 0.1" or "1.7").
_DATA_CELL_RE = re.compile(
    r"^\s*(?P<value>" + _NUM_PAT + r")\s*(?:[±+]\s*" + _NUM_PAT + r")?\s*"
    r"(?P<unit>mM|M|g/L|mg/L)?\s*$",
    re.IGNORECASE,
)

# Material keywords shared between a "P% of A" claim and the cross-checked value.
_MATERIAL_KEYS = [
    "glucose", "glc", "fructose", "sucrose", "lactose", "maltose",
    "g6p", "f6p", "gluconate", "mannose", "galactose",
    "substrate", "product",
]
# Generic material tokens that match any specific material.
_MATERIAL_GENERIC = {"substrate", "product"}
# Role keywords: a value is comparable to an implied "consumed/converted" amount
# only if its context shares the consumed/remaining/produced family.
_ROLE_RE = re.compile(
    r"\b(?:consum\w*|convert\w*|utiliz\w*|deplet\w*|remain\w*|left|"
    r"produc\w*|yield\w*|formed|generated)\b",
    re.IGNORECASE,
)
# Float-citation pattern inside a sentence ("Fig. 3", "Table 3").
_FLOAT_CITE_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Scheme)\s*(\d+)", re.IGNORECASE)


def _materials_in(text):
    """Return the set of canonical material tokens mentioned in ``text``."""
    found = set()
    low = text.lower()
    for k in _MATERIAL_KEYS:
        if re.search(r"\b" + re.escape(k) + r"\b", low):
            found.add(_canon_species(k) or k)
    return found


def _materials_compatible(a, b):
    """Two material sets share context if they intersect, or either contains a
    generic token (substrate/product)."""
    if not a or not b:
        return False
    if a & b:
        return True
    if (a & _MATERIAL_GENERIC) or (b & _MATERIAL_GENERIC):
        return True
    return False


def detect_pct_abs_mismatch(paragraphs, rel_tol):
    """Detect "P% of A <unit>" claims and cross-check the implied absolute value
    (P/100*A) against *contextually related* absolute values only.

    A candidate comparison value qualifies when ALL hold:
      (a) it lies in the same paragraph, within +/-1 paragraph, or inside a
          figure/table data block cited by the claim's paragraph;
      (b) it shares a material keyword (glucose/Glc, product, ...) with the claim;
      (c) it shares a role keyword (consumed/remaining/produced/...) — for
          figure/table data the role is inherited from the block header.

    When a claim has no qualifying candidate it is reported as an INFO-level
    "implied-only" note rather than a hard MISMATCH, so unrelated numbers
    elsewhere in the manuscript are never flagged.

    Returns list of dicts; hard mismatches carry severity 'hard', the rest 'info'.
    """
    # --- Index figure/table data blocks -----------------------------------
    # A block starts at a "Figure N." / "Table N." caption paragraph and runs
    # through the following short data-cell paragraphs.  We record, per float
    # number, the material set + role implied by the caption/header text and the
    # list of (value, unit, para_idx) data cells inside it.
    blocks = {}  # (kind_number) -> {"materials": set, "role": bool, "cells": [...], "start": i}

    n = len(paragraphs)
    i = 0
    while i < n:
        cap = CAPTION_RE.match(paragraphs[i])
        if not cap:
            i += 1
            continue
        kind = _float_kind(cap.group(1))
        num = int(cap.group(2))
        header_text = paragraphs[i]
        cells = []
        j = i + 1
        max_span = 80          # cap block length to avoid runaway over narrative
        pre_data_prose = 0     # short legend lines tolerated before data starts
        # absorb following caption-legend / axis-label / data-cell paragraphs.
        # We tolerate a couple of short prose legend lines (e.g. "All data
        # represent the mean +/- SD ...") so the data rows that follow them are
        # still captured; a long narrative paragraph ends the block.
        while j < n and (j - i) <= max_span:
            pj = paragraphs[j]
            if CAPTION_RE.match(pj):
                break
            cell = _DATA_CELL_RE.match(pj)
            if cell:
                try:
                    cu = (cell.group("unit") or "").strip().lower()
                    cells.append((float(cell.group("value")), cu, j))
                except (ValueError, TypeError):
                    pass
                header_text += " " + pj
                j += 1
                continue
            # short axis titles / legend lines (<= 80 chars).
            if len(pj) <= 80:
                # before data starts, tolerate only a few legend lines so an
                # empty (no-table) caption does not swallow following prose.
                if not cells:
                    pre_data_prose += 1
                    if pre_data_prose > 4:
                        break
                header_text += " " + pj
                j += 1
                continue
            # a long narrative paragraph ends the block.
            break
        blocks[(kind, num)] = {
            "materials": _materials_in(header_text),
            "role": bool(_ROLE_RE.search(header_text)),
            "cells": cells,
            "start": i,
        }
        i = j if j > i else i + 1

    # --- Collect "P% of A" claims (paragraph-aware) ------------------------
    claims = []
    for pi, para in enumerate(paragraphs):
        for m in _PCT_OF_ABS_RE.finditer(para):
            try:
                pct = float(m.group("pct"))
                base = float(m.group("base"))
                unit = (m.group("unit") or "").strip().lower()
                if not unit:
                    continue
                implied = pct / 100.0 * base
                cstart = max(0, m.start() - 40)
                cend = min(len(para), m.end() + 40)
                ctx = para[cstart:cend].replace("\n", " ").strip()
                cited = set()
                for fm in _FLOAT_CITE_RE.finditer(para):
                    w = fm.group(0).lower()
                    kind = "Figure" if w.startswith(("fig",)) else (
                        "Table" if w.startswith("table") else "Scheme")
                    cited.add((kind, int(fm.group(1))))
                claims.append({
                    "para_idx": pi,
                    "pct": pct, "base": base, "implied": implied, "unit": unit,
                    "materials": _materials_in(para),
                    "role": bool(_ROLE_RE.search(para)),
                    "cited": cited,
                    "context": ctx,
                })
            except (ValueError, TypeError):
                pass

    if not claims:
        return []

    # --- Collect candidate absolute values with paragraph + context tags ----
    # Each candidate: (value, unit, para_idx, materials_set, role_bool)
    inline_abs = []
    for pi, para in enumerate(paragraphs):
        mats = _materials_in(para)
        role = bool(_ROLE_RE.search(para))
        for m in _ABS_VALUE_RE.finditer(para):
            try:
                val = float(m.group("value"))
                unit = m.group("unit").strip().lower()
                inline_abs.append((val, unit, pi, mats, role))
            except (ValueError, TypeError):
                pass

    results = []
    for cl in claims:
        unit = cl["unit"]
        implied_v = cl["implied"]
        candidates = []  # (value, where, materials, role)

        # (a1) inline values within +/-1 paragraph sharing the material context.
        # A role keyword (consumed/produced/converted/...) on *either* the claim
        # or the candidate side is required so we compare amounts of the same
        # reaction quantity, not an unrelated concentration that merely shares a
        # unit.
        for val, vunit, pi, mats, role in inline_abs:
            if vunit != unit:
                continue
            if abs(pi - cl["para_idx"]) > 1:
                continue
            if abs(val - cl["base"]) < 1e-9:
                continue  # the base value itself
            if not _materials_compatible(cl["materials"], mats):
                continue
            if not (cl["role"] or role):
                continue
            candidates.append((val, f"para_{pi}", mats, role))

        # (a2) figure/table data cells cited by the claim, sharing material+role
        for key in cl["cited"]:
            blk = blocks.get(key)
            if not blk:
                continue
            if not _materials_compatible(cl["materials"], blk["materials"]):
                continue
            if not (cl["role"] or blk["role"]):
                continue
            # within a cited block, compare against the data cell closest to the
            # implied value (the relevant time-point), not every cell.
            cell_vals = [(v, u, j) for (v, u, j) in blk["cells"]
                         if (u == unit or u == "")]
            if not cell_vals:
                continue
            # pick the cell value nearest the implied value (the matching point)
            best = min(cell_vals, key=lambda t: abs(t[0] - implied_v))
            candidates.append((best[0], f"{key[0]} {key[1]}", blk["materials"],
                               blk["role"]))

        # Evaluate candidates
        flagged_hard = False
        seen_vals = set()
        for val, where, mats, role in candidates:
            if val in seen_vals:
                continue
            seen_vals.add(val)
            if implied_v == 0 and val == 0:
                continue
            denom = max(abs(implied_v), abs(val), 1e-12)
            rel = abs(implied_v - val) / denom
            if rel > rel_tol:
                results.append({
                    "type": "PCT_ABS_MISMATCH",
                    "severity": "hard",
                    "expression": f"{cl['pct']}% of {cl['base']} {unit}",
                    "implied_value": round(implied_v, 6),
                    "found_absolute": val,
                    "found_in": where,
                    "unit": unit,
                    "rel_diff": round(rel, 4),
                    "context": cl["context"],
                })
                flagged_hard = True

        # No qualifying candidate at all -> INFO (implied-only note)
        if not candidates and not flagged_hard:
            results.append({
                "type": "PCT_ABS_MISMATCH",
                "severity": "info",
                "expression": f"{cl['pct']}% of {cl['base']} {unit}",
                "implied_value": round(implied_v, 6),
                "found_absolute": None,
                "found_in": None,
                "unit": unit,
                "rel_diff": None,
                "context": cl["context"],
                "note": "implied value reported; no contextually matching "
                        "absolute value found nearby",
            })

    # De-duplicate
    seen = set()
    unique = []
    for m in results:
        key = (m["expression"], m["found_absolute"], m["severity"])
        if key not in seen:
            seen.add(key)
            unique.append(m)
    return unique


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

def _test_quantity_false_positives():
    """The three false-positive shapes of the quantity pattern.

    Each was a reported CONFLICT that no human would have called an error.
    Both directions are asserted: the artifact must NOT be extracted, and the
    genuine value in the very same sentence must still be.
    """
    results = []

    def want(label, text, absent, present):
        got = {(q["label"].lower(), q["value"]) for q in _find_quantities(text, "t")}
        ok_absent = (label.lower(), absent) not in got
        ok_present = present is None or (label.lower(), present) in got
        results.append((
            "%s: %r not read as %s" % (label, text[:44], absent),
            ok_absent and ok_present,
            "extracted=%s" % sorted(got),
        ))

    # equation label
    want("sEF", "we evaluated sEF (Equation 4a and b) alongside the mass metrics",
         4.0, None)
    # temperature
    want("titer", "L-Lac titers at 20 °C (25.0 mM) and 25 °C were compared",
         20.0, None)
    # ratio
    want("titer", "raised the L-Lac titer 2.0-fold (from 30.0 to 60.0 mM)",
         2.0, None)
    # and the guards must not swallow a real value
    want("titer", "the titer was 10.3 g/L at harvest", 999.0, 10.3)
    want("sEF", "the cascade reaches a sEF of 3.00 g/g", 999.0, 3.00)
    return results


def _run_self_test():
    """Run built-in test cases. Prints results and returns True if all pass."""
    import tempfile
    import struct

    print("=" * 60)
    print("numeric_consistency_check.py  --self-test")
    print("=" * 60)

    failures = []

    # ------------------------------------------------------------------
    # Helper: build a minimal valid .docx from paragraph strings
    # ------------------------------------------------------------------
    def _make_docx(paragraphs):
        """Return bytes of a minimal .docx containing the given paragraphs."""
        def _para_xml(text):
            # Escape XML special chars
            text = (text.replace("&", "&amp;").replace("<", "&lt;")
                        .replace(">", "&gt;").replace('"', "&quot;"))
            return (
                '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:r><w:t xml:space="preserve">' + text + "</w:t></w:r></w:p>"
            )

        body_xml = "".join(_para_xml(p) for p in paragraphs)
        doc_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body>" + body_xml + "</w:body></w:document>"
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("word/document.xml", doc_xml.encode("utf-8"))
            z.writestr("[Content_Types].xml",
                       '<?xml version="1.0" encoding="UTF-8"?>'
                       '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                       '<Default Extension="xml" ContentType="application/xml"/>'
                       '<Override PartName="/word/document.xml"'
                       ' ContentType="application/vnd.openxmlformats-officedocument'
                       '.wordprocessingml.document.main+xml"/>'
                       "</Types>")
            z.writestr("_rels/.rels",
                       '<?xml version="1.0" encoding="UTF-8"?>'
                       '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
                       'officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                       "</Relationships>")
        return buf.getvalue()

    ran = []  # names of checks actually executed (for an honest total)

    def check(name, condition, detail=""):
        ran.append(name)
        if condition:
            print(f"  PASS  {name}")
        else:
            print(f"  FAIL  {name}" + (f"  [{detail}]" if detail else ""))
            failures.append(name)

    REL_TOL = 0.02

    # ==================================================================
    # Group A: Mass-balance (MASS_BALANCE)
    # ==================================================================
    print("\n-- A: MASS_BALANCE --")

    # A1: violation — consumed > initial
    paras_a1 = [
        "The initial glucose concentration was 10 mM.",
        "After 24 h, the substrate consumption reached 11.2 mM.",
    ]
    viols_a1 = detect_mass_balance_violations(paras_a1)
    check("A1_violation_detected", len(viols_a1) > 0,
          f"got {len(viols_a1)} violations")

    # A2: no violation — consumed <= initial
    paras_a2 = [
        "The initial glucose concentration was 10 mM.",
        "After 24 h, the consumption was 8.5 mM.",
    ]
    viols_a2 = detect_mass_balance_violations(paras_a2)
    check("A2_no_violation", len(viols_a2) == 0,
          f"got {len(viols_a2)} violations")

    # A3: single-paragraph violation
    paras_a3 = [
        "Starting from an initial 5 mM substrate, the amount consumed was 6 mM.",
    ]
    viols_a3 = detect_mass_balance_violations(paras_a3)
    check("A3_single_para_violation", len(viols_a3) > 0,
          f"got {len(viols_a3)} violations")

    # A4: different units — should NOT flag
    paras_a4 = [
        "Initial concentration 2 mM substrate.",
        "Consumption was 3 g/L product.",
    ]
    viols_a4 = detect_mass_balance_violations(paras_a4)
    check("A4_different_units_no_flag", len(viols_a4) == 0,
          f"got {len(viols_a4)} violations")

    # ==================================================================
    # Group B: Percent-vs-absolute mismatch (PCT_ABS_MISMATCH)
    # ==================================================================
    print("\n-- B: PCT_ABS_MISMATCH --")

    # B1: mismatch detected — 38.4% of 5 mM → 1.92, but 1.7 mM elsewhere
    paras_b1 = [
        "The product yield was 38.4% of 5 mM substrate added.",
        "We observed a product titer of 1.7 mM in the assay.",
    ]
    mismatches_b1 = detect_pct_abs_mismatch(paras_b1, REL_TOL)
    check("B1_mismatch_detected", len(mismatches_b1) > 0,
          f"got {len(mismatches_b1)} mismatches")

    # B2: consistent — 40% of 5 mM = 2.0 mM, and 2.0 mM found elsewhere
    paras_b2 = [
        "The yield was 40% of 5 mM substrate.",
        "The product concentration was 2.0 mM.",
    ]
    mismatches_b2 = detect_pct_abs_mismatch(paras_b2, REL_TOL)
    check("B2_consistent_no_flag", len(mismatches_b2) == 0,
          f"got {len(mismatches_b2)} mismatches")

    # B3: another mismatch case — 50% of 10 mM = 5 mM, but 7 mM found
    paras_b3 = [
        "Conversion was 50% of 10 mM initial substrate.",
        "Final product was 7 mM.",
    ]
    mismatches_b3 = detect_pct_abs_mismatch(paras_b3, REL_TOL)
    check("B3_mismatch_5_vs_7", len(mismatches_b3) > 0,
          f"got {len(mismatches_b3)} mismatches")

    # ==================================================================
    # Group C: Abstract-vs-body conflict (ABSTRACT_BODY_CONFLICT)
    # ==================================================================
    print("\n-- C: ABSTRACT_BODY_CONFLICT --")

    # C1: conflict detected — titer 10.3 in abstract vs 9.1 in body
    paras_c1 = [
        "Abstract",
        "We report a titer of 10.3 g/L using the optimized cascade.",
        "Introduction",
        "The process was carried out at 30 C.",
        "Results",
        "The measured titer was 9.1 g/L under the same conditions.",
    ]
    conflicts_c1 = detect_abstract_body_conflicts(paras_c1, REL_TOL)
    check("C1_abstract_body_conflict_detected", len(conflicts_c1) > 0,
          f"got {len(conflicts_c1)} conflicts")

    # C2: consistent — same value in abstract and body
    paras_c2 = [
        "Abstract",
        "The maximum titer reached 10.3 g/L.",
        "Results",
        "A titer of 10.3 g/L was confirmed.",
    ]
    conflicts_c2 = detect_abstract_body_conflicts(paras_c2, REL_TOL)
    check("C2_consistent_no_conflict", len(conflicts_c2) == 0,
          f"got {len(conflicts_c2)} conflicts")

    # C3: heuristic abstract (no header) — first 3 paras = abstract
    paras_c3 = [
        "This study reports a yield of 42.6% under optimized conditions.",
        "The cascade enzyme system achieved high selectivity.",
        "Key metrics are summarized below.",
        "Introduction",
        "The yield reported here (38.1%) differs from prior work.",
    ]
    conflicts_c3 = detect_abstract_body_conflicts(paras_c3, REL_TOL)
    check("C3_heuristic_abstract_conflict", len(conflicts_c3) > 0,
          f"got {len(conflicts_c3)} conflicts")

    # C4: only-abstract mention — should NOT flag (no body counterpart)
    paras_c4 = [
        "Abstract",
        "We achieved a titer of 10.3 g/L.",
        "Results",
        "The reaction proceeded smoothly at 30 C.",
    ]
    conflicts_c4 = detect_abstract_body_conflicts(paras_c4, REL_TOL)
    check("C4_only_abstract_no_conflict", len(conflicts_c4) == 0,
          f"got {len(conflicts_c4)} conflicts")

    # ==================================================================
    # Group D: Integration — existing SSOT conflict check preserved
    # ==================================================================
    print("\n-- D: existing SSOT conflict (preserved) --")

    paras_d1 = [
        "The sEF value was 1.8.",
        "Therefore the sEF was 2.5 under different conditions.",
    ]
    qs_d1 = []
    for p in paras_d1:
        qs_d1.extend(_find_quantities(p, "body"))
    conflicts_d1 = detect_conflicts(qs_d1, REL_TOL)
    check("D1_ssot_conflict_detected", len(conflicts_d1) > 0,
          f"got {len(conflicts_d1)} conflicts")

    paras_d2 = [
        "The sEF was 1.8.",
        "Confirming sEF of 1.8.",
    ]
    qs_d2 = []
    for p in paras_d2:
        qs_d2.extend(_find_quantities(p, "body"))
    conflicts_d2 = detect_conflicts(qs_d2, REL_TOL)
    check("D2_ssot_consistent_no_conflict", len(conflicts_d2) == 0,
          f"got {len(conflicts_d2)} conflicts")

    # ==================================================================
    # Group F: product/qualifier-aware grouping (two-product false
    # positives) -- false-positive suppression AND detection preservation,
    # each one pinned in the same block so a future change cannot fix one
    # and silently break the other.
    # ==================================================================
    print("\n-- F: qualifier-aware grouping  --")

    # F1: two DIFFERENT products, same label/unit -> NOT a conflict (the
    # D-Ser/L-Ser false positive).
    text_f1 = ("Chiral HPLC of the first extract showed a D-Ser yield of "
               "62.0% and a titer of 9.5 g/L, whereas the second extract "
               "gave an L-Ser yield of 18.0% and a titer of 2.5 g/L.")
    qs_f1 = _find_quantities(text_f1, "body")
    conflicts_f1 = detect_conflicts(qs_f1, REL_TOL)
    check("F1_different_products_no_conflict", len(conflicts_f1) == 0,
          f"got {len(conflicts_f1)} conflicts: {conflicts_f1}")

    # F2: the SAME product mentioned twice with genuinely different values ->
    # MUST still be caught (this is F1's mechanism proven not to over-reach).
    text_f2 = ("The D-Lac titer reached 50.0 mM in the first run. "
               "A repeat D-Lac titer of 65.0 mM was reported later in the "
               "same section.")
    qs_f2 = _find_quantities(text_f2, "body")
    conflicts_f2 = detect_conflicts(qs_f2, REL_TOL)
    check("F2_same_product_conflict_detected", len(conflicts_f2) == 1,
          f"got {len(conflicts_f2)} conflicts: {conflicts_f2}")

    # F3: species-name qualifier (genus abbreviation) also suppresses a
    # cross-species false positive.
    text_f3 = ("The D-Lac yield reached 80.0% for E. coli cultures, "
               "whereas S. cerevisiae gave the lowest yield (45.0%).")
    qs_f3 = _find_quantities(text_f3, "body")
    conflicts_f3 = detect_conflicts(qs_f3, REL_TOL)
    check("F3_different_species_no_conflict", len(conflicts_f3) == 0,
          f"got {len(conflicts_f3)} conflicts: {conflicts_f3}")

    # F4: CSV sweep values are NOT manuscript claims -- feeding hundreds of
    # sweep values into detect_conflicts must not manufacture a [CONFLICT].
    csv_f4 = [{"label": "titer", "value": v, "unit": "", "source": "csv:x.csv",
               "context": f"titer_mM={v}"} for v in [10.0, 25.5, 88.2, 140.0]]
    conflicts_f4 = detect_conflicts(csv_f4, REL_TOL)
    # (kept only as documentation that detect_conflicts itself is naive about
    # source -- the real fix is that main() no longer feeds CSV values to it)
    check("F4_csv_values_would_conflict_if_mixed_in", len(conflicts_f4) == 1,
          "documents why csv_q must stay out of detect_conflicts' input")

    # F5: the actual direction fix -- csv_quantities() output is a
    # traceability SOURCE, checked via detect_untraceable_manuscript_numbers,
    # never merged into the manuscript's own quantity pool.
    body_f5 = _find_quantities("The final titer was 999.0 mM, unlike any run.", "body")
    untraceable_f5 = detect_untraceable_manuscript_numbers(body_f5, csv_f4, REL_TOL)
    check("F5_untraceable_number_flagged", len(untraceable_f5) == 1,
          f"got {untraceable_f5}")
    traceable_f5 = detect_untraceable_manuscript_numbers(
        _find_quantities("The final titer was 10.0 mM.", "body"), csv_f4, REL_TOL)
    check("F5b_traceable_number_not_flagged", len(traceable_f5) == 0,
          f"got {traceable_f5}")

    # F6: figure-caption paragraphs are excluded from mass-balance windows,
    # but a genuine violation in ordinary prose right next to a caption is
    # still caught (the caption + following-prose false
    # positive, proven not to blind the check to a real violation).
    paras_f6 = [
        "Fig. 2. Overview of substrate loading across the two-stage process "
        "(mean +/- SD, n = 3). (a) Stage 1 substrate delivery reaching a "
        "maximum of 999 mM at 6 h.",
        "The reactor was charged with an initial 40 mM glucose and the "
        "substrate consumption reached 55 mM after 24 h, exceeding the "
        "initial charge.",
    ]
    viol_f6 = detect_mass_balance_violations(paras_f6)
    check("F6_caption_excluded_but_real_violation_caught",
          len(viol_f6) >= 1 and all(v["initial_value"] != 999.0 for v in viol_f6),
          f"got {viol_f6}")

    # F7: a number's REAL unit sits past an error term the label-adjacency
    # window cannot see ("serum titer was 14.0 +/- 1.0% of the reference pool and 610 +/- 20
    # U/mL") -- "titer" must not claim the "14.0 ...%" match, since a
    # bare percent can never be titer/MPSP/TOF/... (percent belongs to
    # yield/conversion/selectivity). This
    # value/error-term/% pattern was silently landing as an empty-unit
    # "titer" entry that then collided with unrelated unit-less titer
    # mentions elsewhere in the document.
    text_f7 = ("In the low-dose cohort the serum titer was 14.0 ± 1.0% of "
               "the reference pool and 610 ± 20 U/mL by ELISA, against "
               "9.0 ± 2.0% and 480 ± 30 U/mL in the placebo cohort (n = 12).")
    qs_f7 = _find_quantities(text_f7, "body")
    check("F7_percent_past_error_term_not_claimed_by_titer",
          not any(q["label"].lower() == "titer" and q["unit"] == "" for q in qs_f7),
          f"got {qs_f7}")

    # F7b: the guard must not reject a genuine titer value that legitimately
    # carries no unit of its own because NO percent follows it at all --
    # only the specific "value ... %" shape is rejected.
    qs_f7b = _find_quantities("The titer reached 42.0 after workup.", "body")
    check("F7b_unitless_titer_without_percent_still_extracted",
          any(q["label"].lower() == "titer" and q["value"] == 42.0 for q in qs_f7b),
          f"got {qs_f7b}")

    # F8: a multi-panel caption's per-panel subject ("(a) Reaction over CT-A1...",
    # "(b) Reaction over CT-B2...") disambiguates a value 100+ chars
    # later in the SAME panel -- a false positive
    # that the 60-char default radius could not reach at all.
    text_f8 = ("Fig. 3. Hydrogenation over two supported catalysts. "
               "(a) Reaction over CT-A1 in a stirred autoclave at constant "
               "pressure, held at 80 °C throughout (n = 3); after 6 h the "
               "conversion was 55.0%. (b) Reaction over CT-B2 in the same "
               "autoclave, held at 120 °C throughout (n = 3); after 6 h the "
               "conversion was 82.0%.")
    qs_f8 = _find_quantities(text_f8, "body")
    conflicts_f8 = detect_conflicts(qs_f8, REL_TOL)
    check("F8_panel_marker_disambiguates_conversion", len(conflicts_f8) == 0,
          f"got {len(conflicts_f8)} conflicts: {conflicts_f8}")

    # F8b: the panel-marker fallback must not fire on ordinary prose with no
    # panel marker at all -- it only engages when _PANEL_MARKER_RE actually
    # matches something in the wider span, so unrelated same-label mentions
    # 100+ characters apart in normal text stay unqualified (and a genuine
    # SSOT conflict between them is therefore still caught, not silently
    # split into two qualifier buckets by accident).
    text_f8b = ("The titer was first measured under standard conditions "
                "using the calibrated assay described in the methods "
                "section above and repeated twice for confirmation, "
                "giving 50.0 mM. A later, independent re-measurement under "
                "nominally the same conditions gave 65.0 mM.")
    qs_f8b = _find_quantities(text_f8b, "body")
    conflicts_f8b = detect_conflicts(qs_f8b, REL_TOL)
    check("F8b_no_panel_marker_no_false_split",
          all(q.get("qualifier") is None for q in qs_f8b) and len(conflicts_f8b) <= 1,
          f"got quantities {qs_f8b}, conflicts {conflicts_f8b}")

    # F9: an author-year citation immediately before a bare "Table NN" marks
    # it as external -- must not be reported as an untraceable local float.
    text_f9 = "Doe et al. (2011), Table 33"
    floats_f9 = detect_float_issues([text_f9])
    check("F9_external_citation_not_untraceable",
          len(floats_f9["cited_without_caption"]) == 0,
          f"got {floats_f9}")

    # F9b: an ordinary LOCAL table citation with no author-year prefix must
    # still be flagged when this document has no matching caption -- proves
    # the external-citation guard does not blind the check generally.
    floats_f9b = detect_float_issues(["Table 5 summarizes the results."])
    check("F9b_local_uncaptioned_table_still_flagged",
          len(floats_f9b["cited_without_caption"]) == 1,
          f"got {floats_f9b}")

    # ==================================================================
    # Group E: docx integration (write real .docx and run main)
    # ==================================================================
    print("\n-- E: docx end-to-end --")

    docx_bytes = _make_docx([
        "Abstract",
        "We report a titer of 10.3 g/L.",
        "Results",
        "The titer was 9.1 g/L.",
        "The initial glucose was 10 mM and consumption was 11.2 mM.",
        "The product yield was 38.4% of 5 mM, while product was 1.7 mM.",
    ])
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tf:
        tf.write(docx_bytes)
        tmp_path = tf.name

    try:
        # Run main with --json output
        json_out = tmp_path + ".report.json"
        rc = main(["--self-test-internal", tmp_path, "--json", json_out, "--tol", "0.02"])
        if os.path.isfile(json_out):
            with open(json_out, encoding="utf-8") as fh:
                report = json.load(fh)
            mb_count = len(report.get("mass_balance_violations", []))
            pct_count = len(report.get("pct_abs_mismatches", []))
            abc_count = len(report.get("abstract_body_conflicts", []))
            check("E1_mass_balance_in_report", mb_count > 0, f"mb={mb_count}")
            check("E2_pct_abs_in_report", pct_count > 0, f"pct={pct_count}")
            check("E3_abstract_body_in_report", abc_count > 0, f"abc={abc_count}")
        else:
            check("E1_mass_balance_in_report", False, "json not written")
            check("E2_pct_abs_in_report", False, "json not written")
            check("E3_abstract_body_in_report", False, "json not written")
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass
        try:
            os.unlink(json_out)
        except Exception:
            pass

    # ==================================================================
    # Quantity-extraction false positives (typical manuscript shapes)
    # ==================================================================
    print()
    for name, ok, detail in _test_quantity_false_positives():
        ran.append(name)
        print("  %s  %s" % ("PASS" if ok else "FAIL", name))
        if not ok:
            print("        %s" % detail)
            failures.append(name)

    # ==================================================================
    # Summary
    # ==================================================================
    print()
    total = len(ran)  # honest count of checks actually executed this run
    passed = total - len(failures)
    print(f"Results: {passed}/{total} passed")
    if failures:
        print("FAILED:", ", ".join(failures))
        return False
    print("ALL PASS")
    return True


def extend_domain_terms(terms):
    """Add a paper's substrate / product names (profile `domain_terms`) to the built-in
    carbohydrate list, so mass-balance and initial-substrate checks do not go silent on a
    paper whose materials are not sugars (organic acids, amino acids...). Recompiles the
    patterns that embed the list."""
    global _SUBSTRATE_ALT, _SUBSTRATE_RE, _INITIAL_SUBST_RE
    new = [t.strip() for t in terms if t and t.strip()]
    known = {x.lower() for x in _SUBSTRATE_ALT.split("|")}
    add = [re.escape(t) for t in new if t.lower() not in known]
    if add:
        _SUBSTRATE_ALT = _SUBSTRATE_ALT + "|" + "|".join(add)
        _SUBSTRATE_RE = re.compile(r"\b(?:" + _SUBSTRATE_ALT + r")\b", re.IGNORECASE)
        _INITIAL_SUBST_RE = re.compile(
            r"\b(?P<value>" + _NUM_PAT + r")\s*(?P<unit>mM|M|g/L|mg/L)\s+"
            r"(?:of\s+)?(?:" + _SUBSTRATE_ALT + r")\b",
            re.IGNORECASE,
        )
    for t in new:
        if t.lower() not in _MATERIAL_KEYS:
            _MATERIAL_KEYS.append(t.lower())
    return add


def finding_keys(report):
    """Stable identity of each hard finding, independent of paragraph position and of quoted context."""
    keys = []
    for c in report.get("conflicts", []):
        keys.append("CONFLICT|%s|%s|%s" % (c.get("label"), c.get("unit"), sorted(c.get("distinct_values", []))))
    for c in report.get("abstract_body_conflicts", []):
        keys.append("ABSTRACT_BODY|%s|%s|%s" % (c.get("label"), c.get("unit"), sorted(c.get("distinct_values", []))))
    for v in report.get("mass_balance_violations", []):
        keys.append("MASS_BALANCE|%s|%s|%s" % (v.get("initial_value"), v.get("consumed_value"), v.get("unit")))
    for m in report.get("pct_abs_mismatches", []):
        keys.append("PCT_ABS|%s|%s|%s" % (m.get("expression"), m.get("found_absolute"), m.get("unit")))
    fl = report.get("float_issues", {})
    for f in fl.get("cited_without_caption", []):
        keys.append("NO_CAPTION|%s|%s" % (f.get("kind"), f.get("number")))
    for f in fl.get("captioned_but_never_cited", []):
        keys.append("NEVER_CITED|%s|%s" % (f.get("kind"), f.get("number")))
    return keys


def baseline_delta(report, baseline_path):
    """Return (new, carried, gone) finding keys against an earlier report, or None when it cannot be read."""
    try:
        with open(baseline_path, encoding="utf-8") as fh:
            base = json.load(fh)
    except (OSError, ValueError):
        return None
    from collections import Counter
    now, was = Counter(finding_keys(report)), Counter(finding_keys(base))
    return sorted((now - was).elements()), sorted((now & was).elements()), sorted((was - now).elements())


def main(argv=None):
    ap = argparse.ArgumentParser(description="Manuscript numeric + citation consistency check.")
    ap.add_argument("docx", nargs="?", help="manuscript .docx path")
    ap.add_argument("--csv", action="append", default=[],
                    help="figure CSV file/dir/glob (repeatable)")
    ap.add_argument("--json", help="write JSON report to this path")
    ap.add_argument("--tol", type=float, default=0.02,
                    help="relative tolerance for value agreement (default 0.02 = 2%%)")
    ap.add_argument("--paper", help="paper profile id (references/papers/<id>.yaml): "
                    "adds its domain_terms to the substrate list")
    ap.add_argument("--terms", help="comma-separated extra substrate/product names")
    ap.add_argument("--baseline", help="JSON report of an earlier run (the parent version): print which "
                    "findings are NEW, which are carried and which are gone. The exit code does not change; "
                    "a carried finding is still a finding")
    ap.add_argument("--self-test", action="store_true",
                    help="run built-in self-test suite and exit")
    # Internal flag used by self-test to call main() without triggering self-test again
    ap.add_argument("--self-test-internal", action="store_true",
                    help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    if args.self_test:
        ok = _run_self_test()
        return 0 if ok else 1

    if not args.docx:
        ap.print_help()
        return 2

    extra = [t for t in (args.terms or "").split(",") if t.strip()]
    if args.paper:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import paper_profile
        try:
            extra += paper_profile.load(args.paper).get("domain_terms") or []
        except KeyError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
    if extra:
        print(f"[domain terms] +{len(extend_domain_terms(extra))} substrate names from "
              f"{args.paper or '--terms'}")

    if not os.path.isfile(args.docx):
        print(f"ERROR: not found: {args.docx}", file=sys.stderr)
        return 2

    # drop_superscript: numeric CITATIONS are superscript runs, so joining them
    # glues the citation onto the preceding number -- "70.0%" followed by cite
    # "4-6" became the string "70.0%4-6", and "sEF and cEF" followed by cite
    # "41" became "cEF)41", which detect_conflicts then read as the quantity
    # 41.0. Each such glued
    # token yields a phantom conflict. Every consumer here reasons about NUMBERS, so this view is the
    # correct one (see docx_text.paragraphs).
    paragraphs = list(docx_paragraphs(args.docx, drop_superscript=True))

    # --- existing: SSOT quantity conflict check ---
    # CSV-sourced values are NOT included here: they are a traceability
    # source (does a manuscript claim trace to the data?), not a competing
    # manuscript claim that can "conflict" with other CSV rows or with body
    # text -- see csv_quantities()'s docstring and detect_untraceable_
    # manuscript_numbers() below. Mixing them into detect_conflicts() used to
    # produce a single [CONFLICT] listing every distinct value in a
    # parameter sweep (200+ values) as though they contradicted each other.
    quantities = []
    for para in paragraphs:
        quantities.extend(_find_quantities(para, "body"))
    quantities.extend(equation_quantities(args.docx))
    csv_paths = _expand_csv_args(args.csv)
    csv_q_all = csv_quantities(csv_paths)
    csv_errors = [q["_error"] for q in csv_q_all if "_error" in q]
    csv_q = [q for q in csv_q_all if "_error" not in q]

    conflicts = detect_conflicts(quantities, args.tol)
    floats = detect_float_issues(paragraphs)
    untraceable_numbers = detect_untraceable_manuscript_numbers(quantities, csv_q, args.tol)

    # --- new checks ---
    mass_balance_violations = detect_mass_balance_violations(paragraphs)
    pct_abs_mismatches = detect_pct_abs_mismatch(paragraphs, args.tol)
    abstract_body_conflicts = detect_abstract_body_conflicts(paragraphs, args.tol)

    report = {
        "manuscript": os.path.abspath(args.docx),
        "paragraphs_scanned": len(paragraphs),
        "csv_files": csv_paths,
        "csv_errors": csv_errors,
        "quantities_found": len(quantities),
        "csv_values_found": len(csv_q),
        "conflict_count": len(conflicts),
        "conflicts": conflicts,
        "float_issues": floats,
        "untraceable_count": (len(floats["cited_without_caption"])
                              + len(floats["captioned_but_never_cited"])),
        # new sections
        "mass_balance_violations": mass_balance_violations,
        "pct_abs_mismatches": pct_abs_mismatches,
        "abstract_body_conflicts": abstract_body_conflicts,
        "untraceable_to_csv": untraceable_numbers,
    }

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)

    # human summary
    print(f"Manuscript: {report['manuscript']}")
    print(f"  paragraphs scanned     : {report['paragraphs_scanned']}")
    print(f"  quantities found       : {report['quantities_found']} "
          f"(body; {report['csv_values_found']} csv values from "
          f"{len(csv_paths)} csv file(s), traceability-only)")
    print(f"  numeric conflicts      : {report['conflict_count']}")
    for c in conflicts:
        print(f"    [CONFLICT] {c['label']} {c['unit']}: values {c['distinct_values']}")
        for occ in c["occurrences"]:
            print(f"        {occ['value']!r:>10}  ({occ['source']})  …{occ['context']}…")
    print(f"  abstract-body conflicts: {len(abstract_body_conflicts)}")
    for c in abstract_body_conflicts:
        print(f"    [ABSTRACT_BODY_CONFLICT] {c['label']} {c['unit']}: "
              f"values {c['distinct_values']}")
        for occ in c["occurrences"]:
            print(f"        {occ['value']!r:>10}  (section={occ['source']})  "
                  f"…{occ['context']}…")
    print(f"  mass-balance violations: {len(mass_balance_violations)}")
    for v in mass_balance_violations:
        print(f"    [MASS_BALANCE] initial={v['initial_value']} {v['unit']} "
              f"but consumed={v['consumed_value']} {v['unit']} "
              f"@ {v['location']}: …{v['context'][:80]}…")
    print(f"  pct-abs mismatches     : {len(pct_abs_mismatches)}")
    for m in pct_abs_mismatches:
        if m.get('rel_diff') is None:
            # info-level entry: an implied value with no matching absolute nearby. It used to
            # crash the printer (None:.1%) after the summary, hiding every line below it.
            print(f"    [PCT_ABS_INFO] {m['expression']} → implied {m['implied_value']} "
                  f"{m['unit']}; {m.get('note', 'no matching absolute value nearby')}")
            continue
        print(f"    [PCT_ABS_MISMATCH] {m['expression']} → implied {m['implied_value']} "
              f"{m['unit']}, but found {m['found_absolute']} {m['unit']} "
              f"(rel_diff={m['rel_diff']:.1%})")
    print(f"  untraceable floats     : {report['untraceable_count']}")
    for f in floats["cited_without_caption"]:
        print(f"    [NO CAPTION] {f['kind']} {f['number']} cited but no caption found")
    for f in floats["captioned_but_never_cited"]:
        print(f"    [NEVER CITED] {f['kind']} {f['number']} captioned but never cited in body")
    if csv_errors:
        print("  csv read errors:")
        for e in csv_errors:
            print(f"    {e}")
    if untraceable_numbers:
        print(f"  untraceable to csv     : {len(untraceable_numbers)} (info only, not counted in RESULT)")
        for n in untraceable_numbers:
            print(f"    [UNTRACEABLE_TO_CSV] {n['label']}={n['value']} {n['unit']} "
                  f"…{n['context']}…")

    hard = (report["conflict_count"]
            + report["untraceable_count"]
            + len(mass_balance_violations)
            + len(pct_abs_mismatches)
            + len(abstract_body_conflicts))
    if args.baseline:
        delta = baseline_delta(report, args.baseline)
        if delta is None:
            print(f"  baseline               : UNREADABLE ({args.baseline}) -- delta not computed")
        else:
            new, carried, gone = delta
            print(f"  against the baseline   : {len(new)} new, {len(carried)} carried, {len(gone)} gone")
            for k in new:
                print(f"    [NEW]  {k}")
            for k in gone:
                print(f"    [GONE] {k}")
    print("RESULT:", "PASS" if hard == 0 else f"FAIL ({hard} finding(s))")
    return 0 if hard == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
