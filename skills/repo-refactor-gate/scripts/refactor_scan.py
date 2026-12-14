#!/usr/bin/env python3
"""Where is the structural risk, and what is untested?

The one measurement that changes the refactor: how much of a long file is CLASS body versus
MODULE level. A 1000-line file that is 46% module-level argparse and helpers is not a god object
-- it needs file-level extraction, not collaborator injection. Mixing those up produces the wrong
refactor, which is how an earlier audit pass got it wrong.

Exit contract:
  0 = scanned, nothing above the risk thresholds
  1 = at least one long file with no test coverage (a refactor there is unprovable)
  2 = BLIND: not a git repo, or zero tracked .py files

Read-only. Parses with ast; never imports the target code.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

if sys.platform == "win32":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

LONG_FILE = 600          # lines above which structure starts to matter
MODULE_LEVEL_HIGH = 0.30  # module-level share that means "extract files, not collaborators"
EXCLUDE = re.compile(r"(^|/)(archive|_deprecated|_archived|deprecated|\.venv|build|dist)/")


def git(repo: Path, *args: str, timeout: int = 120) -> tuple[int, str]:
    try:
        p = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        return p.returncode, (p.stdout or "").strip()
    except FileNotFoundError:
        return 127, "git not found"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"


def tracked_py(repo: Path, include_archive: bool) -> list[str]:
    rc, out = git(repo, "ls-files", "*.py")
    if rc != 0:
        return []
    files = [l.strip() for l in out.splitlines() if l.strip()]
    if not include_archive:
        files = [f for f in files if not EXCLUDE.search(f)]
    return files


def analyse(path: Path) -> dict | None:
    """Split a file's body lines into class, top-level function, and bare module level."""
    try:
        src = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    lines = src.splitlines()
    total = len(lines)
    if total == 0:
        return None
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return {"total": total, "parse_error": True}

    def span(node: ast.AST) -> int:
        end = getattr(node, "end_lineno", None)
        return (end - node.lineno + 1) if end else 0

    class_lines = func_lines = 0
    classes, funcs = [], []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            n = span(node)
            class_lines += n
            methods = [c for c in node.body
                       if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef))]
            classes.append({"name": node.name, "lines": n, "methods": len(methods)})
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            n = span(node)
            func_lines += n
            funcs.append({"name": node.name, "lines": n})

    # Everything not inside a class or a top-level def: imports, constants, argparse, __main__.
    module_level = max(0, total - class_lines - func_lines)
    return {
        "total": total,
        "class_lines": class_lines,
        "toplevel_func_lines": func_lines,
        "module_level_lines": module_level,
        "module_level_share": round(module_level / total, 3),
        "classes": sorted(classes, key=lambda c: -c["lines"])[:5],
        "toplevel_funcs": sorted(funcs, key=lambda f: -f["lines"])[:5],
        "biggest_class_share": round((classes[0]["lines"] / total), 3) if classes else 0.0,
    }


def module_name(rel: str) -> str:
    return Path(rel).stem


def importer_count(repo: Path, rel: str, test_files: list[str]) -> dict:
    """Who references this module by name, and does any test do so?"""
    name = module_name(rel)
    if name in ("__init__", "__main__"):
        return {"importers": 0, "tested": False, "test_refs": []}
    rc, out = git(repo, "grep", "-l", "-E", rf"\b{re.escape(name)}\b", "--", "*.py")
    refs = [l.strip() for l in out.splitlines() if l.strip() and l.strip() != rel] if rc == 0 else []
    test_refs = [r for r in refs if r in set(test_files)]
    return {"importers": len(refs), "tested": bool(test_refs), "test_refs": test_refs[:4]}


def shape(a: dict) -> str:
    """Name the refactor that actually fits this file.

    Order matters: the dominant *region* of the file decides, and a single dominant class is the
    only case that wants collaborator injection. A long file of bare functions and a long file of
    several mid-sized classes both fell through an earlier version of these rules and reported
    "no dominant shape", so each has its own rule.
    """
    if a.get("parse_error"):
        return "unparsable"
    total = max(1, a["total"])
    class_share = a["class_lines"] / total
    func_share = a["toplevel_func_lines"] / total
    n_classes = len(a.get("classes") or [])

    if a["module_level_share"] >= MODULE_LEVEL_HIGH:
        return "file-level extraction (module-level heavy, not a god class)"
    if a["biggest_class_share"] >= 0.50:
        return "collaborator split (one dominant class)"
    if func_share >= 0.60:
        return ("function-module split (procedural: no class owns it; "
                "group related functions into sibling modules)")
    if class_share >= 0.50 and n_classes >= 2:
        return f"package split ({n_classes} classes share the file; no single owner)"
    if n_classes >= 4:
        return "package split (many classes in one file)"
    return "no dominant shape - leave it alone"


def main() -> int:
    ap = argparse.ArgumentParser(description="Structure and coverage scan. Read-only.")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--top", type=int, default=12, help="how many long files to report")
    ap.add_argument("--long", type=int, default=LONG_FILE, help="line threshold")
    ap.add_argument("--include-archive", action="store_true",
                    help="include archive/ and deprecated trees (off by default: dead code)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    repo = Path(args.repo).expanduser()
    if not (repo / ".git").exists():
        print(f"BLIND: {repo} is not a git repository", file=sys.stderr)
        return 2

    files = tracked_py(repo, args.include_archive)
    if not files:
        print("BLIND: zero tracked .py files - nothing was scanned", file=sys.stderr)
        return 2

    rc, out = git(repo, "ls-files", "tests")
    test_files = [l.strip() for l in out.splitlines() if l.strip().endswith(".py")] if rc == 0 else []

    rows = []
    for rel in files:
        a = analyse(repo / rel)
        if not a or a["total"] < args.long:
            continue
        a.update(path=rel, **importer_count(repo, rel, test_files))
        a["shape"] = shape(a)
        rows.append(a)

    rows.sort(key=lambda r: -r["total"])
    long_untested = [r for r in rows if not r["tested"]]

    report = {
        "repo": str(repo),
        "tracked_py": len(files),
        "test_files": len(test_files),
        "long_files": len(rows),
        "long_untested": len(long_untested),
        "threshold": args.long,
        "files": rows[: args.top],
        "verdict": 1 if long_untested else 0,
    }

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        label = "FAIL" if long_untested else "PASS"
        print(f"[refactor_scan] {label} ({report['verdict']}) - {repo}")
        print(f"  tracked .py: {len(files)} | test files: {len(test_files)}"
              f" | files >= {args.long} lines: {len(rows)}"
              f" | of those untested: {len(long_untested)}")
        if len(test_files) and len(files) / max(1, len(test_files)) > 20:
            print(f"  ADVISORY: {len(files) / len(test_files):.0f} source files per test file")
        for r in rows[: args.top]:
            mark = "" if r["tested"] else "  [NO TEST]"
            print(f"\n  {r['path']}  {r['total']} lines{mark}")
            if r.get("parse_error"):
                print("    unparsable - inspect by hand")
                continue
            print(f"    class {r['class_lines']} / top-level def {r['toplevel_func_lines']}"
                  f" / module-level {r['module_level_lines']}"
                  f" ({r['module_level_share']:.0%})"
                  f" | importers {r['importers']}")
            if r.get("classes"):
                c = r["classes"][0]
                print(f"    largest class: {c['name']} {c['lines']} lines, {c['methods']} methods"
                      f" ({r['biggest_class_share']:.0%} of file)")
            print(f"    -> {r['shape']}")
        if long_untested:
            print(f"\n  {len(long_untested)} long file(s) have no test reference: a refactor there "
                  "cannot be proven output-identical. Pin first (regress-check), then refactor.")

    return report["verdict"]


if __name__ == "__main__":
    sys.exit(main())
