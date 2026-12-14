"""deadman_switch.py - alert if no crawl output has appeared in N hours.

A dead-man's-switch that fires if a crawl job stops producing output silently
(WSL downtime, a bad cron, a script wedged waiting on a selector, ...).

None of fetch_static / fetch_dynamic / fetch_academic write to one shared
location: -o is caller-chosen per run, and harvest_files.py writes into a
caller-chosen dest_dir. So this does not hardcode a path — point it at
whichever directory is supposed to be receiving output and it walks that
directory (recursively, via ``--glob``) for the newest mtime and reports
ALERT if that is older than ``--max-age-hours``, or absent entirely.

Deliberately standalone (no import of _common.py or any other skill module,
no network, no mail/chat/webhook call) — it is a
no-dependency item on purpose. Wiring the ALERT into a notification channel
(mail, chat webhook, cron) is left to the caller.

CLI:
    python deadman_switch.py --watch DIR [DIR ...] --max-age-hours N
                              [--glob PATTERN] [--state-file PATH] [--quiet]

Exit codes: 0 = OK, 1 = ALERT (stale or empty), 2 = ALERT (a watched
directory does not exist — a config error, also worth surfacing).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Iterable, Optional


def newest_mtime(directory: Path, pattern: str) -> Optional[float]:
    """Return the newest mtime of a file under ``directory`` matching
    ``pattern`` (recursive), or None if the directory has no matching file.
    """
    if not directory.is_dir():
        return None
    newest: Optional[float] = None
    for path in directory.rglob(pattern):
        if not path.is_file():
            continue
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue  # a file that vanished mid-scan is not this switch's problem
        if newest is None or mtime > newest:
            newest = mtime
    return newest


def check(watch_dirs: Iterable[str], max_age_hours: float, pattern: str = "*",
          now: Optional[float] = None) -> tuple[bool, dict]:
    """Check whether every watched directory has recent-enough output.

    Returns ``(ok, detail)``. ``ok`` is False on a missing directory, an
    empty directory, or output older than ``max_age_hours``; ``detail`` is a
    JSON-serializable dict with the full picture (for ``--state-file`` and
    for tests).
    """
    now = time.time() if now is None else now
    max_age_seconds = max_age_hours * 3600.0

    missing: list[str] = []
    newest_per_dir: dict[str, Optional[float]] = {}
    newest_overall: Optional[float] = None

    for raw in watch_dirs:
        d = Path(raw)
        if not d.is_dir():
            missing.append(str(d))
            continue
        mtime = newest_mtime(d, pattern)
        newest_per_dir[str(d)] = mtime
        if mtime is not None and (newest_overall is None or mtime > newest_overall):
            newest_overall = mtime

    age_hours = (now - newest_overall) / 3600.0 if newest_overall is not None else None
    detail = {
        "checked_at": now,
        "max_age_hours": max_age_hours,
        "glob": pattern,
        "watch_dirs": [str(d) for d in watch_dirs],
        "missing_dirs": missing,
        "newest_per_dir": newest_per_dir,
        "newest_overall": newest_overall,
        "age_hours": age_hours,
    }

    if missing:
        detail["status"] = "ALERT"
        detail["reason"] = f"watched directory does not exist: {', '.join(missing)}"
        return False, detail

    if newest_overall is None:
        detail["status"] = "ALERT"
        detail["reason"] = "no output files found in any watched directory"
        return False, detail

    if now - newest_overall > max_age_seconds:
        detail["status"] = "ALERT"
        detail["reason"] = (
            f"newest output is {age_hours:.1f}h old, threshold is {max_age_hours}h"
        )
        return False, detail

    detail["status"] = "OK"
    detail["reason"] = f"newest output is {age_hours:.1f}h old"
    return True, detail


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Alert if no crawl output has appeared in a watched "
                    "directory within a time window.",
    )
    parser.add_argument("--watch", nargs="+", required=True,
                        help="one or more directories to check for recent output")
    parser.add_argument("--max-age-hours", type=float, required=True,
                        help="alert if the newest matching file is older than this")
    parser.add_argument("--glob", default="*",
                        help="filename pattern to match, recursive (default: '*')")
    parser.add_argument("--state-file", default=None,
                        help="also write the full check result as JSON here")
    parser.add_argument("--quiet", action="store_true",
                        help="suppress stdout; rely on the exit code only")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    ok, detail = check(args.watch, args.max_age_hours, args.glob)

    if args.state_file:
        try:
            Path(args.state_file).write_text(
                json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            if not args.quiet:
                print(f"WARNING: could not write state file {args.state_file}: {exc}",
                      file=sys.stderr)

    if not args.quiet:
        print(f"{detail['status']}: {detail['reason']}")

    if detail["status"] == "ALERT":
        return 2 if detail["missing_dirs"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
