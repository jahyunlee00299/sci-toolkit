#!/usr/bin/env python3
"""readout_gate.py - gate for errors made while READING, CONVERTING and CONCLUDING from numbers.

sci_validate.py judges the physical plausibility of model output (fits, ODEs, cost metrics).
This script covers the gap after it: the step where a person or an agent reads a table,
converts a unit, writes a comparison, or draws a conclusion from a sweep. None of those errors
is visible to a fit-side check.

Four classes of mistake, each with a mechanical test:
  A. Direction or axis of a value not confirmed: two table columns read the wrong way round
     (a concentration read as a temperature), an inequality written backwards, a unit
     conversion applied in the wrong direction.
  B. A displayed value treated as the raw value: "%.1f" printing made 7.42 and 7.48 both
     read "7.4", reported as a tie.
  C. One sample taken for the whole: "never" or "all" concluded from a sweep in which an axis
     was held fixed, or a sample point chosen without a stated reason.

Usage:
    python readout_gate.py --self-test
    python readout_gate.py --check readout.json
    cat readouts.json | python readout_gate.py        # a JSON object or a list of them

Output: PASS / CAUTION / BLOCK. Exit 0 = PASS, 1 = CAUTION, 2 = BLOCK. BLOCK means "this
evidence does not yet support the statement", not "do not cite the number".

Input keys (all optional, each present key is checked):
  table_readout  {"columns": [{"name", "values", "plausible_min", "plausible_max"}, ...]}
  comparison     {"lhs", "rhs", "claim": "lhs_exceeds" | "lhs_within" | "equal", "tol"}
  conversion     {"source_value", "converted_value", "roundtrip_value", "rel_tol"}
  precision      {"displayed_a", "displayed_b", "raw_a", "raw_b", "tol"}
  generalization {"claim_scope", "axes_varied", "axes_fixed", "n_samples", "sample_choice_reason"}
"""
from __future__ import annotations

import argparse
import json
import sys

for _stream in (sys.stdout, sys.stderr):   # reconfigure in place: re-wrapping .buffer closes the real stream on gc
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


def check_table_axis(r):
    """Were two table columns read in the wrong roles? Test: does each value sit inside the
    physical range of the column it was assigned to."""
    t = r.get("table_readout")
    if not t:
        return None
    out = []
    for col in t.get("columns", []):
        name, vals = col.get("name"), col.get("values") or []
        lo, hi = col.get("plausible_min"), col.get("plausible_max")
        if lo is None or hi is None or not vals:
            out.append(("CAUTION", f"column '{name}': no plausible range given, axis not verifiable"))
            continue
        bad = [v for v in vals if not (lo <= v <= hi)]
        if bad:
            out.append(("BLOCK",
                        f"column '{name}': values {bad[:3]} outside the physical range [{lo}, {hi}]; "
                        "the column roles may be swapped. Re-read the header in the source."))
        else:
            out.append(("PASS", f"column '{name}': all values inside [{lo}, {hi}]"))
    cols = t.get("columns", [])
    if len(cols) == 2 and all(c.get("plausible_min") is not None and c.get("plausible_max") is not None
                              for c in cols):
        a, b = cols
        overlap = not (a["plausible_max"] < b["plausible_min"] or b["plausible_max"] < a["plausible_min"])
        if overlap:
            out.append(("CAUTION",
                        f"the two column ranges overlap ({a['name']} vs {b['name']}): a range check "
                        "cannot catch a swap. Quote the header string verbatim."))
    return out


def check_comparison(r):
    """Does a claim such as 'A exceeds B' agree with the numbers it was drawn from?"""
    c = r.get("comparison")
    if not c:
        return None
    lhs, rhs = c.get("lhs"), c.get("rhs")
    claim = (c.get("claim") or "").strip()
    if lhs is None or rhs is None or not claim:
        return [("CAUTION", "comparison needs lhs, rhs and claim")]
    if claim not in {"lhs_exceeds", "lhs_within", "equal"}:
        return [("CAUTION", f"claim '{claim}' not supported (lhs_exceeds | lhs_within | equal)")]
    tol = c.get("tol", 0.0)
    if claim == "equal":
        ok = abs(lhs - rhs) <= tol
    elif claim == "lhs_exceeds":
        ok = lhs > rhs + tol
    else:
        ok = lhs <= rhs + tol
    label = {"lhs_exceeds": "lhs > rhs", "lhs_within": "lhs <= rhs", "equal": "lhs == rhs"}[claim]
    if ok:
        return [("PASS", f"{label} holds ({lhs} vs {rhs})")]
    return [("BLOCK",
             f"claim '{label}' contradicts the numbers: lhs={lhs}, rhs={rhs} "
             f"(actual relation: {'lhs > rhs' if lhs > rhs else 'lhs <= rhs'}). "
             "Write the inequality out with both numbers and re-draw the conclusion.")]


def check_conversion(r):
    """Does a unit conversion round-trip to the original value?"""
    cv = r.get("conversion")
    if not cv:
        return None
    src, got, back = cv.get("source_value"), cv.get("converted_value"), cv.get("roundtrip_value")
    if src is None or got is None:
        return [("CAUTION", "conversion needs source_value and converted_value")]
    if back is None:
        return [("CAUTION",
                 "roundtrip_value missing: convert back and compare. A conversion applied in the "
                 "wrong direction yields a plausible number that the eye does not catch.")]
    rel = abs(back - src) / abs(src) if src else float("inf")
    if rel <= cv.get("rel_tol", 0.005):
        return [("PASS", f"round trip agrees: {src} -> {got} -> {back} (error {rel:.3%})")]
    return [("BLOCK", f"round trip fails: {src} -> {got} -> {back} (error {rel:.1%}); "
                      "the conversion direction is probably reversed.")]


def check_precision(r):
    """Is an 'equal' conclusion an artifact of display rounding?"""
    p = r.get("precision")
    if not p:
        return None
    a, b = p.get("displayed_a"), p.get("displayed_b")
    ra, rb = p.get("raw_a"), p.get("raw_b")
    if ra is None or rb is None:
        return [("BLOCK", "equality judged from displayed values only: supply raw_a and raw_b. "
                          "Format rounding makes different values look the same.")]
    same_disp = (a == b)
    same_raw = abs(ra - rb) <= p.get("tol", 0.0)
    if same_disp and not same_raw:
        return [("BLOCK", f"equal as displayed ({a} vs {b}) but different as raw values ({ra} vs {rb}). "
                          "Withdraw the tie or report more significant digits.")]
    return [("PASS", f"displayed and raw values agree (raw {ra} vs {rb})")]


_UNIVERSAL = ("all", "every", "always", "never", "impossible", "none", "no case",
              "전부", "모두", "항상", "불가", "무조건")


def check_generalization(r):
    """Does a universal claim rest on a sample that actually varied the axes it generalizes over?"""
    g = r.get("generalization")
    if not g:
        return None
    scope = (g.get("claim_scope") or "").lower()
    universal = any(w in scope for w in _UNIVERSAL)
    axes = g.get("axes_varied") or []
    fixed = g.get("axes_fixed") or []
    n = g.get("n_samples")
    out = []
    if universal and fixed:
        out.append(("BLOCK", f"universal claim ('{g.get('claim_scope')}') while axes {fixed} were held fixed. "
                             f"Vary them, or restrict the claim to 'under {fixed} as set'."))
    if universal and (n is None or n < 2):
        out.append(("BLOCK", f"universal claim from {n} sample(s): one observation cannot settle it."))
    if not axes:
        out.append(("CAUTION", "no axis was varied: the conclusion is valid at one point only"))
    if g.get("sample_choice_reason") in (None, "", "arbitrary"):
        out.append(("CAUTION", "no reason is given for the choice of sample point (time, condition). "
                               "If it was arbitrary, say so in the same sentence as the conclusion, "
                               "and run all points where possible: a one-point conclusion flips at the next point."))
    if not out:
        out.append(("PASS", f"scope '{g.get('claim_scope')}' vs {n} samples, varied axes {axes}"))
    return out


CHECKS = [("table_axis", check_table_axis), ("comparison", check_comparison),
          ("conversion", check_conversion), ("precision", check_precision),
          ("generalization", check_generalization)]


def evaluate(r):
    results = []
    for name, fn in CHECKS:
        got = fn(r)
        if got is None:
            continue
        results.extend((name, v, m) for v, m in got)
    if not results:
        return "CAUTION", [("-", "CAUTION", "nothing to check: see the input keys in the module docstring")]
    if any(v == "BLOCK" for _, v, _ in results):
        return "BLOCK", results
    if any(v == "CAUTION" for _, v, _ in results):
        return "CAUTION", results
    return "PASS", results


def _self_test():
    cases = [
        ("columns swapped (ranges overlap)", {"table_readout": {"columns": [
            {"name": "read as temperature (C)", "values": [20.0, 40.0, 60.0], "plausible_min": 0, "plausible_max": 100},
            {"name": "read as concentration (%)", "values": [15.0, 30.0, 45.0], "plausible_min": 0, "plausible_max": 100}]}},
         "CAUTION"),
        ("column outside its range", {"table_readout": {"columns": [
            {"name": "temperature (C)", "values": [250.0], "plausible_min": 0, "plausible_max": 100}]}}, "BLOCK"),
        ("inequality reversed", {"comparison": {"lhs": 20.5, "rhs": 12.5, "claim": "lhs_within"}}, "BLOCK"),
        ("inequality correct", {"comparison": {"lhs": 20.5, "rhs": 12.5, "claim": "lhs_exceeds"}}, "PASS"),
        ("round trip missing", {"conversion": {"source_value": 2.0, "converted_value": 18.0}}, "CAUTION"),
        ("round trip fails", {"conversion": {"source_value": 2.0, "converted_value": 18.0,
                                             "roundtrip_value": 1.8}}, "BLOCK"),
        ("round trip holds", {"conversion": {"source_value": 2.0, "converted_value": 20.0,
                                             "roundtrip_value": 2.0}}, "PASS"),
        ("rounding read as a tie", {"precision": {"displayed_a": "7.4", "displayed_b": "7.4",
                                                  "raw_a": 7.42, "raw_b": 7.48}}, "BLOCK"),
        ("raw values not given", {"precision": {"displayed_a": "7.4", "displayed_b": "7.4"}}, "BLOCK"),
        ("universal claim, axes fixed", {"generalization": {
            "claim_scope": "never converges", "axes_varied": ["temperature"],
            "axes_fixed": ["tolerance", "pH"], "n_samples": 12, "sample_choice_reason": "arbitrary"}}, "BLOCK"),
        ("scoped claim", {"generalization": {
            "claim_scope": "stable under this setup", "axes_varied": ["temperature", "pH", "tolerance"],
            "axes_fixed": [], "n_samples": 100, "sample_choice_reason": "every measured time point"}}, "PASS"),
    ]
    ok = True
    print("readout_gate self-test\n" + "=" * 60)
    for label, payload, expect in cases:
        got, _ = evaluate(payload)
        good = got == expect
        ok &= good
        print(f"  [{'OK  ' if good else 'FAIL'}] {label:34s} expect={expect:8s} got={got}")
    print("SELF-TEST", "PASS" if ok else "*** FAILED ***")
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--check", metavar="JSON")
    a = ap.parse_args()
    if a.self_test:
        return _self_test()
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
    items = data if isinstance(data, list) else [data]
    worst = "PASS"
    for i, r in enumerate(items):
        verdict, rows = evaluate(r)
        print(f"--- readout #{i + 1}: {verdict}")
        for name, v, msg in rows:
            print(f"    [{v:7s}] {name}: {msg}")
        if verdict == "BLOCK" or (verdict == "CAUTION" and worst == "PASS"):
            worst = verdict
    print(f"\nOVERALL: {worst}")
    return {"PASS": 0, "CAUTION": 1, "BLOCK": 2}[worst]


if __name__ == "__main__":
    sys.exit(main())
