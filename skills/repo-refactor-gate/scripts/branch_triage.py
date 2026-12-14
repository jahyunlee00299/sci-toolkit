#!/usr/bin/env python3
"""What do the unmerged branches deserve: merge, cherry-pick, or abandon?

Proposes only. Never merges, never checks out, never pushes.

Exit contract:
  0 = no unmerged branch needs a decision, or every one has a clear low-risk proposal
  1 = at least one branch needs a human decision (diverged, or touches public signatures)
  2 = BLIND: not a git repo, or the base ref does not resolve

The decisive fact is whether `merge-base(base, branch) == base tip`. If it does, the merge is a
fast-forward: the branch carries the base unchanged and nothing can be silently reverted by it.
"""
from __future__ import annotations

import argparse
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

# A changed line that alters a name other code imports or calls.
PUBLIC_SIG = re.compile(r"^[+-]\s*(?:async\s+)?(?:def|class)\s+(\w+)")
STALE_DAYS = 90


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


def unmerged_branches(repo: Path, base: str) -> list[str]:
    rc, out = git(repo, "branch", "-a", "--no-merged", base, "--format=%(refname:short)")
    if rc != 0:
        return []
    skip = re.compile(r"^(HEAD|origin/HEAD)\b|->")
    seen, names = set(), []
    for line in out.splitlines():
        n = line.strip()
        if not n or skip.search(n):
            continue
        # A local branch and its own remote copy are one decision, not two.
        key = n.split("/", 1)[1] if n.startswith("origin/") else n
        if key in seen:
            continue
        seen.add(key)
        names.append(n)
    return names


def inspect(repo: Path, base: str, branch: str) -> dict:
    info: dict = {"branch": branch}

    rc, base_tip = git(repo, "rev-parse", base)
    rc2, mb = git(repo, "merge-base", base, branch)
    info["fast_forward"] = (rc == 0 and rc2 == 0 and base_tip == mb)

    rc, out = git(repo, "rev-list", "--left-right", "--count", f"{base}...{branch}")
    if rc == 0 and out:
        parts = out.split()
        if len(parts) == 2:
            info["behind"], info["ahead"] = int(parts[0]), int(parts[1])

    rc, out = git(repo, "log", "-1", "--format=%h|%ad|%s", "--date=short", branch)
    if rc == 0 and "|" in out:
        sha, date, subj = out.split("|", 2)
        info.update(last_sha=sha, last_date=date, last_subject=subj)

    rc, out = git(repo, "diff", "--shortstat", f"{base}...{branch}")
    info["shortstat"] = out if rc == 0 else ""

    rc, out = git(repo, "diff", "--name-status", f"{base}...{branch}")
    files = []
    if rc == 0:
        for line in out.splitlines():
            bits = line.split("\t")
            if len(bits) >= 2:
                files.append({"status": bits[0], "path": bits[-1]})
    info["files"] = files
    info["deletes_files"] = [f["path"] for f in files if f["status"].startswith("D")]

    # Do any changed def/class names leave the branch? That is what breaks callers.
    rc, out = git(repo, "diff", "-U0", f"{base}...{branch}")
    added, removed = set(), set()
    if rc == 0:
        for line in out.splitlines():
            m = PUBLIC_SIG.match(line)
            if m:
                (added if line.startswith("+") else removed).add(m.group(1))
    info["signatures_removed"] = sorted(removed - added)
    info["signatures_added"] = sorted(added - removed)

    rc, out = git(repo, "log", "-1", "--format=%cr", branch)
    info["last_relative"] = out if rc == 0 else ""
    info["stale"] = bool(re.search(r"(\d+)\s+(year|month)", info["last_relative"]))
    return info


def classify_removed(repo: Path, base: str, branch: str, info: dict) -> dict:
    """Split 'removed public names' into harmless and real.

    A raw diff scan can flag many names as removed and return `decide` although nothing broke:
    a name may exist only in a duplicate file the branch deletes, and private methods are often
    renamed (leading underscore dropped) as they move into new modules. Flagging those as breakage
    is a false alarm, so classify before judging:

      deleted_file : the name's only definition was in a file this branch deletes
      relocated    : a same-or-public-renamed definition exists elsewhere ON THE BRANCH
      real         : neither -- the name is gone and nothing on the branch defines it
    """
    deleted = set(info.get("deletes_files") or [])
    out = {"deleted_file": [], "relocated": [], "real": []}

    for name in info.get("signatures_removed") or []:
        # Where was it defined on the base?
        rc, base_hits = git(repo, "grep", "-l", "-E", rf"^\s*(async\s+)?(def|class)\s+{re.escape(name)}\b",
                            base, "--", "*.py")
        base_files = {l.split(":", 1)[-1] for l in base_hits.splitlines() if l.strip()} if rc == 0 else set()
        if base_files and base_files <= deleted:
            out["deleted_file"].append(name)
            continue

        # Does the branch define it, or a de-underscored public form of it, anywhere?
        public = name.lstrip("_")
        pat = rf"^\s*(async\s+)?(def|class)\s+_?{re.escape(public)}\b"
        rc, br_hits = git(repo, "grep", "-l", "-E", pat, branch, "--", "*.py")
        if rc == 0 and br_hits.strip():
            out["relocated"].append(name)
            continue

        out["real"].append(name)
    return out


def propose(info: dict) -> tuple[str, str]:
    """Returns (proposal, reason). Conservative: anything unclear needs a human."""
    cls = info.get("removed_classified") or {}
    removed = cls.get("real", info.get("signatures_removed") or [])
    ahead = info.get("ahead", 0)

    if ahead == 0:
        return "abandon", "nothing ahead of base - already contained or empty"
    if removed:
        return ("decide",
                f"removes public name(s) {', '.join(removed[:5])} - every caller must be checked "
                "before this can merge")
    if info.get("fast_forward"):
        gain = ""
        if info.get("deletes_files"):
            gain = f"; deletes {len(info['deletes_files'])} file(s)"
        benign = len(cls.get("deleted_file") or []) + len(cls.get("relocated") or [])
        note = f"; {benign} removed name(s) are benign (deleted duplicate or relocated)" if benign else ""
        return ("merge (fast-forward)",
                f"base tip == merge-base, so nothing is reverted{gain}{note}; "
                "no name is defined nowhere on the branch")
    if info.get("stale"):
        return ("abandon (tag first)",
                f"diverged and last touched {info.get('last_relative', 'long ago')} - "
                "tag it as archive/ rather than carrying it")
    return ("cherry-pick or rebase",
            f"diverged: {info.get('behind', '?')} behind / {ahead} ahead - "
            "a merge would mix unrelated history")


def main() -> int:
    ap = argparse.ArgumentParser(description="Triage unmerged branches. Proposes only.")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    repo = Path(args.repo).expanduser()
    if not (repo / ".git").exists():
        print(f"BLIND: {repo} is not a git repository", file=sys.stderr)
        return 2

    rc, _ = git(repo, "rev-parse", "--verify", args.base)
    if rc != 0:
        print(f"BLIND: base ref {args.base!r} does not resolve "
              f"(run `git fetch --prune` first)", file=sys.stderr)
        return 2

    branches = unmerged_branches(repo, args.base)
    rows = []
    for b in branches:
        info = inspect(repo, args.base, b)
        info["removed_classified"] = classify_removed(repo, args.base, b, info)
        info["proposal"], info["reason"] = propose(info)
        rows.append(info)

    needs_decision = [r for r in rows if r["proposal"] in ("decide", "cherry-pick or rebase")]
    report = {
        "repo": str(repo),
        "base": args.base,
        "unmerged_count": len(rows),
        "branches": rows,
        "verdict": 1 if needs_decision else 0,
    }

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        label = "FAIL" if needs_decision else "PASS"
        print(f"[branch_triage] {label} ({report['verdict']}) - {len(rows)} unmerged vs {args.base}")
        if not rows:
            print("  - nothing unmerged; no decision needed")
        for r in rows:
            print(f"\n  {r['branch']}  [{r['proposal']}]")
            print(f"    {r.get('behind','?')} behind / {r.get('ahead','?')} ahead"
                  f" | FF: {'yes' if r.get('fast_forward') else 'no'}"
                  f" | last: {r.get('last_date','?')} ({r.get('last_relative','?')})")
            if r.get("shortstat"):
                print(f"    {r['shortstat'].strip()}")
            cls = r.get("removed_classified") or {}
            if r.get("signatures_removed"):
                print(f"    names absent from diff: {len(r['signatures_removed'])}"
                      f" (real {len(cls.get('real') or [])},"
                      f" deleted-dup {len(cls.get('deleted_file') or [])},"
                      f" relocated {len(cls.get('relocated') or [])})")
                if cls.get("real"):
                    print(f"      REAL removals: {', '.join(cls['real'][:8])}")
            if r.get("deletes_files"):
                print(f"    deletes: {', '.join(r['deletes_files'][:4])}"
                      f"{' ...' if len(r['deletes_files']) > 4 else ''}")
            print(f"    -> {r['reason']}")
        print("\n  This script proposes only. Merging is the user's decision "
              "(do it yourself or hand it to the repo owner).")

    return report["verdict"]


if __name__ == "__main__":
    sys.exit(main())
