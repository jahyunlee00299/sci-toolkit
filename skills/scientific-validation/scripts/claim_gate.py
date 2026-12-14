#!/usr/bin/env python3
"""claim_gate.py - gate against FALSE "CONTRADICTED" verdicts when a repo claim is checked against a paper.

The model-number axes of scientific-validation judge fitted or simulated values. This script covers the
step before them: comparing a claim in your own code or documents with the text of a source paper, and
declaring the two to contradict. The failure it blocks is one root cause: nobody checked that the two
numbers measure the same thing.

Rules (each blocks or flags a verdict, never the underlying number):
  R1  measurand   CONTRADICTED needs both sides to say what was measured; composition vs process
                  yield, theoretical maximum vs observed, specific activity vs volumetric activity,
                  titer vs yield are different quantities even in the same unit.
  R1b scope-world same measurand label, but one scope is a composition measurement and the other a
                  process recovery.
  R2  basis       w/w vs w/v, dry vs wet, per-feed vs per-product cannot be compared without conversion.
  R3  scope       one named organism, variant or isoform cannot refute a whole class.
  R4  search      an "absent / unsupported" verdict needs at least two places searched.
  R5  quote       SUPPORTED or CONTRADICTED needs a verbatim quote and a page, table or figure locator.
  R6  proximity   a nearby value inside a range is not support for the claimed value.

NO_SOURCE means unverifiable, not false: never let it harden into "the claim is wrong" before the
original is read. A refuted justification is not a refuted number: report them separately.

Usage:
    python claim_gate.py --self-test          # checks the rules against the built-in cases
    python claim_gate.py --check claim.json   # one verdict or a list of them
    cat claims.json | python claim_gate.py

Input (minimal):
    {"verdict": "CONTRADICTED",
     "repo_value":   {"text": "...", "measurand": "process_yield", "basis": "g/g DW", "scope": "culture broth"},
     "source_value": {"text": "...", "measurand": "composition",   "basis": "g/g DW", "scope": "intact cells"},
     "source_file": "...", "quote": "...", "page": "p.7", "search_scope": ["file1", "file2"]}

Output: PASS / CAUTION / BLOCK with reasons. Exit 0 = PASS, 1 = CAUTION, 2 = BLOCK.
BLOCK means "this evidence cannot support CONTRADICTED", not "make no verdict".
"""
from __future__ import annotations

import argparse
import json
import sys

for _stream in (sys.stdout, sys.stderr):   # reconfigure in place: re-wrapping .buffer closes the real stream on gc
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

# Pairs that share a unit but measure different things; putting them side by side and calling it a
# contradiction is a false positive.
INCOMPATIBLE_MEASURANDS = {
    frozenset({"composition", "process_yield"}):
        "composition (amount present in the raw material) vs process yield (amount recovered): "
        "different measurands; one being larger or smaller is not a contradiction.",
    frozenset({"theoretical_max", "observed"}):
        "theoretical limit vs observed value: an observed value below the limit is normal.",
    frozenset({"specific_activity", "volumetric_activity"}):
        "specific activity (per mg protein) vs volumetric activity (per mL): different metrics; a ratio is meaningless.",
    frozenset({"selling_price", "production_cost"}):
        "selling price vs production cost: different aspects; not directly comparable.",
    frozenset({"titer", "yield"}):
        "titer (g/L) vs yield (g/g): different denominators.",
    frozenset({"specific_activity", "turnover_number"}):
        "specific activity (U/mg) vs turnover number (1/s): not comparable without the enzyme "
        "concentration conversion.",
}

# Words that mark a source scope as one specific organism or variant.
SPECIFIC_MARKERS = ("strain", "sp.", "subsp.", "variant", "mutant", "isoform",
                    "subtilis", "coli", "cerevisiae", "thermophilus", "this enzyme", "this strain")

MEASURAND_ALIASES = {
    "process_yield": "process_yield", "recovered_yield": "process_yield",
    "recoverable_yield": "process_yield", "released_yield": "process_yield",
    "composition": "composition", "content": "composition",
    "compositional_content": "composition", "biomass_content": "composition",
    "spec_activity": "specific_activity", "sp_act": "specific_activity",
    "vol_activity": "volumetric_activity", "volumetric_act": "volumetric_activity",
}

_COMPOSITION_CUES = ("composition", "content", "whole biomass", "intact", "compositional")
_PROCESS_CUES = ("hydrolysate", "released", "liquor", "recovered", "broth", "process")


def _norm(s) -> str:
    return (s or "").strip().lower()


def _norm_basis(s) -> str:
    """'% w/v' and 'w/v' mean the same: a notation difference must not raise a finding."""
    b = _norm(s)
    for junk in ("%", " ", "(", ")", "[", "]"):
        b = b.replace(junk, "")
    aliases = {"wtv": "w/v", "wv": "w/v", "wtw": "w/w", "ww": "w/w",
               "g/gdw": "g/g", "g/gdryweight": "g/g", "gg": "g/g",
               "usd/kg": "$/kg", "us$/kg": "$/kg", "$perkg": "$/kg",
               "usd/lb": "$/lb", "$perlb": "$/lb"}
    return aliases.get(b, b)


def _norm_measurand(s) -> str:
    m = _norm(s).replace(" ", "_").replace("-", "_")
    return MEASURAND_ALIASES.get(m, m)


def check_claim(c: dict) -> tuple[str, list[str]]:
    """Check one verdict. Returns (level, reasons), level in PASS / CAUTION / BLOCK."""
    reasons: list[str] = []
    level = "PASS"
    verdict = _norm(c.get("verdict"))
    repo = c.get("repo_value") or {}
    src = c.get("source_value") or {}
    rank = {"PASS": 0, "CAUTION": 1, "BLOCK": 2}

    def bump(new: str) -> None:
        nonlocal level
        if rank[new] > rank[level]:
            level = new

    # R1 measurand, R1b scope-world
    rm, sm = _norm_measurand(repo.get("measurand")), _norm_measurand(src.get("measurand"))
    if verdict == "contradicted":
        if not rm or not sm:
            bump("BLOCK")
            reasons.append("R1 measurand missing: to claim CONTRADICTED both sides must state what was "
                           "measured. The same unit does not make the same quantity.")
        elif rm != sm:
            bump("BLOCK")
            why = INCOMPATIBLE_MEASURANDS.get(frozenset({rm, sm}))
            reasons.append(f"R1 measurand mismatch: repo='{rm}' vs source='{sm}'. "
                           + (why or "Different measurands cannot contradict each other. Use UNSUPPORTED, "
                                     "or find a value of the same measurand."))
        else:
            rs, ss = _norm(repo.get("scope")), _norm(src.get("scope"))
            r_world = ("comp" if any(k in rs for k in _COMPOSITION_CUES) else
                       "proc" if any(k in rs for k in _PROCESS_CUES) else "")
            s_world = ("comp" if any(k in ss for k in _COMPOSITION_CUES) else
                       "proc" if any(k in ss for k in _PROCESS_CUES) else "")
            if r_world and s_world and r_world != s_world:
                bump("BLOCK")
                reasons.append(f"R1b same measurand label but different worlds: repo='{rs[:50]}' vs "
                               f"source='{ss[:50]}'. A composition measurement and a process recovery are "
                               "different measurands even under one label.")

    # R2 basis
    rb, sb = _norm_basis(repo.get("basis")), _norm_basis(src.get("basis"))
    if verdict == "contradicted" and rb and sb and rb != sb:
        bump("BLOCK")
        reasons.append(f"R2 basis mismatch: '{rb}' vs '{sb}'. w/w, w/v, dry, wet, per-feed and per-product "
                       "values cannot be compared without conversion.")

    # R3 scope over-generalization
    src_scope, repo_scope = _norm(src.get("scope")), _norm(repo.get("scope"))
    if verdict == "contradicted" and src_scope:
        if any(m in src_scope for m in SPECIFIC_MARKERS) and not any(m in repo_scope for m in SPECIFIC_MARKERS):
            bump("BLOCK")
            reasons.append(f"R3 scope over-generalization: the source concerns one specific entity "
                           f"('{src_scope[:60]}') but the claim is broader ('{repo_scope[:60] or 'not stated'}'). "
                           "One instance cannot refute a class: find a counterexample from the same class "
                           "or narrow the verdict to that entity.")

    # R4 search scope for absence claims
    if verdict in ("still_no_source", "no_source", "unsupported"):
        scope = c.get("search_scope") or []
        if len(scope) < 2:
            bump("CAUTION")
            reasons.append(f"R4 search scope too small: an absence claim after {len(scope)} place(s) searched. "
                           "Say 'absent' only after at least two (whole corpus plus an alternative file name "
                           "or full-text search).")

    # R5 quote and locator
    if verdict in ("contradicted", "supported"):
        if not _norm(c.get("quote")):
            bump("BLOCK")
            reasons.append("R5 no quote: SUPPORTED or CONTRADICTED needs the verbatim source sentence.")
        elif not _norm(c.get("page")):
            bump("CAUTION")
            reasons.append("R5 no locator: add the page, table or figure so the quote can be rechecked.")

    # R6 support by proximity
    if verdict == "supported" and c.get("value_match") is False:
        bump("BLOCK")
        reasons.append("R6 support by proximity: the source does not state the claimed value, only a nearby one. "
                       "Falling inside a range is not support.")

    if not reasons:
        reasons.append("all rules passed.")
    return level, reasons


SELF_TEST = [
    # false positives that must be blocked
    (dict(name="composition vs recovered", expect="BLOCK", verdict="CONTRADICTED",
          repo_value=dict(measurand="process_yield", basis="g/g dw", scope="culture broth"),
          source_value=dict(measurand="composition", basis="g/g dw", scope="intact cells"),
          quote="ash content 4-5 % of dry weight", page="p.7")),
    (dict(name="one organism vs class", expect="BLOCK", verdict="CONTRADICTED",
          repo_value=dict(measurand="product_stereochem", basis="-", scope="lactate dehydrogenases"),
          source_value=dict(measurand="product_stereochem", basis="-", scope="B. subtilis strain A LDH"),
          quote="the enzyme forms D-lactate", page="p.12")),
    (dict(name="specific vs volumetric activity", expect="BLOCK", verdict="CONTRADICTED",
          repo_value=dict(measurand="specific_activity", basis="U", scope="purified enzyme"),
          source_value=dict(measurand="volumetric_activity", basis="U", scope="crude extract"),
          quote="activity 12 U/mL", page="p.9")),
    (dict(name="absence from one file", expect="CAUTION", verdict="UNSUPPORTED",
          repo_value=dict(measurand="market_price"), source_value=dict(measurand="market_price"),
          search_scope=["assumptions.md"])),
    # genuine contradictions that must pass
    (dict(name="same basis and measurand", expect="PASS", verdict="CONTRADICTED",
          repo_value=dict(measurand="solids_loading", basis="w/v", scope="batch reactor"),
          source_value=dict(measurand="solids_loading", basis="w/v", scope="batch reactor"),
          quote="the solid concentration (20.0% w/v) was kept constant", page="p.40")),
    (dict(name="same pathway statement", expect="PASS", verdict="CONTRADICTED",
          repo_value=dict(measurand="reaction_pathway", basis="-", scope="lactate assay"),
          source_value=dict(measurand="reaction_pathway", basis="-", scope="lactate assay"),
          quote="lactate is oxidized to pyruvate by LDH", page="p.5")),
]


def self_test() -> int:
    print("claim_gate self-test\n" + "=" * 62)
    bad = 0
    for case in SELF_TEST:
        case = dict(case)
        exp, name = case.pop("expect"), case.pop("name")
        got, reasons = check_claim(case)
        ok = got == exp
        bad += (not ok)
        print(f"[{'OK  ' if ok else 'FAIL'}] {name:28} expect={exp:7} got={got:7}")
        if not ok or got != "PASS":
            print(f"          -> {reasons[0][:150]}")
    print("=" * 62)
    print(f"FAILED {bad}/{len(SELF_TEST)}" if bad else f"ALL {len(SELF_TEST)} PASS")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true", help="check the rules against the built-in cases")
    ap.add_argument("--check", metavar="JSON", help="a JSON file with one verdict or a list")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    try:
        if a.check:
            with open(a.check, encoding="utf-8") as fh:
                data = json.load(fh)
        else:
            raw = sys.stdin.read().strip()
            if not raw:
                ap.print_help()
                return 0
            data = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read input: {exc}", file=sys.stderr)
        return 2
    worst = 0
    for c in (data if isinstance(data, list) else [data]):
        level, reasons = check_claim(c)
        worst = max(worst, {"PASS": 0, "CAUTION": 1, "BLOCK": 2}[level])
        print(f"[{level}] {(c.get('claim') or c.get('source_file') or '?')[:70]}")
        for r in reasons:
            print(f"    - {r}")
    return worst


if __name__ == "__main__":
    sys.exit(main())
