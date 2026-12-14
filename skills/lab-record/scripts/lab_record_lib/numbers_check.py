"""RULE10: numbers written into a record must match the quantification CSVs they cite.

Opt-in frontmatter block (records without it are not checked):

    numbers_check:
      csv: ["@/quant/assay_runA.csv", "@/quant/added_*/assay_run*.csv"]
      col: reaction_mM            # numeric column, default reaction_mM
      checks:
        - {where: {exp: EXP-001, arm: A, h: 8}, stat: mean, expect: 5.5, tol: 0.01}

`csv` entries may contain `*` (glob). Rows are de-duplicated by sample id across files, so an overlapping
re-run does not double-count. `where` keys are exact string/number matches against CSV columns; `sample_in: [92, 98]` selects by sample id.
stat = mean | sd (sample SD, n-1) | n | min | max. A missing CSV, an empty match or a bad spec is a
violation (BLIND is never a pass). Detection-limit rows are included: they carry their measured value.
"""
from __future__ import annotations

import csv
import glob
import statistics
from pathlib import Path

from . import paths
from .model import Record, as_list

DEFAULT_COL = "reaction_mM"
DEFAULT_TOL = 0.006  # two-decimal rounding of the written value


def _rows(files: list[Path]) -> tuple[list[dict], list[str]]:
    seen, rows, problems = set(), [], []
    for f in files:
        try:
            with open(f, encoding="utf-8-sig", newline="") as fh:
                for r in csv.DictReader(fh):
                    key = r.get("sample") or r.get("folder")
                    if key in seen:
                        continue
                    seen.add(key)
                    rows.append(r)
        except OSError as exc:
            problems.append(f"csv unreadable: {f} ({exc})")
    return rows, problems


def _matches(row: dict, where: dict) -> bool:
    for k, want in where.items():
        if k == "sample_in":  # explicit sample ids, for runs whose CSV lacks arm/h columns
            if str(row.get("sample")) not in {str(s) for s in as_list(want)}:
                return False
            continue
        have = row.get(k)
        if have is None:
            return False
        try:
            if float(have) != float(want):
                return False
        except (TypeError, ValueError):
            if str(have) != str(want):
                return False
    return True


def _stat(vals: list[float], name: str):
    if name == "n":
        return len(vals)
    if name == "mean":
        return statistics.fmean(vals)
    if name == "sd":
        return statistics.stdev(vals) if len(vals) > 1 else None
    if name == "min":
        return min(vals)
    if name == "max":
        return max(vals)
    raise ValueError(f"unknown stat {name!r}")


def check_record(rec: Record, root: Path, projects: dict) -> list[str]:
    """Return problem strings for one record (empty = all numbers match)."""
    spec = rec.fm.get("numbers_check")
    if spec in (None, "", {}):
        return []
    if not isinstance(spec, dict):
        return ["numbers_check must be a mapping with csv and checks"]
    files: list[Path] = []
    for raw in as_list(spec.get("csv")):
        p, problem = paths.resolve(root, projects, rec.fm.get("project"), raw)
        if problem:
            return [f"csv {raw}: {problem}"]
        hits = sorted(Path(h) for h in glob.glob(str(p))) if "*" in str(p) else [p]
        if not hits or not any(h.exists() for h in hits):
            return [f"csv not found (check is BLIND, not a pass): {raw}"]
        files.extend(h for h in hits if h.exists())
    if not files:
        return ["numbers_check.csv is empty"]
    rows, out = _rows(files)
    col = spec.get("col", DEFAULT_COL)
    checks = as_list(spec.get("checks"))
    if not checks:
        out.append("numbers_check.checks is empty")
    for i, c in enumerate(checks, 1):
        label = f"check {i}"
        try:
            where, stat, expect = c["where"], c.get("stat", "mean"), float(c["expect"])
            tol = float(c.get("tol", DEFAULT_TOL))
        except (KeyError, TypeError, ValueError) as exc:
            out.append(f"{label}: bad spec ({exc!r})")
            continue
        vals = []
        for r in rows:
            if _matches(r, where):
                try:
                    vals.append(float(r[col]))
                except (KeyError, TypeError, ValueError):
                    pass
        if not vals:
            out.append(f"{label}: no rows match {where} (column {col})")
            continue
        try:
            got = _stat(vals, stat)
        except ValueError as exc:
            out.append(f"{label}: {exc}")
            continue
        if got is None:
            out.append(f"{label}: {stat} of {where} needs n >= 2 (n = {len(vals)})")
        elif abs(got - expect) > tol:
            out.append(f"{label}: {stat} of {where} is {got:.4f} (n = {len(vals)}) but the record says {expect} (tol {tol})")
    return out
