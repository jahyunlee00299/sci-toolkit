#!/usr/bin/env python
"""Pre-render spec restatement gate: state the figure intent in ONE line, then render.

A figure request is misread most often on five things: was it a question or an instruction,
orientation, panel set/order, alignment, and what goes where. Write them as key=value pairs and
this script refuses a spec with a missing field or a reference image that was not opened.

  figure_spec.py intent=do orientation=landscape panels="a:yield bar, b:titer bar" \
      align="panel letters top-left, flush with the axes frame" place="legend inside b, bottom-right" \
      ref=C:/path/user_sketch.png ref_seen="sketch shows 2 stacked panels, legend outside"

Required: intent (ask|do), orientation, panels, align, place.
  intent=ask  -> answer the question; do NOT render or edit (a rule question is not an edit order).
If `ref=` is given the file must exist AND `ref_seen=` must say what you saw in it (open it with Read first).
Exit: 0 spec complete (prints the normalized line to paste before rendering), 1 incomplete, 2 unusable input.
"""
from __future__ import annotations

import shlex
import sys
from pathlib import Path

REQUIRED = ("intent", "orientation", "panels", "align", "place")
INTENTS = ("ask", "do")


def parse(tokens: list[str]) -> dict[str, str]:
    spec: dict[str, str] = {}
    for t in tokens:
        if "=" not in t:
            raise ValueError(f"not key=value: {t!r}")
        k, v = t.split("=", 1)
        spec[k.strip().lower()] = v.strip()
    return spec


def check(spec: dict[str, str]) -> list[str]:
    problems = [f"missing or empty: {k}" for k in REQUIRED if not spec.get(k)]
    if spec.get("intent") and spec["intent"] not in INTENTS:
        problems.append(f"intent must be one of {INTENTS}, got {spec['intent']!r}")
    ref = spec.get("ref")
    if ref:
        if not Path(ref).is_file():
            problems.append(f"ref image not found: {ref}")
        if not spec.get("ref_seen"):
            problems.append("ref given but ref_seen empty: open the image (Read) and say what it shows")
    elif spec.get("ref_seen"):
        problems.append("ref_seen without ref")
    return problems


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    try:
        spec = parse(args if len(args) > 1 else shlex.split(args[0]))
    except ValueError as e:
        print("UNUSABLE:", e)
        return 2
    problems = check(spec)
    if problems:
        print("SPEC INCOMPLETE - do not render yet:")
        for p in problems:
            print("  -", p)
        return 1
    if spec["intent"] == "ask":
        print("SPEC OK but intent=ask: answer in words; no render, no file edit.")
    keys = [k for k in (*REQUIRED, "ref", "ref_seen") if spec.get(k)]
    print("SPEC: " + " | ".join(f"{k}={spec[k]}" for k in keys))
    return 0


if __name__ == "__main__":
    sys.exit(main())
