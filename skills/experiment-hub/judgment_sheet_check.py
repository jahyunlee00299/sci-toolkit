#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""judgment_sheet_check.py -- find COUNTIF/SUMIF aggregations that count a NOT-READ cell as a miss.

Why this exists. A threshold judgment such as `COUNTIF(Sheet1!B5,">="&Sheet1!$D$5)` can count a cell that
carries a blank guard, `=IF(A5="","",A5-$C$1)`, so an unread cell evaluates to the empty string --
which is exactly what COUNTIF reports for "below threshold" too. NOT-READ collapses into NEGATIVE, the
count drops with nothing on the sheet to show it, and any derived constant (and its CI) comes out wrong.

The blank guard is not the bug. The bug is that an aggregator cannot distinguish an empty result
from a failing one, so a readout must carry three values (positive / negative / NOT-READ) and never
resolve to blank (references/plan-intake.md section E).

What is flagged, for every cell a COUNTIF/SUMIF counts:
  * the cell is truly empty                            -> counted as 0
  * the cell's cached value is empty or an empty string -> same, usually a blank guard
    (the blank precedent that explains it is reported)

Exit contract (shared with the verification-gates skill):
  0 = every counted cell resolves to a real value
  1 = at least one counted cell resolves to blank -- the judgment counts phantom misses
  2 = BLIND: unreadable, no formulas at all, or no cached values (a workbook Excel never
      recalculated cannot be checked, and that is not a pass)

Usage:
  python judgment_sheet_check.py <workbook.xlsx> [--sheet NAME] [--json]
"""
import argparse
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):  # non-ASCII-safe stdout on Windows
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# COUNTIF(range, crit) | COUNTIFS(r1,c1,r2,c2,...) | SUMIF(range,crit[,sum]) | SUMIFS(sum,r1,c1,...)
_FUNC = re.compile(r"\b(COUNTIFS?|SUMIFS?)\s*\(", re.IGNORECASE)
_RANGE = re.compile(
    r"^(?:(?:'([^']+)'|([A-Za-z_][\w.]*))!)?"      # optional sheet
    r"(\$?[A-Z]{1,3}\$?[0-9]+)"                     # first cell
    r"(?::(\$?[A-Z]{1,3}\$?[0-9]+))?$",             # optional second cell
    re.IGNORECASE,
)
# criteria-range argument positions, 0-based, per function
_RANGE_ARGS = {"COUNTIF": [0], "SUMIF": [0], "COUNTIFS": "even", "SUMIFS": "odd"}


def _balanced(text, open_idx):
    """Return the substring inside the parenthesis that opens at open_idx, or None."""
    depth, i, in_str = 0, open_idx, False
    while i < len(text):
        c = text[i]
        if c == '"':
            in_str = not in_str
        elif not in_str:
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    return text[open_idx + 1:i]
        i += 1
    return None


def _split_args(arg_text):
    """Split a formula argument list on top-level commas (and semicolons)."""
    out, buf, depth, in_str = [], [], 0, False
    for c in arg_text:
        if c == '"':
            in_str = not in_str
            buf.append(c)
        elif in_str:
            buf.append(c)
        elif c == "(":
            depth += 1
            buf.append(c)
        elif c == ")":
            depth -= 1
            buf.append(c)
        elif c in ",;" and depth == 0:
            out.append("".join(buf).strip())
            buf = []
        else:
            buf.append(c)
    out.append("".join(buf).strip())
    return out


def _range_positions(fname, nargs):
    spec = _RANGE_ARGS[fname.upper()]
    if spec == "even":
        return [i for i in range(nargs) if i % 2 == 0]
    if spec == "odd":
        return [i for i in range(nargs) if i % 2 == 1]
    return [i for i in spec if i < nargs]


_CELLREF = re.compile(
    r"(?:(?:'([^']+)'|([A-Za-z_][\w]*))!)?(\$?[A-Z]{1,3}\$?[0-9]+)(?![0-9(])", re.IGNORECASE)


def _empty_precedents(wbf, sheet, formula):
    """Cells this formula reads that are themselves empty -- the usual reason it resolves blank."""
    out = []
    for m in _CELLREF.finditer(formula):
        sh = m.group(1) or m.group(2) or sheet
        if sh not in wbf.sheetnames:
            continue
        addr = m.group(3).replace("$", "")
        try:
            if wbf[sh][addr].value is None:
                ref = f"{sh}!{addr}"
                if ref not in out:
                    out.append(ref)
        except Exception:
            pass
    return out


def scan(path, only_sheet=None):
    """-> (findings, stats). Raises on an unreadable file."""
    import openpyxl

    wbf = openpyxl.load_workbook(path, data_only=False)   # formulas
    wbv = openpyxl.load_workbook(path, data_only=True)    # Excel's cached values
    findings, stats = [], {"formula_cells": 0, "countif_calls": 0,
                           "cached_formula_cells": 0, "counted_cells": 0, "unbounded": []}
    seen = set()

    for ws in wbf.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    stats["formula_cells"] += 1
                    if wbv[ws.title][cell.coordinate].value is not None:
                        stats["cached_formula_cells"] += 1

    for ws in wbf.worksheets:
        if only_sheet and ws.title != only_sheet:
            continue
        for row in ws.iter_rows():
            for cell in row:
                f = cell.value
                if not isinstance(f, str) or not f.startswith("="):
                    continue
                for m in _FUNC.finditer(f):
                    inner = _balanced(f, m.end() - 1)
                    if inner is None:
                        continue
                    stats["countif_calls"] += 1
                    args = _split_args(inner)
                    for pos in _range_positions(m.group(1), len(args)):
                        a = args[pos].replace("$", "")
                        rm = _RANGE.match(a)
                        if not rm:
                            if ":" in a or _CELLREF.search(a) is None:
                                stats["unbounded"].append(f"{ws.title}!{cell.coordinate}: {a}")
                            continue
                        sheet = rm.group(1) or rm.group(2) or ws.title
                        if sheet not in wbf.sheetnames:
                            stats["unbounded"].append(
                                f"{ws.title}!{cell.coordinate}: sheet {sheet!r} not found")
                            continue
                        span = rm.group(3) if not rm.group(4) else f"{rm.group(3)}:{rm.group(4)}"
                        try:
                            cells = wbf[sheet][span]
                        except Exception:
                            stats["unbounded"].append(f"{ws.title}!{cell.coordinate}: {a}")
                            continue
                        if not isinstance(cells, tuple):
                            cells = ((cells,),)
                        elif cells and not isinstance(cells[0], tuple):
                            cells = (cells,)
                        for tc in [x for r in cells for x in r]:
                            stats["counted_cells"] += 1
                            ref = f"{sheet}!{tc.coordinate}"
                            key = (f"{ws.title}!{cell.coordinate}", ref)
                            if key in seen:
                                continue
                            seen.add(key)
                            tf = tc.value if (isinstance(tc.value, str)
                                              and tc.value.startswith("=")) else None
                            cached = wbv[sheet][tc.coordinate].value
                            if tc.value is None:
                                kind, why = "empty_cell", []
                            elif tf is not None and (cached is None or
                                                     (isinstance(cached, str) and not cached.strip())):
                                kind = "resolves_blank"
                                why = _empty_precedents(wbf, sheet, tf)
                            elif tf is None and isinstance(tc.value, str) and not tc.value.strip():
                                kind, why = "empty_string", []
                            else:
                                continue
                            findings.append({
                                "aggregator": f"{ws.title}!{cell.coordinate}",
                                "function": m.group(1).upper(),
                                "counted": ref,
                                "kind": kind,
                                "cached": cached,
                                "counted_formula": (tf or "")[:70],
                                "blank_precedents": why[:4],
                                "aggregator_formula": f[:110],
                            })
    return findings, stats


_KIND = {"empty_cell": "empty cell", "resolves_blank": "formula evaluates to blank",
         "empty_string": "empty string"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workbook")
    ap.add_argument("--sheet", default=None,
                    help="check only the aggregations written on this sheet")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    p = Path(a.workbook)
    if not p.exists():
        print(f"BLIND: file not found: {p}")
        return 2
    try:
        findings, stats = scan(p, a.sheet)
    except Exception as e:
        print(f"BLIND: cannot read the workbook: {type(e).__name__}: {e}")
        return 2

    blind = None
    if stats["formula_cells"] == 0:
        blind = ("no formula cell at all (a values-only export cannot be judged). "
                 "Ask for the original workbook.")
    elif stats["cached_formula_cells"] == 0:
        blind = (f"all {stats['formula_cells']} formula cells are saved without cached values "
                 "(a file Excel never recalculated); blank evaluation cannot be judged.")
    elif stats["countif_calls"] == 0:
        blind = "no COUNTIF/SUMIF aggregation: this check has nothing to look at."
    if blind:
        if a.json:
            print(json.dumps({"exit": 2, "reason": blind, **stats}, ensure_ascii=False, indent=1))
        else:
            print(f"BLIND: {blind}")
        return 2

    if a.json:
        print(json.dumps({"exit": 1 if findings else 0, "findings": findings, **stats},
                         ensure_ascii=False, indent=1, default=str))
        return 1 if findings else 0

    print(f"{stats['formula_cells']} formula cells ({stats['cached_formula_cells']} with cached values), "
          f"{stats['countif_calls']} COUNTIF/SUMIF calls, {stats['counted_cells']} counted cells")
    if stats["unbounded"]:
        print(f"WARNING: {len(stats['unbounded'])} argument(s) skipped (range could not be resolved):")
        for u in stats["unbounded"][:5]:
            print(f"    {u}")

    if not findings:
        print("OK: every cell an aggregation counts evaluates to a real value.")
        return 0

    aggs = sorted({f["aggregator"] for f in findings})
    print(f"\nFAIL: {len(findings)} counted cell(s) evaluate to blank, {len(aggs)} aggregation cell(s) affected")
    print("   NOT-READ is counted as 0, the same as 'below threshold': the two states cannot be told apart.\n")
    for f in findings[:25]:
        print(f"  {f['aggregator']}  {f['function']}  counts {f['counted']}  "
              f"[{_KIND.get(f['kind'], f['kind'])}]")
        if f["counted_formula"]:
            print(f"      {f['counted_formula']}")
        if f["blank_precedents"]:
            print(f"      empty precedents: {', '.join(f['blank_precedents'])}")
    if len(findings) > 25:
        print(f"  ... and {len(findings) - 25} more (--json for all)")
    print("\nFix: code the readout as positive / negative / NOT-READ and count NOT-READ separately "
          "(references/plan-intake.md section E).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
