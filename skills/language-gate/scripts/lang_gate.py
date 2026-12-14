#!/usr/bin/env python3
"""lang_gate.py -- Korean/English-only language gate.

    python lang_gate.py check <paths...> [--format text|json] [--checks script,latin,en,ko]
    python lang_gate.py fix   <paths...> [--apply]        # default: dry-run diff
    python lang_gate.py text  "<string>" [--kind md]      # check one string (stdin with -)

Exit contract (shared with the verification gates):
    0  clean -- every checked file passed at --fail-on level
    1  findings (or an unreadable file among the checked ones)
    2  BLIND -- nothing was checked (no readable text file); never a pass

Detectors: foreign script (CRITICAL), CJK punctuation / accented Latin / Latin-script foreign
prose (WARNING), British spelling and known misspellings (WARNING), Korean spelling, spacing,
particles and loanwords (WARNING). Quoted text and citation lines are reported as INFO and are
never rewritten. `fix --apply` writes only certain, mechanical substitutions.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from langgate import (ALL_CHECKS, EXIT_BLIND, Options, check_text, fix_paths,  # noqa: E402
                      scan_paths)
from langgate.masking import kind_of  # noqa: E402
from langgate.model import CRITICAL, INFO, WARNING  # noqa: E402


def _stdio_utf8():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _opts(a) -> Options:
    checks = tuple(c.strip() for c in a.checks.split(",") if c.strip())
    bad = set(checks) - set(ALL_CHECKS)
    if bad:
        raise SystemExit(f"unknown check(s): {sorted(bad)}; choose from {ALL_CHECKS}")
    return Options(checks=checks, use_codespell=not a.no_codespell,
                   en_dictionary=not a.no_en_dictionary, ko_kiwi=a.ko_kiwi, fail_on=a.fail_on.upper())


def render_text(res, show_info: bool) -> str:
    out = []
    for f in res.findings:
        if f.severity == INFO and not show_info:
            continue
        fix = f" -> {f.fix}" if f.fix else ""
        tag = " [certain]" if f.certain else ""
        out.append(f"{f.path}:{f.line}:{f.col + 1}: {f.severity} {f.category} "
                   f"{f.token!r}{fix}{tag} -- {f.message}")
    for p, why in res.unreadable:
        out.append(f"{p}: UNREADABLE -- {why}")
    c = res.counts()
    status = ("BLIND (nothing checked -- not a pass)" if not res.checked else
              f"{c[CRITICAL]} critical, {c[WARNING]} warning, {c[INFO]} info")
    out.append(f"\nlang-gate: {len(res.checked)} file(s) checked, {len(res.skipped)} skipped, "
               f"{len(res.unreadable)} unreadable -- {status}")
    return "\n".join(out)


def render_json(res, extra=None) -> str:
    d = {"checked": res.checked, "skipped": res.skipped, "unreadable": res.unreadable,
         "counts": res.counts(), "findings": [f.to_dict() for f in res.findings]}
    if extra:
        d.update(extra)
    return json.dumps(d, ensure_ascii=False, indent=1)


def main(argv=None) -> int:
    _stdio_utf8()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "fix", "text"):
        sp = sub.add_parser(name)
        sp.add_argument("targets", nargs="+")
        sp.add_argument("--format", choices=("text", "json"), default="text")
        sp.add_argument("--checks", default=",".join(ALL_CHECKS))
        sp.add_argument("--fail-on", default="warning", choices=("critical", "warning", "info"))
        sp.add_argument("--no-codespell", action="store_true",
                        help="skip codespell's dictionary even if installed")
        sp.add_argument("--no-en-dictionary", action="store_true",
                        help="skip the INFO-level pyspellchecker unknown-word layer")
        sp.add_argument("--ko-kiwi", action="store_true",
                        help="also report kiwipiepy spacing suggestions (review-only)")
        sp.add_argument("--exclude", action="append", default=[], help="glob to skip")
        sp.add_argument("--show-info", action="store_true", help="print INFO findings too")
        if name == "fix":
            sp.add_argument("--apply", action="store_true", help="write the certain fixes")
        if name == "text":
            sp.add_argument("--kind", default="txt", choices=("txt", "md", "py", "json", "html"))
    a = ap.parse_args(argv)
    opts = _opts(a)

    if a.cmd == "text":
        src = sys.stdin.read() if a.targets == ["-"] else " ".join(a.targets)
        from langgate.engine import ScanResult
        res = ScanResult(checked=["<text>"] if src.strip() else [])
        res.findings = check_text(src, a.kind, "<text>", opts) if src.strip() else []
        print(render_json(res) if a.format == "json" else render_text(res, a.show_info))
        return res.exit_code(opts.fail_on)

    if a.cmd == "check":
        res = scan_paths(a.targets, opts, a.exclude)
        print(render_json(res) if a.format == "json" else render_text(res, a.show_info))
        return res.exit_code(opts.fail_on)

    diff, applied, res = fix_paths(a.targets, opts, apply=a.apply, exclude=a.exclude)
    if a.format == "json":
        print(render_json(res, {"applied": [f.to_dict() for f in applied],
                                "mode": "apply" if a.apply else "dry-run"}))
    else:
        print(diff or "(no certain fixes)")
        print(f"\nlang-gate fix: {len(applied)} certain fix(es) "
              f"{'WRITTEN' if a.apply else 'proposed (dry-run; add --apply to write)'}")
    if not res.checked:
        return EXIT_BLIND
    return 0 if not applied or a.apply else 1


if __name__ == "__main__":
    sys.exit(main())
