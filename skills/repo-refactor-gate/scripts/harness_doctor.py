#!/usr/bin/env python3
"""Can the test suite even run?

Exit contract (shared with verification-gates):
  0 = a usable harness exists and collects cleanly
  1 = a real defect: collection errors, or a config that cannot produce a baseline
  2 = BLIND: pytest is absent, or nothing was collected at all. Never a pass.

Read-only. Runs `pytest --collect-only -q` and nothing else.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# A standalone script fixes its own stdio before printing non-ASCII.
if sys.platform == "win32":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

CONFIG_FILES = ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini")
TESTPATH_KEYS = ("testpaths", "[tool.pytest.ini_options]", "[pytest]", "[tool:pytest]")


def run(cmd: list[str], cwd: Path, timeout: int = 240) -> tuple[int, str]:
    """Run a command, never raise. Returns (rc, combined output)."""
    try:
        p = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except FileNotFoundError:
        return 127, "executable not found"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"


def find_config(repo: Path) -> dict:
    """Which pytest config exists, and does it constrain the collection root?"""
    found, has_testpaths = [], False
    for name in CONFIG_FILES:
        p = repo / name
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if name == "pyproject.toml" and "[tool.pytest" not in text:
            continue  # a pyproject with no pytest table is not a pytest config
        found.append(name)
        if re.search(r"^\s*testpaths\s*=", text, re.M):
            has_testpaths = True
    return {"config_files": found, "has_testpaths": has_testpaths}


def find_conftest(repo: Path) -> list[str]:
    """Tracked conftest.py files only - avoids walking ignored trees."""
    rc, out = run(["git", "ls-files", "--", "**/conftest.py", "conftest.py"], repo)
    if rc != 0:
        return []
    return [line for line in out.splitlines() if line.strip()]


def backend_is_pinned(repo: Path, conftests: list[str]) -> bool:
    """A non-interactive matplotlib backend set somewhere that always loads."""
    if os.environ.get("MPLBACKEND"):
        return True
    for rel in conftests:
        try:
            text = (repo / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "MPLBACKEND" in text or re.search(r"matplotlib\.use\(", text):
            return True
    return False


def collect(repo: Path, testpath: str | None) -> dict:
    """pytest --collect-only. The item/error counts are the real signal."""
    cmd = [sys.executable, "-m", "pytest", "--collect-only", "-q"]
    if testpath:
        cmd.append(testpath)
    rc, out = run(cmd, repo)
    if rc == 127 or "No module named pytest" in out:
        return {"available": False, "rc": rc, "items": 0, "errors": 0, "tail": out[-600:]}

    items = 0
    m = re.search(r"(\d+)\s+tests?\s+collected", out)
    if m:
        items = int(m.group(1))
    else:
        m = re.search(r"^(\d+)\s+tests?\s+collected", out, re.M)
        items = int(m.group(1)) if m else len(
            [l for l in out.splitlines() if "::" in l and not l.startswith("E")]
        )

    errors = 0
    m = re.search(r"(\d+)\s+error", out)
    if m:
        errors = int(m.group(1))
    return {"available": True, "rc": rc, "items": items, "errors": errors, "tail": out[-600:]}


def main() -> int:
    ap = argparse.ArgumentParser(description="Is there a runnable test harness?")
    ap.add_argument("--repo", required=True, help="repository root")
    ap.add_argument("--testpath", default=None,
                    help="restrict collection (e.g. tests) - use when root collection is polluted")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    repo = Path(args.repo).expanduser()
    if not (repo / ".git").exists():
        print(f"BLIND: {repo} is not a git repository", file=sys.stderr)
        return 2

    cfg = find_config(repo)
    conftests = find_conftest(repo)
    report = {
        "repo": str(repo),
        **cfg,
        "conftest_files": conftests,
        "backend_pinned": backend_is_pinned(repo, conftests),
        "root_collect": collect(repo, None),
    }
    # When the root is polluted, a scoped run shows whether a baseline is recoverable.
    if args.testpath or (report["root_collect"].get("errors") or 0) > 0:
        report["scoped_collect"] = collect(repo, args.testpath or "tests")

    verdict, reasons = 0, []
    rootc = report["root_collect"]

    if not rootc["available"]:
        verdict = 2
        reasons.append("pytest is not importable - nothing can be proven (BLIND)")
    elif rootc["items"] == 0 and not report.get("scoped_collect", {}).get("items"):
        verdict = 2
        reasons.append("zero tests collected anywhere - BLIND, not a pass")
    else:
        if rootc["errors"]:
            verdict = 1
            reasons.append(
                f"{rootc['errors']} collection error(s) at the repo root: a root `pytest` run "
                "cannot produce a baseline"
            )
        if not cfg["config_files"]:
            verdict = max(verdict, 1)
            reasons.append("no pytest config file - collection root is undefined")
        elif not cfg["has_testpaths"]:
            verdict = max(verdict, 1)
            reasons.append("config has no `testpaths` - stray test_*.py outside tests/ get collected")
        if not conftests:
            reasons.append("ADVISORY: no conftest.py - shared fixtures and env pinning have no home")
        if not report["backend_pinned"]:
            reasons.append(
                "ADVISORY: no non-interactive matplotlib backend pinned - plot tests depend on "
                "ambient state"
            )
        scoped = report.get("scoped_collect")
        if scoped and scoped.get("items") and not scoped.get("errors"):
            reasons.append(
                f"RECOVERABLE: a scoped run collects {scoped['items']} item(s) cleanly - "
                "set `testpaths` to make that the default"
            )

    report["verdict"] = verdict
    report["reasons"] = reasons

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        label = {0: "PASS", 1: "FAIL", 2: "BLIND"}[verdict]
        print(f"[harness_doctor] {label} ({verdict}) - {repo}")
        print(f"  config: {', '.join(cfg['config_files']) or 'NONE'}"
              f" | testpaths: {'yes' if cfg['has_testpaths'] else 'no'}"
              f" | conftest: {len(conftests)}"
              f" | backend pinned: {'yes' if report['backend_pinned'] else 'no'}")
        print(f"  root collect: {rootc['items']} item(s), {rootc['errors']} error(s)")
        if "scoped_collect" in report:
            s = report["scoped_collect"]
            print(f"  scoped collect: {s['items']} item(s), {s['errors']} error(s)")
        for r in reasons:
            print(f"  - {r}")
        if verdict == 0 and not reasons:
            print("  - baseline is usable; record the item and pass/skip counts before refactoring")

    return verdict


if __name__ == "__main__":
    sys.exit(main())
