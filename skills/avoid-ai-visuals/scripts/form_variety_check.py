#!/usr/bin/env python3
"""form_variety_check.py — flag a result SET that has collapsed onto one chart form.

figure_advisor.py picks the best form for ONE figure from its data shape. This is the
set-level sibling: given a manifest of {"file": ..., "chart_kind": ...} entries — one per
result, hand-classified by looking at each figure (never guessed from the filename; see
the rule that a render's filename is not evidence of which figure it is) — report
whether the whole set leans on one or two forms when the message classes actually differ.

This does NOT infer chart type from pixels. That is a much harder, unreliable vision
problem, and a wrong auto-label would be worse than no label. Building the manifest
honestly (by looking) is the real work; this script only aggregates what is already true.

Usage:
    python form_variety_check.py manifest.json [--threshold 0.6] [--min-n 3]
    python form_variety_check.py manifest.csv  [--threshold 0.6] [--min-n 3]

Manifest formats:
    JSON: a list of objects, each with at least "file" and "chart_kind" ("message" optional).
    CSV:  header row must include "file" and "chart_kind" ("message" optional).

Exit code: 0 if not flagged (or too few entries to judge), 1 if one chart_kind dominates.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path


def load_manifest(path: Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"manifest not found: {path}")
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    else:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise SystemExit("JSON manifest must be a list of {file, chart_kind} objects")
        rows = raw
    return rows


def check_variety(rows: list[dict], threshold: float = 0.6, min_n: int = 3) -> dict:
    """Return a report dict; never raises on bad rows — folds problems into `errors`."""
    errors: list[str] = []
    kinds: list[str] = []
    for i, r in enumerate(rows):
        if not isinstance(r, dict) or not r.get("chart_kind"):
            errors.append(f"row {i} ({r.get('file', '?') if isinstance(r, dict) else r!r}): "
                          "missing/empty chart_kind — skipped, not guessed")
            continue
        kinds.append(str(r["chart_kind"]).strip().lower())

    n = len(kinds)
    if n == 0:
        return {"verdict": "EMPTY", "n": 0, "counts": {}, "errors": errors,
                "msg": "no usable rows — nothing to judge"}
    if n < min_n:
        counts = dict(Counter(kinds))
        return {"verdict": "TOO_FEW", "n": n, "counts": counts, "errors": errors,
                "msg": f"only {n} usable result(s) (< --min-n {min_n}) — variety isn't "
                       "meaningful at this sample size, not reporting a verdict"}

    counts = Counter(kinds)
    top_kind, top_n = counts.most_common(1)[0]
    share = top_n / n
    verdict = "HIGH" if share > threshold else "OK"
    return {"verdict": verdict, "n": n, "counts": dict(counts), "errors": errors,
            "top_kind": top_kind, "top_share": round(share, 3),
            "msg": (f"{top_kind!r} is {share:.0%} of {n} results (> {threshold:.0%}) — "
                    "the set reads as one template; revisit the message classes and pick "
                    "genuinely different forms for the ones that don't need this one"
                    if verdict == "HIGH" else
                    f"top form {top_kind!r} is {share:.0%} of {n} results — within the "
                    f"{threshold:.0%} threshold")}


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    path = Path(argv[0])
    threshold = 0.6
    min_n = 3
    if "--threshold" in argv:
        threshold = float(argv[argv.index("--threshold") + 1])
    if "--min-n" in argv:
        min_n = int(argv[argv.index("--min-n") + 1])
    rows = load_manifest(path)
    report = check_variety(rows, threshold=threshold, min_n=min_n)
    print(f"verdict: {report['verdict']}  (n={report['n']})")
    if report["counts"]:
        print("counts:")
        for k, v in sorted(report["counts"].items(), key=lambda kv: -kv[1]):
            print(f"  {k:<20} {v}")
    print(report["msg"])
    for e in report["errors"]:
        print(f"  [skipped] {e}")
    return 1 if report["verdict"] == "HIGH" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
