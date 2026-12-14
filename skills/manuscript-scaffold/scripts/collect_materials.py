#!/usr/bin/env python3
"""Stage 1 of the scaffold: inventory whatever the user actually has.

Takes a directory (or a list of files) and reports what raw material exists,
classified into the roles a manuscript needs. Deliberately does NOT interpret
science — it answers "what do we have to work with", so that stage 2 can ask
the user only about what is genuinely missing.

Usage:
    python collect_materials.py <dir-or-file> [more...] --json out.json

Cloud-sync safety: walks with an explicit depth limit and skips cloud-only
placeholder files rather than forcing a download.
"""
import argparse
import json
import os
import sys
from collections import defaultdict

MAX_DEPTH = 3
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "temp_images"}

# Filename semantics live in labels.py and nowhere else — see the module docstring
# for why (the same boundary bug was written three times across three files).
from labels import CONTENT_HINTS, classify_role, content_hints  # noqa: F401


def is_cloud_only(path):
    """Detect a cloud-sync placeholder without triggering a hydration download."""
    try:
        st = os.stat(path)
    except OSError:
        return True
    # A dehydrated file reports a size but occupies no blocks. st_blocks is absent
    # on Windows, so fall back to the reparse-point attribute when available.
    attrs = getattr(st, "st_file_attributes", 0)
    FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000
    FILE_ATTRIBUTE_OFFLINE = 0x00001000
    return bool(attrs & (FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | FILE_ATTRIBUTE_OFFLINE))


def walk(root, depth=0):
    if depth > MAX_DEPTH:
        return
    try:
        entries = list(os.scandir(root))
    except OSError as e:
        print(f"  ! cannot read {root}: {e}", file=sys.stderr)
        return
    for e in entries:
        if e.name.startswith((".", "~$", "_")) and e.is_dir():
            continue
        if e.is_dir():
            if e.name in SKIP_DIRS:
                continue
            yield from walk(e.path, depth + 1)
        elif e.is_file():
            if e.name.startswith("~$"):
                continue
            yield e.path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--json", dest="out")
    args = ap.parse_args()

    files = []
    for p in args.paths:
        if os.path.isdir(p):
            files.extend(walk(p))
        elif os.path.isfile(p):
            files.append(p)
        else:
            print(f"  ! not found: {p}", file=sys.stderr)

    by_role = defaultdict(list)
    all_hints = defaultdict(int)
    cloud_only = []

    for f in files:
        role = classify_role(os.path.basename(f))
        offline = is_cloud_only(f)
        if offline:
            cloud_only.append(f)
        h = content_hints(os.path.basename(f))
        for x in h:
            all_hints[x] += 1
        try:
            size = os.path.getsize(f)
        except OSError:
            size = -1
        by_role[role].append({
            "path": f,
            "name": os.path.basename(f),
            "size": size,
            "hints": h,
            "cloud_only": offline,
        })

    inventory = {
        "n_files": len(files),
        "by_role": {k: v for k, v in by_role.items()},
        "role_counts": {k: len(v) for k, v in by_role.items()},
        "content_hints": dict(all_hints),
        "cloud_only_count": len(cloud_only),
    }

    print(f"scanned {len(files)} files")
    for role in sorted(by_role, key=lambda r: -len(by_role[r])):
        print(f"  {role:12s} {len(by_role[role]):4d}")
    if all_hints:
        print("\ncontent hints from filenames:")
        for k, v in sorted(all_hints.items(), key=lambda kv: -kv[1]):
            print(f"  {k:18s} {v:3d}")
    if cloud_only:
        print(f"\n! {len(cloud_only)} cloud-only files (not downloaded; content unread)")

    # What is MISSING is the actionable part.
    missing = []
    if not by_role.get("rawdata"):
        missing.append("rawdata (csv/xlsx) — results cannot be wired to evidence")
    if not by_role.get("figure") and not by_role.get("slides"):
        missing.append("figures or slides — no result units to build claims from")
    # A reference source is any of: a .ris/.bib export, a collection of literature
    # PDFs, or a document whose name says refs. Checking only the filename hint
    # reported "no references" for a folder holding REFERENCES.md + a .ris export.
    has_refs = bool(
        by_role.get("references")
        or by_role.get("literature")
        or "has_refs" in all_hints
    )
    if not has_refs:
        missing.append("reference list — Introduction prior-work move has no source")
    if missing:
        print("\nMISSING (drives the question bank):")
        for m in missing:
            print(f"  - {m}")
    inventory["missing"] = missing

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(inventory, fh, ensure_ascii=False, indent=1)
        print(f"\n-> {args.out}")


if __name__ == "__main__":
    main()
