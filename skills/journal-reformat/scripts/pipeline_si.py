#!/usr/bin/env python
"""pipeline_si.py — re-runnable SI conversion (S3b): typed author-year SI -> EndNote [n] SI with its own list.

Steps (each writes a numbered file in WORKDIR; the source SI is only read):
  00 plan      si_citations.py plan   (library COPY opened read-only; stops if any citation has no record)
  01 apply     si_citations.py apply  (typed citations -> {Author, Year #N}; typed list removed; byte-span edits)
               An SI that already carries the markers is planned in premarked mode: no body edit,
               every marker's record checked in the library, only the typed list removed.
  02 style     endnote_style.py set --init-from REF  (an SI that CWYW never saw has no EN.* variables)
  03 CWYW      cwyw_update.py (guarded: unlinks broken fields, waits for the bibliography, saves, re-reads
               the saved file, verifies citation order; exit 4 / 5 fail the pipeline)
               (Word + EndNote 2025 on Windows; no other document may be open in that Word)
  then invariant_diff.py (source SI vs 03, plan-driven citation census) and compliance_check.py.

The library must already hold every cited record. Inserting records is a one-time, approval-gated
step (endnote-citation-injection Phase 6), NOT part of a re-run: when the plan reports NEEDS_INSERT
the pipeline stops and prints them.

Usage:
  python pipeline_si.py SOURCE_SI.docx --from bite --to cej --workdir DIR --ref-docx CONVERTED_MAIN.docx
         [--library sdb.eni] [--extra EXTRA.json] [--main CONVERTED_MAIN.docx] [--no-cwyw]
Exit: 0 converted and invariant holds | 1 a step refused or the invariant failed | 2 bad input
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jr_common as jc  # noqa: E402

HERE = Path(__file__).resolve().parent
LIVE = jc.endnote_library_default()


def run(label: str, args: list[str], ok=(0,)) -> int:
    print(f"\n### {label}")
    r = subprocess.run([sys.executable, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout + r.stderr).strip()
    print(out if out else "(no output)")
    if r.returncode not in ok:
        print(f"!!! {label} exited {r.returncode}")
    return r.returncode


def main():
    jc.setup_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("si", type=Path)
    ap.add_argument("--from", dest="src", required=True)
    ap.add_argument("--to", dest="dst", required=True)
    ap.add_argument("--workdir", type=Path, required=True)
    ap.add_argument("--ref-docx", type=Path, required=True,
                    help="converted main docx of the same library (supplies the EN.* document variables)")
    ap.add_argument("--library", type=Path, default=LIVE, help="sdb.eni to COPY (never opened in place)")
    ap.add_argument("--extra", type=Path, help="extra entries / aliases JSON for si_citations.py plan")
    ap.add_argument("--main", type=Path, help="converted main docx for the S01 compliance rule")
    ap.add_argument("--no-cwyw", action="store_true", help="stop before the Word/EndNote step")
    a = ap.parse_args()
    for p in (a.si, a.ref_docx, a.library):
        if not p.exists():
            print(f"ERROR: {p} not found")
            sys.exit(2)
    w = a.workdir
    w.mkdir(parents=True, exist_ok=True)
    f = {"lib": w / "lib_copy.eni", "plan": w / "00_si_plan.json", "01": w / "01_si_marked.docx",
         "02": w / "02_si_style.docx", "03": w / "03_si_cwyw.docx"}
    for p in f.values():
        p.unlink(missing_ok=True)
    shutil.copy2(a.library, f["lib"])
    print(f"source: {a.si}\nworkdir: {w}")

    plan_args = [str(HERE / "si_citations.py"), "plan", str(a.si), "--library", str(f["lib"]), "--out", str(f["plan"])]
    if a.extra:
        plan_args += ["--extra", str(a.extra)]
    if run("00 plan", plan_args, ok=(0, 1)) != 0:
        print("STOP: some citation has no resolved record (NEEDS_INSERT / AMBIGUOUS / cited-not-listed). "
              "Fix the library once (approval-gated), then re-run.")
        sys.exit(1)
    if run("01 apply markers", [str(HERE / "si_citations.py"), "apply", str(a.si), str(f["plan"]), str(f["01"])]) != 0:
        sys.exit(1)
    if run("02 EndNote style", [str(HERE / "endnote_style.py"), "set", str(f["01"]), str(f["02"]), "--profile", a.dst,
                                "--init-from", str(a.ref_docx)]) != 0 or not f["02"].exists():
        sys.exit(1)
    final = f["02"]
    if not a.no_cwyw:
        shutil.copy2(f["02"], f["03"])
        rc = run("03 CWYW update (guarded)", [str(jc.endnote_script("cwyw_update.py")), str(f["03"].resolve())])
        if rc != 0:
            print(f"!!! {jc.explain_cwyw_exit(rc)}")
            sys.exit(1)
        final = f["03"]

    inv = run("invariant (source SI vs final)", [str(HERE / "invariant_diff.py"), str(a.si), str(final), "--from", a.src,
                                                 "--to", a.dst, "--plan", str(f["plan"])], ok=(0, 1))
    if a.main:
        run("compliance (main + SI)", [str(HERE / "compliance_check.py"), str(a.main), "--profile", a.dst, "--si", str(final)],
            ok=(0, 1))
    print(f"\nfinal: {final}  invariant={'PASS' if inv == 0 else 'FAIL'}")
    sys.exit(0 if inv == 0 else 1)


if __name__ == "__main__":
    main()
