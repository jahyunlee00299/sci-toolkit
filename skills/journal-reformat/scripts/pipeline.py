#!/usr/bin/env python
"""pipeline.py — re-runnable main-text conversion: source journal docx -> target journal docx.

Steps (each writes a numbered file in WORKDIR, the source is only read):
  00 copy source      01 structure_edit      02 endnote_style set
  03 cwyw_update.py   (Word + EndNote on Windows): guarded CWYW. It unlinks broken (husk) EN.CITE
                      fields itself, waits for the bibliography, saves and re-reads the file,
                      and verifies the citation order. Exit 4 (order/records wrong) or 5 (no
                      bibliography) fails the pipeline. One path: there is no separate field
                      repair or bibliography-wait step.
  then invariant_diff (source vs 03) and compliance_check on 03.

Re-run it whenever the source manuscript changes; nothing in WORKDIR is edited by hand.

Usage:
  python pipeline.py SOURCE_MAIN.docx --from bite --to cej --workdir DIR [--si SI.docx] [--ga GA.png]
                     [--no-cwyw]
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
    ap.add_argument("main", type=Path)
    ap.add_argument("--from", dest="src", required=True)
    ap.add_argument("--to", dest="dst", required=True)
    ap.add_argument("--workdir", type=Path, required=True)
    ap.add_argument("--si", type=Path)
    ap.add_argument("--ga", type=Path)
    ap.add_argument("--no-cwyw", action="store_true", help="stop before the Word/EndNote step")
    a = ap.parse_args()
    if not a.main.exists():
        print(f"ERROR: {a.main} not found")
        sys.exit(2)
    w = a.workdir
    w.mkdir(parents=True, exist_ok=True)
    f = {k: w / f"{k}_main.docx" for k in ("00", "01", "02", "03")}
    for p in f.values():
        p.unlink(missing_ok=True)
    shutil.copy2(a.main, f["00"])
    print(f"source: {a.main}\nworkdir: {w}")

    if run("01 structure", [str(HERE / "structure_edit.py"), str(f["00"]), str(f["01"]), "--from", a.src,
                            "--to", a.dst, "--journal-line", "--reorder-back-matter"]) != 0:
        sys.exit(1)
    if not f["01"].exists():
        shutil.copy2(f["00"], f["01"])
    if run("02 EndNote style", [str(HERE / "endnote_style.py"), "set", str(f["01"]), str(f["02"]),
                                "--profile", a.dst]) != 0:
        sys.exit(1)
    if not f["02"].exists():
        shutil.copy2(f["01"], f["02"])
    final = f["02"]
    if not a.no_cwyw:
        shutil.copy2(f["02"], f["03"])
        rc = run("03 CWYW update (guarded)", [str(jc.endnote_script("cwyw_update.py")), str(f["03"].resolve())])
        if rc != 0:
            print(f"!!! {jc.explain_cwyw_exit(rc)}")
            sys.exit(1)
        final = f["03"]

    inv = run("invariant (source vs final)", [str(HERE / "invariant_diff.py"), str(f["00"]), str(final),
                                              "--from", a.src, "--to", a.dst, "--allow-back-matter-moves"],
              ok=(0, 1))
    extra = (["--si", str(a.si)] if a.si else []) + (["--ga", str(a.ga)] if a.ga else [])
    run("compliance (final)", [str(HERE / "compliance_check.py"), str(final), "--profile", a.dst, *extra],
        ok=(0, 1))
    print(f"\nfinal: {final}  invariant={'PASS' if inv == 0 else 'FAIL'}")
    sys.exit(0 if inv == 0 else 1)


if __name__ == "__main__":
    main()
